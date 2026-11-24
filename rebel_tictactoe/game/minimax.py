r"""
rebel_tictactoe.game.minimax — IA do jogo (Minimax + alfa-beta).
===============================================================
Três dificuldades:
  Fácil       — jogadas aleatórias (inclui erros);
  Médio       — mistura aleatória com jogadas perfeitas;
  Impossível  — Minimax com jogo perfeito (nunca perde).

Este módulo NÃO conhece o robô nem a interface: só o tabuleiro.
"""

from __future__ import annotations

import random

from ..config import EMPTY, MEDIUM_RANDOM_CHANCE
from .board import Board

WIN_SCORE = 10


def _other(symbol: str) -> str:
    return "O" if symbol == "X" else "X"


def minimax(board: Board, ai_symbol: str, player: str,
            depth: int = 0, alpha: float = float("-inf"),
            beta: float = float("inf")) -> float:
    """Valor minimax do estado para `ai_symbol`."""
    winner = board.winner()
    if winner == ai_symbol:
        return WIN_SCORE - depth
    if winner is not None:
        return depth - WIN_SCORE
    if board.is_full():
        return 0.0

    if player == ai_symbol:                       # maximizar
        best = float("-inf")
        for index in board.available():
            board.cells[index] = player
            score = minimax(board, ai_symbol, _other(player), depth + 1,
                            alpha, beta)
            board.cells[index] = EMPTY
            best = max(best, score)
            alpha = max(alpha, best)
            if beta <= alpha:
                break
        return best
    else:                                         # minimizar
        best = float("inf")
        for index in board.available():
            board.cells[index] = player
            score = minimax(board, ai_symbol, _other(player), depth + 1,
                            alpha, beta)
            board.cells[index] = EMPTY
            best = min(best, score)
            beta = min(beta, best)
            if beta <= alpha:
                break
        return best


def perfect_move(board: Board, ai_symbol: str) -> int:
    """Melhor jogada por Minimax com alfa-beta. Assume tabuleiro não terminado."""
    available = board.available()
    if not available:
        raise ValueError("tabuleiro cheio — não há jogada")
    if ai_symbol not in ("X", "O"):
        raise ValueError(f"símbolo inválido: {ai_symbol!r}")

    best_score = float("-inf")
    best_moves: list[int] = []
    for index in available:
        board.cells[index] = ai_symbol
        score = minimax(board, ai_symbol, _other(ai_symbol), 1,
                        float("-inf"), float("inf"))
        board.cells[index] = EMPTY
        if score > best_score:
            best_score = score
            best_moves = [index]
        elif score == best_score:
            best_moves.append(index)
    return random.choice(best_moves) if len(best_moves) > 1 else best_moves[0]


def choose_move(board: Board, ai_symbol: str, difficulty: str,
                rng: random.Random | None = None) -> int:
    """Escolhe jogada conforme a dificuldade. Levanta ValueError se cheio."""
    available = board.available()
    if not available:
        raise ValueError("tabuleiro cheio — não há jogada")
    rng = rng or random

    if difficulty == "Fácil":
        return rng.choice(available)
    if difficulty == "Médio":
        if rng.random() < MEDIUM_RANDOM_CHANCE:
            return rng.choice(available)
        return perfect_move(board, ai_symbol)
    if difficulty == "Impossível":
        return perfect_move(board, ai_symbol)
    raise ValueError(f"dificuldade desconhecida: {difficulty!r}")
