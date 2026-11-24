r"""
rebel_ai.vision.color — cor predominante de um objeto em HSV.
=============================================================
Faixas HSV na convenção OpenCV (H: 0-179, S/V: 0-255). O vermelho dá a volta
ao 0/179, por isso tem duas faixas. "castanho" fica em TODO: sobrepõe-se ao
laranja com baixa S/V — afinar com fotos reais em vez de adivinhar.
"""

from __future__ import annotations

import cv2
import numpy as np

from .objects import BBox

# (lower, upper) por cor; contagem de píxeis decide a cor vencedora.
COLOR_RANGES_HSV: dict[str, list[tuple[tuple[int, int, int], tuple[int, int, int]]]] = {
    "vermelho": [((0, 70, 50), (10, 255, 255)), ((170, 70, 50), (179, 255, 255))],
    "laranja":  [((11, 70, 50), (25, 255, 255))],
    "amarelo":  [((26, 70, 50), (35, 255, 255))],
    "verde":    [((36, 50, 50), (85, 255, 255))],
    "azul":     [((86, 50, 50), (130, 255, 255))],
    "roxo":     [((131, 50, 50), (160, 255, 255))],
    "branco":   [((0, 0, 200), (179, 30, 255))],
    "preto":    [((0, 0, 0), (179, 255, 40))],
    "cinzento": [((0, 0, 40), (179, 30, 200))],
    # TODO("castanho"): afinar com fotos reais (laranja escuro/baixo S/V).
}

# Abaixo desta fração de píxeis dentro do bbox, a cor não é fiável.
MIN_COLOR_FRACTION = 0.15


def detect_color(frame_bgr: np.ndarray, bbox: BBox) -> str:
    """Cor predominante no bbox por contagem de píxeis em HSV.

    Recorta a ROI (clampada à imagem), conta píxeis por faixa e devolve a cor
    com mais píxeis, ou "desconhecida" se nenhula faixa for representativa.
    """
    h_img, w_img = frame_bgr.shape[:2]
    c = bbox.clamped(w_img, h_img)
    if c.width <= 0 or c.height <= 0:
        return "desconhecida"

    roi = frame_bgr[c.y1:c.y2, c.x1:c.x2]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

    melhor_cor, melhor_contagem = "desconhecida", 0
    for nome, faixas in COLOR_RANGES_HSV.items():
        contagem = sum(
            cv2.countNonZero(cv2.inRange(hsv, np.array(lo, np.uint8),
                                         np.array(hi, np.uint8)))
            for lo, hi in faixas
        )
        if contagem > melhor_contagem:
            melhor_cor, melhor_contagem = nome, contagem

    total_px = roi.shape[0] * roi.shape[1]
    if melhor_contagem < MIN_COLOR_FRACTION * total_px:
        return "desconhecida"
    return melhor_cor
