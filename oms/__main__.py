"""The only application entry point for OMS v2."""
from __future__ import annotations

import argparse
import asyncio
from importlib import import_module
import json
from pathlib import Path
import sys

from oms.config import CHANNELS, select_channels


def parser():
    root = argparse.ArgumentParser(prog='oms', description='OMS v2 - jeden serwer MCP i wspólne narzędzia.')
    commands = root.add_subparsers(dest='command', required=True)
    serve = commands.add_parser('serve', help='Uruchom jeden serwer MCP.')
    serve.add_argument('--transport', choices=('stdio', 'streamable-http'), default='stdio')
    serve.add_argument('--port', type=int, default=8799)
    serve.add_argument('--channels', default=','.join(CHANNELS))
    serve.add_argument('--compact', action='store_true', help='Mały katalog narzędzi z odkrywaniem schematów dla lokalnego modelu.')
    tools = commands.add_parser('tools', help='Pokaż nazwy narzędzi bez połączeń z API.')
    tools.add_argument('--channels', default=','.join(CHANNELS))
    configure = commands.add_parser('configure', help='Konfiguracja wybranej integracji.')
    configure.add_argument('channel', choices=CHANNELS)
    configure.add_argument('args', nargs=argparse.REMAINDER)
    catalog = commands.add_parser('catalog', help='Procedury katalogowe Empik.')
    catalog.add_argument('args', nargs=argparse.REMAINDER)
    audit = commands.add_parser('audit-links', help='Audyt znormalizowanych danych z pliku JSON.')
    audit.add_argument('--input', required=True, type=Path)
    audit.add_argument('--output', required=True, type=Path)
    commands.add_parser('check-docs', help='Sprawdź limity AGENTS oraz linki lokalne.')
    return root


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == 'catalog':
        from oms.operations.catalog.cli import main as catalog_main
        return catalog_main(arguments[1:])
    root = parser()
    args = root.parse_args(arguments)
    if args.command in {'serve', 'tools'}:
        try:
            channels = select_channels(args.channels)
        except ValueError as exc:
            root.error(str(exc))
        from oms.server import build_server
        if args.command == 'serve':
            if not 1024 <= args.port <= 65535:
                root.error('Port musi należeć do zakresu 1024-65535.')
            build_server(channels, args.port, compact=args.compact).run(transport=args.transport)
        else:
            tools = asyncio.run(build_server(channels).list_tools())
            print(json.dumps({'count': len(tools), 'tools': [tool.name for tool in tools]}, ensure_ascii=False))
    elif args.command == 'configure':
        from oms.configure import run
        run(args.channel, args.args)
    elif args.command == 'audit-links':
        from oms.operations.links import audit_links
        data = json.loads(args.input.read_text(encoding='utf-8-sig'))
        result = audit_links(data['offers'], data['products'])
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
        print(json.dumps({'summary': result['summary'], 'report': str(args.output.resolve())}, ensure_ascii=False))
    elif args.command == 'check-docs':
        from oms.docs_check import check
        problems = check()
        for problem in problems:
            print(problem)
        print(f'Dokumentacja: {len(problems)} błędów.')
        raise SystemExit(bool(problems))


if __name__ == '__main__':
    raise SystemExit(main())
