r"""
rebel_tictactoe.game.engine — motor da partida (humano vs IA).
============================================================
Liga o estado do jogo à estratégia escolhida. Não importa robô nem visão.
A camada de interface decide quando pedir `human_move` / `ai_move`.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from ..config import DEFAULT_DIFFICULTY
from .game_state import GameState, MoveRecord
from .minimax import choose_move
from .ollama import OllamaError, choose_ollama_move


@dataclass
class MoveResult:
    """Resultado de uma tentativa de jogada."""
    ok: bool
    message: str = ""
    record: MoveRecord | None = None

    @property
    def game_over(self) -> bool:
        return False  # preenchido pelo motor via estado (ver GameEngine)


class GameEngine:
    """Uma partida: tabuleiro, jogadores, dificuldade e histórico."""

    def __init__(self, human_symbol: str = "X",
                 difficulty: str = DEFAULT_DIFFICULTY,
                 rng: random.Random | None = None) -> None:
        self.state = GameState(human_symbol, difficulty)
        self.rng = rng

    # ------------------------------------------------------------------ #
    def new_game(self, human_symbol: str | None = None,
                 difficulty: str | None = None) -> None:
        self.state.reset(human_symbol, difficulty)

    @property
    def board(self):
        return self.state.board

    @property
    def human_symbol(self) -> str:
        return self.state.human_symbol

    @property
    def ai_symbol(self) -> str:
        return self.state.ai_symbol

    @property
    def is_over(self) -> bool:
        return self.state.is_over

    @property
    def needs_ai_move(self) -> bool:
        return (not self.state.is_over
                and self.state.current_player == self.state.ai_symbol)

    # ------------------------------------------------------------------ #
    def human_move(self, index: int, source: str = "humano") -> MoveResult:
        """Jogada do humano; valida vez e casa antes de aplicar."""
        symbol = self.state.human_symbol
        if not self.state.can_play(symbol, index):
            if self.state.is_over:
                return MoveResult(False, "A partida já terminou.")
            if self.state.current_player != symbol:
                return MoveResult(False, "Não é a tua vez.")
            return MoveResult(False, f"Casa {index} inválida ou ocupada.")
        try:
            rec = self.state.apply(index, symbol, source)
        except ValueError as exc:
            return MoveResult(False, str(exc))
        return MoveResult(True, f"Jogaste {symbol} na casa {index}.", rec)

    def choose_ai_move(self, *, model: str | None = None,
                       trace: Callable[[str], None] | None = None) -> int:
        """Escolhe a casa da IA sem alterar o tabuleiro.

        Sem `model`, usa o minimax da dificuldade. Com um modelo Ollama,
        envia o estado a esse modelo e devolve apenas a casa validada; não
        há fallback silencioso para o algoritmo. A interface pode mover o
        braço primeiro e só depois confirmar a jogada no tabuleiro.
        """
        if self.state.is_over:
            raise ValueError("A partida já terminou.")
        if not self.needs_ai_move:
            raise ValueError("Não é a vez da IA.")
        if model:
            return choose_ollama_move(self.state.board, self.ai_symbol,
                                      model=model, trace=trace)
        return choose_move(self.state.board, self.ai_symbol,
                           self.state.difficulty, rng=self.rng)

    def play_ai_move(self, index: int) -> MoveResult:
        """Aplica uma casa previamente escolhida por `choose_ai_move`."""
        if self.state.is_over:
            return MoveResult(False, "A partida já terminou.")
        if not self.needs_ai_move:
            return MoveResult(False, "Não é a vez da IA.")
        try:
            rec = self.state.apply(index, self.ai_symbol, source="IA")
        except ValueError as exc:
            return MoveResult(False, str(exc))
        return MoveResult(
            True, f"IA jogou {self.ai_symbol} na casa {index}.", rec)

    def ai_move(self, *, model: str | None = None) -> MoveResult:
        """Jogada da IA; valida e aplica (minimax ou modelo Ollama)."""
        try:
            index = self.choose_ai_move(model=model)
        except (ValueError, OllamaError) as exc:
            return MoveResult(False, str(exc))
        return self.play_ai_move(index)

    # ------------------------------------------------------------------ #
    def status_text(self) -> str:
        if self.state.is_over:
            return self.state.result_text()
        return "A tua vez!" if self.state.current_player == self.state.human_symbol \
            else "O robô está a pensar..."

    def winning_line(self) -> tuple[int, int, int] | None:
        return self.state.board.winning_line()
