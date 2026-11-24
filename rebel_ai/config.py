r"""
rebel_ai.config — configuração central do ReBeL AI Assistant.
=============================================================
Todos os valores podem ser sobrepostos por variáveis de ambiente.
Os limites do robô são REUTILIZADOS de rebel_gestos (fonte única de verdade);
`rebel_gestos.py` permanece intacto.
"""

from __future__ import annotations

import os

# ---------------------------------------------------------------------------
# Ligação CRI / iRC
# ---------------------------------------------------------------------------
HOST = os.environ.get("REBEL_HOST", "127.0.0.1")
PORT = int(os.environ.get("REBEL_PORT", "3921"))

# ---------------------------------------------------------------------------
# Segurança — reutilizado de rebel_gestos.py (não duplica valores)
# ---------------------------------------------------------------------------
from rebel_gestos import (  # noqa: E402  (import tardio intencional)
    JOINT_LIMITS as PROJECT_JOINT_LIMITS,
    Z_MIN as PROJECT_Z_MIN,
    MAX_GESTOS,
)

JOINT_LIMITS: dict[str, tuple[float, float]] = dict(PROJECT_JOINT_LIMITS)
Z_MIN = PROJECT_Z_MIN
MAX_ACTIONS_PER_REQUEST = int(os.environ.get("REBEL_MAX_ACTIONS", str(MAX_GESTOS + 4)))

# Limites cartesianos configuráveis (mm) — para o modo simulação
XYZ_LIMITS: dict[str, tuple[float, float]] = {
    "X": (float(os.environ.get("REBEL_X_MIN", "0")),    float(os.environ.get("REBEL_X_MAX", "450"))),
    "Y": (float(os.environ.get("REBEL_Y_MIN", "-250")), float(os.environ.get("REBEL_Y_MAX", "250"))),
    "Z": (Z_MIN,                                        float(os.environ.get("REBEL_Z_MAX", "600"))),
}
MAX_VELOCITY = float(os.environ.get("REBEL_MAX_VELOCITY", "100"))  # % (juntas) ou mm/s (cart)

# Tempo limite por movimento (mesma env var usada pelo rebel_gestos)
MOVE_TIMEOUT = float(os.environ.get("REBEL_MOVE_TIMEOUT", "60"))
ACK_TIMEOUT = float(os.environ.get("REBEL_ACK_TIMEOUT", "5"))

# ---------------------------------------------------------------------------
# IA — backend trocável por env var
# ---------------------------------------------------------------------------
AI_PROVIDER = os.environ.get("AI_PROVIDER", "openrouter")   # openrouter | openai | ollama
AI_MODEL = os.environ.get("AI_MODEL", "meta-llama/llama-3.1-8b-instruct")
API_KEY = os.environ.get("AI_API_KEY", os.environ.get("OPENROUTER_API_KEY", ""))
AI_TIMEOUT = float(os.environ.get("AI_TIMEOUT", "30"))
AI_BASE_URL = os.environ.get("AI_BASE_URL", "")             # override manual (opcional)

# Ollama local (compatível com o rebel_gestos existente)
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:1b")

# ---------------------------------------------------------------------------
# Voz (opcional — só é importado em modo voz)
# ---------------------------------------------------------------------------
VOICE_ENGINE = os.environ.get("REBEL_VOICE_ENGINE", "google")  # google | sphinx
VOICE_TIMEOUT = float(os.environ.get("REBEL_VOICE_TIMEOUT", "6"))      # s de escuta
VOICE_PHRASE_LIMIT = float(os.environ.get("REBEL_VOICE_PHRASE_LIMIT", "10"))  # s por frase
VOICE_CALIBRATE = float(os.environ.get("REBEL_VOICE_CALIBRATE", "0.8"))       # s de calibração de ruído

# ---------------------------------------------------------------------------
# Modo
# ---------------------------------------------------------------------------
SIMULATION = os.environ.get("REBEL_SIMULATION", "1") == "1"  # True por defeito; "0" => real
REAL_MODE_ACK = os.environ.get("REBEL_I_UNDERSTAND_REAL_MODE", "") == "yes"  # trava extra


def require_real_mode_ack() -> None:
    """Hardware real exige SIMULATION=0 E REBEL_I_UNDERSTAND_REAL_MODE=yes."""
    if not SIMULATION and not REAL_MODE_ACK:
        raise SystemExit(
            "\n[FALHA] Modo real bloqueado.\n"
            "         Para ligar ao ReBeL físico são necessárias DUAS alterações manuais:\n"
            "           1) REBEL_SIMULATION=0\n"
            "           2) REBEL_I_UNDERSTAND_REAL_MODE=yes\n"
            "         Isto é intencional — leia as consequências antes de ativar.\n"
        )


# ---------------------------------------------------------------------------
# Em modo real: mais restritivo
# ---------------------------------------------------------------------------
if not SIMULATION:
    MAX_VELOCITY = min(MAX_VELOCITY, 50.0)
    MAX_ACTIONS_PER_REQUEST = min(MAX_ACTIONS_PER_REQUEST, 4)
