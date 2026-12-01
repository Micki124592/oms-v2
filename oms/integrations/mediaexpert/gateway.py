import httpx

from oms.integrations.empik.gateway import Gateway as MiraklGateway, Registry as MiraklRegistry
from .config import Accounts, DATA, ORIGIN, validate_base_url


class Registry(MiraklRegistry):
    def operation(self, oid):
        if oid not in self.operations:
            raise ValueError('Nieznana operacja. Użyj mediaexpert_api_operations.')
        return self.operations[oid]

    def list(self, search='', group='', method=''):
        result = super().list(search, group, method)
        result['note'] = ('Katalog Mirakl Seller API. Dostępność w Media Expert zależy '
                          'od konfiguracji platformy i uprawnień konta.')
        return result


class Gateway(MiraklGateway):
    api_origin = ORIGIN
    validate_base_url = staticmethod(validate_base_url)
    tool_prefix = 'mediaexpert'

    def __init__(self, accounts=None, registry=None, root=DATA, transport=None):
        super().__init__(accounts or Accounts(), registry or Registry(), root, transport)

    def build(self, oid, account='mediaexpert', *args, **kwargs):
        return super().build(oid, account, *args, **kwargs)

    def read(self, operation_id, account='mediaexpert', *args, **kwargs):
        return super().read(operation_id, account, *args, **kwargs)

    def prepare(self, operation_id, account='mediaexpert', *args, **kwargs):
        return super().prepare(operation_id, account, *args, **kwargs)

    def read_all(self, operation_id, collection, account='mediaexpert', *args, **kwargs):
        return super().read_all(operation_id, collection, account, *args, **kwargs)

    def _receipt(self, response, request):
        key = self.accounts.get(request['account'])['api_key']
        def scrub(value):
            if isinstance(value, dict):
                return {k: '[REDACTED]' if k.lower() in {'authorization','api_key','password','token'}
                        else scrub(v) for k, v in value.items()}
            if isinstance(value, list):
                return [scrub(v) for v in value]
            return value.replace(key, '[REDACTED]') if isinstance(value, str) else value
        try:
            data = scrub(response.json())
        except ValueError:
            pass
        else:
            headers = {k: v for k, v in response.headers.items()
                       if k.lower() not in {'content-encoding', 'content-length'}}
            response = httpx.Response(response.status_code, headers=headers, json=data)
        return super()._receipt(response, request)
