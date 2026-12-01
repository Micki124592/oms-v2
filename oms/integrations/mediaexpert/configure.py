import argparse
import json
from pathlib import Path
from .config import Accounts
from .gateway import Gateway


def main():
    parser = argparse.ArgumentParser(description='Media Expert / Mirakl dla OMS MCP')
    parser.add_argument('command', choices=['status', 'check', 'operations', 'import-config'])
    parser.add_argument('--account', default='mediaexpert')
    parser.add_argument('--file', help='Lokalny plik z MEDIAEXPERT_API_KEY')
    parser.add_argument('--shop-id', type=int)
    args = parser.parse_args()
    accounts = Accounts()
    if args.command == 'status':
        result = {'accounts': accounts.list()}
    elif args.command == 'check':
        r = Gateway(accounts=accounts).read('A01', args.account)
        result = {k: v for k, v in r.items() if k != 'data'}
        result['accounts'] = accounts.list()
    elif args.command == 'import-config':
        if not args.file:
            parser.error('Wymagany --file z MEDIAEXPERT_API_KEY')
        values = {}
        for line in Path(args.file).read_text(encoding='utf-8-sig').splitlines():
            if line.lstrip().startswith('#') or '=' not in line:
                continue
            k, v = line.split('=', 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
        result = {'accounts': accounts.connect(values.get('MEDIAEXPERT_API_KEY'), args.account, args.shop_id)}
    else:
        result = Gateway(accounts=accounts).registry.list()
    print(json.dumps(result, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
