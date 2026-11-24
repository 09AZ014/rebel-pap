r"""
rebel_tictactoe.safety.safety — validação e paragem de emergência.
=================================================================
Autoridade final: nenhum movimento chega ao iRC sem passar aqui.
Default fechado: ROBOT_ENABLED=False e apenas 127.0.0.1:3921.

A IA do jogo NUNCA importa este módulo nem o controlador — só escolhe casas.
"""

from __future__ import annotations

import math
import threading

from .. import config


class SafetyError(RuntimeError):
    """Movimento/ligação rejeitados por segurança."""


class EmergencyStop:
    """Flag de paragem de emergência partilhada entre interface e movimento."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def trigger(self) -> None:
        self._event.set()

    def clear(self) -> None:
        self._event.clear()

    def is_set(self) -> bool:
        return self._event.is_set()

    def check(self) -> None:
        if self._event.is_set():
            raise SafetyError("paragem de emergência ativa")


def _num(value: object, name: str) -> float:
    """Converte para float finito; rejeita bool/NaN/inf."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SafetyError(f"{name} não é numérico: {value!r}")
    v = float(value)
    if not math.isfinite(v):
        raise SafetyError(f"{name} não é finito: {value!r}")
    return v


class SafetyController:
    """Limites, modo de operação e validação de alvos/estado."""

    def __init__(self, simulation: bool = config.SIMULATION) -> None:
        self.simulation = simulation
        # Trava dupla: igual ao ROBOT_ENABLED=False de config; a interface
        # só ativa isto com uma ação explícita do utilizador.
        self.motion_allowed = config.ROBOT_ENABLED
        self.emergency = EmergencyStop()

    # ------------------------------------------------------------------ #
    # Permissões                                                          #
    # ------------------------------------------------------------------ #
    def allow_motion(self, allowed: bool) -> None:
        """Ativa/desativa a execução de movimentos (default: desativado)."""
        if allowed and not self.simulation:
            raise SafetyError("movimento bloqueado fora do modo simulação")
        self.motion_allowed = bool(allowed)

    def require_motion_allowed(self) -> None:
        if not self.motion_allowed:
            raise SafetyError(
                "movimentos desativados (ROBOT_ENABLED=False) — ativa "
                "'Permitir movimentos' na interface após validar a calibração")
        self.emergency.check()

    # ------------------------------------------------------------------ #
    # Ligação                                                             #
    # ------------------------------------------------------------------ #
    def validate_connection(self, host: str, port: int) -> tuple[str, int]:
        """Só permite o iRC local; bloqueia IPs de controladores físicos."""
        if host not in config.ALLOWED_HOSTS:
            raise SafetyError(
                f"ligação bloqueada a {host!r}: apenas {sorted(config.ALLOWED_HOSTS)}")
        if int(port) != config.ALLOWED_PORT:
            raise SafetyError(
                f"porta bloqueada: {port} (permitida: {config.ALLOWED_PORT})")
        return host, int(port)

    # ------------------------------------------------------------------ #
    # Alvos                                                               #
    # ------------------------------------------------------------------ #
    def validate_joints(self, joints: dict) -> dict[str, float]:
        out: dict[str, float] = {}
        for axis, (lo, hi) in config.JOINT_LIMITS.items():
            key = axis.lower()
            if key not in joints:
                raise SafetyError(f"junta em falta: {key}")
            v = _num(joints[key], f"junta {axis}")
            if not lo <= v <= hi:
                raise SafetyError(f"junta {axis}={v:.1f}° fora de [{lo}, {hi}]")
            out[key] = v
        return out

    def validate_target(self, pos: dict, velocity: float) -> dict[str, float]:
        """Valida uma posição cartesiana completa antes de a enviar."""
        if not self.simulation:
            raise SafetyError("movimentos reais bloqueados (SIMULATION=False)")

        out: dict[str, float] = {}
        for axis in ("x", "y", "z", "a", "b", "c"):
            if axis not in pos:
                raise SafetyError(f"posição sem coordenada {axis!r}")
            out[axis] = _num(pos[axis], axis)

        lo, hi = config.XYZ_LIMITS["x"]
        if not lo <= out["x"] <= hi:
            raise SafetyError(f"x={out['x']:.1f} fora de [{lo}, {hi}] mm")
        lo, hi = config.XYZ_LIMITS["y"]
        if not lo <= out["y"] <= hi:
            raise SafetyError(f"y={out['y']:.1f} fora de [{lo}, {hi}] mm")
        lo, hi = config.XYZ_LIMITS["z"]
        if not lo <= out["z"] <= hi:
            raise SafetyError(f"z={out['z']:.1f} fora de [{lo}, {hi}] mm")
        if out["z"] < config.Z_MIN:
            raise SafetyError(
                f"z={out['z']:.1f} abaixo da altura mínima segura {config.Z_MIN}")

        for axis in ("a", "b", "c"):
            lo, hi = config.ORIENTATION_LIMITS[axis]
            if not lo <= out[axis] <= hi:
                raise SafetyError(
                    f"orientação {axis.upper()}={out[axis]:.1f}° fora de [{lo}, {hi}]")

        v = _num(velocity, "velocity")
        if not config.MIN_VELOCITY <= v <= config.MAX_VELOCITY:
            raise SafetyError(
                f"velocidade {v} fora de [{config.MIN_VELOCITY}, {config.MAX_VELOCITY}]")
        return out

    # ------------------------------------------------------------------ #
    # Estado do robô                                                      #
    # ------------------------------------------------------------------ #
    def validate_state(self, state: dict) -> None:
        """Exige ligação ativa, controlo e cinemática sem erro."""
        if not state.get("connected"):
            raise SafetyError("robô não está ligado")
        if not state.get("active"):
            raise SafetyError("sem controlo ativo no iRC")
        kinematics = str(state.get("kinematics", "")).upper()
        if "NO_ERROR" not in kinematics and "OK" not in kinematics:
            raise SafetyError(f"cinemática inválida: {kinematics or 'desconhecida'}")
        errors = state.get("errors") or []
        if errors:
            raise SafetyError(f"erros ativos no robô: {errors}")
        self.emergency.check()

    # ------------------------------------------------------------------ #
    def clear_emergency(self) -> None:
        self.emergency.clear()


__all__ = ["SafetyError", "EmergencyStop", "SafetyController"]
