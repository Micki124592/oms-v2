from oms.config import WORKSPACE, integration_data
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlencode, urlsplit, parse_qs

import httpx
from filelock import FileLock

from oms.credentials import Vault
from oms.integrations.empik.gateway import canonical, digest, local_id, save, timestamp

ROOT=WORKSPACE
DATA = integration_data('aliexpress')
LEGACY=WORKSPACE / 'config' / 'imports' / 'aliexpress'
HOST='https://api-sg.aliexpress.com'
SYSTEM={'method','app_key','app_secret','access_token','session','refresh_token','timestamp','format','simplify','sign_method','sign','code'}
METHODS={
    'aliexpress.solution.product.list.get':{'mode':'read','title':'Lista produktów sprzedawcy','required':['aeop_a_e_product_list_query']},
    'aliexpress.solution.product.info.get':{'mode':'read','title':'Szczegóły produktu i SKU','required':['product_id']},
    'aliexpress.solution.batch.product.price.update':{'mode':'write','title':'Aktualizacja cen SKU','required':['mutiple_product_update_list']},
    'aliexpress.solution.batch.product.inventory.update':{'mode':'write','title':'Aktualizacja stanów SKU','required':['mutiple_product_update_list']},
    'aliexpress.solution.product.edit':{'mode':'write','title':'Edycja produktu — parametry według dokumentacji AliExpress','required':['product_id']},
    'aliexpress.solution.order.get':{'mode':'read','title':'Lista zamówień; parametry current_page i page_size w aktualnym /sync','required':['current_page','page_size']},
    'aliexpress.solution.order.info.get':{'mode':'read','title':'Szczegóły zamówienia; obiekt param1 z order_id','required':['param1']},
    'aliexpress.solution.merchant.profile.get':{'mode':'read','title':'Profil sprzedawcy','required':[]},
    'aliexpress.issue.issuelist.get':{'mode':'read','title':'Lista sporów i zwrotów (query_dto)','required':['query_dto']},
    'aliexpress.issue.detail.get':{'mode':'read','title':'Szczegóły sporu/zwrotu (issue_id, buyer_login_id)','required':['issue_id','buyer_login_id']},
}


def signature(params, secret, api_path=''):
    values={k:str(v) for k,v in params.items() if k!='sign' and v is not None and str(v)!=''}
    payload=api_path+''.join(k+values[k] for k in sorted(values))
    return hmac.new(secret.encode(),payload.encode(),hashlib.sha256).hexdigest().upper()


def method_valid(method):
    if re.fullmatch(r'aliexpress\.[a-zA-Z0-9_.]+',method):return method
    if re.fullmatch(r'/?aliexpress(?:/[a-zA-Z0-9_-]+)+',method):return method
    raise ValueError('Dozwolona jest nazwa metody aliexpress.* lub ścieżka /aliexpress/...')


