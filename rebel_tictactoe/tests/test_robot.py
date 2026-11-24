r"""Testes do robô (categorias 14-17) com um CRIController FALSO.

Nenhum teste abre sockets nem liga ao iRC real: o `FakeCRIController`
implementa a mesma superfície usada por robot_controller.py.
"""

from __future__ import annotations

import threading
import time
import types
import unittest
from unittest.mock import patch

from rebel_tictactoe import config
from rebel_tictactoe.robot.calibration import BoardCalibration
from rebel_tictactoe.robot.motion import MotionPlanner
from rebel_tictactoe.robot.robot_controller import (RobotController,
                                                    RobotMotionTimeout)
from rebel_tictactoe.safety.safety import SafetyController, SafetyError


class FakeCRIController:
    """Simulador mínimo compatível com a API do cri_lib usada pelo controlador."""

    def __init__(self, *, move: bool = True, connected: bool = True) -> None:
        self.connected = False
        self._should_connect = connected
        self.commands: list[str] = []
        self.answer_events_lock = threading.Lock()
        self.answer_events: dict = {}
        self.error_messages: dict = {}
        self.jog_thread = None
        self.receive_thread = None
        self.sock = types.SimpleNamespace(
            shutdown=lambda *_: None, close=lambda: None)
        self._callback = None
        self._move = move
        self._counter = 0
        self.robot_state = types.SimpleNamespace(
            position_robot=types.SimpleNamespace(X=217.4, Y=0.0, Z=271.7,
                                                 A=180.0, B=0.0, C=180.0),
            joints_current=types.SimpleNamespace(A1=0, A2=-20, A3=110,
                                                 A4=0, A5=90, A6=0),
            kinematics_state=types.SimpleNamespace(name="NO_ERROR",
                                                   __str__=lambda s: "NO_ERROR"),
            active_control=True,
            error_states=[],
        )
        self.robot_state.kinematics_state = "NO_ERROR"

    # -- superfície CRI ------------------------------------------------- #
    def register_status_callback(self, callback) -> None:
        self._callback = callback

    def connect(self, host, port, application_name="x",
                application_version="0") -> bool:
        if not self._should_connect:
            raise ConnectionRefusedError("simulado: sem iRC")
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
        if command.startswith("CMD Move Cart") and self._move:
            self._simulate_motion(command)
        return self._counter

    async def _wait_for_answer_async(self, answer_id, timeout=None):
        return None

    def _simulate_motion(self, command: str) -> None:
        parts = command.split()
        x, y, z, a, b, c = (float(v) for v in parts[3:9])
        if self._move:
            self.robot_state.position_robot = types.SimpleNamespace(
                X=x, Y=y, Z=z, A=a, B=b, C=c)

            def fire() -> None:
                for _ in range(8):
                    if self._callback is not None:
                        self._callback(self.robot_state)
                    time.sleep(0.015)
            threading.Thread(target=fire, daemon=True).start()

    def close(self) -> None:
        self.connected = False


def make_controller(fake=None, *, motion: bool = True) -> tuple:
    fake = fake or FakeCRIController()
    safety = SafetyController()
    controller = RobotController(safety=safety,
                                 client_factory=lambda: fake)
    controller.connect()
    if motion:
        safety.allow_motion(True)
    return controller, safety, fake


def full_calibration() -> BoardCalibration:
    calib = BoardCalibration()
    for row in range(3):
        for col in range(3):
            calib.set_cell(row, col, {
                "x": 150.0 + 60 * col, "y": -100.0 + 60 * row,
                "z": 250.0, "a": 180.0, "b": 0.0, "c": 180.0})
    return calib


class ConnectionTests(unittest.TestCase):
    """15. Comunicação com o simulador."""

    def test_sequencia_de_ligacao(self):
        controller, safety, fake = make_controller()
        self.assertTrue(controller.connected)
        self.assertIn("CMD SetActive true", fake.commands)
        self.assertIn("CMD Enable", fake.commands)
        self.assertIn("CMD Override 100.0", fake.commands)
        state = controller.get_state()
        self.assertTrue(state["connected"])
        self.assertEqual(217.4, state["position"]["x"])
        controller.close()

    def test_apenas_loopback_e_porta_3921(self):
        safety = SafetyController()
        with self.assertRaises(SafetyError):
            safety.validate_connection("192.168.3.11", 3921)
        with self.assertRaises(SafetyError):
            safety.validate_connection("127.0.0.1", 3920)
        self.assertEqual(("127.0.0.1", 3921),
                         safety.validate_connection("127.0.0.1", 3921))


class CommunicationFailureTests(unittest.TestCase):
    """16. Falhas de comunicação."""

    def test_ligacao_recusada_nao_fica_ligada(self):
        fake = FakeCRIController(connected=False)
        controller = RobotController(safety=SafetyController(),
                                     client_factory=lambda: fake)
        with self.assertRaises(Exception):
            controller.connect()
        self.assertFalse(controller.connected)

    def test_movimento_sem_ligacao(self):
        controller = RobotController(safety=SafetyController(),
                                     client_factory=FakeCRIController)
        with self.assertRaises(Exception):
            controller.move_cartesian(200, 0, 250, velocity=30)

    def test_comando_rejeitado_levanta_erro(self):
        controller, safety, fake = make_controller()
        fake.error_messages = {}

        async def reject(_answer_id, timeout=None):
            return "Movement not allowed"
        fake._wait_for_answer_async = reject
        with self.assertRaises(Exception):
            controller.move_cartesian(200, 0, 250, velocity=30)
        controller.close()

    def test_stop_tolerante_a_falha(self):
        controller, safety, fake = make_controller()
        controller._healthy = False
        controller.stop()          # não deve levantar
        controller.close()


