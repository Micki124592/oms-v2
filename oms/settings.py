from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from oms.config import WORKSPACE, existing_root, existing_data
import os
from typing import Mapping
TRUE_VALUES = {'1', 'true', 'yes', 'y', 'tak', 'on'}

def load_dotenv(path: Path=WORKSPACE / '.env') -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)

def env_bool(name: str, default: bool=False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in TRUE_VALUES

def env_int(name: str, default: int) -> int:
    value = os.getenv(name, '').strip()
    if not value:
        return default
    return int(value)

@dataclass(frozen=True)
class Settings:
    sellasist_api_base_url: str
    sellasist_api_key: str
    price_source: str
    include_archived: bool
    stock_max: int | None
    empik_api_base_url: str
    empik_api_key: str
    empik_shop_id: str
    empik_mapping_file: Path
    empik_import_file: Path
    empik_price_source: str
    empik_stock_max: int | None
    empik_default_product_id_type: str
    empik_default_state_code: str
    empik_default_leadtime_to_ship: str
    empik_default_logistic_class: str

    @classmethod
    def from_env(cls) -> 'Settings':
        load_dotenv(existing_root() / ".env")
        load_dotenv()
        stock_max_raw = os.getenv('SYNC_STOCK_MAX', '').strip()
        empik_stock_max_raw = os.getenv('EMPIK_STOCK_MAX', '').strip()
        return cls(sellasist_api_base_url=os.getenv('SELLASIST_API_BASE_URL', '').rstrip('/'), sellasist_api_key=os.getenv('SELLASIST_API_KEY', ''), price_source=os.getenv('SYNC_PRICE_SOURCE', 'effective').strip().lower(), include_archived=env_bool('SYNC_INCLUDE_ARCHIVED', default=False), stock_max=int(stock_max_raw) if stock_max_raw else None, empik_api_base_url=os.getenv('EMPIK_API_BASE_URL', 'https://marketplace.empik.com/api').rstrip('/'), empik_api_key=os.getenv('EMPIK_API_KEY', ''), empik_shop_id=os.getenv('EMPIK_SHOP_ID', ''), empik_mapping_file=existing_root() / Path(os.getenv('EMPIK_MAPPING_FILE', str(existing_data('empik_mapping.csv')))), empik_import_file=Path(os.getenv('EMPIK_IMPORT_FILE', 'data/empik_offer_import.csv')), empik_price_source=os.getenv('EMPIK_PRICE_SOURCE', 'effective').strip().lower(), empik_stock_max=int(empik_stock_max_raw) if empik_stock_max_raw else None, empik_default_product_id_type=os.getenv('EMPIK_DEFAULT_PRODUCT_ID_TYPE', 'EAN'), empik_default_state_code=os.getenv('EMPIK_DEFAULT_STATE_CODE', '11'), empik_default_leadtime_to_ship=os.getenv('EMPIK_DEFAULT_LEADTIME_TO_SHIP', '2'), empik_default_logistic_class=os.getenv('EMPIK_DEFAULT_LOGISTIC_CLASS', ''))

    def require_sellasist(self) -> None:
        missing = []
        if not self.sellasist_api_base_url:
            missing.append('SELLASIST_API_BASE_URL')
        if not self.sellasist_api_key:
            missing.append('SELLASIST_API_KEY')
        if missing:
            raise ValueError(f"Brak wymaganych zmiennych: {', '.join(missing)}")

    def require_empik(self) -> None:
        missing = []
        if not self.empik_api_base_url:
            missing.append('EMPIK_API_BASE_URL')
        if not self.empik_api_key:
            missing.append('EMPIK_API_KEY')
        if missing:
            raise ValueError(f"Brak wymaganych zmiennych: {', '.join(missing)}")

def update_dotenv(updates: Mapping[str, str], path: Path=WORKSPACE / '.env') -> None:
    lines = path.read_text(encoding='utf-8-sig').splitlines() if path.exists() else []
    remaining = dict(updates)
    rewritten: list[str] = []
    for line in lines:
        if not line.strip() or line.lstrip().startswith('#') or '=' not in line:
            rewritten.append(line)
            continue
        key, _ = line.split('=', 1)
        key = key.strip()
        if key in remaining:
            rewritten.append(f'{key}={remaining.pop(key)}')
        else:
            rewritten.append(line)
    for key, value in remaining.items():
        rewritten.append(f'{key}={value}')
    path.write_text('\n'.join(rewritten) + '\n', encoding='utf-8')
