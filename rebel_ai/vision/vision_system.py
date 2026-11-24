r"""
rebel_ai.vision.vision_system — junta tudo num loop.
====================================================
Câmara -> detetor YOLO -> cor -> tracker -> desenho/coordenadas. Controla o
ciclo de vida da câmara (release garantido, mesmo em Ctrl+C) e mede FPS.

NENHUMA função aqui comunica com o robô: ROBOT_ENABLED permanece False e
as coordenadas robot_* são apenas calculadas/apresentadas.
"""

from __future__ import annotations

import logging
import time

import cv2
import numpy as np

from .camera import Camera, CameraError
from .calibration import CameraCalibration, get_object_target
from .color import detect_color
from . import config as _cfg
from .config import VisionConfig
from .detector import ObjectDetector
from .objects import BBox, DetectedObject
from .tracker import CentroidTracker

log = logging.getLogger(__name__)

# Cores BGR para desenho (consola/visualização)
_PALETTE = [
    (60, 76, 231), (76, 255, 0), (0, 204, 255), (255, 128, 0),
    (0, 255, 255), (255, 0, 255), (255, 255, 255), (128, 128, 128),
]


class VisionSystem:
    """Pipeline completo de visão. `process_frame` é puro (testável); `run`
    é o loop em tempo real com OpenCV."""

    def __init__(self, config: VisionConfig,
                 calibration: CameraCalibration | None = None,
                 detector: ObjectDetector | None = None) -> None:
        self.config = config
        self.calibration = calibration or CameraCalibration()
        self.tracker = CentroidTracker()
        self.detector = detector          # None => lazy no run()/detect_frame()
        self.objects: dict[int, DetectedObject] = {}
        self._last_fps: float | None = None

        if _cfg.ROBOT_ENABLED:
            # Trava deliberada: nesta fase nada aqui pode mover o robô.
            # Lê-se do módulo no arranque (não no import) para os testes
            # conseguirem simular uma ativação indevida.
            raise RuntimeError("ROBOT_ENABLED deve ser False nesta fase")

    # ------------------------------------------------------------------ #
    # Núcleo puro (usado pelos testes com detector mock)                  #
    # ------------------------------------------------------------------ #
    def process_frame(self, frame: np.ndarray) -> list[DetectedObject]:
        """Um passo do pipeline sobre um frame já capturado.

        1. deteção (YOLO ou mock) -> 2. cor por bbox -> 3. tracker atribui IDs
        -> 4. (se calibrado) converte centros para coordenadas do robô.
        """
        if self.detector is None:
            self.detector = ObjectDetector(self.config)

        deteccoes = self.detector.detect(frame)

        if self.config.color_detection:
            for d in deteccoes:
                d.color = detect_color(frame, d.bbox)

        if self.config.tracking_enabled:
            deteccoes = self.tracker.update(deteccoes)

        # Guarda (só com tracking — o dicionário é para o planeador e exige
        # IDs estáveis) e mapeia para coordenadas do robô — apenas cálculo.
        if self.config.tracking_enabled:
            self.objects = {d.id: d for d in deteccoes}
            for d in deteccoes:
                self._maybe_map_to_robot(d)
        else:
            self.objects = {}
        return deteccoes

    def detect_frame(self, frame: np.ndarray) -> list[DetectedObject]:
        """Atalho para testes/integração: pipeline completo de um frame."""
        return self.process_frame(frame)

    # ------------------------------------------------------------------ #
    # Coordenadas do robô (apenas cálculo + apresentação)                 #
    # ------------------------------------------------------------------ #
    def _maybe_map_to_robot(self, det: DetectedObject) -> None:
        if self.calibration.homography is None:
            return
        from .config import Z_MESA
        try:
            det.robot_x, det.robot_y, det.robot_z = self.calibration.pixel_to_robot(
                det.center_px[0], det.center_px[1], Z_MESA)
        except Exception as exc:
            log.debug("mapeamento falhou para id=%d: %s", det.id, exc)

    def get_target(self, object_id: int) -> dict:
        """Alvo estruturado para o futuro planeador (nunca move o robô)."""
        return get_object_target(object_id, self.objects, self.calibration)

    # ------------------------------------------------------------------ #
    # Loop em tempo real                                                  #
    # ------------------------------------------------------------------ #
    def run(self) -> None:
        """Abre a câmara e processa até 'q' ou Ctrl+C. Release garantido."""
        cam = Camera(self.config.camera_index, self.config.width,
                     self.config.height, self.config.fps)
        try:
            if self.detector is None:
                self.detector = ObjectDetector(self.config)
            log.info("a processar — 'q' para sair")
            frame_count = 0
            while True:
                frame = cam.read()
                if frame is None:
                    log.warning("frame vazio — câmara pode ter sido desligada")
                    break

                frame_count += 1
                skip = self.config.skip_frames
                display = frame
                if skip == 0 or frame_count % (skip + 1) == 1:
                    t0 = time.perf_counter()
                    deteccoes = self.process_frame(frame)
                    dt = time.perf_counter() - t0
                    self._last_fps = (1.0 / dt) if dt > 0 else None
                    display = self._annotate(frame, deteccoes)
                    self._maybe_save(display, frame_count)

                if not self.config.no_display:
                    cv2.imshow("ReBeL Vision", display)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        log.info("'q' premido — a sair")
                        break
        except KeyboardInterrupt:
            log.info("Ctrl+C — a encerrar de forma limpa")
        finally:
            cam.release()
            cv2.destroyAllWindows()
            log.info("câmara libertada (%d objetos no último frame)",
                     len(self.objects))

    # ------------------------------------------------------------------ #
    # Anotação / gravação                                                 #
    # ------------------------------------------------------------------ #
    def _annotate(self, frame: np.ndarray,
                  deteccoes: list[DetectedObject]) -> np.ndarray:
        out = frame.copy()
        for i, d in enumerate(deteccoes):
            color = _PALETTE[d.id % len(_PALETTE)]
            c = d.bbox
            cv2.rectangle(out, (c.x1, c.y1), (c.x2, c.y2), color, 2)

            if self.config.show_labels:
                label = f"#{d.id} {d.cls} {d.color} {d.confidence:.2f}"
                (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX,
                                              0.5, 1)
                y0 = max(c.y1 - 6, th + 2)
                cv2.rectangle(out, (c.x1, y0 - th - 4), (c.x1 + tw + 4, y0),
                              color, -1)
                cv2.putText(out, label, (c.x1 + 2, y0 - 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1,
                            cv2.LINE_AA)
            cv2.circle(out, d.center_px, 3, color, -1)

        if self.config.show_fps and self._last_fps is not None:
            cv2.putText(out, f"FPS: {self._last_fps:.1f}", (10, 24),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2,
                        cv2.LINE_AA)
        return out

    def _maybe_save(self, annotated: np.ndarray, n: int) -> None:
        if not self.config.save_output:
            return
        import os
        os.makedirs("vision_out", exist_ok=True)
        path = os.path.join("vision_out", f"frame_{n:06d}.png")
        cv2.imwrite(path, annotated)
        log.debug("frame guardado: %s", path)


__all__ = ["VisionSystem", "BBox", "CameraError"]
