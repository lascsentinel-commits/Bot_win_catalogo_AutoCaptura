"""Pruebas automáticas end-to-end del bot usando un servidor CatalogoCNC simulado."""

import base64
import copy
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageDraw

from bot_core.catalog_client import CatalogClient
from bot_core.config import DEFAULT_CONFIG
from bot_core.runner import AutoCaptureRunner


class MockCatalogState:
    def __init__(self, collections):
        self.lock = threading.Lock()
        self.collections = copy.deepcopy(collections)
        self.opened_files = []
        self.saved_captures = []
        self.sync_calls = 0

    def build_collections_response(self, filter_type="active", status_filter="all"):
        with self.lock:
            out_cols = []
            total_designs = 0
            updated_cnt = 0
            pending_cnt = 0
            total_folders = 0
            for col in self.collections:
                c_copy = {
                    "id": col["id"],
                    "title": col["title"],
                    "folders": [],
                }
                for folder in col["folders"]:
                    f_copy = {
                        "folder_id": folder["folder_id"],
                        "name": folder["name"],
                        "folder_path": folder["folder_path"],
                        "designs": [],
                    }
                    for des in folder["designs"]:
                        is_up = bool(des.get("is_updated"))
                        if is_up:
                            updated_cnt += 1
                        else:
                            pending_cnt += 1
                        if status_filter == "pending" and is_up:
                            continue
                        if status_filter == "updated" and not is_up:
                            continue
                        f_copy["designs"].append(copy.deepcopy(des))
                        total_designs += 1
                    if f_copy["designs"] or status_filter == "all":
                        c_copy["folders"].append(f_copy)
                        total_folders += 1
                out_cols.append(c_copy)
            return {
                "collections": out_cols,
                "total_folders": total_folders,
                "total_designs": total_designs,
                "updated_designs_count": updated_cnt,
                "pending_designs_count": pending_cnt,
            }

    def mark_updated(self, design_id, file_id):
        with self.lock:
            for col in self.collections:
                for folder in col["folders"]:
                    for des in folder["designs"]:
                        if des["id"] == design_id:
                            des["is_updated"] = True
                            for var in des.get("variants", []):
                                if var.get("file_id") == file_id:
                                    var["is_updated"] = True


