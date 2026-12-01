import argparse
import json
from .config import Accounts
from .gateway import Gateway


def main():
    parser = argparse.ArgumentParser(description='Erli we wspólnym serwerze OMS MCP')
    parser.add_argument('command', choices=['status', 'import-config', 'check', 'operations'])
    parser.add_argument('--file', help='Plik lokalny z ERLI_API_KEY; nie podawaj klucza w argumentach')
    parser.add_argument('--account', default='erli')
    args = parser.parse_args()
    accounts = Accounts()
    if args.command == 'import-config':
        if not args.file:
            parser.error('import-config wymaga --file')
        result = accounts.import_file(args.file, args.account)
    elif args.command == 'status':
        result = accounts.list()
    elif args.command == 'check':
        r = Gateway(accounts=accounts).read('get_me', args.account)
        result = {k: v for k, v in r.items() if k != 'data'}
        result['accounts'] = accounts.list()
    else:
        result = Gateway(accounts=accounts).registry.list()
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
