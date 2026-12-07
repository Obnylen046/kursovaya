from dataclasses import dataclass
from functools import reduce
from operator import xor


class InvalidLength(ValueError):
    """The advertised length disagrees with the decoded packet."""


class InvalidChecksum(ValueError):
    """The packet XOR is not zero."""


@dataclass(frozen=True)
class Packet:
    source: int
    destination: int
    body: bytes


def checksum(data: bytes) -> int:
    return reduce(xor, data, 0)


def encode(source: int, destination: int, body: bytes) -> bytes:
    length = len(body) + 2  # Destination, body and checksum.
    if length > 255:
        raise InvalidLength("I-Bus length must fit in one byte")
    data = bytes((source, length, destination)) + body
    return data + bytes((checksum(data),))


def decode(raw: bytes) -> Packet:
    if len(raw) < 4 or raw[1] != len(raw) - 2:
        raise InvalidLength("I-Bus length does not match packet size")
    if checksum(raw):
        raise InvalidChecksum("I-Bus XOR is not zero")
    return Packet(raw[0], raw[2], raw[3:-1])
