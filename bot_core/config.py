"""Configuración persistente, constantes e inicialización DPI para Windows."""

import ctypes
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config_autocaptura.json"
DEFAULT_PROGRESS_PATH = BASE_DIR / "progreso.json"
DEFAULT_LOG_PATH = BASE_DIR / "autocaptura.log"
DEFAULT_BACKUP_DIR = BASE_DIR / "capturas_backup"

UGS_EXTENSIONS = (".nc", ".gcode", ".ngc", ".tap")

DEFAULT_CONFIG: Dict[str, Any] = {
    "catalog_url": "http://127.0.0.1:8090",
    "bbox": None,
    "min_wait_sec": 1.2,
    "max_wait_sec": 8.0,
    "poll_interval_sec": 0.25,
    "stable_sec": 0.7,
    "change_threshold": 1.5,
    "stable_threshold": 0.4,
    "max_consecutive_unchanged": 3,
    "save_if_unchanged": False,
    "save_local_backup": True,
    "bring_ugs_front": True,
    "mode": "disenos",
    "status_filter": "pending",
}


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """Carga la configuración desde JSON mezclándola con los valores por defecto."""
    target = Path(path) if path else DEFAULT_CONFIG_PATH
    cfg = dict(DEFAULT_CONFIG)
    if target.exists():
        try:
            with open(target, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    return cfg


def save_config(cfg: Dict[str, Any], path: Optional[Path] = None) -> Path:
    """Guarda la configuración en JSON UTF-8 y retorna la ruta escrita."""
    target = Path(path) if path else DEFAULT_CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(merged, fh, indent=2, ensure_ascii=False)
    return target


def enable_windows_dpi_awareness() -> None:
    """Activa DPI Awareness por monitor en Windows para evitar desfases de escala."""
    if os.name != "nt":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 (-4) en Windows 10/11
        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass
