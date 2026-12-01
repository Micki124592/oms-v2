import argparse
import json
from .config import Accounts
from .gateway import Gateway


def main():
    parser=argparse.ArgumentParser(description='InPost von Halsky dla wspólnego serwera MCP')
    parser.add_argument('command',choices=['status','check','refresh','operations','set-organization'])
    parser.add_argument('--account',default='vonhalsky')
    parser.add_argument('--organization-id')
    args=parser.parse_args();accounts=Accounts()
    if args.command=='status':result={'accounts':accounts.list()}
    elif args.command=='refresh':
        accounts.ensure_token(args.account,force=True);result={'accounts':accounts.list()}
    elif args.command=='set-organization':
        if not args.organization_id:parser.error('Wymagany --organization-id')
        result={'accounts':accounts.set_organization(args.organization_id,args.account)}
    elif args.command=='operations':result=Gateway(accounts=accounts).registry.list()
    else:
        r=Gateway(accounts=accounts).read('getOffersV1',args.account,query={'limit':1})
        result={k:v for k,v in r.items() if k!='data'}
        result['page']=r.get('data',{}).get('page')
        result['accounts']=accounts.list()
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
