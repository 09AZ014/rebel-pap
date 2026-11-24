r"""Testes da colocação física com garra (sem iRC real).

O `FakeCRIController` é local a este ficheiro: nenhum socket é aberto.
"""

from __future__ import annotations

import threading
import time
import types
import unittest
from unittest.mock import patch

from rebel_tictactoe import config
from rebel_tictactoe.robot.calibration import (BoardCalibration,
                                              CalibrationError)
from rebel_tictactoe.robot.motion import MotionPlanner
from rebel_tictactoe.robot.robot_controller import RobotController
from rebel_tictactoe.safety.safety import SafetyController


class FakeCRIController:
    """Simulador mínimo: regista comandos, move e emite STATUS frescos."""

    def __init__(self) -> None:
        self.connected = False
        self.commands: list[str] = []
        self.answer_events: dict = {}
        self.error_messages: dict = {}
        self.answer_events_lock = threading.Lock()
        self.jog_thread = None
        self.receive_thread = None
        self.sock = types.SimpleNamespace(
            shutdown=lambda *_: None, close=lambda: None)
        self._callback = None
        self._counter = 0
        self.robot_state = types.SimpleNamespace(
            position_robot=types.SimpleNamespace(X=217.4, Y=0.0, Z=271.7,
                                                 A=180.0, B=0.0, C=180.0),
            joints_current=types.SimpleNamespace(A1=0, A2=-20, A3=110,
                                                 A4=0, A5=90, A6=0),
            kinematics_state="NO_ERROR",
            active_control=True,
            error_states=[],
        )

    def register_status_callback(self, callback) -> None:
        self._callback = callback

    def connect(self, host, port, application_name="x",
                application_version="0") -> bool:
        self.connected = True
        return True

    def wait_for_kinematics_ready(self, timeout: float = 30) -> bool:
        return True

    def wait_for_status_update(self, timeout=None) -> None:
        if self._callback is not None:
            self._callback(self.robot_state)

    def send_command(self, command, register_answer=False,
                     fixed_answer_name=None):
        self.commands.append(command)
        self._counter += 1
        if command.startswith("CMD Move Cart"):
            parts = command.split()
            x, y, z, a, b, c = (float(v) for v in parts[3:9])
            self.robot_state.position_robot = types.SimpleNamespace(
                X=x, Y=y, Z=z, A=a, B=b, C=c)

            def fire() -> None:
                for _ in range(8):
                    if self._callback is not None:
                        self._callback(self.robot_state)
                    time.sleep(0.015)
            threading.Thread(target=fire, daemon=True).start()
        return self._counter

    async def _wait_for_answer_async(self, answer_id, timeout=None):
        return None

    def close(self) -> None:
        self.connected = False


def make_controller():
    fake = FakeCRIController()
    safety = SafetyController()
    controller = RobotController(safety=safety, client_factory=lambda: fake)
    controller.connect()
    safety.allow_motion(True)
    return controller, safety, fake


def placement_calibration(**overrides) -> BoardCalibration:
    calib = BoardCalibration(
        gripper_dout=5,
        release_height=10.0,
        approach_height=50.0,
        velocity=30.0,
    )
    for row in range(3):
        for col in range(3):
            calib.set_cell(row, col, {
                "x": 150.0 + 60 * col, "y": -100.0 + 60 * row,
                "z": 250.0, "a": 180.0, "b": 0.0, "c": 180.0})
    calib.set_pickup("X", {"x": 380.0, "y": 120.0, "z": 240.0,
                           "a": 180.0, "b": 0.0, "c": 180.0})
    calib.set_pickup("O", {"x": 380.0, "y": 60.0, "z": 240.0,
                           "a": 180.0, "b": 0.0, "c": 180.0})
    for key, value in overrides.items():
        setattr(calib, key, value)
    return calib


def moves(fake) -> list[str]:
    return [c for c in fake.commands if c.startswith("CMD Move Cart")]


def douts(fake) -> list[str]:
    return [c for c in fake.commands if c.startswith("CMD DOUT")]


class PickupCalibrationTests(unittest.TestCase):
    def test_pickup_roundtrip_json(self):
        calib = placement_calibration()
        restored = BoardCalibration.from_dict(calib.to_dict())
        self.assertEqual(380.0, restored.get_pickup_point("X")["x"])
        self.assertEqual(5, restored.gripper_dout)
        self.assertEqual(10.0, restored.release_height)

    def test_simbolo_de_recolha_invalido(self):
        calib = BoardCalibration()
        with self.assertRaises(CalibrationError):
            calib.set_pickup("T", {"x": 0, "y": 0, "z": 250,
                                   "a": 180, "b": 0, "c": 180})
        with self.assertRaises(CalibrationError):
            calib.get_pickup_point("X")

    def test_dout_invalido_no_json(self):
        with self.assertRaises(CalibrationError):
            BoardCalibration.from_dict({"gripper_dout": 999})


