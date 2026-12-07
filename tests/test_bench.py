import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import can

from ibusbench.ibus import InvalidChecksum, InvalidLength, Packet, decode, encode


class ProtocolTests(unittest.TestCase):
    def test_known_volume_frame(self):
        raw = bytes.fromhex("50 04 68 32 11 1F")
        self.assertEqual(encode(0x50, 0x68, b"\x32\x11"), raw)
        self.assertEqual(decode(raw), Packet(0x50, 0x68, b"\x32\x11"))

    def test_empty_and_maximum_bodies(self):
        for body in (b"", bytes(range(253))):
            with self.subTest(size=len(body)):
                raw = encode(0x80, 0xBF, body)
                self.assertEqual(raw[1], len(body) + 2)
                self.assertEqual(decode(raw), Packet(0x80, 0xBF, body))
        with self.assertRaises(InvalidLength):
            encode(0x80, 0xBF, bytes(254))

    def test_invalid_frames(self):
        with self.assertRaises(InvalidLength):
            decode(bytes.fromhex("50 04 68 32 11"))
        with self.assertRaises(InvalidChecksum):
            decode(bytes.fromhex("50 04 68 32 11 1E"))


class BenchTests(unittest.TestCase):
    def test_scenario_emitter(self):
        run = subprocess.run(
            [sys.executable, "-m", "ibusbench", "emit", "--scenario", "next_track"],
            check=True, text=True, capture_output=True,
        )
        self.assertEqual(run.stdout.splitlines(), ["50 04 68 3B 01 06", "50 04 68 3B 11 16", "50 04 68 3B 21 26"])

    def test_virtual_can_logs(self):
        profiles = {
            "bench": (13, 21, [(0x6A0, "01"), (0x6A0, "00"), (0x6A2, "01"), (0x6A2, "00"),
                              (0x6A1, "00"), (0x6A1, "02"), (0x6A1, "01"), (0x6A3, "01"), (0x6A3, "02")]),
            "nbt-reference": (2, 2, [(0x12F, "b75a8addf4053001")]),
        }
        for profile, (scenarios, inputs, expected_frames) in profiles.items():
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as output:
                subprocess.run(
                    [sys.executable, "-m", "ibusbench", "verify", "--profile", profile, "--out", output],
                    check=True, capture_output=True,
                )
                directory = Path(output)
                summary = json.loads((directory / "verification.json").read_text())
                self.assertEqual((summary["passed"], summary["scenarios"], summary["ibus_inputs"]),
                                 (scenarios, scenarios, inputs))
                self.assertEqual((summary["expected_can"], summary["observed_can"]),
                                 (len(expected_frames), len(expected_frames)))
                with can.ASCReader(directory / "can.asc") as capture:
                    observed = [(frame.arbitration_id, frame.data.hex()) for frame in capture]
                self.assertEqual(observed, expected_frames)

    def test_panel_demo(self):
        command = [sys.executable, "-m", "ibusbench"]
        selected = ["--scenario", "menu", "--scenario", "bad_xor", "--scenario", "confirm"]
        emitted = subprocess.run(command + ["emit"] + selected, check=True, text=True, capture_output=True)
        self.assertEqual(emitted.stdout.splitlines(), [
            "F0 04 FF 48 34 77", "F0 04 FF 48 74 37", "F0 04 FF 48 B4 F7", "F0 04 FF 48 34 76",
            "F0 04 3B 48 05 82", "F0 04 3B 48 45 C2", "F0 04 3B 48 85 02",
        ])
        with tempfile.TemporaryDirectory() as output:
            subprocess.run(command + ["verify", "--out", output] + selected, check=True, capture_output=True)
            summary = json.loads((Path(output) / "verification.json").read_text())
            self.assertEqual((summary["passed"], summary["ibus_inputs"], summary["observed_can"]), (3, 7, 2))
            self.assertEqual([item["statuses"] for item in summary["results"]], [
                ["sent", "unsupported", "unsupported"], ["invalid_checksum"], ["sent", "unsupported", "unsupported"],
            ])


if __name__ == "__main__":
    unittest.main()
