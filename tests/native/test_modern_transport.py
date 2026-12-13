"""Modern trigger transport regression tests with injected MCU boundaries."""
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv.pop(1) + "/klippy")
import mcu


class ModernTransportTests(unittest.TestCase):
    def setUp(self):
        self.dispatch = mcu.TriggerDispatch.__new__(mcu.TriggerDispatch)
        self.dispatch._mcu = Mock()
        self.dispatch._mcu.get_printer().command_error = ValueError
        self.dispatch._trdispatch = object()
        self.syncs = self.dispatch._trsyncs = [Mock() for _ in range(3)]
        self.dispatch._started = []
        self.dispatch._stop_unconfirmed = False
        for sync in self.syncs:
            sync.stop.return_value = mcu.MCU_trsync.REASON_HOST_REQUEST
        ffi = patch.object(mcu.chelper, "get_ffi", return_value=(Mock(), Mock()))
        ffi.start()
        self.addCleanup(ffi.stop)

    def test_partial_arm_cleanup(self):
        self.syncs[1].start.side_effect = TimeoutError("arm")
        with self.assertRaises(TimeoutError):
            self.dispatch.start(10.)
        self.dispatch.stop()
        for sync in self.syncs[:2]:
            sync.stop.assert_called_once()
        self.syncs[2].stop.assert_not_called()
        self.dispatch.stop()
        self.syncs[0].stop.assert_called_once()

    def test_disconnect_quarantines_dispatch(self):
        self.dispatch.start(10.)
        self.syncs[0].stop.side_effect = OSError("disconnect")
        with self.assertRaises(OSError):
            self.dispatch.stop()
        for sync in self.syncs:
            sync.stop.assert_called_once()
        with self.assertRaises(ValueError):
            self.dispatch.start(11.)
        with self.assertRaises(ValueError):
            self.dispatch.stop()

    def endstop(self):
        endstop = mcu.MCU_endstop.__new__(mcu.MCU_endstop)
        endstop._home_state = "armed"
        endstop._oid = 1
        endstop._mcu = self.dispatch._mcu
        endstop._mcu.is_fileoutput.return_value = False
        endstop._home_cmd = Mock()
        endstop._query_cmd = Mock()
        endstop._query_cmd.send.return_value = {"homing": 0}
        endstop._dispatch = self.dispatch
        self.dispatch.start(10.)
        return endstop

    def test_disable_ack_loss(self):
        endstop = self.endstop()
        endstop._home_cmd.send_wait_ack.side_effect = TimeoutError("disable")
        with self.assertRaises(TimeoutError):
            endstop.home_cancel()
        for sync in self.syncs:
            sync.stop.assert_called_once()
        self.assertEqual(endstop._home_state, "unconfirmed")

    def test_disable_readback_failure(self):
        endstop = self.endstop()
        endstop._query_cmd.send.return_value = {"homing": 1}
        with self.assertRaisesRegex(ValueError, "disable unconfirmed"):
            endstop.home_cancel()
        self.assertEqual(endstop._home_state, "unconfirmed")

    def test_confirmed_cancel_is_idempotent(self):
        endstop = self.endstop()
        self.assertEqual(endstop.home_cancel(), mcu.MCU_trsync.REASON_HOST_REQUEST)
        self.assertEqual(endstop._home_state, "idle")
        endstop.home_cancel()
        endstop._home_cmd.send_wait_ack.assert_called_once()

    def test_trigger_still_armed_is_not_confirmation(self):
        sync = mcu.MCU_trsync.__new__(mcu.MCU_trsync)
        sync._response_trsync = Mock()
        response = sync._response_trsync
        sync._mcu = self.dispatch._mcu
        sync._mcu.is_fileoutput.return_value = False
        sync._steppers = [Mock()]
        sync._oid = 3
        sync._trsync_query_cmd = Mock()
        sync._trsync_query_cmd.send.return_value = {"can_trigger": 1, "trigger_reason": 2}
        with self.assertRaisesRegex(ValueError, "stop unconfirmed"):
            sync.stop()
        response.unregister.assert_called_once()
        sync._steppers[0].note_homing_end.assert_not_called()


    @unittest.skipUnless(hasattr(mcu.CommandWrapper, 'send_wait_ack_bounded'),
                         'bounded cleanup patch not installed')
    def test_bounded_cancel_reserves_participant_and_readback_time(self):
        endstop = self.endstop()
        reactor = endstop._mcu.get_printer().get_reactor()
        now = [0.]
        reactor.monotonic.side_effect = lambda: now[0]
        def lost_ack(data, deadline):
            now[0] = deadline
            raise TimeoutError("disable")
        endstop._home_cmd.send_wait_ack_bounded.side_effect = lost_ack
        endstop._query_cmd.send_bounded.return_value = {"homing": 0}
        with self.assertRaisesRegex(TimeoutError, "disable"):
            endstop.home_cancel(3.)
        endstop._home_cmd.send_wait_ack_bounded.assert_called_once_with(
            [1, 0, 0, 0, 0, 0, 0, 0], 1.)
        for sync in self.syncs:
            sync.stop.assert_called_once()
            self.assertLessEqual(sync.stop.call_args.args[0], 2.)
        endstop._query_cmd.send_bounded.assert_called_once_with([1], 3.)
        self.assertEqual(endstop._home_state, "unconfirmed")

    @unittest.skipUnless(hasattr(mcu.CommandWrapper, 'send_wait_ack_bounded'),
                         'bounded cleanup patch not installed')
    def test_bounded_dispatch_continues_after_timeout(self):
        self.dispatch.start(10.)
        reactor = self.dispatch._mcu.get_printer().get_reactor()
        now = [0.]
        reactor.monotonic.side_effect = lambda: now[0]
        def timeout(deadline):
            now[0] = deadline
            raise TimeoutError("participant")
        self.syncs[0].stop.side_effect = timeout
        with self.assertRaises(TimeoutError):
            self.dispatch.stop(3.)
        self.syncs[0].stop.assert_called_once_with(1.)
        self.syncs[1].stop.assert_called_once_with(2.)
        self.syncs[2].stop.assert_called_once_with(3.)
        self.assertTrue(self.dispatch._stop_unconfirmed)


if __name__ == "__main__":
    unittest.main()
