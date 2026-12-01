"""Account setup behind the shared CLI. Never called by server startup."""
import argparse
import getpass
from importlib import import_module
import json
import sys
import time
import webbrowser


def run(channel, arguments):
    if channel not in {'allegro', 'sellasist', 'chatwoot'}:
        old = sys.argv
        try:
            sys.argv = [f'oms configure {channel}', *arguments]
            import_module(f'oms.integrations.{channel}.configure').main()
        finally:
            sys.argv = old
        return
    parser = argparse.ArgumentParser(prog=f'oms configure {channel}')
    if channel == 'allegro':
        parser.add_argument('command', choices=('setup', 'accounts', 'connect', 'reconnect'))
        parser.add_argument('alias', nargs='?')
        args = parser.parse_args(arguments)
        from oms.credentials import Vault
        from oms.integrations.allegro.core import Allegro
        vault = Vault()
        client = Allegro(vault)
        if args.command == 'setup':
            client_id = input('Client ID: ').strip()
            secret = getpass.getpass('Client Secret: ').strip()
            if not client_id or not secret:
                parser.error('Oba pola są wymagane.')
            with vault.lock:
                if vault.load().get('accounts'):
                    parser.error('Są już zapisane konta; nie zastąpiono aplikacji.')
                vault.save({'app': {'client_id': client_id, 'client_secret': secret}})
            result = {'configured': True}
        elif args.command == 'accounts':
            result = client.accounts()
        else:
            if not args.alias:
                parser.error('Podaj alias konta.')
            result = client.begin(args.alias, reconnect=args.command == 'reconnect')
            print(json.dumps(result, ensure_ascii=False))
            webbrowser.open(result['verification_uri_complete'] if result.get('verification_uri_complete') else result['verification_uri'])
            while True:
                result = client.finish(args.alias)
                if result['status'] != 'pending':
                    break
                time.sleep(result['retry_after'])
    elif channel == 'sellasist':
        parser.add_argument('command', choices=('status', 'connect'))
        args = parser.parse_args(arguments)
        from oms.integrations.sellasist.core import Gateway
        gateway = Gateway()
        result = gateway.accounts() if args.command == 'status' else gateway.connect(getpass.getpass('Klucz API panelu ono-plus.sellasist.pl: ').strip())
    else:
        parser.add_argument('command', choices=('status', 'connect'))
        args = parser.parse_args(arguments)
        from oms.credentials import Vault
        from oms.integrations.chatwoot.client import Chatwoot, positive_id, validate_url
        if args.command == 'connect':
            config = {'base_url': validate_url(input('URL lokalnego Chatwoot (http://localhost:3001): ').strip()),
                      'account_id': positive_id(input('ID konta: ').strip()),
                      'api_token': getpass.getpass('Token API: ').strip()}
            if not config['api_token']:
                parser.error('Brak tokenu API.')
            vault = Vault('OMS-v2-Chatwoot-MCP')
            with vault.lock:
                vault.save(config)
        result = Chatwoot().connection()
    print(json.dumps(result, ensure_ascii=False, indent=2))
