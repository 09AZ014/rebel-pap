r"""
rebel_tictactoe.game.board — tabuleiro 3x3 e regras do jogo do galo.
====================================================================
Independente de robô, visão e interface. Índices 0..8 em ordem de leitura:

    0 | 1 | 2
    3 | 4 | 5
    6 | 7 | 8
"""

from __future__ import annotations

from ..config import EMPTY, O, X

WIN_LINES: tuple[tuple[int, int, int], ...] = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),   # linhas
    (0, 3, 6), (1, 4, 7), (2, 5, 8),   # colunas
    (0, 4, 8), (2, 4, 6),              # diagonais
)

SYMBOLS = (X, O)


def row_col(index: int) -> tuple[int, int]:
    """Índice 0..8 -> (linha, coluna). Levanta ValueError se inválido."""
    if not 0 <= index <= 8:
        raise ValueError(f"índice de casa inválido: {index}")
    return divmod(index, 3)


def index_of(row: int, col: int) -> int:
    """(linha, coluna) -> índice 0..8. Levanta ValueError se inválido."""
    if not (0 <= row <= 2 and 0 <= col <= 2):
        raise ValueError(f"casa inválida: linha={row}, coluna={col}")
    return row * 3 + col


class Board:
    """Estado de um tabuleiro. Não conhece IA nem robô."""

    def __init__(self, cells: list[str] | None = None) -> None:
        if cells is None:
            self.cells: list[str] = [EMPTY] * 9
        else:
            if len(cells) != 9:
                raise ValueError("o tabuleiro tem de ter 9 casas")
            if any(c not in (X, O, EMPTY) for c in cells):
                raise ValueError("símbolos inválidos no tabuleiro")
            self.cells = list(cells)

    # ------------------------------------------------------------------ #
    def reset(self) -> None:
        self.cells = [EMPTY] * 9

    def copy(self) -> "Board":
        return Board(self.cells)

    def available(self) -> list[int]:
        return [i for i, c in enumerate(self.cells) if c == EMPTY]

    def is_valid(self, index: int) -> bool:
        return 0 <= index <= 8 and self.cells[index] == EMPTY

    def place(self, index: int, symbol: str) -> None:
        """Coloca um símbolo; rejeita casa ocupada/fora do tabuleiro."""
        if symbol not in SYMBOLS:
            raise ValueError(f"símbolo inválido: {symbol!r}")
        if not 0 <= index <= 8:
            raise ValueError(f"índice fora do tabuleiro: {index}")
        if self.cells[index] != EMPTY:
            raise ValueError(f"casa {index} já está ocupada por {self.cells[index]!r}")
        self.cells[index] = symbol

    # ------------------------------------------------------------------ #
    def winning_line(self) -> tuple[int, int, int] | None:
        for line in WIN_LINES:
            a, b, c = line
            if self.cells[a] != EMPTY and self.cells[a] == self.cells[b] == self.cells[c]:
                return line
        return None

    def winner(self) -> str | None:
        line = self.winning_line()
        return None if line is None else self.cells[line[0]]

    def is_full(self) -> bool:
        return EMPTY not in self.cells

    def is_draw(self) -> bool:
        return self.winner() is None and self.is_full()

    def is_over(self) -> bool:
        return self.winner() is not None or self.is_full()

    # ------------------------------------------------------------------ #
    def to_string(self) -> str:
        return "".join("." if c == EMPTY else c for c in self.cells)

    @classmethod
    def from_string(cls, text: str) -> "Board":
        text = text.strip()
        if len(text) != 9:
            raise ValueError("string do tabuleiro tem de ter 9 caracteres")
        return cls([EMPTY if ch == "." else ch for ch in text])

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Board) and self.cells == other.cells

    def __repr__(self) -> str:
        rows = ["".join(self.cells[r * 3:r * 3 + 3]) for r in range(3)]
        return f"Board({self.to_string()!r})"
