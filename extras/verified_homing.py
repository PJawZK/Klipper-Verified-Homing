# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in Klipper entry point for native verified homing."""

import json


class VerifiedHoming:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.enabled = config.getboolean("enabled", False)
        self.calibration = {}
        self._active = None
        self.last = None
        self.failed_axis = None
        self.homing_current = config.getfloat("homing_current", None, above=0.)
        for axis in "xy":
            span = config.getfloat(axis + "_reference", None, above=0.)
            if span is not None:
                self.calibration[axis] = (
                    span, config.getfloat(axis + "_extension", 0., minval=0.),
                    config.getfloat(axis + "_tolerance", above=0.))
        self.motion_configured = self.enabled and bool(self.calibration)
        if self.enabled:
            gcode = self.printer.lookup_object("gcode")
            gcode.register_command("VERIFIED_HOMING_STATUS", self.cmd_VERIFIED_HOMING_STATUS,
                                   desc="Show native homing geometry and Verified Homing availability")
            if self.motion_configured:
                gcode.register_command("VERIFIED_HOME", self.cmd_VERIFIED_HOME,
                                       desc="Verify selected CoreXY axes in explicit order")

    def admits_reference(self, capability, axis):
        from greenlet import getcurrent

        return (self.motion_configured and self._active is not None
                and self._active == (getcurrent(), capability, axis))

    def cmd_VERIFIED_HOME(self, gcmd):
        from greenlet import getcurrent

        printer = self.printer
        toolhead = printer.lookup_object("toolhead")
        gcode = printer.lookup_object("gcode")
        axes = gcmd.get("AXES").lower()
        sd = printer.lookup_object("virtual_sdcard", None)
        if (not getattr(toolhead, "supports_native_verified_homing", lambda: False)()
                or getattr(printer, "_artsy_y_observation", None) is not None):
            raise gcmd.error("Normal-host private-reference support is unavailable")
        if (printer.is_shutdown() or self._active is not None or not gcode.get_mutex().test()
                or (sd is not None and (sd.is_active() or sd.current_file is not None))):
            raise gcmd.error("Verified homing requires exclusive G-code dispatch and idle virtual SD")
        if (not axes or len(set(axes)) != len(axes)
                or any(axis not in self.calibration for axis in axes)):
            raise gcmd.error("AXES must list each calibrated axis once, in the intended order")
        if self.failed_axis is not None and axes[0] != self.failed_axis:
            raise gcmd.error("Retry the failed axis before verifying another axis")
        if gcmd.get_int("CLEARANCE", 0) != 1:
            raise gcmd.error("Establish physical clearance for every selected seek and release")
        kin = toolhead.get_kinematics()
        if kin.__class__.__module__ != "kinematics.corexy":
            raise gcmd.error("Verified homing supports CoreXY")

        from kvh_pair_engine import RELEASE_DISTANCE, observation_context, observe_pair
        from verified_homing import AdaptiveSpan, VerificationError, released_position
        # Reject unusable comparisons and unsupported native rails before any seek.
        plans = []
        try:
            for axis in axes:
                index = "xy".index(axis)
                rail = kin.rails[index]
                info = rail.get_homing_info()
                span, extension, tolerance = self.calibration[axis]
                policy = AdaptiveSpan(*rail.get_range(), extension, tolerance, span)
                direction = 1 if info.positive_dir else -1
                released_position(policy, info.position_endstop, direction, -direction, span,
                                  direction * RELEASE_DISTANCE, require_working_fit=True)
                context = observation_context(printer, direction, policy.ceiling, paired=True,
                                              adaptive=policy, axis=index, native=True)
                if self.homing_current is not None and any(
                        self.homing_current > driver.get_status()["run_current"]
                        for driver in context[-1].values()):
                    raise gcmd.error("Verified homing current exceeds an XY motor's runtime current")
                plans.append((axis, index, policy))
        except (VerificationError, printer.command_error) as error:
            self.last = {"axis": axis, "result": "rejected", "reason": str(error)}
            raise gcmd.error(str(error))

        for axis, index, policy in plans:
            capability = object()
            self._active = (getcurrent(), capability, index)
            printer._kvh_command_active = True
            self.last = {"axis": axis, "result": "running"}
            report = {}
            try:
                observe_pair(printer, None, report, policy.ceiling, policy.ceiling,
                             adaptive=policy, verification=capability, publish=True,
                             axis=index, native=True, native_current=self.homing_current)
                if not report.get("reference_accepted") or not report.get("safe_to_rollback"):
                    raise gcmd.error("Verified reference was not accepted")
            except Exception as error:
                self.failed_axis = axis
                self.last = {"axis": axis, "result": "failed", "reason": str(error),
                             "commanded_span": report.get("commanded_span")}
                if not report.get("safe_to_rollback"):
                    printer.invoke_shutdown("Verified homing cleanup or position unconfirmed")
                raise gcmd.error(str(error))
            finally:
                printer._kvh_command_active = False
                self._active = None
            self.failed_axis = None
            self.last = {"axis": axis, "result": "accepted",
                         "commanded_span": report["commanded_span"],
                         "position": report["accepted_" + axis]}
            gcmd.respond_info("Verified %s at %.6f mm" % (axis.upper(), self.last["position"]))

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
        status = {"enabled": True, "state": "read_only", "axes": axes}
        if self.motion_configured:
            supported = getattr(toolhead, "supports_native_verified_homing", lambda: False)()
            state = "verifying" if self._active is not None else "configured"
            status.update(state=state if supported else "motion_unavailable", last=self.last)
            for axis, (span, extension, tolerance) in self.calibration.items():
                axes[axis].update(reference=span, extension=extension, tolerance=tolerance)
        return status

    def cmd_VERIFIED_HOMING_STATUS(self, gcmd):
        status = self.get_status(self.printer.get_reactor().monotonic())
        gcmd.respond_info(json.dumps(status, sort_keys=True))


def load_config(config):
    return VerifiedHoming(config)
