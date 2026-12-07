"""Functional E46 → infotainment demonstration with a synthetic CAN contract."""

from contextlib import ExitStack
from dataclasses import dataclass
from uuid import uuid4

import can

from ibusbench.ibus import encode
from .display import Display
from .model import SpecError, integer, items, label, record
from .native_core import Translator, compile_rules, portable_profile
from .runner import transfer
from .workbench import DEMO_DIR, read_json


DESTINATION = 'infotainment'


def control_packet(title, source, destination, body):
    return (0, title, encode(source, destination, bytes.fromhex(body)).hex(' ').upper())


START = control_packet('Режим ACC', 0x80, 0xBF, '11 01')
STOP = control_packet('Выключение', 0x80, 0xBF, '11 00')
MENU = control_packet('MENU · нажатие', 0xF0, 0xFF, '48 34')
HOLD = control_packet('MENU · удержание', 0xF0, 0xFF, '48 74')
RELEASE = control_packet('MENU · отпускание', 0xF0, 0xFF, '48 B4')
VOLUME = control_packet('Громкость +', 0x50, 0x68, '32 11')
CONFIRM = control_packet('Нажатие правой ручки', 0xF0, 0x3B, '48 05')
SCENARIOS = {
    'normal': (
        START, (20, *MENU[1:]), (40, *RELEASE[1:]), (60, *VOLUME[1:]),
        (80, *CONFIRM[1:]), (100, *STOP[1:]),
    ),
    'duplicate': (START, (20, *MENU[1:]), (30, *MENU[1:]), (60, *RELEASE[1:]), (80, *MENU[1:])),
    'missing_release': (START, (20, *MENU[1:]), (60, *HOLD[1:]), (100, *MENU[1:]), (320, *MENU[1:])),
    'off': ((0, *VOLUME[1:]), (10, *START[1:]), (30, *STOP[1:]), (50, *VOLUME[1:])),
}
RECORDING_CASES = ('archive', 'archive_duplicate', 'archive_reference', 'archive_missing_release')
DISPLAY_CASE = 'display_fallback'
INTERACTIVE_CASE = 'interactive'
DISPLAY_STEPS = (
    (0, 'Новое устройство готово', 'ready', 'display'),
    (*START, 'setup'),
    (15, 'Пользователь выбирает новую мультимедиа', 'select_donor', 'display'),
    (25, *MENU[1:], 'synthetic'),
    (35, *RELEASE[1:], 'synthetic'),
    (100, 'Новое устройство перестало выдавать изображение', 'lost', 'display'),
    (130, *MENU[1:], 'display_probe'),
    (145, *RELEASE[1:], 'synthetic'),
    (180, 'Устройство снова доступно', 'ready', 'display'),
    (190, *MENU[1:], 'synthetic'),
    (200, *RELEASE[1:], 'synthetic'),
    (230, 'Пользователь снова выбирает новую мультимедиа', 'select_donor', 'display'),
    (245, *MENU[1:], 'synthetic'),
)
INTERACTIVE_PACKETS = {
    'acc_on': START, 'acc_off': STOP, 'menu': MENU, 'release': RELEASE,
    'volume': VOLUME, 'confirm': CONFIRM,
    'bad_packet': (0, 'MENU · неверная сумма', MENU[2][:-2] + '00'),
}
INTERACTIVE_DISPLAY = {
    'lost': 'Потеря изображения', 'ready': 'Изображение восстановилось',
    'select_donor': 'Выбрана новая система', 'tick': 'Модельное время продвинулось',
}


def interactive_steps(sequence):
    steps = [
        (0, INTERACTIVE_DISPLAY['ready'], 'ready', 'display'),
        (*START, 'panel'),
        (0, INTERACTIVE_DISPLAY['select_donor'], 'select_donor', 'display'),
    ]
    last_ms = 0
    for row in items(sequence, 'Действия стенда', 80, minimum=0):
        row = record(row, 'Действие')
        at_ms = integer(row.get('at_ms'), 'Время действия', last_ms + 1, 100_000)
        action = label(row.get('action'), 'Действие')
        if action in INTERACTIVE_PACKETS:
            _, title, packet = INTERACTIVE_PACKETS[action]
            steps.append((at_ms, title, packet, 'panel'))
        elif action in INTERACTIVE_DISPLAY:
            steps.append((at_ms, INTERACTIVE_DISPLAY[action], action, 'display'))
        else:
            raise SpecError('Неизвестное действие стенда')
        last_ms = at_ms
    return steps


def recording_scenario(case):
    recording = read_json(DEMO_DIR / 'e39-menu-recording.json')
    first, last = recording['press'], recording['release']
    start_ms = 20
    press = (start_ms, 'MENU · нажатие', first['packet'], 'archive')
    release = (start_ms + last['at_ms'] - first['at_ms'],
               'MENU · отпускание', last['packet'], 'archive')
    steps = [(*START, 'setup'), press]
    if case == 'archive_duplicate':
        steps.append((start_ms + 10, 'MENU · внесённый повтор', first['packet'], 'injected'))
    if case != 'archive_missing_release':
        steps.append(release)
    if case in ('archive_reference', 'archive_missing_release'):
        for delay in (160, 400):
            steps.append((start_ms + delay, 'MENU · контрольное нажатие', first['packet'], 'injected'))
    return steps, recording['source']


