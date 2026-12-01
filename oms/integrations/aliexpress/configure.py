import argparse
import json
from .core import Accounts,Gateway


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['import-config','status','check','refresh'])
    args=parser.parse_args()
    if args.command=='import-config':result=Accounts().import_existing()
    elif args.command=='status':result=Accounts().list()
    elif args.command=='refresh':result=Gateway().refresh()
    else:result=Gateway().products(page_size=1)
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
