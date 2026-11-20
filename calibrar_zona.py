"""Calibrador visual de pantalla para seleccionar el área exacta del visor 3D de UGS."""

import tkinter as tk
from pathlib import Path
from typing import Any, Dict, Optional

from bot_core.config import (
    DEFAULT_CONFIG_PATH,
    enable_windows_dpi_awareness,
    load_config,
    save_config,
)
from bot_core.screen_capture import get_virtual_screen_geometry


def select_screen_region(master: Optional[tk.Misc] = None) -> Optional[Dict[str, int]]:
    """Abre un overlay translúcido en pantalla completa para marcar el recorte con el mouse."""
    enable_windows_dpi_awareness()
    geom = get_virtual_screen_geometry()
    v_left = int(geom["left"])
    v_top = int(geom["top"])
    v_width = int(geom["width"])
    v_height = int(geom["height"])

    owns_root = master is None
    if owns_root:
        overlay = tk.Tk()
    else:
        overlay = tk.Toplevel(master)

    result: Dict[str, Optional[Dict[str, int]]] = {"bbox": None}
    state: Dict[str, Any] = {"start_x": 0, "start_y": 0, "rect": None, "label": None}

    overlay.title("Calibrar zona UGS")
    overlay.geometry(f"{v_width}x{v_height}+{v_left}+{v_top}")
    overlay.overrideredirect(True)
    overlay.attributes("-topmost", True)
    try:
        overlay.attributes("-alpha", 0.28)
    except Exception:
        pass
    overlay.configure(bg="#091018", cursor="crosshair")

    canvas = tk.Canvas(
        overlay,
        width=v_width,
        height=v_height,
        bg="#091018",
        highlightthickness=0,
        cursor="crosshair",
    )
    canvas.pack(fill="both", expand=True)

    # Banner superior con instrucciones claras en español
    banner_x = max(20, (v_width // 2))
    canvas.create_rectangle(
        banner_x - 320,
        24,
        banner_x + 320,
        72,
        fill="#0f172a",
        outline="#22c55e",
        width=2,
    )
    canvas.create_text(
        banner_x,
        48,
        text="Arrastra con el mouse sobre el visor 3D de UGS  ·  ESC para cancelar",
        fill="#f8fafc",
        font=("Segoe UI", 12, "bold"),
    )

    def on_press(event: tk.Event) -> None:
        state["start_x"] = event.x
        state["start_y"] = event.y
        if state["rect"] is not None:
            canvas.delete(state["rect"])
        if state["label"] is not None:
            canvas.delete(state["label"])
        state["rect"] = canvas.create_rectangle(
            event.x,
            event.y,
            event.x,
            event.y,
            outline="#22c55e",
            width=3,
            dash=(6, 4),
        )
        state["label"] = canvas.create_text(
            event.x + 8,
            max(16, event.y - 14),
            text="0 x 0 px",
            fill="#86efac",
            anchor="w",
            font=("Consolas", 11, "bold"),
        )

    def on_drag(event: tk.Event) -> None:
        if state["rect"] is None:
            return
        x0, y0 = state["start_x"], state["start_y"]
        x1, y1 = event.x, event.y
        canvas.coords(state["rect"], x0, y0, x1, y1)
        w = abs(x1 - x0)
        h = abs(y1 - y0)
        lx = min(x0, x1) + 6
        ly = max(18, min(y0, y1) - 14)
        canvas.coords(state["label"], lx, ly)
        canvas.itemconfigure(state["label"], text=f"{w} x {h} px")

    def on_release(event: tk.Event) -> None:
        x0, y0 = state["start_x"], state["start_y"]
        x1, y1 = event.x, event.y
        left = min(x0, x1) + v_left
        top = min(y0, y1) + v_top
        width = abs(x1 - x0)
        height = abs(y1 - y0)
        if width >= 20 and height >= 20:
            result["bbox"] = {
                "left": int(left),
                "top": int(top),
                "width": int(width),
                "height": int(height),
            }
        overlay.destroy()

    def on_cancel(_event: Optional[tk.Event] = None) -> None:
        result["bbox"] = None
        overlay.destroy()

    canvas.bind("<ButtonPress-1>", on_press)
    canvas.bind("<B1-Motion>", on_drag)
    canvas.bind("<ButtonRelease-1>", on_release)
    overlay.bind("<Escape>", on_cancel)
    overlay.bind("<Button-3>", on_cancel)

    overlay.focus_force()
    if owns_root:
        overlay.mainloop()
    else:
        overlay.wait_window()
    return result["bbox"]


def run_calibration(
    config_path: Optional[Path] = None,
    master: Optional[tk.Misc] = None,
) -> Optional[Dict[str, int]]:
    """Ejecuta el selector visual y guarda la zona resultante en config_autocaptura.json."""
    target_cfg = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    bbox = select_screen_region(master=master)
    if bbox is None:
        return None
    cfg = load_config(target_cfg)
    cfg["bbox"] = bbox
    save_config(cfg, target_cfg)
    return bbox


if __name__ == "__main__":
    selected = run_calibration()
    if selected:
        print(f"Zona UGS guardada en {DEFAULT_CONFIG_PATH}: {selected}")
    else:
        print("Calibración cancelada sin cambios.")
