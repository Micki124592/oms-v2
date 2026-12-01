"""Start an outbound Quick Tunnel and retain its public hostname for Host validation."""
import re
import shutil
import subprocess
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from oms.config import existing_data
DATA = existing_data('remote-chat')

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    binary = shutil.which('cloudflared')
    if not binary:
        raise SystemExit('Nie znaleziono cloudflared.')
    process = subprocess.Popen([binary, 'tunnel', '--url', f"http://127.0.0.1:{int(os.environ.get('OMS_CHAT_PORT', '8795'))}",
        '--protocol', 'http2', '--no-autoupdate'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    (DATA / 'tunnel.pid').write_text(str(process.pid))
    try:
        with (DATA / 'tunnel.log').open('w', encoding='utf-8') as log:
            for raw in iter(process.stdout.readline, b''):
                line = raw.decode(errors='replace')
                log.write(line)
                log.flush()
                match = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', line)
                if match:
                    url = match.group()
                    temporary = DATA / 'public-url.tmp'
                    temporary.write_text(url)
                    temporary.replace(DATA / 'public-url.txt')
                    print(url, flush=True)
        raise SystemExit(process.wait())
    finally:
        if process.poll() is None:
            process.terminate()

if __name__ == '__main__':
    main()
