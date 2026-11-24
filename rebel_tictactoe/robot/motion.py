r"""
rebel_tictactoe.robot.motion — sequências seguras de apontar e colocar.
=======================================================================
`point_to_cell(row, col)` — fase 1: aproximar -> apontar -> recolher.
`place_piece(row, col, symbol)` — fase 2: abrir garra -> recolher peça ->
fechar -> levar à casa -> largar -> recolher a HOME.

Todas as posições (casas, pontos de recolha e HOME) vêm da calibração e são
validadas pela segurança antes de qualquer comando. A IA nunca chama isto:
o planeador recebe apenas a casa escolhida.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .. import config
from ..safety.safety import SafetyError
from .calibration import BoardCalibration, CalibrationError
from .robot_controller import RobotController, RobotError

log = logging.getLogger(__name__)


@dataclass
class MotionResult:
    ok: bool
    message: str
    cell: tuple[int, int] | None = None
    position: dict | None = None


class MotionPlanner:
    """Sequências de movimento validadas; a IA nunca fala com o controlador."""

    def __init__(self, controller: RobotController,
                 calibration: BoardCalibration,
                 log_callback=None) -> None:
        self.controller = controller
        self.calibration = calibration
        self._log = log_callback or (lambda _msg: None)

    # ------------------------------------------------------------------ #
    # Verificações comuns                                                 #
    # ------------------------------------------------------------------ #
    def _prepare(self) -> float:
        """Permissão + ligação + estado; devolve a velocidade configurada."""
        self.controller.safety.require_motion_allowed()
        self.controller.safety.emergency.check()
        if not self.controller.connected:
            raise RobotError("robô não está ligado ao iRC")
        state = self.controller.get_state()
        self.controller.safety.validate_state(state)
        self._log(f"estado OK: cinemática {state['kinematics']}")
        return self.calibration.velocity

    def _move(self, pos: dict, velocity: float, label: str) -> dict:
        """Valida e executa um movimento cartesiano com paragem de emergência."""
        target = self.controller.safety.validate_target(pos, velocity)
        self.controller.safety.emergency.check()
        self._log(label)
        return self.controller.move_cartesian(
            target["x"], target["y"], target["z"],
            target["a"], target["b"], target["c"], velocity=velocity)

    def _gripper(self, dout: int | None, close: bool, label: str) -> None:
        if dout is None:
            raise CalibrationError(
                "garra sem DOUT configurado — indica o DOUT no diálogo de "
                "calibração ou em REBEL_TTT_GRIPPER_DOUT")
        state = config.GRIPPER_CLOSE_STATE if close else config.GRIPPER_OPEN_STATE
        self.controller.safety.emergency.check()
        self._log(label)
        self.controller.set_digital_output(
            dout, state, settle=config.GRIPPER_SETTLE)

    def _fail(self, exc: Exception, cell: tuple[int, int]) -> MotionResult:
        self.controller.stop()
        self._log(f"movimento cancelado: {exc}")
        return MotionResult(False, str(exc), cell=cell)

    # ------------------------------------------------------------------ #
    # Fase 1 — apontar                                                    #
    # ------------------------------------------------------------------ #
    def point_to_cell(self, row: int, col: int) -> MotionResult:
        """Aponta para a casa (row, col). Nunca levanta: devolve resultado."""
        try:
            velocity = self._prepare()
            target = self.calibration.get_cell_robot_position(row, col)
            target = self.controller.safety.validate_target(target, velocity)

            approach = dict(target)
            approach["z"] = target["z"] + self.calibration.approach_height
            self._log(
                f"casa ({row},{col}): alvo z={target['z']:.1f} mm, "
                f"aproximação z={approach['z']:.1f} mm")

            self._move(approach, velocity, "1/3 aproximação em altura segura")
            self._move(target, velocity, "2/3 descida ao ponto da casa")
            home = self.controller.safety.validate_target(
                self.calibration.home, velocity)
            self._move(home, velocity, "3/3 recolha para HOME")

            self._log("movimento concluído")
            return MotionResult(True, f"Braço apontou para a casa ({row},{col}).",
                                cell=(row, col), position=target)
        except (SafetyError, CalibrationError, RobotError) as exc:
            return self._fail(exc, (row, col))
        except Exception as exc:                                   # noqa: BLE001
            log.exception("falha inesperada no movimento")
            return self._fail(exc, (row, col))

    # ------------------------------------------------------------------ #
    # Fase 2 — colocar uma peça com a garra                               #
    # ------------------------------------------------------------------ #
    def place_piece(self, row: int, col: int, symbol: str) -> MotionResult:
        """Recolhe a peça `symbol` e coloca-a na casa (row, col).

        Sequência: abrir garra -> descer à peça -> fechar -> subir ->
        aproximar da casa -> descer -> abrir (largar) -> subir -> HOME.
        Nenhuma posição é inventada; tudo vem da calibração.
        """
        cell = (row, col)
        try:
            if symbol not in ("X", "O"):
                raise SafetyError(f"símbolo inválido para colocação: {symbol!r}")
            velocity = self._prepare()

            pickup = self.calibration.get_pickup_point(symbol)
            target = self.calibration.get_cell_robot_position(row, col)
            dout = self.calibration.effective_gripper_dout()
            if dout is None:
                raise CalibrationError(
                    "garra sem DOUT configurado — não é possível colocar peças")
            if not 0 <= int(dout) <= config.DOUT_MAX:
                raise CalibrationError(
                    f"DOUT {dout} fora de 0..{config.DOUT_MAX} — corrige a "
                    "calibração antes de mover")

            pickup = self.controller.safety.validate_target(pickup, velocity)
            target = self.controller.safety.validate_target(target, velocity)

            pickup_approach = dict(pickup)
            pickup_approach["z"] = pickup["z"] + self.calibration.approach_height
            cell_approach = dict(target)
            cell_approach["z"] = target["z"] + self.calibration.approach_height
            release = dict(target)
            release["z"] = target["z"] + self.calibration.release_height
            if release["z"] >= cell_approach["z"]:
                raise CalibrationError(
                    "release_height tem de ser menor que approach_height")

            self._move(pickup_approach, velocity, "1/10 aproximação à peça")
            self._gripper(dout, close=False, label="2/10 abrir a garra")
            self._move(pickup, velocity, "3/10 descer à peça")
            self._gripper(dout, close=True, label="4/10 fechar a garra")
            self._move(pickup_approach, velocity, "5/10 subir com a peça")
            self._move(cell_approach, velocity, f"6/10 aproximar da casa ({row},{col})")
            self._move(release, velocity, "7/10 descer para largar")
            self._gripper(dout, close=False, label="8/10 abrir a garra")
            self._move(cell_approach, velocity, "9/10 subir após largar")
            home = self.controller.safety.validate_target(
                self.calibration.home, velocity)
            self._move(home, velocity, "10/10 recolha para HOME")

            self._log("colocação concluída")
            return MotionResult(
                True, f"Peça {symbol} colocada na casa ({row},{col}).",
                cell=cell, position=target)
        except (SafetyError, CalibrationError, RobotError) as exc:
            return self._fail(exc, cell)
        except Exception as exc:                                   # noqa: BLE001
            log.exception("falha inesperada na colocação")
            return self._fail(exc, cell)

    # ------------------------------------------------------------------ #
    def stop(self) -> None:
        """Paragem de emergência: marca a flag e para o movimento."""
        self.controller.safety.emergency.trigger()
        self.controller.stop()

    def reset_emergency(self) -> None:
        self.controller.safety.clear_emergency()


__all__ = ["MotionPlanner", "MotionResult"]
