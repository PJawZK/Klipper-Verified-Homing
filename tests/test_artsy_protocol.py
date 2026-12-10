import json
import unittest
import zlib

from scripts.artsy_protocol import COMMON_COMMANDS, COMMON_RESPONSES, ROLES, check_dictionary


def dictionary(roles):
    commands = list(COMMON_COMMANDS)
    responses = list(COMMON_RESPONSES)
    for role in roles:
        request, response = ROLES[role]
        commands.extend(request)
        responses.extend(response)
    return {
        "commands": {entry.split("|")[-1]: index for index, entry in enumerate(commands)},
        "responses": {entry.split("|")[-1]: index for index, entry in enumerate(responses)},
        "config": {"CLOCK_FREQ": 50000000},
    }


class ArtsyProtocolTests(unittest.TestCase):
    def test_compressed_identify_dictionary(self):
        roles = ["endstop", "stepper", "sync", "uart"]
        raw = zlib.compress(json.dumps(dictionary(roles)).encode())
        self.assertTrue(check_dictionary(raw, roles)["matches_required_formats"])

    def test_wire_type_and_direction_are_checked(self):
        data = dictionary(["sync"])
        data["commands"]["trsync_state oid=%c can_trigger=%c trigger_reason=%c clock=%u"] = 100
        data["responses"].pop("trsync_state oid=%c can_trigger=%c trigger_reason=%c clock=%u")
        data["responses"]["trsync_state oid=%c can_trigger=%u trigger_reason=%c clock=%u"] = 101
        report = check_dictionary(json.dumps(data).encode(), ["sync"])
        self.assertFalse(report["matches_required_formats"])
        self.assertEqual(len(report["missing_or_incompatible"]["responses"]), 1)

    def test_missing_role_does_not_pass_for_a_participating_mcu(self):
        raw = json.dumps(dictionary([])).encode()
        self.assertTrue(check_dictionary(raw, [])["matches_required_formats"])
        self.assertFalse(check_dictionary(raw, ["uart"])["matches_required_formats"])

    def test_missing_clock_and_incomplete_dictionary_fail(self):
        data = dictionary([])
        del data["config"]["CLOCK_FREQ"]
        self.assertFalse(check_dictionary(json.dumps(data).encode(), [])["matches_required_formats"])
        del data["responses"]
        with self.assertRaisesRegex(ValueError, "no responses map"):
            check_dictionary(json.dumps(data).encode(), [])
