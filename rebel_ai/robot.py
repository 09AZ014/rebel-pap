r"""
rebel_ai.robot — RobotSession: executa APENAS planos validados.
==============================================================
Reutiliza RebelPlayer/CRIChannel/GESTOS/validate_gesto de rebel_gestos.
Nenhum comando chega aqui sem passar pelo SafetyController (ver assistant.py).

Modo teste/`--test`: TestRobotSession simula o robô (sem iRC).
"""

from __future__ import annotations

from rebel_ai import commands as C
from rebel_ai.config import SIMULATION, require_real_mode_ack
from rebel_gestos import GESTOS, RebelPlayer, CRITransportError, _AXES


def _require_action_validation(action: dict) -> None:
    """Trava de defesa: nenhuma ação chega aqui sem campos validados."""
    if "type" not in action:
        raise C.SafetyError("ação sem tipo")


class RobotSessionBase:
    """Interface comum: estado compacto + execução de planos validados."""

    def get_state(self) -> dict:
        """Representação pequena e legível do estado (para a IA e para o ecrã)."""
        raise NotImplementedError

    def execute(self, plan: C.Plan) -> bool:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass

    @property
    def healthy(self) -> bool:
        return True


class RealRobotSession(RobotSessionBase):
    """Liga ao iRC e executa via RebelPlayer (rebel_gestos)."""

    def __init__(self):
        # Trava de modo real: se SIMULATION=0 sem ack explícito, aborta aqui.
        require_real_mode_ack()
        self.player = RebelPlayer()
        self.player.connect()

    # ------------------------------------------------------------------ #
    # Estado                                                             #
    # ------------------------------------------------------------------ #
    def get_state(self) -> dict:
        st = self.player.robot.robot_state
        pos, j = st.position_robot, st.joints_current
        error = "NoError"
        try:
            errs = getattr(st, "error_states", None)
            if errs and any(e for e in errs):
                error = ",".join(sorted({str(getattr(e, "name", e)) for e in errs if e}))
        except Exception:
            pass
        kin = "OK"
        try:
            kin = str(getattr(st, "kinematics_state", "OK")).split(".")[-1]
        except Exception:
            pass
        return {
            "position": {"x": round(pos.X, 1), "y": round(pos.Y, 1),
                         "z": round(pos.Z, 1), "a": round(pos.A, 1),
                         "b": round(pos.B, 1), "c": round(pos.C, 1)},
            "joints": {ax.lower(): round(getattr(j, ax), 2) for ax in _AXES},
            "error": error,
            "kinematics": "OK" if "OK" in kin.upper() else kin,
        }

    # ------------------------------------------------------------------ #
    # Execução                                                           #
    # ------------------------------------------------------------------ #
    def execute(self, plan: C.Plan) -> bool:
        for i, action in enumerate(plan.actions, 1):
            print(f"[ROBOT] {i}/{len(plan.actions)} {action['type']}")
            _require_action_validation(action)
            try:
                if action["type"] == "home":
                    if not self.player.run_gesto("home"):
                        return False
                elif action["type"] == "gesture":
                    if not self.player.run_gesto(action["name"]):
                        return False
                elif action["type"] == "cartesian":
                    if not self._cartesian(action):
                        return False
                elif action["type"] == "joints":
                    if not self._joints(action):
                        return False
                elif action["type"] == "pick":
                    if not self._pick(action):
                        return False
                elif action["type"] == "stop":
                    self.stop()
                else:
                    print(f"[SAFETY] tipo não executável: {action['type']}")
                    return False
            except CRITransportError as exc:
                print(f"[ERRO] ligação CRI: {exc}")
                return False
            except C.SafetyError:
                raise
            except Exception as exc:
                print(f"[ERRO] ação {i}: {exc}")
                return False
        return True

    # -- ações concretas -------------------------------------------------- #
    def _cartesian(self, action: dict) -> bool:
        """Movimento cartesiano absoluto via RebelPlayer.run_steps."""
        steps = [_cart_step(action)]
        return self.player.run_steps(steps)

    def _joints(self, action: dict) -> bool:
        steps = [_joints_step(action)]
        return self.player.run_steps(steps)

    def _pick(self, action: dict) -> bool:
        """Apanhar em (x, y) — reutiliza os passos de _pick_and_place."""
        from rebel_gestos import _pick_and_place
        px, py = float(action["x"]), float(action["y"])
        return self.player.run_steps(_pick_and_place(px, py))

    def stop(self) -> None:
        try:
            self.player._stop_motion()
        except Exception as exc:
            print(f"[aviso] stop: {exc}")

    def close(self) -> None:
        try:
            self.player.disconnect()
        except Exception:
            pass

    @property
    def healthy(self) -> bool:
        return self.player.healthy


# -- passos no formato do rebel_gestos (reutilização direta) --------------- #
def _cart_step(action: dict):
    from rebel_gestos import _cart
    return _cart(X=action["x"], Y=action["y"], Z=action["z"],
                 A=action["a"], B=action["b"], C=action["c"],
                 velocity=int(action["velocity"]))


def _joints_step(action: dict):
    from rebel_gestos import _joints
    return _joints(A1=action["a1"], A2=action["a2"], A3=action["a3"],
                   A4=action["a4"], A5=action["a5"], A6=action["a6"],
                   velocity=int(action["velocity"]))


# --------------------------------------------------------------------------- #
# Sessão simulada (sem iRC) — para --test e para testes automáticos          #
# --------------------------------------------------------------------------- #
class TestRobotSession(RobotSessionBase):
    """Simula o robô: regista ações, nunca liga ao iRC."""

    def __init__(self):
        self.log: list[dict] = []
        self._state = {
            "position": {"x": 217.4, "y": 0.0, "z": 271.7,
                         "a": 180.0, "b": 0.0, "c": 180.0},
            "joints": {"a1": 0.0, "a2": -17.12, "a3": 123.05,
                       "a4": 0.0, "a5": 74.07, "a6": 0.0},
            "error": "NoError",
            "kinematics": "OK",
        }

    def get_state(self) -> dict:
        return dict(self._state)

    def execute(self, plan: C.Plan) -> bool:
        for i, action in enumerate(plan.actions, 1):
            print(f"[ROBOT] (sim) {i}/{len(plan.actions)} {action['type']}")
            self.log.append(action)
            # Simular efeito de movimentos no estado (para testes)
            if action["type"] == "cartesian":
                self._state["position"].update(
                    x=action["x"], y=action["y"], z=action["z"],
                    a=action["a"], b=action["b"], c=action["c"])
            elif action["type"] == "joints":
                self._state["joints"].update(
                    {ax: action[ax] for ax in ("a1", "a2", "a3", "a4", "a5", "a6")})
        return True

    def stop(self) -> None:
        print("[ROBOT] (sim) stop")

    @property
    def healthy(self) -> bool:
        return True


# --------------------------------------------------------------------------- #
# Fábrica                                                                     #
# --------------------------------------------------------------------------- #
def make_session(simulation: bool = SIMULATION, test_mode: bool = False) -> RobotSessionBase:
    """Cria a sessão adequada.

    --test  => sempre simulada, sem tocar no iRC.
    SIMULATION=1 (default) => liga ao iRC com o ReBeL simulado (modo normal).
    SIMULATION=0 + ack     => hardware real (exige 2 env vars manuais).
    """
    if test_mode:
        return TestRobotSession()
    return RealRobotSession()
