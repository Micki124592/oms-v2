import argparse
from getpass import getpass
import json
from .client import Kaufland


def main():
    parser = argparse.ArgumentParser(description='Konfiguracja Kaufland w Windows Credential Manager.')
    parser.add_argument('command', choices=('status', 'connect', 'check'))
    parser.add_argument('account', nargs='?')
    args = parser.parse_args()
    if args.command != 'status' and not args.account:
        parser.error('Podaj jawny alias konta.')
    client = Kaufland()
    try:
        if args.command == 'connect':
            client.save(args.account, getpass('Client Key: ').strip(), getpass('Secret Key: ').strip())
        result = client.storefronts(args.account) if args.command == 'check' else client.accounts()
    except (ValueError, RuntimeError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(result, ensure_ascii=False))
