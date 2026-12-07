"""Run one desktop request over standard input and output."""

import json
import sys

from gatewaylab.calibration import calibrate
from gatewaylab.integration import integration
from gatewaylab.model import SpecError, record
from gatewaylab.native_core import portable_profile
from gatewaylab.workbench import demo, evaluate


def dispatch(path, request):
    if path == '/api/gateway-profile':
        return portable_profile()
    if path == '/api/calibration':
        return calibrate(request)
    if path == '/api/integration':
        return integration(request)
    if path == '/api/run':
        return evaluate(request.get('case'), request.get('fault', 'none'),
                        request.get('profile'), request.get('scenario'))
    if path.startswith('/api/demo/'):
        profile, scenario = demo(path.rsplit('/', 1)[-1])
        return {'profile': profile, 'scenario': scenario}
    raise SpecError('Команда не найдена')


def main():
    try:
        data = sys.stdin.buffer.read(256 * 1024 + 1)
        if not 0 < len(data) <= 256 * 1024:
            raise SpecError('Слишком большой или пустой запрос')
        request = record(json.loads(data), 'Запрос')
        result = {'ok': True, 'payload': dispatch(sys.argv[1], request)}
    except (SpecError, ValueError, RecursionError) as error:
        result = {'ok': False, 'payload': {'error': str(error)}}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
