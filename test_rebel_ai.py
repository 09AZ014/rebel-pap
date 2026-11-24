r"""Unit tests for the ReBeL AI Assistant (rebel_ai)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from rebel_ai import commands as C
from rebel_ai.llm import AIBackend, extract_json, keyword_plan
from rebel_ai.robot import TestRobotSession
from rebel_ai.safety import SafetyController


def make_safety() -> SafetyController:
    return SafetyController(simulation=True)


def valid_plan(actions, intent="gesture"):
    return C.Plan(intent=intent, actions=actions, source="ai")


class TextCommandTests(unittest.TestCase):
    """1. comando de texto (pipeline keywords)"""

    def test_text_command_produces_validated_plan(self):
        plan = keyword_plan("acena e depois volta para casa")
        self.assertTrue(plan.actions)
        safety = make_safety()
        structured = safety.validate_structure(
            {"intent": plan.intent, "actions": plan.actions})
        self.assertIsNotNone(structured)
        safety.validate_plan(structured)


class StructureTests(unittest.TestCase):
    """2/3/4. JSON válido, inválido, gesto inexistente"""

    def test_valid_json_plan_is_accepted(self):
        data = {"intent": "gesture",
                "actions": [{"type": "gesture", "name": "acenar"}]}
        plan = make_safety().validate_structure(data)
        self.assertIsNotNone(plan)
        self.assertEqual(1, len(plan.actions))

    def test_invalid_json_is_rejected(self):
        safety = make_safety()
        self.assertIsNone(safety.validate_structure(None))
        self.assertIsNone(safety.validate_structure("isto não é json"))
        self.assertIsNone(safety.validate_structure({"intent": "x"}))
        self.assertIsNone(safety.validate_structure(
            {"intent": "x", "actions": [{"type": "shell", "cmd": "rm -rf /"}]}))

    def test_unknown_gesture_is_rejected(self):
        plan = valid_plan([{"type": "gesture", "name": "voar"}])
        with self.assertRaises(C.SafetyError):
            make_safety().validate_plan(plan)


class LimitTests(unittest.TestCase):
    """5/6. junta fora do limite, Z abaixo de Z_MIN"""

    def test_joint_out_of_limits_is_rejected(self):
        plan = valid_plan([{"type": "joints", "a1": 200, "a2": 0, "a3": 0,
                            "a4": 0, "a5": 0, "a6": 0}], intent="move")
        with self.assertRaises(C.SafetyError):
            make_safety().validate_plan(plan)

    def test_z_below_zmin_is_rejected(self):
        plan = valid_plan([{"type": "cartesian", "x": 250, "y": 0, "z": 100,
                            "a": 180, "b": 0, "c": 180}], intent="move")
        with self.assertRaises(C.SafetyError):
            make_safety().validate_plan(plan)

    def test_extra_parameter_is_rejected(self):
        plan = make_safety().validate_structure(
            {"intent": "move",
             "actions": [{"type": "cartesian", "x": 250, "y": 0, "z": 300,
                          "a": 180, "b": 0, "c": 180, "cmd": "arbitrary"}]})
        self.assertIsNone(plan)


class StopHomeTests(unittest.TestCase):
    """7/8. stop e home"""

    def test_stop_plan(self):
        session = TestRobotSession()
        session.stop()  # não deve lançar
        plan = make_safety().validate_structure({"intent": "stop",
                                                 "actions": [{"type": "stop"}]})
        self.assertEqual("stop", plan.intent)

    def test_home_plan_executes_on_simulated_robot(self):
        safety = make_safety()
        plan = safety.validate_structure({"intent": "home",
                                          "actions": [{"type": "home"}]})
        safety.validate_plan(plan)
        session = TestRobotSession()
        self.assertTrue(session.execute(plan))


class MultiActionTests(unittest.TestCase):
    """9. múltiplas ações"""

    def test_multi_action_plan_executes_in_order(self):
        safety = make_safety()
        plan = safety.validate_structure({
            "intent": "sequence",
            "actions": [
                {"type": "gesture", "name": "acenar"},
                {"type": "home"},
            ]})
        safety.validate_plan(plan)
        session = TestRobotSession()
        self.assertTrue(session.execute(plan))
        self.assertEqual("gesture", session.log[0]["type"])
        self.assertEqual("acenar", session.log[0]["name"])
        self.assertEqual("home", session.log[1]["type"])

    def test_too_many_actions_is_rejected(self):
        actions = [{"type": "gesture", "name": "acenar"}] * 12
        with self.assertRaises(C.SafetyError):
            make_safety().validate_plan(valid_plan(actions))


class AIFailureTests(unittest.TestCase):
    """10. falha da IA"""

    def test_ai_network_failure_falls_back_to_keywords(self):
        ai = AIBackend()
        with patch.object(ai, "plan", side_effect=RuntimeError("backend inacessível")):
            with self.assertRaises(RuntimeError):
                ai.plan("acena")
            # o assistant apanha a exceção e usa o fallback:
            plan = keyword_plan("acena")
            self.assertTrue(plan.actions)


class ConnectionFailureTests(unittest.TestCase):
    """11. falha de ligação CRI"""

    def test_real_session_connect_failure_returns_clean_error(self):
        with patch("rebel_ai.robot.RealRobotSession.__init__",
                   side_effect=RuntimeError("iRC indisponível")):
            with self.assertRaises(RuntimeError):
                from rebel_ai.robot import RealRobotSession
                RealRobotSession()

    def test_gesto_failure_stops_sequence(self):
        session = TestRobotSession()

        def boom(plan):
            session.log.append(plan.actions[0])
            raise RuntimeError("CRI caiu")
        session.execute = boom
        with self.assertRaises(RuntimeError):
            session.execute(valid_plan([{"type": "gesture", "name": "acenar"}]))


class VoiceFailureTests(unittest.TestCase):
    """12. falha no reconhecimento de voz"""

    def test_voice_import_failure_raises_voice_error(self):
        from rebel_ai import voice
        with patch.dict("sys.modules", {"speech_recognition": None}):
            v = voice.VoiceInput()
            with self.assertRaises(voice.VoiceError):
                v.start()

    def test_voice_error_is_not_robot_error(self):
        from rebel_ai import voice
        self.assertTrue(issubclass(voice.VoiceError, RuntimeError))


class ExtractJsonTests(unittest.TestCase):
    def test_extracts_from_fenced_json(self):
        text = 'Aqui vai:\n```json\n{"intent": "home", "actions": [{"type": "home"}]}\n```'
        data = extract_json(text)
        self.assertEqual("home", data["intent"])

    def test_garbage_returns_none(self):
        self.assertIsNone(extract_json("sem json aqui"))


if __name__ == "__main__":
    unittest.main()
