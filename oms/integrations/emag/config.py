from oms.config import WORKSPACE, integration_data
from pathlib import Path
from oms.credentials import Vault

ROOT=WORKSPACE
DATA = integration_data('emag')
MARKETS={
    'ro':{'url':'https://marketplace-api.emag.ro/api-3','country':'Rumunia','currency':'RON','locale':'ro_RO'},
    'bg':{'url':'https://marketplace-api.emag.bg/api-3','country':'Bułgaria','currency':'EUR','locale':'bg_BG'},
    'hu':{'url':'https://marketplace-api.emag.hu/api-3','country':'Węgry','currency':'HUF','locale':'hu_HU'},
}


class Accounts:
    def __init__(self):self.vault=Vault('OMS-v2-eMAG-MCP')

    def get(self,market):
        if market not in MARKETS:raise ValueError('Rynek eMAG: ro, bg albo hu.')
        with self.vault.lock:account=self.vault.load().get('markets',{}).get(market)
        if not account:raise ValueError('Brak połączenia eMAG dla rynku '+market)
        return account

    def list(self):
        with self.vault.lock:accounts=self.vault.load().get('markets',{})
        return [{'market':m,**meta,'configured':m in accounts,
                 'credential_source':accounts.get(m,{}).get('credential_source')} for m,meta in MARKETS.items()]

    def import_existing(self):
        source=WORKSPACE / 'config' / 'imports' / 'emag.env'
        values={}
        for line in source.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip() or line.lstrip().startswith('#') or '=' not in line:continue
            k,v=line.split('=',1);values[k.strip()]=v.strip().strip('"').strip("'")
        if values.get('EMAG_BASE_URL',MARKETS['ro']['url']).rstrip('/')!=MARKETS['ro']['url']:
            raise ValueError('Nieoczekiwany adres w konfiguracji źródłowej eMAG.')
        accounts={}
        for market in MARKETS:
            prefix='EMAG_'+market.upper()
            username=values.get(prefix+'_USERNAME') or values.get('EMAG_USERNAME')
            password=values.get(prefix+'_PASSWORD') or values.get('EMAG_PASSWORD')
            if username and password:
                accounts[market]={'username':username,'password':password,
                                 'credential_source':prefix if values.get(prefix+'_USERNAME') else 'existing_shared_credentials'}
        if not accounts:raise ValueError('Brak danych eMAG w istniejącym projekcie.')
        with self.vault.lock:
            state=self.vault.load();state.setdefault('markets',{}).update(accounts);self.vault.save(state)
        return self.list()