def start_mock_server(state: MockCatalogState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send_json(self, code, payload):
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            from urllib.parse import parse_qs, urlparse

            parsed = urlparse(self.path)
            if parsed.path == "/api/collections":
                qs = parse_qs(parsed.query)
                ft = qs.get("filter_type", ["active"])[0]
                sf = qs.get("status_filter", ["all"])[0]
                self._send_json(200, state.build_collections_response(ft, sf))
                return
            self._send_json(404, {"detail": "not found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

            if self.path == "/api/open-ugs":
                fp = body["file_path"]
                with state.lock:
                    state.opened_files.append(fp)
                self._send_json(200, {"success": True, "message": f"Abriendo {fp}"})
                return

            if self.path == "/api/save-clipboard-capture":
                b64 = body["image_base64"]
                assert b64.startswith("data:image/png;base64,")
                png_bytes = base64.b64decode(b64.split(",", 1)[1])
                img = Image.open(io.BytesIO(png_bytes))
                img.verify()
                with state.lock:
                    state.saved_captures.append(body)
                state.mark_updated(body["design_id"], body.get("file_id"))
                self._send_json(200, {"success": True, "synced_to_folder": True})
                return

            if self.path == "/api/sync-windows-previews":
                with state.lock:
                    state.sync_calls += 1
                self._send_json(200, {"success": True, "message": "Sincronizado"})
                return

            self._send_json(404, {"detail": "not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_port}"


def make_design_image(color):
    img = Image.new("RGB", (320, 240), color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 280, 200], outline=(255, 255, 255), width=6)
    return img


def sample_collections():
    return [
        {
            "id": "ambar",
            "title": "AMBAR DEL SUR",
            "folders": [
                {
                    "folder_id": "f1",
                    "name": "1 ARBOL",
                    "folder_path": r"C:\CNC\1 ARBOL",
                    "designs": [
                        {
                            "id": "d_arbol",
                            "name": "Arbol Clasico",
                            "folder_path": r"C:\CNC\1 ARBOL",
                            "is_updated": False,
                            "primary_file": {
                                "file_id": "v_arbol_nc",
                                "name": "arbol.nc",
                                "path": r"C:\CNC\1 ARBOL\arbol.nc",
                                "folder_path": r"C:\CNC\1 ARBOL",
                                "ext": ".nc",
                                "is_updated": False,
                            },
                            "variants": [
                                {
                                    "file_id": "v_arbol_nc",
                                    "name": "arbol.nc",
                                    "path": r"C:\CNC\1 ARBOL\arbol.nc",
                                    "folder_path": r"C:\CNC\1 ARBOL",
                                    "ext": ".nc",
                                    "is_updated": False,
                                },
                                {
                                    "file_id": "v_arbol_c2d",
                                    "name": "arbol.c2d",
                                    "path": r"C:\CNC\1 ARBOL\arbol.c2d",
                                    "folder_path": r"C:\CNC\1 ARBOL",
                                    "ext": ".c2d",
                                    "is_updated": False,
                                },
                            ],
                        },
                        {
                            "id": "d_mariposa",
                            "name": "Mariposa",
                            "folder_path": r"C:\CNC\2 MARIPOSA",
                            "is_updated": False,
                            "primary_file": {
                                "file_id": "v_mari_c2d",
                                "name": "mariposa.c2d",
                                "path": r"C:\CNC\2 MARIPOSA\mariposa.c2d",
                                "folder_path": r"C:\CNC\2 MARIPOSA",
                                "ext": ".c2d",
                                "is_updated": False,
                            },
                            "variants": [
                                {
                                    "file_id": "v_mari_c2d",
                                    "name": "mariposa.c2d",
                                    "path": r"C:\CNC\2 MARIPOSA\mariposa.c2d",
                                    "folder_path": r"C:\CNC\2 MARIPOSA",
                                    "ext": ".c2d",
                                    "is_updated": False,
                                },
                                {
                                    "file_id": "v_mari_nc",
                                    "name": "mariposa_b3.nc",
                                    "path": r"C:\CNC\2 MARIPOSA\mariposa_b3.nc",
                                    "folder_path": r"C:\CNC\2 MARIPOSA",
                                    "ext": ".nc",
                                    "is_updated": False,
                                },
                            ],
                        },
                        {
                            "id": "d_solo_c2d",
                            "name": "Solo Vector C2D",
                            "folder_path": r"C:\CNC\3 SOLO_C2D",
                            "is_updated": False,
                            "primary_file": {
                                "file_id": "v_solo_c2d",
                                "name": "solo.c2d",
                                "path": r"C:\CNC\3 SOLO_C2D\solo.c2d",
                                "folder_path": r"C:\CNC\3 SOLO_C2D",
                                "ext": ".c2d",
                                "is_updated": False,
                            },
                            "variants": [
                                {
                                    "file_id": "v_solo_c2d",
                                    "name": "solo.c2d",
                                    "path": r"C:\CNC\3 SOLO_C2D\solo.c2d",
                                    "folder_path": r"C:\CNC\3 SOLO_C2D",
                                    "ext": ".c2d",
                                    "is_updated": False,
                                }
                            ],
                        },
                    ],
                }
            ],
        }
    ]


class BotE2ETests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)
        self.base_cfg = dict(DEFAULT_CONFIG)
        self.base_cfg.update(
            {
                "bbox": {"left": 100, "top": 100, "width": 320, "height": 240},
                "min_wait_sec": 0.1,
                "max_wait_sec": 0.6,
                "poll_interval_sec": 0.05,
                "stable_sec": 0.1,
                "change_threshold": 5.0,
                "stable_threshold": 0.5,
                "max_consecutive_unchanged": 2,
                "bring_ugs_front": False,
            }
        )

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_filters_non_ugs_and_captures_designs_end_to_end(self):
        state = MockCatalogState(sample_collections())
        server, url = start_mock_server(state)
        try:
            cfg = dict(self.base_cfg, catalog_url=url, mode="disenos", status_filter="pending")
            palette = {
                r"C:\CNC\1 ARBOL\arbol.nc": (200, 40, 40),
                r"C:\CNC\2 MARIPOSA\mariposa_b3.nc": (30, 180, 90),
            }

            def fake_capture(_bbox):
                if not state.opened_files:
                    return make_design_image((15, 20, 30))
                last_path = state.opened_files[-1]
                return make_design_image(palette.get(last_path, (100, 100, 100)))

            runner = AutoCaptureRunner(
                cfg,
                client=CatalogClient(url),
                capture_fn=fake_capture,
                sleep_fn=lambda _: None,
                progress_path=self.tmp / "progreso.json",
                log_path=self.tmp / "autocaptura.log",
                backup_dir=self.tmp / "capturas_backup",
            )
            summary = runner.run(sync_at_end=True)

            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["captured"], 2)
            self.assertEqual(summary["skipped_non_ugs"], 1)
            self.assertEqual(summary["errors"], 0)
            self.assertEqual(summary["stopped_reason"], "completed")
            self.assertEqual(state.sync_calls, 1)
            self.assertEqual(
                [c["file_path"] for c in state.saved_captures],
                [r"C:\CNC\1 ARBOL\arbol.nc", r"C:\CNC\2 MARIPOSA\mariposa_b3.nc"],
            )
            self.assertEqual(len(list((self.tmp / "capturas_backup").glob("*.png"))), 2)
        finally:
            server.shutdown()
            server.server_close()

    def test_resume_skips_completed_items(self):
        cols = sample_collections()
        state = MockCatalogState(cols)
        server, url = start_mock_server(state)
        try:
            cfg = dict(self.base_cfg, catalog_url=url, mode="disenos", status_filter="all")
            idx_colors = [(10, 10, 10), (220, 90, 20), (40, 110, 240), (150, 20, 180)]

            def fake_capture(_bbox):
                return make_design_image(idx_colors[min(len(state.opened_files), len(idx_colors) - 1)])

            prog_path = self.tmp / "progreso.json"
            runner1 = AutoCaptureRunner(
                cfg,
                client=CatalogClient(url),
                capture_fn=fake_capture,
                sleep_fn=lambda _: None,
                progress_path=prog_path,
                log_path=self.tmp / "autocaptura.log",
                backup_dir=self.tmp / "capturas_backup",
            )
            sum1 = runner1.run()
            self.assertEqual(sum1["captured"], 2)

            # Agregar un diseño nuevo .nc y verificar que solo captura el nuevo al reanudar
            with state.lock:
                state.collections[0]["folders"][0]["designs"].append(
                    {
                        "id": "d_estrella",
                        "name": "Estrella",
                        "folder_path": r"C:\CNC\4 ESTRELLA",
                        "is_updated": False,
                        "primary_file": {
                            "file_id": "v_estrella_nc",
                            "name": "estrella.nc",
                            "path": r"C:\CNC\4 ESTRELLA\estrella.nc",
                            "folder_path": r"C:\CNC\4 ESTRELLA",
                            "ext": ".nc",
                            "is_updated": False,
                        },
                        "variants": [],
                    }
                )

            runner2 = AutoCaptureRunner(
                cfg,
                client=CatalogClient(url),
                capture_fn=fake_capture,
                sleep_fn=lambda _: None,
                progress_path=prog_path,
                log_path=self.tmp / "autocaptura.log",
                backup_dir=self.tmp / "capturas_backup",
            )
            sum2 = runner2.run()
            self.assertEqual(sum2["skipped_done"], 2)
            self.assertEqual(sum2["captured"], 1)
            self.assertEqual(state.saved_captures[-1]["design_id"], "d_estrella")
        finally:
            server.shutdown()
            server.server_close()

    def test_variants_mode_captures_multiple_nc_variants(self):
        cols = [
            {
                "id": "guissel",
                "title": "GUISSEL",
                "folders": [
                    {
                        "folder_id": "fg1",
                        "name": "LOTES",
                        "folder_path": r"C:\CNC\LOTES",
                        "designs": [
                            {
                                "id": "d_lote",
                                "name": "Corazon",
                                "folder_path": r"C:\CNC\LOTES",
                                "is_updated": False,
                                "primary_file": {
                                    "file_id": "f_nc_1",
                                    "name": "corazon_b2.nc",
                                    "path": r"C:\CNC\LOTES\corazon_b2.nc",
                                    "ext": ".nc",
                                    "is_updated": False,
                                },
                                "variants": [
                                    {
                                        "file_id": "f_nc_1",
                                        "name": "corazon_b2.nc",
                                        "path": r"C:\CNC\LOTES\corazon_b2.nc",
                                        "ext": ".nc",
                                        "is_updated": False,
                                    },
                                    {
                                        "file_id": "f_nc_2",
                                        "name": "corazon_b3.nc",
                                        "path": r"C:\CNC\LOTES\corazon_b3.nc",
                                        "ext": ".nc",
                                        "is_updated": False,
                                    },
                                    {
                                        "file_id": "f_dxf",
                                        "name": "corazon.dxf",
                                        "path": r"C:\CNC\LOTES\corazon.dxf",
                                        "ext": ".dxf",
                                        "is_updated": False,
                                    },
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
        state = MockCatalogState(cols)
        server, url = start_mock_server(state)
        try:
            cfg = dict(self.base_cfg, catalog_url=url, mode="variantes", status_filter="pending")
            colors = [(20, 20, 20), (240, 200, 40), (40, 200, 220)]

            def fake_capture(_bbox):
                return make_design_image(colors[min(len(state.opened_files), len(colors) - 1)])

            runner = AutoCaptureRunner(
                cfg,
                client=CatalogClient(url),
                capture_fn=fake_capture,
                sleep_fn=lambda _: None,
                progress_path=self.tmp / "progreso.json",
                log_path=self.tmp / "autocaptura.log",
                backup_dir=self.tmp / "capturas_backup",
            )
            summary = runner.run()
            self.assertEqual(summary["captured"], 2)
            self.assertEqual(summary["skipped_non_ugs"], 1)
            self.assertEqual([c["file_id"] for c in state.saved_captures], ["f_nc_1", "f_nc_2"])
        finally:
            server.shutdown()
            server.server_close()

    def test_circuit_breaker_stops_when_ugs_frozen(self):
        state = MockCatalogState(sample_collections())
        server, url = start_mock_server(state)
        try:
            cfg = dict(
                self.base_cfg,
                catalog_url=url,
                mode="disenos",
                status_filter="pending",
                max_consecutive_unchanged=2,
                save_if_unchanged=False,
            )
            frozen = make_design_image((45, 55, 65))
            runner = AutoCaptureRunner(
                cfg,
                client=CatalogClient(url),
                capture_fn=lambda _bbox: frozen.copy(),
                sleep_fn=lambda _: None,
                progress_path=self.tmp / "progreso.json",
                log_path=self.tmp / "autocaptura.log",
                backup_dir=self.tmp / "capturas_backup",
            )
            summary = runner.run()
            self.assertEqual(summary["captured"], 0)
            self.assertEqual(summary["unchanged"], 2)
            self.assertEqual(summary["stopped_reason"], "circuit_breaker_no_change")
            self.assertEqual(len(state.saved_captures), 0)
        finally:
            server.shutdown()
            server.server_close()

    def test_cli_help_runs_cleanly(self):
        cli_path = Path(__file__).resolve().parent.parent / "bot_autocaptura.py"
        proc = subprocess.run([sys.executable, str(cli_path), "--help"], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("--calibrar", proc.stdout)
        self.assertIn("--iniciar", proc.stdout)


if __name__ == "__main__":
    unittest.main()
