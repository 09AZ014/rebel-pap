r"""
Testes de robustez do reconhecimento com peças reais e má iluminação.
====================================================================
Imagens sintéticas degradadas: pouca luz, gradiente/sombra, ruído, blur,
peças deslocadas, escaladas e rodadas. As leituras fracas têm de ficar
abaixo do limiar de confiança (nunca aceites automaticamente).
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from rebel_tictactoe import config
from rebel_tictactoe.vision.piece_detection import classify_cell, predict_cells

SIZE = 200
THRESHOLD = config.CONFIDENCE_THRESHOLD


# --------------------------------------------------------------------------- #
# Imagens de teste                                                            #
# --------------------------------------------------------------------------- #
def white_cell() -> np.ndarray:
    return np.full((SIZE, SIZE, 3), 255, np.uint8)


def draw_x(thickness: int = 12) -> np.ndarray:
    img = white_cell()
    cv2.line(img, (45, 45), (155, 155), (25, 25, 25), thickness, cv2.LINE_AA)
    cv2.line(img, (155, 45), (45, 155), (25, 25, 25), thickness, cv2.LINE_AA)
    return img


def draw_o(thickness: int = 12) -> np.ndarray:
    img = white_cell()
    cv2.circle(img, (100, 100), 55, (25, 25, 25), thickness, cv2.LINE_AA)
    return img


def degrade(img: np.ndarray, brightness: float = 0.4, gradient: float = 0.4,
            noise: float = 8.0, blur: int = 3, seed: int = 7) -> np.ndarray:
    """Pouca luz + gradiente de iluminação + ruído + desfoque."""
    out = img.astype(np.float32) * brightness
    ramp = np.linspace(1.0 - gradient, 1.0 + gradient, img.shape[1])
    out *= ramp[np.newaxis, :, np.newaxis]
    rng = np.random.default_rng(seed)
    out += rng.normal(0.0, noise, out.shape)
    out = np.clip(out, 0, 255).astype(np.uint8)
    if blur > 1:
        out = cv2.GaussianBlur(out, (blur, blur), 0)
    return out


def shift(img: np.ndarray, dx: int, dy: int) -> np.ndarray:
    matrix = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(img, matrix, (SIZE, SIZE),
                          borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(255, 255, 255))


def scaled(img: np.ndarray, factor: float) -> np.ndarray:
    side = max(8, int(round(SIZE * factor)))
    piece = cv2.resize(img, (side, side), interpolation=cv2.INTER_AREA)
    if side >= SIZE:
        top = (side - SIZE) // 2
        return piece[top:top + SIZE, top:top + SIZE].copy()
    canvas = white_cell()
    offset = (SIZE - side) // 2
    canvas[offset:offset + side, offset:offset + side] = piece
    return canvas


def rotated(img: np.ndarray, angle: float) -> np.ndarray:
    matrix = cv2.getRotationMatrix2D((SIZE / 2, SIZE / 2), angle, 1.0)
    return cv2.warpAffine(img, matrix, (SIZE, SIZE),
                          borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(255, 255, 255))


# --------------------------------------------------------------------------- #
# Má iluminação                                                               #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("image,symbol", [(draw_x(), "X"), (draw_o(), "O")])
@pytest.mark.parametrize("brightness,gradient", [(0.4, 0.4), (0.25, 0.6)])
def test_pieces_under_low_uneven_light(image, symbol, brightness, gradient):
    degraded = degrade(image, brightness=brightness, gradient=gradient,
                       noise=10, blur=3)
    detected, confidence = classify_cell(degraded)
    assert detected == symbol
    assert confidence >= THRESHOLD


@pytest.mark.parametrize("image,symbol", [(draw_x(), "X"), (draw_o(), "O")])
def test_pieces_under_strong_noise(image, symbol):
    noisy = degrade(image, brightness=0.5, gradient=0.3, noise=18, blur=3)
    detected, confidence = classify_cell(noisy)
    assert detected == symbol
    assert confidence >= THRESHOLD


def test_empty_cell_under_gradient_is_not_a_piece():
    empty = white_cell()
    degraded = degrade(empty, brightness=0.35, gradient=0.5, noise=10)
    detected, confidence = classify_cell(degraded)
    assert detected is None
    # Célula vazia lida com confiança (a confiança só limita jogadas,
    # não a classificação de vazio).
    assert confidence >= THRESHOLD


def test_nearly_dark_cell_is_uncertain_not_guessed():
    dark = np.full((SIZE, SIZE, 3), 12, np.uint8)
    detected, confidence = classify_cell(dark)
    assert detected is None
    assert confidence < THRESHOLD


# --------------------------------------------------------------------------- #
# Peças reais: posição, escala e rotação                                      #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("image,symbol", [
    (shift(draw_x(), 10, -8), "X"),
    (shift(draw_o(), -9, 11), "O"),
])
def test_pieces_slightly_off_center(image, symbol):
    detected, confidence = classify_cell(degrade(image, brightness=0.55,
                                                gradient=0.2, noise=6))
    assert detected == symbol
    assert confidence >= THRESHOLD


@pytest.mark.parametrize("factor", [0.7, 1.15])
@pytest.mark.parametrize("image,symbol", [(draw_x(), "X"), (draw_o(), "O")])
def test_pieces_at_different_scales(image, symbol, factor):
    resized = scaled(image, factor)
    detected, confidence = classify_cell(degrade(resized, brightness=0.5,
                                                 gradient=0.25, noise=8))
    assert detected == symbol
    assert confidence >= THRESHOLD


def test_rotated_x_is_still_x():
    angled = rotated(draw_x(), 28)
    detected, confidence = classify_cell(angled)
    assert detected == "X"
    assert confidence >= THRESHOLD


def test_thick_marker_pieces():
    thick_x = draw_x(thickness=20)
    thick_o = draw_o(thickness=20)
    assert classify_cell(degrade(thick_x, brightness=0.45))[0] == "X"
    assert classify_cell(degrade(thick_o, brightness=0.45))[0] == "O"


# --------------------------------------------------------------------------- #
# Tabuleiro completo                                                          #
# --------------------------------------------------------------------------- #
def test_full_board_under_poor_light_keeps_symbols():
    board = ["X", "O", None, None, "X", "O", "O", None, "X"]
    cells = []
    for symbol in board:
        if symbol == "X":
            cells.append(draw_x())
        elif symbol == "O":
            cells.append(draw_o())
        else:
            cells.append(white_cell())
    degraded = [degrade(cell, brightness=0.45, gradient=0.35, noise=8)
                for cell in cells]
    predictions = predict_cells(degraded)
    assert [p["symbol"] for p in predictions] == board
    for pred in predictions:
        assert pred["valid"], pred
