r"""
rebel_tictactoe.interface.board_widget — tabuleiro desenhado em Tkinter.
======================================================================
Clique numa casa vazia -> callback(index). Não valida regras: o motor decide.
"""

from __future__ import annotations

import tkinter as tk

from .. import config


class BoardWidget(tk.Canvas):
    """Canvas 3x3 com X/O, destaque da linha vencedora e casa do robô."""

    def __init__(self, master, on_click=None, size: int = 480, **kwargs) -> None:
        super().__init__(master, width=size, height=size,
                         bg=config.COLOR_PANEL, highlightthickness=0, **kwargs)
        self.size = size
        self.on_click = on_click
        self._cells = [config.EMPTY] * 9
        self._winning: tuple[int, int, int] | None = None
        self._robot_cell: int | None = None
        self._thinking = False
        self._hover: int | None = None
        self.bind("<Button-1>", self._handle_click)
        self.bind("<Motion>", self._handle_motion)
        self.bind("<Leave>", self._handle_leave)
        self.render()

    # ------------------------------------------------------------------ #
    def _cell_at(self, x: int, y: int) -> int | None:
        step = self.size / 3.0
        if not (0 <= x < self.size and 0 <= y < self.size):
            return None
        return int(y // step) * 3 + int(x // step)

    def _handle_click(self, event) -> None:
        index = self._cell_at(event.x, event.y)
        if index is None or self.on_click is None:
            return
        if self._cells[index] == config.EMPTY:
            self.on_click(index)

    def _handle_motion(self, event) -> None:
        index = self._cell_at(event.x, event.y)
        if index is not None and self._cells[index] != config.EMPTY:
            index = None
        if index != self._hover:
            self._hover = index
            self.configure(cursor="hand2" if index is not None else "")
            self.render()

    def _handle_leave(self, _event) -> None:
        if self._hover is not None:
            self._hover = None
            self.configure(cursor="")
            self.render()

    # ------------------------------------------------------------------ #
    def render(self, cells: list[str] | None = None,
               winning_line: tuple[int, int, int] | None = None,
               robot_cell: int | None = None,
               thinking: bool = False) -> None:
        if cells is not None:
            self._cells = list(cells)
        self._winning = winning_line
        self._robot_cell = robot_cell
        self._thinking = thinking

        self.delete("all")
        step = self.size / 3.0

        # fundo e linhas
        self.create_rectangle(0, 0, self.size, self.size,
                              fill=config.COLOR_PANEL, outline="")
        for i in range(1, 3):
            self.create_line(i * step, 16, i * step, self.size - 16,
                             fill="#2a3446", width=3)
            self.create_line(16, i * step, self.size - 16, i * step,
                             fill="#2a3446", width=3)

        if self._winning:
            r0, c0 = divmod(self._winning[0], 3)
            r1, c1 = divmod(self._winning[2], 3)
            self.create_line((c0 + 0.5) * step, (r0 + 0.5) * step,
                             (c1 + 0.5) * step, (r1 + 0.5) * step,
                             fill="#ffd166", width=8, capstyle="round")

        if self._robot_cell is not None:
            r, c = divmod(self._robot_cell, 3)
            pad = 8
            self.create_rectangle(c * step + pad, r * step + pad,
                                  (c + 1) * step - pad, (r + 1) * step - pad,
                                  outline=config.COLOR_ACCENT, width=3)

        if self._hover is not None and self._cells[self._hover] == config.EMPTY:
            r, c = divmod(self._hover, 3)
            pad = 10
            self.create_rectangle(c * step + pad, r * step + pad,
                                  (c + 1) * step - pad, (r + 1) * step - pad,
                                  outline="#334055", width=2)

        for index, symbol in enumerate(self._cells):
            if symbol == config.EMPTY:
                continue
            r, c = divmod(index, 3)
            cx, cy = (c + 0.5) * step, (r + 0.5) * step
            arm = step * 0.27
            color = config.COLOR_X if symbol == config.X else config.COLOR_O
            if symbol == config.X:
                self.create_line(cx - arm, cy - arm, cx + arm, cy + arm,
                                 fill=color, width=11, capstyle="round")
                self.create_line(cx - arm, cy + arm, cx + arm, cy - arm,
                                 fill=color, width=11, capstyle="round")
            else:
                self.create_oval(cx - arm, cy - arm, cx + arm, cy + arm,
                             outline=color, width=11)

        if self._thinking:
            self.create_text(self.size / 2, self.size - 22,
                             text="o robô está a pensar…",
                             fill=config.COLOR_MUTED, font=("Segoe UI", 11, "italic"))


__all__ = ["BoardWidget"]