@dataclass
class Receiver:
    """A functional receiver, using stand identifiers rather than a G05 signal database."""

    powered: bool = False
    volume: int = 10
    menus: int = 0
    confirmations: int = 0
    ignored: int = 0

    def receive(self, frame):
        match frame.identifier, frame.data:
            case (0x6A1, b'\x01'):
                self.powered = True
            case (0x6A1, b'\x00'):
                self.powered = False
            case (0x6A0, b'\x01') if self.powered:
                self.volume += 1
            case (0x6A3, b'\x01') if self.powered:
                self.menus += 1
            case (0x6A3, b'\x02') if self.powered:
                self.confirmations += 1
            case _:
                self.ignored += 1

    def snapshot(self):
        return vars(self).copy()


def integration(request):
    case = label(request.get('case'), 'Сценарий')
    if case not in (DISPLAY_CASE, INTERACTIVE_CASE, *SCENARIOS, *RECORDING_CASES):
        raise SpecError('Неизвестный сценарий сопряжения')
    settings = record(request.get('settings'), 'Настройки')
    if settings.get('destination') != DESTINATION:
        raise SpecError('Маршрут отклонён: запись разрешена только в сегмент мультимедиа.')
    actions = tuple(label(item, 'Функция') for item in items(settings.get('actions'), 'Функции', 3, minimum=0))
    if len(set(actions)) != len(actions) or set(actions) - {'menu', 'volume', 'confirm'}:
        raise SpecError('Разрешены только функции MENU, громкость и подтверждение, без повторов.')
    timeout_ms = integer(settings.get('timeout_ms'), 'Тайм-аут MENU', 50, 1000)
    profile = request.get('profile')
    rules = compile_rules(portable_profile() if profile is None else profile)
    if case == INTERACTIVE_CASE:
        delay = integer(settings.get('return_delay_ms', 25), 'Задержка возврата', 0, 1000)
        return {
            'case': case,
            'return_delay_ms': delay,
            'stateful': simulate(rules, interactive_steps(request.get('steps')), actions, timeout_ms, True,
                                 Display(auto_return=True, return_delay_ms=delay)),
        }
    if case == DISPLAY_CASE:
        return_delay_ms = integer(settings.get('return_delay_ms', 0), 'Задержка возврата', 0, 1000)
        return {
            'case': case,
            'recording': None,
            'return_delay_ms': return_delay_ms,
            'direct': simulate(rules, DISPLAY_STEPS, ('menu',), 200, True, Display(auto_return=False)),
            'stateful': simulate(rules, DISPLAY_STEPS, ('menu',), 200, True,
                                 Display(auto_return=True, return_delay_ms=return_delay_ms)),
        }
    if case in RECORDING_CASES:
        steps, recording = recording_scenario(case)
    else:
        steps = [(*entry, 'synthetic') for entry in SCENARIOS[case]]
        recording = None
    return {
        'case': case,
        'recording': recording,
        'settings': {'destination': DESTINATION, 'actions': actions, 'timeout_ms': timeout_ms},
        'direct': simulate(rules, steps, actions, timeout_ms, stateful=False),
        'stateful': simulate(rules, steps, actions, timeout_ms, stateful=True),
    }


def simulate(rules, inputs, actions, timeout_ms, stateful, display=None):
    translator = Translator(rules, actions, timeout_ms, stateful)
    receiver = Receiver()
    trace = []
    channel = f'{DESTINATION}-{uuid4().hex}'
    with ExitStack() as ports:
        outgoing, incoming = (
            ports.enter_context(can.Bus(interface='virtual', channel=channel, ignore_config=True))
            for _ in range(2)
        )
        for at_ms, title, packet, origin in inputs:
            event = None
            path = 'control'
            frame = None
            if display is not None:
                last_return = display.returned_at_ms
                display.advance(at_ms, recovering=origin == 'display' and packet == 'ready')
            if origin == 'display':
                reason = display.control(packet)
                if packet == 'tick' and display.returned_at_ms != last_return:
                    reason = 'Селектор вернул изображение штатной системы'
                packet = None
            else:
                factory = display is not None and display.selected == 'factory'
                reason, event, frame, goes_to_factory = translator.receive(bytes.fromhex(packet), at_ms, factory)
                path = 'can' if frame else 'blocked'
                if goes_to_factory:
                    reason = display.on_factory_input(event)
                    path = 'factory'
            if frame:
                frame = transfer(outgoing, incoming, frame)
                if display is None or display.donor_ready:
                    receiver.receive(frame)
                else:
                    reason = 'Кадр отправлен, получатель недоступен'
            step = {
                'at_ms': at_ms, 'input': title, 'packet': packet, 'origin': origin, 'decision': reason,
                'frame': frame.as_dict() if frame else None, 'receiver': receiver.snapshot(), 'path': path,
                'event': {'signal': event.signal, 'value': event.value} if event else None,
            }
            if display is not None:
                step['view'] = display.view
                step['display_state'] = {
                    'available': display.donor_ready, 'selected': display.selected,
                    'switch_at_ms': display.return_at_ms, 'returned_at_ms': display.returned_at_ms,
                    'factory_menus': display.factory_menus,
                }
            trace.append(step)
    result = {'trace': trace, 'receiver': receiver.snapshot()}
    if display is not None:
        result['display'] = {
            'first_menu_view_after_loss': next((step['view'] for step in trace if step['origin'] == 'display_probe'), None),
            'blank_ms': display.blank_ms,
            'factory_menus': display.factory_menus,
        }
    return result
