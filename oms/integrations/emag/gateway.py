import hashlib
import json
import mimetypes
import re
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import httpx
from filelock import FileLock
from jsonschema import Draft7Validator,RefResolver

from oms.integrations.empik.gateway import canonical,digest,local_id,save,timestamp
from .config import Accounts,DATA,MARKETS


class Registry:
    def __init__(self):
        self.data=json.loads((Path(__file__).parent/'registry.json').read_text(encoding='utf8'))
        self.operations=self.data['operations'];self.spec=self.data['spec']

    def operation(self,oid):
        if oid not in self.operations:raise ValueError('Nieznana operacja. Użyj emag_api_operations.')
        return self.operations[oid]

    def validate(self,schema,value,label):
        errors=list(Draft7Validator(schema,resolver=RefResolver.from_schema(self.spec)).iter_errors(value))
        if errors:
            raise ValueError(label+': '+json.dumps([{'path':'.'.join(map(str,e.path)),'rule':e.validator} for e in errors[:15]]))

    def list(self,search='',read_only=None):
        rows=[{k:o[k] for k in ['id','method','path','title','groups','read_only']} for o in self.operations.values()
              if search.casefold() in (o['id']+' '+o['path']+' '+o['title']).casefold()
              and (read_only is None or read_only==o['read_only'])]
        return {'version':self.data['version'],'source':self.data['source'],'count':len(rows),'operations':rows}

    def describe(self,oid):
        return {'operation':self.operation(oid),'schemas':self.spec['components'].get('schemas',{}),
                'note':'Niektóre ścieżki w źródłowej dokumentacji zawierają już /api-3. Serwer usuwa powtórzenie prefiksu.'}


def leaves(value):
    if isinstance(value,dict):return sum(leaves(v) for v in value.values())
    if isinstance(value,list):return sum(leaves(v) for v in value)
    return 1


