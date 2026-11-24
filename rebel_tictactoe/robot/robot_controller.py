r"""
rebel_tictactoe.robot.robot_controller — comunicação CRI com o iRC.
==================================================================
Camada única que fala com o cri_lib 0.4.0 (adaptada do padrão já testado em
rebel_gestos.py, sem o importar — projeto independente):
  connect -> CMD SetActive true -> CMD Enable -> kinematics -> Override
  movimento: CMD Move Cart ... -> espera por STATUS no alvo
  paragem: CMD Move Stop; fecho: Disable -> SetActive false -> QUIT

Nenhum método aceita coordenadas sem passar pelo SafetyController.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
import time

from .. import config
from ..safety.safety import SafetyController, SafetyError

log = logging.getLogger(__name__)

CART_TARGET_TOL = 3.0        # mm
ORIENTATION_TARGET_TOL = 3.0 # graus


class RobotError(RuntimeError):
    """Erro genérico de robô/ligação."""


class RobotNotConnected(RobotError):
    """Operação pedida sem ligação ativa."""


class RobotMotionTimeout(RobotError):
    """O alvo não foi confirmado dentro do tempo limite."""


class RobotController:
    """Ligação CRI + leitura de estado + movimentos cartesianos validados."""

    def __init__(self, host: str = config.HOST, port: int = config.PORT,
                 safety: SafetyController | None = None,
                 client_factory=None) -> None:
        self.host = host
        self.port = port
        self.safety = safety or SafetyController()
        self._client_factory = client_factory     # injetável nos testes
        self.robot = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._connected = False
        self._active = False
        self._enabled = False
        self._healthy = True
        self._status_lock = threading.Lock()
        self._status_seq = 0
        self._status_at = 0.0
        self._move_lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # Propriedades                                                        #
    # ------------------------------------------------------------------ #
    @property
    def connected(self) -> bool:
        return self._connected and self._healthy

    @property
    def healthy(self) -> bool:
        return self._healthy

    # ------------------------------------------------------------------ #
    # Ligação                                                             #
    # ------------------------------------------------------------------ #
    def _make_client(self):
        if self._client_factory is not None:
            return self._client_factory()
        try:
            from cri_lib import CRIController  # import tardio: testes sem cri_lib
        except ImportError as exc:
            raise RobotError(
                "cri_lib não instalada — pip install -e CRI-Python-Lib") from exc
        return CRIController()

    def connect(self) -> bool:
        """Sequência de ligação validada (apenas loopback:3921)."""
        host, port = self.safety.validate_connection(self.host, self.port)
        if self._connected:
            return True

        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self.robot = self._make_client()
        self.robot.register_status_callback(self._on_status)
        self.robot.connect(host, port,
                           application_name="ReBeL-TicTacToe",
                           application_version="1.0.0")
        self._connected = True
        self._healthy = True

        try:
            self._command("CMD SetActive true", answer_name="Active_true")
            self._active = True
            self._command("CMD Enable")
            self._enabled = True
            if not self.robot.wait_for_kinematics_ready(timeout=config.ACK_TIMEOUT):
                raise RobotError("a cinemática não ficou pronta")
            self._command("CMD Override 100.0")
            # Um primeiro STATUS é necessário para validar alvos (frescura).
            try:
                wait_status = getattr(self.robot, "wait_for_status_update", None)
                if callable(wait_status):
                    wait_status(timeout=min(config.ACK_TIMEOUT, 3.0))
            except Exception as exc:                       # noqa: BLE001
                log.warning("sem STATUS inicial: %s", exc)
        except Exception:
            self._healthy = False
            self._force_close()
            raise
        log.info("ligado ao iRC %s:%d", host, port)
        return True

    # ------------------------------------------------------------------ #
    # Camada de comandos com CMDACK (padrão rebel_gestos.py)              #
    # ------------------------------------------------------------------ #
    def _discard_answer(self, answer_id: str | int) -> None:
        key = str(answer_id)
        lock = getattr(self.robot, "answer_events_lock", None)
        events = getattr(self.robot, "answer_events", None)
        errors = getattr(self.robot, "error_messages", None)
        if lock is None or events is None:
            return
        with lock:
            events.pop(key, None)
            if errors is not None:
                errors.pop(key, None)

    def _command(self, command: str, *, answer_name: str | None = None,
                 timeout: float = config.ACK_TIMEOUT) -> None:
        if not self.connected or self.robot is None:
            raise RobotNotConnected("sem ligação ao iRC")
        msg_id = None
        answer_id: str | int | None = None
        try:
            msg_id = self.robot.send_command(
                command, register_answer=True, fixed_answer_name=answer_name)
            answer_id = answer_name if answer_name is not None else msg_id
            error = self._loop.run_until_complete(
                self.robot._wait_for_answer_async(answer_id, timeout=timeout))
        except Exception as exc:
            self._discard_answer(answer_id if answer_id is not None else
                                 (msg_id if msg_id is not None else ""))
            if "Did not receive" in str(exc) and "answer within" in str(exc):
                raise RobotError(f"sem CMDACK em {timeout:.1f}s: {command}") from exc
            raise RobotError(f"falha CRI: {exc}") from exc
        if error is not None:
            raise RobotError(f"comando rejeitado: {error}")

    # ------------------------------------------------------------------ #
    # Estado                                                              #
    # ------------------------------------------------------------------ #
    def _on_status(self, _state) -> None:
        with self._status_lock:
            self._status_seq += 1
            self._status_at = time.monotonic()

    def _status_info(self) -> tuple[int, float]:
        with self._status_lock:
            return self._status_seq, self._status_at

    def _status_age(self) -> float:
        _, at = self._status_info()
        return float("inf") if at == 0.0 else time.monotonic() - at

    def get_state(self) -> dict:
        """Estado compacto para a interface e para a segurança."""
        if not self.connected or self.robot is None:
            return {"connected": False, "active": False, "position": None,
                    "joints": None, "kinematics": "DESCONHECIDA", "errors": []}
        st = self.robot.robot_state
        pos = st.position_robot
        joints = st.joints_current

        kinematics = "DESCONHECIDA"
        try:
            kinematics = str(getattr(st, "kinematics_state", "DESCONHECIDA"))
            kinematics = kinematics.split(".")[-1]
        except Exception:
            pass

        errors: list[str] = []
        try:
            errs = getattr(st, "error_states", None) or []
            for err in errs:
                if not err:
                    continue
                for name in ("over_temp", "estop_lowv", "motor_not_enabled",
                             "com", "position_lag", "ENC", "overcurrent", "driver"):
                    if getattr(err, name, False):
                        errors.append(name)
        except Exception:
            pass
        errors = sorted(set(errors))

        return {
            "connected": self.connected,
            "active": bool(getattr(st, "active_control", self._active)),
            "position": {"x": round(pos.X, 1), "y": round(pos.Y, 1),
                         "z": round(pos.Z, 1), "a": round(pos.A, 1),
                         "b": round(pos.B, 1), "c": round(pos.C, 1)},
            "joints": {ax.lower(): round(getattr(joints, ax), 2)
                       for ax in ("A1", "A2", "A3", "A4", "A5", "A6")},
            "kinematics": kinematics,
            "errors": errors,
        }

    # ------------------------------------------------------------------ #
    # Movimento                                                           #
    # ------------------------------------------------------------------ #
    def move_cartesian(self, x: float, y: float, z: float,
                       a: float | None = None, b: float | None = None,
                       c: float | None = None, *,
                       velocity: float | None = None) -> dict:
        """Move para uma posição cartesiana e confirma o alvo por STATUS."""
        if not self.connected:
            raise RobotNotConnected("sem ligação ao iRC")
        self.safety.require_motion_allowed()

        state = self.get_state()
        self.safety.validate_state(state)

        pos = state["position"]
        target = {
            "x": x, "y": y, "z": z,
            "a": pos["a"] if a is None else a,
            "b": pos["b"] if b is None else b,
            "c": pos["c"] if c is None else c,
        }
        target = self.safety.validate_target(target, velocity or 30.0)

        if self._status_age() > config.STATUS_STALE_TIMEOUT:
            raise RobotError(
                f"STATUS com {self._status_age():.1f}s — ligação não é fiável")

        command = (f"CMD Move Cart {target['x']:.3f} {target['y']:.3f} "
                   f"{target['z']:.3f} {target['a']:.3f} {target['b']:.3f} "
                   f"{target['c']:.3f} 0 0 0 {float(velocity or 30.0):.1f} #base")
        with self._move_lock:
            status_before, _ = self._status_info()
            self._command(command)
            try:
                self._wait_settled(target, status_before)
            except RobotMotionTimeout:
                self.stop()
                raise
            except RobotError:
                self.stop()
                raise
        return target

    def _at_target(self, target: dict) -> bool:
        st = self.robot.robot_state
        pos = st.position_robot
        linear = all(abs(getattr(pos, ax.upper()) - target[ax]) <= CART_TARGET_TOL
                     for ax in ("x", "y", "z"))
        angular = all(
            abs((getattr(pos, ax.upper()) - target[ax] + 180) % 360 - 180)
            <= ORIENTATION_TARGET_TOL
            for ax in ("a", "b", "c"))
        return linear and angular

    def _wait_settled(self, target: dict, status_before: int) -> None:
        """Exige STATUS novos e consecutivos no alvo — nunca aceita snapshot."""
        deadline = time.monotonic() + config.MOVE_TIMEOUT
        last_seq = status_before
        stable = 0
        while time.monotonic() < deadline:
            if self._status_age() > config.STATUS_STALE_TIMEOUT:
                raise RobotError(
                    f"sem STATUS há {self._status_age():.1f}s durante movimento")
            self.safety.emergency.check()
            seq, _ = self._status_info()
            if seq > last_seq:
                last_seq = seq
                stable = stable + 1 if self._at_target(target) else 0
                if stable >= config.SETTLED_STATUS_SAMPLES:
                    return
            time.sleep(0.01)
        raise RobotMotionTimeout(
            f"alvo não confirmado em {config.MOVE_TIMEOUT:.0f}s")

    # ------------------------------------------------------------------ #
    # Saídas digitais (garra)                                             #
    # ------------------------------------------------------------------ #
    def set_digital_output(self, dout_id: int, value: bool, *,
                           settle: float = 0.0) -> None:
        """Aciona uma saída digital do iRC (ex.: garra) após validação."""
        if not self.connected:
            raise RobotNotConnected("sem ligação ao iRC")
        self.safety.require_motion_allowed()
        self.safety.emergency.check()
        if isinstance(dout_id, bool) or not isinstance(dout_id, int):
            raise SafetyError(f"DOUT inválido: {dout_id!r}")
        if not 0 <= dout_id <= config.DOUT_MAX:
            raise SafetyError(
                f"DOUT {dout_id} fora de 0..{config.DOUT_MAX}")
        self._command(f"CMD DOUT {dout_id} {str(bool(value)).lower()}")
        if settle > 0:
            time.sleep(min(float(settle), 3.0))

    def stop(self) -> None:
        """Paragem de movimento tolerante a falhas (nunca bloqueia a UI)."""
        if not self.connected or self.robot is None:
            return
        try:
            self._command("CMD Move Stop", timeout=min(config.ACK_TIMEOUT, 2.0))
        except Exception as exc:
            log.warning("stop falhou: %s", exc)

    # ------------------------------------------------------------------ #
    # Fecho                                                               #
    # ------------------------------------------------------------------ #
    def _force_close(self) -> None:
        self._healthy = False
        self._connected = False
        self._active = self._enabled = False
        if self.robot is None:
            return
        self.robot.connected = False
        for attr in ("jog_thread", "receive_thread"):
            worker = getattr(self.robot, attr, None)
            if worker is not None and hasattr(worker, "is_alive") and worker.is_alive():
                worker.join(timeout=0.3)
        sock = getattr(self.robot, "sock", None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock.close()
            except Exception:
                pass

    def close(self) -> None:
        """Fecho limpo: Disable -> SetActive false -> QUIT -> transporte."""
        try:
            if self.connected and self.robot is not None:
                if self._enabled:
                    self._command("CMD Disable")
                if self._active:
                    self._command("CMD SetActive false", answer_name="Active_false")
                try:
                    self.robot.send_command("QUIT")
                except Exception:
                    pass
        except Exception as exc:
            log.warning("fecho CRI: %s", exc)
        finally:
            self._force_close()
            try:
                if self._loop is not None and not self._loop.is_closed():
                    self._loop.close()
            except Exception:
                pass
            self._loop = None
            log.info("ligação CRI fechada")


__all__ = ["RobotController", "RobotError", "RobotNotConnected",
           "RobotMotionTimeout"]
