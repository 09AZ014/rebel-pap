r"""
rebel_ai.safety — SafetyController: a autoridade final do sistema.
=================================================================
Nada chega ao iRC sem passar aqui. A IA propõe; a segurança decide.
Reutiliza os limites de rebel_gestos (JOINT_LIMITS, Z_MIN, VEL_*) e
valida em três fases:
  1. estrutura (contrato commands.py);
  2. valores (limites A1-A6, XYZ, Z_MIN, velocidade, nº de ações);
  3. runtime (estado do robô antes/depois de cada ação).
"""

from __future__ import annotations

import math

from rebel_ai import commands as C
from rebel_ai.config import (
    JOINT_LIMITS, XYZ_LIMITS, Z_MIN, MAX_ACTIONS_PER_REQUEST, MAX_VELOCITY,
)

# HOME reutilizado do rebel_gestos (fonte única de verdade)
from rebel_gestos import HOME_X, HOME_Y, HOME_Z  # noqa: F401  (reexportado)

_AXES = ("a1", "a2", "a3", "a4", "a5", "a6")


def _num(value: object) -> float | None:
    """Converte para float se for número finito; None caso contrário.
    Booleans são rejeitados (bool é subclasse de int)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    return None


class SafetyController:
    """Valida planos estruturados e o estado do robô. Autoridade final."""

    def __init__(self, simulation: bool = True):
        self.simulation = simulation
        self.last_validation: list[str] = []   # log da última validação

    # ------------------------------------------------------------------ #
    # 1. Estrutura — contrato rígido                                      #
    # ------------------------------------------------------------------ #
    def validate_structure(self, plan: dict | None) -> C.Plan | None:
        """Devolve C.Plan normalizado, ou None se a estrutura for inválida."""
        self.last_validation = []
        if plan is None:
            self.last_validation.append("resposta da IA não é JSON válido")
            return None
        normalized = C.normalize_plan(plan)
        if normalized is None:
            self.last_validation.append(
                "estrutura do plano inválida (intent/actions/type desconhecidos "
                "ou campos extra)")
            return None
        return C.Plan(
            intent=normalized["intent"],
            actions=normalized["actions"],
            reason=str(normalized.get("reason", "")),
            source="ai",
        )

    # ------------------------------------------------------------------ #
    # 2. Valores — limites numéricos                                      #
    # ------------------------------------------------------------------ #
    def validate_plan(self, plan: C.Plan | None, robot_state: dict | None = None) -> C.Plan:
        """Valida valores de TODAS as ações. Lança SafetyError se algo estiver mal."""
        if plan is None:
            raise C.SafetyError("plano ausente ou inválido")
        self.last_validation = []
        actions = plan.actions
        v = self.last_validation

        if len(actions) > MAX_ACTIONS_PER_REQUEST:
            raise C.SafetyError(
                f"demasiadas ações ({len(actions)} > {MAX_ACTIONS_PER_REQUEST})")

        for i, action in enumerate(actions, 1):
            atype = action["type"]
            prefix = f"ação {i} ({atype})"

            if atype == "gesture":
                name = action.get("name", "")
                if name not in C.GESTURE_NAMES:
                    raise C.SafetyError(f"{prefix}: gesto desconhecido '{name}'")
                v.append(f"{prefix}: gesto '{name}' OK")

            elif atype in ("home", "stop"):
                v.append(f"{prefix}: OK")

            elif atype == "cartesian":
                vals = {}
                for axis in C.NUMERIC_FIELDS["cartesian"]:
                    num = _num(action.get(axis))
                    if num is None:
                        raise C.SafetyError(f"{prefix}: {axis} ausente ou não numérico")
                    vals[axis] = num
                self._check_xyz(vals, prefix, v)

                velocity = action.get("velocity")
                if velocity is not None:
                    velocity = _num(velocity)
                    if velocity is None or not (0 < velocity <= MAX_VELOCITY):
                        raise C.SafetyError(
                            f"{prefix}: velocity inválida (0 < v <= {MAX_VELOCITY:g})")
                else:
                    velocity = C.VELOCITY_DEFAULTS["cartesian"]
                action["velocity"] = velocity
                v.append(f"{prefix}: X/Y/Z/A/B/C dentro dos limites, v={velocity:g}")

            elif atype == "joints":
                vals = {}
                for axis in C.NUMERIC_FIELDS["joints"]:
                    num = _num(action.get(axis))
                    if num is None:
                        raise C.SafetyError(f"{prefix}: {axis} ausente ou não numérico")
                    vals[axis] = num
                for axis in _AXES:
                    lo, hi = JOINT_LIMITS[axis.upper()]
                    if not (lo <= vals[axis] <= hi):
                        raise C.SafetyError(
                            f"{prefix}: {axis}={vals[axis]:.1f} fora dos limites "
                            f"[{lo:g}, {hi:g}]")
                velocity = action.get("velocity")
                if velocity is not None:
                    velocity = _num(velocity)
                    if velocity is None or not (0 < velocity <= MAX_VELOCITY):
                        raise C.SafetyError(
                            f"{prefix}: velocity inválida (0 < v <= {MAX_VELOCITY:g})")
                else:
                    velocity = C.VELOCITY_DEFAULTS["joints"]
                action["velocity"] = velocity
                v.append(f"{prefix}: A1-A6 dentro dos limites, v={velocity:g}")

            elif atype == "pick":
                px = _num(action.get("x"))
                py = _num(action.get("y"))
                if px is None or py is None:
                    raise C.SafetyError(f"{prefix}: x/y ausentes ou não numéricos")
                if not (0.0 < px <= 400.0):
                    raise C.SafetyError(f"{prefix}: x={px:.1f} fora do alcance prático (0, 400]")
                if not (-250.0 <= py <= 250.0):
                    raise C.SafetyError(f"{prefix}: y={py:.1f} fora do alcance (±250)")
                action["x"], action["y"] = px, py
                v.append(f"{prefix}: pick em ({px:g}, {py:g}) OK")

            else:
                raise C.SafetyError(f"{prefix}: tipo desconhecido '{atype}'")

        return plan

    def _check_xyz(self, vals: dict[str, float], prefix: str, v: list[str]) -> None:
        """Valida X/Y/Z contra XYZ_LIMITS e A/B/C como ângulos ±179/±95."""
        for axis in ("X", "Y", "Z"):
            lo, hi = XYZ_LIMITS[axis]
            value = vals[axis.lower()]
            if not (lo <= value <= hi):
                raise C.SafetyError(
                    f"{prefix}: {axis.lower()}={value:.1f} fora dos limites [{lo:g}, {hi:g}]")
            if axis == "Z" and value < Z_MIN:
                raise C.SafetyError(
                    f"{prefix}: Z={value:.1f} abaixo de Z_MIN ({Z_MIN:g})")
        # A/B/C são ORIENTAÇÃO cartesiana (não limites de juntas!):
        # o HOME do ReBeL usa A=180, C=180, pelo que o intervalo é ±180.
        # Os limites ±179 aplicam-se às JUNTAS (validado em 'joints').
        for axis in ("A", "B", "C"):
            value = vals[axis.lower()]
            if not (-180.0 <= value <= 180.0):
                raise C.SafetyError(f"{prefix}: {axis.lower()}={value:.1f} fora de ±180")

    # ------------------------------------------------------------------ #
    # 3. Runtime — estado do robô antes/depois                            #
    # ------------------------------------------------------------------ #
    def check_robot_state(self, state: dict, phase: str) -> None:
        """Valida o estado reportado pelo robô. Lança SafetyError se inseguro.

        state: {"position": {...}, "joints": {...}, "error": str, "kinematics": str}
        """
        error = str(state.get("error", "")).strip()
        kin = str(state.get("kinematics", "")).strip()
        pos = state.get("position", {})
        z = pos.get("z")

        if error and error.lower() not in ("noerror", "no_error", ""):
            raise C.SafetyError(f"[{phase}] robô com erro: {error}")
        if kin and kin.lower() not in ("ok", "kinok", "kinematics_ok", "no_error"):
            raise C.SafetyError(f"[{phase}] cinemática não OK: {kin}")
        if isinstance(z, (int, float)) and z < Z_MIN:
            raise C.SafetyError(f"[{phase}] Z={z:.1f} abaixo de Z_MIN ({Z_MIN:g})")

    # ------------------------------------------------------------------ #
    # Helpers                                                             #
    # ------------------------------------------------------------------ #
    def describe_plan(self, plan: C.Plan) -> list[str]:
        """Linhas legíveis do plano para mostrar no terminal."""
        lines = []
        for i, action in enumerate(plan.actions, 1):
            atype = action["type"]
            if atype == "gesture":
                lines.append(f"{i}. gesto '{action.get('name')}'")
            elif atype == "home":
                lines.append(f"{i}. voltar à posição inicial (home)")
            elif atype == "stop":
                lines.append(f"{i}. PARAR movimento")
            elif atype == "cartesian":
                lines.append(
                    f"{i}. mover TCP para X={action['x']:g} Y={action['y']:g} "
                    f"Z={action['z']:g} A={action['a']:g} B={action['b']:g} "
                    f"C={action['c']:g} (v={action['velocity']:g})")
            elif atype == "joints":
                axes = ", ".join(f"{ax}={action[ax]:g}" for ax in _AXES)
                lines.append(f"{i}. mover juntas {axes} (v={action['velocity']:g})")
            elif atype == "pick":
                lines.append(f"{i}. apanhar objeto em ({action['x']:g}, {action['y']:g})")
        return lines

    def is_dangerous(self, plan: C.Plan) -> bool:
        """Planos que exigem confirmação do utilizador antes de executar."""
        risky = {"cartesian", "joints", "pick"}
        return any(a["type"] in risky for a in plan.actions)
