"""Search display return delays against a bounded set of declared requirements."""

from .display import Display
from .model import SpecError, integer, items


def replay_loss(delay_ms, observe_at_ms, *, recovers):
    display = Display(auto_return=True, return_delay_ms=delay_ms)
    display.control('ready')
    display.control('select_donor')
    display.control('lost')
    display.advance(observe_at_ms, recovering=recovers)
    if recovers:
        display.control('ready')
    return {'returned_at_ms': display.returned_at_ms, 'blank_ms': display.blank_ms}


def calibrate(request):
    brief = sorted(integer(value, 'Длительность сбоя', 1, 1000)
                   for value in items(request.get('brief_ms'), 'Краткие сбои', 8))
    if len(set(brief)) != len(brief):
        raise SpecError('Укажите разные длительности кратких сбоев.')
    deadline = integer(request.get('deadline_ms'), 'Срок возврата', 1, 1000)
    # Delays beyond the deadline cannot satisfy the sustained-failure requirement.
    feasible = [
        delay for delay in range(deadline + 1)
        if all(replay_loss(delay, duration, recovers=True)['returned_at_ms'] is None for duration in brief)
        and replay_loss(delay, deadline, recovers=False)['returned_at_ms'] is not None
    ]
    recommendation = feasible[0] if feasible else None
    compared_delay = recommendation if recommendation is not None else deadline
    cases = []
    for duration in brief:
        cases.append({
            'kind': 'brief',
            'duration_ms': duration,
            'immediate': replay_loss(0, duration, recovers=True),
            'compared': replay_loss(compared_delay, duration, recovers=True),
        })
    cases.append({
        'kind': 'sustained',
        'duration_ms': deadline,
        'immediate': replay_loss(0, deadline, recovers=False),
        'compared': replay_loss(compared_delay, deadline, recovers=False),
    })
    return {
        'checked': deadline + 1,
        'range_ms': [feasible[0], feasible[-1]] if feasible else None,
        'recommendation_ms': recommendation,
        'compared_delay_ms': compared_delay,
        'cases': cases,
        'conflict': None if feasible else {'brief_ms': brief[-1], 'deadline_ms': deadline},
    }
