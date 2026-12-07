"""Check live capture in CANExplorer with the emulator and gateway in two other processes."""

import argparse
import asyncio
import json
import subprocess
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import can
from can_explorer.core.compare import read_recording
from can_explorer.core.session import BusSession
from can_explorer.core.sources import BusConfig, LiveSource

# Support the documented `python tests/check_canexplorer.py` invocation.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ibusbench.__main__ import interval, matches
from ibusbench.emulator import scenarios


CHANNEL = "239.255.42.99"
EXPECTED = {
    "bench": [(0x6A0, "01"), (0x6A0, "00"), (0x6A2, "01"), (0x6A2, "00"),
              (0x6A1, "00"), (0x6A1, "02"), (0x6A1, "01"), (0x6A3, "01"), (0x6A3, "02")],
    "nbt-reference": [(0x12F, "B7 5A 8A DD F4 05 30 01")],
}


def pipeline(profile: str, gateway_log: Path, delay: float, input_count: int) -> None:
    command = [sys.executable, "-m", "ibusbench"]
    with (
        gateway_log.open("w", encoding="utf-8") as output,
        subprocess.Popen(command + ["emit", "--profile", profile, "--interval", str(delay)],
                         stdout=subprocess.PIPE) as emitter,
    ):
        try:
            subprocess.run(command + ["run", "--profile", profile, "--channel", CHANNEL],
                           stdin=emitter.stdout, stdout=output, check=True,
                           timeout=15 + delay * input_count)
            if emitter.wait(timeout=5):
                raise RuntimeError("The I-Bus emulator failed")
        finally:
            if emitter.poll() is None:
                emitter.kill()


async def check(profile: str, output: Path, delay: float) -> dict:
    path = output / f"{profile}.asc"
    gateway_log = output / f"{profile}-gateway.jsonl"
    expected_inputs = [(raw.hex(" ").upper(), status) for case in scenarios(profile)
                       for raw, status in zip(case.inputs, case.statuses, strict=True)]
    session = BusSession(LiveSource(BusConfig(interface="udp_multicast", channel=CHANNEL)))
    session.start()
    try:
        session.start_recording(path)
        await asyncio.to_thread(pipeline, profile, gateway_log, delay, len(expected_inputs))
        await asyncio.sleep(0.2)  # Give the independent receiver time to drain its local queue.
        if not session.is_open:
            raise RuntimeError(f"CANExplorer session failed: {session.error}")
    finally:
        session.stop()

    with can.ASCReader(path) as capture:
        messages = list(capture)
    actual = [(message.arbitration_id, bytes(message.data)) for message in messages]
    expected = [(identifier, bytes.fromhex(data)) for identifier, data in EXPECTED[profile]]
    missing = sum((Counter(expected) - Counter(actual)).values())
    extra = sum((Counter(actual) - Counter(expected)).values())
    order_mismatches = None if missing or extra else sum(a != e for a, e in zip(actual, expected))
    invalid = sum(not matches(message, fields) for message, fields in zip(messages, actual))
    entries = [json.loads(line) for line in gateway_log.read_text(encoding="utf-8").splitlines()]
    gateway_inputs = [(entry.get("ibus"), entry["status"]) for entry in entries]
    verified = (not missing and not extra and order_mismatches == 0 and not invalid
                and gateway_inputs == expected_inputs and read_recording(path).frames == len(expected))
    print(f"{'PASS' if verified else 'FAIL'} {profile}: {len(messages)} CAN frames in CANExplorer")
    return {
        "profile": profile,
        "ibus_inputs": len(entries),
        "gateway_log_matches": gateway_inputs == expected_inputs,
        "observed_can": len(messages),
        "expected_can": len(expected),
        "missing_can": missing,
        "extra_can": extra,
        "order_mismatches": order_mismatches,
        "invalid_can_format": invalid,
        "messages": [{"id": f"0x{message.arbitration_id:03X}", "dlc": message.dlc,
                      "data": message.data.hex(" ").upper()} for message in messages],
        "passed": verified,
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--interval", type=interval, action="append", metavar="SECONDS")
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    series = args.interval is not None or args.repeats != 1
    args.output.mkdir(parents=True, exist_ok=not series)
    runs = []
    for index, delay in enumerate(args.interval or [0.04], 1):
        for repeat in range(1, args.repeats + 1):
            output = args.output
            if series:
                output = args.output / f"interval-{index:02d}-run-{repeat:02d}"
                output.mkdir()
                print(f"Delay {delay:g} s, run {repeat}")
            results = [await check(profile, output, delay) for profile in EXPECTED]
            runs.append({"interval_seconds": delay, "repeat": repeat, "directory": output.name,
                         "results": results})

    summary = {"canexplorer": version("can-explorer"), "interface": "udp_multicast"}
    summary.update({"runs": runs} if series else {
        "interval_seconds": runs[0]["interval_seconds"], "results": runs[0]["results"],
    })
    path = args.output / "canexplorer-verification.json"
    path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return int(not all(result["passed"] for run in runs for result in run["results"]))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
