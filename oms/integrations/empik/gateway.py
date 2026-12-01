from oms.config import WORKSPACE
import hashlib
import ipaddress
import json
import mimetypes
import re
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from filelock import FileLock
from jsonschema import Draft7Validator, RefResolver

from .config import Accounts, DATA, WORKSPACE, validate_base_url


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    temp.replace(path)


def local_id(value):
    if not re.fullmatch(r'[0-9a-f]{32}', value):
        raise ValueError('Nieprawidłowy identyfikator lokalny.')
    return value


class Registry:
    def __init__(self):
        folder = Path(__file__).parent
        catalogue = json.loads((folder/'operations.json').read_text(encoding='utf8'))
        self.operations = catalogue['operations']
        self.schemas = json.loads((folder/'schemas.json').read_text(encoding='utf8'))
        self.document = {'components': {'schemas': {}}}
        for name,schema in self.schemas.items():
            if name.startswith('components/schemas/'):
                self.document['components']['schemas'][name.split('/')[-1]] = schema
            else:
                self.document[name] = schema

    def operation(self, oid):
        if oid not in self.operations:
            raise ValueError('Nieznana operacja. Użyj empik_api_operations.')
        return self.operations[oid]

    def validate(self, schema_id, value, label):
        schema = self.schemas[schema_id]
        errors = sorted(Draft7Validator(schema, resolver=RefResolver.from_schema(self.document)).iter_errors(value), key=lambda e: str(list(e.path)))
        if errors:
            # Do not echo arbitrary request values (they may contain personal data).
            issues = [{'path': '.'.join(str(v) for v in e.path), 'rule': e.validator} for e in errors[:15]]
            raise ValueError(f'{label}: walidacja nie powiodła się: {json.dumps(issues)}')

    def list(self, search='', group='', method=''):
        result=[]
        for op in self.operations.values():
            if search.casefold() not in (op['id']+' '+op['title']+' '+op['path']).casefold():
                continue
            if group and group.casefold() != op['group'].casefold():
                continue
            if method and method.upper() != op['method']:
                continue
            result.append({k:op[k] for k in ['id','group','title','method','path','deprecated']})
        return {'count':len(result),'operations':result,'note':'Katalog API sprzedawcy. Faktyczny dostęp zależy od klucza i funkcji Empik; operacje operatora nie są uprawnieniami sprzedawcy.'}

    def describe(self, oid):
        op=self.operation(oid)
        ids=set()
        for params in op['parameters'].values():
            if isinstance(params,list):
                ids.update(p['schemaId'] for p in params if 'schemaId' in p)
        ids.update(b['schemaId'] for b in op['request_body'].values() if 'schemaId' in b)
        return {'operation':op,'input_schemas':{i:self.schemas[i] for i in sorted(ids)}}


