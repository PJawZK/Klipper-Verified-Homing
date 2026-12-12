# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in Klipper entry point for native verified homing."""

import json
import gc
import logging
import math
import time


def travel_comparison(minimum, maximum, learned, measured):
    span = maximum - minimum
    result = {"minimum": minimum, "maximum": maximum, "working_span": span,
              "learned_reference_span": learned, "latest_measured_span": measured}
    for source, value in (("learned", learned), ("measured", measured)):
        delta = None if value is None else value - span
        result[source + "_minus_configured"] = delta
        result[source + "_minus_configured_percent"] = (
            None if delta is None or span <= 0. else delta / span * 100.)
    return result


class VerifiedHoming:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.enabled = config.getboolean("enabled", False)
        self.g28_mode = config.getchoice("g28_mode", ["stock", "unrestricted", "policy"], "stock")
        self.g28_axes = config.get("g28_axes", "xy").lower()
        if not self.g28_axes or any(axis not in "xy" for axis in self.g28_axes) or len(set(self.g28_axes)) != len(self.g28_axes):
            raise config.error("g28_axes must list X and/or Y once")
        self.release_settle = config.getfloat("release_settle", 0., minval=0.)
        self.release_overrides = {}
        self.calibration = {}
        self.axis_options = {}
        self.metadata = {}
        self.learning = {}
        self.staged = {}
        self._active = None
        self.last = None
        self.failed_axis = None
        self.latest_measured = {}
        self.save_eligible = set()
        self.section = config.get_name()
        self.homing_current = config.getfloat("homing_current", None, above=0.)
        for axis in "xy":
            self.release_overrides[axis] = config.getfloat(axis + "_release_distance", None, above=0.)
            span = config.getfloat(axis + "_reference", None, above=0.)
            extension = config.getfloat(axis + "_extension", 0., minval=0.)
            tolerance = config.getfloat(axis + "_tolerance", None, above=0.)
            metadata = config.get(axis + "_calibration", None)
            if tolerance is None and span is not None:
                raise config.error("A configured reference requires its comparison tolerance")
            if tolerance is not None:
                self.axis_options[axis] = (extension, tolerance)
            if span is not None:
                self.calibration[axis] = (span, extension, tolerance)
            if metadata is not None:
                try:
                    record = json.loads(metadata)
                    if (record.get("version") == 1 and isinstance(record.get("measurement"), dict)
                            and isinstance(record.get("working_range"), list)):
                        self.metadata[axis] = record
                except (ValueError, AttributeError):
                    # An unsupported historical record is informational.
                    pass
        if self.enabled and self.g28_mode != "stock":
            if any(axis not in self.calibration for axis in self.g28_axes):
                raise config.error("Verified G28 requires a saved reference and tolerance for each selected axis")
            self.printer.register_event_handler("klippy:connect", self._check_g28_config)
        self.motion_configured = self.enabled and bool(self.axis_options)
        if self.enabled:
            gcode = self.printer.lookup_object("gcode")
            gcode.register_command("VERIFIED_HOMING_STATUS", self.cmd_VERIFIED_HOMING_STATUS,
                                   desc="Show native homing geometry and Verified Homing availability")
            if self.motion_configured:
                self.printer.register_event_handler("klippy:notify_mcu_shutdown", self._mcu_shutdown)
                gcode.register_command("VERIFIED_HOME", self.cmd_VERIFIED_HOME,
                                       desc="Verify selected CoreXY axes in explicit order")
                gcode.register_command("VERIFIED_HOMING_LEARN", self.cmd_VERIFIED_HOMING_LEARN,
                                       desc="Measure one bidirectional calibration sample")
                gcode.register_command(
                    "VERIFIED_HOMING_REJECT_REFERENCE", self.cmd_VERIFIED_HOMING_REJECT_REFERENCE,
                    desc="Discard the current axis proposal and samples")
                gcode.register_command(
                    "VERIFIED_HOMING_STAGE_REFERENCE", self.cmd_VERIFIED_HOMING_STAGE_REFERENCE,
                    desc="Stage a verified span for native SAVE_CONFIG")

    def admits_reference(self, capability, axis):
        from greenlet import getcurrent

        return (self.motion_configured and self._active is not None
                and self._active == (getcurrent(), capability, axis))

    def _idle(self):
        sd = self.printer.lookup_object("virtual_sdcard", None)
        return (not self.printer.is_shutdown() and self._active is None
                and (sd is None or (not sd.is_active() and sd.current_file is None)))

    def admits_calibration_save(self):
        return bool(self.staged) and self.failed_axis is None and self._idle()

    def _motion_context(self, gcmd, *, require_clearance=True):
        printer = self.printer
        toolhead = printer.lookup_object("toolhead")
        gcode = printer.lookup_object("gcode")
        if (not getattr(toolhead, "supports_native_verified_homing", lambda: False)()
                or getattr(printer, "_artsy_y_observation", None) is not None):
            raise gcmd.error("Normal-host private-reference support is unavailable")
        if not self._idle() or not gcode.get_mutex().test():
            raise gcmd.error("Verified homing requires exclusive G-code dispatch and idle virtual SD")
        if require_clearance and gcmd.get_int("CLEARANCE", 0) != 1:
            raise gcmd.error("Establish physical clearance for every selected seek and release")
        kin = toolhead.get_kinematics()
        if kin.__class__.__module__ != "kinematics.corexy":
            raise gcmd.error("Verified homing supports CoreXY")
        return kin

    def _check_policy(self, gcmd, axis, kin, policy):
        from kvh_pair_engine import observation_context

        rail = kin.rails[axis]
        direction = 1 if rail.get_homing_info().positive_dir else -1
        context = observation_context(self.printer, direction, policy.ceiling, paired=True,
                                      adaptive=policy, axis=axis, native=True)
        if self.homing_current is not None and any(
                self.homing_current > driver.get_status()["run_current"]
                for driver in context[-1].values()):
            raise gcmd.error("Verified homing current exceeds an XY motor's runtime current")

        return min(motor.get_step_dist() for motor in context[-2].values())

    def _check_g28_config(self):
        toolhead = self.printer.lookup_object("toolhead")
        kin = toolhead.get_kinematics()
        if (not getattr(self.printer.lookup_object("homing"), "supports_verified_g28", False)
                or kin.__class__.__module__ != "kinematics.corexy"):
            raise self.printer.config_error("Verified G28 requires the native CoreXY G28 patch")
        if self.g28_mode == "policy" and self.printer.lookup_object(
                "verified_homing_reachability", None) is None:
            raise self.printer.config_error("Verified G28 policy is missing")
        for axis in self.g28_axes:
            self._release_parameters(axis, kin.rails["xy".index(axis)], self.printer.config_error)

    def manages_g28(self, axis):
        return self.enabled and self.g28_mode != "stock" and axis in self.g28_axes

    def handles_g28(self, rails, axes):
        if len(axes) != 1 or axes[0] not in (0, 1) or not self.manages_g28("xy"[axes[0]]):
            return False
        kin = self.printer.lookup_object("toolhead").get_kinematics()
        if rails != [kin.rails[axes[0]]]:
            raise self.printer.command_error("Verified G28 received an unsupported rail")
        return True

    def order_g28_axes(self, axes):
        if self.enabled and self.g28_mode == "policy":
            policy = self.printer.lookup_object("verified_homing_reachability")
            order = getattr(policy, "ordered_axes", None)
            if order is not None:
                return order(axes)
        return axes

    def home_g28_axis(self, gcmd, index):
        kin = self._motion_context(gcmd, require_clearance=False)
        if self.g28_mode == "policy":
            policy = self.printer.lookup_object("verified_homing_reachability")
            if not policy.allows_axis(index, gcmd):
                raise gcmd.error("Verified G28 axis clearance is unconfirmed")
        self._verify_axes(gcmd, kin, "xy"[index])
        if self.g28_mode == "policy":
            after_axis = getattr(policy, "after_axis", None)
            if after_axis is not None:
                after_axis(index, gcmd)

    def _release_parameters(self, axis, rail, error):
        info = rail.get_homing_info()
        distance = self.release_overrides[axis]
        if distance is None:
            distance = info.retract_dist
        if not math.isfinite(distance) or distance <= 0.:
            raise error("Verified %s requires positive homing_retract_dist or %s_release_distance"
                        % (axis.upper(), axis))
        toolhead = self.printer.lookup_object("toolhead")
        speeds = (info.speed, info.retract_speed, info.second_homing_speed)
        if (not math.isfinite(self.release_settle)
                or not all(math.isfinite(speed) and 0. < speed <= toolhead.max_velocity
                           for speed in speeds)):
            raise error("Verified X/Y seek and release speeds must fit max_velocity")
        if (max(speeds) > info.speed
                and not getattr(toolhead, "supports_verified_phase_speeds", False)):
            raise error("Independent verified seek and release speeds require the native speed patch")
        return distance, info.retract_speed, self.release_settle

    def cmd_VERIFIED_HOME(self, gcmd):
        kin = self._motion_context(gcmd)
        self._verify_axes(gcmd, kin, gcmd.get("AXES").lower())

    def _verify_axes(self, gcmd, kin, axes):
        printer = self.printer
        if (not axes or len(set(axes)) != len(axes)
                or any(axis not in self.calibration for axis in axes)):
            raise gcmd.error("AXES must list each calibrated axis once, in the intended order")
        if self.failed_axis is not None and axes[0] != self.failed_axis:
            raise gcmd.error("Retry the failed axis before verifying another axis")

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
                step = self._check_policy(gcmd, index, kin, policy)
                distance, _, _ = self._release_parameters(axis, rail, gcmd.error)
                released_position(policy, info.position_endstop, direction, -direction, span,
                                  direction * distance, require_working_fit=True,
                                  step_distance=step)
                plans.append((axis, index, policy))
        except (VerificationError, printer.command_error) as error:
            self.last = {"axis": axis, "result": "rejected", "reason": str(error)}
            raise gcmd.error(str(error))

        for axis, index, policy in plans:
            self._report_compatibility(gcmd, axis, self._compatibility(axis, kin.rails[index]))
            report = self._run_pair(gcmd, axis, index, policy, learning=False)
            self.failed_axis = None
            self.save_eligible.add(axis)
            self.last = {"axis": axis, "result": "accepted",
                         "commanded_span": report["commanded_span"],
                         "position": report["accepted_" + axis]}
            gcmd.respond_info("Verified %s at %.6f mm" % (axis.upper(), self.last["position"]))
            minimum, maximum = kin.rails[index].get_range()
            self._report_travel(gcmd, axis, travel_comparison(
                minimum, maximum, policy.learned, self.latest_measured.get(axis)))

    def _mcu_shutdown(self, message, details):
        if self._active is not None and message == "MCU shutdown" and details.get("reason"):
            self._shutdown_reason = "MCU '%s' shutdown: %s" % (
                details.get("mcu", "unknown"), details["reason"])

    def _failure(self, axis, report, error):
        legs = report.get("legs", [])
        leg = legs[-1] if legs else {}
        stage = report.get("stage", "admission")
        if stage in ("first", "second"):
            stage += " " + leg.get("phase", "preparation")
        errors = list(leg.get("errors", []))
        chain = []
        while error is not None and error not in chain:
            chain.append(error)
            error = error.__cause__ or error.__context__
        causes = [str(exc) or type(exc).__name__ for exc in reversed(chain)]
        if self._shutdown_reason:
            primary = self._shutdown_reason
        elif errors and errors[0][0] not in ("cleanup", "endstop cancellation"):
            primary = errors[0][1]
            stage = report["stage"] + " " + errors[0][0]
        else:
            primary = causes[0]
        secondary = []
        for phase, reason in errors + [("exception", reason) for reason in causes]:
            if reason != primary and reason not in secondary:
                secondary.append(reason)
        restores = [row for key in ("uart", "homing_uart") for row in leg.get(key, [])
                    if row[-3] == "restore"]
        bad = [row[-2] for row in restores if row[-1] == "unconfirmed"]
        restoration = ("unconfirmed: " + ", ".join(bad) if bad else
                       "confirmed" if restores and leg.get("leg_confirmed") else
                       "no writes" if not leg.get("uart") and not leg.get("homing_uart")
                       else "unconfirmed")
        return dict(axis=axis, result="failed", phase=stage, reason=primary, secondary=secondary,
                    driver_restoration=restoration, reference_valid=False,
                    shutdown=self.printer.is_shutdown(), commanded_span=report.get("commanded_span"),
                    generation2=report.get("generation2"))

    def _run_pair(self, gcmd, axis, index, policy, *, learning):
        from greenlet import getcurrent
        from kvh_pair_engine import observe_pair

        printer = self.printer
        rail = printer.lookup_object("toolhead").get_kinematics().rails[index]
        release = self._release_parameters(axis, rail, gcmd.error)
        capability = object()
        self._active = (getcurrent(), capability, index)
        printer._kvh_command_active = True
        self.last = {"axis": axis, "result": "learning" if learning else "running"}
        report = {}
        self.save_eligible.discard(axis)
        self._shutdown_reason = None

        def record_gc(phase, info):
            if info["generation"] == 2:
                if phase == "start":
                    report["generation2"] = {"start": time.monotonic()}
                elif "generation2" in report:
                    report["generation2"]["end"] = time.monotonic()

        gc.callbacks.append(record_gc)
        try:
            observe_pair(printer, None, report, policy.ceiling, policy.ceiling,
                         adaptive=policy, verification=capability, publish=not learning,
                         axis=index, native=True, native_current=self.homing_current,
                         learning=learning, native_release=release)
            if learning:
                if not self._valid_pair(report) or report.get("reference_accepted"):
                    raise gcmd.error("Learning requires a complete pair and confirmed release")
            elif not report.get("reference_accepted") or not report.get("safe_to_rollback"):
                raise gcmd.error("Verified reference was not accepted")
        except Exception as error:
            self.failed_axis = axis
            if not report.get("safe_to_rollback"):
                printer.invoke_shutdown("Verified homing cleanup or position unconfirmed")
            self.last = failure = self._failure(axis, report, error)
            logging.exception("Verified homing failure %s", failure)
            message = "Verified %s failed during %s. Primary: %s" % (
                axis.upper(), failure["phase"], failure["reason"])
            if failure["secondary"]:
                message += "\nSecondary: " + " | ".join(failure["secondary"])
            message += "\nDriver restoration: %s. Reference invalid. Shutdown: %s" % (
                failure["driver_restoration"], failure["shutdown"])
            raise gcmd.error(message) from error
        finally:
            gc.callbacks.remove(record_gc)
            if self._valid_pair(report):
                self.latest_measured[axis] = report["commanded_span"]
            printer._kvh_command_active = False
            self._active = None
        return report

    @staticmethod
    def _valid_pair(report):
        return (report.get("outcome") == "pair_observed" and report.get("safe_to_rollback")
                and report.get("limit_coincident") is False and bool(report.get("final_release"))
                and "commanded_span" in report)

    def _conditions(self, axis, rail):
        release = self._release_parameters(axis, rail, self.printer.command_error)

        toolhead = self.printer.lookup_object("toolhead")
        info = rail.get_homing_info()
        motors = {}
        for stepper in rail.get_endstops()[0][0].get_steppers():
            name = stepper.get_name()
            driver = self.printer.lookup_object("tmc2209 " + name)
            status = driver.get_status()
            motors[name] = {"step_distance": stepper.get_step_dist(),
                            "direction": list(stepper.get_dir_inverted()),
                            "sgthrs": driver.fields.get_field("sgthrs"),
                            "run_current": (status["run_current"] if self.homing_current is None
                                            else self.homing_current),
                            "hold_current": status["hold_current"],
                            "sense_resistor": driver.get_status.__self__.current_helper.sense_resistor}
        record = {"version": 1, "working_range": [*rail.get_range(), info.position_endstop],
                "measurement": {"axis": axis, "endstop_pin": self.printer.lookup_object("configfile").get_status(
                                    self.printer.get_reactor().monotonic())["settings"][
                                        "stepper_" + axis]["endstop_pin"],
                                "positive_dir": info.positive_dir, "speed": info.speed,
                                "accel": toolhead.max_accel, "motors": motors,
                                "release": list(release)}}
        # Legacy metadata implies both seeks used the first speed.
        if info.second_homing_speed != info.speed:
            record["measurement"]["second_speed"] = info.second_homing_speed
        return record

    def cmd_VERIFIED_HOMING_LEARN(self, gcmd):
        from statistics import mean, median
        from verified_homing import AdaptiveSpan, VerificationError

        kin = self._motion_context(gcmd)
        axis = gcmd.get("AXIS").lower()
        if axis not in self.axis_options:
            raise gcmd.error("AXIS must have a configured comparison tolerance")
        if axis in self.staged:
            raise gcmd.error("Save or reload the staged reference before learning again")
        if self.failed_axis is not None and axis != self.failed_axis:
            raise gcmd.error("Retry the failed axis before learning another axis")
        index = "xy".index(axis)
        rail = kin.rails[index]
        policy = AdaptiveSpan(*rail.get_range(), *self.axis_options[axis])
        self._check_policy(gcmd, index, kin, policy)
        conditions = self._conditions(axis, rail)
        previous = self.learning.get(axis)
        if previous is not None and previous["conditions"] != conditions:
            raise gcmd.error("Calibration conditions changed. Reject the samples before repeating")
        spans = [] if previous is None else list(previous["spans"])
        record = {"conditions": conditions, "spans": spans, "state": "measuring",
                  "proposed_reference": None}
        self.learning[axis] = record
        try:
            report = self._run_pair(gcmd, axis, index, policy, learning=True)
        except self.printer.command_error as error:
            record.update(state="sample_failed", reason=str(error))
            raise
        self.failed_axis = None
        spans.append(report["commanded_span"])
        record.update(minimum=min(spans), maximum=max(spans), mean=mean(spans),
                      median=median(spans), variation=max(spans) - min(spans),
                      state="collecting")
        if len(spans) >= 2:
            try:
                proposed = policy.propose(spans)
            except VerificationError as error:
                record.update(state="review_failed", reason=str(error))
            else:
                record.update(state="proposed", proposed_reference=proposed.learned)
        gcmd.respond_info(f"{axis.upper()} calibration: " + json.dumps(
            {key: value for key, value in record.items() if key != "conditions"}, sort_keys=True))

    def cmd_VERIFIED_HOMING_REJECT_REFERENCE(self, gcmd):
        axis = gcmd.get("AXIS").lower()
        if not self._idle() or axis not in self.learning or axis in self.staged:
            raise gcmd.error("No idle and unstaged calibration samples to reject for this axis")
        del self.learning[axis]
        gcmd.respond_info(f"Discarded {axis.upper()} calibration samples")

    def cmd_VERIFIED_HOMING_STAGE_REFERENCE(self, gcmd):
        axis = gcmd.get("AXIS").lower()
        if not self._idle() or self.failed_axis is not None:
            raise gcmd.error("Reference staging requires an idle host without a verification failure")
        toolhead = self.printer.lookup_object("toolhead")
        kin = toolhead.get_kinematics()
        if axis not in self.axis_options or kin.__class__.__module__ != "kinematics.corexy":
            raise gcmd.error("Reference staging requires a configured CoreXY axis")
        record = self.learning.get(axis)
        rail = kin.rails["xy".index(axis)]
        if record is not None:
            if record["state"] != "proposed":
                raise gcmd.error("Reference staging requires an accepted-repeatability proposal")
            conditions = self._conditions(axis, rail)
            if conditions != record["conditions"]:
                raise gcmd.error("Calibration conditions changed before staging")
            span = record["proposed_reference"]
            conditions["repeatability"] = {
                name: record[name] for name in
                ("spans", "minimum", "maximum", "mean", "median", "variation")}
            record["state"] = "staged"
        elif axis in self.save_eligible:
            span = self.latest_measured[axis]
            conditions = self._conditions(axis, rail)
        else:
            raise gcmd.error("Reference staging requires a successful verification or calibration of the selected axis")
        configfile = self.printer.lookup_object("configfile")
        configfile.set(self.section, axis + "_reference", span)
        configfile.set(self.section, axis + "_calibration", json.dumps(conditions, sort_keys=True))
        self.staged[axis] = span
        gcmd.respond_info("Staged %s reference %.6f mm. Run SAVE_CONFIG to write and restart."
                          % (axis.upper(), span))

    def _compatibility(self, axis, rail):
        record = self.metadata.get(axis)
        if record is None:
            return {"state": "unknown"}
        try:
            current = self._conditions(axis, rail)
        except (self.printer.command_error, LookupError, AttributeError, ImportError):
            return {"state": "unavailable"}
        measurement_changed = current["measurement"] != record["measurement"]
        range_changed = current["working_range"] != record["working_range"]
        return {"state": "changed" if measurement_changed or range_changed else "compatible",
                "measurement_changed": measurement_changed, "working_range_changed": range_changed}

    @staticmethod
    def _report_travel(gcmd, axis, comparison):
        differences = []
        for source in ("learned", "measured"):
            delta = comparison[source + "_minus_configured"]
            if delta:
                percent = comparison[source + "_minus_configured_percent"]
                change = f"{source} {delta:+.6g} mm"
                if percent is not None:
                    change += f" ({percent:+.4g}%)"
                differences.append(change)
        if differences:
            gcmd.respond_info(f"{axis.upper()} travel vs configured "
                              f"{comparison['working_span']:g} mm: " + ", ".join(differences))

    def get_status(self, eventtime):
        if not self.enabled:
            return {"enabled": False, "state": "disabled", "axes": {}}
        toolhead = self.printer.lookup_object("toolhead", None)
        if toolhead is None or self.printer.get_state_message()[1] != "ready":
            return {"enabled": True, "state": "host_unavailable", "axes": {}, "last": self.last}
        kin = toolhead.get_kinematics()
        if kin.__class__.__module__ != "kinematics.corexy":
            return {"enabled": True, "state": "unsupported_kinematics", "axes": {}}
        axes = {}
        for axis, rail in zip("xy", kin.rails):
            minimum, maximum = rail.get_range()
            home = rail.get_homing_info()
            axes[axis] = {
                **travel_comparison(minimum, maximum, self.calibration.get(axis, (None,))[0],
                                    self.latest_measured.get(axis)),
                "direction": "positive" if home.positive_dir else "negative",
                "endstop": home.position_endstop,
                "homing_speed": home.speed,
            }
        status = {"enabled": True, "state": "read_only", "axes": axes}
        if self.motion_configured:
            supported = getattr(toolhead, "supports_native_verified_homing", lambda: False)()
            state = "verifying" if self._active is not None else "configured"
            status.update(state=state if supported else "motion_unavailable", last=self.last,
                          g28_mode=self.g28_mode, g28_axes=self.g28_axes)
            for axis, (extension, tolerance) in self.axis_options.items():
                record = self.learning.get(axis)
                if record is not None:
                    record = {**record, "spans": list(record["spans"])}
                axes[axis].update(
                    reference=self.calibration.get(axis, (None,))[0],
                    extension=extension, tolerance=tolerance,
                    calibration=record, staged_reference=self.staged.get(axis),
                    saved_repeatability=self.metadata.get(axis, {}).get("repeatability"),
                    calibration_compatibility=self._compatibility(axis, kin.rails["xy".index(axis)]))
        return status

    def cmd_VERIFIED_HOMING_STATUS(self, gcmd):
        status = self.get_status(self.printer.get_reactor().monotonic())
        gcmd.respond_info(json.dumps(status, sort_keys=True))
        for axis, comparison in status["axes"].items():
            self._report_travel(gcmd, axis, comparison)
            self._report_compatibility(gcmd, axis, comparison.get("calibration_compatibility", {}))

    @staticmethod
    def _report_compatibility(gcmd, axis, compatibility):
        if compatibility.get("state") == "changed":
            changes = [label for key, label in (("measurement_changed", "measurement settings"),
                       ("working_range_changed", "configured working range")) if compatibility[key]]
            gcmd.respond_info(f"{axis.upper()} calibration differs in " + " and ".join(changes))


def load_config(config):
    return VerifiedHoming(config)
