"""Download the official stable Windows package; verify GitHub's SHA-256."""
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile


def main():
    root = Path(__file__).resolve().parents[1]
    directory = root / 'data/admin-panel/runtime/herdr'
    metadata = json.load(urllib.request.urlopen(urllib.request.Request(
        'https://api.github.com/repos/herdrdev/herdr/releases/latest',
        headers={'User-Agent': 'OMS-Control-installer'}), timeout=30))
    asset = next(a for a in metadata['assets'] if a['name'] == 'herdr-windows-x86_64.zip')
    if directory.exists() and (directory / 'herdr.exe').exists():
        raise SystemExit('Herdr jest już zainstalowany lokalnie. Nie zastąpiono działającego wydania.')
    raw = urllib.request.urlopen(asset['browser_download_url'], timeout=90).read()
    digest = hashlib.sha256(raw).hexdigest()
    if asset.get('digest') != 'sha256:' + digest:
        raise SystemExit('Nieprawidłowa suma SHA-256; nie zainstalowano plików.')
    directory.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for entry in archive.infolist():
            if not (directory / entry.filename).resolve().is_relative_to(directory.resolve()):
                raise SystemExit('Odrzucono niebezpieczną ścieżkę archiwum.')
        archive.extractall(directory)
    (directory / 'release.json').write_text(json.dumps({'version': metadata['tag_name'],
        'url': asset['browser_download_url'], 'sha256': digest}), encoding='utf-8')
    print('Zainstalowano zweryfikowane wydanie Herdr:', metadata['tag_name'])


if __name__ == '__main__':
    main()
