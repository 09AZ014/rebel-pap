r"""
rebel_assistente.py — ReBeL AI Assistant (entrypoint).
=====================================================
Assistente de IA para o ReBeL-6DOF-03 simulado, por texto ou voz.
NÃO substitui o rebel_gestos.py — reutiliza-o.

Uso:
    py rebel_assistente.py                 # menu T/V/M
    py rebel_assistente.py --text          # entra direto em modo texto
    py rebel_assistente.py --voice         # entra direto em modo voz
    py rebel_assistente.py --test          # dry-run completo, sem iRC
    py rebel_assistente.py --no-ai         # só palavras-chave (sem rede)
    py rebel_assistente.py --debug         # informação adicional

Configuração da IA (env vars):
    AI_PROVIDER=openrouter|openai|ollama
    AI_MODEL=...                (ex.: meta-llama/llama-3.1-8b-instruct)
    AI_API_KEY=...              (não é preciso para ollama)
"""

from __future__ import annotations

import argparse
import sys

from rebel_ai.assistant import Assistant
from rebel_ai.config import SIMULATION, require_real_mode_ack
from rebel_ai.llm import AIBackend, provider_status
from rebel_ai.robot import make_session
from rebel_ai.safety import SafetyController


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="ReBeL AI Assistant — texto/voz -> IA -> validação -> ReBeL")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--text", action="store_true", help="iniciar em modo texto")
    mode.add_argument("--voice", action="store_true", help="iniciar em modo voz")
    ap.add_argument("--test", action="store_true",
                    help="dry-run: não liga ao robô; mostra texto, plano, validação")
    ap.add_argument("--no-ai", action="store_true",
                    help="usar apenas palavras-chave (sem chamadas de rede)")
    ap.add_argument("--debug", action="store_true", help="informação adicional")
    return ap.parse_args(argv)


def test_mode(ai: AIBackend, safety: SafetyController) -> int:
    """--test: pipeline completo com robô simulado e IA simulada (sem rede)."""
    from rebel_ai.robot import TestRobotSession

    print("=== MODO TESTE (dry-run: nenhum comando vai ao iRC) ===\n")

    # IA simulada: respostas JSON prontas, como se fosse o backend real
    fake_answers = {
        "acena": {"intent": "gesture", "actions": [{"type": "gesture", "name": "acenar"}]},
        "acena e depois vai para casa": {
            "intent": "gesture",
            "actions": [{"type": "gesture", "name": "acenar"}, {"type": "home"}]},
        "leva para x 250 y 100 z 300": {
            "intent": "move",
            "actions": [{"type": "cartesian", "x": 250, "y": 100, "z": 300,
                         "a": 180, "b": 0, "c": 180}]},
        "desce ate z 50": {
            "intent": "move",
            "actions": [{"type": "cartesian", "x": 250, "y": 0, "z": 50,
                         "a": 180, "b": 0, "c": 180}]},
        "apanha da esquerda": {"intent": "pick", "actions": [{"type": "pick", "x": 200, "y": 100}]},
        "para": {"intent": "stop", "actions": [{"type": "stop"}]},
    }

    class FakeAI:
        def plan(self, text, state=None):
            print(f"[AI] (simulada) resposta: {fake_answers.get(text, {'intent': 'unknown', 'actions': [], 'reason': 'fora do conjunto de teste'})}")
            from rebel_ai.commands import Plan
            data = fake_answers.get(text) or {"intent": "unknown", "actions": []}
            return Plan(intent=data["intent"], actions=data.get("actions", []),
                        reason=data.get("reason", ""), source="ai")

    session = TestRobotSession()
    assistant = Assistant(session=session, ai=FakeAI(), safety=safety, debug=False)

    demos = ["acena", "acena e depois vai para casa",
             "leva para x 250 y 100 z 300", "desce ate z 50",
             "apanha da esquerda", "para"]
    for text in demos:
        print(f"Tu> {text}")
        assistant.process_text(text)
        print()
    print("=== fim do modo teste ===")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.test:
        from rebel_ai.commands import SafetyError  # noqa: F401
        safety = SafetyController(simulation=True)
        return test_mode(AIBackend(), safety)

    # A partir daqui o programa pode tocar no robô (simulado ou real)
    require_real_mode_ack()

    ai = AIBackend()
    safety = SafetyController(simulation=SIMULATION)

    print(f"[IA] {provider_status()}")
    if not args.no_ai and not ai.available():
        print("[IA] backend não disponível/sem chave — a usar palavras-chave.")
        ai_enabled = False
    else:
        ai_enabled = not args.no_ai

    try:
        session = make_session(test_mode=False)
    except Exception as exc:
        print(f"[FALHA] Não consegui ligar ao iRC: {exc}")
        print("        Verifica se o iRC está a correr com o ReBeL simulado em 127.0.0.1:3921.")
        return 1

    assistant = Assistant(session=session, ai=ai, safety=safety,
                          debug=args.debug, ai_enabled=ai_enabled)

    mode = "texto" if args.text else ("voz" if args.voice else "menu")
    try:
        assistant.run(mode=mode)
    finally:
        session.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
