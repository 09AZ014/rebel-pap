r"""
rebel_ai.llm — camada de IA com backends trocáveis.
==================================================
A IA é um interpretador de ALTO NÍVEL: devolve APENAS JSON estruturado
respeitando o contrato de commands.py. Nunca vê comandos CRI, nunca produz
código. O SafetyController é que decide o que pode executar-se.

Backends:
  - OpenAI-compatible (OpenRouter, OpenAI, Ollama com /v1) via urllib;
  - fallback por palavras-chave (reutiliza rebel_gestos.fallback_keywords).

Config por env vars (ver config.py): AI_PROVIDER, AI_MODEL, AI_API_KEY,
AI_BASE_URL, OLLAMA_URL, OLLAMA_MODEL.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from rebel_ai import commands as C
from rebel_ai.config import (
    AI_PROVIDER, AI_MODEL, API_KEY, AI_TIMEOUT, AI_BASE_URL,
    OLLAMA_URL, OLLAMA_MODEL, SIMULATION,
)
from rebel_gestos import fallback_keywords, GESTOS  # reutilização

# ---------------------------------------------------------------------------
# Prompt — o modelo recebe só o necessário: gestos, ações, limites, estado
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """És o interpretador de comandos de um braço robótico ReBeL 6DOF.
O teu trabalho: converter o pedido do utilizador num PLANO JSON estrito.
Responde APENAS com JSON válido — sem markdown, sem explicações.

Ações disponíveis (contrato rígido):
{{"type": "gesture", "name": "<um dos gestos abaixo>"}}
{{"type": "home"}}
{{"type": "cartesian", "x": mm, "y": mm, "z": mm, "a": graus, "b": graus, "c": graus}}
{{"type": "joints", "a1": graus, "a2": graus, "a3": graus, "a4": graus, "a5": graus, "a6": graus}}
{{"type": "pick", "x": mm, "y": mm}}

Gestos disponíveis: {GESTURES}

Limites (fora disto é rejeitado):
X 0-450, Y -250..250, Z {ZMIN}-600 (mm) | A/B/C ±180 graus (HOME usa A=180, C=180)
A1 ±179, A2 -80..140, A3 -80..140, A4 ±179, A5 ±95, A6 ±179 (graus)

Estado atual do robô:
{STATE}

Regras de segurança (obrigatórias):
- Nunca inventes gestos, ações ou campos extra.
- "para/stop/para já" -> {{"intent": "stop", "actions": [{{"type": "stop"}}]}}
- "posição inicial/casa/início" -> {{"intent": "home", "actions": [{{"type": "home"}}]}}
- Nomes de gestos: usa EXATAMENTE os da lista (ex.: "acenar", "tchau").
- Máximo {MAXA} ações por pedido.
- Sequências: preserve a ordem pedida (ex.: "acena e volta" = acenar, home).
- Coordenadas: só usa valores explícitos ou deduzíveis do pedido; se o
  utilizador disser "para a frente" sem números, usa x=320 y=0 z=300.
- Z nunca abaixo de {ZMIN} mm. Se o pedido não puder ser feito com segurança,
  responde {{"intent": "unknown", "actions": [], "reason": "<motivo breve>"}}.

