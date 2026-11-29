"""Cliente REST para interactuar con el backend local de CatalogoCNC."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

from bot_core.config import UGS_EXTENSIONS


@dataclass
class CaptureItem:
    """Representa una unidad de diseño o variante lista para abrir y capturar en UGS."""

    item_key: str
    design_id: str
    file_id: str
    design_name: str
    file_name: str
    file_path: str
    folder_path: str
    collection: str
    folder_name: str
    is_updated: bool


def _is_ugs_file(file_info: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(file_info, dict):
        return False
    ext = str(file_info.get("ext") or "").lower()
    if not ext:
        name = str(file_info.get("path") or file_info.get("name") or "").lower()
        return name.endswith(UGS_EXTENSIONS)
    return ext in UGS_EXTENSIONS


def _pick_ugs_variant_for_design(design: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    primary = design.get("primary_file")
    if _is_ugs_file(primary):
        return primary
    for var in design.get("variants", []) or []:
        if _is_ugs_file(var):
            return var
    return None


class CatalogClient:
    """Cliente HTTP para consultar colecciones, abrir en UGS y guardar capturas."""

    def __init__(self, base_url: str = "http://127.0.0.1:8090", timeout: float = 15.0):
        parsed = urlparse((base_url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"URL base inválida o esquema no permitido: {base_url!r}")
        self.base_url = base_url.strip().rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def check_connection(self) -> Dict[str, Any]:
        """Verifica conexión con CatalogoCNC y retorna conteos globales."""
        resp = self.session.get(
            f"{self.base_url}/api/collections",
            params={"filter_type": "active", "status_filter": "all"},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        return {
            "total_folders": int(data.get("total_folders", 0)),
            "total_designs": int(data.get("total_designs", 0)),
            "updated_designs_count": int(data.get("updated_designs_count", 0)),
            "pending_designs_count": int(data.get("pending_designs_count", 0)),
        }

    def fetch_items(
        self,
        mode: str = "disenos",
        status_filter: str = "pending",
    ) -> Tuple[List[CaptureItem], List[Dict[str, Any]]]:
        """Obtiene elementos compatibles con UGS y reporta archivos omitidos (.c2d/.dxf)."""
        if mode not in ("disenos", "variantes"):
            raise ValueError(f"Modo no soportado: {mode}")

        resp = self.session.get(
            f"{self.base_url}/api/collections",
            params={"filter_type": "active", "status_filter": status_filter},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        payload = resp.json()

        items: List[CaptureItem] = []
        skipped_non_ugs: List[Dict[str, Any]] = []

        for col in payload.get("collections", []) or []:
            col_title = str(col.get("title") or col.get("id") or "")
            for folder in col.get("folders", []) or []:
                folder_name = str(folder.get("name") or "")
                for des in folder.get("designs", []) or []:
                    design_id = str(des.get("id") or "")
                    design_name = str(des.get("name") or design_id)
                    design_folder = str(des.get("folder_path") or folder.get("folder_path") or "")

                    if mode == "disenos":
                        chosen = _pick_ugs_variant_for_design(des)
                        if not chosen or not chosen.get("path"):
                            skipped_non_ugs.append(
                                {
                                    "design_id": design_id,
                                    "design_name": design_name,
                                    "reason": "sin archivos compatibles UGS (.nc/.gcode/.ngc/.tap)",
                                }
                            )
                            continue
                        file_id = str(chosen.get("file_id") or design_id)
                        items.append(
                            CaptureItem(
                                item_key=f"design:{design_id}",
                                design_id=design_id,
                                file_id=file_id,
                                design_name=design_name,
                                file_name=str(chosen.get("name") or ""),
                                file_path=str(chosen.get("path") or ""),
                                folder_path=str(chosen.get("folder_path") or design_folder),
                                collection=col_title,
                                folder_name=folder_name,
                                is_updated=bool(des.get("is_updated")),
                            )
                        )
                    else:
                        variants = des.get("variants", []) or []
                        for var in variants:
                            if not _is_ugs_file(var) or not var.get("path"):
                                skipped_non_ugs.append(
                                    {
                                        "design_id": design_id,
                                        "design_name": design_name,
                                        "file_name": str((var or {}).get("name") or ""),
                                        "reason": f"extensión no compatible UGS ({(var or {}).get('ext')})",
                                    }
                                )
                                continue
                            if status_filter == "pending" and bool(var.get("is_updated")):
                                continue
                            file_id = str(var.get("file_id") or "")
                            items.append(
                                CaptureItem(
                                    item_key=f"file:{file_id}",
                                    design_id=design_id,
                                    file_id=file_id,
                                    design_name=design_name,
                                    file_name=str(var.get("name") or ""),
                                    file_path=str(var.get("path") or ""),
                                    folder_path=str(var.get("folder_path") or design_folder),
                                    collection=col_title,
                                    folder_name=folder_name,
                                    is_updated=bool(var.get("is_updated")),
                                )
                            )

        return items, skipped_non_ugs

    def open_in_ugs(self, file_path: str) -> Dict[str, Any]:
        """Solicita al servidor CatalogoCNC abrir el archivo en UGS."""
        resp = self.session.post(
            f"{self.base_url}/api/open-ugs",
            json={"file_path": file_path},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def save_capture(self, item: CaptureItem, image_base64: str) -> Dict[str, Any]:
        """Envía la captura PNG en base64 a /api/save-clipboard-capture."""
        resp = self.session.post(
            f"{self.base_url}/api/save-clipboard-capture",
            json={
                "design_id": item.design_id,
                "file_id": item.file_id,
                "folder_path": item.folder_path,
                "file_path": item.file_path,
                "image_base64": image_base64,
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def sync_windows_previews(self) -> Dict[str, Any]:
        """Solicita sincronizar todas las fotos hacia las carpetas de Windows Explorer."""
        resp = self.session.post(
            f"{self.base_url}/api/sync-windows-previews",
            timeout=max(self.timeout, 60.0),
        )
        resp.raise_for_status()
        return resp.json()
