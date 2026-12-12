# SPDX-License-Identifier: GPL-3.0-or-later
"""Artsy reachability and positioning for attended native G28."""

import math


class ArtsyVerifiedHoming:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.extra = self.printer.load_object(config, "verified_homing")
        self.clear_x = config.getfloat("clear_x")
        self.corridor_min = config.getfloat("corridor_min")
        self.corridor_max = config.getfloat("corridor_max", above=self.corridor_min)
        self.park_y = config.getfloat("park_y", above=self.corridor_min, below=self.corridor_max)
        self.park_x = config.getfloat("park_x", above=self.clear_x)
        self.park_speed = config.getfloat("park_speed", above=0.)
        if not all(map(math.isfinite, (self.clear_x, self.corridor_min, self.corridor_max,
                                       self.park_y, self.park_x, self.park_speed))):
            raise config.error("Artsy reachability values must be finite")
        self.printer.add_object("verified_homing_reachability", self)
        self.printer.lookup_object("gcode").register_command("ARTSY_VERIFIED_PARK", self.cmd_park)

    def _pose(self):
        toolhead = self.printer.lookup_object("toolhead")
        now = self.printer.get_reactor().monotonic()
        return toolhead, toolhead.get_status(now)["homed_axes"], toolhead.get_position()

    def allows_axis(self, index, gcmd):
        _, homed, position = self._pose()
        if gcmd.get_int("C", 0) != 1:
            return False
        if index == 0:
            return "y" in homed and self.corridor_min < position[1] < self.corridor_max
        if index == 1:
            if "x" in homed:
                return position[0] > self.clear_x
            return True
        return False

    def before_override(self, gcmd):
        axes = [axis for axis in "xyz" if gcmd.get(axis.upper(), None) is not None] or list("xyz")
        if not any(self.extra.manages_g28(axis) for axis in axes):
            return False
        kin = self.extra._motion_context(gcmd, require_clearance=False)
        if not all(self.extra.manages_g28(axis) for axis in "xy"):
            raise gcmd.error("Artsy verified G28 requires both X and Y managed")
        toolhead, homed, position = self._pose()
        for index, park in enumerate((self.park_x, self.park_y)):
            low, high = kin.rails[index].get_range()
            if not low <= park <= high or self.park_speed > toolhead.max_velocity:
                raise gcmd.error("Artsy park is outside the configured motion limits")
        first = 1 if "y" in axes else 0
        if not self.allows_axis(first, gcmd):
            raise gcmd.error("Artsy verified G28 requires a confirmed clear start")
        if "z" in axes and not all(axis in axes or axis in homed for axis in "xy"):
            raise gcmd.error("Artsy Z homing requires both XY coordinates")
        if "z" in axes and "x" not in axes and position[0] != self.park_x:
            raise gcmd.error("Artsy Y/Z homing requires X at the reviewed probe park")
        return True

    def cmd_park(self, gcmd):
        self.extra._motion_context(gcmd, require_clearance=False)
        axis = gcmd.get("AXIS").lower()
        if axis not in ("x", "y") or not self.extra.manages_g28(axis):
            raise gcmd.error("Artsy park requires a managed X or Y axis")
        index = "xy".index(axis)
        toolhead, homed, _ = self._pose()
        if axis not in homed or not self.allows_axis(index, gcmd):
            raise gcmd.error("Artsy park requires a trusted axis and confirmed clearance")
        target = [None, None]
        target[index] = (self.park_x, self.park_y)[index]
        toolhead.manual_move(target, self.park_speed)
        toolhead.wait_moves()


def load_config(config):
    return ArtsyVerifiedHoming(config)
