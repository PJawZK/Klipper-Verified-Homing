"""Fault injection for the modern bounded UART and cleanup contracts."""
import sys
import unittest
from unittest.mock import Mock, MagicMock

sys.path.insert(0, sys.argv.pop(1) + "/klippy")
from extras import tmc_uart, homing, tmc, tmc2130, tmc2209


class UARTTests(unittest.TestCase):
    def setUp(self):
        self.uart = u = tmc_uart.MCU_TMC_uart.__new__(tmc_uart.MCU_TMC_uart)
        u.printer = Mock()
        u.printer.command_error = ValueError
        u.printer.get_start_args.return_value = {}
        self.reactor = u.printer.get_reactor()
        self.now = 0.
        self.reactor.monotonic.side_effect = lambda: self.now
        self.reactor.pause.side_effect = self.advance
        u.mcu_uart = Mock()
        u.mcu_uart.homing_unconfirmed = False
        u.mutex = MagicMock()
        u.mutex.test.return_value = False
        u.name_to_reg = {"IFCNT": 2, "GCONF": 0, "TPWMTHRS": 19}
        u.instance_id = None
        u.addr = 0
        u.ifcnt = None

    def advance(self, now):
        self.now = now

    def replies(self, *values):
        self.uart.mcu_uart.reg_read.side_effect = [
            {"data": value, "#receive_time": 0.} for value in values]

    def test_contention_expires_without_submission(self):
        self.uart.mutex.test.return_value = True
        with self.assertRaisesRegex(ValueError, "admission deadline"):
            self.uart.read_homing_register("GCONF", .03)
        self.uart.mcu_uart.reg_read.assert_not_called()
        self.uart.mutex.__enter__.assert_not_called()

    def test_ack_and_masked_readback(self):
        self.replies(255, 0, 0x14)
        self.assertEqual(self.uart.write_homing_register("GCONF", 4, 1., 4),
                         "readback_verified")

    def test_write_only(self):
        self.replies(4, 5)
        self.assertEqual(self.uart.write_homing_register("TPWMTHRS", 0, 1.),
                         "write_acknowledged")
        self.assertEqual(self.uart.mcu_uart.reg_read.call_count, 2)

    def test_mismatch_is_not_confirmation(self):
        self.replies(4, 5, 0)
        with self.assertRaisesRegex(ValueError, "readback mismatch"):
            self.uart.write_homing_register("GCONF", 4, 1., 4)

    def test_lost_reply_quarantines(self):
        self.replies(4, None)
        with self.assertRaises(ValueError):
            self.uart.write_homing_register("GCONF", 4, 1.)
        self.assertIsNone(self.uart.ifcnt)
        with self.assertRaisesRegex(ValueError, "quarantined"):
            self.uart.read_homing_register("GCONF", 2.)

    def test_stock_read(self):
        self.replies(7)
        self.assertEqual(self.uart.get_register("GCONF"), 7)
        self.uart.mcu_uart.reg_read.assert_called_once_with(None, 0, 0)


class CleanupTests(unittest.TestCase):
    def test_primary_preserved_and_all_cleanups_attempted(self):
        printer = Mock()
        endstop = Mock()
        endstop.get_steppers.return_value = [Mock()]
        move = homing.HomingMove(printer, [(endstop, "x")], Mock(), verified=True)
        first, second = Mock(), Mock(side_effect=RuntimeError("restore"))
        move.add_driver_cleanup(first)
        move.add_driver_cleanup(second)
        move._attempted_endstops.append(endstop)
        printer.get_reactor().monotonic.return_value = 0.
        move._homing_move = Mock(side_effect=ValueError("prepare"))
        with self.assertRaisesRegex(ValueError, "prepare"):
            move.homing_move([0., 0., 0., 0.], 10.)
        first.assert_called_once()
        second.assert_called_once()
        endstop.home_cancel.assert_called_once_with(2.5)
        printer.invoke_shutdown.assert_called_once()

    def test_restore_failure_after_success(self):
        printer = Mock()
        move = homing.HomingMove(printer, [], Mock(), verified=True)
        move._homing_move = Mock(return_value=[0., 0., 0., 0.])
        move.add_driver_cleanup(Mock(side_effect=RuntimeError("restore")))
        with self.assertRaisesRegex(RuntimeError, "restore"):
            move.homing_move([0., 0., 0., 0.], 10.)
        printer.invoke_shutdown.assert_called_once()


    def test_stock_move_does_not_run_verified_cleanup(self):
        printer = Mock()
        move = homing.HomingMove(printer, [], Mock())
        callback = Mock()
        move.add_driver_cleanup(callback)
        move._homing_move = Mock(return_value=[0., 0., 0., 0.])
        move.homing_move([0., 0., 0., 0.], 10.)
        callback.assert_not_called()


