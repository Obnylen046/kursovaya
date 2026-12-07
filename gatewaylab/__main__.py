import argparse
import json
from pathlib import Path

import can

from .model import SpecError
from .server import serve
from .workbench import CASES, FAULTS, evaluate, read_json


def main():
    parser = argparse.ArgumentParser(description='Виртуальный стенд автомобильного шлюза')
    commands = parser.add_subparsers(dest='command', required=True)
    web = commands.add_parser('serve', help='открыть локальное приложение')
    web.add_argument('--port', type=int, default=8765)
    run = commands.add_parser('run', help='выполнить сценарий и проверить трассу')
    run.add_argument('case', choices=CASES)
    run.add_argument('--fault', choices=FAULTS, default='none')
    run.add_argument('--profile', type=Path)
    run.add_argument('--scenario', type=Path)
    run.add_argument('--out', type=Path, help='сохранить отчёт и ASC в новом каталоге')
    args = parser.parse_args()
    try:
        if args.command == 'serve':
            serve(args.port)
            return 0
        profile = read_json(args.profile) if args.profile else None
        scenario = read_json(args.scenario) if args.scenario else None
        # Validate and run before creating the destination, including on an invalid profile.
        result = evaluate(args.case, args.fault, profile, scenario)
        if args.out:
            args.out.mkdir(parents=True, exist_ok=False)
            output = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
            with can.ASCWriter(args.out / 'received.asc') as trace:
                for row in result['emissions']:
                    message = can.Message(arbitration_id=int(row['id'], 16),
                                          data=bytes.fromhex(row['data']), is_extended_id=False,
                                          timestamp=1 + row['at_ms'] / 1000)
                    trace.on_message_received(message)
            (args.out / 'report.json').write_text(output, encoding='utf-8')
        print(json.dumps({k: v for k, v in result.items() if k not in ('decisions', 'emissions', 'trace')},
                         ensure_ascii=False, indent=2))
        return 0 if result['passed'] else 1
    except (SpecError, OSError, ValueError, OverflowError) as error:
        parser.exit(2, f'{error}\n')


if __name__ == '__main__':
    raise SystemExit(main())
