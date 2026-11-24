import asyncio
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import rebel_gestos as rg


def _state(joints=None):
    values = dict(rg.HOME_JOINTS if joints is None else joints)
    return SimpleNamespace(
        position_robot=SimpleNamespace(
            X=rg.HOME_X, Y=rg.HOME_Y, Z=rg.HOME_Z,
            A=rg.HOME_A, B=rg.HOME_B, C=rg.HOME_C,
        ),
        joints_current=SimpleNamespace(**values),
        active_control=True,
        kinematics_state="KINEMATICS_OK",
        combined_axes_error="",
    )


class FakeRobot:
    def __init__(self, joints=None):
        self.robot_state = _state(joints)
        self.connected = False


def _player(joints=None):
    player = object.__new__(rg.RebelPlayer)
    player.robot = FakeRobot(joints)
    player._loop = None
    player._channel = None
    player._control = False
    player._enabled = False
    player._healthy = True
    player._status_lock = threading.Lock()
    player._status_seq = 0
    player._status_at = time.monotonic()
    return player


class GestureValidationTests(unittest.TestCase):
    def test_all_gestures_respect_project_limits(self):
        for name, spec in rg.GESTOS.items():
            self.assertEqual([], rg.validate_gesto(spec.steps), name)

    def test_all_gestures_but_largar_require_home_and_finish_home(self):
        for name, spec in rg.GESTOS.items():
            if name == "largar":
                self.assertFalse(spec.requires_home)
                continue
            if name != "home":
                self.assertTrue(spec.requires_home, name)
            last = spec.steps[-1]
            self.assertEqual("joints", last.kind, name)
            self.assertEqual(rg.HOME_JOINTS,
                             {axis: last.params[axis] for axis in rg._AXES}, name)


class MotionConfirmationTests(unittest.TestCase):
    def test_wait_settled_requires_three_fresh_target_states(self):
        start = {axis: 0.0 for axis in rg._AXES}
        player = _player(start)
        target = rg.MotionTarget("joints", dict(rg.HOME_JOINTS))

        def publish_target():
            time.sleep(0.02)
            for _ in range(rg.SETTLED_STATUS_SAMPLES):
                player.robot.robot_state.joints_current = SimpleNamespace(**rg.HOME_JOINTS)
                player._on_status(player.robot.robot_state)
                time.sleep(0.02)

        worker = threading.Thread(target=publish_target)
        worker.start()
        player._wait_settled(target, status_before=0, timeout=0.5)
        worker.join()
        self.assertGreaterEqual(player._status_seq, rg.SETTLED_STATUS_SAMPLES)

    def test_transport_timeout_never_sends_home(self):
        player = _player()
        player.run_steps = Mock(side_effect=rg.CRIAckTimeout("sem CMDACK"))
        player._force_close_transport = Mock()
        player._diagnostics = Mock(return_value="STATUS=2.0s")

        self.assertFalse(player.run_gesto("acenar"))
        self.assertEqual(1, player.run_steps.call_count)
        player._force_close_transport.assert_called_once()


class CleanupTests(unittest.TestCase):
    def test_keyboard_interrupt_during_cleanup_forces_close_without_traceback(self):
        player = _player()
        player._enabled = True
        player._control = True
        player._channel = SimpleNamespace(
            command=Mock(side_effect=KeyboardInterrupt),
        )
        player._force_close_transport = Mock()
        player._close_loop = Mock()

        player.disconnect()

        player._force_close_transport.assert_called_once()
        player._close_loop.assert_called_once()
        self.assertFalse(player._enabled)
        self.assertFalse(player._control)


class CRIChannelTests(unittest.TestCase):
    def test_ack_timeout_uses_short_channel_timeout(self):
        class TimeoutRobot:
            answer_events_lock = threading.Lock()
            answer_events = {"7": object()}
            error_messages = {}

            def send_command(self, *_args, **_kwargs):
                return 7

            async def _wait_for_answer_async(self, *_args, **_kwargs):
                raise RuntimeError("Did not receive message_id='7' answer within timeout=5.0 s.")

        loop = asyncio.new_event_loop()
        try:
            channel = rg.CRIChannel(TimeoutRobot(), loop)
            with self.assertRaises(rg.CRIAckTimeout):
                channel.command("CMD Move Joint 0 0 0 0 0 0 0 0 0 30", timeout=0.01)
        finally:
            loop.close()


if __name__ == "__main__":
    unittest.main()
