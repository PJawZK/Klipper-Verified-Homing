# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional CoreXY reachability, parking and sequencing for Verified Homing."""

import math


class VerifiedHomingReachability:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.extra = self.printer.load_object(config, "verified_homing")
        self.axis_rules = {}
        self.parks = {}
        self.order = config.get("homing_order", "").lower()
        if self.order not in ("", "xy", "yx"):
            raise config.error("homing_order must be xy or yx when specified")
        self.attended = config.getboolean("require_clearance", False)
        self.guard_override = config.getboolean("guard_override", False)
        self.recovery = config.getboolean("allow_trusted_recovery", False)
        for axis in "xy":
            limits = {}
            for kind in ("clearance", "corridor"):
                lo, hi = (config.getfloat(f"{axis}_{kind}_{side}", None)
                          for side in ("min", "max"))
                if any(value is not None and not math.isfinite(value) for value in (lo, hi)):
                    raise config.error("Reachability boundaries must be finite")
                if lo is not None and hi is not None and lo >= hi:
                    raise config.error(f"{axis}_{kind}_min must be less than {axis}_{kind}_max")
                limits[kind] = (lo, hi)
            self.axis_rules[axis] = limits
            position = config.getfloat(f"{axis}_park", None)
            speed = config.getfloat(f"{axis}_park_speed", None, above=0.)
            if (position is None) != (speed is None) or any(
                    value is not None and not math.isfinite(value) for value in (position, speed)):
                raise config.error(f"{axis}_park and {axis}_park_speed must be finite and set together")
            if position is not None:
                self.parks[axis] = (position, speed)
        self.printer.register_event_handler("klippy:connect", self._check_parks)
        if self.recovery:
            self.printer.lookup_object("gcode").register_command(
                "VERIFIED_RECOVER", self.cmd_recover)

    def _pose(self):
        toolhead = self.printer.lookup_object("toolhead")
        now = self.printer.get_reactor().monotonic()
        return toolhead, toolhead.get_status(now)["homed_axes"], toolhead.get_position()

    def _check_parks(self):
        if not self.extra.enabled or self.extra.g28_mode != "policy":
            return
        toolhead, _, _ = self._pose()
        kin = toolhead.get_kinematics()
        for axis, (park, speed) in self.parks.items():
            low, high = kin.rails["xy".index(axis)].get_range()
            if not low <= park <= high or speed > toolhead.max_velocity:
                raise self.printer.config_error(f"Verified {axis.upper()} park exceeds native motion limits")

    @staticmethod
    def _inside(value, bounds):
        lo, hi = bounds
        return (lo is None or value > lo) and (hi is None or value < hi)

    def travel_state(self, index, homed, position):
        """Classify full travel on this axis from its orthogonal coordinate."""
        bounds = self.axis_rules["xy"[index]]["clearance"]
        if bounds == (None, None):
            return "clear"
        if "xy"[1 - index] not in homed:
            return "unknown"
        return "clear" if self._inside(position[1 - index], bounds) else "restricted"

    def _allows(self, index, homed, position, attended):
        state = self.travel_state(index, homed, position)
        if state == "restricted" or (state == "unknown" and not attended):
            return False
        # A full seek may cross a gate for the other axis. Keep the other
        # coordinate inside its corridor throughout this seek.
        other = "xy"[1 - index]
        corridor = self.axis_rules[other]["corridor"]
        return corridor == (None, None) or (
            other in homed and self._inside(position[1 - index], corridor))

    def allows_axis(self, index, gcmd):
        _, homed, position = self._pose()
        attended = gcmd.get_int("C", 0) == 1
        return (attended or not self.attended) and self._allows(index, homed, position, attended)

    def ordered_axes(self, axes):
        if not self.order:
            return axes
        order = ["xy".index(axis) for axis in self.order]
        return [index for index in order if index in axes] + [index for index in axes if index > 1]

    def before_override(self, gcmd):
        if not self.guard_override:
            return False
        axes = [i for i, axis in enumerate("XYZ") if gcmd.get(axis, None) is not None] or [0, 1, 2]
        managed = [i for i in self.ordered_axes(axes)
                   if i < 2 and self.extra.manages_g28("xy"[i])]
        if not managed:
            return False
        self.extra._motion_context(gcmd, require_clearance=False)
        if not self.allows_axis(managed[0], gcmd):
            raise gcmd.error("Verified G28 requires a confirmed clear start")
        _, homed, position = self._pose()
        if 2 in axes:
            for index, axis in enumerate("xy"):
                if index not in axes and (axis not in homed or (
                        axis in self.parks and position[index] != self.parks[axis][0])):
                    raise gcmd.error("Combined Z homing requires trusted XY at configured probe parks")
        return True

    def after_axis(self, index, gcmd):
        axis = "xy"[index]
        if axis not in self.parks:
            return
        toolhead, homed, _ = self._pose()
        if axis not in homed or not self.allows_axis(index, gcmd):
            raise gcmd.error("Verified park requires trusted coordinates and confirmed clearance")
        park, speed = self.parks[axis]
        target = [None, None]
        target[index] = park
        toolhead.manual_move(target, speed)
        toolhead.wait_moves()

    def get_status(self, eventtime):
        _, homed, position = self._pose()
        return {"homing_order": self.order or "xy",
                "travel": {axis: self.travel_state(index, homed, position)
                           for index, axis in enumerate("xy")}}

    def cmd_recover(self, gcmd):
        kin = self.extra._motion_context(gcmd, require_clearance=False)
        axis = gcmd.get("AXIS").lower()
        if self.extra.g28_mode != "policy" or axis not in ("x", "y") or gcmd.get_int("C", 0) != 1:
            raise gcmd.error("Trusted recovery requires policy mode, AXIS=X or Y, and C=1")
        index = "xy".index(axis)
        other = "xy"[1 - index]
        toolhead, homed, position = self._pose()
        corridor = self.axis_rules[axis]["corridor"]
        if (self.travel_state(index, homed, position) != "restricted"
                or corridor == (None, None) or axis not in homed
                or not self._inside(position[index], corridor)
                or not all(self.extra.manages_g28(a) for a in "xy")
                or other not in self.parks
                or not self._inside(self.parks[other][0], self.axis_rules[axis]["clearance"])
                or not self.allows_axis(1 - index, gcmd)):
            raise gcmd.error("Restricted recovery requires a trusted corridor and a clear escape park")
        # Validate the post-escape geometry before starting the first seek.
        escaped = list(position)
        escaped[1 - index] = self.parks[other][0]
        if not self._allows(index, "xy", escaped, True):
            raise gcmd.error("Restricted recovery exit conflicts with another reachability constraint")
        self.extra._verify_axes(gcmd, kin, other)
        self.after_axis(1 - index, gcmd)
        if not self.allows_axis(index, gcmd):
            raise gcmd.error("Restricted recovery did not establish full travel")
        self.extra._verify_axes(gcmd, kin, axis)
        self.after_axis(index, gcmd)


def load_config(config):
    return VerifiedHomingReachability(config)
