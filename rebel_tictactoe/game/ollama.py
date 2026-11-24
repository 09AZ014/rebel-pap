r"""
rebel_tictactoe.game.ollama — jogada decidida por um modelo local do Ollama.
============================================================================
Não usa dependências externas: fala com a API nativa do Ollama por HTTP e
valida sempre a casa devolvida contra o tabuleiro. Quando um modelo é
escolhido, a decisão é inteiramente dele: não há fallback para o minimax.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .. import config
from ..config import EMPTY, O, X
from .board import Board


class OllamaError(RuntimeError):
    """Ollama indisponível ou resposta sem uma jogada legal."""


_SYSTEM_PROMPT = (
    "És um jogador forte de jogo do galo (tic-tac-toe) 3x3. "
    "Analisa linhas, colunas e diagonais, aproveita vitórias imediatas e "
    "bloqueia as ameaças do adversário. Nunca escolhas uma casa ocupada. "
    "Responde apenas com JSON válido."
)

_MAX_ATTEMPTS = 2


def _base_url(url: str | None = None) -> str:
    return (url or config.OLLAMA_URL).rstrip("/")


def _request_json(url: str, *, payload: dict[str, Any] | None = None,
                  timeout: float) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, headers=headers,
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace").strip()
        except Exception:
            pass
        suffix = f": {detail[:300]}" if detail else ""
        raise OllamaError(
            f"O Ollama recusou o pedido (HTTP {exc.code}){suffix}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise OllamaError(f"Ollama indisponível: {reason}") from exc

    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OllamaError(
            "O Ollama devolveu uma resposta que não é JSON.") from exc
    if not isinstance(document, dict):
        raise OllamaError("O Ollama devolveu uma resposta inesperada.")
    return document


def list_ollama_models(*, url: str | None = None,
                       timeout: float = config.OLLAMA_MODELS_TIMEOUT
                       ) -> list[str]:
    """Lista os modelos instalados no Ollama, sem duplicados."""
    endpoint = f"{_base_url(url)}/api/tags"
    document = _request_json(endpoint, timeout=timeout)
    entries = document.get("models", [])
    if not isinstance(entries, list):
        raise OllamaError("O Ollama devolveu uma lista de modelos inválida.")
    names: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name") or entry.get("model")
        if isinstance(name, str) and name.strip():
            names.add(name.strip())
    return sorted(names, key=str.casefold)


def _board_text(board: Board) -> str:
    rows: list[str] = []
    for row in range(3):
        cells = []
        for col in range(3):
            index = row * 3 + col
            symbol = board.cells[index]
            cells.append(f"{index + 1}:{'.' if symbol == EMPTY else symbol}")
        rows.append(" | ".join(cells))
    return "\n".join(rows)


def _build_prompt(board: Board, ai_symbol: str,
                  previous_error: str | None = None) -> str:
    other = O if ai_symbol == X else X
    available = ", ".join(str(index + 1) for index in board.available())
    prompt = (
        f"Jogas {ai_symbol} contra {other} num tabuleiro 3x3.\n\n"
        "Estado (cada célula é casa:símbolo; '.' = vazia):\n"
        f"{_board_text(board)}\n\n"
        f"Casas livres: {available or 'nenhuma'}.\n"
        f"Escolhe a melhor jogada para {ai_symbol}. "
        "Não podes escolher uma casa ocupada.\n"
        'Responde apenas com JSON válido, sem texto à volta: {"move": N}. '
        "N é o número da casa (1 a 9)."
    )
    if previous_error:
        prompt += (
            f"\n\nA tentativa anterior falhou: {previous_error}. "
            "Escolhe agora uma casa livre válida."
        )
    return prompt


def build_prompts(board: Board, ai_symbol: str) -> tuple[str, str]:
    """Devolve o prompt de sistema e o prompt da jogada sem contactar a IA.

    A interface usa esta pré-visualização para mostrar o que será enviado
    mesmo antes de existir o primeiro pedido ao Ollama.
    """
    return _SYSTEM_PROMPT, _build_prompt(board, ai_symbol)


def _extract_move(content: str) -> int:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("resposta vazia")
    text = content.strip()
    document: Any
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise ValueError("sem objeto JSON")
        try:
            document, _end = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError as exc:
            raise ValueError("JSON inválido") from exc

    if isinstance(document, dict):
        value = document.get("move")
        if value is None:
            value = document.get("casa")
    else:
        value = document

    if isinstance(value, bool):
        raise ValueError("jogada não numérica")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise ValueError("campo move em falta")


def _chat(model: str, prompt: str, *, url: str | None = None,
          timeout: float = config.OLLAMA_TIMEOUT) -> tuple[str, str]:
    endpoint = f"{_base_url(url)}/api/chat"
    document = _request_json(
        endpoint,
        payload={
            "model": model,
            "stream": False,
            "format": "json",
            "think": True,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            # O thinking consome tokens; deixa espaço para o JSON final.
            "options": {"temperature": 0, "num_predict": 768},
        },
        timeout=timeout)
    message = document.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    thinking = message.get("thinking") if isinstance(message, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise OllamaError(f"O modelo {model!r} devolveu uma resposta vazia.")
    return content, (thinking.strip() if isinstance(thinking, str) else "")


def _emit(trace: Callable[[str], None] | None, text: str) -> None:
    if trace is not None:
        trace(text)


def choose_ollama_move(board: Board, ai_symbol: str, *, model: str,
                       url: str | None = None,
                       timeout: float = config.OLLAMA_TIMEOUT,
                       trace: Callable[[str], None] | None = None) -> int:
    """Pede ao modelo uma jogada e devolve o índice 0..8 já validado.

    `trace` recebe o pedido, o thinking devolvido pelo modelo e a resposta
    final, para a interface os poder mostrar em tempo útil.
    """
    model = (model or "").strip()
    if not model:
        raise OllamaError("Nenhum modelo Ollama selecionado.")
    if ai_symbol not in (X, O):
        raise ValueError(f"símbolo inválido: {ai_symbol!r}")
    if not board.available():
        raise ValueError("tabuleiro cheio — não há jogada")

    error = ""
    for attempt in range(_MAX_ATTEMPTS):
        prompt = _build_prompt(board, ai_symbol, error if attempt else None)
        _emit(trace, f"Modelo: {model} · tentativa "
                     f"{attempt + 1}/{_MAX_ATTEMPTS}")
        _emit(trace, f"Prompt do sistema (funções e regras):\n"
                     f"{_SYSTEM_PROMPT}")
        _emit(trace, f"Prompt da jogada:\n{prompt}")
        try:
            content, thinking = _chat(model, prompt, url=url, timeout=timeout)
        except OllamaError as exc:
            _emit(trace, f"Erro do Ollama: {exc}")
            raise

        if thinking:
            _emit(trace, f"Thinking do modelo:\n{thinking}")
        else:
            _emit(trace, "Thinking do modelo: não devolvido por este modelo.")
        _emit(trace, f"Resposta final:\n{content.strip()}")

        try:
            move = _extract_move(content)
        except ValueError as exc:
            error = f"resposta inválida ({exc})"
            _emit(trace, f"Jogada inválida: {error}. A pedir de novo…")
            continue

        index = move - 1
        if 0 <= index <= 8 and board.is_valid(index):
            _emit(trace, f"Jogada escolhida: casa {move} (índice {index}).")
            return index
        if 0 <= index <= 8:
            error = f"a casa {move} está ocupada"
        else:
            error = f"a casa {move} não existe no tabuleiro"
        _emit(trace, f"Jogada inválida: {error}. A pedir de novo…")

    message = f"O modelo {model!r} não devolveu uma jogada legal ({error})."
    _emit(trace, f"Falhou: {message}")
    raise OllamaError(message)


__all__ = ["OllamaError", "build_prompts", "choose_ollama_move",
           "list_ollama_models"]
