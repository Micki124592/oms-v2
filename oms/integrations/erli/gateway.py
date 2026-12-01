import hashlib

import json

import mimetypes

import time

import uuid

from pathlib import Path

from urllib.parse import quote



import httpx

from filelock import FileLock

from jsonschema import Draft7Validator,RefResolver



from oms.integrations.empik.gateway import canonical,digest,local_id,save,timestamp

from .config import Accounts,DATA,BASE_URL





def validation_schema(value):

    # Erli uses the nonstandard JSON Schema type "date" in campaign queries.

    if isinstance(value,list):return [validation_schema(v) for v in value]

    if isinstance(value,dict):

        result={k:validation_schema(v) for k,v in value.items()}

        if result.get('type')=='date':result.update(type='string',format='date')

        return result

    return value





class Registry:

    def __init__(self):

        self.data=json.loads((Path(__file__).parent/'registry.json').read_text(encoding='utf8'))

        self.operations=self.data['operations'];self.spec=self.data['spec']

        self.validation_spec=validation_schema(self.spec)



    def operation(self,oid):

        if oid not in self.operations:raise ValueError('Nieznana operacja. Użyj erli_api_operations.')

        return self.operations[oid]



    def validate(self,schema,value,label):

        errors=list(Draft7Validator(validation_schema(schema),resolver=RefResolver.from_schema(self.validation_spec)).iter_errors(value))

        if errors:

            raise ValueError(label+': '+json.dumps([{'path':'.'.join(map(str,e.path)),'rule':e.validator} for e in errors[:15]]))



    def list(self,search='',read_only=None):

        rows=[{k:o[k] for k in ['id','method','path','title','groups','read_only','deprecated']} for o in self.operations.values()

              if search.casefold() in (o['id']+' '+o['path']+' '+o['title']).casefold()

              and (read_only is None or read_only==o['read_only'])]

        return {'version':self.data['version'],'source':self.data['source'],'count':len(rows),'operations':rows}



    def describe(self,oid):

        return {'operation':self.operation(oid),'schemas':self.spec['components'].get('schemas',{}),

                'note':'Katalog oficjalnego API Erli. Dostęp zależy od zakresów klucza i rynków sklepu.'}





