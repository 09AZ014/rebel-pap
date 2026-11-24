r"""Testes da IA (categorias 7-8): Minimax e invencibilidade."""

from __future__ import annotations

import random
import unittest

from rebel_tictactoe.config import EMPTY, O, X
from rebel_tictactoe.game.board import Board
from rebel_tictactoe.game.minimax import choose_move, perfect_move


class ImmediateWinTests(unittest.TestCase):
    """7. Minimax aproveita vitória imediata e bloqueia a do adversário."""

    def test_aproveita_vitoria_imediata(self):
        board = Board.from_string("OO.......")
        self.assertEqual(2, perfect_move(board, O))

    def test_bloqueia_vitoria_do_adversario(self):
        # O não tem vitória imediata; X ameaça 0-1-2 -> bloquear em 2
        board = Board.from_string("XX.O.....")
        self.assertEqual(2, perfect_move(board, O))

    def test_bloqueia_quando_unica_defesa(self):
        board = Board.from_string("X.X.O....")
        # X ameaça 0-1-2; O tem de jogar 1
        self.assertEqual(1, perfect_move(board, O))

    def test_ganha_antes_de_bloquear(self):
        board = Board.from_string("OO.XX....")
        # O pode ganhar em 2; mesmo que X ameace 3-4-5, ganhar primeiro
        self.assertEqual(2, perfect_move(board, O))


class DifficultyTests(unittest.TestCase):
    """Dificuldades devolvem sempre jogadas legais."""

    def test_todas_as_dificuldades_jogam_em_casas_livres(self):
        for difficulty in ("Fácil", "Médio", "Impossível"):
            with self.subTest(difficulty=difficulty):
                board = Board.from_string("XO..X....")
                for seed in range(5):
                    move = choose_move(board, O, difficulty,
                                       rng=random.Random(seed))
                    self.assertIn(move, board.available())

    def test_dificuldade_invalida(self):
        with self.assertRaises(ValueError):
            choose_move(Board(), O, "Deus")

    def test_tabuleiro_cheio_levanta(self):
        board = Board.from_string("XOXXOOOXX")
        with self.assertRaises(ValueError):
            choose_move(board, O, "Impossível")


class ImpossibleNeverLosesTests(unittest.TestCase):
    """8. Na dificuldade máxima a IA nunca perde (exploração exaustiva)."""

    def _never_loses(self, ai_symbol: str) -> bool:
        human_symbol = X if ai_symbol == O else O

        def explore(cells: list[str], first: bool = False) -> bool:
            board = Board(cells)
            if board.winner() == human_symbol:
                return False
            if board.is_over():
                return True
            if first and not board.is_over():
                ai = choose_move(board, ai_symbol, "Impossível")
                board.cells[ai] = ai_symbol
                cells = list(board.cells)
                if board.winner() == ai_symbol:
                    return True
                if board.is_full():
                    return True
            for index in Board(cells).available():
                trial = Board(cells)
                trial.cells[index] = human_symbol
                if trial.winner() == human_symbol:
                    return False
                if trial.is_full():
                    continue
                ai = choose_move(trial, ai_symbol, "Impossível")
                trial.cells[ai] = ai_symbol
                if not explore(trial.cells):
                    return False
            return True

        return explore([EMPTY] * 9, first=True)

    def test_ia_como_o_nunca_perde(self):
        self.assertTrue(self._never_loses(O), "a IA perdeu uma linha jogável")

    def test_ia_como_x_nunca_perde(self):
        self.assertTrue(self._never_loses(X), "a IA perdeu uma linha jogável")

    def test_ia_comeca_como_x(self):
        board = Board()
        move = choose_move(board, X, "Impossível")
        self.assertIn(move, board.available())
        board.cells[move] = X
        self.assertFalse(board.is_over())


if __name__ == "__main__":
    unittest.main()
