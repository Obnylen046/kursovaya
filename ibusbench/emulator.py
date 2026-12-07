from dataclasses import dataclass

from .ibus import encode


@dataclass(frozen=True)
class Scenario:
    name: str
    inputs: tuple[bytes, ...]
    statuses: tuple[str, ...]
    expected: tuple[tuple[int, bytes], ...]


def radio(command: int, value: int, destination: int = 0x68) -> bytes:
    return encode(0x50, destination, bytes((command, value)))


def ignition(value: int) -> bytes:
    return encode(0x80, 0xBF, bytes((0x11, value)))


def panel_button(name: str, destination: int, value: int, data: bytes) -> Scenario:
    frames = tuple(encode(0xF0, destination, bytes((0x48, value | phase))) for phase in (0, 0x40, 0x80))
    return Scenario(name, frames, ("sent", "unsupported", "unsupported"), ((0x6A3, data),))


def single(name: str, raw: bytes, identifier: int, data: bytes) -> Scenario:
    return Scenario(name, (raw,), ("sent",), ((identifier, data),))


def rejected(name: str, raw: bytes, status: str) -> Scenario:
    return Scenario(name, (raw,), (status,), ())


def track(name: str, button: int, data: bytes) -> Scenario:
    frames = tuple(radio(0x3B, button | phase) for phase in (0, 0x10, 0x20))
    return Scenario(name, frames, ("sent", "unsupported", "unsupported"), ((0x6A2, data),))


def scenarios(profile: str) -> tuple[Scenario, ...]:
    if profile == "nbt-reference":
        return (
            single("nbt_wake_sample", ignition(0x03), 0x12F, bytes.fromhex("B7 5A 8A DD F4 05 30 01")),
            rejected("accessory_without_reference", ignition(0x01), "unsupported"),
        )

    volume_up = radio(0x32, 0x11)
    menu = panel_button("menu", 0xFF, 0x34, b"\x01")
    menu_press = menu.inputs[0]
    bad_xor = menu_press[:-1] + bytes((menu_press[-1] ^ 1,))
    return (
        single("volume_up", volume_up, 0x6A0, b"\x01"),
        single("volume_down", radio(0x32, 0x10), 0x6A0, b"\x00"),
        track("next_track", 0x01, b"\x01"),
        track("previous_track", 0x08, b"\x00"),
        single("power_off", ignition(0x00), 0x6A1, b"\x00"),
        single("accessory", ignition(0x01), 0x6A1, b"\x02"),
        single("ignition_on", ignition(0x03), 0x6A1, b"\x01"),
        menu,
        panel_button("confirm", 0x3B, 0x05, b"\x02"),
        rejected("bad_xor", bad_xor, "invalid_checksum"),
        rejected("truncated_frame", volume_up[:-1], "invalid_length"),
        rejected("unknown_command", radio(0x33, 0x11), "unsupported"),
        rejected("wrong_destination", radio(0x32, 0x11, 0xC8), "unsupported"),
    )
