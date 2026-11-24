r"""
rebel_tictactoe.robot.calibration — casa do tabuleiro -> posição do robô.
=======================================================================
Armazena as nove posições cartesianas configuradas pelo utilizador, a
altura de aproximação, os pontos de recolha das peças (X/O) e o DOUT da
garra. NÃO contém coordenadas inventadas: o ficheiro inicial tem
`cells: {}`, `pickup: {}` e `gripper_dout: null`, e as leituras falham até a
calibração ser feita.

Formato do JSON (data/calibration.json):
{
  "frame": "#base",
  "velocity": 30.0,
  "approach_height": 50.0,
  "release_height": 10.0,
  "gripper_dout": null,
  "home": {"x":217.4, "y":0.0, "z":271.7, "a":180.0, "b":0.0, "c":180.0},
  "cells": {"0": {...}, ...},
  "pickup": {"X": {...}, "O": {...}}
}
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..game.board import index_of

AXES = ("x", "y", "z", "a", "b", "c")
PICKUP_SYMBOLS = ("X", "O")
CORNER_KEYS = ("top_left", "top_right", "bottom_left", "bottom_right")


class CalibrationError(RuntimeError):
    """Calibração em falta ou inválida."""


def _normalize_pos(pos: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for axis in AXES:
        if axis not in pos:
            raise CalibrationError(f"posição sem coordenada {axis!r}")
        try:
            out[axis] = float(pos[axis])
        except (TypeError, ValueError) as exc:
            raise CalibrationError(f"coordenada {axis} inválida: {pos[axis]!r}") from exc
    return out


def normalize_position(pos: dict) -> dict[str, float]:
    """Valida e copia uma pose completa (x, y, z, a, b, c)."""
    return _normalize_pos(pos)


@dataclass
class BoardCalibration:
    """Nove casas + pontos de recolha + parâmetros de movimento."""
    cells: dict[int, dict[str, float]] = field(default_factory=dict)
    pickup: dict[str, dict[str, float]] = field(default_factory=dict)
    approach_height: float = 50.0
    release_height: float = 10.0       # mm acima da casa ao largar a peça
    velocity: float = 30.0
    frame: str = "#base"
    gripper_dout: int | None = None
    home: dict[str, float] = field(
        default_factory=lambda: dict(config.HOME_CART))
    # Cantos ensinados para a grelha automática ("" quando é manual).
    corners: dict[str, dict[str, float]] = field(default_factory=dict)

    # ------------------------------------------------------------------ #
    # Casas                                                               #
    # ------------------------------------------------------------------ #
    def set_cell(self, row: int, col: int, pos: dict) -> None:
        self.cells[index_of(row, col)] = _normalize_pos(pos)

    def clear_cell(self, row: int, col: int) -> None:
        self.cells.pop(index_of(row, col), None)

    def get_cell_robot_position(self, row: int, col: int) -> dict[str, float]:
        index = index_of(row, col)
        if index not in self.cells:
            raise CalibrationError(
                f"casa ({row},{col}) sem posição calibrada — configura as nove "
                "casas antes de mover o robô")
        return dict(self.cells[index])

    @property
    def is_calibrated(self) -> bool:
        return all(i in self.cells for i in range(9))

    @property
    def missing_cells(self) -> list[int]:
        return [i for i in range(9) if i not in self.cells]

    # ------------------------------------------------------------------ #
    # Pontos de recolha das peças                                         #
    # ------------------------------------------------------------------ #
    def set_pickup(self, symbol: str, pos: dict) -> None:
        if symbol not in PICKUP_SYMBOLS:
            raise CalibrationError(f"símbolo de recolha inválido: {symbol!r}")
        self.pickup[symbol] = _normalize_pos(pos)

    def clear_pickup(self, symbol: str) -> None:
        self.pickup.pop(symbol, None)

    def get_pickup_point(self, symbol: str) -> dict[str, float]:
        if symbol not in PICKUP_SYMBOLS:
            raise CalibrationError(f"símbolo inválido: {symbol!r}")
        if symbol not in self.pickup:
            raise CalibrationError(
                f"ponto de recolha das peças {symbol!r} não calibrado — "
                "configura-o antes de colocar peças")
        return dict(self.pickup[symbol])

    def effective_gripper_dout(self) -> int | None:
        """DOUT da calibração ou, em alternativa, o de config.py."""
        if self.gripper_dout is not None:
            return int(self.gripper_dout)
        return config.GRIPPER_DOUT

    # ------------------------------------------------------------------ #
    # Geração da grelha a partir dos quatro cantos (posições do robô)     #
    # ------------------------------------------------------------------ #
    def generate_grid_from_corners(self, top_left: dict, top_right: dict,
                                   bottom_left: dict, bottom_right: dict) -> None:
        """Interpola bilinearmente os centros das 9 casas a partir dos cantos.

        Os cantos são as posições do TCP nos cantos EXTERIORES do tabuleiro.
        Assume tabuleiro plano; a profundidade z é interpolada entre cantos.
        """
        tl = _normalize_pos(top_left)
        tr = _normalize_pos(top_right)
        bl = _normalize_pos(bottom_left)
        br = _normalize_pos(bottom_right)
        for row in range(3):
            for col in range(3):
                u = (col + 0.5) / 3.0
                v = (row + 0.5) / 3.0
                top = {ax: tl[ax] * (1 - u) + tr[ax] * u for ax in AXES}
                bottom = {ax: bl[ax] * (1 - u) + br[ax] * u for ax in AXES}
                point = {ax: top[ax] * (1 - v) + bottom[ax] * v for ax in AXES}
                self.cells[index_of(row, col)] = point
        self.corners = {"top_left": tl, "top_right": tr,
                        "bottom_left": bl, "bottom_right": br}

    # ------------------------------------------------------------------ #
    # Persistência                                                        #
    # ------------------------------------------------------------------ #
    def to_dict(self) -> dict:
        return {
            "frame": self.frame,
            "velocity": self.velocity,
            "approach_height": self.approach_height,
            "release_height": self.release_height,
            "gripper_dout": self.gripper_dout,
            "home": dict(self.home),
            "corners": {k: dict(p) for k, p in self.corners.items()},
            "cells": {str(i): dict(p) for i, p in sorted(self.cells.items())},
            "pickup": {s: dict(p) for s, p in sorted(self.pickup.items())},
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BoardCalibration":
        calib = cls()
        calib.frame = str(data.get("frame", "#base"))
        calib.velocity = float(data.get("velocity", 30.0))
        calib.approach_height = float(data.get("approach_height", 50.0))
        calib.release_height = float(data.get("release_height", 10.0))
        dout = data.get("gripper_dout")
        if dout is not None:
            try:
                dout = int(dout)
            except (TypeError, ValueError) as exc:
                raise CalibrationError(f"gripper_dout inválido: {dout!r}") from exc
            if not 0 <= dout <= config.DOUT_MAX:
                raise CalibrationError(f"gripper_dout fora de 0..{config.DOUT_MAX}")
        calib.gripper_dout = dout
        if isinstance(data.get("home"), dict):
            calib.home = _normalize_pos(data["home"])

        raw_corners = data.get("corners") or {}
        if not isinstance(raw_corners, dict):
            raise CalibrationError("cantos inválidos: esperado um objeto")
        for key, pos in raw_corners.items():
            if key not in CORNER_KEYS:
                raise CalibrationError(f"canto inválido: {key!r}")
            calib.corners[key] = _normalize_pos(pos)

        raw_cells = data.get("cells") or {}
        for key, pos in raw_cells.items():
            try:
                index = int(key)
            except (TypeError, ValueError) as exc:
                raise CalibrationError(f"índice de casa inválido: {key!r}") from exc
            if not 0 <= index <= 8:
                raise CalibrationError(f"casa fora do tabuleiro: {index}")
            calib.cells[index] = _normalize_pos(pos)

        raw_pickup = data.get("pickup") or {}
        for symbol, pos in raw_pickup.items():
            if symbol not in PICKUP_SYMBOLS:
                raise CalibrationError(f"símbolo de recolha inválido: {symbol!r}")
            calib.pickup[symbol] = _normalize_pos(pos)
        return calib

    def save(self, path: str | Path = config.ROBOT_CALIBRATION_FILE) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
                        encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path = config.ROBOT_CALIBRATION_FILE) -> "BoardCalibration":
        path = Path(path)
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CalibrationError(f"JSON de calibração inválido: {path}") from exc
        return cls.from_dict(data)


__all__ = ["BoardCalibration", "CalibrationError", "AXES", "CORNER_KEYS",
           "PICKUP_SYMBOLS", "normalize_position"]
