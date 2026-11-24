r"""Testes do motor Ollama, sem abrir sockets reais."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from rebel_tictactoe.config import O
from rebel_tictactoe.game.board import Board
from rebel_tictactoe.game.engine import GameEngine
from rebel_tictactoe.game.ollama import (OllamaError, build_prompts,
                                         choose_ollama_move,
                                         list_ollama_models)


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self) -> bytes:
        return self.payload


def _tags(*models: str) -> dict:
    return {"models": [{"name": name} for name in models]}


def _chat(content: str, thinking: str | None = None) -> dict:
    message = {"content": content}
    if thinking is not None:
        message["thinking"] = thinking
    return {"message": message}


class ModelListingTests(unittest.TestCase):
    def test_lista_modelos_sem_duplicados(self):
        payload = {
            "models": [
                {"name": "qwen2.5:3b"},
                {"model": "llama3.2:1b"},
                {"name": "qwen2.5:3b"},
            ]
        }
        with patch("rebel_tictactoe.game.ollama.urllib.request.urlopen",
                   return_value=_FakeResponse(payload)) as mocked:
            models = list_ollama_models(url="http://127.0.0.1:11434",
                                        timeout=1)
        self.assertEqual(["llama3.2:1b", "qwen2.5:3b"], models)
        request = mocked.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/api/tags"))


class PromptPreviewTests(unittest.TestCase):
    def test_previsualiza_prompts_sem_contactar_o_ollama(self):
        with patch("rebel_tictactoe.game.ollama.urllib.request.urlopen",
                   side_effect=AssertionError("não deve haver pedido")):
            system_prompt, game_prompt = build_prompts(
                Board.from_string("X........"), O)
        self.assertIn("És um jogador forte", system_prompt)
        self.assertIn("Jogas O contra X", game_prompt)
        self.assertIn("Casas livres: 2, 3, 4, 5, 6, 7, 8, 9", game_prompt)


class OllamaMoveTests(unittest.TestCase):
    def test_aceita_json_com_casa_livre(self):
        trace: list[str] = []
        with patch("rebel_tictactoe.game.ollama.urllib.request.urlopen",
                   return_value=_FakeResponse(
                       _chat('{"move": 5}', "Centro é melhor."))) as mocked:
            index = choose_ollama_move(Board.from_string("X........"), O,
                                       model="llama3.2:1b", timeout=1,
                                       trace=trace.append)
        self.assertEqual(4, index)
        body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual("llama3.2:1b", body["model"])
        self.assertEqual("json", body["format"])
        self.assertFalse(body["stream"])
        self.assertTrue(body["think"])
        self.assertIn("X", body["messages"][1]["content"])
        joined = "\n".join(trace)
        self.assertIn("Prompt do sistema (funções e regras)", joined)
        self.assertIn("És um jogador forte", joined)
        self.assertIn("Prompt da jogada", joined)
        self.assertIn("Centro é melhor.", joined)
        self.assertIn("Jogada escolhida: casa 5", joined)

    def test_rejeita_casa_ocupada_e_pede_outra(self):
        responses = [
            _FakeResponse(_chat('{"move": 1}')),
            _FakeResponse(_chat('{"move": 5}')),
        ]
        with patch("rebel_tictactoe.game.ollama.urllib.request.urlopen",
                   side_effect=responses) as mocked:
            index = choose_ollama_move(Board.from_string("X........"), O,
                                       model="llama3.2:1b", timeout=1)
        self.assertEqual(4, index)
        self.assertEqual(2, mocked.call_count)

    def test_duas_respostas_invalidas_falham(self):
        responses = [
            _FakeResponse(_chat('{"move": 1}')),
            _FakeResponse(_chat('{"move": 1}')),
        ]
        with patch("rebel_tictactoe.game.ollama.urllib.request.urlopen",
                   side_effect=responses):
            with self.assertRaises(OllamaError):
                choose_ollama_move(Board.from_string("X........"), O,
                                   model="llama3.2:1b", timeout=1)


class EngineRoutingTests(unittest.TestCase):
    def test_engine_usa_modelo_quando_indicado(self):
        engine = GameEngine("X", "Impossível")
        self.assertTrue(engine.human_move(0).ok)
        with patch("rebel_tictactoe.game.engine.choose_ollama_move",
                   return_value=4) as mocked:
            index = engine.choose_ai_move(model="llama3.2:1b")
        self.assertEqual(4, index)
        self.assertEqual("llama3.2:1b", mocked.call_args.kwargs["model"])


if __name__ == "__main__":
    unittest.main()
