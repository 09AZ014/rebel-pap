r"""
rebel_tictactoe.vision.board_detection — tabuleiro -> vista frontal.
===================================================================
Os quatro cantos EXTERIORES do tabuleiro são escolhidos pelo utilizador
(calibração). Com `cv2.getPerspectiveTransform` + `warpPerspective`
obtém-se uma vista frontal quadrada, dividida em 9 células.

Os centros das células (u,v)=(col+0.5, row+0.5)/3 correspondem exatamente
aos centros usados na geração da grelha do robô (robot/calibration.py).
"""

from __future__ import annotations

import cv2
import numpy as np

from .. import config


def order_corners(points: list[tuple[float, float]] | np.ndarray) -> np.ndarray:
    """Ordena 4 pontos como [topo-esq, topo-dir, baixo-dir, baixo-esq]."""
    pts = np.array(points, dtype="float32").reshape(4, 2)
    if len(pts) != 4:
        raise ValueError("são necessários exatamente 4 cantos")

    ordered = np.zeros((4, 2), dtype="float32")
    sums = pts.sum(axis=1)
    diffs = np.diff(pts, axis=1).reshape(-1)
    ordered[0] = pts[np.argmin(sums)]    # topo-esquerda: menor x+y
    ordered[2] = pts[np.argmax(sums)]    # baixo-direita: maior x+y
    ordered[1] = pts[np.argmin(diffs)]   # topo-direita: menor y-x
    ordered[3] = pts[np.argmax(diffs)]   # baixo-esquerda: maior y-x
    return ordered


def warp_board(frame: np.ndarray,
               corners: list[tuple[float, float]] | np.ndarray,
               size: int = config.BOARD_WARP_SIZE) -> np.ndarray:
    """Retifica o tabuleiro para uma imagem quadrada de `size` x `size`."""
    src = order_corners(corners)
    dst = np.array([[0, 0], [size - 1, 0], [size - 1, size - 1], [0, size - 1]],
                   dtype="float32")
    matrix = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(frame, matrix, (size, size))


def split_cells(warped: np.ndarray,
                size: int = config.BOARD_WARP_SIZE) -> list[np.ndarray]:
    """Divide a vista retificada em 9 células (ordem de leitura, 0..8)."""
    step = size // 3
    cells: list[np.ndarray] = []
    for row in range(3):
        for col in range(3):
            y0, y1 = row * step, (row + 1) * step
            x0, x1 = col * step, (col + 1) * step
            cells.append(warped[y0:y1, x0:x1].copy())
    return cells


def cell_centers(size: int = config.BOARD_WARP_SIZE) -> list[tuple[int, int]]:
    """Centro (x, y) de cada célula na imagem retificada (ordem 0..8)."""
    step = size / 3.0
    return [(int((col + 0.5) * step), int((row + 0.5) * step))
            for row in range(3) for col in range(3)]


def draw_grid(warped: np.ndarray, symbols: list[str | None] | None = None,
              confidences: list[float] | None = None) -> np.ndarray:
    """Desenha grelha + símbolos + confiança para o painel de diagnóstico."""
    out = warped.copy()
    size = out.shape[0]
    step = size // 3
    for i in range(1, 3):
        cv2.line(out, (i * step, 0), (i * step, size), (80, 80, 80), 2)
        cv2.line(out, (0, i * step), (size, i * step), (80, 80, 80), 2)

    for index, center in enumerate(cell_centers(size)):
        symbol = symbols[index] if symbols else None
        if symbol not in ("X", "O"):
            continue
        color = (90, 90, 230) if symbol == "X" else (110, 200, 80)
        cv2.putText(out, symbol, (center[0] - 25, center[1] + 25),
                    cv2.FONT_HERSHEY_SIMPLEX, 2.0, color, 4, cv2.LINE_AA)
        if confidences:
            cv2.putText(out, f"{confidences[index]:.2f}",
                        (center[0] - 22, center[1] + 55),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1,
                        cv2.LINE_AA)
    return out


__all__ = ["order_corners", "warp_board", "split_cells", "cell_centers",
           "draw_grid"]