class Gateway:
    def __init__(self,accounts=None,registry=None,root=DATA,transport=None):
        self.accounts=accounts or Accounts();self.registry=registry or Registry();self.root=Path(root);self.transport=transport

    def build(self,operation_id,market,body=None,path_params=None,query=None):
        op=self.registry.operation(operation_id);a=self.accounts.get(market)
        if market not in MARKETS:raise ValueError('Rynek eMAG: ro, bg albo hu.')
        path_params=dict(path_params or {});query=dict(query or {});path=op['path']
        for where,values in [('path',path_params),('query',query)]:
            definitions={p['name']:p for p in op['parameters'] if p['in']==where}
            if set(values)-set(definitions):raise ValueError('Nieznany parametr '+where)
            for name,p in definitions.items():
                if p.get('required') and name not in values:raise ValueError('Brak parametru '+name)
                if name in values:self.registry.validate(p['schema'],values[name],where+'.'+name)
        for key,value in path_params.items():
            value=str(value)
            if not value or value in {'.','..'} or any(c in value for c in '/\\?#%') or any(ord(c)<32 for c in value):
                raise ValueError('Nieprawidłowy parametr ścieżki.')
            path=path.replace('{'+key+'}',quote(value,safe=''))
        if '{' in path or not path.startswith('/') or path.startswith('//'):
            raise ValueError('Nieprawidłowa ścieżka API.')
        request_body=op['request_body']
        if request_body:
            if body is None and op['read_only']:body={}
            if request_body.get('required') and body is None:raise ValueError('Brak treści żądania.')
            schema=request_body['content'].get('application/json',{}).get('schema')
            if schema and body is not None:self.registry.validate(schema,body,'body')
        elif body is not None:raise ValueError('Operacja nie przyjmuje treści żądania.')
        if body is not None and leaves(body)>4000:
            raise ValueError('eMAG dopuszcza maksymalnie 4000 wartości wejściowych. Podziel paczkę.')
        return {'operation_id':operation_id,'market':market,'method':op['method'],'path':path,
                'body':body,'path_params':path_params,'query':query,
                'identity_fingerprint':hashlib.sha256(a['username'].casefold().encode()).hexdigest()}

    def _throttle(self,market):
        folder=self.root/'rate_limits';folder.mkdir(parents=True,exist_ok=True)
        path=folder/(market+'.json')
        with FileLock(str(folder/(market+'.lock'))):
            last=json.loads(path.read_text()).get('at',0) if path.exists() else 0
            delay=min(0.5,max(0,0.5-(time.time()-last)))
            if delay:time.sleep(delay)
            save(path,{'at':time.time()})

    def _send(self,request):
        market=request['market'];a=self.accounts.get(market)
        rebuilt=self.build(request['operation_id'],market,request['body'],request['path_params'],request['query'])
        if request!=rebuilt:raise ValueError('Plan nie odpowiada bieżącej konfiguracji i operacji.')
        self._throttle(market)
        params=[]
        for key,value in request['query'].items():
            params.extend((key,str(v).lower() if isinstance(v,bool) else str(v)) for v in (value if isinstance(value,list) else [value]))
        try:
            with httpx.Client(timeout=60,follow_redirects=False,transport=self.transport) as client:
                response=client.request(request['method'],MARKETS[market]['url']+request['path'],params=params,
                    auth=(a['username'],a['password']),json=request['body'] if request['body'] is not None else None)
        except httpx.RequestError:
            raise RuntimeError('Błąd połączenia z eMAG. Zapis może mieć nieznany wynik; nie ponawiaj automatycznie.') from None
        if response.is_redirect:raise RuntimeError('Zatrzymano przekierowanie API. Nie wysłano hasła na inny serwer.')
        return response

    def _receipt(self,response,request):
        rid=uuid.uuid4().hex;folder=self.root/'receipts';folder.mkdir(parents=True,exist_ok=True)
        result={'receipt_id':rid,'operation_id':request['operation_id'],'market':request['market'],
                'http_status':response.status_code,'transport_success':response.is_success,
                'at':timestamp(),'content_type':response.headers.get('content-type','')}
        for name in ['retry-after','x-ratelimit-limit-3second','x-ratelimit-remaining-3second']:
            if response.headers.get(name):result[name]=response.headers[name]
        try:
            data=response.json()
            password=self.accounts.get(request['market'])['password']
            def scrub(v):
                if isinstance(v,dict):return {k:'[REDACTED]' if k.casefold() in {'password','authorization'} else scrub(x) for k,x in v.items()}
                if isinstance(v,list):return [scrub(x) for x in v]
                if isinstance(v,str) and password:return v.replace(password,'[REDACTED]')
                return v
            data=scrub(data);result['data']=data
            result['business_success']=(response.is_success and data.get('isError') is False and not data.get('errors')) if isinstance(data,dict) and 'isError' in data else None
        except ValueError:
            ext=mimetypes.guess_extension(result['content_type'].split(';')[0]) or '.bin'
            path=folder/(rid+ext);path.write_bytes(response.content)
            result.update(file=str(path.resolve()),size_bytes=len(response.content))
        if not self.registry.operation(request['operation_id'])['read_only']:
            result['note']='Sprawdź wynik biznesowy i poszczególne pozycje. isError=true przy błędzie dokumentacji nie gwarantuje, że oferta nie została zapisana.'
        save(folder/(rid+'.json'),result)
        if len(canonical(result))>150_000:
            result={k:v for k,v in result.items() if k!='data'};result['response_file']=str((folder/(rid+'.json')).resolve())
        return result

    def read(self,operation_id,market,body=None,path_params=None,query=None):
        if not self.registry.operation(operation_id)['read_only']:
            raise ValueError('Ta operacja zmienia dane. Przygotuj plan zapisu.')
        request=self.build(operation_id,market,body,path_params,query)
        return self._receipt(self._send(request),request)

    def prepare(self,operation_id,market,body=None,path_params=None,query=None):
        if self.registry.operation(operation_id)['read_only']:raise ValueError('Dla odczytu użyj emag_api_read.')
        request=self.build(operation_id,market,body,path_params,query)
        pid=uuid.uuid4().hex;plan={'plan_id':pid,'at':timestamp(),'request':request,'sha256':digest(request),'status':'prepared_not_sent'}
        save(self.root/'plans'/(pid+'.json'),plan)
        return {**plan,'note':'Nie wysłano zmian. Wykonuj tylko w zakresie konkretnego polecenia użytkownika na wybranym rynku.'}

    def execute(self,plan_id):
        pid=local_id(plan_id);folder=self.root/'plans'
        with FileLock(str(folder/(pid+'.lock'))):
            plan=json.loads((folder/(pid+'.json')).read_text(encoding='utf8'));request=plan['request']
            if digest(request)!=plan['sha256']:raise ValueError('Plan został zmieniony.')
            if self.registry.operation(request['operation_id'])['read_only']:raise ValueError('Nieprawidłowy plan zapisu.')
            self.build(request['operation_id'],request['market'],request['body'],request['path_params'],request['query'])
            result_path=folder/(pid+'.result.json');attempt=folder/(pid+'.attempt.json')
            if result_path.exists():return {**json.loads(result_path.read_text(encoding='utf8')),'already_executed':True}
            if attempt.exists():raise RuntimeError('Nieznany wynik poprzedniej próby. Sprawdź eMAG przed ponowieniem.')
            save(attempt,{'at':timestamp(),'sha256':plan['sha256']})
            result=self._receipt(self._send(request),request);save(result_path,result);return result

    def read_all(self,operation_id,market,body=None,collection='results',max_pages=100):
        op=self.registry.operation(operation_id)
        if not op['read_only'] or op['method']!='POST':raise ValueError('Eksport stronicowany obsługuje odczyty POST.')
        if not 1<=max_pages<=1000:raise ValueError('max_pages 1–1000.')
        payload=dict(body or {});payload.setdefault('itemsPerPage',100);payload.setdefault('currentPage',1)
        if not 1<=payload['itemsPerPage']<=100:raise ValueError('itemsPerPage 1–100.')
        rows=[];receipts=[];seen=set();complete=False;started=time.monotonic()
        for _ in range(max_pages):
            result=self.read(operation_id,market,payload);receipts.append(result['receipt_id'])
            full=json.loads((self.root/'receipts'/(result['receipt_id']+'.json')).read_text(encoding='utf8'))
            if not full['transport_success'] or full.get('business_success') is False:break
            items=full.get('data')
            for field in collection.split('.'):
                if not isinstance(items,dict) or field not in items:raise ValueError('Brak wskazanej kolekcji w odpowiedzi.')
                items=items[field]
            if not isinstance(items,list):raise ValueError('Kolekcja nie jest listą.')
            hashed=digest(items)
            if items and hashed in seen:break
            seen.add(hashed);rows.extend(items)
            if len(items)<payload['itemsPerPage']:complete=True;break
            payload['currentPage']+=1
            if time.monotonic()-started>50:break
        eid=uuid.uuid4().hex;path=self.root/'exports'/(eid+'.json')
        save(path,{'market':market,'operation_id':operation_id,'items':rows,'receipts':receipts,'complete':complete,
                   'next_body':None if complete else payload})
        return {'file':str(path.resolve()),'count':len(rows),'pages':len(receipts),'complete':complete,'next_body':None if complete else payload}
