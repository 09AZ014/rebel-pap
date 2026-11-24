"""
rebel_tictactoe.robot.auto_calibration — nove casas a partir de quatro cantos.
=============================================================================
O utilizador ensina apenas os quatro cantos EXTERIORES do tabuleiro (lendo a
posição atual do TCP no iRC, sem mover nada); a grelha 3x3 é gerada por
interpolação bilinear, exatamente com os mesmos centros (u,v) usados pela
visão. Nenhuma coordenada é inventada e nenhum comando é enviado ao robô: este
módulo só calcula, verifica e copia para a calibração.

`analyse()` acrescenta verificações geométricas (paralelogramo, passo entre
casas, orientação e desnível) e valida cada casa e a respetiva aproximação com
o SafetyController. Um relatório com problemas nunca é aplicado.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import config
from ..safety.safety import SafetyController, SafetyError
from .calibration import (AXES, CORNER_KEYS, BoardCalibration,
                          CalibrationError, normalize_position)
from .robot_controller import RobotController, RobotError

CORNER_LABELS: dict[str, str] = {
    "top_left": "Topo-esquerdo",
    "top_right": "Topo-direito",
    "bottom_left": "Baixo-esquerdo",
    "bottom_right": "Baixo-direito",
}

# Pares de casas vizinhas usados para medir o passo da grelha.
_HORIZONTAL_PAIRS = ((0, 1), (1, 2), (3, 4), (4, 5), (6, 7), (7, 8))
_VERTICAL_PAIRS = ((0, 3), (3, 6), (1, 4), (4, 7), (2, 5), (5, 8))


@dataclass
class CornerSet:
    """Quatro cantos exteriores já validados (x, y, z, a, b, c)."""

    top_left: dict
    top_right: dict
    bottom_left: dict
    bottom_right: dict

    def __post_init__(self) -> None:
        for key in CORNER_KEYS:
            setattr(self, key, normalize_position(getattr(self, key)))

    def as_dict(self) -> dict[str, dict[str, float]]:
        return {key: dict(getattr(self, key)) for key in CORNER_KEYS}


@dataclass
class GridReport:
    """Resultado do cálculo automático: casas, avisos e erros de segurança."""

    cells: dict[int, dict[str, float]]
    corners: CornerSet
    warnings: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    pitch_x: float | None = None
    pitch_y: float | None = None
    skew_mm: float = 0.0

    @property
    def ok(self) -> bool:
        """True se todas as casas passaram a validação de segurança."""
        return not self.problems

    def lines(self) -> list[str]:
        out = ["Grelha automática a partir dos 4 cantos",
               f"  desvio ao paralelogramo: {self.skew_mm:.1f} mm "
               f"(limite {config.AUTO_CALIB_MAX_SKEW_MM:g} mm)"]
        if self.pitch_x is not None and self.pitch_y is not None:
            out.append(f"  passo entre casas: X {self.pitch_x:.1f} mm · "
                       f"Y {self.pitch_y:.1f} mm")
        out.append(f"  casas geradas: {len(self.cells)}/9 · segurança: "
                   + ("OK" if self.ok else "COM ERROS"))
        out.extend(f"  AVISO: {w}" for w in self.warnings)
        out.extend(f"  ERRO: {p}" for p in self.problems)
        return out


# --------------------------------------------------------------------------- #
# Geometria                                                                   #
# --------------------------------------------------------------------------- #
def _pitch(cells: dict[int, dict[str, float]],
           pairs: tuple[tuple[int, int], ...]) -> float | None:
    distances: list[float] = []
    for first, second in pairs:
        a, b = cells.get(first), cells.get(second)
        if a is None or b is None:
            continue
        distances.append(math.hypot(b["x"] - a["x"], b["y"] - a["y"]))
    if not distances:
        return None
    return sum(distances) / len(distances)


def _skew(corners: CornerSet) -> float:
    """Desvio de bottom_right à posição prevista num paralelogramo."""
    tl, tr = corners.top_left, corners.top_right
    bl, br = corners.bottom_left, corners.bottom_right
    return max(abs(br[axis] - (tr[axis] + bl[axis] - tl[axis]))
               for axis in ("x", "y", "z"))


def _angle_spread(corners: CornerSet, axis: str) -> float:
    """Maior diferença angular (circular) entre cantos, em graus."""
    ref = corners.top_left[axis]
    spread = 0.0
    for key in CORNER_KEYS:
        diff = abs((getattr(corners, key)[axis] - ref + 180.0) % 360.0 - 180.0)
        spread = max(spread, diff)
    return spread


def _z_spread(corners: CornerSet) -> float:
    values = [getattr(corners, key)["z"] for key in CORNER_KEYS]
    return max(values) - min(values)


# --------------------------------------------------------------------------- #
# API                                                                         #
# --------------------------------------------------------------------------- #
def build_grid(corners: CornerSet) -> dict[int, dict[str, float]]:
    """Interpola bilinearmente os centros das 9 casas (0..8, ordem de leitura)."""
    temporary = BoardCalibration()
    temporary.generate_grid_from_corners(
        corners.top_left, corners.top_right,
        corners.bottom_left, corners.bottom_right)
    return {index: dict(pos) for index, pos in temporary.cells.items()}


def analyse(corners: CornerSet, *, safety: SafetyController,
            approach_height: float, velocity: float) -> GridReport:
    """Gera a grelha e verifica geometria + limites de segurança."""
    cells = build_grid(corners)
    report = GridReport(cells=cells, corners=corners,
                        skew_mm=_skew(corners),
                        pitch_x=_pitch(cells, _HORIZONTAL_PAIRS),
                        pitch_y=_pitch(cells, _VERTICAL_PAIRS))

    for axis, pitch in (("X", report.pitch_x), ("Y", report.pitch_y)):
        if pitch is None:
            continue
        if not (config.AUTO_CALIB_MIN_PITCH_MM <= pitch
                <= config.AUTO_CALIB_MAX_PITCH_MM):
            report.warnings.append(
                f"passo {axis} entre casas de {pitch:.1f} mm fora de "
                f"[{config.AUTO_CALIB_MIN_PITCH_MM:g}, "
                f"{config.AUTO_CALIB_MAX_PITCH_MM:g}] mm — confirma os cantos")

    if report.skew_mm > config.AUTO_CALIB_MAX_SKEW_MM:
        report.warnings.append(
            f"os quatro cantos não formam um paralelogramo (desvio "
            f"{report.skew_mm:.1f} mm) — confirma que ensinaste os cantos "
            "exteriores e não os centros das casas")

    z_spread = _z_spread(corners)
    if z_spread > config.AUTO_CALIB_MAX_Z_SPREAD_MM:
        report.warnings.append(
            f"desnível de {z_spread:.1f} mm entre cantos — o tabuleiro pode "
            "não estar plano ou o TCP desceu a alturas diferentes")

    for axis in ("a", "b", "c"):
        spread = _angle_spread(corners, axis)
        if spread > config.AUTO_CALIB_MAX_ANGLE_SPREAD_DEG:
            report.warnings.append(
                f"orientação {axis.upper()} varia {spread:.1f}° entre cantos "
                f"(esperado <= {config.AUTO_CALIB_MAX_ANGLE_SPREAD_DEG:g}°)")

    # Nenhuma casa (nem a sua aproximação) pode violar a segurança.
    for index, pos in sorted(cells.items()):
        row, col = divmod(index, 3)
        try:
            safety.validate_target(pos, velocity)
            approach = dict(pos)
            approach["z"] = pos["z"] + approach_height
            safety.validate_target(approach, velocity)
        except SafetyError as exc:
            report.problems.append(f"casa {index} (L{row + 1} C{col + 1}): {exc}")
    return report


def suggest_corners(cells: dict[int, dict]) -> CornerSet | None:
    """Recupera os quatro cantos a partir das nove casas já calibradas.

    É o inverso exato da interpolação bilinear (cada casa está a 1/6 do canto
    nas duas direções). Devolve None se faltar alguma casa. Não é usado para
    mover nada: serve só para pré-preencher o diálogo quando os cantos não
    foram guardados.
    """
    if not all(index in cells for index in range(9)):
        return None
    c00 = normalize_position(cells[0])
    c01 = normalize_position(cells[1])
    c10 = normalize_position(cells[3])
    delta_col = {axis: c01[axis] - c00[axis] for axis in AXES}
    delta_row = {axis: c10[axis] - c00[axis] for axis in AXES}
    top_left = {axis: c00[axis] - 0.5 * delta_col[axis]
                - 0.5 * delta_row[axis] for axis in AXES}
    top_right = {axis: top_left[axis] + 3.0 * delta_col[axis]
                 for axis in AXES}
    bottom_left = {axis: top_left[axis] + 3.0 * delta_row[axis]
                   for axis in AXES}
    bottom_right = {axis: top_left[axis] + 3.0 * delta_col[axis]
                    + 3.0 * delta_row[axis] for axis in AXES}
    return CornerSet(top_left=top_left, top_right=top_right,
                     bottom_left=bottom_left, bottom_right=bottom_right)


def apply_grid(calibration: BoardCalibration, report: GridReport) -> None:
    """Copia as nove casas e os cantos para a calibração (sem gravar)."""
    if report.problems:
        raise CalibrationError(
            "grelha automática com erros de segurança — corrige os cantos: "
            + "; ".join(report.problems[:3]))
    for index, pos in report.cells.items():
        calibration.cells[index] = dict(pos)
    calibration.corners = report.corners.as_dict()


def capture_current_position(controller: RobotController) -> dict[str, float]:
    """Lê o TCP atual sem mover o robô (para ensinar um canto)."""
    if not getattr(controller, "connected", False):
        raise RobotError(
            "robô não está ligado ao iRC — liga primeiro para ler a posição")
    state = controller.get_state()
    position = state.get("position")
    if not position:
        raise RobotError("posição do TCP indisponível no estado atual")
    return normalize_position(position)


__all__ = ["CORNER_LABELS", "CornerSet", "GridReport", "analyse", "apply_grid",
           "build_grid", "capture_current_position", "suggest_corners"]
