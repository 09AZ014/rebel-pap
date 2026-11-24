r"""Testes de visão (categorias 9-11): X, O, células vazias e retificação."""

from __future__ import annotations

import unittest

import cv2
import numpy as np

from rebel_tictactoe import config
from rebel_tictactoe.vision.board_detection import (cell_centers, order_corners,
                                                   split_cells, warp_board)
from rebel_tictactoe.vision.piece_detection import classify_cell, predict_cells

CELL = 200


def _white_cell() -> np.ndarray:
    return np.full((CELL, CELL, 3), 255, dtype=np.uint8)


def _draw_x() -> np.ndarray:
    cell = _white_cell()
    pad = 55
    cv2.line(cell, (pad, pad), (CELL - pad, CELL - pad), (0, 0, 0), 12)
    cv2.line(cell, (pad, CELL - pad), (CELL - pad, pad), (0, 0, 0), 12)
    return cell


def _draw_o() -> np.ndarray:
    cell = _white_cell()
    cv2.circle(cell, (CELL // 2, CELL // 2), 65, (0, 0, 0), 12)
    return cell


class SymbolTests(unittest.TestCase):
    """9/10/11. Reconhecimento de X, O e célula vazia."""

    def test_reconhece_x(self):
        symbol, confidence = classify_cell(_draw_x())
        self.assertEqual("X", symbol)
        self.assertGreaterEqual(confidence, config.CONFIDENCE_THRESHOLD)

    def test_reconhece_o(self):
        symbol, confidence = classify_cell(_draw_o())
        self.assertEqual("O", symbol)
        self.assertGreaterEqual(confidence, config.CONFIDENCE_THRESHOLD)

    def test_celula_vazia(self):
        symbol, confidence = classify_cell(_white_cell())
        self.assertIsNone(symbol)
        self.assertGreater(confidence, 0.8)

    def test_celula_muito_pequena_nao_parte(self):
        symbol, confidence = classify_cell(np.zeros((0, 0, 3), np.uint8))
        self.assertIsNone(symbol)
        self.assertEqual(0.0, confidence)


class BoardTests(unittest.TestCase):
    """Grelha completa sintética -> leitura coerente."""

    def _board_image(self, symbols: list[str]) -> np.ndarray:
        size = config.BOARD_WARP_SIZE
        image = np.full((size, size, 3), 255, dtype=np.uint8)
        step = size // 3
        for i in range(1, 3):
            cv2.line(image, (i * step, 0), (i * step, size), (60, 60, 60), 4)
            cv2.line(image, (0, i * step), (size, i * step), (60, 60, 60), 4)
        for index, symbol in enumerate(symbols):
            r, c = divmod(index, 3)
            cx = int((c + 0.5) * step)
            cy = int((r + 0.5) * step)
            if symbol == "X":
                arm = step // 4
                cv2.line(image, (cx - arm, cy - arm), (cx + arm, cy + arm),
                         (0, 0, 0), 10)
                cv2.line(image, (cx - arm, cy + arm), (cx + arm, cy - arm),
                         (0, 0, 0), 10)
            elif symbol == "O":
                cv2.circle(image, (cx, cy), step // 4, (0, 0, 0), 10)
        return image

    def test_le_tabuleiro_completo(self):
        expected = ["X", "O", None, None, "X", None, "O", None, "X"]
        cells = split_cells(self._board_image(expected))
        self.assertEqual(9, len(cells))
        preds = predict_cells(cells)
        self.assertEqual(expected, [p["symbol"] for p in preds])
        self.assertTrue(all(p["valid"] for p in preds))

    def test_celulas_das_bordas(self):
        image = self._board_image(["X", None, None, None, None, None,
                                   None, None, "O"])
        preds = predict_cells(split_cells(image))
        self.assertEqual("X", preds[0]["symbol"])
        self.assertEqual("O", preds[8]["symbol"])
        self.assertIsNone(preds[1]["symbol"])

    def test_centros_das_celulas(self):
        centers = cell_centers(config.BOARD_WARP_SIZE)
        self.assertEqual(9, len(centers))
        self.assertEqual((100, 100), centers[0])
        self.assertEqual((500, 500), centers[8])


class WarpTests(unittest.TestCase):
    """Retificação de perspetiva."""

    def test_order_corners_desordenados(self):
        pts = [(300, 300), (0, 0), (300, 0), (0, 300)]
        ordered = order_corners(pts)
        self.assertEqual((0, 0), tuple(ordered[0]))
        self.assertEqual((300, 0), tuple(ordered[1]))
        self.assertEqual((300, 300), tuple(ordered[2]))
        self.assertEqual((0, 300), tuple(ordered[3]))

    def test_warp_de_retangulo_identidade(self):
        frame = np.full((600, 600, 3), 255, dtype=np.uint8)
        cv2.rectangle(frame, (0, 0), (599, 599), (0, 0, 0), 5)
        warped = warp_board(frame, [(0, 0), (599, 0), (599, 599), (0, 599)],
                            size=300)
        self.assertEqual((300, 300, 3), warped.shape)
        self.assertEqual(9, len(split_cells(warped, size=300)))

    def test_four_corners_required(self):
        with self.assertRaises(ValueError):
            order_corners([(0, 0), (10, 0), (10, 10)])


if __name__ == "__main__":
    unittest.main()
