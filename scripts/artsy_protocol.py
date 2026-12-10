#!/usr/bin/env python3
"""Compare a saved legacy MCU identify dictionary without opening a transport."""

import argparse
import hashlib
import json
from pathlib import Path
import zlib


COMMON_COMMANDS = (
    "identify offset=%u count=%c", "get_clock", "get_uptime", "get_config",
    "allocate_oids count=%c", "finalize_config crc=%u", "emergency_stop",
)
COMMON_RESPONSES = (
    "identify_response offset=%u data=%.*s", "clock clock=%u",
    "uptime high=%u clock=%u", "config is_config=%c crc=%u is_shutdown=%c move_count=%hu",
    "shutdown clock=%u static_string_id=%hu", "is_shutdown static_string_id=%hu",
    "starting", "stats count=%u sum=%u sumsq=%u",
)
ROLES = {
    "sync": ((
        "config_trsync oid=%c",
        "trsync_start oid=%c report_clock=%u report_ticks=%u expire_reason=%c",
        "trsync_set_timeout oid=%c clock=%u", "trsync_trigger oid=%c reason=%c",
    ), ("trsync_state oid=%c can_trigger=%c trigger_reason=%c clock=%u",)),
    "endstop": ((
        "config_endstop oid=%c pin=%c pull_up=%c|config_endstop oid=%c pin=%u pull_up=%c",
        "endstop_home oid=%c clock=%u sample_ticks=%u sample_count=%c rest_ticks=%u pin_value=%c trsync_oid=%c trigger_reason=%c",
        "endstop_query_state oid=%c",
    ), ("endstop_state oid=%c homing=%c next_clock=%u pin_value=%c",)),
    "stepper": ((
        "config_stepper oid=%c step_pin=%c dir_pin=%c invert_step=%c step_pulse_ticks=%u|config_stepper oid=%c step_pin=%u dir_pin=%u invert_step=%c step_pulse_ticks=%u",
        "queue_step oid=%c interval=%u count=%hu add=%hi", "set_next_step_dir oid=%c dir=%c",
        "reset_step_clock oid=%c clock=%u", "stepper_stop_on_trigger oid=%c trsync_oid=%c",
        "stepper_get_position oid=%c",
    ), ("stepper_position oid=%c pos=%i",)),
    "enable": ((
        "config_digital_out oid=%c pin=%u value=%c default_value=%c max_duration=%u|config_digital_out oid=%c pin=%c value=%c default_value=%c max_duration=%u",
        "update_digital_out oid=%c value=%c", "queue_digital_out oid=%c clock=%u on_ticks=%u",
    ), ()),
    "uart": ((
        "config_tmcuart oid=%c rx_pin=%u pull_up=%c tx_pin=%u bit_time=%u|config_tmcuart oid=%c rx_pin=%c pull_up=%c tx_pin=%c bit_time=%u",
        "tmcuart_send oid=%c write=%*s read=%c",
    ), ("tmcuart_response oid=%c read=%*s",)),
}


def check_dictionary(raw, roles):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        data = json.loads(zlib.decompress(raw))
    commands = list(COMMON_COMMANDS)
    responses = list(COMMON_RESPONSES)
    for role in roles:
        request, response = ROLES[role]
        commands.extend(request)
        responses.extend(response)
    missing = {}
    for direction, required in (("commands", commands), ("responses", responses)):
        entries = data.get(direction)
        if not isinstance(entries, dict):
            raise ValueError(f"Dictionary has no {direction} map")
        missing[direction] = [entry for entry in required
                              if not any(item in entries for item in entry.split("|"))]
    try:
        clock_ok = int(data.get("config", {}).get("CLOCK_FREQ", 0)) > 0
    except (TypeError, ValueError):
        clock_ok = False
    return {
        "artifact_sha256": hashlib.sha256(raw).hexdigest(),
        "roles": list(roles),
        "clock_frequency_present": clock_ok,
        "missing_or_incompatible": missing,
        "matches_required_formats": clock_ok and not any(missing.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dictionary", type=Path)
    parser.add_argument("--role", action="append", choices=ROLES, default=[])
    args = parser.parse_args()
    try:
        result = check_dictionary(args.dictionary.read_bytes(), args.role)
    except (OSError, ValueError, zlib.error, AttributeError) as error:
        parser.exit(2, f"Could not read an identify dictionary: {error}\n")
    print(json.dumps(result, indent=2))
    return 0 if result["matches_required_formats"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