class CurrentTests(unittest.TestCase):
    def setUp(self):
        self.helper = c = tmc2130.TMCCurrentHelper.__new__(tmc2130.TMCCurrentHelper)
        c.printer = Mock()
        c.printer.command_error = ValueError
        c.sense_resistor = .110
        c.fields = tmc.FieldHelper(tmc2209.Fields)
        c.mcu_tmc = Mock()
        c.mcu_tmc.read_homing_register.return_value = None
        c.mcu_tmc.write_homing_register.return_value = "write_acknowledged"
        c.req_hold_current = .45
        vsense, irun, ihold = c._calc_current(1.3, .45)
        for field, value in (("vsense", vsense), ("irun", irun),
                             ("ihold", ihold), ("iholddelay", 8)):
            c.fields.set_field(field, value)
        self.original = dict(c.fields.registers)
        self.current = c.get_current()
        self.move = homing.HomingMove(c.printer, [], Mock(), verified=True)
        self.move.preparation_deadline = Mock(return_value=1.)
        self.move.cleanup_deadline = Mock(return_value=2.)

    def run_move(self, action):
        self.move._homing_move = Mock(side_effect=action)
        return self.move.homing_move([0., 0., 0., 0.], 10.)

    def assert_restored(self):
        self.assertEqual(dict(self.helper.fields.registers), self.original)
        self.assertEqual(self.helper.get_current(), self.current)

    def test_exact_unequal_current_restore(self):
        def action(*args):
            self.helper.prepare_homing_current(self.move, .7, .7)
            self.assertNotEqual(self.helper.get_current(), self.current)
        self.run_move(action)
        self.assert_restored()
        calls = self.helper.mcu_tmc.write_homing_register.call_args_list
        self.assertEqual([c.args[0] for c in calls],
                         ["CHOPCONF", "IHOLD_IRUN", "IHOLD_IRUN", "CHOPCONF"])
        self.assertEqual([c.args[2] for c in calls], [1., 1., 2., 2.])

    def test_partial_current_write_restores_both(self):
        self.helper.mcu_tmc.write_homing_register.side_effect = [
            "ok", ValueError("partial current"), "ok", "ok"]
        with self.assertRaisesRegex(ValueError, "partial current"):
            self.run_move(lambda *a: self.helper.prepare_homing_current(
                self.move, .7, .7))
        self.assert_restored()
        self.assertEqual(self.helper.mcu_tmc.write_homing_register.call_count, 4)

    def test_failed_current_restore_still_attempts_other_register(self):
        self.helper.mcu_tmc.write_homing_register.side_effect = [
            "ok", "ok", ValueError("restore"), "ok"]
        with self.assertRaisesRegex(ValueError, "restore"):
            self.run_move(lambda *a: self.helper.prepare_homing_current(
                self.move, .7, .7))
        self.assert_restored()
        self.assertEqual(self.helper.mcu_tmc.write_homing_register.call_count, 4)
        self.helper.printer.invoke_shutdown.assert_called_once()

    def test_no_change_does_not_write(self):
        # Use the exact native current request, not rounded status values.
        self.run_move(lambda *a: self.helper.prepare_homing_current(
            self.move, 1.3, .45))
        self.assert_restored()
        self.helper.mcu_tmc.write_homing_register.assert_not_called()


if __name__ == "__main__":
    unittest.main()
