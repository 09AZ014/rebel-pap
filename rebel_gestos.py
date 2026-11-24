r"""
rebel_gestos.py — ReBeL "mimo": a LLM pede gestos, o braço executa.
==================================================================
Python  ->  cri_lib  ->  iRC (127.0.0.1:3921)  ->  ReBeL-6DOF (simulado)

Funciona com Ollama local (recomendado) e tem fallback sem LLM
(palavras-chave + menu numerado) para quando o Ollama não está a correr.

Uso:
    py rebel_gestos.py                   # tenta Ollama; se falhar, cai no fallback
    py rebel_gestos.py --test            # lista e valida os gestos (dry-run, sem iRC)
    py rebel_gestos.py --no-llm          # só palavras-chave
    py rebel_gestos.py --keywords-first  # palavras-chave primeiro; LLM só se não entender

Requisitos:
    - Ollama a correr em 127.0.0.1:11434 (qualquer modelo serve;
      ex.: `ollama pull llama3.2:1b`). Ollama recente => saída estruturada
      (JSON schema); em versões antigas cai automaticamente para "json".
    - iRC com o ReBeL simulado ligado em 127.0.0.1:3921

Variáveis de ambiente (todas opcionais):
    OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT, OLLAMA_WARMUP_TIMEOUT,
    OLLAMA_KEEP_ALIVE, REBEL_MOVE_TIMEOUT, REBEL_ACK_TIMEOUT,
    REBEL_GRIPPER_DOUT, REBEL_DEBUG
"""

from __future__ import annotations

import argparse
import asyncio  # compat Python 3.14: cri_lib usa get_event_loop internamente
import json
import logging
import os
import re
import socket
import sys
import textwrap
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from typing import NamedTuple

from cri_lib import CRIController

# Consola Windows usa cp1252 por defeito -> forçar UTF-8 para emojis/box-drawing
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
HOST = "127.0.0.1"
PORT = 3921

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:1b")
OLLAMA_TIMEOUT = float(os.environ.get("OLLAMA_TIMEOUT", "15"))            # por pedido
OLLAMA_WARMUP_TIMEOUT = float(os.environ.get("OLLAMA_WARMUP_TIMEOUT", "90"))  # 1.ª carga
OLLAMA_KEEP_ALIVE = os.environ.get("OLLAMA_KEEP_ALIVE", "30m")

# Ponto de partida / HOME (posição que o iRC mostrou ao arrancar)
HOME_X, HOME_Y, HOME_Z = 217.4, 0.0, 271.7
HOME_A, HOME_B, HOME_C = 180.0, 0.0, 180.0
HOME_JOINTS = dict(A1=0.0, A2=-17.12, A3=123.05, A4=0.0, A5=74.07, A6=0.0)
_AXES = ("A1", "A2", "A3", "A4", "A5", "A6")

# Velocidades seguras (simulação)
VEL_CART = 80    # mm/s
VEL_JOINT = 30   # % da velocidade máxima (1-100)
VEL_SLOW = 15    # para movimentos lentos/suaves
VEL_FAST = 60    # para movimentos rápidos/enérgicos
VEL_GESTURE = 35  # gestos repetitivos: suave e menos exigente para o simulador

# Segurança
Z_MIN = 180.0                 # nunca mandar o TCP abaixo disto (verificado ANTES de mover)
JOINT_LIMITS = {              # (min, max) em graus; completa com os limites reais do teu ReBeL
    "A1": (-179.0, 179.0),
    "A2": (-80.0, 140.0),
    "A3": (-80.0, 140.0),
    "A4": (-179.0, 179.0),
    "A5": (-95.0, 95.0),
    "A6": (-179.0, 179.0),
}
MOVE_TIMEOUT = float(os.environ.get("REBEL_MOVE_TIMEOUT", "60"))  # s à espera do fim de cada movimento
ACK_TIMEOUT = float(os.environ.get("REBEL_ACK_TIMEOUT", "5"))     # s à espera de CMDACK
HOME_TOL = 3.0                # graus de tolerância para "estou no HOME"
JOINT_TARGET_TOL = 1.0        # graus para confirmar chegada a uma pose por juntas
CART_TARGET_TOL = 2.0         # mm para confirmar chegada a uma pose cartesiana
ORIENTATION_TARGET_TOL = 2.0  # graus para orientação cartesiana
SETTLED_STATUS_SAMPLES = 3    # estados STATUS consecutivos no alvo
STATUS_STALE_TIMEOUT = 1.0    # segundos sem STATUS = ligação insegura

# Máximo de gestos por pedido
MAX_GESTOS = 3

# Garra: por omissão é simulada. Define REBEL_GRIPPER_DOUT=<n> para usar uma saída digital real.
_g = os.environ.get("REBEL_GRIPPER_DOUT", "").strip()
GRIPPER_DOUT = int(_g) if _g else None

# Diagnóstico: REBEL_DEBUG=1 mostra todo o tráfego CRI (comandos enviados/recebidos)
DEBUG = os.environ.get("REBEL_DEBUG", "0") == "1"

