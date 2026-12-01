import argparse
from getpass import getpass
import json

from .client import Temu


def main():
    parser = argparse.ArgumentParser(description='Konfiguracja aplikacji i autoryzacji sklepu Temu EU.')
    parser.add_argument('command', choices=('status', 'setup', 'connect', 'check'))
    parser.add_argument('account', nargs='?', default='onoplus')
    parser.add_argument('--shop-id')
    parser.add_argument('--app-account', help='Alias zapisanej aplikacji, jeśli jest inny niż alias sklepu.')
    args = parser.parse_args()
    if args.command == 'connect' and not args.shop_id:
        parser.error('connect wymaga --shop-id.')
    client = Temu()
    try:
        if args.command == 'setup':
            client.save_app(args.account, getpass('App key: ').strip(), getpass('App secret: ').strip())
        elif args.command == 'connect':
            client.save_token(args.account, args.shop_id, getpass('Access token sklepu: ').strip(), args.app_account)
        result = client.check(args.account) if args.command == 'check' else client.accounts()
    except (ValueError, RuntimeError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(result, ensure_ascii=False))
