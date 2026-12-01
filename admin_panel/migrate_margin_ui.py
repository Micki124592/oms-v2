"""One-time migration of the established board into the OMS DOM namespace."""
from pathlib import Path
import re


def migrate(source: Path, target: Path):
    code = (source / 'app.js').read_text(encoding='utf-8')
    code = code.replace("const $ = id => document.getElementById(id);", "const root = document.getElementById('marginsView');\nconst $ = id => document.getElementById('margin-'+id);")
    code = code.replace('document.querySelectorAll(', 'root.querySelectorAll(')
    code = code.replace('[data-view]', '[data-margin-view]').replace('b.dataset.view', 'b.dataset.marginView')
    code = re.sub(r'id="([A-Za-z][A-Za-z0-9]*)"', r'id="margin-\1"', code)
    code = code.replace("onoplus.marginboard.assumptions.v1", "oms.marginboard.assumptions.explicit-pair.v1")
    code = code.replace("'data.json?v=20261027-purchase-gross'", "'/api/margins'")
    code = code.replace("a.purchaseBasis!=='subiekt-gross-v2'", "a.purchaseBasis!=='nexo-explicit-pair-v1'")
    code = code.replace("purchaseBasis:'subiekt-gross-v2'", "purchaseBasis:'nexo-explicit-pair-v1', purchaseRevision:data?.purchase_revision")
    # A saved default from a previous import cannot overwrite a newer source cost.
    code = code.replace("if(valid(value) && !(a.purchaseBasis", "if(valid(value) && (!data?.purchase_revision || a.purchaseRevision===data.purchase_revision) && !(a.purchaseBasis")
    code = code.replace("VAT składników · Sellasist", "Netto i brutto składników · nexo")
    code = code.replace("VAT '+nf.format(p.vat)+'% · Sellasist", "VAT '+nf.format(p.vat)+'% · wg cen nexo")
    code = code.replace("Ilości ze składu w Sellasist × ceny zakupu brutto z Subiekta, dopasowane po SKU. Netto każdego składnika = brutto / (1 + jego VAT z Sellasist).", "Ilości ze składu w Sellasist × ceny zakupu netto i brutto z odpowiednich kolumn pliku nexo, dopasowane po SKU. Każdą kwotę sumujemy oddzielnie, bez przeliczania jednej ceny na drugą.")
    code = code.replace('Przeliczenie wg stawek Sellasist', 'Kwota brutto z nexo; przy zmianie netto przeliczenie orientacyjne')
    code = code.replace("p.components?'VAT składników':'VAT '", "p.components?'kwoty składników z nexo':'VAT '")
    code = code.replace("const grossPurchase=p.components?(enteredPurchase===sourceNet?p.gross:null):", "const grossPurchase=enteredPurchase===sourceNet?p.gross:p.components?null:")
    code = code.replace("(valid(p.vat)?'VAT '+nf.format(p.vat)+'% · wg cen nexo':'Brutto: brak stawki VAT zakupu')", "(valid(p.gross)?'Netto i brutto · kolumny nexo':'Brak brutto dla ręcznie zmienionego zakupu')")
    code = code.replace("a.download='onoplus-aktywne-oferty-2026-10-23.csv'", "a.download='oms-marze-ofert.csv'")
    code = code.replace("data=await response.json();offers=data.offers;", "data=await response.json();offers=data.offers;\n    const report=data.purchase_import||{};\n    $('sourceSummary').textContent=`Zakupy: ${report.filename||'nexo'} · ${report.uniqueSkus||0} SKU · ${report.direct||0} dopasowań po SKU · ${report.bundles||0} z sumy składników · ${report.missing||0} bez kosztu. Oferty Sellasist: 23.10.2026 · prowizje dana24online: 26.10.2026. To zapis historyczny, nie bieżący odczyt API.`;\n    $('importDate').textContent=report.importedAt?'Ceny zakupu zaimportowano '+new Date(report.importedAt).toLocaleString('pl-PL'):'';")
    code = code.replace("init();", "let initialized=false;\nwindow.OMSMargins={init:()=>{if(!initialized){initialized=true;init();}}, calculate, partialCalculation, shippingCost, currentPurchase, purchasePrices, pricePair};")
    (target / 'margins.js').write_text('/* Migrated OMS margin calculations; source purchases are explicit net/gross pairs. */\n(()=>{\n'+code+'\n})();\n', encoding='utf-8')

    html = (source / 'index.html').read_text(encoding='utf-8')
    start = html.index('    <section class="metrics"')
    end = html.index('    <footer class="footnote"', start)
    fragment = html[start:end]
    dialog = html[html.index('<dialog id="detailDialog"'):html.index('<div id="toast"')]
    fragment = '<section id="marginsView" class="view-section margin-view" hidden><div class="margin-topline"><div><p class="eyebrow">RENTOWNOŚĆ / ONOPLUS</p><h2>Marże ofert</h2><p id="importDate" class="muted"></p></div><button id="export" class="button light">Eksportuj CSV</button></div><p id="sourceSummary" class="margin-source glass">Wczytuję dane ofert i aktualny cennik nexo…</p><span id="sideMissing" hidden></span>'+fragment+dialog+'<div id="toast" class="margin-toast" role="status"></div></section>'
    fragment = fragment.replace('data-view=', 'data-margin-view=')
    fragment = re.sub(r'id="([A-Za-z][A-Za-z0-9]*)"', lambda m: m[0] if m[1]=='marginsView' else f'id="margin-{m[1]}"', fragment)
    fragment = fragment.replace('aria-labelledby="detailTitle"','aria-labelledby="margin-detailTitle"')
    fragment = fragment.replace('<span class="notice-icon">i</span>', '')
    (target / 'margins.fragment.html').write_text(fragment, encoding='utf-8')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    migrate(args.source, Path(__file__).with_name('static'))
