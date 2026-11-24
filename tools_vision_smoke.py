r"""
Validação end-to-end da visão SEM robô e SEM janela.
====================================================
1. Pipeline completo (detetor real -> cor -> tracker -> alvo) sobre um frame
   sintético com o YOLO real (yolov8n.pt).
2. Um ciclo de captura com a webcam real (sem janela), medindo o tempo.

Corre com:  py tools_vision_smoke.py
Nada disto comunica com o robô (ROBOT_ENABLED=False).
"""

from __future__ import annotations

import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np

from rebel_ai.vision import VisionConfig, VisionSystem, list_available_cameras
from rebel_ai.vision.tests.fixtures import imagem_sinetica


def main() -> int:
    # -- 1. pipeline com YOLO real sobre imagem sintética ------------------ #
    print("== 1. YOLO real + pipeline em imagem sintética ==")
    cfg = VisionConfig(confidence_threshold=0.25)   # baixo: o desenho é abstrato
    vs = VisionSystem(cfg)
    img = imagem_sinetica((0, 0, 255))              # retângulo vermelho
    t0 = time.perf_counter()
    dets = vs.process_frame(img)
    dt = (time.perf_counter() - t0) * 1000
    print(f"   inferência + pipeline: {dt:.0f} ms; {len(dets)} deteção(ões)")
    for d in dets:
        print(f"   #{d.id} {d.cls} conf={d.confidence:.2f} cor={d.color} "
              f"bbox={d.bbox}")
    if not dets:
        print("   (sem deteções — aceitável: retângulo não é um objeto COCO)")

    # -- 2. webcam real, um ciclo de captura -> inferência ----------------- #
    print("== 2. webcam real (1 ciclo, sem janela) ==")
    cams = list_available_cameras(4)
    if not cams:
        print("   nenhuma câmara — salto (opcional)")
        return 0
    idx = cams[0]["index"]
    from rebel_ai.vision.camera import Camera
    with Camera(idx, 640, 480, 30) as cam:
        frame = cam.read()
        if frame is None:
            print("   câmara abriu mas não deu frame")
            return 1
        t0 = time.perf_counter()
        dets = vs.process_frame(frame)
        dt = (time.perf_counter() - t0) * 1000
        print(f"   câmara {idx} ({cam.width}x{cam.height}): "
              f"{dt:.0f} ms; {len(dets)} deteção(ões)")
        for d in dets[:5]:
            print(f"   #{d.id} {d.cls} conf={d.confidence:.2f} cor={d.color} "
                  f"centro={d.center_px}")
    print("OK — nenhum comando enviado ao robô.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
