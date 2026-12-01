
"""Compare a recorded eMAG HU export with its joined Sellasist ono_plus snapshot."""
from collections import Counter
from decimal import Decimal
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata


LABELS = {
    'confirmed': 'Potwierdzone na podstawie zapisanych danych',
    'mismatch': 'Rozbieżność produktu, wariantu lub ilości',
    'catalog_conflict': 'Tytuł i opis eMAG wskazują różne marki',
    'needs_review': 'Wymaga ręcznej weryfikacji',
    'missing_link': 'Brak powiązania',
    'invalid_link': 'Niespójne dane powiązania',
}
BRANDS = {
    'SodaStream': r'soda\s*stream', 'Philips Avent': r'avent|philips',
    'Oral-B': r'oral[\s-]*b', 'BabyOno': r'baby\s*ono', 'Kindii': r'kindii',
    'Presto': r'presto', 'WaterWipes': r'water\s*wipes', 'Caretero': r'caretero',
    'Angelcare': r'angel\s*care', 'Leifheit': r'leifheit', 'Ceresit': r'ceresit',
    'Lansinoh': r'lansinoh', 'Chicco': r'chicco', 'Medela': r'medela', 'Jura': r'jura',
    'Sensillo': r'sensillo', 'Panasonic': r'panasonic', 'Neno': r'neno',
    'Durgol': r'durgol', 'Nespresso': r'nespresso', 'Braun': r'braun',
    'Tommee Tippee': r'tommee\s*tippee',
}
FEATURES = {
    'smak': {
        'Red Berries': r'red berries|piros gyumolcs|czerwone owoce',
        'Pepsi Max': r'pepsi max', '7Up': r'7\s*up', 'Mirinda': r'mirinda',
        'pomarańcza i mango': r'narancs (?:es )?mango|pomarancza (?:i )?mango',
        'Green Tea': r'green tea|zold tea|zielona herbata',
        'cytryna': r'lemon|cytryn\w*|citrom\w*',
        'Gentle Care': r'gentle care', 'Radiant White': r'radiant white',
        'Ultimate Clean': r'ultimate clean',
    },
    'wariant': {
        'Aloe Vera': r'aloe\s*vera|aloe extra', 'Pure & Soft': r'pure\s*&\s*soft',
        'Sensitive': r'sensitive', 'Pure': r'kindii pure\b(?!\s*&)',
    },
}
DEVICE = {'terra', 'art', 'duo', 'e-terra', 'ensō', 'enso'}


def fold(value):
    ascii_like = unicodedata.normalize('NFKD', str(value or '').casefold().replace('ł', 'l'))
    return re.sub(r'\s+', ' ', ''.join(c for c in ascii_like if not unicodedata.combining(c))).strip()


def matches(text, rules):
    return {name for name, rule in rules.items() if re.search(r'\b(?:' + rule + r')\b', text)}


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = set()

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style'}:
            self.hidden.add(tag)

    def handle_endtag(self, tag):
        self.hidden.discard(tag)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def visible(value):
    parser = VisibleText()
    parser.feed(str(value or ''))
    return ' '.join(unescape(' '.join(parser.parts)).split())


def codes(value):
    values = value if isinstance(value, list) else [value]
    return {str(item).strip() for item in values if item is not None and str(item).strip()}


def model(text):
    return {re.sub(r'\s+', '', item) for item in re.findall(
        r'\b(?:scf\d{3}\s*/\s*\d{2}|er-gn\d{2}-[a-z]\d{3}|db\d{4}|hx\d{4}\s*/\s*\d{2})\b', text)}


def color(text):
    return matches(text, {'biały': r'white|bial\w*|feher', 'czarny': r'black|czarn\w*|fekete',
                          'różowy': r'pink|rozow\w*|rozsaszin', 'niebieski': r'blue|niebiesk\w*|kek'})


