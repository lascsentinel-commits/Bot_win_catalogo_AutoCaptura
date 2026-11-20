"""Motor principal de autocaptura secuencial con detección visual y reanudación."""

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image

from bot_core.catalog_client import CaptureItem, CatalogClient
from bot_core.config import (
    DEFAULT_BACKUP_DIR,
    DEFAULT_LOG_PATH,
    DEFAULT_PROGRESS_PATH,
)
from bot_core.screen_capture import (
    capture_region,
    compute_mean_diff,
    image_to_base64_png,
    validate_bbox,
)
from bot_core.window_helper import bring_ugs_to_front


def _safe_filename(name: str, max_len: int = 72) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" ._")
    if not cleaned:
        cleaned = "captura"
    return cleaned[:max_len]


class AutoCaptureRunner:
    """Ejecuta el recorrido automático de diseños/variantes en UGS y los guarda en CatalogoCNC."""

    def __init__(
        self,
        config: Dict[str, Any],
        client: Optional[CatalogClient] = None,
        capture_fn: Optional[Callable[[Dict[str, Any]], Image.Image]] = None,
        bring_front_fn: Optional[Callable[[], bool]] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        progress_path: Optional[Path] = None,
        log_path: Optional[Path] = None,
        backup_dir: Optional[Path] = None,
        on_log: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
        on_preview: Optional[Callable[[Image.Image, CaptureItem], None]] = None,
        stop_event: Optional[threading.Event] = None,
        pause_event: Optional[threading.Event] = None,
    ):
        self.config = dict(config)
        self.client = client or CatalogClient(base_url=str(self.config.get("catalog_url", "http://127.0.0.1:8090")))
        self.capture_fn = capture_fn or capture_region
        self.bring_front_fn = bring_front_fn or bring_ugs_to_front
        self.sleep_fn = sleep_fn
        self.progress_path = Path(progress_path) if progress_path else DEFAULT_PROGRESS_PATH
        self.log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
        self.backup_dir = Path(backup_dir) if backup_dir else DEFAULT_BACKUP_DIR
        self.on_log = on_log
        self.on_progress = on_progress
        self.on_preview = on_preview
        self.stop_event = stop_event or threading.Event()
        self.pause_event = pause_event or threading.Event()

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{stamp}] {message}"
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass
        if self.on_log:
            try:
                self.on_log(line)
            except Exception:
                pass

    def load_progress(self) -> Dict[str, Any]:
        if self.progress_path.exists():
            try:
                with open(self.progress_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return {
                        "completed": list(data.get("completed", [])),
                        "unchanged": list(data.get("unchanged", [])),
                        "errors": list(data.get("errors", [])),
                    }
            except Exception:
                pass
        return {"completed": [], "unchanged": [], "errors": []}

    def save_progress(self, progress: Dict[str, Any]) -> None:
        self.progress_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.progress_path, "w", encoding="utf-8") as fh:
            json.dump(progress, fh, indent=2, ensure_ascii=False)

    def reset_progress(self) -> None:
        self.save_progress({"completed": [], "unchanged": [], "errors": []})

    def _wait_if_paused(self) -> bool:
        """Espera mientras pause_event esté activo; retorna False si se solicitó detener."""
        while self.pause_event.is_set():
            if self.stop_event.is_set():
                return False
            self.sleep_fn(0.2)
        return not self.stop_event.is_set()

    def _interruptible_sleep(self, seconds: float) -> bool:
        remaining = max(0.0, float(seconds))
        while remaining > 0.0:
            if not self._wait_if_paused():
                return False
            chunk = min(0.25, remaining)
            self.sleep_fn(chunk)
            remaining -= chunk
        return self._wait_if_paused()

    def wait_for_ugs_render(self, before_img: Image.Image) -> Tuple[Image.Image, bool, float]:
        """Espera a que UGS cambie la imagen del visor y se estabilice antes de capturar."""
        bbox = self.config.get("bbox")
        min_wait = max(0.0, float(self.config.get("min_wait_sec", 1.2)))
        max_wait = max(min_wait + 0.25, float(self.config.get("max_wait_sec", 8.0)))
        poll_interval = max(0.05, float(self.config.get("poll_interval_sec", 0.25)))
        stable_sec = max(0.1, float(self.config.get("stable_sec", 0.7)))
        change_threshold = float(self.config.get("change_threshold", 1.5))
        stable_threshold = float(self.config.get("stable_threshold", 0.4))

        if not self._interruptible_sleep(min_wait):
            return self.capture_fn(bbox), False, 0.0

        elapsed = min_wait
        curr_img = self.capture_fn(bbox)
        prev_img = curr_img
        diff_from_before = compute_mean_diff(before_img, curr_img)
        max_diff_seen = diff_from_before
        changed_detected = diff_from_before >= change_threshold
        stable_elapsed = 0.0

        while elapsed < max_wait:
            if not self._wait_if_paused():
                return curr_img, changed_detected, max_diff_seen

            step = min(poll_interval, max_wait - elapsed)
            if step <= 0:
                break
            self.sleep_fn(step)
            elapsed += step

            curr_img = self.capture_fn(bbox)
            diff_from_before = compute_mean_diff(before_img, curr_img)
            if diff_from_before > max_diff_seen:
                max_diff_seen = diff_from_before
            if diff_from_before >= change_threshold:
                changed_detected = True

            if changed_detected:
                step_diff = compute_mean_diff(prev_img, curr_img)
                if step_diff <= stable_threshold:
                    stable_elapsed += step
                else:
                    stable_elapsed = 0.0
                if stable_elapsed >= stable_sec:
                    return curr_img, True, max_diff_seen

            prev_img = curr_img

        return curr_img, changed_detected, max_diff_seen

    def run(
        self,
        limit: Optional[int] = None,
        ignore_progress: bool = False,
        sync_at_end: bool = False,
    ) -> Dict[str, Any]:
        """Ejecuta el flujo completo de apertura en UGS, espera visual y subida al catálogo."""
        bbox = self.config.get("bbox")
        validate_bbox(bbox)

        mode = str(self.config.get("mode", "disenos"))
        status_filter = str(self.config.get("status_filter", "pending"))
        bring_front = bool(self.config.get("bring_ugs_front", True))
        save_if_unchanged = bool(self.config.get("save_if_unchanged", False))
        save_local_backup = bool(self.config.get("save_local_backup", True))
        max_consecutive_unchanged = max(1, int(self.config.get("max_consecutive_unchanged", 3)))

        self._log(f"Consultando CatalogoCNC (modo={mode}, filtro={status_filter})...")
        items, skipped_non_ugs = self.client.fetch_items(mode=mode, status_filter=status_filter)

        if skipped_non_ugs:
            self._log(f"Omitidos {len(skipped_non_ugs)} elementos no compatibles con UGS (.c2d/.dxf).")

        progress = self.load_progress()
        completed_set = set() if ignore_progress else set(progress.get("completed", []))
        unchanged_set = set(progress.get("unchanged", []))

        queue: List[CaptureItem] = []
        skipped_done = 0
        for it in items:
            if it.item_key in completed_set:
                skipped_done += 1
                continue
            queue.append(it)

        if limit is not None and limit > 0:
            queue = queue[:limit]

        total_queue = len(queue)
        self._log(
            f"Cola lista: {total_queue} pendientes por capturar "
            f"(ya completados en progreso: {skipped_done})."
        )

        if self.on_progress:
            self.on_progress(0, total_queue, "Listo para comenzar")

        captured_count = 0
        unchanged_count = 0
        error_count = 0
        consecutive_unchanged = 0
        stopped_reason = "completed"

        for idx, item in enumerate(queue, start=1):
            if not self._wait_if_paused():
                stopped_reason = "stopped_by_user"
                self._log("Proceso detenido por el usuario.")
                break

            label = f"{idx}/{total_queue} · {item.design_name} ({item.file_name})"
            if self.on_progress:
                self.on_progress(idx - 1, total_queue, f"Abriendo {item.file_name}...")
            self._log(f"[{idx}/{total_queue}] Abriendo en UGS: {item.file_path}")

            try:
                before_img = self.capture_fn(bbox)
                self.client.open_in_ugs(item.file_path)
                if bring_front:
                    try:
                        self.bring_front_fn()
                    except Exception:
                        pass

                final_img, changed, max_diff = self.wait_for_ugs_render(before_img)
                if self.stop_event.is_set():
                    stopped_reason = "stopped_by_user"
                    self._log("Captura interrumpida durante espera por el usuario.")
                    break

                if not changed and not save_if_unchanged:
                    unchanged_count += 1
                    consecutive_unchanged += 1
                    if item.item_key not in unchanged_set:
                        unchanged_set.add(item.item_key)
                        progress["unchanged"].append(item.item_key)
                        self.save_progress(progress)

                    self._log(
                        f"AVISO sin cambio visual ({label}) [diff={max_diff:.2f}]. "
                        f"Racha sin cambio: {consecutive_unchanged}/{max_consecutive_unchanged}"
                    )
                    if consecutive_unchanged >= max_consecutive_unchanged:
                        stopped_reason = "circuit_breaker_no_change"
                        self._log(
                            "CORTACIRCUITO activado: UGS no cambió en varios archivos seguidos. "
                            "Revisa si hay una ventana modal abierta o recalibra la zona."
                        )
                        break
                    continue

                consecutive_unchanged = 0
                img_b64 = image_to_base64_png(final_img)
                self.client.save_capture(item, img_b64)

                if save_local_backup:
                    self.backup_dir.mkdir(parents=True, exist_ok=True)
                    bak_name = f"{_safe_filename(item.design_name)}_{item.file_id}.png"
                    final_img.save(self.backup_dir / bak_name, format="PNG")

                if item.item_key not in completed_set:
                    completed_set.add(item.item_key)
                    progress["completed"].append(item.item_key)
                if item.item_key in unchanged_set:
                    unchanged_set.discard(item.item_key)
                    progress["unchanged"] = [k for k in progress["unchanged"] if k != item.item_key]
                self.save_progress(progress)

                captured_count += 1
                if self.on_preview:
                    try:
                        self.on_preview(final_img, item)
                    except Exception:
                        pass
                if self.on_progress:
                    self.on_progress(idx, total_queue, f"Capturado: {item.file_name}")
                self._log(f"OK guardado ({label}) [diff={max_diff:.2f}]")

            except Exception as exc:
                error_count += 1
                progress["errors"].append(
                    {
                        "item_key": item.item_key,
                        "file_path": item.file_path,
                        "error": str(exc),
                    }
                )
                self.save_progress(progress)
                self._log(f"ERROR en {label}: {exc}")

        if sync_at_end and captured_count > 0 and stopped_reason != "stopped_by_user":
            try:
                self._log("Sincronizando capturas hacia carpetas de Windows Explorer...")
                sync_res = self.client.sync_windows_previews()
                self._log(f"Sincronización finalizada: {sync_res.get('message', 'OK')}")
            except Exception as exc:
                self._log(f"Aviso en sincronización final: {exc}")

        summary = {
            "total": total_queue,
            "captured": captured_count,
            "skipped_done": skipped_done,
            "skipped_non_ugs": len(skipped_non_ugs),
            "unchanged": unchanged_count,
            "errors": error_count,
            "stopped_reason": stopped_reason,
        }
        self._log(f"Resumen final: {summary}")
        return summary