class Accounts:
    def __init__(self):
        self.vault=Vault('OMS-v2-AliExpress-MCP')

    def get(self, alias='aliexpress'):
        with self.vault.lock:
            value=self.vault.load().get('accounts',{}).get(alias)
        if not value:raise ValueError('Brak konta. Uruchom python -m oms configure aliexpress import-config.')
        return value

    def list(self):
        with self.vault.lock:
            accounts=self.vault.load().get('accounts',{})
        return [{'alias':alias,'configured':bool(a.get('access_token')),'user_nick':a.get('user_nick'),
                 'user_id':a.get('user_id'),'shop_id':a.get('shop_id'),'shop_name':a.get('shop_name'),'expires_at':a.get('expires_at'),
                 'refresh_available':bool(a.get('refresh_token'))} for alias,a in accounts.items()]

    def import_existing(self):
        values={}
        for line in (LEGACY/'.env').read_text(encoding='utf-8-sig').splitlines():
            if not line.strip() or line.lstrip().startswith('#') or '=' not in line:continue
            k,v=line.split('=',1);values[k.strip()]=v.strip().strip('"').strip("'")
        fields={'app_key':'ALIEXPRESS_APP_KEY','app_secret':'ALIEXPRESS_APP_SECRET','access_token':'ALIEXPRESS_SESSION',
                'refresh_token':'ALIEXPRESS_REFRESH_TOKEN','redirect_uri':'ALIEXPRESS_REDIRECT_URI'}
        account={k:values.get(v,'') for k,v in fields.items()}
        if any(not account[k] or account[k].startswith('uzupelnij') for k in ['app_key','app_secret','access_token']):
            raise ValueError('Niekompletne dane AliExpress w istniejącym projekcie.')
        if values.get('ALIEXPRESS_API_URL',HOST+'/sync')!=HOST+'/sync':
            raise ValueError('Istniejąca konfiguracja wskazuje inny adres API. Nie przeniesiono sekretów.')
        expiry=values.get('ALIEXPRESS_TOKEN_EXPIRES_AT','')
        # Legacy file sometimes stores a relative TTL here, without issuance date.
        # Do not turn that ambiguous number into a fabricated expiration time.
        account['expires_at']=None
        if expiry.isdigit() and int(expiry)>1_000_000_000:
            account['expires_at']=int(expiry)/(1000 if int(expiry)>100_000_000_000 else 1)
        with self.vault.lock:
            state=self.vault.load()
            if 'aliexpress' in state.get('accounts',{}):
                raise ValueError('Konto już istnieje w MCP. Nie nadpisano nowszych tokenów starym plikiem.')
            state.setdefault('accounts',{})['aliexpress']=account
            self.vault.save(state)
        return self.list()

    def save_token(self, alias, response):
        with self.vault.lock:
            state=self.vault.load();account=state['accounts'][alias]
            uid=response.get('user_id')
            if account.get('user_id') and uid and str(account['user_id'])!=str(uid):
                raise ValueError('Nowy token należy do innego konta; nie zastąpiono połączenia.')
            account['access_token']=response['access_token']
            account['refresh_token']=response.get('refresh_token') or account.get('refresh_token','')
            account['user_id']=uid or account.get('user_id')
            account['user_nick']=response.get('account') or response.get('user_nick') or account.get('user_nick')
            expires=response.get('expire_time')
            if expires and str(expires).isdigit():
                account['expires_at']=float(expires)/(1000 if float(expires)>100_000_000_000 else 1)
            elif response.get('expires_in'):
                value=float(response['expires_in'])
                account['expires_at']=value/1000 if value>100_000_000_000 else value if value>1_000_000_000 else time.time()+value
            else:account['expires_at']=None
            self.vault.save(state)

    def save_profile(self, alias, profile):
        with self.vault.lock:
            state=self.vault.load();account=state['accounts'][alias]
            if account.get('shop_id') and str(account['shop_id'])!=str(profile.get('shop_id')):
                raise ValueError('Odczytano inne konto AliExpress niż poprzednio.')
            for key in ['shop_id','shop_name','merchant_login_id']:
                if profile.get(key):account[key]=profile[key]
            account['user_nick']=profile.get('merchant_login_id') or account.get('user_nick')
            self.vault.save(state)


