r"""
rebel_ai — assistente de IA para o ReBeL-6DOF-03 (simulado).
===========================================================
Camadas:
  config    — configuração e limites (reutilizados de rebel_gestos)
  commands  — contrato JSON estrito entre IA, segurança e robô
  safety    — SafetyController (autoridade final)
  llm       — backends de IA trocáveis (OpenRouter/OpenAI/Ollama) + fallback
  voice     — voz → texto (opcional, mesmo pipeline de validação)
  robot     — execução de planos validados via RebelPlayer
  assistant — interface de terminal
"""

from rebel_ai.assistant import Assistant
from rebel_ai.commands import Plan, SafetyError
from rebel_ai.llm import AIBackend, keyword_plan
from rebel_ai.robot import make_session, RealRobotSession, TestRobotSession
from rebel_ai.safety import SafetyController

__all__ = [
    "Assistant", "Plan", "SafetyError", "AIBackend", "keyword_plan",
    "make_session", "RealRobotSession", "TestRobotSession", "SafetyController",
]
