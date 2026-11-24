r"""
rebel_ai.vision.calibration — pixel (câmara) -> coordenada do robô.
===================================================================
Homografia 2D (mesa plana): >=4 pares (x_px, y_px) <-> (x_robot, y_robot)
medidos movendo o TCP sobre pontos marcados e lendo o pixel correspondente.
NÃO assumir 1 px = 1 mm. O z é fixo nesta v1 (Z_MESA).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

log = logging.getLogger(__name__)


@dataclass
class CameraCalibration:
    """Homografia câmara->robô + conversão de alvos. Sem calibração, falha
    de forma explícita (RuntimeError) — nunca devolve coordenadas inventadas."""
    homography: Optional[np.ndarray] = None   # 3x3, cv2.findHomography

    # ------------------------------------------------------------------ #
    def load_from_points(self, pixel_pts: list[tuple[float, float]],
                         robot_pts: list[tuple[float, float]]) -> None:
        """Calcula a homografia a partir de >= 4 pares correspondentes."""
        if len(pixel_pts) != len(robot_pts):
            raise ValueError(
                f"nº de pontos difere: {len(pixel_pts)} px vs {len(robot_pts)} robô")
        if len(pixel_pts) < 4:
            raise ValueError("homografia exige >= 4 pares de pontos")
        H, status = cv2.findHomography(
            np.array(pixel_pts, dtype="float32"),
            np.array(robot_pts, dtype="float32"),
        )
        if H is None:
            raise ValueError("cv2.findHomography falhou (pontos colineares?)")
        if status is not None and status.sum() < 4:
            raise ValueError("menos de 4 inliers — pontos não correspondem")
        # Guarda contra matrizes degeneradas (pontos colineares): o OpenCV
        # pode devolver uma H lixada sem erro — valida por reprojeção.
        proj = cv2.perspectiveTransform(
            np.array(pixel_pts, dtype="float32").reshape(-1, 1, 2), H
        ).reshape(-1, 2)
        err = float(np.linalg.norm(
            proj - np.array(robot_pts, dtype="float32"), axis=1).mean())
        if err > 1e-3 * max(1.0, float(np.linalg.norm(
                np.array(robot_pts, dtype="float32"), axis=1).mean())):
            raise ValueError(
                f"homografia degenerada (erro de reprojeção {err:.2f}) — "
                "verifica se os pontos não são colineares e correspondem bem")
        self.homography = H
        log.info("homografia calibrada (%d pares, %d inliers)",
                 len(pixel_pts), int(status.sum()) if status is not None else -1)

    # ------------------------------------------------------------------ #
    def pixel_to_robot(self, x_px: float, y_px: float,
                       z_robot: float) -> tuple[float, float, float]:
        """Converte um ponto da imagem para (x, y, z) do robô (mesa plana)."""
        if self.homography is None:
            raise RuntimeError("calibração ainda não carregada")
        pt = cv2.perspectiveTransform(
            np.array([[[x_px, y_px]]], dtype="float32"), self.homography
        )[0][0]
        return float(pt[0]), float(pt[1]), float(z_robot)


def get_object_target(object_id: int, objetos: dict[int, "DetectedObject"],
                      calib: Optional[CameraCalibration]) -> dict:
    """Alvo estruturado para o planeador do ReBeL (sem enviar nada ao robô)."""
    obj = objetos.get(object_id)
    if obj is None:
        raise KeyError(f"objeto {object_id} não encontrado")

    px, py = obj.center_px
    alvo: dict = {
        "object_id": obj.id,
        "class": obj.cls,
        "color": obj.color,
        "camera_x": px,
        "camera_y": py,
        "robot_x": None,
        "robot_y": None,
        "robot_z": None,
        "angle": None,
    }
    if calib is not None and calib.homography is not None:
        # z fixo nesta v1 (mesa plana); ROBOT_ENABLED=False garante que isto
        # nunca se converte em movimento.
        from .config import Z_MESA, ROBOT_ENABLED
        assert not ROBOT_ENABLED, "movimento do robô não permitido nesta fase"
        rx, ry, rz = calib.pixel_to_robot(px, py, Z_MESA)
        alvo["robot_x"], alvo["robot_y"], alvo["robot_z"] = rx, ry, rz
    return alvo
