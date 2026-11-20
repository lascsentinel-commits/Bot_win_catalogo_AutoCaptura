"""Interfaz gráfica de escritorio (Tkinter) para controlar Bot AutoCaptura + UGS."""

import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any, Dict, Optional

from PIL import Image, ImageTk

from bot_core.catalog_client import CaptureItem, CatalogClient
from bot_core.config import (
    DEFAULT_BACKUP_DIR,
    DEFAULT_CONFIG_PATH,
    enable_windows_dpi_awareness,
    load_config,
    save_config,
)
from bot_core.runner import AutoCaptureRunner
from bot_core.screen_capture import capture_region
from bot_core.window_helper import find_ugs_running
from calibrar_zona import run_calibration


class BotControlGUI:
    """Ventana principal de control, calibración y vista previa en vivo."""

    def __init__(self, root: tk.Tk, config_path: Optional[Path] = None):
        self.root = root
        self.config_path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
        self.cfg: Dict[str, Any] = load_config(self.config_path)

        self.root.title("Bot AutoCaptura · Catálogo CNC + UGS")
        self.root.geometry("920x680")
        self.root.minsize(820, 600)
        self.root.configure(bg="#0f172a")

        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.worker_thread: Optional[threading.Thread] = None
        self.preview_photo: Optional[ImageTk.PhotoImage] = None

        self._build_variables()
        self._build_ui()
        self.root.bind("<Escape>", self._on_escape_hotkey)
        self.root.after(200, self.refresh_status)

    def _build_variables(self) -> None:
        self.var_url = tk.StringVar(value=str(self.cfg.get("catalog_url", "http://127.0.0.1:8090")))
        self.var_mode = tk.StringVar(value=str(self.cfg.get("mode", "disenos")))
        self.var_filter = tk.StringVar(value=str(self.cfg.get("status_filter", "pending")))
        self.var_min_wait = tk.StringVar(value=str(self.cfg.get("min_wait_sec", 1.2)))
        self.var_max_wait = tk.StringVar(value=str(self.cfg.get("max_wait_sec", 8.0)))
        self.var_save_unchanged = tk.BooleanVar(value=bool(self.cfg.get("save_if_unchanged", False)))
        self.var_sync_explorer = tk.BooleanVar(value=True)

        self.var_cat_status = tk.StringVar(value="Catálogo: sin verificar")
        self.var_ugs_status = tk.StringVar(value="UGS: verificando...")
        self.var_bbox_status = tk.StringVar(value=self._format_bbox(self.cfg.get("bbox")))
        self.var_progress_text = tk.StringVar(value="Listo. Calibra la zona de UGS antes de iniciar.")

    @staticmethod
    def _format_bbox(bbox: Any) -> str:
        if isinstance(bbox, dict) and bbox.get("width") and bbox.get("height"):
            return f"Zona UGS: {bbox['width']}x{bbox['height']} px en ({bbox['left']}, {bbox['top']})"
        return "Zona UGS: NO CALIBRADA"

    def _build_ui(self) -> None:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TProgressbar", thickness=14, troughcolor="#1e293b", background="#22c55e")

        top = tk.Frame(self.root, bg="#1e293b", padx=14, pady=10)
        top.pack(fill="x", padx=12, pady=(12, 8))

        tk.Label(
            top,
            text="Bot AutoCaptura · Catálogo CNC + UGS",
            font=("Segoe UI", 14, "bold"),
            fg="#f8fafc",
            bg="#1e293b",
        ).pack(anchor="w")

        status_row = tk.Frame(top, bg="#1e293b")
        status_row.pack(fill="x", pady=(6, 0))
        for var, fg in (
            (self.var_cat_status, "#93c5fd"),
            (self.var_ugs_status, "#fcd34d"),
            (self.var_bbox_status, "#86efac"),
        ):
            tk.Label(status_row, textvariable=var, fg=fg, bg="#0f172a", padx=10, pady=4, font=("Segoe UI", 9, "bold")).pack(
                side="left", padx=(0, 8)
            )

        # Panel de configuración
        cfg_frame = tk.Frame(self.root, bg="#1e293b", padx=14, pady=10)
        cfg_frame.pack(fill="x", padx=12, pady=(0, 8))

        row1 = tk.Frame(cfg_frame, bg="#1e293b")
        row1.pack(fill="x", pady=2)
        tk.Label(row1, text="URL Catálogo:", fg="#cbd5e1", bg="#1e293b").pack(side="left")
        tk.Entry(row1, textvariable=self.var_url, width=26, bg="#0f172a", fg="#f8fafc", insertbackground="#f8fafc").pack(
            side="left", padx=(6, 16)
        )

        tk.Label(row1, text="Modo:", fg="#cbd5e1", bg="#1e293b").pack(side="left")
        ttk.Combobox(row1, textvariable=self.var_mode, values=["disenos", "variantes"], width=12, state="readonly").pack(
            side="left", padx=(6, 16)
        )

        tk.Label(row1, text="Filtro:", fg="#cbd5e1", bg="#1e293b").pack(side="left")
        ttk.Combobox(row1, textvariable=self.var_filter, values=["pending", "all"], width=10, state="readonly").pack(
            side="left", padx=(6, 0)
        )

        row2 = tk.Frame(cfg_frame, bg="#1e293b")
        row2.pack(fill="x", pady=(8, 0))
        tk.Label(row2, text="Espera mín (s):", fg="#cbd5e1", bg="#1e293b").pack(side="left")
        tk.Entry(row2, textvariable=self.var_min_wait, width=6, bg="#0f172a", fg="#f8fafc").pack(side="left", padx=(6, 14))
        tk.Label(row2, text="Espera máx (s):", fg="#cbd5e1", bg="#1e293b").pack(side="left")
        tk.Entry(row2, textvariable=self.var_max_wait, width=6, bg="#0f172a", fg="#f8fafc").pack(side="left", padx=(6, 14))

        tk.Checkbutton(
            row2,
            text="Guardar aunque no cambie la imagen",
            variable=self.var_save_unchanged,
            bg="#1e293b",
            fg="#e2e8f0",
            selectcolor="#0f172a",
            activebackground="#1e293b",
            activeforeground="#f8fafc",
        ).pack(side="left", padx=(0, 12))

        tk.Checkbutton(
            row2,
            text="Sincronizar Explorer al terminar",
            variable=self.var_sync_explorer,
            bg="#1e293b",
            fg="#e2e8f0",
            selectcolor="#0f172a",
            activebackground="#1e293b",
            activeforeground="#f8fafc",
        ).pack(side="left")

        # Botonera principal
        btn_frame = tk.Frame(self.root, bg="#0f172a", pady=4)
        btn_frame.pack(fill="x", padx=12, pady=(0, 8))

        def mk_btn(parent: tk.Misc, text: str, cmd: Any, bg: str, fg: str = "#ffffff") -> tk.Button:
            return tk.Button(
                parent,
                text=text,
                command=cmd,
                bg=bg,
                fg=fg,
                activebackground=bg,
                relief="flat",
                padx=12,
                pady=7,
                font=("Segoe UI", 9, "bold"),
                cursor="hand2",
            )

        self.btn_connect = mk_btn(btn_frame, "1. Conectar Catálogo", self.refresh_status, "#2563eb")
        self.btn_connect.pack(side="left", padx=(0, 6))

        self.btn_calibrate = mk_btn(btn_frame, "2. Calibrar Zona UGS", self.on_calibrate, "#7c3aed")
        self.btn_calibrate.pack(side="left", padx=(0, 6))

        self.btn_test_crop = mk_btn(btn_frame, "Probar Recorte", self.on_test_crop, "#0891b2")
        self.btn_test_crop.pack(side="left", padx=(0, 6))

        self.btn_test_one = mk_btn(btn_frame, "3. Probar 1 Diseño", lambda: self.start_capture(limit=1), "#d97706")
        self.btn_test_one.pack(side="left", padx=(0, 6))

        self.btn_start = mk_btn(btn_frame, "4. Iniciar Auto-Captura", lambda: self.start_capture(limit=None), "#16a34a")
        self.btn_start.pack(side="left", padx=(0, 6))

        self.btn_pause = mk_btn(btn_frame, "Pausar", self.on_toggle_pause, "#475569")
        self.btn_pause.pack(side="left", padx=(0, 6))

        self.btn_stop = mk_btn(btn_frame, "Detener (ESC)", self.on_stop, "#dc2626")
        self.btn_stop.pack(side="left")

        # Progreso
        prog_frame = tk.Frame(self.root, bg="#0f172a")
        prog_frame.pack(fill="x", padx=12, pady=(0, 8))
        self.progress_bar = ttk.Progressbar(prog_frame, mode="determinate", maximum=100)
        self.progress_bar.pack(fill="x")
        tk.Label(prog_frame, textvariable=self.var_progress_text, fg="#cbd5e1", bg="#0f172a", anchor="w").pack(
            fill="x", pady=(4, 0)
        )

        # Panel dividido: Vista previa + Log en vivo
        body = tk.Frame(self.root, bg="#0f172a")
        body.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        left_pane = tk.Frame(body, bg="#1e293b", width=340, padx=10, pady=10)
        left_pane.pack(side="left", fill="both", padx=(0, 8))
        left_pane.pack_propagate(False)
        tk.Label(left_pane, text="Último Recorte Capturado", fg="#f8fafc", bg="#1e293b", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", pady=(0, 6)
        )
        self.preview_label = tk.Label(
            left_pane,
            text="Sin captura aún.\nUsa '2. Calibrar Zona UGS'\ny 'Probar Recorte'.",
            fg="#94a3b8",
            bg="#0b1220",
            justify="center",
        )
        self.preview_label.pack(fill="both", expand=True)

        right_pane = tk.Frame(body, bg="#1e293b", padx=10, pady=10)
        right_pane.pack(side="left", fill="both", expand=True)
        tk.Label(right_pane, text="Registro en Vivo (autocaptura.log)", fg="#f8fafc", bg="#1e293b", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", pady=(0, 6)
        )
        self.log_box = tk.Text(
            right_pane,
            bg="#0b1220",
            fg="#e2e8f0",
            font=("Consolas", 9),
            state="disabled",
            wrap="word",
        )
        scroll = ttk.Scrollbar(right_pane, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_box.pack(side="left", fill="both", expand=True)

    def _append_log(self, text: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _sync_cfg_from_ui(self) -> Dict[str, Any]:
        self.cfg["catalog_url"] = self.var_url.get().strip() or "http://127.0.0.1:8090"
        self.cfg["mode"] = self.var_mode.get()
        self.cfg["status_filter"] = self.var_filter.get()
        try:
            self.cfg["min_wait_sec"] = max(0.1, float(self.var_min_wait.get().replace(",", ".")))
        except ValueError:
            self.cfg["min_wait_sec"] = 1.2
        try:
            self.cfg["max_wait_sec"] = max(1.0, float(self.var_max_wait.get().replace(",", ".")))
        except ValueError:
            self.cfg["max_wait_sec"] = 8.0
        self.cfg["save_if_unchanged"] = bool(self.var_save_unchanged.get())
        save_config(self.cfg, self.config_path)
        return dict(self.cfg)

    def refresh_status(self) -> None:
        cfg = self._sync_cfg_from_ui()
        ugs_ok = find_ugs_running()
        self.var_ugs_status.set("UGS: ABIERTO" if ugs_ok else "UGS: no detectado (se abrirá al probar)")
        self.var_bbox_status.set(self._format_bbox(cfg.get("bbox")))

        def _check() -> None:
            try:
                info = CatalogClient(base_url=cfg["catalog_url"], timeout=5.0).check_connection()
                msg = (
                    f"Catálogo OK: {info['total_designs']} diseños "
                    f"({info['pending_designs_count']} rojos / {info['updated_designs_count']} verdes)"
                )
                self.root.after(0, lambda: self.var_cat_status.set(msg))
                self.root.after(0, lambda: self._append_log(f"[CONEXIÓN] {msg}"))
            except Exception as exc:
                err = f"Catálogo OFFLINE en {cfg['catalog_url']}"
                self.root.after(0, lambda: self.var_cat_status.set(err))
                self.root.after(0, lambda: self._append_log(f"[CONEXIÓN ERROR] {err}: {exc}"))

        threading.Thread(target=_check, daemon=True).start()

    def _show_preview(self, img: Image.Image) -> None:
        copy = img.copy()
        copy.thumbnail((310, 290))
        self.preview_photo = ImageTk.PhotoImage(copy)
        self.preview_label.configure(image=self.preview_photo, text="")

    def on_calibrate(self) -> None:
        self.root.iconify()
        self.root.update()
        bbox = run_calibration(config_path=self.config_path, master=self.root)
        self.root.deiconify()
        self.root.lift()
        if bbox:
            self.cfg["bbox"] = bbox
            self.var_bbox_status.set(self._format_bbox(bbox))
            self._append_log(f"[CALIBRACIÓN] Zona UGS guardada: {bbox}")
            self.on_test_crop()
        else:
            self._append_log("[CALIBRACIÓN] Cancelada por el usuario.")

    def on_test_crop(self) -> None:
        cfg = self._sync_cfg_from_ui()
        try:
            img = capture_region(cfg.get("bbox"))
            DEFAULT_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            out = DEFAULT_BACKUP_DIR / "_prueba_recorte.png"
            img.save(out, format="PNG")
            self._show_preview(img)
            self._append_log(f"[PRUEBA RECORTE] Captura OK ({img.size[0]}x{img.size[1]} px) -> {out}")
        except Exception as exc:
            messagebox.showerror("Zona no calibrada o inválida", str(exc))

    def start_capture(self, limit: Optional[int] = None) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showinfo("En ejecución", "Ya hay una captura en curso. Usa Pausar o Detener.")
            return

        cfg = self._sync_cfg_from_ui()
        if not isinstance(cfg.get("bbox"), dict):
            messagebox.showwarning("Falta calibrar", "Primero presiona '2. Calibrar Zona UGS' para marcar el área del diseño.")
            return

        self.stop_event.clear()
        self.pause_event.clear()
        self.btn_pause.configure(text="Pausar")
        sync_end = bool(self.var_sync_explorer.get())

        def _worker() -> None:
            def log_cb(line: str) -> None:
                self.root.after(0, lambda l=line: self._append_log(l))

            def prog_cb(done: int, total: int, msg: str) -> None:
                pct = int((done / total) * 100) if total > 0 else 0
                self.root.after(0, lambda: self.progress_bar.configure(value=pct))
                self.root.after(0, lambda m=f"{done}/{total} · {msg}": self.var_progress_text.set(m))

            def prev_cb(img: Image.Image, _item: CaptureItem) -> None:
                self.root.after(0, lambda im=img: self._show_preview(im))

            try:
                runner = AutoCaptureRunner(
                    cfg,
                    on_log=log_cb,
                    on_progress=prog_cb,
                    on_preview=prev_cb,
                    stop_event=self.stop_event,
                    pause_event=self.pause_event,
                )
                summary = runner.run(limit=limit, sync_at_end=sync_end)
                self.root.after(0, lambda: self.var_progress_text.set(f"Finalizado: {summary}"))
                self.root.after(0, self.refresh_status)
            except Exception as exc:
                self.root.after(0, lambda e=str(exc): self._append_log(f"[ERROR FATAL] {e}"))
                self.root.after(0, lambda e=str(exc): messagebox.showerror("Error en AutoCaptura", e))

        self.worker_thread = threading.Thread(target=_worker, daemon=True)
        self.worker_thread.start()

    def on_toggle_pause(self) -> None:
        if not (self.worker_thread and self.worker_thread.is_alive()):
            return
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.btn_pause.configure(text="Pausar")
            self._append_log("[CONTROL] Reanudado.")
        else:
            self.pause_event.set()
            self.btn_pause.configure(text="Reanudar")
            self._append_log("[CONTROL] Pausado.")

    def on_stop(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            self.stop_event.set()
            self.pause_event.clear()
            self._append_log("[CONTROL] Deteniendo tras finalizar la operación actual...")

    def _on_escape_hotkey(self, _event: tk.Event) -> None:
        self.on_stop()


def main() -> None:
    enable_windows_dpi_awareness()
    root = tk.Tk()
    BotControlGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
