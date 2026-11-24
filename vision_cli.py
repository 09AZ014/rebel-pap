r"""
vision_cli.py — ponto de entrada da visão do ReBeL.
====================================================
Deteção, cor e tracking em tempo real. Sem movimentos do robô
(ROBOT_ENABLED=False, ver rebel_ai/vision/config.py).

Uso:
    py vision_cli.py --list-cameras
    py vision_cli.py                        # câmara 0, janela OpenCV
    py vision_cli.py --camera 1 --debug
    py vision_cli.py --no-display --save    # grava frames em vision_out/
"""

from __future__ import annotations

import argparse
import logging
import sys

# Consola Windows usa cp1252 por defeito -> forçar UTF-8 (padrão rebel_gestos)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from rebel_ai.vision import VisionConfig, VisionSystem, list_available_cameras  # noqa: E402


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Visão para o ReBeL — deteção, cor e tracking "
                    "(sem mover o robô)")
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--list-cameras", action="store_true")
    ap.add_argument("--camera-width", type=int, default=1280)
    ap.add_argument("--camera-height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--model", default="yolov8n.pt")
    ap.add_argument("--confidence", type=float, default=0.5)
    ap.add_argument("--skip-frames", type=int, default=0)
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--no-display", action="store_true")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--test", action="store_true",
                    help="só valida config e saída (não abre câmara nem modelo)")
    return ap.parse_args()


def main() -> int:
    args = parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.list_cameras:
        cams = list_available_cameras()
        if not cams:
            print("Nenhuma câmara encontrada.")
            return 1
        print("Câmaras disponíveis:")
        for c in cams:
            w, h = c["resolution"]
            print(f"  [{c['index']}] {c['name']} ({w}x{h})")
        return 0

    try:
        config = VisionConfig(
            camera_index=args.camera if args.camera is not None else 0,
            width=args.camera_width,
            height=args.camera_height,
            fps=args.fps,
            model=args.model,
            confidence_threshold=args.confidence,
            skip_frames=args.skip_frames,
            debug=args.debug,
            no_display=args.no_display,
            save_output=args.save,
        )
    except ValueError as exc:
        print(f"[ERRO] config inválida: {exc}")
        return 2

    if args.test:
        print("OK — config válida; ROBOT_ENABLED =", "ativo" if __import__(
            "rebel_ai.vision.config", fromlist=["ROBOT_ENABLED"]).ROBOT_ENABLED
            else "inativo (nenhum comando ao robô)")
        return 0

    try:
        VisionSystem(config).run()
    except Exception as exc:
        logging.getLogger(__name__).exception("falha no sistema de visão: %s", exc)
        print(f"[ERRO] {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
