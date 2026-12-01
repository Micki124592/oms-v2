import argparse
import json
from .config import Accounts
from .gateway import Gateway


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['import-config','status','operations'])
    args=parser.parse_args()
    if args.command=='import-config':result={'markets':Accounts().import_existing()}
    elif args.command=='status':result={'markets':Accounts().list()}
    else:result=Gateway().registry.list()
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=='__main__':main()
