"""Bindings for the portable I/K-Bus → CAN C++ core."""

from ctypes import CDLL, POINTER, Structure, byref, c_uint8, c_uint16, c_uint64
from functools import lru_cache
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from ibusbench.ibus import InvalidChecksum, InvalidLength, decode
from .model import CanFrame, Event, SpecError, hex_bytes, items, record
from .workbench import DEMO_DIR, read_json

SIGNALS = (None, 'power', 'menu', 'volume', 'confirm')
VALUES = (None, 'off', 'accessory', 'on', 'press', 'hold', 'release')
FACTORY_BRANCH = 3
REASONS = (
    'Вход отклонён', 'Вход отклонён', 'Вход отклонён', 'Штатная ветвь',
    'Состояние питания', 'Функция отключена', 'Завершение или удержание нажатия',
    'Мультимедиа выключена', 'Повтор того же нажатия', 'Команда отправлена',
    'Выход не задан в профиле',
)


class Frame(Structure):
    _fields_ = [('identifier', c_uint16), ('length', c_uint8), ('data', c_uint8 * 8)]


class Rule(Structure):
    _fields_ = [('length', c_uint16), ('packet', c_uint8 * 257), ('signal', c_uint8),
                ('value', c_uint8), ('has_frame', c_uint8), ('frame', Frame)]


class State(Structure):
    _fields_ = [('menu_until_ms', c_uint64), ('powered', c_uint8)]


class Decision(Structure):
    _fields_ = [('status', c_uint8), ('signal', c_uint8), ('value', c_uint8),
                ('has_frame', c_uint8), ('frame', Frame)]


@lru_cache(maxsize=1)
def library():
    platform_library = 'libgatewaylab.dylib' if sys.platform == 'darwin' else 'libgatewaylab.so'
    bundled = Path(__file__).with_name(platform_library)
    if bundled.is_file():
        loaded = CDLL(str(bundled))
    else:
        source = Path(__file__).resolve().parents[1] / 'native' / 'gateway.cpp'
        mode = '-dynamiclib' if sys.platform == 'darwin' else '-shared'
        with TemporaryDirectory(prefix='gatewaylab-native-') as scratch:
            output = Path(scratch) / platform_library
            try:
                subprocess.run(['c++', '-std=c++17', '-O2', '-fPIC', mode,
                                str(source), '-o', str(output)], check=True, capture_output=True)
                loaded = CDLL(str(output))
            except (OSError, subprocess.CalledProcessError) as error:
                raise SpecError('Не удалось загрузить ядро шлюза. Нужна сборка приложения или компилятор C++17.') from error
    api = loaded.gw_receive
    api.argtypes = [POINTER(Rule), c_uint16, POINTER(State), c_uint8, c_uint8, c_uint16,
                    c_uint8, POINTER(c_uint8), c_uint16, c_uint64, POINTER(Decision)]
    api.restype = None
    return loaded


def portable_profile():
    return read_json(DEMO_DIR / 'portable-ibus-can.json')


def compile_rules(profile):
    profile = record(profile, 'Профиль C++')
    if (profile.get('input_protocol'), profile.get('output_protocol')) != ('ibus', 'classic_can'):
        raise SpecError('Ядро C++ ожидает профиль I/K-Bus → классический CAN')
    rows = items(profile.get('rules'), 'Правила профиля', 100)
    rules = (Rule * len(rows))()
    seen = set()
    for index, item in enumerate(rows):
        row = record(item, 'Правило')
        packet = hex_bytes(row.get('packet'), 'Пакет I/K-Bus', 257)
        try:
            decode(packet)
        except (InvalidLength, InvalidChecksum) as error:
            raise SpecError('Неверная длина или XOR во входном пакете профиля') from error
        if packet in seen:
            raise SpecError('Два правила профиля описывают один пакет')
        seen.add(packet)
        signal, value = row.get('signal'), row.get('value')
        allowed = ('off', 'accessory', 'on') if signal == 'power' else ('press', 'hold', 'release')
        if signal not in SIGNALS[1:] or value not in allowed:
            raise SpecError('Неизвестное событие в профиле C++')
        rule = rules[index]
        rule.length = len(packet)
        rule.packet[:len(packet)] = packet
        rule.signal = SIGNALS.index(signal)
        rule.value = VALUES.index(value)
        if 'output' in row:
            target = CanFrame.parse(record(row['output'], 'Выход'), 'Выход')
            rule.has_frame = 1
            rule.frame.identifier = target.identifier
            rule.frame.length = len(target.data)
            rule.frame.data[:len(target.data)] = target.data
    return rules


class Translator:
    def __init__(self, rules, actions, timeout_ms, stateful):
        self.rules = rules
        self.enabled = sum(1 << SIGNALS.index(action) for action in actions)
        self.timeout_ms = timeout_ms
        self.stateful = stateful
        self.state = State()

    def receive(self, packet, at_ms, factory=False):
        decision = Decision()
        raw = (c_uint8 * len(packet)).from_buffer_copy(packet)
        library().gw_receive(self.rules, len(self.rules), byref(self.state), self.enabled, self.stateful,
                             self.timeout_ms, factory, raw, len(raw), at_ms, byref(decision))
        event = Event(SIGNALS[decision.signal], VALUES[decision.value]) if decision.signal else None
        frame = None
        if decision.has_frame:
            frame = CanFrame(decision.frame.identifier, bytes(decision.frame.data[:decision.frame.length]))
        return REASONS[decision.status], event, frame, decision.status == FACTORY_BRANCH
