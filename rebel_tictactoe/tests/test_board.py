r"""Testes do tabuleiro e das regras (categorias 1-6)."""

from __future__ import annotations

import unittest

from rebel_tictactoe.config import EMPTY, O, X
from rebel_tictactoe.game.board import Board, index_of, row_col


class BoardInitTests(unittest.TestCase):
    """1. Inicialização do tabuleiro."""

    def test_tabuleiro_vazio(self):
        board = Board()
        self.assertEqual(9, len(board.cells))
        self.assertTrue(all(c == EMPTY for c in board.cells))
        self.assertEqual(list(range(9)), board.available())
        self.assertFalse(board.is_over())

    def test_from_string_e_indices(self):
        board = Board.from_string("XO..X....")
        self.assertEqual(X, board.cells[0])
        self.assertEqual(O, board.cells[1])
        self.assertEqual([2, 3, 5, 6, 7, 8], board.available())
        self.assertEqual((1, 2), row_col(5))
        self.assertEqual(5, index_of(1, 2))
        with self.assertRaises(ValueError):
            row_col(9)
        with self.assertRaises(ValueError):
            index_of(3, 0)


class ValidMoveTests(unittest.TestCase):
    """2. Jogadas válidas."""

    def test_colocar_simbolos_alternados(self):
        board = Board()
        board.place(4, X)
        board.place(0, O)
        self.assertEqual(X, board.cells[4])
        self.assertEqual(O, board.cells[0])
        self.assertNotIn(4, board.available())
        self.assertNotIn(0, board.available())

    def test_copy_nao_altera_original(self):
        board = Board()
        board.place(0, X)
        clone = board.copy()
        clone.place(1, O)
        self.assertEqual(EMPTY, board.cells[1])


class InvalidMoveTests(unittest.TestCase):
    """3. Jogadas inválidas."""

    def test_casa_ocupada(self):
        board = Board()
        board.place(0, X)
        with self.assertRaises(ValueError):
            board.place(0, O)
        self.assertFalse(board.is_valid(0))

    def test_indice_fora_do_tabuleiro(self):
        board = Board()
        with self.assertRaises(ValueError):
            board.place(-1, X)
        with self.assertRaises(ValueError):
            board.place(9, X)
        self.assertFalse(board.is_valid(42))

    def test_simbolo_invalido(self):
        board = Board()
        with self.assertRaises(ValueError):
            board.place(0, "Z")
        with self.assertRaises(ValueError):
            board.place(0, "")


class WinTests(unittest.TestCase):
    """4/5. Vitória de X e de O."""

    def test_vitoria_de_x_na_linha(self):
        board = Board.from_string("XXXOO....")
        self.assertEqual(X, board.winner())
        self.assertEqual((0, 1, 2), board.winning_line())
        self.assertTrue(board.is_over())

    def test_vitoria_de_o_na_diagonal(self):
        board = Board.from_string("XOX.OX...")
        # diagonal 2,4,6 = O, ., X -> não; usar diagonal 0,4,8
        board = Board.from_string("OXX.O..XO")
        # diagonal 0,4,8: O . O -> não. Corrigir com estado explícito:
        board = Board.from_string("OXX.O..X.")
        board.place(8, O)
        self.assertEqual(O, board.winner())
        self.assertEqual((0, 4, 8), board.winning_line())

    def test_vitoria_na_coluna(self):
        board = Board.from_string("X.OX.OX.O")
        self.assertEqual(X, board.winner())
        self.assertEqual((0, 3, 6), board.winning_line())


class DrawTests(unittest.TestCase):
    """6. Empate."""

    def test_empate_completo(self):
        board = Board.from_string("XOXXOOOXX")
        self.assertIsNone(board.winner())
        self.assertTrue(board.is_full())
        self.assertTrue(board.is_draw())
        self.assertTrue(board.is_over())

    def test_empate_com_vencedor_pendente_nao_e_empate(self):
        board = Board.from_string("XXXOOO...")
        self.assertTrue(board.is_full() is False)
        self.assertTrue(board.is_over())
        self.assertFalse(board.is_draw())


if __name__ == "__main__":
    unittest.main()