class PlaceSequenceTests(unittest.TestCase):
    def test_coloca_peca_com_sequencia_completa(self):
        controller, safety, fake = make_controller()
        planner = MotionPlanner(controller, placement_calibration())
        result = planner.place_piece(0, 2, "X")
        self.assertTrue(result.ok, result.message)

        steps = moves(fake)
        self.assertEqual(7, len(steps))
        # 1: aproximação à peça (z = 240 + 50)
        self.assertIn("290.000", steps[0])
        # 3: desce à peça
        self.assertIn("240.000", steps[1])
        # 5: sobe com a peça
        self.assertIn("290.000", steps[2])
        # 6: aproximação à casa (0,2) -> x=270, z=300
        self.assertIn("270.000", steps[3])
        self.assertIn("300.000", steps[3])
        # 7: larga 10 mm acima da casa (z=260)
        self.assertIn("260.000", steps[4])
        # 9: sobe após largar; 10: HOME
        self.assertIn("300.000", steps[5])
        self.assertIn("217.400", steps[6])

        gripper = douts(fake)
        self.assertEqual(3, len(gripper))     # abrir, fechar, abrir
        self.assertEqual("CMD DOUT 5 false", gripper[0])
        self.assertEqual("CMD DOUT 5 true", gripper[1])
        self.assertEqual("CMD DOUT 5 false", gripper[2])

        # Ordem correta dos comandos (movimentos repetem-se, por isso
        # compara-se a sequência, não um dicionário comando->índice).
        kinds = []
        for cmd in fake.commands:
            if cmd.startswith("CMD Move Cart"):
                kinds.append("move")
            elif cmd.startswith("CMD DOUT"):
                kinds.append("dout")
        self.assertEqual(
            ["move", "dout", "move", "dout", "move",
             "move", "move", "dout", "move", "move"], kinds)
        controller.close()

    def test_sem_ponto_de_recolha_nao_move(self):
        controller, safety, fake = make_controller()
        calib = placement_calibration()
        calib.clear_pickup("O")
        planner = MotionPlanner(controller, calib)
        result = planner.place_piece(1, 1, "O")
        self.assertFalse(result.ok)
        self.assertIn("recolha", result.message)
        self.assertEqual([], moves(fake))
        self.assertEqual([], douts(fake))
        controller.close()

    def test_sem_dout_nao_move(self):
        controller, safety, fake = make_controller()
        calib = placement_calibration()
        calib.gripper_dout = None
        with patch.object(config, "GRIPPER_DOUT", None):
            planner = MotionPlanner(controller, calib)
            result = planner.place_piece(0, 0, "X")
        self.assertFalse(result.ok)
        self.assertIn("DOUT", result.message)
        self.assertEqual([], moves(fake))
        controller.close()

    def test_movimentos_desativados_bloqueiam_colocacao(self):
        fake = FakeCRIController()
        safety = SafetyController()
        controller = RobotController(safety=safety, client_factory=lambda: fake)
        controller.connect()                    # sem allow_motion
        planner = MotionPlanner(controller, placement_calibration())
        result = planner.place_piece(0, 0, "X")
        self.assertFalse(result.ok)
        self.assertEqual([], moves(fake))
        self.assertEqual([], douts(fake))
        controller.close()

    def test_emergencia_bloqueia_colocacao(self):
        controller, safety, fake = make_controller()
        planner = MotionPlanner(controller, placement_calibration())
        safety.emergency.trigger()
        result = planner.place_piece(2, 2, "O")
        self.assertFalse(result.ok)
        self.assertIn("emergência", result.message.lower())
        self.assertEqual([], moves(fake))
        planner.reset_emergency()
        controller.close()

    def test_casa_sem_calibracao_nao_move(self):
        controller, safety, fake = make_controller()
        calib = placement_calibration()
        calib.clear_cell(2, 2)
        planner = MotionPlanner(controller, calib)
        result = planner.place_piece(2, 2, "X")
        self.assertFalse(result.ok)
        self.assertEqual([], moves(fake))
        controller.close()

    def test_release_height_invalido(self):
        controller, safety, fake = make_controller()
        calib = placement_calibration(release_height=80.0)
        planner = MotionPlanner(controller, calib)
        result = planner.place_piece(0, 0, "X")
        self.assertFalse(result.ok)
        self.assertIn("release_height", result.message)
        self.assertEqual([], moves(fake))
        controller.close()

    def test_dout_fora_dos_limites(self):
        controller, safety, fake = make_controller()
        calib = placement_calibration(gripper_dout=config.DOUT_MAX + 1)
        planner = MotionPlanner(controller, calib)
        result = planner.place_piece(0, 0, "X")
        self.assertFalse(result.ok)
        self.assertIn("DOUT", result.message)
        controller.close()


if __name__ == "__main__":
    unittest.main()