class ValidationTests(unittest.TestCase):
    """14. Validação de movimentos."""

    def test_z_abaixo_do_minimo(self):
        safety = SafetyController()
        with self.assertRaises(SafetyError):
            safety.validate_target(
                {"x": 200, "y": 0, "z": config.Z_MIN - 10,
                 "a": 180, "b": 0, "c": 180}, 30)

    def test_velocidade_excessiva(self):
        safety = SafetyController()
        with self.assertRaises(SafetyError):
            safety.validate_target(
                {"x": 200, "y": 0, "z": 250, "a": 180, "b": 0, "c": 180},
                config.MAX_VELOCITY + 10)

    def test_fora_dos_limites_cartesianos(self):
        safety = SafetyController()
        with self.assertRaises(SafetyError):
            safety.validate_target(
                {"x": 5000, "y": 0, "z": 250, "a": 180, "b": 0, "c": 180}, 30)

    def test_movimento_so_com_permissao(self):
        controller, safety, fake = make_controller(motion=False)
        with self.assertRaises(SafetyError):
            controller.move_cartesian(200, 0, 250, velocity=30)
        self.assertFalse(any(c.startswith("CMD Move Cart")
                             for c in fake.commands))
        controller.close()

    def test_estado_com_erro_bloqueia(self):
        controller, safety, fake = make_controller()
        fake.robot_state.kinematics_state = "OUT_OF_WORKING_SPACE"
        with self.assertRaises(SafetyError):
            controller.move_cartesian(200, 0, 250, velocity=30)
        controller.close()


class MotionTests(unittest.TestCase):
    """17. Interrupção de movimentos + sequência de apontar."""

    def test_sem_status_interrompe_e_para(self):
        controller, safety, fake = make_controller()
        fake._move = False                     # nunca atualiza posição
        fake._simulate_motion = lambda command: None
        fake._callback(fake.robot_state)       # STATUS fresco antes do movimento
        with patch.object(config, "STATUS_STALE_TIMEOUT", 0.05):
            with self.assertRaises(Exception):
                controller.move_cartesian(200, 0, 250, velocity=30)
        self.assertIn("CMD Move Stop", fake.commands)
        controller.close()

    def test_timeout_para_movimento(self):
        controller, safety, fake = make_controller()
        fake._move = False

        def move_but_never_reach(command: str) -> None:
            parts = command.split()
            x, y, z, a, b, c = (float(v) for v in parts[3:9])
            fake.robot_state.position_robot = types.SimpleNamespace(
                X=x + 50, Y=y, Z=z, A=a, B=b, C=c)
            for _ in range(40):
                if fake._callback is not None:
                    fake._callback(fake.robot_state)
                time.sleep(0.01)
        fake._simulate_motion = move_but_never_reach
        fake._callback(fake.robot_state)       # STATUS fresco antes do movimento
        with patch.object(config, "MOVE_TIMEOUT", 0.15):
            with self.assertRaises(RobotMotionTimeout):
                controller.move_cartesian(200, 0, 250, velocity=30)
        self.assertIn("CMD Move Stop", fake.commands)
        controller.close()

    def test_apontar_executa_aproximacao_ponto_e_recolha(self):
        controller, safety, fake = make_controller()
        planner = MotionPlanner(controller, full_calibration())
        result = planner.point_to_cell(0, 2)
        self.assertTrue(result.ok, result.message)
        moves = [c for c in fake.commands if c.startswith("CMD Move Cart")]
        self.assertEqual(3, len(moves))
        # aproximação: z = 250 + 50
        self.assertIn("300.000", moves[0])
        # ponto da casa (linha 0, coluna 2): x é o 4.º token
        self.assertIn("270.000", moves[1].split()[3])
        # recolha para HOME
        self.assertIn("217.400", moves[2])
        controller.close()

    def test_casa_sem_calibracao_nao_move(self):
        controller, safety, fake = make_controller()
        planner = MotionPlanner(controller, BoardCalibration())
        result = planner.point_to_cell(0, 0)
        self.assertFalse(result.ok)
        self.assertFalse(any(c.startswith("CMD Move Cart")
                             for c in fake.commands))
        controller.close()

    def test_paragem_de_emergencia_bloqueia(self):
        controller, safety, fake = make_controller()
        planner = MotionPlanner(controller, full_calibration())
        safety.emergency.trigger()
        result = planner.point_to_cell(1, 1)
        self.assertFalse(result.ok)
        self.assertIn("emergência", result.message.lower())
        self.assertFalse(any(c.startswith("CMD Move Cart")
                             for c in fake.commands))
        planner.reset_emergency()
        controller.close()

    def test_movimentos_desativados_por_defeito(self):
        fake = FakeCRIController()
        safety = SafetyController()
        controller = RobotController(safety=safety,
                                     client_factory=lambda: fake)
        controller.connect()
        planner = MotionPlanner(controller, full_calibration())
        result = planner.point_to_cell(2, 2)
        self.assertFalse(result.ok)
        self.assertFalse(safety.motion_allowed)
        controller.close()


if __name__ == "__main__":
    unittest.main()
