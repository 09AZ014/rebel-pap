r"""
rebel_ai.assistant — ReBeL AI Assistant (interface de terminal).
===============================================================
Fluxo:
    utilizador (texto/voz) → IA → JSON estruturado → SafetyController
    → confirmação (se perigoso) → RobotSession → RebelPlayer → iRC → ReBeL

A IA é o cérebro de alto nível; a camada de segurança é a autoridade final.
"""

from __future__ import annotations

import sys

# Consola Windows usa cp1252 -> forçar UTF-8 (igual ao rebel_gestos)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from rebel_ai import commands as C
from rebel_ai.config import SIMULATION
from rebel_ai.llm import AIBackend, keyword_plan, provider_status
from rebel_ai.robot import make_session
from rebel_ai.safety import SafetyController

BANNER = """
========================================
  ReBeL AI Assistant
  Texto ou Voz | {mode}
  IA: {ai}
========================================
  Modo:
   [T] Texto
   [V] Voz
   [M] Modo contínuo (voz, frase a frase)
   [Q] Sair
  Comandos: status | menu | gestos | help | stop | home | quit
========================================"""

HELP = """
Comandos locais (não passam pela IA):
  status   estado atual do robô
  menu     lista de gestos numerada
  gestos   gestos disponíveis
  help     esta ajuda
  stop     PARAR movimento de forma segura
  home     voltar à posição inicial
  quit     sair

Exemplos de frases para a IA:
  "acena"
  "acena duas vezes e depois volta para o início"
  "leva a ponta do braço para x 250 y 100 z 300"
  "apanha o objeto da esquerda"
  "faz pedra papel tesoura"
  "faz uma dança"
  "para"
"""


