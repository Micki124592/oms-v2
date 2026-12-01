import hashlib
import json
import time
import uuid
from decimal import Decimal
from pathlib import Path

import httpx
from jsonschema import Draft7Validator, RefResolver, ValidationError, validators
from oms.integrations.empik.gateway import Gateway as BaseGateway, Registry as BaseRegistry, digest, save
from .config import Accounts, DATA, ORIGIN, validate_base_url


def decimal_multiple_of(validator, divisor, value, schema):
    if validator.is_type(value,'number'):
        # Binary float arithmetic incorrectly rejects prices such as 64.99.
        if Decimal(str(value)) % Decimal(str(divisor)) != 0:
            yield ValidationError('Number does not match the documented increment.')


ExactValidator=validators.extend(Draft7Validator,{'multipleOf':decimal_multiple_of})


class Registry(BaseRegistry):
    def __init__(self):
        folder = Path(__file__).parent
        self.catalogue = json.loads((folder/'operations.json').read_text(encoding='utf8'))
        self.operations = self.catalogue['operations']
        self.schemas = json.loads((folder/'schemas.json').read_text(encoding='utf8'))
        self.document = {'components':{'schemas':{}}}
        for k,v in self.schemas.items():
            if k.startswith('components/schemas/'):
                self.document['components']['schemas'][k.split('/')[-1]] = v
            else:
                self.document[k] = v

    def operation(self, oid):
        if oid not in self.operations:
            raise ValueError('Nieznana operacja. Użyj vonhalsky_api_operations.')
        return self.operations[oid]

    def validate(self,schema_id,value,label):
        errors=list(ExactValidator(self.schemas[schema_id],resolver=RefResolver.from_schema(self.document)).iter_errors(value))
        if errors:
            issues=[{'path':'.'.join(map(str,e.path)),'rule':e.validator} for e in errors[:15]]
            raise ValueError(label+': '+json.dumps(issues))

    def list(self, search='', group='', method=''):
        result = super().list(search, group, method)
        result.update(version=self.catalogue['version'], source=self.catalogue['source'],
            note='Katalog produkcyjny von Halsky. Dostęp zależy od zakresów aplikacji i organizacji.')
        return result


class Gateway(BaseGateway):
    api_origin = ORIGIN
    api_path_prefix = '/inpsa/'
    tool_prefix = 'vonhalsky'
    validate_base_url = staticmethod(validate_base_url)

    def __init__(self, accounts=None, registry=None, root=DATA, transport=None):
        super().__init__(accounts or Accounts(), registry or Registry(), root, transport)

    def build(self, oid, account='vonhalsky', path_params=None, *args, **kwargs):
        a = self.accounts.get(account)
        op = self.registry.operation(oid)
        path_params = dict(path_params or {})
        if '{organizationId}' in op['path']:
            organization_id = a.get('organization_id')
            if not organization_id:
                raise ValueError('Najpierw ustaw organizationId konta von Halsky.')
            if path_params.get('organizationId',organization_id)!=organization_id:
                raise ValueError('organizationId nie odpowiada wybranemu kontu.')
            path_params['organizationId'] = organization_id
        request = super().build(oid, account, path_params, *args, **kwargs)
        request['credential_identity'] = hashlib.sha256(a['client_id'].encode()).hexdigest()
        return request

    def _send(self, request):
        self.accounts.ensure_token(request['account'])
        return super()._send(request)

    def _receipt(self, response, request):
        a = self.accounts.get(request['account'])
        secrets = [a.get('client_secret'), a.get('access_token')]
        def scrub(value):
            if isinstance(value,dict):
                return {k:'[REDACTED]' if k.lower() in {'authorization','client_secret','access_token','refresh_token'}
                        else scrub(v) for k,v in value.items()}
            if isinstance(value,list):return [scrub(v) for v in value]
            if isinstance(value,str):
                for secret in secrets:
                    if secret:value=value.replace(secret,'[REDACTED]')
            return value
        try:
            data = scrub(response.json())
        except ValueError:
            pass
        else:
            headers = {k:v for k,v in response.headers.items() if k.lower() not in {'content-encoding','content-length'}}
            response = httpx.Response(response.status_code, headers=headers, json=data)
        return super()._receipt(response,request)

    def read(self, operation_id, account='vonhalsky', *args, **kwargs):
        return super().read(operation_id,account,*args,**kwargs)

    def prepare(self, operation_id, account='vonhalsky', *args, **kwargs):
        return super().prepare(operation_id,account,*args,**kwargs)

    def read_all(self, operation_id, account='vonhalsky', query=None, path_params=None, max_pages=100):
        if not 1<=max_pages<=1000:raise ValueError('max_pages 1–1000.')
        op = self.registry.operation(operation_id)
        names = {p['name'] for p in op['parameters']['query']}
        if op['method']!='GET' or not {'limit','offset'}.issubset(names):
            raise ValueError('Brak obsługi stronicowania limit/offset; użyj pojedynczego odczytu.')
        params = dict(query or {})
        params.setdefault('limit',30);params.setdefault('offset',0)
        if not isinstance(params['limit'],int) or not 1<=params['limit']<=30:
            raise ValueError('Limit eksportu: 1–30.')
        items=[];receipts=[];complete=False;seen=set();started=time.monotonic();reason='page_limit'
        for _ in range(max_pages):
            r=self.read(operation_id,account,path_params,params);receipts.append(r['receipt_id'])
            full=json.loads((self.root/'receipts'/(r['receipt_id']+'.json')).read_text(encoding='utf8'))
            if not full['success']:
                reason='api_error';break
            data=full.get('data',{});rows=data.get('data') if isinstance(data,dict) else None
            if not isinstance(rows,list):
                reason='unexpected_response';break
            fingerprint=digest(rows)
            if rows and fingerprint in seen:
                reason='repeated_page';break
            seen.add(fingerprint);items.extend(rows)
            next_offset=params['offset']+len(rows)
            if not rows or next_offset>=data.get('page',{}).get('total',float('inf')):
                complete=True;reason='end';break
            params['offset']=next_offset
            if time.monotonic()-started>50:
                reason='time_budget';break
        eid=uuid.uuid4().hex;path=self.root/'exports'/(eid+'.json')
        result={'operation_id':operation_id,'account':account,'count':len(items),'pages':len(receipts),
                'complete':complete,'reason':reason,'next_query':None if complete else params}
        save(path,{**result,'items':items,'receipts':receipts})
        return {**result,'file':str(path.resolve())}
