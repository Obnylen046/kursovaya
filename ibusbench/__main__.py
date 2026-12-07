import argparse
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

import can

from .emulator import Scenario, scenarios
from .gateway import MULTICAST_CHANNEL, PROFILES, frame_info, load_rules, open_bus, transmit


def interval(value: str) -> float:
    seconds = float(value)
    if not 0 <= seconds <= 60:
        raise argparse.ArgumentTypeError("Interval must be between 0 and 60 seconds")
    return seconds


def selected_scenarios(profile: str, names: list[str] | None) -> tuple[Scenario, ...]:
    cases = scenarios(profile)
    if not names:
        return cases
    by_name = {case.name: case for case in cases}
    try:
        return tuple(by_name[name] for name in names)
    except KeyError as error:
        raise ValueError(f"Unknown scenario {error.args[0]!r} for profile {profile}") from error


def emit(args: argparse.Namespace) -> int:
    for case in selected_scenarios(args.profile, args.scenario):
        for raw in case.inputs:
            print(raw.hex(" ").upper(), flush=True)
            if args.interval:
                time.sleep(args.interval)
    return 0


def run(args: argparse.Namespace) -> int:
    rules = load_rules(args.profile)
    with open_bus("udp_multicast", args.channel or MULTICAST_CHANNEL) as sender:
        for line_number, line in enumerate(sys.stdin, 1):
            if not line.strip():
                continue
            try:
                raw = bytes.fromhex(line)
            except ValueError:
                result = {"status": "invalid_hex"}
            else:
                result = transmit(raw, rules, sender)
            print(json.dumps({"line": line_number, **result}), flush=True)
    return 0


def matches(message: can.Message, expected: tuple[int, bytes]) -> bool:
    identifier, payload = expected
    return (
        message.arbitration_id == identifier
        and bytes(message.data) == payload
        and message.dlc == len(payload)
        and not (message.is_extended_id or message.is_fd or message.is_remote_frame or message.is_error_frame)
    )


def receive_available(receiver: can.BusABC, expected_count: int, multicast: bool) -> list[can.Message]:
    messages = []
    for _ in range(expected_count):
        message = receiver.recv(timeout=1 if multicast else 0)
        if message is None:
            return messages
        messages.append(message)
    # Capture one unexpected frame as evidence, including for a negative scenario.
    extra = receiver.recv(timeout=0.05 if multicast else 0)
    if extra is not None:
        messages.append(extra)
        # Clear any rest of this burst before starting the next scenario.
        for _ in range(63):
            extra = receiver.recv(timeout=0)
            if extra is None:
                break
            messages.append(extra)
    return messages


def verify(args: argparse.Namespace) -> int:
    cases = selected_scenarios(args.profile, args.scenario)
    multicast = args.interface == "udp_multicast"
    channel = args.channel or (MULTICAST_CHANNEL if multicast else f"ibusbench-{uuid4()}")
    args.out.mkdir(parents=True, exist_ok=True)
    rules = load_rules(args.profile)
    results = []
    with (
        open_bus(args.interface, channel) as receiver,
        open_bus(args.interface, channel) as sender,
        can.ASCWriter(args.out / "can.asc") as capture,
        (args.out / "gateway.jsonl").open("w", encoding="utf-8") as gateway_log,
    ):
        for case in cases:
            statuses = []
            for raw in case.inputs:
                event = transmit(raw, rules, sender)
                statuses.append(event["status"])
                gateway_log.write(json.dumps({"scenario": case.name, **event}) + "\n")
            observed = receive_available(receiver, len(case.expected), multicast)
            for message in observed:
                capture.on_message_received(message)
            passed = (
                tuple(statuses) == case.statuses
                and len(observed) == len(case.expected)
                and all(matches(message, expected) for message, expected in zip(observed, case.expected))
            )
            results.append({
                "scenario": case.name,
                "passed": passed,
                "input_count": len(case.inputs),
                "expected_statuses": case.statuses,
                "statuses": statuses,
                "expected": [{"id": f"0x{identifier:03X}", "dlc": len(data), "data": data.hex(" ").upper()}
                             for identifier, data in case.expected],
                "observed": [frame_info(message) for message in observed],
            })
            print(f"{'PASS' if passed else 'FAIL'} {case.name} ({len(observed)} CAN)")

    summary = {
        "profile": args.profile,
        "interface": args.interface,
        "passed": sum(case["passed"] for case in results),
        "scenarios": len(results),
        "ibus_inputs": sum(case["input_count"] for case in results),
        "expected_can": sum(len(case["expected"]) for case in results),
        "observed_can": sum(len(case["observed"]) for case in results),
        "results": results,
    }
    (args.out / "verification.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{summary['passed']}/{summary['scenarios']} scenarios passed. Logs: {args.out}")
    return int(summary["passed"] != summary["scenarios"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtual I-Bus to CAN test bench")
    commands = parser.add_subparsers(dest="command", required=True)
    emitter = commands.add_parser("emit", help="emit I-Bus packets as hexadecimal lines")
    emitter.add_argument("--scenario", action="append", help="select a scenario; repeat for more than one")
    emitter.add_argument("--interval", type=interval, default=0.0, metavar="SECONDS")
    gateway = commands.add_parser("run", help="read I-Bus from stdin and publish CAN via UDP multicast")
    gateway.add_argument("--channel", help="IPv4 multicast group")
    verification = commands.add_parser("verify", help="run scenarios and record independent CAN reception")
    verification.add_argument("--interface", choices=("virtual", "udp_multicast"), default="virtual")
    verification.add_argument("--channel")
    verification.add_argument("--out", type=Path, default=Path("results"))
    verification.add_argument("--scenario", action="append", help="select a scenario; repeat for more than one")
    for command in (emitter, gateway, verification):
        command.add_argument("--profile", choices=PROFILES, default="bench")
    args = parser.parse_args()

    handler = {"emit": emit, "run": run, "verify": verify}[args.command]
    try:
        return handler(args)
    except (ValueError, OSError, can.CanError) as error:
        parser.exit(2, f"Error: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
