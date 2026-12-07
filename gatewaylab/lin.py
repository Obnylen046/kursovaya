"""Frame-level model of unconditional LIN polling."""

from dataclasses import dataclass


def protected_id(identifier: int) -> int:
    bits = [(identifier >> index) & 1 for index in range(6)]
    p0 = bits[0] ^ bits[1] ^ bits[2] ^ bits[4]
    p1 = 1 ^ bits[1] ^ bits[3] ^ bits[4] ^ bits[5]
    return identifier | (p0 << 6) | (p1 << 7)


def checksum(pid: int, data: bytes, enhanced: bool) -> int:
    total = pid if enhanced else 0
    for byte in data:
        total += byte
        if total > 255:
            total -= 255
    return 255 - total


@dataclass(frozen=True)
class LinPoll:
    identifier: int
    dlc: int
    enhanced: bool
    data: bytes | None
    fault: str

    def exchange(self):
        header = protected_id(self.identifier)
        if self.fault == 'pid':
            header ^= 0x40
        if protected_id(header & 0x3F) != header:
            return LinExchange(header, None, None, 'invalid_pid')
        if self.data is None:
            return LinExchange(header, None, None, 'no_response')
        check = checksum(header, self.data, self.enhanced)
        if self.fault == 'checksum':
            check ^= 1
        status = 'invalid_length' if len(self.data) != self.dlc else None
        if status is None and check != checksum(header, self.data, self.enhanced):
            status = 'invalid_checksum'
        return LinExchange(header, self.data, check, status)


@dataclass(frozen=True)
class LinExchange:
    pid: int
    data: bytes | None
    checksum: int | None
    status: str | None

    def as_dict(self):
        return {
            'header': f'BREAK 55 {self.pid:02X}',
            'response': None if self.data is None else f'{self.data.hex(" ").upper()} {self.checksum:02X}',
        }