def package(text):
    # Multiplication measuring liquid is distinct from a package count.
    multiplied = re.search(r'\b(\d+)\s*[x×]\s*(\d+)\s*(ml|db|szt(?:uk)?)\b', text)
    if multiplied:
        count, unit_size, unit = multiplied.groups()
        return int(count), int(unit_size), 'ml' if unit == 'ml' else 'szt'
    for expression in (r'\b(\d+)\s*(?:pack|opakowan\w*|csomag)\b', r'\b(\d+)\s*(?:db|szt(?:uk)?)\b'):
        hits = {int(hit) for hit in re.findall(expression, text)}
        if len(hits) == 1:
            return hits.pop(), None, None
    return None


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def audit(source):
    meta = load(source / 'emag_meta.json')
    if meta['market'] != 'hu' or meta['status_filter'] != 1:
        raise ValueError('Oczekiwano zapisu aktywnych ofert eMAG HU.')
    offers = load(source / 'emag_active.json')
    source_rows = load(source / 'joined.json')
    by_id = {str(item['id']): item for item in offers}
    links = {str(item['id']): item for item in source_rows}
    if not len(by_id) == len(offers) == len(links) == len(source_rows) == meta['offers'] or by_id.keys() != links.keys():
        raise ValueError('Rozbieżność zakresu ofert i pliku powiązań.')
    if any(int(item['status']) != 1 for item in offers):
        raise ValueError('Eksport zawiera ofertę spoza aktywnego zakresu.')
    details = {}
    for file in (source / 'products').glob('*.json'):
        payload = load(file)
        product = payload['data']
        if payload['http_status'] != 200 or str(product['id']) != file.stem:
            raise ValueError('Niespójna karta produktu: ' + file.name)
        details[file.stem] = product
    rows = []
    for identifier, offer in by_id.items():
        joined = links[identifier]
        if (offer['name'], offer['part_number'], codes(offer.get('ean'))) != (
                joined['emag_title'], joined['sku'], codes(joined['ean'])):
            raise ValueError('Dane oferty nie odpowiadają zapisowi powiązań: ' + identifier)
        row = {'offer_id': identifier, 'emag_title': offer['name'], 'emag_sku': offer['part_number'],
               'emag_ean': sorted(codes(offer.get('ean')))}
        linked = joined['links']
        description = visible(offer.get('description'))
        row['emag_description_excerpt'] = description[:340]
        if not linked:
            row.update(status='missing_link', notes=['Brak produktu wskazanego przez konto Sellasist eMAG HU.'])
        elif len(linked) > 1:
            row.update(status='invalid_link', notes=['Więcej niż jedno przypisanie do oferty.'])
        else:
            link = linked[0]
            key = str(link['link']['product_id'])
            product = details.get(key)
            if (str(link['link']['external_offer_id']) != identifier or
                    str(link['link']['account_id']) != '6' or product is None):
                row.update(status='invalid_link', notes=['Identyfikator konta, oferty lub produktu jest niespójny.'])
            else:
                classify(row, offer, link, product, details, description)
        rows.append(row)
    summary = dict(Counter(row['status'] for row in rows))
    return {'snapshot': meta, 'panel': 'ono_plus', 'sellasist_account_id': 6, 'summary': summary, 'rows': rows}


def classify(row, offer, link, product, details, description):
    title = fold(offer['name'])
    target = fold(product['title'])
    excerpt = fold(description[:220])
    title_brand, target_brand, intro_brand = (matches(value, BRANDS) for value in (title, target, excerpt))
    notes, mismatch, gaps, corroboration = [], [], [], []
    components = []
    for component in link['components']:
        detail = details.get(str(component['id']))
        qty = Decimal(component['qty'])
        if detail is None or not qty.is_finite() or qty <= 0:
            gaps.append('Brak wiarygodnej karty lub ilości składnika.')
        components.append({'product_id': str(component['id']), 'qty': str(qty.normalize()) if qty.is_finite() else str(qty),
                           'title': detail['title'] if detail else component['title']})
    sku_left, sku_right = row['emag_sku'], link['sku']
    ean_left, ean_right = codes(row['emag_ean']), codes(product.get('ean'))
    sku_same = bool(sku_left and sku_right and sku_left == sku_right)
    ean_same = bool(ean_left & ean_right)
    notes.append('SKU: ' + ('zgodne' if sku_same else 'różne' if sku_left and sku_right else 'brak porównania'))
    notes.append('EAN: ' + ('wspólny' if ean_same else 'różne' if ean_left and ean_right else 'brak porównania'))
    is_set = str(product.get('as_set')) == '1'
    if sku_right != product.get('symbol') or codes(link['ean']) != ean_right or str(link['as_set']) != str(product.get('as_set')):
        gaps.append('Karta produktu i zapis powiązania zawierają różne dane.')
    if title_brand and target_brand and title_brand.isdisjoint(target_brand):
        mismatch.append('Rozłączne marki w tytułach: ' + ', '.join(sorted(title_brand)) + ' / ' + ', '.join(sorted(target_brand)))
    left_models, right_models = model(title), model(target)
    if left_models and right_models:
        if left_models.isdisjoint(right_models):
            mismatch.append('Różne modele: ' + ', '.join(sorted(left_models)) + ' / ' + ', '.join(sorted(right_models)))
        elif left_models == right_models:
            corroboration.append('Zgodny jawny model: ' + ', '.join(sorted(left_models)))
    if 'SodaStream' in title_brand & target_brand:
        left_devices = matches(title, {k: re.escape(k) for k in DEVICE})
        right_devices = matches(target, {k: re.escape(k) for k in DEVICE})
        if left_devices and right_devices and left_devices.isdisjoint(right_devices):
            mismatch.append('Różne modele saturatora: ' + ', '.join(sorted(left_devices)) + ' / ' + ', '.join(sorted(right_devices)))
        if left_devices & right_devices:
            left_colors, right_colors = color(title), color(target)
            if left_colors and right_colors and left_colors.isdisjoint(right_colors):
                gaps.append('Różne kolory w tytułach zestawu. Sprawdź, czy dotyczą saturatora czy innego składnika.')
    for field, variants in FEATURES.items():
        left, right = matches(title, variants), matches(target, variants)
        if left and right and left.isdisjoint(right):
            mismatch.append('Inny ' + field + ': ' + ', '.join(sorted(left)) + ' / ' + ', '.join(sorted(right)))
        if left and left == right:
            corroboration.append('Wspólny ' + field + ': ' + ', '.join(sorted(left)))
    left_pack, right_pack = package(title), package(target)
    if left_pack and right_pack and left_pack[2] == right_pack[2] and left_pack[1] == right_pack[1]:
        notes.append(f'Jawna liczba sztuk w tytule eMAG / Sellasist: {left_pack[0]} / {right_pack[0]}.')
        if left_pack[0] != right_pack[0]:
            gaps.append('Różne liczby w tytułach. Sprawdź, czy jednostka oznacza paczkę czy pojedynczą sztukę.')
        elif left_pack[1] is not None:
            corroboration.append('Zgodne jawne mnożenie liczby opakowań i ich jednostki.')
    if is_set:
        if not components:
            gaps.append('Karta jest zestawem, a eksport nie zawiera składników.')
        else:
            gaps.append('Potwierdź cały skład zestawu z opisu eMAG, także skład produktu bazowego.')
    elif not left_models & right_models:
        gaps.append('Brak wspólnego jawnego modelu pozwalającego potwierdzić wariant automatycznie.')
    elif left_models != right_models:
        gaps.append('Tytuły wskazują różne zestawy modeli.')
    if not sku_same or not ean_same:
        gaps.append('Nie uzyskano zgodności obu kodów produktu.')
    if title_brand and intro_brand and title_brand.isdisjoint(intro_brand):
        status = 'catalog_conflict'
        notes.append('Marka w tytule / początku opisu eMAG: ' + ', '.join(sorted(title_brand)) + ' / ' + ', '.join(sorted(intro_brand)))
    elif mismatch:
        status = 'mismatch'
    elif gaps:
        status = 'needs_review'
    else:
        status = 'confirmed'
    row.update(status=status, link_id=str(link['link']['id']), product_id=str(product['id']),
               sellasist_title=product['title'], sellasist_sku=sku_right, sellasist_ean=sorted(ean_right),
               kind='zestaw' if is_set else 'produkt', components=components,
               notes=notes + mismatch + corroboration + gaps)


