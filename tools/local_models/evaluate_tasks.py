"""Paired integration checks of the actual scoped procedure runner (read-only)."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
import sys
from pathlib import Path

from client import ROOT, read_key
from evaluate_learning import oracle
sys.path.insert(0,str(ROOT))
from oms.agent.runner import run_task, sync_opencode_config


def reference(case):
    if case['procedure']!='allegro_list':
        return oracle(case)
    from oms.credentials import Vault
    from oms.integrations.allegro.core import Allegro
    data=case['payload']
    source=Allegro(Vault()).offers(data['account'],limit=data['limit'],offset=data['offset'])
    values=[{'id':str(item['id']),'name':item['name']} for item in source['offers']]
    total=source.get('totalCount')
    complete=total is not None and len(values)==min(data['limit'],max(total-data['offset'],0))
    return {'account':data['account'],'offers':values,'returned':len(values),'total_count':total,
            'has_more':None if total is None else data['offset']+len(values)<total,
            'scope_complete':complete,'catalog_complete':complete and data['offset']==0 and len(values)==total}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--name',default='scoped-integration-v1.2')
    parser.add_argument('--live-only',action='store_true')
    args=parser.parse_args()
    sync_opencode_config()
    directory=ROOT/'data/agent-learning'/args.name
    directory.mkdir(parents=True,exist_ok=False)
    cases=[
        {'id':'scoped_partial_report','procedure':'report_completeness','payload':{
            'requested':17,'checked':15,'failed':2,'matches':5}},
        {'id':'scoped_negative_profit','procedure':'profit_net','payload':{
            'basis':'net','currency':'PLN','revenue':'50','purchase_cost':'60','commission':'13.75','delivery':'8.20'}},
        {'id':'scoped_live_first','procedure':'allegro_list','payload':{
            'account':'dana24online','limit':1,'offset':0}},
        {'id':'scoped_live_second','procedure':'allegro_list','payload':{
            'account':'dana24online','limit':1,'offset':1}},
    ]
    if args.live_only:
        cases=[case for case in cases if case['procedure']=='allegro_list']
    (directory/'cases-before-run.json').write_text(json.dumps(cases,indent=2),encoding='utf-8')
    rows=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for case in cases:
            print(json.dumps({'event':'start','case':case['id']}),flush=True)
            model=pool.submit(run_task,case['procedure'],case['payload'],'opencode',lambda:read_key('qwen'),180)
            truth=pool.submit(reference,case)
            row={'id':case['id'],'tool_assisted':True}
            try:
                row['reference']=truth.result()
                row['task']=model.result()
                row['values_match']=row['task']['proposal']==row['reference']
                row['pass']=row['values_match'] and row['task']['status']=='ACCEPTED'
            except Exception as error:
                row['error']=type(error).__name__+': '+str(error)[:180]
                if not model.done():
                    try: row['task']=model.result()
                    except Exception: pass
                row['pass']=False
            rows.append(row)
            (directory/'results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'event':'complete','case':case['id'],'pass':row['pass'],
                              'status':row.get('task',{}).get('status'),'seconds':row.get('task',{}).get('seconds'),
                              'errors':row.get('task',{}).get('errors',row.get('error'))}),flush=True)


if __name__=='__main__':main()