class Gateway:
    def __init__(self,accounts=None,root=DATA,transport=None):
        self.accounts=accounts or Accounts();self.root=Path(root);self.transport=transport

    @staticmethod
    def error(data):
        if not isinstance(data,dict):return None
        if data.get('error_response'):return data['error_response']
        if data.get('error'):return data
        if data.get('code') not in (None,0,'0','200',200) and 'access_token' not in data:return data
        return None

    @staticmethod
    def redact(value,account):
        if isinstance(value,dict):
            return {k:'[REDACTED]' if k.lower() in {'app_secret','access_token','session','refresh_token','sign'} else Gateway.redact(v,account)
                    for k,v in value.items()}
        if isinstance(value,list):return [Gateway.redact(v,account) for v in value]
        if isinstance(value,str):
            for key in ['app_secret','access_token','refresh_token']:
                secret=account.get(key,'')
                if secret:value=value.replace(secret,'[REDACTED]')
        return value

    def _send(self,method,params,account,auth_path=None):
        values={'app_key':account['app_key'],'timestamp':str(int(time.time()*1000)),'sign_method':'sha256'}
        if auth_path:
            values.update(params);path='/rest'+auth_path;sign_path=auth_path
        else:
            method_valid(method)
            values.update({'access_token':account['access_token'],'format':'json','simplify':'true'})
            if method.startswith('/'):
                path='/rest'+method;sign_path=method
            else:
                path='/sync';sign_path='';values['method']=method
            values.update(params)
        values['sign']=signature(values,account['app_secret'],sign_path)
        try:
            with httpx.Client(timeout=60,follow_redirects=False,transport=self.transport) as client:
                response=client.post(HOST+path,data=values,headers={'Accept':'application/json'})
        except httpx.RequestError:
            raise RuntimeError('Błąd połączenia z AliExpress. Nie ponawiaj automatycznie operacji zapisu.') from None
        if response.is_redirect:raise RuntimeError('Zatrzymano przekierowanie API AliExpress.')
        try:data=response.json()
        except ValueError:raise RuntimeError(f'AliExpress HTTP {response.status_code}: odpowiedź nie jest JSON.') from None
        return response.status_code,data

    def refresh(self,account='aliexpress'):
        self.root.mkdir(parents=True,exist_ok=True)
        with FileLock(str(self.root/'refresh.lock')):
            a=self.accounts.get(account)
            if not a.get('refresh_token'):raise ValueError('Brak refresh tokenu; wymagana ponowna autoryzacja.')
            status,data=self._send(None,{'refresh_token':a['refresh_token']},a,auth_path='/auth/token/refresh')
            if status!=200 or self.error(data) or not data.get('access_token'):
                return {'success':False,'http_status':status,'error':self.redact(data,a),'reauthorization_required':True}
            self.accounts.save_token(account,data)
            return {'success':True,'account':account,'accounts':self.accounts.list()}

    def connect(self,account='aliexpress'):
        a=self.accounts.get(account)
        redirect=urlsplit(a.get('redirect_uri',''))
        if redirect.scheme!='https' or not redirect.hostname or redirect.username or redirect.password or redirect.fragment:
            raise ValueError('Brak poprawnego zarejestrowanego adresu callback HTTPS.')
        state=secrets.token_urlsafe(32)
        with self.accounts.vault.lock:
            value=self.accounts.vault.load()
            value['accounts'][account]['pending_auth']={'state':state,'expires_at':time.time()+1800}
            self.accounts.vault.save(value)
        query={'response_type':'code','force_auth':'true','client_id':a['app_key'],'redirect_uri':a['redirect_uri'],'state':state}
        return {'authorization_url':HOST+'/oauth/authorize?'+urlencode(query),'expires_in':1800,
                'instruction':'Zaloguj właściwego sprzedawcę, zatwierdź dostęp i przekaż pełny adres przekierowania do aliexpress_complete_connection.'}

    def complete_connection(self,callback_url,account='aliexpress'):
        self.root.mkdir(parents=True,exist_ok=True)
        with FileLock(str(self.root/'oauth.lock')):
            a=self.accounts.get(account);pending=a.get('pending_auth') or {}
            expected=urlsplit(a.get('redirect_uri',''));got=urlsplit(callback_url)
            if (got.scheme,got.netloc,got.path)!=(expected.scheme,expected.netloc,expected.path):
                raise ValueError('Adres przekierowania nie odpowiada konfiguracji aplikacji.')
            params=parse_qs(got.query)
            if pending.get('expires_at',0)<time.time() or params.get('state')!=[pending.get('state')]:
                raise ValueError('Nieprawidłowy lub wygasły state. Rozpocznij logowanie ponownie.')
            codes=params.get('code',[])
            if len(codes)!=1 or not codes[0]:raise ValueError('Brak pojedynczego kodu autoryzacji.')
            status,data=self._send(None,{'code':codes[0]},a,auth_path='/auth/token/create')
            if status!=200 or self.error(data) or not data.get('access_token'):
                return {'success':False,'http_status':status,'error':self.redact(data,a)}
            candidate={**a,'access_token':data['access_token']}
            code,profile=self._send('aliexpress.solution.merchant.profile.get',{},candidate)
            profile=profile.get('aliexpress_solution_merchant_profile_get_response',profile)
            if code!=200 or self.error(profile) or not profile.get('shop_id'):
                raise ValueError('Nie udało się potwierdzić sklepu. Zachowano poprzednie połączenie.')
            if a.get('shop_id') and str(a['shop_id'])!=str(profile['shop_id']):
                raise ValueError('Zatwierdzono inny sklep AliExpress. Zachowano poprzednie połączenie.')
            self.accounts.save_token(account,data)
            self.accounts.save_profile(account,profile)
            with self.accounts.vault.lock:
                value=self.accounts.vault.load();value['accounts'][account].pop('pending_auth',None);self.accounts.vault.save(value)
            return {'success':True,'accounts':self.accounts.list()}

    def request(self,method,params=None,account='aliexpress',allow_refresh=False):
        method_valid(method);params=dict(params or {})
        if set(params)&SYSTEM:raise ValueError('Parametry systemowe i poświadczenia są ustawiane przez serwer.')
        for key in params:
            if not re.fullmatch(r'[a-zA-Z0-9_]+',key):raise ValueError('Nieprawidłowa nazwa parametru API.')
        for key in METHODS.get(method,{}).get('required',[]):
            if key not in params:raise ValueError('Brak parametru: '+key)
        wire={k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(dict,list)) else str(v).lower() if isinstance(v,bool) else str(v)
              for k,v in params.items() if v is not None}
        a=self.accounts.get(account)
        if a.get('expires_at') and a['expires_at']<time.time()+60:
            refreshed=self.refresh(account)
            if not refreshed['success']:return refreshed
            a=self.accounts.get(account)
        status,data=self._send(method,wire,a)
        error=self.error(data)
        if allow_refresh and error:
            code=str(error.get('code','')) if isinstance(error,dict) else ''
            if code in {'27','IllegalAccessToken','InvalidAccessToken','InvalidSession','SessionExpired'}:
                renewed=self.refresh(account)
                if renewed['success']:
                    a=self.accounts.get(account);status,data=self._send(method,wire,a);error=self.error(data)
        rid=uuid.uuid4().hex
        unwrapped=data.get(method.replace('.','_')+'_response',data) if isinstance(data,dict) else {}
        business=(unwrapped or {}).get('result',{}) if isinstance(unwrapped,dict) else {}
        business_success=business.get('success') if isinstance(business,dict) else None
        if method=='aliexpress.solution.merchant.profile.get' and not error and isinstance(unwrapped,dict) and unwrapped.get('shop_id'):
            self.accounts.save_profile(account,unwrapped)
        result={'receipt_id':rid,'method':method,'account':account,'http_status':status,
                'transport_success':200<=status<300,'api_error':bool(error),'business_success':business_success,'data':self.redact(data,a),'at':timestamp(),
                'note':'Sprawdź wynik biznesowy w data/result; HTTP 200 nie dowodzi wykonania aktualizacji.'}
        save(self.root/'receipts'/(rid+'.json'),result)
        if len(canonical(result))>150_000:
            result={k:v for k,v in result.items() if k!='data'}
            result['response_file']=str((self.root/'receipts'/(rid+'.json')).resolve())
        return result

    def read(self,method,params=None,account='aliexpress'):
        if METHODS.get(method,{}).get('mode')!='read':
            raise ValueError('Metoda nie jest na zweryfikowanej liście odczytu. Użyj przygotowania operacji.')
        return self.request(method,params,account,allow_refresh=True)

    def products(self,page=1,page_size=50,product_status_type='onSelling',sku_code=None,account='aliexpress'):
        if page<1 or not 1<=page_size<=100:raise ValueError('page >= 1, page_size 1–100.')
        query={'current_page':page,'page_size':page_size,'product_status_type':product_status_type}
        if sku_code:query['sku_code']=sku_code
        return self.read('aliexpress.solution.product.list.get',{'aeop_a_e_product_list_query':query},account)

    def product(self,product_id,account='aliexpress'):
        if not str(product_id).isdigit():raise ValueError('Nieprawidłowy identyfikator produktu.')
        return self.read('aliexpress.solution.product.info.get',{'product_id':str(product_id)},account)

    def orders(self,page=1,page_size=20,filters=None,account='aliexpress'):
        if page<1 or not 1<=page_size<=100:raise ValueError('page >= 1, page_size 1–100.')
        params={**(filters or {}),'current_page':page,'page_size':page_size}
        if not params.get('create_date_start') and not params.get('modified_date_start'):
            params['create_date_start']=(datetime.now(ZoneInfo('America/Los_Angeles'))-timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
        return self.read('aliexpress.solution.order.get',params,account)

    def prepare(self,method,params,account='aliexpress'):
        method_valid(method)
        if set(params)&SYSTEM:raise ValueError('Nie wolno ustawiać parametrów systemowych.')
        self.accounts.get(account)
        for key in METHODS.get(method,{}).get('required',[]):
            if key not in params:raise ValueError('Brak parametru: '+key)
        request={'method':method,'params':params,'account':account}
        pid=uuid.uuid4().hex
        result={'plan_id':pid,'request':request,'sha256':digest(request),'status':'prepared_not_sent','at':timestamp(),
                'known_method':method in METHODS,'note':'Nie wysłano zmian. Metody spoza katalogu wymagają sprawdzenia dokumentacji i uprawnień aplikacji.'}
        save(self.root/'plans'/(pid+'.json'),result)
        return result

    def execute(self,plan_id):
        pid=local_id(plan_id);folder=self.root/'plans'
        with FileLock(str(folder/(pid+'.lock'))):
            plan=json.loads((folder/(pid+'.json')).read_text(encoding='utf8'));request=plan['request']
            if digest(request)!=plan['sha256']:raise ValueError('Plan został zmieniony.')
            result_path=folder/(pid+'.result.json');attempt=folder/(pid+'.attempt.json')
            if result_path.exists():return {**json.loads(result_path.read_text(encoding='utf8')),'already_executed':True}
            if attempt.exists():raise RuntimeError('Nieznany wynik poprzedniej próby. Sprawdź AliExpress przed ponowieniem.')
            save(attempt,{'at':timestamp(),'sha256':plan['sha256']})
            result=self.request(**request)
            save(result_path,result)
            return result
