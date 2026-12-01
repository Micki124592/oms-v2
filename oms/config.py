"""Locations and registered integrations for a standalone OMS installation."""
import os
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
CHANNELS = ('allegro', 'empik', 'aliexpress', 'emag', 'erli', 'mediaexpert', 'vonhalsky', 'sellasist', 'chatwoot', 'temu', 'kaufland')


def select_channels(value: str) -> tuple[str, ...]:
    values = tuple(dict.fromkeys(part.strip() for part in value.split(',') if part.strip()))
    unknown = set(values) - set(CHANNELS)
    if not values or unknown:
        raise ValueError('Podaj kanały z listy: ' + ', '.join(CHANNELS))
    return values


def legacy_workspace():
    """Find an explicitly configured or adjacent installation on this computer."""
    configured = os.environ.get('OMS_LEGACY_ROOT')
    candidate = Path(configured).expanduser().resolve() if configured else WORKSPACE.parent / 'OMS'
    if candidate == WORKSPACE or not (candidate / 'allegro_mcp' / 'core.py').is_file():
        if configured:
            raise ValueError('OMS_LEGACY_ROOT nie wskazuje poprzedniego OMS.')
        return None
    return candidate


def existing_root(workspace=WORKSPACE):
    if workspace.resolve() == WORKSPACE:
        return legacy_workspace() or workspace
    return workspace


def existing_data(*parts, workspace=WORKSPACE):
    return existing_root(workspace).joinpath('data', *parts)


def integration_data(name):
    previous = legacy_workspace()
    if previous:
        return previous / 'data' / (name + '_mcp')
    return WORKSPACE / 'data' / name
