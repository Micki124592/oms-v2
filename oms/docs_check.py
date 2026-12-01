"""Offline check of short entry instructions and Markdown link targets."""
from pathlib import Path
import re
from urllib.parse import unquote
from oms.config import WORKSPACE


def check(root: Path = WORKSPACE) -> list[str]:
    errors = []
    documents = [root / 'AGENTS.md', root / 'README.md', *sorted((root / 'docs').rglob('*.md'))]
    for path in documents:
        if not path.is_file():
            errors.append(f'Brak pliku: {path.relative_to(root)}')
            continue
        content = path.read_text(encoding='utf-8')
        if path.name == 'AGENTS.md' and (len(content.splitlines()) > 200 or len(content.encode('utf-8')) > 12288):
            errors.append('AGENTS.md przekracza 200 linii lub 12 KiB.')
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', content):
            target = unquote(target.strip('<>').split('#', 1)[0])
            if not target or re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', target):
                continue
            if not (path.parent / target).exists():
                errors.append(f'{path.relative_to(root)}: brak celu {target}')
    return errors