def render(result):
    e = lambda text: escape(str(text))
    counts = ''.join(f'<li>{e(LABELS[k])}: <b>{v}</b></li>' for k, v in result['summary'].items())
    groups = []
    for status, label in LABELS.items():
        rows = [r for r in result['rows'] if r['status'] == status]
        if not rows:
            continue
        table = []
        for r in rows:
            comps = '; '.join(f"{i['qty']} × {i['title']} (ID {i['product_id']})" for i in r.get('components', []))
            source = '<br>'.join(e(x) for x in (r['emag_title'], 'SKU ' + str(r['emag_sku']), 'EAN ' + ', '.join(r['emag_ean'])))
            detail = '<br>'.join(e(x) for x in (r.get('sellasist_title', '—'), 'SKU ' + str(r.get('sellasist_sku') or '—'), 'EAN ' + ', '.join(r.get('sellasist_ean', [])), comps))
            note = '<br>'.join(e(x) for x in r['notes'])
            excerpt = e(r['emag_description_excerpt'])
            table.append(f"<tr><td>{e(r['offer_id'])}<br>SA {e(r.get('product_id', '—'))}</td><td>{source}<details><summary>Początek opisu eMAG</summary>{excerpt}</details></td><td>{detail}</td><td>{note}</td></tr>")
        groups.append(f'<section><h2>{e(label)} ({len(rows)})</h2><table><thead><tr><th>ID</th><th>eMAG HU</th><th>Sellasist ono_plus</th><th>Dowody i krok do sprawdzenia</th></tr></thead><tbody>{"".join(table)}</tbody></table></section>')
    return f'''<!doctype html><html lang="pl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Audyt powiązań eMAG HU</title>
<style>body{{margin:2rem auto;max-width:1450px;padding:0 1rem;font:16px/1.5 system-ui;color:#17233a}}h1,h2{{line-height:1.15}}table{{border-collapse:collapse;width:100%;font-size:.875rem;table-layout:fixed}}th,td{{border:1px solid #d6deeb;padding:.65rem;vertical-align:top;overflow-wrap:anywhere}}th{{text-align:left;background:#eaf1f9}}th:first-child{{width:7rem}}tr:nth-child(even){{background:#f5f8fc}}summary{{cursor:pointer;color:#23476e}}section{{margin-top:2rem}}</style>
<h1>Audyt powiązań eMAG HU / Sellasist ono_plus</h1><p>Dane zapisane 24.11.2026. Wynik opiera się na archiwalnym eksporcie aktywnych ofert i kart Sellasist.</p>
<ul>{counts}</ul><p>SKU i EAN są dowodem pomocniczym. Kwalifikacje są wstępne dla zestawów, sprzecznych opisów i przypadków z niejasną jednostką ilości. Pole quantity z karty produktu oznacza stan magazynowy i nie zostało użyte do liczenia sztuk w ofercie.</p>{"".join(groups)}</html>'''
