"""Interfaz de línea de comandos (CLI) para Bot AutoCaptura CatalogoCNC + UGS."""

import argparse
import sys
from pathlib import Path

from bot_core.catalog_client import CatalogClient
from bot_core.config import (
    DEFAULT_CONFIG_PATH,
    enable_windows_dpi_awareness,
    load_config,
    save_config,
)
from bot_core.runner import AutoCaptureRunner
from bot_core.screen_capture import capture_region
from calibrar_zona import run_calibration


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Bot de autocaptura visual CatalogoCNC + Universal Gcode Sender (UGS)"
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="Ruta a config_autocaptura.json")
    parser.add_argument("--url", help="URL del servidor CatalogoCNC (ej. http://127.0.0.1:8090)")
    parser.add_argument("--calibrar", action="store_true", help="Abre el selector visual de zona UGS y guarda config")
    parser.add_argument("--probar-recorte", action="store_true", help="Captura 1 imagen de prueba de la zona calibrada")
    parser.add_argument("--probar-uno", action="store_true", help="Ejecuta el flujo completo solo para 1 diseño pendiente")
    parser.add_argument("--iniciar", action="store_true", help="Inicia la autocaptura automática para la cola pendiente")
    parser.add_argument("--modo", choices=["disenos", "variantes"], help="Capturar por diseño o cada variante .nc")
    parser.add_argument("--filtro", choices=["pending", "all"], help="Solo pendientes rojos o todos")
    parser.add_argument("--limite", type=int, help="Cantidad máxima de elementos a procesar en esta corrida")
    parser.add_argument("--min-espera", type=float, help="Espera mínima tras abrir en UGS (segundos)")
    parser.add_argument("--max-espera", type=float, help="Espera máxima esperando cambio visual (segundos)")
    parser.add_argument("--guardar-sin-cambio", action="store_true", help="Guardar aunque UGS no haya cambiado visualmente")
    parser.add_argument("--ignorar-progreso", action="store_true", help="No saltar elementos guardados en progreso.json")
    parser.add_argument("--sincronizar-explorer", action="store_true", help="Sincronizar fotos al Explorador al terminar")
    parser.add_argument("--reset-progreso", action="store_true", help="Reinicia progreso.json antes de ejecutar")
    return parser


def main() -> int:
    enable_windows_dpi_awareness()
    parser = build_parser()
    args = parser.parse_args()
    cfg_path = Path(args.config)
    cfg = load_config(cfg_path)

    if args.url:
        cfg["catalog_url"] = args.url
    if args.modo:
        cfg["mode"] = args.modo
    if args.filtro:
        cfg["status_filter"] = args.filtro
    if args.min_espera is not None:
        cfg["min_wait_sec"] = args.min_espera
    if args.max_espera is not None:
        cfg["max_wait_sec"] = args.max_espera
    if args.guardar_sin_cambio:
        cfg["save_if_unchanged"] = True

    if args.calibrar:
        bbox = run_calibration(config_path=cfg_path)
        if not bbox:
            print("Calibración cancelada.")
            return 1
        cfg["bbox"] = bbox
        save_config(cfg, cfg_path)
        print(f"Zona calibrada: {bbox}")
        if not (args.probar_recorte or args.probar_uno or args.iniciar):
            return 0

    if args.probar_recorte:
        img = capture_region(cfg.get("bbox"))
        out = cfg_path.parent / "capturas_backup" / "_prueba_recorte.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out, format="PNG")
        print(f"Recorte de prueba guardado en: {out} ({img.size[0]}x{img.size[1]})")
        if not (args.probar_uno or args.iniciar):
            return 0

    if args.reset_progreso:
        AutoCaptureRunner(cfg).reset_progress()
        print("progreso.json reiniciado.")
        if not (args.probar_uno or args.iniciar):
            return 0

    if args.probar_uno or args.iniciar:
        save_config(cfg, cfg_path)
        client = CatalogClient(base_url=str(cfg["catalog_url"]))
        info = client.check_connection()
        print(
            f"Conectado a CatalogoCNC: {info['total_designs']} diseños totales "
            f"({info['pending_designs_count']} pendientes rojos, {info['updated_designs_count']} listos verdes)."
        )
        limit = 1 if args.probar_uno else args.limite
        runner = AutoCaptureRunner(cfg, client=client, on_log=print)
        summary = runner.run(
            limit=limit,
            ignore_progress=args.ignorar_progreso,
            sync_at_end=args.sincronizar_explorer,
        )
        print(f"Resultado final: {summary}")
        return 0 if summary["errors"] == 0 else 2

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