class Gateway:

    def __init__(self,accounts=None,registry=None,root=DATA,transport=None):

        self.accounts=accounts or Accounts();self.registry=registry or Registry();self.root=Path(root);self.transport=transport



    def build(self,operation_id,account,body=None,path_params=None,query=None,headers=None):

        op=self.registry.operation(operation_id);a=self.accounts.get(account)

        path_params=dict(path_params or {});query=dict(query or {});headers=dict(headers or {});path=op['path']

        for where,values in [('path',path_params),('query',query),('header',headers)]:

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

        return {'operation_id':operation_id,'account':account,'method':op['method'],'path':path,

                'body':body,'path_params':path_params,'query':query,'headers':headers,

                'identity_fingerprint':hashlib.sha256(a['api_key'].encode()).hexdigest()}



    def _throttle(self,account):

        folder=self.root/'rate_limits';folder.mkdir(parents=True,exist_ok=True)

        path=folder/(account+'.json')

        with FileLock(str(folder/(account+'.lock'))):

            last=json.loads(path.read_text()).get('at',0) if path.exists() else 0

            delay=min(1.0,max(0,1.0-(time.time()-last)))

            if delay:time.sleep(delay)

            save(path,{'at':time.time()})



    def _send(self,request):

        account=request['account'];a=self.accounts.get(account)

        rebuilt=self.build(request['operation_id'],account,request['body'],request['path_params'],request['query'],request['headers'])

        if request!=rebuilt:raise ValueError('Plan nie odpowiada bieżącej konfiguracji i operacji.')

        self._throttle(account)

        params=[]

        for key,value in request['query'].items():

            params.extend((key,str(v).lower() if isinstance(v,bool) else str(v)) for v in (value if isinstance(value,list) else [value]))

        try:

            with httpx.Client(timeout=60,follow_redirects=False,transport=self.transport) as client:

                response=client.request(request['method'],BASE_URL+request['path'],params=params,

                    headers={'Authorization':'Bearer '+a['api_key'],'User-Agent':'OMS-v2-Erli-MCP/1.0',**request['headers']},json=request['body'] if request['body'] is not None else None)

        except httpx.RequestError:

            raise RuntimeError('Błąd połączenia z Erli. Zapis może mieć nieznany wynik; nie ponawiaj automatycznie.') from None

        if response.is_redirect:raise RuntimeError('Zatrzymano przekierowanie API. Nie wysłano hasła na inny serwer.')

        return response



    def _receipt(self,response,request):

        rid=uuid.uuid4().hex;folder=self.root/'receipts';folder.mkdir(parents=True,exist_ok=True)

        result={'receipt_id':rid,'operation_id':request['operation_id'],'account':request['account'],

                'http_status':response.status_code,'transport_success':response.is_success,

                'at':timestamp(),'content_type':response.headers.get('content-type','')}

        for name in ['retry-after','x-ratelimit-limit-3second','x-ratelimit-remaining-3second']:

            if response.headers.get(name):result[name]=response.headers[name]

        try:

            data=response.json()

            password=self.accounts.get(request['account'])['api_key']

            def scrub(v):

                if isinstance(v,dict):return {k:'[REDACTED]' if k.casefold() in {'password','authorization','api_key','accesstoken','token'} else scrub(x) for k,x in v.items()}

                if isinstance(v,list):return [scrub(x) for x in v]

                if isinstance(v,str) and password:return v.replace(password,'[REDACTED]')

                return v

            data=scrub(data);result['data']=data

            # HTTP acceptance alone is not proof that all requested fields changed.

            result['business_success']=False if not response.is_success else None

            if response.is_success and request['operation_id']=='get_me' and isinstance(data,dict) and 'id' in data:

                self.accounts.remember_shop(request['account'],data)

        except ValueError:

            ext=mimetypes.guess_extension(result['content_type'].split(';')[0]) or '.bin'

            path=folder/(rid+ext);path.write_bytes(response.content)

            result.update(file=str(path.resolve()),size_bytes=len(response.content))

        if not self.registry.operation(request['operation_id'])['read_only']:

            result['note']='Sprawdź odpowiedź i stan danych. Zamrożone pola lub cena w promocji mogą nie zostać zmienione mimo przyjęcia żądania.'

        save(folder/(rid+'.json'),result)

        if len(canonical(result))>150_000:

            result={k:v for k,v in result.items() if k!='data'};result['response_file']=str((folder/(rid+'.json')).resolve())

        return result



    def read(self,operation_id,account,body=None,path_params=None,query=None,headers=None):

        if not self.registry.operation(operation_id)['read_only']:

            raise ValueError('Ta operacja zmienia dane. Przygotuj plan zapisu.')

        request=self.build(operation_id,account,body,path_params,query,headers)

        return self._receipt(self._send(request),request)



    def prepare(self,operation_id,account,body=None,path_params=None,query=None,headers=None):

        if self.registry.operation(operation_id)['read_only']:raise ValueError('Dla odczytu użyj erli_api_read.')

        request=self.build(operation_id,account,body,path_params,query,headers)

        pid=uuid.uuid4().hex;plan={'plan_id':pid,'at':timestamp(),'request':request,'sha256':digest(request),'status':'prepared_not_sent'}

        save(self.root/'plans'/(pid+'.json'),plan)

        return {**plan,'note':'Nie wysłano zmian. Wykonuj tylko w zakresie konkretnego polecenia użytkownika na wybranym koncie.'}



    def execute(self,plan_id):

        pid=local_id(plan_id);folder=self.root/'plans'

        with FileLock(str(folder/(pid+'.lock'))):

            plan=json.loads((folder/(pid+'.json')).read_text(encoding='utf8'));request=plan['request']

            if digest(request)!=plan['sha256']:raise ValueError('Plan został zmieniony.')

            if self.registry.operation(request['operation_id'])['read_only']:raise ValueError('Nieprawidłowy plan zapisu.')

            self.build(request['operation_id'],request['account'],request['body'],request['path_params'],request['query'],request['headers'])

            result_path=folder/(pid+'.result.json');attempt=folder/(pid+'.attempt.json')

            if result_path.exists():return {**json.loads(result_path.read_text(encoding='utf8')),'already_executed':True}

            if attempt.exists():raise RuntimeError('Nieznany wynik poprzedniej próby. Sprawdź Erli przed ponowieniem.')

            save(attempt,{'at':timestamp(),'sha256':plan['sha256']})

            result=self._receipt(self._send(request),request);save(result_path,result);return result



    def read_all(self,operation_id,account,body=None,max_pages=100,headers=None):

        modes={'post_products_search':('externalId','ASC'),

               'post_orders_search':('updated','ASC'),

               'post_billing_company_entries':('id','DESC'),

               'post_billing_entries':('id','DESC')}

        if operation_id not in modes:

            raise ValueError('Eksport automatyczny obsługuje produkty, zamówienia i wpisy rozliczeń. Pozostałe odczyty: erli_api_read.')

        if not 1<=max_pages<=1000:raise ValueError('max_pages 1–1000.')

        payload=json.loads(json.dumps(body or {}));pagination=payload.setdefault('pagination',{})

        field,order=modes[operation_id]

        if pagination.get('sortField',field)!=field or pagination.get('order',order)!=order:

            raise ValueError('Eksport wymaga stabilnego sortowania: '+field+' '+order)

        pagination.update(sortField=field,order=order)

        pagination.setdefault('limit',100)

        if not isinstance(pagination['limit'],int) or not 1<=pagination['limit']<=200:

            raise ValueError('Limit eksportu: 1–200.')

        if operation_id=='post_products_search' and 'fields' in payload and 'externalId' not in payload['fields']:

            payload['fields'].append('externalId')

        rows=[];receipts=[];complete=False;seen=set();started=time.monotonic();reason='page_limit'

        for _ in range(max_pages):

            result=self.read(operation_id,account,payload,headers=headers);receipts.append(result['receipt_id'])

            full=json.loads((self.root/'receipts'/(result['receipt_id']+'.json')).read_text(encoding='utf8'))

            if not full['transport_success']:

                reason='api_error';break

            items=full.get('data')

            if not isinstance(items,list):

                reason='unexpected_response';break

            if not items:

                complete=True;reason='end';break

            hashed=digest(items)

            if hashed in seen:

                reason='repeated_page';break

            seen.add(hashed);rows.extend(items)

            cursor=items[-1].get('cursor') if operation_id=='post_orders_search' else items[-1].get(field)

            if cursor is None or cursor==pagination.get('after'):

                reason='missing_or_repeated_cursor';break

            pagination['after']=cursor

            if time.monotonic()-started>50:

                reason='time_budget';break

        eid=uuid.uuid4().hex;path=self.root/'exports'/(eid+'.json')

        result={'account':account,'operation_id':operation_id,'count':len(rows),'pages':len(receipts),

                'complete':complete,'reason':reason,'next_body':None if complete else payload}

        save(path,{**result,'items':rows,'receipts':receipts})

        return {**result,'file':str(path.resolve())}
