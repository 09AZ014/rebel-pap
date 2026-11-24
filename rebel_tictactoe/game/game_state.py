r"""
rebel_tictactoe.game.game_state — estado da partida e histórico.
===============================================================
X começa sempre (regra clássica). Se o humano escolher O, a IA (X) joga
primeiro. O estado não envia nada ao robô.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..config import DEFAULT_DIFFICULTY, EMPTY, O, X
from .board import Board, row_col


@dataclass
class MoveRecord:
    """Uma jogada registada no histórico."""
    number: int
    symbol: str
    index: int
    source: str = "humano"          # humano | IA | webcam | manual
    at: float = field(default_factory=time.time)

    @property
    def row(self) -> int:
        return row_col(self.index)[0]

    @property
    def col(self) -> int:
        return row_col(self.index)[1]

    def describe(self) -> str:
        origem = {"humano": "humano", "IA": "IA", "webcam": "webcam",
                  "manual": "manual"}.get(self.source, self.source)
        return (f"{self.number:02d}. {self.symbol} → "
                f"linha {self.row + 1}, coluna {self.col + 1}  ({origem})")


class GameState:
    """Tabuleiro + símbolos + dificuldade + histórico + resultado."""

    def __init__(self, human_symbol: str = X,
                 difficulty: str = DEFAULT_DIFFICULTY) -> None:
        if human_symbol not in (X, O):
            raise ValueError(f"símbolo do humano inválido: {human_symbol!r}")
        if difficulty not in ("Fácil", "Médio", "Impossível"):
            raise ValueError(f"dificuldade inválida: {difficulty!r}")
        self.human_symbol = human_symbol
        self.ai_symbol = O if human_symbol == X else X
        self.difficulty = difficulty
        self.board = Board()
        self.history: list[MoveRecord] = []
        self.status = "em_jogo"         # em_jogo | vitoria_humano | vitoria_ia | empate

    # ------------------------------------------------------------------ #
    def reset(self, human_symbol: str | None = None,
              difficulty: str | None = None) -> None:
        if human_symbol is not None:
            if human_symbol not in (X, O):
                raise ValueError("símbolo inválido")
            self.human_symbol = human_symbol
            self.ai_symbol = O if human_symbol == X else X
        if difficulty is not None:
            if difficulty not in ("Fácil", "Médio", "Impossível"):
                raise ValueError("dificuldade inválida")
            self.difficulty = difficulty
        self.board = Board()
        self.history = []
        self.status = "em_jogo"

    # ------------------------------------------------------------------ #
    @property
    def is_over(self) -> bool:
        return self.status != "em_jogo"

    @property
    def current_player(self) -> str:
        """X joga nos pares de jogadas; O nos ímpares."""
        return X if len(self.history) % 2 == 0 else O

    def can_play(self, symbol: str, index: int) -> bool:
        return (not self.is_over and symbol == self.current_player
                and self.board.is_valid(index))

    # ------------------------------------------------------------------ #
    def apply(self, index: int, symbol: str,
              source: str = "humano") -> MoveRecord:
        """Aplica uma jogada validada e atualiza o estado/resultado."""
        if self.is_over:
            raise ValueError("a partida já terminou")
        if symbol != self.current_player:
            raise ValueError(
                f"não é a vez de {symbol!r} (vez de {self.current_player!r})")
        self.board.place(index, symbol)
        rec = MoveRecord(number=len(self.history) + 1, symbol=symbol,
                         index=index, source=source)
        self.history.append(rec)
        self._refresh_status()
        return rec

    def _refresh_status(self) -> None:
        winner = self.board.winner()
        if winner is None:
            self.status = "empate" if self.board.is_full() else "em_jogo"
        elif winner == self.human_symbol:
            self.status = "vitoria_humano"
        else:
            self.status = "vitoria_ia"

    def result_text(self) -> str:
        return {
            "em_jogo": "Em jogo",
            "vitoria_humano": "Ganhaste! :)",
            "vitoria_ia": "A IA venceu. :(",
            "empate": "Empate.",
        }.get(self.status, self.status)

    def history_text(self) -> list[str]:
        return [m.describe() for m in self.history]
