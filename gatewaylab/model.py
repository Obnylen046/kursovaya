from dataclasses import dataclass
from itertools import combinations

from ibusbench.ibus import InvalidChecksum, InvalidLength, Packet, decode
from .lin import LinPoll


class SpecError(ValueError):
    """A profile or scenario field is invalid."""


def record(value, name):
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise SpecError(f'{name}: ожидается объект JSON')
    return value


def items(value, name, limit, minimum=1):
    if not isinstance(value, list) or not minimum <= len(value) <= limit:
        raise SpecError(f'{name}: ожидается список от {minimum} до {limit} элементов')
    return value


def integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise SpecError(f'{name}: ожидается целое число от {low} до {high}')
    return value


def label(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 100:
        raise SpecError(f'{name}: ожидается непустая строка до 100 символов')
    return value


def hex_bytes(value, name, limit=8):
    if isinstance(value, str) and len(value) <= limit * 4:
        try:
            data = bytes.fromhex(value)
        except ValueError:
            pass
        else:
            if len(data) <= limit:
                return data
    raise SpecError(f'{name}: ожидается до {limit} байтов в шестнадцатеричном виде')


def hex_number(value, name, limit):
    if isinstance(value, str) and 1 <= len(value) <= 5:
        try:
            return integer(int(value, 16), name, 0, limit)
        except ValueError:
            pass
    raise SpecError(f'{name}: ожидается шестнадцатеричное число до {limit:X}')


def protocol(value, name):
    if value not in ('ibus', 'can', 'lin'):
        raise SpecError(f'{name}: допустимы ibus, can и lin')
    return value


@dataclass(frozen=True)
class CanFrame:
    identifier: int
    data: bytes

    @classmethod
    def parse(cls, row, location):
        return cls(hex_number(row.get('id'), f'{location}.id', 0x7FF),
                   hex_bytes(row.get('data'), f'{location}.data'))

    def as_dict(self):
        return {'id': f'{self.identifier:03X}', 'dlc': len(self.data),
                'data': self.data.hex(' ').upper()}


@dataclass(frozen=True)
class Event:
    signal: str
    value: str


@dataclass(frozen=True)
class FrameSelector:
    identifier: int
    dlc: int
    byte: int
    mask: int
    equals: int

    @classmethod
    def parse(cls, row, where, max_id):
        identifier = hex_number(row.get('id'), f'{where}.id', max_id)
        dlc = integer(row.get('dlc'), f'{where}.dlc', 1, 8)
        byte = integer(row.get('byte'), f'{where}.byte', 0, dlc - 1)
        mask = hex_number(row.get('mask'), f'{where}.mask', 255)
        equals = hex_number(row.get('equals'), f'{where}.equals', 255)
        if not mask or equals & ~mask:
            raise SpecError(f'{where}: сравниваемое значение должно входить в ненулевую маску')
        return cls(identifier, dlc, byte, mask, equals)

    def matches(self, frame):
        return (self.identifier == frame.identifier and self.dlc == len(frame.data)
                and frame.data[self.byte] & self.mask == self.equals)

    def overlaps(self, other):
        if (self.identifier, self.dlc) != (other.identifier, other.dlc):
            return False
        return (self.byte != other.byte
                or (self.equals ^ other.equals) & (self.mask & other.mask) == 0)


@dataclass(frozen=True)
class Route:
    identifier: int
    values: dict[str, bytes]
    period_ms: int | None


@dataclass(frozen=True)
class Profile:
    name: str
    source: str
    ibus_rules: dict[Packet, Event]
    frame_rules: tuple[tuple[FrameSelector, Event], ...]
    routes: dict[str, Route]

    @classmethod
    def parse(cls, data):
        data = record(data, 'Профиль')
        name = label(data.get('name'), 'name')
        source = protocol(data.get('source'), 'source')
        ibus_rules = {}
        frame_rules = []
        events = set()
        for index, row in enumerate(items(data.get('inputs'), 'inputs', 100), 1):
            where = f'inputs[{index}]'
            row = record(row, where)
            event = Event(label(row.get('signal'), f'{where}.signal'),
                          label(row.get('value'), f'{where}.value'))
            events.add(event)
            if source == 'ibus':
                try:
                    packet = decode(hex_bytes(row.get('packet'), f'{where}.packet', 257))
                except (InvalidLength, InvalidChecksum) as error:
                    raise SpecError(f'{where}: некорректная длина или XOR пакета I-Bus') from error
                if packet in ibus_rules:
                    raise SpecError(f'{where}: дублируется входной пакет I-Bus')
                ibus_rules[packet] = event
            else:
                frame_rules.append((FrameSelector.parse(row, where, 0x3B if source == 'lin' else 0x7FF), event))
        for (first, (left, _)), (second, (right, _)) in combinations(enumerate(frame_rules, 1), 2):
            if left.overlaps(right):
                raise SpecError(f'inputs[{first}] и inputs[{second}]: условия входных кадров пересекаются')

        routes = {}
        for index, row in enumerate(items(data.get('routes'), 'routes', 30, minimum=0), 1):
            where = f'routes[{index}]'
            row = record(row, where)
            signal = label(row.get('signal'), f'{where}.signal')
            if signal in routes:
                raise SpecError(f'{where}: маршрут для {signal} уже задан')
            identifier = hex_number(row.get('id'), f'{where}.id', 0x7FF)
            values = record(row.get('values'), f'{where}.values')
            if not values:
                raise SpecError(f'{where}.values: требуется хотя бы одно значение')
            encoded = {}
            for value, payload in values.items():
                if Event(signal, value) not in events:
                    raise SpecError(f'{where}: нет входного события {signal}={value}')
                encoded[value] = hex_bytes(payload, f'{where}.values.{value}')
            period = row.get('period_ms')
            if period is not None:
                period = integer(period, f'{where}.period_ms', 10, 60000)
            routes[signal] = Route(identifier, encoded, period)
        return cls(name, source, ibus_rules, tuple(frame_rules), routes)

    def decode(self, frame):
        if isinstance(frame, bytes):
            return self.ibus_rules.get(decode(frame))
        return next((event for selector, event in self.frame_rules if selector.matches(frame)), None)


@dataclass(frozen=True)
class Input:
    at_ms: int
    name: str
    frame: bytes | CanFrame | LinPoll
    expected_status: str


@dataclass(frozen=True)
class Emission:
    at_ms: int
    frame: CanFrame

    def as_dict(self):
        return {'at_ms': self.at_ms, **self.frame.as_dict()}


STATUSES = frozenset(('sent', 'stored', 'ignored', 'unsupported', 'invalid_length', 'invalid_checksum',
                      'invalid_pid', 'no_response'))


@dataclass(frozen=True)
class Scenario:
    name: str
    source: str
    duration_ms: int
    inputs: tuple[Input, ...]
    expected: tuple[Emission, ...]

    @classmethod
    def parse(cls, data):
        data = record(data, 'Сценарий')
        name = label(data.get('name'), 'name')
        source = protocol(data.get('source'), 'source')
        duration = integer(data.get('duration_ms'), 'duration_ms', 0, 60000)
        input_rows = items(data.get('inputs'), 'inputs', 500)
        slots = lin_slots(data.get('lin_schedule'), input_rows, duration) if source == 'lin' else None
        inputs = []
        for index, row in enumerate(input_rows, 1):
            where = f'inputs[{index}]'
            row = record(row, where)
            at_ms = integer(row.get('at_ms'), f'{where}.at_ms', 0, duration)
            title = label(row.get('label'), f'{where}.label')
            status = label(row.get('status'), f'{where}.status')
            if status not in STATUSES:
                raise SpecError(f'{where}.status: неизвестный результат обработки')
            if slots is not None:
                slot_time, frame = slots[index - 1]
                if slot_time != at_ms:
                    raise SpecError(f'{where}.at_ms: отметка не совпадает с тактом LIN {slot_time} мс')
            elif source == 'ibus':
                frame = hex_bytes(row.get('packet'), f'{where}.packet', 257)
            else:
                frame = CanFrame.parse(row, where)
            inputs.append(Input(at_ms, title, frame, status))
        rows = data.get('expected')
        if not isinstance(rows, list) or len(rows) > 2000:
            raise SpecError('expected: ожидается список до 2000 кадров')
        expected = []
        for index, row in enumerate(rows, 1):
            where = f'expected[{index}]'
            row = record(row, where)
            at_ms = integer(row.get('at_ms'), f'{where}.at_ms', 0, duration)
            expected.append(Emission(at_ms, CanFrame.parse(row, where)))
        for name_of_list, entries in (('inputs', inputs), ('expected', expected)):
            if any(a.at_ms > b.at_ms for a, b in zip(entries, entries[1:])):
                raise SpecError(f'{name_of_list}: время должно идти по возрастанию')
        return cls(name, source, duration, tuple(inputs), tuple(expected))


def lin_slots(value, rows, duration):
    schedule = record(value, 'lin_schedule')
    identifier = hex_number(schedule.get('id'), 'lin_schedule.id', 0x3B)
    dlc = integer(schedule.get('dlc'), 'lin_schedule.dlc', 1, 8)
    first = integer(schedule.get('first_ms'), 'lin_schedule.first_ms', 0, duration)
    period = integer(schedule.get('period_ms'), 'lin_schedule.period_ms', 10, 60000)
    mode = schedule.get('checksum')
    if mode not in ('classic', 'enhanced'):
        raise SpecError('lin_schedule.checksum: допустимы classic и enhanced')
    times = range(first, duration + 1, period)
    if len(times) != len(rows):
        raise SpecError('В inputs требуется один ожидаемый результат на каждый такт опроса LIN')
    slots = []
    for index, (at_ms, row) in enumerate(zip(times, rows), 1):
        where = f'inputs[{index}]'
        row = record(row, where)
        data = None if row.get('data') is None else hex_bytes(row['data'], f'{where}.data')
        fault = row.get('fault', 'none')
        if fault not in ('none', 'checksum', 'pid') or fault == 'checksum' and data is None:
            raise SpecError(f'{where}.fault: допустимы none, pid и checksum при наличии ответа')
        slots.append((at_ms, LinPoll(identifier, dlc, mode == 'enhanced', data, fault)))
    return slots