class Gateway:
    api_origin = 'https://marketplace.empik.com'
    api_path_prefix = '/api/'
    validate_base_url = staticmethod(validate_base_url)
    tool_prefix = 'empik'

    def __init__(self, accounts=None, registry=None, root=DATA, transport=None):
        self.accounts=accounts or Accounts()
        self.registry=registry or Registry()
        self.root=Path(root)
        self.transport=transport

    def path_file(self, path):
        resolved=Path(path).resolve()
        if not resolved.is_relative_to(WORKSPACE.resolve()) or not resolved.is_file():
            raise ValueError('Plik do wysyłki musi istnieć w katalogu projektu OMS.')
        if resolved.suffix.lower() not in {'.csv','.xml','.json','.xlsx','.xls','.zip','.pdf','.png','.jpg','.jpeg','.txt','.tsv','.gif','.webp'}:
            raise ValueError('Ten typ pliku nie jest dozwolony do wysyłki.')
        if resolved.stat().st_size>100*1024*1024:
            raise ValueError('Lokalny limit pliku wynosi 100 MB.')
        return resolved

    def build(self, oid, account='empik', path_params=None, query=None, headers=None, body=None,
              content_type=None, files=None, body_text=None, body_file=None, accept=None):
        op=self.registry.operation(oid)
        if op['path'].startswith('/dynamic-url/'):
            raise ValueError(f'Pliki eksportów pobieraj przez {self.tool_prefix}_download_export, na podstawie wyniku operacji statusu.')
        config=self.accounts.get(account)
        self.validate_base_url(config['base_url'])
        path_params=dict(path_params or {});query=dict(query or {});headers=dict(headers or {})
        definitions=op['parameters']
        for location,values in [('path',path_params),('query',query),('header',headers)]:
            allowed={p['name']:p for p in definitions.get(location,[])}
            if location=='query' and 'shop_id' in allowed:
                if 'shop_id' in values and str(values['shop_id'])!=str(config['shop_id']):
                    raise ValueError('shop_id nie odpowiada wybranemu kontu.')
                values['shop_id']=config['shop_id']
            unknown=set(values)-set(allowed)
            if unknown:
                raise ValueError(f'Nieznane parametry {location}: {sorted(unknown)}')
            for name,p in allowed.items():
                if p.get('required') and name not in values:
                    raise ValueError(f'Brak wymaganego parametru {location}: {name}')
                if name in values:
                    self.registry.validate(p['schemaId'], values[name], location+'.'+name)
        path=op['path']
        for key,value in path_params.items():
            text=str(value)
            if not text or text in {'.','..'} or any(c in text for c in '/\\?#%') or any(ord(c)<32 for c in text):
                raise ValueError('Nieprawidłowy parametr ścieżki.')
            path=path.replace('{'+key+'}',quote(text,safe=''))
        if '{' in path or not path.startswith(self.api_path_prefix):
            raise ValueError('Nieprawidłowa ścieżka API.')
        if any(k.lower() in {'authorization','host','cookie','proxy-authorization'} for k in headers):
            raise ValueError('Nie wolno nadpisywać nagłówków uwierzytelniania.')
        prepared_files=[]
        for f in files or []:
            file=self.path_file(f['path'])
            field=f['field']
            if not re.fullmatch(r'[a-zA-Z0-9_.\[\]-]{1,150}',field):
                raise ValueError('Nieprawidłowa nazwa pola pliku.')
            prepared_files.append({'field':field,'path':str(file),'filename':file.name,
                                   'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),
                                   'content_type':f.get('content_type') or mimetypes.guess_type(file.name)[0] or 'application/octet-stream'})
        raw_file=None
        if body_file:
            file=self.path_file(body_file)
            raw_file={'path':str(file),'sha256':hashlib.sha256(file.read_bytes()).hexdigest()}
        if sum(x is not None for x in [body,body_text,raw_file])>1:
            raise ValueError('Podaj tylko body, body_text albo body_file.')
        media=op['request_body']
        if media:
            content_type=content_type or ('multipart/form-data' if prepared_files else 'application/json' if 'application/json' in media else next(iter(media)))
            if content_type not in media:
                raise ValueError('Nieobsługiwany format żądania dla tej operacji.')
            validation=body
            if content_type=='multipart/form-data':
                if body is not None and not isinstance(body,dict):
                    raise ValueError('Metadane multipart muszą być obiektem.')
                validation=dict(body or {})
                schema=self.registry.schemas[media[content_type]['schemaId']]
                for f in prepared_files:
                    field=f['field']
                    if schema.get('properties',{}).get(field,{}).get('type')=='array':
                        validation.setdefault(field,[]).append(f['filename'])
                    else:
                        validation[field]=f['filename']
            elif prepared_files:
                raise ValueError('Pliki wymagają formatu multipart/form-data.')
            elif body_text is not None or raw_file:
                if 'json' in content_type:
                    value=body_text if body_text is not None else Path(raw_file['path']).read_text(encoding='utf8')
                    validation=json.loads(value)
                else:
                    validation=None
            if validation is not None:
                self.registry.validate(media[content_type]['schemaId'],validation,'body')
            elif body_text is None and raw_file is None:
                raise ValueError('Operacja wymaga treści żądania.')
        elif body is not None or body_text is not None or raw_file or prepared_files:
            raise ValueError('Operacja nie przewiduje treści żądania.')
        response_media=[]
        for response in op['responses']:
            response_media.extend(response.get('mediaTypes',[]))
        accept=accept or ('application/json' if 'application/json' in response_media else response_media[0] if response_media else 'application/json')
        if response_media and accept not in response_media:
            raise ValueError('Format odpowiedzi nie jest udokumentowany dla tej operacji.')
        return {'operation_id':oid,'account':account,'shop_id':config['shop_id'],'base_url':config['base_url'],
                'method':op['method'],'path':path,'path_params':path_params,'query':query,'headers':headers,
                'body':body,'body_text':body_text,'body_file':raw_file,'files':prepared_files,
                'content_type':content_type,'accept':accept}

    def _send(self, request):
        config=self.accounts.get(request['account'])
        if config['shop_id']!=request['shop_id'] or config['base_url']!=request['base_url']:
            raise ValueError('Konfiguracja konta zmieniła się od przygotowania operacji.')
        op=self.registry.operation(request['operation_id'])
        expected=op['path']
        for key,value in request['path_params'].items():
            expected=expected.replace('{'+key+'}',quote(str(value),safe=''))
        if (request['method']!=op['method'] or request['path']!=expected or not expected.startswith(self.api_path_prefix)
                or urlsplit(self.api_origin+expected).hostname!=urlsplit(self.api_origin).hostname):
            raise ValueError('Żądanie nie odpowiada operacji z katalogu.')
        parameters=[]
        defs={p['name']:p for p in op['parameters'].get('query',[])}
        for key,value in request['query'].items():
            values=value if isinstance(value,list) else [value]
            if isinstance(value,list) and not defs[key].get('explode',True):
                values=[','.join(str(v) for v in value)]
            parameters.extend((key,str(v).lower() if isinstance(v,bool) else str(v)) for v in values)
        headers={**request['headers'],'Authorization':config['api_key'],'Accept':request['accept']}
        kwargs={'params':parameters,'headers':headers}
        if request['content_type']=='multipart/form-data':
            parts=[]
            for key,value in (request['body'] or {}).items():
                if isinstance(value,(dict,list)):
                    parts.append((key,(None,json.dumps(value,ensure_ascii=False),'application/json')))
                else:
                    parts.append((key,(None,str(value).lower() if isinstance(value,bool) else str(value))))
            for f in request['files']:
                content=self.path_file(f['path']).read_bytes()
                if hashlib.sha256(content).hexdigest()!=f['sha256']:
                    raise ValueError('Plik zmienił się po przygotowaniu operacji.')
                parts.append((f['field'],(f['filename'],content,f['content_type'])))
            kwargs['files']=parts
        elif request['content_type']:
            headers['Content-Type']=request['content_type']
            if request['body_file']:
                f=request['body_file'];content=self.path_file(f['path']).read_bytes()
                if hashlib.sha256(content).hexdigest()!=f['sha256']:
                    raise ValueError('Plik zmienił się po przygotowaniu operacji.')
                kwargs['content']=content
            elif request['body_text'] is not None:
                kwargs['content']=request['body_text'].encode('utf8')
            elif 'json' in request['content_type']:
                kwargs['json']=request['body']
            elif request['content_type']=='application/x-www-form-urlencoded':
                kwargs['data']=request['body']
            else:
                raise ValueError('Ten format wymaga body_text lub body_file.')
        try:
            with httpx.Client(timeout=60,follow_redirects=False,transport=self.transport) as client:
                response=client.request(request['method'],self.api_origin+request['path'],**kwargs)
        except httpx.RequestError:
            raise RuntimeError('Błąd połączenia z Mirakl. Dla zapisu wynik może być nieznany — nie ponawiaj automatycznie.') from None
        if response.is_redirect:
            raise RuntimeError('Mirakl zwrócił przekierowanie. Nie wysłano klucza na inny adres.')
        return response

    def _receipt(self, response, request):
        rid=uuid.uuid4().hex
        folder=self.root/'receipts';folder.mkdir(parents=True,exist_ok=True)
        result={'receipt_id':rid,'operation_id':request['operation_id'],'account':request['account'],
                'http_status':response.status_code,'content_type':response.headers.get('content-type',''),
                'success':response.is_success,'at':timestamp()}
        if self.registry.operation(request['operation_id'])['method']!='GET':
            result['note']='success oznacza wyłącznie powodzenie HTTP. Sprawdź błędy biznesowe w treści i status importu; nie jest to dowód aktywnej oferty.'
        if response.headers.get('retry-after'):
            result['retry_after']=response.headers['retry-after']
        # Preserve pagination and status information; never return auth headers.
        for header in ['link','location','etag']:
            if response.headers.get(header):result[header]=response.headers[header]
        try:
            data=response.json()
            result['data']=data
        except ValueError:
            extension=mimetypes.guess_extension(result['content_type'].split(';')[0]) or '.bin'
            output=folder/(rid+extension)
            output.write_bytes(response.content)
            result.update(file=str(output.resolve()),size_bytes=len(response.content))
        save(folder/(rid+'.json'),result)
        public=dict(result)
        if len(canonical(public))>150_000:
            public.pop('data',None)
            public['response_file']=str((folder/(rid+'.json')).resolve())
            public['note']='Pełna odpowiedź jest w lokalnym pliku.'
        return public

    def read(self, operation_id, account='empik', path_params=None, query=None, headers=None, accept=None):
        if self.registry.operation(operation_id)['method']!='GET':
            raise ValueError(f'Operacja zmienia dane. Użyj {self.tool_prefix}_api_prepare i {self.tool_prefix}_api_execute.')
        request=self.build(operation_id,account,path_params,query,headers,accept=accept)
        return self._receipt(self._send(request),request)

    def prepare(self, operation_id, account='empik', path_params=None, query=None, headers=None,
                body=None, content_type=None, files=None, body_text=None, body_file=None, accept=None):
        if self.registry.operation(operation_id)['method']=='GET':
            raise ValueError(f'Dla odczytu użyj {self.tool_prefix}_api_read.')
        request=self.build(operation_id,account,path_params,query,headers,body,content_type,files,body_text,body_file,accept)
        pid=uuid.uuid4().hex
        plan={'plan_id':pid,'prepared_at':timestamp(),'request':request,'sha256':digest(request)}
        save(self.root/'plans'/(pid+'.json'),plan)
        return {**plan,'status':'prepared_not_sent','instruction':'Nie wysłano zmian. Wykonuj plan tylko w zakresie konkretnego polecenia użytkownika. Import nie oznacza przyjęcia produktu ani aktywacji oferty.'}

    def read_all(self, operation_id, collection, account='empik', path_params=None, query=None, max_pages=200):
        if not 1<=max_pages<=1000:
            raise ValueError('max_pages musi wynosić 1–1000.')
        op=self.registry.operation(operation_id)
        if op['method']!='GET':raise ValueError('Eksport zbiorczy obsługuje wyłącznie GET.')
        names={p['name'] for p in op['parameters'].get('query',[])}
        params=dict(query or {})
        seek='page_token' in names
        offset='max' in names and 'offset' in names
        if not seek and not offset:
            raise ValueError(f'Brak udokumentowanego stronicowania. Użyj {self.tool_prefix}_api_read.')
        size_key='limit' if seek else 'max'
        params.setdefault(size_key,100)
        rows=[];receipts=[];seen=set();complete=False
        for _ in range(max_pages):
            result=self.read(operation_id,account,path_params,params)
            receipts.append(result['receipt_id'])
            full=json.loads((self.root/'receipts'/(result['receipt_id']+'.json')).read_text(encoding='utf8'))
            if not full['success']:break
            data=full.get('data')
            items=data
            for part in collection.split('.'):
                if not isinstance(items,dict) or part not in items:
                    raise ValueError('Nie znaleziono kolekcji w odpowiedzi API.')
                items=items[part]
            if not isinstance(items,list):raise ValueError('Wskazana kolekcja nie jest listą.')
            fingerprint=digest(items)
            if items and fingerprint in seen:
                raise RuntimeError('API powtórzyło stronę. Zatrzymano eksport, aby uniknąć powielenia danych.')
            seen.add(fingerprint);rows.extend(items)
            if seek:
                next_token=data.get('next_page_token')
                if not next_token:
                    complete=True;break
                params['page_token']=next_token
            else:
                new_offset=params.get('offset',0)+len(items)
                if len(items)<params[size_key] or new_offset>=data.get('total_count',float('inf')):
                    complete=True;break
                params['offset']=new_offset
        eid=uuid.uuid4().hex
        path=self.root/'exports'/(eid+'.json')
        save(path,{'operation_id':operation_id,'account':account,'collection':collection,
                   'complete':complete,'next_query':None if complete else params,'receipts':receipts,'items':rows})
        return {'file':str(path.resolve()),'count':len(rows),'pages':len(receipts),'complete':complete,
                'next_query':None if complete else params}

    def execute(self, plan_id):
        pid=local_id(plan_id)
        folder=self.root/'plans';path=folder/(pid+'.json')
        with FileLock(str(folder/(pid+'.lock'))):
            plan=json.loads(path.read_text(encoding='utf8'))
            request=plan['request']
            if digest(request)!=plan['sha256']:
                raise ValueError('Plan został zmieniony. Przygotuj nowy plan.')
            if self.registry.operation(request['operation_id'])['method']=='GET':
                raise ValueError('Nieprawidłowy plan zapisu.')
            rebuilt=self.build(request['operation_id'],request['account'],request['path_params'],request['query'],
                               request['headers'],request['body'],request['content_type'],
                               [{'field':f['field'],'path':f['path'],'content_type':f['content_type']} for f in request['files']],
                               request['body_text'],(request['body_file'] or {}).get('path'),request['accept'])
            if rebuilt!=request:
                raise ValueError('Parametry lub pliki planu zmieniły się. Przygotuj nowy plan.')
            result_path=folder/(pid+'.result.json')
            if result_path.exists():
                return {**json.loads(result_path.read_text(encoding='utf8')),'already_executed':True}
            attempted=folder/(pid+'.attempt.json')
            if attempted.exists():
                raise RuntimeError('Poprzednia próba ma nieznany wynik. Sprawdź konto Mirakl przed przygotowaniem nowej operacji.')
            # Validate files before marking an attempt. _send verifies them again.
            for f in request['files']+([request['body_file']] if request['body_file'] else []):
                if hashlib.sha256(self.path_file(f['path']).read_bytes()).hexdigest()!=f['sha256']:
                    raise ValueError('Plik zmienił się po przygotowaniu operacji.')
            save(attempted,{'at':timestamp(),'operation_id':request['operation_id'],'sha256':plan['sha256']})
            result=self._receipt(self._send(request),request)
            save(result_path,result)
            return result

    @staticmethod
    def _public_url(url):
        parsed=urlsplit(url)
        if parsed.scheme!='https' or not parsed.hostname or parsed.port not in (None,443) or parsed.username or parsed.password:
            raise ValueError('Nieprawidłowy URL eksportu.')
        addresses=socket.getaddrinfo(parsed.hostname,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise ValueError('Adres eksportu nie jest publicznym adresem HTTPS.')
        return parsed

    def download_export(self, receipt_id, url_index=0):
        rid=local_id(receipt_id)
        receipt=json.loads((self.root/'receipts'/(rid+'.json')).read_text(encoding='utf8'))
        mapping={'OF53':'OF54','TL04':'TL05','OR14':'OR15'}
        if receipt['operation_id'] not in mapping or not receipt['success']:
            raise ValueError('Wymagany udany odczyt statusu OF53, TL04 albo OR14.')
        data=receipt.get('data') or {}
        if data.get('status')!='COMPLETED':
            raise ValueError('Eksport nie jest jeszcze zakończony.')
        urls=data.get('urls',[])
        if not 0<=url_index<len(urls):raise ValueError('Nieprawidłowy indeks pliku eksportu.')
        url=urls[url_index]
        parsed=self._public_url(url)
        headers={}
        # Signed storage links never receive the marketplace API key.
        if parsed.hostname==urlsplit(self.api_origin).hostname and parsed.path.startswith('/api/'):
            headers['Authorization']=self.accounts.get(receipt['account'])['api_key']
        try:
            with httpx.Client(timeout=90,follow_redirects=False,transport=self.transport) as client:
                response=client.get(url,headers=headers)
        except httpx.RequestError:
            raise RuntimeError('Nie udało się pobrać pliku eksportu.') from None
        if response.is_redirect:raise RuntimeError('Przekierowanie pobierania zostało zatrzymane.')
        return self._receipt(response,{'operation_id':mapping[receipt['operation_id']],'account':receipt['account']})