Exemplos:
"acena" -> {{"intent": "gesture", "actions": [{{"type": "gesture", "name": "acenar"}}]}}
"acena duas vezes e depois volta para o início" -> {{"intent": "gesture", "actions": [{{"type": "gesture", "name": "acenar"}}, {{"type": "gesture", "name": "acenar"}}, {{"type": "home"}}]}}
"leva a ponta para x 250 y 100 z 300" -> {{"intent": "move", "actions": [{{"type": "cartesian", "x": 250, "y": 100, "z": 300, "a": 180, "b": 0, "c": 180}}]}}
"apanha o objeto da esquerda" -> {{"intent": "pick", "actions": [{{"type": "pick", "x": 200, "y": 100}}]}}
"apanha o objeto vermelho" -> {{"intent": "unknown", "actions": [], "reason": "Sem visão de cor; indica coordenadas ou esquerda/direita/frente."}}
"faz pedra papel tesoura" -> {{"intent": "gesture", "actions": [{{"type": "gesture", "name": "jokenpo"}}]}}
"faz uma dança" -> {{"intent": "gesture", "actions": [{{"type": "gesture", "name": "mexe_o_corpo"}}]}}
"""


def build_system_prompt(robot_state: dict | None = None) -> str:
    """Prompt compacto: gestos + limites + estado pequeno (não o objeto inteiro)."""
    state_repr = json.dumps(robot_state or {}, ensure_ascii=False, indent=1) \
        if robot_state else "(desconhecido)"
    return (SYSTEM_PROMPT
            .replace("{GESTURES}", ", ".join(sorted(C.GESTURE_NAMES)))
            .replace("{ZMIN}", "180")
            .replace("{MAXA}", "7")
            .replace("{STATE}", state_repr))


# ---------------------------------------------------------------------------
# Extração de JSON da resposta (tolerante a ```json fences e texto extra)
# ---------------------------------------------------------------------------
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)
_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)


def extract_json(text: str) -> dict | None:
    """Extrai o primeiro objeto JSON válido de uma resposta."""
    if not isinstance(text, str) or not text.strip():
        return None
    candidates = [text.strip()]
    candidates += [m.group(1) for m in _FENCE_RE.finditer(text)]
    m = _OBJ_RE.search(text)
    if m:
        candidates.append(m.group(0))
    for cand in candidates:
        try:
            data = json.loads(cand)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return None


# ---------------------------------------------------------------------------
# Backend OpenAI-compatible (OpenRouter / OpenAI / Ollama /v1)
# ---------------------------------------------------------------------------
def _endpoint(provider: str, base_url: str) -> str:
    if base_url:
        return base_url.rstrip("/") + "/chat/completions"
    if provider == "openrouter":
        return "https://openrouter.ai/api/v1/chat/completions"
    if provider == "openai":
        return "https://api.openai.com/v1/chat/completions"
    if provider == "ollama":
        return OLLAMA_URL.rstrip("/") + "/v1/chat/completions"
    raise ValueError(f"AI_PROVIDER desconhecido: {provider}")


def _chat(model: str, system: str, user: str, api_key: str,
          endpoint: str, timeout: float) -> str:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.0,
        "max_tokens": 500,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(
        endpoint, data=json.dumps(body).encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} do backend IA: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"backend IA inacessível: {exc}") from exc
    try:
        return payload["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"resposta IA com formato inesperado: {payload!r}") from exc


def provider_status() -> str:
    """Linha de estado para o banner."""
    if AI_PROVIDER == "ollama":
        return f"ollama ({OLLAMA_MODEL}) @ {OLLAMA_URL}"
    endpoint = _endpoint(AI_PROVIDER, AI_BASE_URL)
    has_key = "com chave" if API_KEY else "SEM CHAVE (AI_API_KEY)"
    return f"{AI_PROVIDER} ({AI_MODEL}) {has_key}"


# ---------------------------------------------------------------------------
# Fallback por palavras-chave (reutiliza rebel_gestos)
# ---------------------------------------------------------------------------
_KW_MAP = {
    "home": [{"type": "home"}],
    "acenar": [{"type": "gesture", "name": "acenar"}],
    "tchau": [{"type": "gesture", "name": "tchau"}],
    "apontar": [{"type": "gesture", "name": "apontar"}],
    "pensar": [{"type": "gesture", "name": "pensar"}],
    "mexe_o_corpo": [{"type": "gesture", "name": "mexe_o_corpo"}],
    "roda_360": [{"type": "gesture", "name": "roda_360"}],
    "bater_cabeca": [{"type": "gesture", "name": "bater_cabeca"}],
    "havaiano": [{"type": "gesture", "name": "havaiano"}],
    "aperta_mao": [{"type": "gesture", "name": "aperta_mao"}],
    "cumprimento_japones": [{"type": "gesture", "name": "cumprimento_japones"}],
    "pedra": [{"type": "gesture", "name": "pedra"}],
    "papel": [{"type": "gesture", "name": "papel"}],
    "tesoura": [{"type": "gesture", "name": "tesoura"}],
    "jokenpo": [{"type": "gesture", "name": "jokenpo"}],
    "apanhar_frente": [{"type": "pick", "x": 280, "y": 0}],
    "apanhar_esquerda": [{"type": "pick", "x": 200, "y": 100}],
    "apanhar_direita": [{"type": "pick", "x": 200, "y": -100}],
    "apanhar_aleatorio": [{"type": "pick", "x": 240, "y": 60}],
    "largar": [{"type": "gesture", "name": "largar"}],
}


def keyword_plan(text: str) -> C.Plan:
    """Plano por palavras-chave — mesma validação que o caminho da IA."""
    names = fallback_keywords(text)
    actions: list[dict] = []
    for name in names:
        if name == "desconhecido":
            continue
        actions.extend(_KW_MAP.get(name, [{"type": "gesture", "name": name}]))
    if not actions:
        return C.Plan(intent="unknown", actions=[], reason="não reconheci o pedido",
                      source="keywords")
    return C.Plan(intent="keywords", actions=actions, source="keywords")


# ---------------------------------------------------------------------------
# Facade: interpretar texto -> plano estruturado
# ---------------------------------------------------------------------------
class AIBackend:
    """Abstração para trocar de modelo sem tocar no resto do programa."""

    def __init__(self, provider: str = AI_PROVIDER, model: str = AI_MODEL,
                 api_key: str = API_KEY, base_url: str = AI_BASE_URL):
        self.provider = provider
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.last_raw = ""           # debug
        self.last_error: str | None = None

    def plan(self, user_text: str, robot_state: dict | None = None) -> C.Plan:
        """Texto -> plano estruturado. Lança RuntimeError em falha de rede/backend.
        JSON inválido vira plano unknown (nunca executa nada)."""
        self.last_error = None
        system = build_system_prompt(robot_state)
        try:
            raw = _chat(self.model, system, user_text, self.api_key,
                        _endpoint(self.provider, self.base_url), AI_TIMEOUT)
        except RuntimeError as exc:
            self.last_error = str(exc)
            raise
        self.last_raw = raw
        data = extract_json(raw)
        if data is None:
            return C.Plan(intent="unknown", actions=[],
                          reason="a IA não devolveu JSON válido", source="ai")
        intent = str(data.get("intent", "unknown"))
        actions = data.get("actions", [])
        return C.Plan(intent=intent, actions=actions if isinstance(actions, list) else [],
                      reason=str(data.get("reason", "")), source="ai")

    def available(self) -> bool:
        """Verificação leve da configuração do backend."""
        if self.provider == "ollama":
            try:
                with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=2) as resp:
                    return bool(json.loads(resp.read().decode("utf-8")).get("models"))
            except Exception:
                return False
        return bool(API_KEY or self.api_key)
