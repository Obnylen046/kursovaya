import json
from dataclasses import dataclass
from pathlib import Path

import can

from .ibus import InvalidChecksum, InvalidLength, Packet, decode


PROFILES = ("bench", "nbt-reference")
MULTICAST_CHANNEL = "239.255.42.99"


@dataclass(frozen=True)
class Rule:
    event: str
    identifier: int
    payload: bytes


def load_rules(profile: str) -> dict[Packet, Rule]:
    rows = json.loads(Path(__file__).with_name("mapping.json").read_text(encoding="utf-8"))
    rules = {}
    for row in rows:
        if row["profile"] != profile:
            continue
        packet = decode(bytes.fromhex(row["ibus"]))
        identifier = int(row["id"], 16)
        payload = bytes.fromhex(row["data"])
        if not 0 <= identifier <= 0x7FF or not 0 <= row["dlc"] == len(payload) <= 8:
            raise ValueError(f"Invalid Classical CAN mapping for {row['event']}")
        if packet in rules:
            raise ValueError(f"Duplicate I-Bus mapping for {row['event']}")
        rules[packet] = Rule(row["event"], identifier, payload)
    if not rules:
        raise ValueError(f"No mapping rules for {profile}")
    return rules


def open_bus(interface: str, channel: str) -> can.BusABC:
    if interface == "udp_multicast":
        return can.Bus(interface=interface, channel=channel, fd=False, hop_limit=0, ignore_config=True)
    return can.Bus(interface=interface, channel=channel, ignore_config=True)


def frame_info(message: can.Message) -> dict:
    return {
        "id": f"0x{message.arbitration_id:03X}",
        "dlc": message.dlc,
        "data": message.data.hex(" ").upper(),
        "extended": message.is_extended_id,
        "remote": message.is_remote_frame,
        "fd": message.is_fd,
        "error": message.is_error_frame,
    }


def transmit(raw: bytes, rules: dict[Packet, Rule], bus: can.BusABC) -> dict:
    result = {"ibus": raw.hex(" ").upper()}
    try:
        packet = decode(raw)
    except InvalidLength:
        return {**result, "status": "invalid_length"}
    except InvalidChecksum:
        return {**result, "status": "invalid_checksum"}

    rule = rules.get(packet)
    if rule is None:
        return {**result, "status": "unsupported"}

    message = can.Message(
        arbitration_id=rule.identifier, data=rule.payload, is_extended_id=False, check=True
    )
    bus.send(message, timeout=1)
    return {**result, "status": "sent", "event": rule.event, "can": frame_info(message)}
