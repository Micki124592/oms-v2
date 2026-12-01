"""Run the unit suite with real network transports and Windows credentials disabled."""
from contextlib import ExitStack
import ipaddress
import io
import json
import logging
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
import urllib.request
from urllib.parse import urlsplit

import httpx


def main():
    root = Path(__file__).resolve().parents[1]
    log_root = root / 'data' / 'checks'
    log_root.mkdir(parents=True, exist_ok=True)
    blocked = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def local(address):
        if not isinstance(address, tuple) or len(address) < 2:
            return False
        try:
            return ipaddress.ip_address(address[0]).is_loopback
        except ValueError:
            return False

    def deny(*args, **kwargs):
        blocked.append('real transport or credential backend')
        raise AssertionError('Offline tests: real network and Windows credential access are disabled.')

    def connect(sock, address):
        if not local(address):
            return deny()
        # Windows asyncio uses a loopback socketpair for its own event loop.
        return real_connect(sock, address)

    def connect_ex(sock, address):
        if not local(address):
            return deny()
        return real_connect_ex(sock, address)

    def getaddrinfo(host, *args, **kwargs):
        if host not in ('localhost', '127.0.0.1', '::1'):
            return deny()
        return real_getaddrinfo(host, *args, **kwargs)

    real_open = urllib.request.OpenerDirector.open

    def open_local(opener, request, *args, **kwargs):
        url = request if isinstance(request, str) else request.full_url
        if urlsplit(url).hostname != '127.0.0.1':
            return deny()
        return real_open(opener, request, *args, **kwargs)

    output = io.StringIO()
    # MockTransport still works; real HTTP transports never reach their sockets.
    with ExitStack() as stack:
        stack.enter_context(patch.object(socket.socket, 'connect', connect))
        stack.enter_context(patch.object(socket.socket, 'connect_ex', connect_ex))
        stack.enter_context(patch.object(socket, 'getaddrinfo', getaddrinfo))
        stack.enter_context(patch.object(httpx.HTTPTransport, 'handle_request', deny))
        stack.enter_context(patch.object(httpx.AsyncHTTPTransport, 'handle_async_request', deny))
        stack.enter_context(patch.object(urllib.request.OpenerDirector, 'open', open_local))
        stack.enter_context(patch('keyring.backends.Windows.WinVaultKeyring.get_password', deny))
        stack.enter_context(patch('keyring.backends.Windows.WinVaultKeyring.set_password', deny))
        stack.enter_context(patch('keyring.backends.Windows.WinVaultKeyring.delete_password', deny))
        logging.disable(logging.CRITICAL)
        suite = unittest.defaultTestLoader.discover(str(root / 'tests'), pattern='test_*.py', top_level_dir=str(root))
        result = unittest.TextTestRunner(stream=output, verbosity=1).run(suite)
        logging.disable(logging.NOTSET)
    (log_root / 'tests.log').write_text(output.getvalue(), encoding='utf-8')
    summary = {'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
               'skipped': len(result.skipped), 'blocked_real_access_attempts': len(blocked)}
    (log_root / 'tests-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary))
    if not result.wasSuccessful() or result.skipped:
        print(output.getvalue()[-10000:])
        raise SystemExit(1)


if __name__ == '__main__':
    main()
