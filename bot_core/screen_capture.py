"""Captura de regiones de pantalla y comparación visual entre fotogramas."""

import base64
import ctypes
import io
import os
import subprocess
from typing import Any, Dict, Optional, Tuple

from PIL import Image, ImageChops, ImageGrab, ImageStat

try:
    import mss
except ImportError:  # pragma: no cover - respaldo en entornos sin mss
    mss = None

try:
    import numpy as np
except ImportError:  # pragma: no cover - respaldo sin numpy
    np = None


def validate_bbox(bbox: Optional[Dict[str, Any]]) -> Tuple[int, int, int, int]:
    """Valida el diccionario bbox y retorna (left, top, width, height) enteros."""
    if not isinstance(bbox, dict):
        raise ValueError("No hay zona de recorte calibrada (bbox es None).")
    try:
        left = int(bbox["left"])
        top = int(bbox["top"])
        width = int(bbox["width"])
        height = int(bbox["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Zona de recorte inválida: {bbox}") from exc

    if width <= 0 or height <= 0:
        raise ValueError(f"El ancho y alto deben ser mayores a 0 (recibido {width}x{height}).")
    return left, top, width, height


def get_virtual_screen_geometry() -> Dict[str, int]:
    """Retorna el área virtual completa (soporta 1 o varios monitores)."""
    if mss is not None:
        try:
            with mss.mss() as sct:
                mon = sct.monitors[0]
                return {
                    "left": int(mon["left"]),
                    "top": int(mon["top"]),
                    "width": int(mon["width"]),
                    "height": int(mon["height"]),
                }
        except Exception:
            pass

    if os.name == "nt":
        try:
            user32 = ctypes.windll.user32
            return {
                "left": int(user32.GetSystemMetrics(76)),    # SM_XVIRTUALSCREEN
                "top": int(user32.GetSystemMetrics(77)),     # SM_YVIRTUALSCREEN
                "width": int(user32.GetSystemMetrics(78)),   # SM_CXVIRTUALSCREEN
                "height": int(user32.GetSystemMetrics(79)),  # SM_CYVIRTUALSCREEN
            }
        except Exception:
            pass

    try:
        import tkinter as tk

        tmp = tk.Tk()
        tmp.withdraw()
        w = tmp.winfo_screenwidth()
        h = tmp.winfo_screenheight()
        tmp.destroy()
        return {"left": 0, "top": 0, "width": int(w), "height": int(h)}
    except Exception:
        return {"left": 0, "top": 0, "width": 1920, "height": 1080}


def capture_region(bbox: Dict[str, Any]) -> Image.Image:
    """Captura la región exacta en RGB usando mss o respaldos multiplataforma."""
    left, top, width, height = validate_bbox(bbox)

    if mss is not None:
        with mss.mss() as sct:
            mon = {"left": left, "top": top, "width": width, "height": height}
            raw = sct.grab(mon)
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    if os.name == "nt":
        return ImageGrab.grab(
            bbox=(left, top, left + width, top + height),
            all_screens=True,
        ).convert("RGB")

    # Respaldo en Linux cuando mss no está instalado
    try:
        png_bytes = subprocess.check_output(
            ["maim", "-f", "png", "-g", f"{width}x{height}+{left}+{top}"],
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return Image.open(io.BytesIO(png_bytes)).convert("RGB")
    except Exception:
        return ImageGrab.grab(bbox=(left, top, left + width, top + height)).convert("RGB")


def compute_mean_diff(img_a: Image.Image, img_b: Image.Image) -> float:
    """Calcula la diferencia media absoluta en escala de grises (0.0 a 255.0)."""
    resample = getattr(Image, "Resampling", Image).BILINEAR
    gray_a = img_a.convert("L").resize((256, 256), resample)
    gray_b = img_b.convert("L").resize((256, 256), resample)

    if np is not None:
        arr_a = np.asarray(gray_a, dtype=np.int16)
        arr_b = np.asarray(gray_b, dtype=np.int16)
        return float(np.abs(arr_a - arr_b).mean())

    diff_img = ImageChops.difference(gray_a, gray_b)
    return float(ImageStat.Stat(diff_img).mean[0])


def image_to_base64_png(img: Image.Image) -> str:
    """Codifica una imagen PIL a Data URL PNG base64 lista para CatalogoCNC."""
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"