class Assistant:
    def __init__(self, session, ai: AIBackend, safety: SafetyController,
                 debug: bool = False, ai_enabled: bool = True):
        self.session = session
        self.ai = ai
        self.safety = safety
        self.debug = debug
        self.ai_enabled = ai_enabled

    # ------------------------------------------------------------------ #
    # Ciclo principal                                                     #
    # ------------------------------------------------------------------ #
    def run(self, mode: str = "texto") -> None:
        voice = None
        if mode in ("voz", "continuo"):
            from rebel_ai.voice import VoiceInput, VoiceError, voice_available
            ok, msg = voice_available()
            if not ok:
                print(f"[AVISO] {msg}\n        a continuar em modo texto.")
                mode = "texto"
            else:
                voice = VoiceInput()
                try:
                    voice.start()
                except VoiceError as exc:
                    print(f"[AVISO] {exc}\n        a continuar em modo texto.")
                    voice, mode = None, "texto"

        print(BANNER.format(
            mode="SIMULATION" if SIMULATION else "REAL (hardware!)",
            ai=provider_status()))

        while True:
            try:
                if voice is not None:
                    try:
                        text = voice.listen_once()
                    except Exception as exc:
                        print(f"[VOICE] falhou: {exc}")
                        if mode != "continuo":
                            continue
                        # modo contínuo: falha de voz não sai do ciclo
                        continue
                else:
                    text = input("\nTu> ").strip()

                if not text:
                    continue
                if self.handle_local(text.lower()):
                    continue
                self.process_text(text)

            except (KeyboardInterrupt, EOFError):
                print()
                if self._confirm("Interrompido. Sair? (s/N)"):
                    break
                continue

    # ------------------------------------------------------------------ #
    # Comandos locais                                                     #
    # ------------------------------------------------------------------ #
    def handle_local(self, low: str) -> bool:
        if low in ("quit", "sair", "exit", "q"):
            raise SystemExit(0)
        if low == "status":
            self.show_status()
            return True
        if low == "menu":
            self.show_menu()
            return True
        if low == "gestos":
            print("Gestos: " + ", ".join(sorted(C.GESTURE_NAMES)))
            return True
        if low in ("help", "?", "ajuda"):
            print(HELP)
            return True
        if low == "stop":
            self.do_stop()
            return True
        if low == "home":
            self.run_plan(C.Plan(intent="home",
                                 actions=[{"type": "home"}], source="builtin"))
            return True
        return False

    def do_stop(self) -> None:
        plan = C.Plan(intent="stop", actions=[{"type": "stop"}], source="builtin")
        self.run_plan(plan)

    # ------------------------------------------------------------------ #
    # Texto/voz -> IA -> validação -> robô                                #
    # ------------------------------------------------------------------ #
    def process_text(self, text: str) -> None:
        state = self._safe_state()
        if self.debug:
            print(f"[DEBUG] estado: {state}")

        # 1. IA (ou palavras-chave se a IA não estiver configurada)
        if self.ai_enabled:
            print("[AI] A interpretar...")
            try:
                plan = self.ai.plan(text, state)
            except Exception as exc:
                print(f"[AI] falhou: {exc}")
                print("[AI] a usar fallback por palavras-chave.")
                plan = keyword_plan(text)
        else:
            plan = keyword_plan(text)

        if plan.intent == "unknown" or not plan.actions:
            reason = plan.reason or "não entendi o pedido"
            print(f"[AI] Não é possível executar: {reason}")
            return

        # 2. Estrutura
        validated = self.safety.validate_structure(
            {"intent": plan.intent, "actions": plan.actions, "reason": plan.reason})
        if validated is None:
            for msg in self.safety.last_validation:
                print(f"[SAFETY] plano rejeitado: {msg}")
            return

        # 3. Valores/limites
        try:
            self.safety.validate_plan(validated, state)
        except C.SafetyError as exc:
            print(f"[SAFETY] plano rejeitado: {exc}")
            return
        print("[SAFETY] Plano validado")

        # 4. Plano legível + confirmação se potencialmente perigoso
        print("[AI] Plano:")
        for line in self.safety.describe_plan(validated):
            print(f"   {line}")
        if self.safety.is_dangerous(validated):
            if not self._confirm("Ação move o robô. Confirmar? (s/N)"):
                print("[OK] Cancelado pelo utilizador.")
                return

        # 5. Execução
        self.run_plan(validated)

    def run_plan(self, plan: C.Plan) -> None:
        """Executa um plano JÁ validado, verificando o estado antes/depois."""
        try:
            state_before = self._safe_state()
            self.safety.check_robot_state(state_before, "antes")
        except C.SafetyError as exc:
            print(f"[SAFETY] execução bloqueada: {exc}")
            return

        if plan.intent == "stop" or any(a["type"] == "stop" for a in plan.actions):
            self.session.stop()
            print("[OK] Robô parado.")
            return

        print("[ROBOT] A executar:")
        ok = False
        try:
            ok = self.session.execute(plan)
        except C.SafetyError as exc:
            print(f"[SAFETY] {exc}")
        except Exception as exc:
            print(f"[ERRO] {exc}")

        if not ok:
            print("[SAFETY] sequência interrompida — nenhum passo adicional é executado.")
            return

        try:
            self.safety.check_robot_state(self._safe_state(), "depois")
        except C.SafetyError as exc:
            print(f"[SAFETY] estado final inseguro: {exc}")
            return
        print("[OK] Concluído")

    # ------------------------------------------------------------------ #
    # Helpers                                                             #
    # ------------------------------------------------------------------ #
    def _safe_state(self) -> dict:
        try:
            return self.session.get_state()
        except Exception:
            return {}

    @staticmethod
    def _confirm(question: str) -> bool:
        try:
            answer = input(f"{question} ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            print()
            return False
        return answer in ("s", "si", "sim", "y", "yes")

    def show_status(self) -> None:
        state = self._safe_state()
        if not state:
            print("[STATUS] estado indisponível")
            return
        pos = state.get("position", {})
        jnt = state.get("joints", {})
        print("[STATUS] TCP=({x}, {y}, {z}) A={a} B={b} C={c}".format(**pos))
        print("[STATUS] Juntas: " + " ".join(f"{k}={v}" for k, v in jnt.items()))
        print(f"[STATUS] erro={state.get('error')}  cinemática={state.get('kinematics')}")

    @staticmethod
    def show_menu() -> None:
        names = sorted(C.GESTURE_NAMES)
        print("\n── MENU DE GESTOS ──────────────")
        for i, n in enumerate(names, 1):
            print(f" {i:2d}. {n}")
