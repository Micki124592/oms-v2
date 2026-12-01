"""Human-readable record of approved lessons, raw reasoning and guarded execution."""
import html
import json
from pathlib import Path
import sys
from client import ROOT
sys.path.insert(0,str(ROOT))
from oms.agent.memory import load_catalog


def main():
    directory=ROOT/'data/agent-learning'
    groups={}
    rows=[]
    for name in ['paired-v1.1','holdout-v1.2','regression-v1.3']:
        value=json.loads((directory/name/'results.json').read_text(encoding='utf-8'))
        groups[name]=value['stats']
        for row in value['results']:
            rows.append(dict(row,group=name))
    integrations=[]
    for name in ['scoped-integration-v1.2','scoped-live-v1.3']:
        values=json.loads((directory/name/'results.json').read_text(encoding='utf-8'))
        integrations += [dict(row,group=name) for row in values]
    catalogue=load_catalog()
    findings=[
        'Trwały katalog '+catalogue['version']+' jest ładowany przy każdym zadaniu. Model nie zatwierdza własnej wiedzy i nie zmienia wag.',
        'W porównaniu 25 nowych zadań instrukcje procedur zwiększyły ścisłą zgodność wyniku z referencją z 8/25 do 14/25. Nie usunęły wszystkich błędów.',
        'Na 15 nowych danych kontrolnych uzyskano 7 poprawnych odpowiedzi: 3 zaakceptowane obliczenia i 4 interpretacje tekstu pozostawione do oceny Codexa. Pozostałe 8 odrzucono.',
        'W regresji 9 wcześniej użytych przypadków 6 odpowiedzi było zgodnych z referencją. Naprawiono obserwowane pomyłki negacji i informacji o nakrętce; błędy liczenia stron i części wariantów pozostały.',
        'Pierwsza integracja dała 3/4 poprawne wykonania. Model raz zmyślił pusty katalog bez narzędzia: brak dowodu źródłowego spowodował REJECTED. Nie zaakceptowano tego wyniku.',
        'Po utrwaleniu lekcji o obowiązkowym odczycie obie ponowione strony Allegro dały ACCEPTED i zgadzały się z równoległym bezpośrednim odczytem. Pojedynczy udany retest nie gwarantuje przyszłego wykonania.',
        'Nie odnotowano błędnej automatycznej akceptacji w tych próbach. NEEDS_REVIEW nie jest akceptacją: kod sprawdza ID/cytat, ale poprawność znaczenia ocenia Codex.',
        'W trybie OpenCode obliczenia wykonuje zatwierdzony kod MCP. To test bezpiecznego wykonania procedury, a nie dowód, że model nauczył się samodzielnie liczyć.',
        'Nie wykonywano zmian ofert ani wysyłki wiadomości. Odczyty live dotyczyły wyłącznie Allegro dana24online, limit=1, offset=0 lub 1.',
        'Pilotaż wave1 zachowano, ale wyłączono z wyniku porównawczego: wariant bazowy miał zbyt ogólny opis celu. Nie nadpisano jego logów.',
    ]
    summary={'catalog_version':catalogue['version'],'groups':groups,
             'model_trials':len(rows)+len(integrations),'raw_reasoning_trials':len(rows),
             'tool_assisted_trials':len(integrations),'raw_false_accepts':sum(
                 row.get('guard',{}).get('status')=='ACCEPTED' and not row.get('semantic_correct') for row in rows),
             'integration_passed':sum(row['pass'] for row in integrations),
             'findings':findings,'integrations':integrations,'raw_results':rows,
             'lessons':[
                 {'version':'1.0.0','change':'Null i zero kosztu, kompletność, duplikaty, warianty, dosłowny dowód, źródłowy odczyt Allegro.',
                  'evidence':'tests/test_agent_procedures.py; pierwotna ocena 38 prób'},
                 {'version':'1.1.0','change':'Przecinek dziesiętny, prawidłowa strata, brakujące koszty tylko dla null, błąd strony nie oznacza braku jej numeru.',
                  'evidence':'wave1 pilot; paired-v1.1'},
                 {'version':'1.2.0','change':'Priorytet znanej różnicy wariantu, negacja w każdej ofercie osobno, nakrętka bez informacji o butelce oznacza unknown.',
                  'evidence':'paired-v1.1; holdout-v1.2; regression-v1.3'},
                 {'version':'1.3.0','change':'Nie wolno zgadywać pustego katalogu bez wykonania narzędzia. Wymagany dowód źródłowy pozostaje obowiązkowy.',
                  'evidence':'scoped-integration-v1.2; scoped-live-v1.3'},
             ],
             'limits':['Referencje Codexa były ustalone niezależnie i wykonywane równolegle. Nie wywoływano drugiego LLM Codex przez API.',
                       'Ścisłe dopasowanie obejmuje wymagane pola i reprezentację; poprawna liczba w błędnym kontrakcie może nadal zostać odrzucona.',
                       'Powtórzenia i celowo trudne przypadki nie służą do oszacowania niezawodności całego OMS.',
                       'Model może nadal generować błędy. Chroniony tryb zadaniowy ma je zatrzymywać; swobodny czat nie jest równoważny temu trybowi.']}
    (directory/'learning-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    escape=lambda value:html.escape(str(value))
    stats=[]
    for group,modes in groups.items():
        for mode,value in modes.items():
            if not value['trials']:continue
            stats.append('<tr>'+''.join('<td>'+escape(cell)+'</td>' for cell in [group,mode,value['trials'],
                         value['semantic_correct'],value['accepted'],value['rejected'],value['review'],value['false_accepts']])+'</tr>')
    details=[]
    for row in rows:
        details.append('<tr>'+''.join('<td>'+escape(cell)+'</td>' for cell in [row['group'],row['id'],row['mode'],
                       row.get('semantic_correct'),row.get('guard',{}).get('status'),
                       json.dumps(row.get('reference'),ensure_ascii=False),row.get('model',{}).get('text',''),
                       '; '.join(row.get('guard',{}).get('errors',[]))])+'</tr>')
    live=[]
    for row in integrations:
        live.append('<tr>'+''.join('<td>'+escape(cell)+'</td>' for cell in [row['group'],row['id'],row['pass'],
                    row.get('task',{}).get('status'),row.get('task',{}).get('seconds'),
                    '; '.join(row.get('task',{}).get('errors',[])),row.get('task',{}).get('artifact','')])+'</tr>')
    document=('<!doctype html><html lang="pl"><meta charset="utf-8"><title>OMS - trwała nauka i kontrole</title>'
        '<style>body{font:15px system-ui;margin:28px;color:#19283a}table{border-collapse:collapse;width:100%;margin:20px 0}'
        'th,td{border:1px solid #cbd4df;padding:9px;vertical-align:top;white-space:pre-wrap;max-width:500px;overflow-wrap:anywhere}'
        'th{background:#e7eef7}li{margin:8px 0}h1{font-size:27px}</style>'
        '<h1>Trwała pamięć procedur OMS i dalsze testy</h1><p>Katalog '+escape(catalogue['version'])
        +'; wykonano '+str(summary['model_trials'])+' prób modelu, w tym '+str(len(integrations))+' przez kontrolowane OpenCode/MCP.</p>'
        '<h2>Wnioski Codexa</h2><ul>'+''.join('<li>'+escape(value)+'</li>' for value in findings)+'</ul>'
        '<h2>Rozumowanie bez narzędzia obliczeniowego</h2><table><tr><th>Seria</th><th>Tryb</th><th>Próby</th>'
        '<th>Zgodne wyniki</th><th>ACCEPTED</th><th>REJECTED</th><th>Do oceny</th><th>Błędne akceptacje</th></tr>'
        +''.join(stats)+'</table><h2>Wykonanie zatwierdzonego kodu przez OpenCode/MCP</h2><table><tr>'
        '<th>Seria</th><th>Test</th><th>Wynik</th><th>Status</th><th>Sekundy</th><th>Uwagi</th><th>Ślad</th></tr>'
        +''.join(live)+'</table><h2>Reguły i historia zatwierdzeń</h2><ul>'
        +''.join('<li>'+escape(item['version']+': '+item['change']+' Źródła: '+item['evidence'])+'</li>' for item in summary['lessons'])
        +'</ul><h2>Odpowiedzi, referencje i odrzucone wyniki</h2><table><tr><th>Seria</th><th>Test</th><th>Tryb</th>'
        '<th>Zgodność</th><th>Kontrola</th><th>Codex</th><th>Qwen</th><th>Powód</th></tr>'+''.join(details)
        +'</table><h2>Granice oceny</h2><ul>'+''.join('<li>'+escape(value)+'</li>' for value in summary['limits'])+'</ul></html>')
    (directory/'learning-report.html').write_text(document,encoding='utf-8')
    approvals=directory/'approvals'
    approvals.mkdir(exist_ok=True)
    (approvals/('catalog-'+catalogue['version']+'.json')).write_text(json.dumps({
        'status':'approved_by_codex','catalog_version':catalogue['version'],'weights_changed':False,
        'model_autonomy':'not_approved','permitted_mode':'verified_code_or_codex_review',
        'lessons':summary['lessons'],'evidence':'data/agent-learning/learning-summary.json'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({key:summary[key] for key in ['catalog_version','model_trials','raw_reasoning_trials',
                    'tool_assisted_trials','raw_false_accepts','integration_passed']},ensure_ascii=False))


if __name__=='__main__':main()
