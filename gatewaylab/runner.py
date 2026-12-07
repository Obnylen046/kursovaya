from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from itertools import groupby, zip_longest
from uuid import uuid4

import can

from ibusbench.ibus import InvalidChecksum, InvalidLength
from .lin import LinPoll
from .model import CanFrame, Emission, Profile, Scenario, SpecError


@dataclass
class Pending:
    frame: CanFrame
    at_ms: int
    period_ms: int


class Gateway:
    def __init__(self, profile, publish):
        self.profile = profile
        self.publish = publish
        self.pending = {}

    def receive(self, frame, at_ms):
        try:
            event = self.profile.decode(frame)
        except InvalidLength:
            return 'invalid_length', None, None
        except InvalidChecksum:
            return 'invalid_checksum', None, None
        if event is None:
            return 'unsupported', None, None
        route = self.profile.routes.get(event.signal)
        if route is None or event.value not in route.values:
            return 'ignored', event, None
        outgoing = CanFrame(route.identifier, route.values[event.value])
        if route.period_ms is None:
            self.publish(at_ms, outgoing, event.signal, 'event')
            return 'sent', event, outgoing
        state = self.pending.get(event.signal)
        if state is None:
            self.pending[event.signal] = Pending(outgoing, at_ms, route.period_ms)
        else:
            state.frame = outgoing
        return 'stored', event, outgoing

    def advance(self, through_ms):
        while self.pending:
            signal, state = min(self.pending.items(), key=lambda pair: pair[1].at_ms)
            if state.at_ms > through_ms:
                break
            self.publish(state.at_ms, state.frame, signal, 'periodic')
            state.at_ms += state.period_ms


def transfer(sender, receiver, frame):
    sender.send(can.Message(arbitration_id=frame.identifier, data=frame.data,
                            is_extended_id=False, check=True))
    observed = receiver.recv(0)
    if observed is None:
        raise RuntimeError('Виртуальный приёмник не получил отправленный кадр')
    if (observed.is_extended_id or observed.is_fd or observed.is_remote_frame
            or observed.is_error_frame or observed.dlc != len(observed.data)):
        raise RuntimeError("Получен кадр вне оговорённого формата классического CAN")
    return CanFrame(observed.arbitration_id, bytes(observed.data))


def run(profile: Profile, scenario: Scenario):
    if profile.source != scenario.source:
        raise SpecError('Входной протокол профиля отличается от протокола сценария')
    bound = sum(1 + scenario.duration_ms // route.period_ms
                for route in profile.routes.values() if route.period_ms)
    if bound > 3000:
        raise SpecError('Слишком много периодических отправок. Уменьшите длительность прогона.')
    decisions, actual, emissions = [], [], []
    channel = uuid4().hex

    def open_bus(stack, name):
        return stack.enter_context(can.Bus(interface='virtual', channel=f'{channel}-{name}',
                                           ignore_config=True))

    with ExitStack() as stack:
        out_receiver, out_sender = (open_bus(stack, 'output') for _ in range(2))
        if scenario.source == 'can':
            in_receiver, in_sender = (open_bus(stack, 'input') for _ in range(2))

        def publish(at_ms, frame, signal, reason):
            received = transfer(out_sender, out_receiver, frame)
            emission = Emission(at_ms, received)
            actual.append(emission)
            emissions.append({**emission.as_dict(), 'signal': signal, 'reason': reason})

        gateway = Gateway(profile, publish)
        for at_ms, group in groupby(scenario.inputs, key=lambda entry: entry.at_ms):
            gateway.advance(at_ms - 1)
            for entry in group:
                frame = entry.frame
                if isinstance(frame, LinPoll):
                    exchange = frame.exchange()
                    incoming = exchange.as_dict()
                    if exchange.status is None:
                        status, event, output = gateway.receive(CanFrame(frame.identifier, exchange.data), at_ms)
                    else:
                        status, event, output = exchange.status, None, None
                elif isinstance(frame, CanFrame):
                    frame = transfer(in_sender, in_receiver, frame)
                    incoming = frame.as_dict()
                    status, event, output = gateway.receive(frame, at_ms)
                else:
                    incoming = {'packet': frame.hex(' ').upper()}
                    status, event, output = gateway.receive(frame, at_ms)
                decisions.append({'at_ms': at_ms, 'label': entry.name, 'input': incoming,
                                  'status': status, 'expected_status': entry.expected_status,
                                  'event': {'signal': event.signal, 'value': event.value} if event else None,
                                  'output': output.as_dict() if output is not None else None})
            # Same-time inputs take precedence over scheduled emissions.
            gateway.advance(at_ms)
        gateway.advance(scenario.duration_ms)

    expected_counts, actual_counts = Counter(scenario.expected), Counter(actual)
    missing = sum((expected_counts - actual_counts).values())
    extra = sum((actual_counts - expected_counts).values())
    trace_rows = []
    for want, got in zip_longest(scenario.expected, actual):
        trace_rows.append({'expected': want.as_dict() if want else None,
                           'observed': got.as_dict() if got else None, 'match': want == got})
    status_errors = sum(row['status'] != row['expected_status'] for row in decisions)
    return {'profile': profile.name, 'scenario': scenario.name, 'source': scenario.source,
            'duration_ms': scenario.duration_ms, 'passed': not status_errors and all(r['match'] for r in trace_rows),
            'inputs': len(decisions), 'expected_frames': len(scenario.expected), 'received_frames': len(actual),
            'status_errors': status_errors, 'missing': missing, 'extra': extra,
            'decisions': decisions, 'emissions': emissions, 'trace': trace_rows}