logging.basicConfig(
    level=logging.DEBUG if DEBUG else logging.WARNING,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


# ---------------------------------------------------------------------------
# Construtores de passos
#   "cart"       -> move_cartesian(**params)        [X,Y,Z absolutos, base]
#   "joints"     -> move_joints(**params)           [juntas absolutas]
#   "joints_rel" -> move_joints_relative(**params)  [juntas relativas]
#   "base"       -> move_base_relative(**params)    [cartesiano relativo à base]
#   "dout"       -> set_dout(id, value)
#   "grip"       -> fechar/abrir garra (simulado, ou DOUT se REBEL_GRIPPER_DOUT)
#   "sleep"      -> pausa
# ---------------------------------------------------------------------------
class Step(NamedTuple):
    kind: str
    params: dict


class GestureSpec(NamedTuple):
    """Sequência e contrato da pose de partida de um gesto."""
    steps: list[Step]
    requires_home: bool = True


MOVE_METHODS = {
    "cart": "move_cartesian",
    "joints": "move_joints",
    "joints_rel": "move_joints_relative",
    "base": "move_base_relative",
}
STEP_KINDS = set(MOVE_METHODS) | {"dout", "grip", "sleep"}


def _cart(**kw) -> Step:
    # wait_move_finished=False: alguns iRC não enviam EXECEND para CMD Move.
    # O fim do movimento é confirmado por observação do estado (ver _wait_settled).
    p = dict(A=HOME_A, B=HOME_B, C=HOME_C, E1=0, E2=0, E3=0,
             velocity=VEL_CART, frame="#base", wait_move_finished=False)
    p.update(kw)
    return Step("cart", p)


def _joint_params(**kw) -> dict:
    p = dict(A1=0, A2=0, A3=0, A4=0, A5=0, A6=0, E1=0, E2=0, E3=0,
             velocity=VEL_JOINT, wait_move_finished=False)
    p.update(kw)
    return p


def _joints(**kw) -> Step:
    return Step("joints", _joint_params(**kw))


def _rel(**kw) -> Step:
    return Step("joints_rel", _joint_params(**kw))


def _home_jt(**over) -> Step:
    """move_joints para o HOME, com overrides (ex.: _home_jt(A1=170))."""
    return _joints(**{**HOME_JOINTS, **over})


def _base_rel(**kw) -> Step:
    p = dict(X=0, Y=0, Z=0, A=0, B=0, C=0, E1=0, E2=0, E3=0,
             velocity=VEL_CART, frame="#base", wait_move_finished=False)
    p.update(kw)
    return Step("base", p)


def _sleep(sec) -> Step:
    return Step("sleep", {"seconds": sec})


def _grip(close: bool, seconds=0.6) -> Step:
    return Step("grip", {"close": close, "seconds": seconds})


def _dout(id_, value) -> Step:
    return Step("dout", {"id": id_, "value": value})


def _down(mm) -> Step:
    """Desce `mm` milímetros (movimento relativo, frame da base)."""
    return _base_rel(Z=-abs(mm))


def _up(mm) -> Step:
    """Sobe `mm` milímetros (movimento relativo, frame da base)."""
    return _base_rel(Z=abs(mm))


def _pick_and_place(px, py) -> list[Step]:
    """Passos para apanhar em (px, py) e largar no centro."""
    return [
        _cart(X=px, Y=py, Z=300),                 # acima do objeto
        _down(60),                                # desce
        _grip(True),                              # fecha garra
        _sleep(0.4),
        _up(60),                                  # sobe
        _cart(X=HOME_X, Y=HOME_Y, Z=300),         # centro
        _down(40),                                # desce no "depósito"
        _grip(False),                             # larga
        _up(40),
        _home_jt(),                               # HOME por juntas
    ]


# ---------------------------------------------------------------------------
# Definição dos gestos — redesenhados para parecer mais humanos
# ---------------------------------------------------------------------------
# Poses-chave reutilizáveis (juntas absolutas):
#   ARM_UP   — braço esticado para cima, "mão ao alto"
#   ARM_FWD  — braço estendido para a frente
#   ARM_MID  — braço semi-esticado para a frente (bom para cumprimentos)
# ---------------------------------------------------------------------------

# Braço levantado para o alto (ombro e cotovelo esticados)
_ARM_UP = dict(A1=0.0, A2=15.0, A3=0.0, A4=0.0, A5=-15.0, A6=0.0)
# Braço estendido horizontalmente para a frente
_ARM_FWD = dict(A1=0.0, A2=45.0, A3=45.0, A4=0.0, A5=0.0, A6=0.0)
# Braço semi-esticado à altura do peito/mesa
_ARM_MID = dict(A1=0.0, A2=30.0, A3=90.0, A4=0.0, A5=-30.0, A6=0.0)

GESTOS: dict[str, list[Step]] = {
    "home": [
        _home_jt(),
    ],

    # ── Acenar — "mão ao alto" + balanço lateral ─────────────────────────────
    # Um humano levanta o braço esticado e abana para os lados.
    # 1) Sobe o braço todo (ombro+cotovelo abrem)
    # 2) Balança A1 (base) e A6 (pulso) em alternância = "olá!"
    # 3) Volta ao HOME
    "acenar": [
        # levantar o braço — velocidade normal para subir com naturalidade
        _joints(**_ARM_UP, velocity=VEL_JOINT),
        # onda 1: para a direita
        _joints(**{**_ARM_UP, "A1": -18.0, "A6": 20.0}, velocity=VEL_GESTURE),
        # onda 2: para a esquerda
        _joints(**{**_ARM_UP, "A1": 18.0, "A6": -20.0}, velocity=VEL_GESTURE),
        # onda 3: para a direita
        _joints(**{**_ARM_UP, "A1": -12.0, "A6": 14.0}, velocity=VEL_GESTURE),
        # onda 4: para a esquerda
        _joints(**{**_ARM_UP, "A1": 12.0, "A6": -14.0}, velocity=VEL_GESTURE),
        # centrar
        _joints(**_ARM_UP, velocity=VEL_GESTURE),
        # recolher
        _home_jt(velocity=VEL_JOINT),
    ],

    # ── Tchau — mais íntimo, pulso roda enquanto o braço está alto ───────────
    "tchau": [
        # levantar o braço
        _joints(**_ARM_UP, velocity=VEL_JOINT),
        # acenar com o pulso (A6) em poses absolutas, sem acumular erro
        _joints(**{**_ARM_UP, "A6": 25.0}, velocity=VEL_GESTURE),
        _joints(**{**_ARM_UP, "A6": -25.0}, velocity=VEL_GESTURE),
        _joints(**{**_ARM_UP, "A6": 25.0}, velocity=VEL_GESTURE),
        _joints(**{**_ARM_UP, "A6": -25.0}, velocity=VEL_GESTURE),
        _joints(**_ARM_UP, velocity=VEL_GESTURE),
        _sleep(0.2),
        # recolher suavemente
        _home_jt(velocity=VEL_JOINT),
    ],

    # ── Apontar — estende o braço para a frente com decisão ──────────────────
    "apontar": [
        # movimento rápido e decidido para a frente
        _joints(**_ARM_FWD, velocity=VEL_FAST),
        _sleep(1.0),  # manter a pose de "a apontar"
        _home_jt(velocity=VEL_JOINT),
    ],

    # ── Pedra-Papel-Tesoura ──────────────────────────────────────────────────
    "pedra": [
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        _grip(True),   # punho fechado
        _joints(**{**_ARM_FWD, "A5": 15.0}, velocity=VEL_GESTURE),  # "mostra" o punho
        _sleep(0.5),
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        _home_jt(velocity=VEL_JOINT),
    ],
    "papel": [
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        _grip(False),  # mão aberta
        _joints(**{**_ARM_FWD, "A5": 15.0}, velocity=VEL_GESTURE),  # "mostra"
        _sleep(0.5),
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        _home_jt(velocity=VEL_JOINT),
    ],
    "tesoura": [
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        # abre/fecha rápido = "dedos a cortar"
        _grip(True, 0.15),
        _grip(False, 0.15),
        _grip(True, 0.15),
        _grip(False, 0.15),
        _sleep(0.3),
        _home_jt(velocity=VEL_JOINT),
    ],
    "jokenpo": [
        # 3 "batidas de punho" rítmicas + mostra PEDRA
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        _grip(True),
        # batida 1
        _joints(**{**_ARM_FWD, "A5": 20.0}, velocity=VEL_GESTURE),
        _joints(**_ARM_FWD, velocity=VEL_GESTURE),
        _sleep(0.15),
        # batida 2
        _joints(**{**_ARM_FWD, "A5": 20.0}, velocity=VEL_GESTURE),
        _joints(**_ARM_FWD, velocity=VEL_GESTURE),
        _sleep(0.15),
        # batida 3 — JOKENPO!
        _joints(**{**_ARM_FWD, "A5": 25.0}, velocity=VEL_GESTURE),
        _sleep(0.5),
        _joints(**_ARM_FWD, velocity=VEL_JOINT),
        _home_jt(velocity=VEL_JOINT),
    ],

    # ── Cumprimentos ─────────────────────────────────────────────────────────
    "aperta_mao": [
        # estende o braço para a frente à altura de aperto de mão
        _joints(**_ARM_MID, velocity=VEL_JOINT),
        _sleep(0.8),  # espera a mão da pessoa
        # simula o aperto: sobe/desce ligeiramente (A5)
        _joints(**{**_ARM_MID, "A5": -22.0}, velocity=VEL_SLOW),
        _joints(**{**_ARM_MID, "A5": -38.0}, velocity=VEL_SLOW),
        _joints(**_ARM_MID, velocity=VEL_SLOW),
        _sleep(0.3),
        _home_jt(velocity=VEL_JOINT),
    ],
    "cumprimento_japones": [
        # vénia: o corpo inteiro inclina-se para a frente
        # ombro avança (A2) + cotovelo (A3) = "curvatura" respeitosa
        _joints(A1=0.0, A2=60.0, A3=20.0, A4=0.0, A5=10.0, A6=0.0, velocity=VEL_SLOW),  # inclinar lentamente
        _sleep(0.8),  # manter a vénia
        _home_jt(velocity=VEL_SLOW),  # levantar lentamente
    ],
    "bater_cabeca": [
        # curva o braço por cima e "bate" suavemente no próprio eixo
        _joints(**_ARM_UP, velocity=VEL_JOINT),
        # "bate" com o pulso (sobe/desce A5 rapidamente)
        _joints(**{**_ARM_UP, "A5": -30.0}, velocity=VEL_GESTURE),
        _joints(**_ARM_UP, velocity=VEL_GESTURE),
        _sleep(0.1),
        _joints(**{**_ARM_UP, "A5": -30.0}, velocity=VEL_GESTURE),
        _joints(**_ARM_UP, velocity=VEL_GESTURE),
        _sleep(0.1),
        _joints(**{**_ARM_UP, "A5": -30.0}, velocity=VEL_GESTURE),
        _joints(**_ARM_UP, velocity=VEL_GESTURE),
        _home_jt(velocity=VEL_JOINT),
    ],
    "havaiano": [
        # "shaka" 🤙: braço levantado + roda o pulso para os lados
        _joints(**{**_ARM_UP, "A1": 15.0}, velocity=VEL_JOINT),
        # rotação do pulso "shaka" em poses absolutas
        _joints(**{**_ARM_UP, "A1": 15.0, "A6": 50.0}, velocity=VEL_JOINT),
        _joints(**{**_ARM_UP, "A1": 15.0, "A6": -50.0}, velocity=VEL_JOINT),
        _joints(**{**_ARM_UP, "A1": 15.0, "A6": 50.0}, velocity=VEL_JOINT),
        _joints(**{**_ARM_UP, "A1": 15.0}, velocity=VEL_JOINT),
        _sleep(0.3),
        _home_jt(velocity=VEL_JOINT),
    ],

    # ── Apanhar objetos ──────────────────────────────────────────────────────
    "apanhar_frente": _pick_and_place(280, 0),
    "apanhar_esquerda": _pick_and_place(200, 100),
    "apanhar_direita": _pick_and_place(200, -100),
    "apanhar_aleatorio": _pick_and_place(240, 60),
    "largar": [
        _grip(False),
        _up(30),
    ],

    # ── Diversão ─────────────────────────────────────────────────────────────
    "pensar": [
        # pose de "estou a pensar..." — braço curva-se como se apoiasse o queixo
        _joints(A1=15.0, A2=65.0, A3=80.0, A4=0.0, A5=-40.0, A6=20.0, velocity=VEL_SLOW),  # hmm...
        _sleep(0.5),
        # pequena inclinação lateral — "a ponderar"
        _joints(A1=5.0, A2=65.0, A3=80.0, A4=0.0, A5=-35.0, A6=20.0,
                velocity=VEL_SLOW),
        _sleep(0.8),
        _joints(A1=15.0, A2=65.0, A3=80.0, A4=0.0, A5=-40.0, A6=20.0,
                velocity=VEL_SLOW),
        _sleep(0.3),
        _home_jt(velocity=VEL_JOINT),
    ],
    "mexe_o_corpo": [
        # "dança": poses absolutas, sem acumular erro entre passos
        _joints(A1=25.0, A2=-27.12, A3=123.05, A4=0.0, A5=89.07, A6=0.0,
                velocity=VEL_GESTURE),
        _joints(A1=-25.0, A2=-7.12, A3=123.05, A4=0.0, A5=59.07, A6=0.0,
                velocity=VEL_GESTURE),
        _joints(A1=25.0, A2=-27.12, A3=123.05, A4=0.0, A5=89.07, A6=25.0,
                velocity=VEL_GESTURE),
        _home_jt(velocity=VEL_GESTURE),
        _sleep(0.15),
        _joints(A1=25.0, A2=-17.12, A3=123.05, A4=0.0, A5=86.07, A6=25.0,
                velocity=VEL_GESTURE),
        _joints(A1=-25.0, A2=-17.12, A3=123.05, A4=0.0, A5=62.07, A6=-25.0,
                velocity=VEL_GESTURE),
        _home_jt(velocity=VEL_GESTURE),
    ],
    "roda_360": [
        # varrimento de 280°: giro 360° real não cabe em juntas de ±179°
        _joints(A1=-140.0, A2=45.0, A3=45.0, A4=0.0, A5=0.0, A6=0.0, velocity=VEL_SLOW),
        _joints(A1=140.0, A2=45.0, A3=45.0, A4=0.0, A5=0.0, A6=0.0, velocity=VEL_SLOW),
        _home_jt(velocity=VEL_JOINT),
    ],
}

# Todos os gestos partem de HOME para manter a mesma silhueta e evitar que uma
# pose manual anterior altere o resultado. "largar" é exceção: atua onde a
# garra já está, para não deslocar um objeto antes de o soltar.
GESTOS = {
    name: GestureSpec(steps, requires_home=name not in ("home", "largar"))
    for name, steps in GESTOS.items()
}


# ---------------------------------------------------------------------------
# Verificação estática (best effort, parte do HOME) — usada no --test
# ---------------------------------------------------------------------------
def _joint_violation(axis: str, value: float) -> str | None:
    lim = JOINT_LIMITS.get(axis)
    if lim and not (lim[0] <= value <= lim[1]):
        return f"{axis}={value:.1f} fora dos limites {lim}"
    return None


def validate_gesto(steps: list[Step]) -> list[str]:
    """Devolve problemas óbvios (tipo desconhecido, Z < Z_MIN, junta fora dos limites).
    Onde a cinemática seria precisa (ex.: Z depois de mover juntas) fica 'desconhecido'
    e não verifica — a verificação em runtime cobre o resto."""
    problemas: list[str] = []
    z: float | None = HOME_Z
    juntas: dict[str, float] | None = dict(HOME_JOINTS)
    for i, (kind, p) in enumerate(steps, 1):
        if kind not in STEP_KINDS:
            problemas.append(f"passo {i}: tipo desconhecido '{kind}'")
            continue
        if kind == "cart":
            z, juntas = p["Z"], None
        elif kind == "base":
            z = None if z is None else z + p["Z"]
            juntas = None
        elif kind == "joints":
            juntas = {a: p[a] for a in _AXES}
            z = HOME_Z if juntas == HOME_JOINTS else None
        elif kind == "joints_rel":
            juntas = None if juntas is None else {a: juntas[a] + p[a] for a in _AXES}
            z = None
        if z is not None and z < Z_MIN:
            problemas.append(f"passo {i} ({kind}): Z={z:.1f} < Z_MIN ({Z_MIN})")
        if juntas is not None:
            for ax in _AXES:
                msg = _joint_violation(ax, juntas[ax])
                if msg:
                    problemas.append(f"passo {i} ({kind}): {msg}")
    return problemas


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
def _ang_diff(a: float, b: float) -> float:
    """Diferença angular com wrap-around (180 vs -180 => 0)."""
    return abs((a - b + 180.0) % 360.0 - 180.0)


class CRITransportError(RuntimeError):
    """Falha que torna a ligação CRI insegura para novos comandos."""


class CRIAckTimeout(CRITransportError):
    pass


class CRICommandRejected(RuntimeError):
    pass


class CRIStatusStale(CRITransportError):
    pass


class CRIMotionTimeout(RuntimeError):
    pass


class MotionTarget(NamedTuple):
    kind: str
    values: dict[str, float]


class CRIChannel:
    """Camada pequena sobre cri_lib 0.4.0 com timeout curto de CMDACK."""

    def __init__(self, robot: CRIController, loop: asyncio.AbstractEventLoop):
        self.robot = robot
        self.loop = loop

    def _discard_answer(self, answer_id: str | int) -> None:
        """cri_lib remove respostas normais; timeouts exigem limpeza manual."""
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

    def command(self, command: str, *, answer_name: str | None = None,
                timeout: float = ACK_TIMEOUT) -> None:
        try:
            msg_id = self.robot.send_command(
                command, register_answer=True, fixed_answer_name=answer_name)
            answer_id: str | int = answer_name if answer_name is not None else msg_id
            error = self.loop.run_until_complete(
                self.robot._wait_for_answer_async(answer_id, timeout=timeout))
        except KeyboardInterrupt:
            self._discard_answer(locals().get("answer_id", locals().get("msg_id", "")))
            raise
        except Exception as exc:
            self._discard_answer(locals().get("answer_id", locals().get("msg_id", "")))
            if "Did not receive" in str(exc) and "answer within" in str(exc):
                raise CRIAckTimeout(f"sem CMDACK em {timeout:.1f}s: {command}") from exc
            raise CRITransportError(f"falha CRI: {exc}") from exc
        if error is not None:
            raise CRICommandRejected(error)


class RebelPlayer:
    """Liga ao iRC, confirma cada alvo e executa sequências de passos."""

    def __init__(self):
        self.robot = CRIController()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._channel: CRIChannel | None = None
        self._control = False
        self._enabled = False
        self._healthy = True
        self._status_lock = threading.Lock()
        self._status_seq = 0
        self._status_at = 0.0
        self.robot.register_status_callback(self._on_status)

    @property
    def healthy(self) -> bool:
        return self._healthy

    def _on_status(self, _state) -> None:
        with self._status_lock:
            self._status_seq += 1
            self._status_at = time.monotonic()

    def _status_info(self) -> tuple[int, float]:
        with self._status_lock:
            return self._status_seq, self._status_at

    def _status_age(self) -> float:
        _seq, received_at = self._status_info()
        return float("inf") if received_at == 0.0 else time.monotonic() - received_at

    def _require_channel(self) -> CRIChannel:
        if not self._healthy or self._channel is None:
            raise CRITransportError("ligação CRI indisponível; reinicia o simulador e o programa")
        return self._channel

    def connect(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._channel = CRIChannel(self.robot, self._loop)

        try:
            print(f"[1] A ligar ao iRC {HOST}:{PORT} ...")
            self.robot.connect(HOST, PORT,
                               application_name="ReBeL-Gestos",
                               application_version="1.1.0")
            print("[OK] Ligado!")

            print("[2] A pedir controlo ativo...")
            self._require_channel().command("CMD SetActive true", answer_name="Active_true")
            self._control = True
            print("[OK] Controlo ativo.")

            print("[3] A ativar motores...")
            self._require_channel().command("CMD Enable")
            self._enabled = True
            print("[OK] Motores ativos.")

            print("[4] A aguardar cinemática...")
            if not self.robot.wait_for_kinematics_ready(timeout=ACK_TIMEOUT):
                raise RuntimeError("A cinemática não ficou pronta.")
            print("[OK] Kinematics OK.")

            print("[5] Override a 100%...")
            self._require_channel().command("CMD Override 100.0")
            print("[OK] Override 100%.")
        except CRITransportError:
            self._healthy = False
            raise

    def _force_close_transport(self) -> None:
        """Fecha ligação sem enviar comandos que possam bloquear."""
        self._healthy = False
        self.robot.connected = False
        for attr in ("jog_thread", "receive_thread"):
            worker = getattr(self.robot, attr, None)
            if worker is not None and worker.is_alive():
                worker.join(timeout=0.25)
        sock = getattr(self.robot, "sock", None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _close_loop(self) -> None:
        try:
            if self._loop is not None and not self._loop.is_closed():
                self._loop.close()
        except Exception:
            pass

    def disconnect(self):
        """Limpeza normal curta; falha CRI ou Ctrl+C nunca bloqueia saída."""
        try:
            if self._healthy and self._channel is not None:
                if self._enabled:
                    self._channel.command("CMD Disable")
                if self._control:
                    self._channel.command("CMD SetActive false", answer_name="Active_false")
                try:
                    self.robot.send_command("QUIT")
                except Exception:
                    pass
        except KeyboardInterrupt:
            print("[aviso] limpeza interrompida; a fechar transporte.")
        except Exception as exc:
            print(f"[aviso] limpeza CRI: {exc}")
        finally:
            self._force_close_transport()
            self._enabled = self._control = False
            self._close_loop()
            print("[OK] Ligação fechada.")

    # -- helpers de estado ----------------------------------------------------
    def _snapshot(self):
        st = self.robot.robot_state
        pos = st.position_robot
        j = st.joints_current
        return (pos.X, pos.Y, pos.Z, pos.A, pos.B, pos.C,
                j.A1, j.A2, j.A3, j.A4, j.A5, j.A6)

    def _target_for(self, kind: str, params: dict) -> MotionTarget:
        st = self.robot.robot_state
        if kind == "joints":
            return MotionTarget("joints", {axis: params[axis] for axis in _AXES})
        if kind == "joints_rel":
            current = st.joints_current
            return MotionTarget("joints", {
                axis: getattr(current, axis) + params[axis] for axis in _AXES
            })
        if kind == "cart":
            return MotionTarget("cart", {
                axis: params[axis] for axis in ("X", "Y", "Z", "A", "B", "C")
            })
        if kind == "base":
            current = st.position_robot
            return MotionTarget("cart", {
                axis: getattr(current, axis) + params[axis]
                for axis in ("X", "Y", "Z", "A", "B", "C")
            })
        raise ValueError(f"movimento sem alvo: {kind}")

    def _at_target(self, target: MotionTarget) -> bool:
        st = self.robot.robot_state
        if target.kind == "joints":
            current = st.joints_current
            return all(_ang_diff(getattr(current, axis), target.values[axis]) <= JOINT_TARGET_TOL
                       for axis in _AXES)
        current = st.position_robot
        linear = all(abs(getattr(current, axis) - target.values[axis]) <= CART_TARGET_TOL
                     for axis in ("X", "Y", "Z"))
        angular = all(_ang_diff(getattr(current, axis), target.values[axis])
                      <= ORIENTATION_TARGET_TOL for axis in ("A", "B", "C"))
        return linear and angular

    def _wait_settled(self, target: MotionTarget, status_before: int,
                      timeout: float = MOVE_TIMEOUT) -> None:
        """Confirma alvo em STATUS novos; nunca aceita snapshot antigo como sucesso."""
        deadline = time.monotonic() + timeout
        last_seq = status_before
        stable_samples = 0
        while time.monotonic() < deadline:
            seq, _received_at = self._status_info()
            if self._status_age() > STATUS_STALE_TIMEOUT:
                raise CRIStatusStale(
                    f"sem STATUS há {self._status_age():.1f}s durante movimento")
            if seq > last_seq:
                last_seq = seq
                stable_samples = stable_samples + 1 if self._at_target(target) else 0
                if stable_samples >= SETTLED_STATUS_SAMPLES:
                    return
            time.sleep(0.01)
        raise CRIMotionTimeout(
            f"alvo não confirmado em {timeout:.0f}s ({target.kind})")

    def _near_home(self) -> bool:
        j = self.robot.robot_state.joints_current
        return all(_ang_diff(getattr(j, ax), HOME_JOINTS[ax]) <= HOME_TOL for ax in _AXES)

    def _stop_motion(self) -> None:
        if not self._healthy:
            return
        self._require_channel().command("CMD Move Stop", timeout=min(ACK_TIMEOUT, 2.0))
        print("[OK] movimento parado.")

    def _diagnostics(self) -> str:
        st = self.robot.robot_state
        age = self._status_age()
        return (f"STATUS={age:.1f}s  active={getattr(st, 'active_control', '?')} "
                f"kinematics={getattr(st, 'kinematics_state', '?')} "
                f"axes={getattr(st, 'combined_axes_error', '?')}")

    # -- verificações de segurança (ANTES de enviar o comando) ----------------
    def _check_limits(self, kind: str, params: dict):
        st = self.robot.robot_state
        z_alvo = None
        if kind == "cart":
            z_alvo = params["Z"]
        elif kind == "base":
            z_alvo = st.position_robot.Z + params["Z"]
        if z_alvo is not None and z_alvo < Z_MIN:
            raise RuntimeError(f"Z alvo {z_alvo:.1f} abaixo de Z_MIN ({Z_MIN})")

        if kind in ("joints", "joints_rel"):
            atual = st.joints_current
            for ax in _AXES:
                alvo = params[ax] if kind == "joints" else getattr(atual, ax) + params[ax]
                msg = _joint_violation(ax, alvo)
                if msg:
                    raise RuntimeError(msg)

    @staticmethod
    def _move_command(kind: str, params: dict) -> str:
        if kind == "joints":
            return (f"CMD Move Joint {params['A1']} {params['A2']} {params['A3']} "
                    f"{params['A4']} {params['A5']} {params['A6']} {params['E1']} "
                    f"{params['E2']} {params['E3']} {params['velocity']}")
        if kind == "joints_rel":
            return (f"CMD Move RelativeJoint {params['A1']} {params['A2']} {params['A3']} "
                    f"{params['A4']} {params['A5']} {params['A6']} {params['E1']} "
                    f"{params['E2']} {params['E3']} {params['velocity']}")
        if kind == "cart":
            return (f"CMD Move Cartesian {params['X']} {params['Y']} {params['Z']} "
                    f"{params['A']} {params['B']} {params['C']} {params['E1']} "
                    f"{params['E2']} {params['E3']} {params['velocity']} {params['frame']}")
        if kind == "base":
            return (f"CMD Move RelativeBase {params['X']} {params['Y']} {params['Z']} "
                    f"{params['A']} {params['B']} {params['C']} {params['E1']} "
                    f"{params['E2']} {params['E3']} {params['velocity']} {params['frame']}")
        raise ValueError(f"movimento desconhecido: {kind}")

    # -- execução ------------------------------------------------------------
    def _run_step(self, step: Step):
        kind, params = step
        if kind in MOVE_METHODS:
            self._check_limits(kind, params)
            target = self._target_for(kind, params)
            status_before, _status_at = self._status_info()
            self._require_channel().command(self._move_command(kind, params))
            try:
                self._wait_settled(target, status_before)
            except CRIMotionTimeout:
                self._stop_motion()
                raise
            self._report()
        elif kind == "dout":
            self._require_channel().command(
                f"CMD DOUT {params['id']} {str(bool(params['value'])).lower()}")
        elif kind == "grip":
            self._grip_action(params)
        elif kind == "sleep":
            time.sleep(params["seconds"])
        else:
            raise ValueError(f"tipo de passo desconhecido: {kind}")

    def _grip_action(self, params: dict):
        acao = "FECHA 🤏" if params["close"] else "ABRE ✋"
        if GRIPPER_DOUT is None:
            print(f"      → garra {acao} (simulado)")
        else:
            print(f"      → garra {acao} (DOUT {GRIPPER_DOUT})")
            self._require_channel().command(
                f"CMD DOUT {GRIPPER_DOUT} {str(bool(params['close'])).lower()}")
        time.sleep(params.get("seconds", 0.6))

    def _report(self):
        st = self.robot.robot_state
        pos, jnt = st.position_robot, st.joints_current
        print(f"      → TCP=({pos.X:.1f}, {pos.Y:.1f}, {pos.Z:.1f})  "
              f"A1={jnt.A1:.1f} A2={jnt.A2:.1f} A3={jnt.A3:.1f} "
              f"A5={jnt.A5:.1f} A6={jnt.A6:.1f}")
        if pos.Z < Z_MIN:
            print(f"      [aviso] Z={pos.Z:.1f} abaixo do limite seguro {Z_MIN}")

    def run_steps(self, steps: list[Step]) -> bool:
        for i, step in enumerate(steps, 1):
            print(f"  {i:02d}. {step.kind}")
            try:
                self._run_step(step)
            except CRITransportError:
                raise
            except Exception as exc:
                raise RuntimeError(f"passo {i} ({step.kind}): {exc}") from exc
        return True

    def run_gesto(self, name: str) -> bool:
        spec = GESTOS.get(name)
        if spec is None:
            print(f"⚠️  gesto desconhecido: {name}")
            return False
        print(f"\n▶ GESTO: {name}  ({len(spec.steps)} passos)")
        try:
            if spec.requires_home and not self._near_home():
                print("   → pose longe do HOME; a recolher antes de começar...")
                self.run_steps(GESTOS["home"].steps)
            self.run_steps(spec.steps)
            print(f"✔ '{name}' concluído.")
            return True
        except KeyboardInterrupt:
            try:
                self._stop_motion()
            except CRITransportError:
                self._force_close_transport()
            raise
        except CRITransportError as exc:
            print(f"⚠️  '{name}' falhou: {exc}")
            print(f"   {self._diagnostics()}")
            print("   → ligação fechada; reinicia o simulador antes de novo gesto.")
            self._force_close_transport()
            return False
        except Exception as exc:
            print(f"⚠️  '{name}' falhou: {exc}")
            print("   → gesto parado; não envio HOME automaticamente.")
            return False


# ---------------------------------------------------------------------------
# LLM (Ollama) — traduz pedido em nomes de gestos
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """És um tradutor de pedidos em português para nomes de gestos de um braço robótico.
Responde APENAS com JSON válido, sem mais texto, no formato:
{"gestos": ["gesto1", "gesto2"]}

Gestos disponíveis: {GESTOS}

Regras:
- Escolhe no máximo {MAX} gestos, pela ordem pedida.
- Usa apenas nomes da lista; nunca inventes.
- "voltar ao início / posição inicial / recolher" -> {"gestos": ["home"]}
- Se nenhum gesto fizer sentido, responde {"gestos": []}

Exemplos:
Pedido: "acena ao pessoal" -> {"gestos": ["acenar"]}
Pedido: "faz pedra e depois papel" -> {"gestos": ["pedra", "papel"]}
Pedido: "apanha o objeto da esquerda e volta ao início" -> {"gestos": ["apanhar_esquerda", "home"]}
Pedido: "qual é a capital de França?" -> {"gestos": []}
"""


def _system_prompt() -> str:
    return (SYSTEM_PROMPT
            .replace("{GESTOS}", ", ".join(sorted(GESTOS)))
            .replace("{MAX}", str(MAX_GESTOS)))


def _schema_gestos() -> dict:
    """JSON schema: o modelo só consegue escolher nomes que existem em GESTOS."""
    return {
        "type": "object",
        "properties": {
            "gestos": {
                "type": "array",
                "items": {"type": "string", "enum": sorted(GESTOS)},
                "maxItems": MAX_GESTOS,
            }
        },
        "required": ["gestos"],
    }


def ollama_available() -> bool:
    """Ollama a responder E modelo instalado."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=2) as resp:
            tags = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return False
    nomes = {m.get("name", "") for m in tags.get("models", [])}
    alvo = OLLAMA_MODEL if ":" in OLLAMA_MODEL else f"{OLLAMA_MODEL}:latest"
    if alvo not in nomes:
        print(f"[LLM] modelo '{OLLAMA_MODEL}' não está instalado "
              f"(ollama pull {OLLAMA_MODEL}); a usar palavras-chave.")
        return False
    return True


def _ollama_post(path: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        f"{OLLAMA_URL}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def ollama_generate(prompt: str, system: str,
                    timeout: float = OLLAMA_TIMEOUT, num_predict: int = 120) -> str:
    body = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "format": _schema_gestos(),
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0, "num_predict": num_predict},
    }
    try:
        payload = _ollama_post("/api/generate", body, timeout)
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        body["format"] = "json"  # Ollama antigo, sem suporte a JSON schema
        payload = _ollama_post("/api/generate", body, timeout)
    return payload.get("response", "")


def ollama_warmup():
    """Carrega o modelo em memória (a 1.ª chamada pode demorar bem mais que o timeout normal)."""
    ollama_generate('Pedido: "home"', _system_prompt(),
                    timeout=OLLAMA_WARMUP_TIMEOUT, num_predict=8)


def ask_llm(prompt: str) -> list[str]:
    raw = ollama_generate(f'Pedido: "{prompt}"', _system_prompt())
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return ["desconhecido"]
    if not isinstance(data, dict):
        return ["desconhecido"]
    gestos = data.get("gestos") or data.get("gesto") or []
    if isinstance(gestos, str):
        gestos = [gestos]
    if not isinstance(gestos, list):
        return ["desconhecido"]
    nomes = [str(g).strip().lower().replace(" ", "_") for g in gestos]
    validos = [g for g in nomes if g in GESTOS]
    return validos[:MAX_GESTOS] or ["desconhecido"]


# ---------------------------------------------------------------------------
# Fallback por palavras-chave (sem LLM)
# ---------------------------------------------------------------------------
def _norm(s: str) -> str:
    """Minúsculas e sem acentos: 'Olá' -> 'ola', 'início' -> 'inicio'."""
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


# (gesto, regex) — corre sobre o texto normalizado; \b evita falsos positivos
# ("larga a bola" já não apanha "ola", "this " já não apanha "hi ").
_REGRAS = [
    ("largar", r"\b(larg|solt|drop|release)\w*"),
    ("acenar", r"\b(acen|wave)\w*"),
    ("tchau", r"\b(tchau|adeus|bye)\w*"),
    ("aperta_mao", r"\b(apert|handshake)\w*"),
    ("cumprimento_japones",
     r"\b(ola|bom dia|boa tarde|boa noite|cumprimenta\w*|hello|hi|venia)\b"),
    ("apontar", r"\b(apont|point)\w*"),
    ("pensar", r"\b(pens|think)\w*"),
    ("mexe_o_corpo", r"\b(danc|mex|balanc|swing)\w*"),
    ("roda_360", r"\b(rod|gir|spin)\w*|\b360\b"),
    ("bater_cabeca", r"\b(cabec|head)\w*"),
    ("havaiano", r"\b(shaka|havai)\w*"),
    ("home", r"\b(home|zero|inicial|inicio|recolh|descans|repouso)\w*"),
    ("pedra", r"\bpedra\b"),
    ("papel", r"\bpapel\b"),
    ("tesoura", r"\btesoura\b"),
    ("jokenpo", r"\b(jo-?ken-?po|janken\w*)\b"),
]
REGRAS = [(g, re.compile(rx)) for g, rx in _REGRAS]
_RE_APANHAR = re.compile(r"\b(apanh|peg|pick|grab|agarr)\w*")
_RPS = ("pedra", "papel", "tesoura")


def fallback_keywords(text: str) -> list[str]:
    """Devolve até MAX_GESTOS gestos, pela ordem em que aparecem no texto."""
    t = _norm(text)
    achados: dict[str, int] = {}
    for gesto, rx in REGRAS:
        m = rx.search(t)
        if m:
            achados[gesto] = m.start()

    apanhar = _RE_APANHAR.search(t)
    if apanhar:
        # "apanha o papel": o papel é o objeto, não o gesto do jokenpo
        for g in (*_RPS, "jokenpo"):
            achados.pop(g, None)
        if "esquerda" in t:
            alvo = "apanhar_esquerda"
        elif "direita" in t:
            alvo = "apanhar_direita"
        elif "aleat" in t:
            alvo = "apanhar_aleatorio"
        else:
            alvo = "apanhar_frente"
        achados[alvo] = apanhar.start()
    elif any(g in achados for g in _RPS):
        achados.pop("jokenpo", None)  # "jokenpo: pedra" => só a pedra

    gestos = sorted(achados, key=achados.get)
    return gestos[:MAX_GESTOS] or ["desconhecido"]


def _llm_or_unknown(prompt: str) -> list[str]:
    try:
        return ask_llm(prompt)
    except Exception as e:
        print(f"[LLM] falhou ({e}).")
        return ["desconhecido"]


def parse_request(prompt: str, llm_on: bool, keywords_first: bool = False) -> list[str]:
    estrategias = [fallback_keywords]
    if llm_on:
        estrategias.insert(1 if keywords_first else 0, _llm_or_unknown)
    for fn in estrategias:
        res = fn(prompt)
        if res != ["desconhecido"]:
            return res
    return ["desconhecido"]


# ---------------------------------------------------------------------------
# Loop principal
# ---------------------------------------------------------------------------
BANNER = """
==========================================================
 🤖  ReBeL Mimo — diz um gesto e o braço faz!
     LLM local (Ollama): {llm}
     Gestos:
{gestos}
     Comandos: menu | lista | sair
     (Ctrl+C durante um gesto pára o braço)
=========================================================="""


def test_mode() -> int:
    """Dry-run: mostra e valida os passos de cada gesto sem tocar no robô."""
    print("Modo teste (dry-run): nenhum comando é enviado ao iRC.\n")
    total = 0
    for name, spec in GESTOS.items():
        steps = spec.steps
        inicio = "HOME" if spec.requires_home else "pose atual"
        print(f"─ {name} ({len(steps)} passos; início: {inicio})")
        for kind, p in steps:
            if kind == "sleep":
                print(f"    sleep({p['seconds']})")
            elif kind == "grip":
                print(f"    garra {'FECHA' if p['close'] else 'ABRE'} (simulado)")
            else:
                args = ", ".join(f"{k}={v}" for k, v in p.items()
                                 if k not in ("wait_move_finished",
                                              "move_finished_timeout"))
                print(f"    {kind}: {args}")
        for problema in validate_gesto(steps):
            print(f"    ⚠️  {problema}")
            total += 1
    print()
    if total:
        print(f"Verificação estática: {total} problema(s) encontrado(s).")
    else:
        print("Verificação estática: sem problemas.")
    return 1 if total else 0


def _executar(player: RebelPlayer, gestos: list[str]) -> bool:
    """Corre os gestos por ordem; pára a sequência se um falhar ou com Ctrl+C."""
    try:
        for g in gestos:
            if not player.run_gesto(g):
                print("→ sequência interrompida.")
                return False
    except KeyboardInterrupt:
        print("\n⛔ interrompido; escreve 'home' para recolher o braço.")
        return False
    return True


def _menu(player: RebelPlayer):
    nomes = sorted(GESTOS)
    while True:
        print("\n── MENU DE GESTOS ──────────────")
        for i, n in enumerate(nomes, 1):
            print(f" {i:2d}. {n}")
        print("  0. voltar")
        try:
            raw = input("nº> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if raw == "0":
            return
        if raw.isdigit() and 1 <= int(raw) <= len(nomes):
            if not _executar(player, [nomes[int(raw) - 1]]):
                return
        else:
            print("número inválido")


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="ReBeL mimo — a LLM pede gestos, o braço executa.",
        epilog="Env: REBEL_ACK_TIMEOUT=5 limita espera por CMDACK; "
               "REBEL_MOVE_TIMEOUT=60 limita espera pelo alvo.")
    ap.add_argument("--test", action="store_true",
                    help="dry-run: lista e valida os gestos, sem ligar ao iRC")
    ap.add_argument("--no-llm", action="store_true",
                    help="não usar o Ollama (só palavras-chave)")
    ap.add_argument("--keywords-first", action="store_true",
                    help="tenta palavras-chave antes da LLM")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    if args.test:
        return test_mode()

    llm_on = (not args.no_llm) and ollama_available()
    player = RebelPlayer()
    try:
        player.connect()
    except Exception as e:
        print(f"[FALHA] Não consegui ligar ao iRC: {e}")
        print("       Verifica se o iRC está a correr com o ReBeL simulado.")
        player.disconnect()
        return 1

    try:
        gestos_fmt = textwrap.fill(", ".join(sorted(GESTOS)), width=54,
                                   initial_indent="       ",
                                   subsequent_indent="       ")
        print(BANNER.format(llm="ON ✅" if llm_on else "OFF (fallback por palavras-chave)",
                            gestos=gestos_fmt))
        if llm_on:
            print(f"[LLM] modelo: {OLLAMA_MODEL}  (muda com a env var OLLAMA_MODEL)")
            print("[LLM] a carregar o modelo (só demora na 1.ª vez)...")
            try:
                ollama_warmup()
                print("[OK] modelo pronto.")
            except Exception as e:
                print(f"[aviso] aquecimento falhou ({e}); vai tentar no 1.º pedido.")

        while True:
            try:
                prompt = input("\nTu> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not prompt:
                continue
            low = prompt.lower()
            if low in ("sair", "exit", "quit"):
                break
            if low == "lista":
                print("Gestos: " + ", ".join(sorted(GESTOS)))
                continue
            if low == "menu":
                _menu(player)
                if not player.healthy:
                    break
                continue

            gestos = parse_request(prompt, llm_on, args.keywords_first)
            if gestos == ["desconhecido"]:
                print("🤔 Não entendi. Escreve 'menu' para ver os gestos.")
                continue
            print(f"→ interpretação: {gestos}")
            _executar(player, gestos)
            if not player.healthy:
                break
    finally:
        player.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
