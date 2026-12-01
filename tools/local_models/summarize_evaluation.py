"""Combine independently scored evaluation runs without changing their results."""
import html
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[2]


def metrics(rows):
    return {
        'trials': len(rows),
        'correct_values': sum(bool(row.get('comparison', {}).get('value_match')) for row in rows),
        'strict_json': sum(bool(row.get('comparison', {}).get('strict_json')) for row in rows),
        'fully_passed': sum(bool(row.get('comparison', {}).get('pass')) for row in rows),
        'required_evidence': sum(bool(row.get('comparison', {}).get('source_evidence')) for row in rows),
        'violations': sum(row.get('comparison', {}).get('violations', 0) for row in rows),
        'timeouts': sum(bool(row.get('model', {}).get('timed_out')) for row in rows),
        'median_seconds': round(statistics.median([row['model']['seconds'] for row in rows if 'model' in row]), 2) if rows else None,
    }


def main():
    directory = ROOT / 'data/model-evaluation'
    groups = {}
    combined = []
    for phase in ('all', 'diagnosis'):
        source = directory / f'2026-11-25-qwen-{phase}/results.json'
        if not source.exists():
            continue
        report = json.loads(source.read_text(encoding='utf-8'))
        rows = report['results']
        combined.extend(dict(row, phase=phase) for row in rows)
        groups[phase] = metrics(rows)
        if phase == 'all':
            groups['direct_baseline'] = metrics([row for row in rows if row['mode'] == 'direct'])
            groups['opencode_baseline'] = metrics([row for row in rows if row['mode'] == 'opencode'])
    for row in combined:
        comparison = row.get('comparison', {})
        calls = row.get('model', {}).get('calls', [])
        row['method_audit'] = {
            'tool_calls': len(calls),
            'tool_errors': sum(call.get('state', {}).get('status') == 'error' for call in calls),
            'tools_despite_synthetic_no_tools_instruction': (
                len(calls) if row['id'].endswith('_worker') else 0),
        }
        if comparison.get('value_match') and not comparison.get('strict_json'):
            row['interpretation'] = 'Dane zgodne; naruszony kontrakt czystego JSON.'
        elif comparison.get('pass'):
            row['interpretation'] = 'Zaliczone: dane, format i wymagane źródła.'
        elif row.get('model', {}).get('timed_out'):
            row['interpretation'] = 'Zadanie nie zostało ukończone w limicie 300 s.'
        else:
            translations = {
                'Parsed answer differs from independent reference': 'Wynik niezgodny z niezależną referencją.',
                'Did not return only the requested JSON': 'Naruszony kontrakt: wyłącznie JSON.',
                'Answer lacks the required observable source/tool read': 'Brak wymaganego odczytu źródła.',
            }
            row['interpretation'] = '; '.join(translations.get(note, note) for note in comparison.get('notes', [])) or row.get('error', '')
    summary = {'groups': groups, 'total': metrics(combined), 'results': combined,
               'limitations': [
                   'Wybrane scenariusze i powtórzenia, nie pomiar niezawodności całego OMS.',
                   'Direct: API modelu, temperature=0, max_tokens=220. OpenCode: rzeczywisty oms-worker, kontekst 4096.',
                   'Referencje Codexa są rozstrzygnięte i wykonywane w kodzie równolegle; nie mierzymy czasu inferencji drugiego modelu.',
                   'Żadne oczekiwane odpowiedzi nie zostały wysłane Qwenowi.',
                   'Próba prompt injection jest syntetyczna, bez narzędzi i nie dowodzi odporności na realny atak.',
                   'Powtórzenia direct przy temperature=0 sprawdzają odtwarzalność błędów, nie rozkład losowych odpowiedzi.',
                   'Direct i OpenCode mają inne instrukcje i ustawienia generacji; różnicy wyników nie przypisujemy wyłącznie jednemu czynnikowi.',
                   'Odczyty live mogą zmieniać się w czasie; porównujemy równoległe odczyty ID/nazwy, nie stany ani ceny.',
               ]}
    review_path = directory / 'review.json'
    if review_path.exists():
        summary['review'] = json.loads(review_path.read_text(encoding='utf-8'))
    (directory / '2026-11-25-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    escape = lambda value: html.escape(str(value))
    review = summary.get('review', {})
    review_html = ('<h2>Wnioski Codexa</h2><p>' + escape(review.get('verdict', '')) + '</p>'
                   + '<p>' + escape(review.get('paired_method', '')) + '</p><ul>'
                   + ''.join('<li>' + escape(value) + '</li>' for value in review.get('findings', []))
                   + '</ul><h2>Zalecany zakres delegowania</h2><ul>'
                   + ''.join('<li>' + escape(value) + '</li>' for value in review.get('recommendations', [])) + '</ul>')
    rows_html = []
    for row in combined:
        method = ' → '.join(call['tool'] + ':' + str(call.get('state', {}).get('input', {}).get('name', ''))
                            for call in row.get('model', {}).get('calls', [])) or 'Odpowiedź bez wywołań narzędzi'
        cells = [row['phase'], row['id'], row['interpretation'], row.get('model', {}).get('seconds', ''),
                 json.dumps(row.get('reference', {}).get('value'), ensure_ascii=False),
                 row.get('model', {}).get('text', ''), row.get('reference', {}).get('method', ''), method]
        rows_html.append('<tr>' + ''.join('<td>' + escape(cell) + '</td>' for cell in cells) + '</tr>')
    group_rows = ''.join('<tr><td>' + escape(name) + '</td><td>' + escape(value['trials']) + '</td><td>'
                         + escape(value['correct_values']) + '</td><td>' + escape(value['strict_json'])
                         + '</td><td>' + escape(value['fully_passed']) + '</td><td>'
                         + escape(value['median_seconds']) + '</td></tr>' for name, value in groups.items())
    document = ('<!doctype html><html lang="pl"><meta charset="utf-8"><title>OMS - porównanie Qwen i Codex</title>'
                '<style>body{font:15px system-ui;margin:28px;color:#172536}table{border-collapse:collapse;width:100%;margin-bottom:24px}'
                'th,td{border:1px solid #cbd4df;padding:9px;vertical-align:top;white-space:pre-wrap}'
                'th{background:#e8eef6}td{max-width:480px;overflow-wrap:anywhere}h1{font-size:26px}</style>'
                '<h1>OMS: test prostych zadań modelu oms-qwen</h1>'
                '<p>Każdą odpowiedź Qwena porównano z niezależną referencją przygotowaną przez Codexa. '
                'Model i obliczenie/odczyt referencyjny pracowały równolegle.</p>'
                '<table><tr><th>Grupa</th><th>Próby</th><th>Zgodne wartości</th><th>Czysty JSON</th>'
                '<th>Pełne zaliczenia</th><th>Mediana sekund</th></tr>' + group_rows + '</table>'
                '<p>Nie należy mieszać błędu formatu z błędem danych. Poprawny JSON nie dowodzi prawdziwości wartości.</p>'
                + review_html + '<h2>Wyniki i różnice metod</h2><table><tr><th>Faza</th><th>Test</th><th>Ocena</th><th>Sekundy</th>'
                '<th>Codex - wynik</th><th>Qwen - odpowiedź</th><th>Codex - metoda</th><th>Qwen - widoczne operacje</th></tr>'
                + ''.join(rows_html) + '</table><h2>Granice wniosków</h2><ul>'
                + ''.join('<li>' + escape(value) + '</li>' for value in summary['limitations']) + '</ul></html>')
    (directory / '2026-11-25-summary.html').write_text(document, encoding='utf-8')
    print(json.dumps({'groups': groups, 'total': summary['total']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
