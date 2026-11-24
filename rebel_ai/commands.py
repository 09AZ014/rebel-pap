r"""
rebel_ai.commands — contrato estruturado entre IA, segurança e robô.
===================================================================
A IA devolve APENAS este contrato. Qualquer desvio estrutural é rejeitado
antes de chegar ao robô. Nenhum comando CRI/Python/shell passa por aqui.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Tipos de ação suportados
# ---------------------------------------------------------------------------
ACTION_TYPES = ("gesture", "home", "cartesian", "joints", "pick", "stop")

GESTURE_NAMES = (
    "acenar", "tchau", "apontar", "pensar", "mexe_o_corpo", "roda_360",
    "bater_cabeca", "havaiano", "aperta_mao", "cumprimento_japones",
    "pedra", "papel", "tesoura", "jokenpo",
    "apanhar_frente", "apanhar_esquerda", "apanhar_direita", "apanhar_aleatorio",
    "largar",
)

# Campos numéricos de cada tipo de ação
NUMERIC_FIELDS = {
    "cartesian": ("x", "y", "z", "a", "b", "c"),
    "joints": ("a1", "a2", "a3", "a4", "a5", "a6"),
    "pick": ("x", "y"),
    "stop": (),
    "home": (),
    "gesture": (),
}

# Parâmetros que o LLM pode não mandar; o safety usa defaults seguros
OPTIONAL_FIELDS = {
    "cartesian": ("velocity",),
    "joints": ("velocity",),
}

VELOCITY_DEFAULTS = {
    "cartesian": 80.0,   # mm/s (VEL_CART do rebel_gestos)
    "joints": 30.0,      # % (VEL_JOINT do rebel_gestos)
}


def normalize_action(raw: Any) -> dict | None:
    """Normaliza uma ação crua do LLM; devolve None se a estrutura for inválida.

    Regras:
      - tem de ser dict com "type" string reconhecido;
      - só aceita campos conhecidos para o tipo (rejeita parâmetros inexistentes);
      - "gesture" exige name em GESTURE_NAMES (sem normalizar fora da lista).
    """
    if not isinstance(raw, dict):
        return None
    atype = raw.get("type")
    if not isinstance(atype, str) or atype not in ACTION_TYPES:
        return None

    allowed = set(NUMERIC_FIELDS.get(atype, ())) | set(OPTIONAL_FIELDS.get(atype, ()))
    allowed |= {"type"}
    if atype == "gesture":
        allowed |= {"name"}

    out: dict = {"type": atype}
    for key, value in raw.items():
        if key not in allowed:
            return None  # parâmetro desconhecido => rejeitar
        if key in ("type",):
            continue
        if key == "name":
            if not isinstance(value, str):
                return None
            out["name"] = value
        else:
            out[key] = value
    return out


def normalize_plan(data: Any) -> dict | None:
    """Valida o envelope do plano: {"intent": ..., "actions": [...]}."""
    if not isinstance(data, dict):
        return None
    intent = data.get("intent")
    actions = data.get("actions")
    if not isinstance(intent, str) or not isinstance(actions, list):
        return None
    norm_actions = []
    for raw in actions:
        action = normalize_action(raw)
        if action is None:
            return None
        norm_actions.append(action)
    return {"intent": intent, "actions": norm_actions, "reason": data.get("reason", "")}


@dataclass
class Plan:
    """Plano validado, pronto a executar."""
    intent: str
    actions: list[dict] = field(default_factory=list)
    reason: str = ""
    source: str = "ai"   # ai | keywords | builtin


class SafetyError(Exception):
    """Rejeição de segurança com mensagem legível."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
