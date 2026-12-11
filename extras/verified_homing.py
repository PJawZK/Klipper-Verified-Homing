# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only Klipper entry point for staged Verified Homing integration."""

import json


class VerifiedHoming:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.enabled = config.getboolean("enabled", False)
        if self.enabled:
            self.printer.lookup_object("gcode").register_command(
                "VERIFIED_HOMING_STATUS", self.cmd_VERIFIED_HOMING_STATUS,
                desc="Show native homing geometry and Verified Homing availability")

    def get_status(self, eventtime):
        if not self.enabled:
            return {"enabled": False, "state": "disabled", "axes": {}}
        toolhead = self.printer.lookup_object("toolhead", None)
        if toolhead is None or self.printer.get_state_message()[1] != "ready":
            return {"enabled": True, "state": "host_unavailable", "axes": {}}
        kin = toolhead.get_kinematics()
        if kin.__class__.__module__ != "kinematics.corexy":
            return {"enabled": True, "state": "unsupported_kinematics", "axes": {}}
        axes = {}
        for axis, rail in zip("xy", kin.rails):
            minimum, maximum = rail.get_range()
            home = rail.get_homing_info()
            axes[axis] = {
                "minimum": minimum,
                "maximum": maximum,
                "working_span": maximum - minimum,
                "direction": "positive" if home.positive_dir else "negative",
                "endstop": home.position_endstop,
                "homing_speed": home.speed,
            }
        return {"enabled": True, "state": "read_only", "axes": axes}

    def cmd_VERIFIED_HOMING_STATUS(self, gcmd):
        status = self.get_status(self.printer.get_reactor().monotonic())
        gcmd.respond_info(json.dumps(status, sort_keys=True))


def load_config(config):
    return VerifiedHoming(config)
