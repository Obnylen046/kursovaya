from copy import deepcopy
import json
from pathlib import Path

from .model import Profile, Scenario, SpecError
from .runner import run


DEMO_DIR = Path(__file__).with_name('demo')
CASES = ('e46', 'can', 'lin')
FAULTS = ('none', 'payload', 'drop', 'period', 'duplicate')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def demo(case):
    if case not in CASES:
        raise SpecError('Выберите сценарий e46, can или lin')
    return read_json(DEMO_DIR / f'{case}-profile.json'), read_json(DEMO_DIR / f'{case}-scenario.json')


def inject_fault(profile, fault):
    if fault not in FAULTS:
        raise SpecError('Неизвестный тип контрольного изменения')
    if fault == 'none':
        return profile
    profile = deepcopy(profile)
    signal, value = ('switch', 'active') if profile['source'] == 'lin' else ('menu', 'press')
    if fault == 'payload':
        route = next(route for route in profile['routes'] if route['signal'] == signal)
        route['values'][value] = '02'
    elif fault == 'drop':
        profile['routes'] = [route for route in profile['routes'] if route['signal'] != signal]
    elif fault == 'duplicate':
        profile['inputs'].append(dict(profile['inputs'][0]))
    else:
        route = next((route for route in profile['routes'] if 'period_ms' in route), None)
        if route is None:
            raise SpecError('Изменение периода доступно в сценарии двух блоков CAN')
        route['period_ms'] = 120
    return profile


def evaluate(case, fault='none', profile=None, scenario=None):
    if fault != 'none' and profile is not None:
        raise SpecError('Используйте встроенное изменение либо свой профиль')
    profile_example, scenario_example = demo(case)
    if profile is None:
        profile = inject_fault(profile_example, fault)
    return run(Profile.parse(profile), Scenario.parse(scenario_example if scenario is None else scenario))
