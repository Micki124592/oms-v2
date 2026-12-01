/* Migrated OMS margin calculations; source purchases are explicit net/gross pairs. */
(()=>{
'use strict';
const root = document.getElementById('marginsView');
const $ = id => document.getElementById('margin-'+id);
const nf = new Intl.NumberFormat('pl-PL', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const ni = new Intl.NumberFormat('pl-PL');
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = value => value === null || value === undefined || String(value).trim() === '' ? null : Number(String(value).replace(',', '.'));
const valid = value => value !== null && Number.isFinite(value) && value >= 0;
const key = r => `${r.account_id}:${r.offer_id}`;
const storageKey = 'oms.marginboard.assumptions.explicit-pair.v1';
let data, offers = [], assumptions = {}, page = 1, tab = 'all', sort = null, sortDirection = 1, selected = null, lastFocus = null;
try {assumptions = JSON.parse(localStorage.getItem(storageKey) || '{}'); if (!assumptions || typeof assumptions !== 'object' || Array.isArray(assumptions)) assumptions = {};} catch {assumptions = {};}

function savedInputs(row) {
  const a = assumptions[key(row)];
  if (!a && !row.allegro_fees) return undefined;
  return {...a, currency:a?.currency || row.currency || '', vat:a?.vat ?? row.allegro_sale_vat ?? row.catalog_vat,
    purchase:currentPurchase(row),
    fee:valid(num(a?.fee)) ? a.fee : apiFeeNet(row, num(a?.feeVat) ?? 23), feeVat:a?.feeVat ?? '23'};
}
function apiFeeNet(row, vat=23) {
  const fees = row.allegro_fees?.commissions;
  if (!fees?.length || !valid(vat)) return null;
  let total=0;
  for (const f of fees) {
    if (f.fee.currency !== 'PLN' || !valid(num(f.fee.amount)) || !['GROSS','NET'].includes(f.fee.tax)) return null;
    total += num(f.fee.amount) / (f.fee.tax === 'GROSS' ? 1+vat/100 : 1);
  }
  return Math.round((total+Number.EPSILON)*100)/100;
}
function shippingCost(row, input=savedInputs(row)||{}) {
  if(row.integration!=='allegro') return {ready:true,net:0,gross:0,mode:'outside',label:'Poza zakresem'};
  const mode=input.shippingMode||'smart_delivery';
  if((input.currency||row.currency)!=='PLN')return {ready:false,label:'Potwierdź PLN'};
  if(mode==='included')return {ready:true,net:0,gross:0,mode,label:'W pozostałych kosztach'};
  const vat=num(input.shippingVat??23), units=num(input.shippingUnits??1);
  if(!valid(vat)||vat>100||!Number.isInteger(units)||units<1)return {ready:false,label:'Uzupełnij VAT / ilość'};
  const sale=num(row.offer_price_sellasist), enteredBasket=num(input.shippingBasket);
  const basket=enteredBasket===null?(valid(sale)?Math.round(sale*units*100)/100:null):enteredBasket;
  let parcelGross;
  if(mode==='manual')parcelGross=num(input.shippingGross);
  else if(mode==='smart_delivery'){
    if(!valid(basket)||basket<30)return {ready:false,mode,basket,label:'Koszyk poniżej 30 zł · podaj koszt'};
    parcelGross=basket<45?0.99:basket<65?1.99:basket<100?3.69:basket<150?6.19:7.99;
  }else return {ready:false,label:'Wybierz metodę dostawy'};
  if(!valid(parcelGross))return {ready:false,label:'Podaj koszt dostawy'};
  const gross=parcelGross/units, net=gross/(1+vat/100);
  return {ready:true,mode,basket,units,vat,parcelGross,gross,net,label:mode==='manual'?'Koszt ręczny':'Smart! · Delivery punkt / automat'};
}
function shippingCell(row) {
  const s=shippingCost(row);
  if(s.mode==='outside')return '<span class="cell-sub">—</span>';
  if(!s.ready)return '<span class="missing-price">—</span><span class="cell-sub shipping-note">'+escapeHtml(s.label)+'</span>';
  if(s.mode==='included')return '<span class="cell-sub shipping-note">W pozostałych kosztach</span>';
  return pricePair(s.net,s.gross,'PLN')+`<span class="cell-sub shipping-note">${escapeHtml(s.label)}</span><span class="cell-sub">${s.units} szt. / paczkę · szacunek</span>`;
}
function productThumbnail(row) {
  const [kind,initials]=iconFor(row), fallback=`<span class="product-initials">${escapeHtml(initials)}</span>`;
  let url;
  try {const u=new URL(row.thumbnail_url);if(u.protocol==='https:'&&!u.username&&!u.password&&!u.search&&!u.hash&&(u.hostname==='imge.pl'||u.hostname.endsWith('.allegroimg.com')))url=u.href;}catch{}
  return `<span class="product-icon ${kind}" title="${escapeHtml(url?row.thumbnail_source:'Brak zdjęcia w danych')}">${fallback}${url?`<img class="offer-thumbnail" src="${escapeHtml(url)}" alt="${escapeHtml(row.offer_title||row.product_title)}" width="48" height="48" loading="lazy" decoding="async" referrerpolicy="no-referrer">`:''}</span>`;
}
function shippingControls(row,a) {
  if(row.integration!=='allegro')return '';
  const mode=a.shippingMode||'smart_delivery';
  return `<section class="detail-section"><h3>Dostawa Allegro · koszt na sztukę</h3><p class="calc-note">Domyślny scenariusz: Smart!, Allegro Delivery do punktu / automatu, 1 sztuka i 1 paczka. Wartość koszyka to cena oferty × liczba sztuk. To szacunek, bez potwierdzenia metody dostawy w ofercie i naliczonych rozliczeń. Kurier, kolejne paczki i dopłaty wymagają kosztu ręcznego.</p><div class="shipping-tiers">Koszyk brutto → koszt paczki brutto<br>30–44,99 zł → 0,99 zł · 45–64,99 zł → 1,99 zł · 65–99,99 zł → 3,69 zł · 100–149,99 zł → 6,19 zł · od 150 zł → 7,99 zł</div><div class="calc-grid"><label>Sposób liczenia dostawy<select id="margin-calcShippingMode"><option value="smart_delivery" ${mode==='smart_delivery'?'selected':''}>Smart! Delivery · punkt / automat</option><option value="manual" ${mode==='manual'?'selected':''}>Ręczny koszt paczki</option><option value="included" ${mode==='included'?'selected':''}>Już w pozostałych kosztach</option></select></label><label>Sztuk tej oferty w jednej paczce<input id="margin-calcShippingUnits" type="number" min="1" step="1" value="${escapeHtml(a.shippingUnits??1)}"><small>Koszt paczki dzielony przez tę liczbę. Dla zestawu: jedna sztuka oznacza cały zestaw.</small></label><label>Wartość koszyka brutto (PLN)<input id="margin-calcShippingBasket" type="number" min="0" step="0.01" value="${escapeHtml(a.shippingBasket??'')}" placeholder="Automatycznie: cena × sztuki"><small>Do progu Smart!, bez dostawy. Przy mieszanym koszyku ustaw również ręczny koszt przypisany tej ofercie.</small></label><label>Ręczny koszt paczki brutto (PLN)<input id="margin-calcShippingGross" type="number" min="0" step="0.01" value="${escapeHtml(a.shippingGross??'')}" placeholder="Dla trybu ręcznego; 0 jeśli brak"></label><label>VAT usługi dostawy (%)<input id="margin-calcShippingVat" type="number" min="0" max="100" step="0.01" value="${escapeHtml(a.shippingVat??23)}"><small>Domyślnie 23% — potwierdź według faktury. Stawka niezależna od VAT towaru.</small></label></div><div id="margin-shippingPreview" class="fee-box" aria-live="polite"></div><p class="calc-note">10,49 zł to maksymalna kwota w cenniku poza Smart!, a nie próg dopłaty. Dla koszyka poniżej 30 zł podaj koszt ręczny albo rzeczywistą wartość koszyka. Kwota ręczna oznacza koszt ponoszony przez sprzedawcę; dostawy opłacane przez kupującego wymagają osobnego rozliczenia przychodu i prowizji.</p><a class="detail-link" href="https://help.allegro.com/pl/fees/delivery" target="_blank" rel="noopener noreferrer">Źródło: opłaty za dostawę Allegro ↗</a></section>`;
}
function feeCell(row, type) {
  if (row.allegro_fees) {
    const list=row.allegro_fees.commissions.filter(f=>f.type===type);
    if (!list.length && type==='commissionFeatureFee') return pricePair(0,0,'PLN')+'<span class="cell-sub">brak w wycenie</span>';
    if (list.length===1) {const f=list[0].fee, rate=num(assumptions[key(row)]?.feeVat)??23, amount=num(f.amount), net=f.tax==='NET'?amount:f.tax==='GROSS'?amount/(1+rate/100):null, gross=f.tax==='GROSS'?amount:f.tax==='NET'?amount*(1+rate/100):null; return pricePair(net,gross,f.currency)+`<span class="cell-sub">VAT opłat ${nf.format(rate)}% · założenie</span><span class="cell-sub">kalkulator Allegro</span>`;}
  }
  const a=assumptions[key(row)];
  return type==='commissionFee' && valid(num(a?.fee)) ? `<span class="money">${nf.format(num(a.fee))}<span>zł</span></span><span class="cell-sub">ręczna suma prowizji netto</span>` : '<span class="fee-placeholder">—</span><span class="cell-sub">Do uzupełnienia</span>';
}
function allegroFeeDetails(row) {
  const fees=row.allegro_fees;if(!fees)return '';
  const line=f=>{const v=num(assumptions[key(row)]?.feeVat)??23, amount=num(f.fee.amount), net=f.fee.tax==='NET'?amount:f.fee.tax==='GROSS'?amount/(1+v/100):null, gross=f.fee.tax==='GROSS'?amount:f.fee.tax==='NET'?amount*(1+v/100):null;return `<div class="calc-breakdown"><span>${escapeHtml(f.name)}</span>${pricePair(net,gross,f.fee.currency)}</div>`;};
  return `<section class="detail-section"><h3>Opłaty Allegro · dana24online</h3><p class="bom-note">Wycena z 26.10.2026 dla 1 sztuki na allegro.pl, przy dopłacie kupującego do dostawy 0 zł. To kalkulator, nie historia naliczonych opłat.</p><div class="fee-box">${fees.commissions.map(line).join('')}</div><h3 style="margin-top:16px">Opłaty okresowe</h3>${fees.recurring.length ? '<div class="fee-box">'+fees.recurring.map(f=>line(f)+`<small>Cykl: ${escapeHtml(f.cycleDuration==='PT24H'?'1 dzień':f.cycleDuration==='PT240H'?'10 dni':f.cycleDuration || 'według Allegro')}</small>`).join('')+'</div>' : '<p class="bom-note">Kalkulator nie zwrócił opłat okresowych.</p>'}<p class="calc-note">Dostawa Smart! jest liczona osobno poniżej. Ads i koszt opłat okresowych przypadający na sprzedaną sztukę uzupełnij w pozostałych kosztach. Wycena może uwzględniać promocje konta; kwoty nie są pobranymi rozliczeniami.</p></section>`;
}
function calculate(row, input = savedInputs(row)) {
  if (!input) return {ready:false};
  const sale = num(row.offer_price_sellasist), vat = num(input.vat), purchase = num(input.purchase), fee = num(input.fee), other = num(input.other);
  if (input.currency !== 'PLN' || !input.confirmVat || ![sale, vat, purchase, fee, other].every(valid) || sale <= 0 || vat > 100) return {ready:false};
  const shipping=shippingCost(row,input);
  if(!shipping.ready || (row.integration==='allegro' && !input.shippingReviewed))return {ready:false};
  const net = sale / (1 + vat / 100), margin = net - purchase - fee - shipping.net - other;
  return {ready:true, net, purchase, fee, other, shipping, margin, percent: margin / net * 100};
}
function partialCalculation(row, input=savedInputs(row)) {
  if (!input) return {ready:false};
  const sale=num(row.offer_price_sellasist), vat=num(input.vat), purchase=num(input.purchase), fee=num(input.fee);
  if (input.currency!=='PLN' || ![sale,vat,purchase,fee].every(valid) || sale<=0 || vat>100) return {ready:false};
  const shipping=shippingCost(row,input);
  if(!shipping.ready||shipping.mode==='included')return {ready:false};
  const net=sale/(1+vat/100), margin=net-purchase-fee-shipping.net;
  return {ready:true, partial:true, net, purchase, fee, shipping, margin, percent:margin/net*100};
}
function displayCalculation(row) {
  const full=calculate(row);
  return full.ready ? full : partialCalculation(row);
}
function offerStatus(row) {
  const input=savedInputs(row), full=calculate(row), hasFee=valid(num(input?.fee));
  if (full.ready) return {style:'ready',label:'Marża po kosztach',note:'Uwzględnia podane koszty'};
  if (currentPurchase(row)===null) return {style:'missing',label:'Brak zakupu',note:hasFee?'Prowizje są dostępne':missingReason(row)};
  if (!hasFee) return {style:'missing',label:'Brak prowizji',note:'Nie pobrano opłat dla tego konta'};
  const pending=[], shipping=shippingCost(row,input);
  if(!shipping.ready)pending.push('koszt dostawy / koszyk');
  if(row.integration==='allegro'&&!input.shippingReviewed)pending.push('potwierdzenie dostawy');
  if (input.currency!=='PLN') pending.push('waluta');
  if (!valid(num(input.vat))) pending.push('VAT sprzedaży');
  if (!valid(num(input.other))) pending.push('pozostałe koszty');
  if (!input.confirmVat) pending.push('potwierdzenie VAT');
  return {style:'partial',label:row.allegro_fees?'Prowizje pobrane':'Prowizje wpisane',
    note:pending.length?'Do pełnej marży: '+pending.join(', '):'Sprawdź cenę i stawki VAT'};
}
function partialResultDetails(row) {
  if (calculate(row).ready) return '';
  const c=partialCalculation(row);
  if (!c.ready) return '';
  const vat=num(savedInputs(row)?.feeVat)??23;
  return `<section class="detail-section"><h3>Wynik po zakupie, prowizjach i dostawie · częściowy</h3><div class="calc-output"><div class="calc-breakdown"><span>Sprzedaż netto</span><span>${nf.format(c.net)} zł</span></div><div class="calc-breakdown"><span>Zakup netto</span><span>− ${nf.format(c.purchase)} zł</span></div><div class="calc-breakdown"><span>Prowizje netto</span><span>− ${nf.format(c.fee)} zł</span></div><div class="calc-breakdown"><span>Dostawa netto / szt.</span><span>− ${nf.format(c.shipping.net)} zł${c.shipping.mode==='included'?' · już w innych kosztach':''}</span></div><strong>${nf.format(c.margin)} zł <small>· ${nf.format(c.percent)}%</small></strong></div><p class="calc-note">Szacunek po zakupie, prowizjach i dostawie według wybranego scenariusza. Bez Ads, opakowania i pozostałych kosztów; ich brak nie oznacza kosztu zero. VAT opłat do przeliczenia: ${nf.format(vat)}% — do potwierdzenia. Pełna marża pojawi się po podaniu pozostałych kosztów oraz potwierdzeniu VAT i scenariusza dostawy poniżej. Jeśli dostawa była już wpisana w pozostałych kosztach, wybierz odpowiedni tryb, aby nie odjąć jej drugi raz.</p></section>`;
}
function matched(row) {return valid(num(row.purchase_price_net_pln));}
function currentPurchase(row) {
  const a=assumptions[key(row)], value=num(a?.purchase), legacy=num(row.purchase_legacy_net_pln);
  // Previously saved calculator forms copied the imported gross amount into
  // the net input. Replace that default, preserving actual manual net overrides.
  if(valid(value) && (!data?.purchase_revision || a.purchaseRevision===data.purchase_revision) && !(a.purchaseBasis!=='nexo-explicit-pair-v1' && valid(legacy) && value===legacy))return value;
  return num(row.purchase_price_net_pln);
}
function pricePair(net, gross, currency='PLN') {
  const value=n=>valid(n)?nf.format(n):'—';
  const unit=escapeHtml(currency||'');
  return `<span class="price-pair"><span class="price-amount"><b>${value(gross)}</b> ${unit}<em>brutto</em></span><span class="price-amount"><b>${value(net)}</b> ${unit}<em>netto</em></span></span>`;
}
function salePrices(row) {
  const a=assumptions[key(row)], vat=num(a?.vat ?? row.allegro_sale_vat ?? row.catalog_vat), gross=num(row.offer_price_sellasist);
  return {gross, net:valid(gross)&&valid(vat)&&vat<=100?gross/(1+vat/100):null, vat,
    currency:a?.currency||row.currency||''};
}
function purchasePrices(row) {
  const a=assumptions[key(row)], net=currentPurchase(row), vat=num(row.purchase_vat_rate);
  const override=net!==num(row.purchase_price_net_pln);
  const components=row.purchase_cost_method==='bundle_components';
  const gross=!override&&valid(num(row.purchase_price_gross_pln))?num(row.purchase_price_gross_pln):components ? null : (valid(net)&&valid(vat)&&vat<=100?net*(1+vat/100):null);
  return {net,gross,vat,components};
}
function salePriceCell(row) {
  const p=salePrices(row);
  return pricePair(p.net,p.gross,p.currency)+`<span class="cell-sub">${valid(p.vat)?'VAT '+nf.format(p.vat)+'%':'Brak stawki VAT'}${row.allegro_checked_at?' · Allegro 26.10':''}${!p.currency?' · waluta do potwierdzenia':''}</span>`;
}
function purchasePriceCell(row) {
  const p=purchasePrices(row);
  if(p.net===null)return `<span class="missing-price">—</span><span class="missing-label">${escapeHtml(missingReason(row))}</span>`;
  return pricePair(p.net,p.gross,'PLN')+`<span class="cell-sub">${purchaseOrigin(row)}</span><span class="cell-sub">${p.components?(p.gross!==null?'Netto i brutto składników · nexo':'Brutto: brak VAT składnika lub zmieniono koszt zestawu'):(valid(p.gross)?'Netto i brutto · kolumny nexo':'Brak brutto dla ręcznie zmienionego zakupu')}</span>`;
}
function purchaseOrigin(row) {
  const a = assumptions[key(row)];
  if (currentPurchase(row) === null) return missingReason(row);
  if (a && currentPurchase(row) !== num(row.purchase_price_net_pln)) return 'wartość lokalna';
  return row.purchase_cost_method === 'bundle_components' ? 'suma składników zestawu' : 'dopasowano po SKU';
}
function missingReason(row) {
  if (row.purchase_match_status === 'brak_skladu_zestawu') return 'Brak składu zestawu';
  if (row.purchase_bundle?.missing_count) return `Brak cen składników (${row.purchase_bundle.missing_count})`;
  return 'Brak w cenniku';
}
function bundleDetails(row) {
  const bundle = row.purchase_bundle;
  if (!bundle) return '';
  const errors = {brak_ceny_sku:'Brak ceny SKU', brak_produktu:'Brak produktu', brak_wariantu:'Brak wariantu',
    brak_vat_zakupu:'Brak VAT zakupu', brak_skladu_zestawu:'Brak składu', cykl_zestawow:'Zapętlony skład', nieprawidlowa_ilosc:'Brak poprawnej ilości', brak_cen_skladnikow:'Niepełny koszt składników'};
  const entries = (items, depth=0) => items.map(c => `<tr><td style="padding-left:${12+depth*12}px"><strong>${escapeHtml(c.title)}</strong><small>SKU: ${escapeHtml(c.sku || '—')}</small></td><td>${escapeHtml(c.quantity ?? '—')}</td><td>${valid(num(c.unit_net_pln)) ? pricePair(num(c.unit_net_pln),num(c.unit_gross_pln),'PLN') : '<span class="bom-missing">'+escapeHtml(errors[c.status] || 'Brak kosztu')+'</span>'}</td><td>${valid(num(c.line_net_pln)) ? pricePair(num(c.line_net_pln),num(c.line_gross_pln),'PLN') : '—'}</td></tr>${c.components?.length ? entries(c.components,depth+1) : ''}`).join('');
  const complete = bundle.total_net_pln !== null;
  return `<section class="detail-section"><h3>Koszt składników zestawu</h3><p class="bom-note">Ilości ze składu w Sellasist × ceny zakupu netto i brutto z odpowiednich kolumn pliku nexo, dopasowane po SKU. Każdą kwotę sumujemy oddzielnie, bez przeliczania jednej ceny na drugą.</p>${bundle.components.length ? `<div class="bom-scroll"><table class="bom-table"><thead><tr><th>SKŁADNIK</th><th>ILOŚĆ</th><th>CENA / SZT.</th><th>KOSZT SKŁADNIKA</th></tr></thead><tbody>${entries(bundle.components)}</tbody></table></div>` : '<p class="calc-note">Brak składu zestawu w pobranych danych Sellasist.</p>'}<div class="bom-total"><span>${complete ? 'Suma kosztów netto zestawu' : 'Znana część kosztu · suma niepełna'}</span><strong>${complete?pricePair(num(bundle.total_net_pln),num(bundle.total_gross_pln),'PLN'):nf.format(num(bundle.known_subtotal_net_pln))+' zł netto'}</strong></div>${!complete ? '<p class="calc-note">Pełny koszt zestawu pozostaje niedostępny, dopóki nie uzupełnisz brakujących składników. Znana część kosztu nie jest używana do liczenia marży.</p>' : ''}${row.purchase_cost_method === 'sku' ? '<p class="bom-note">Zestaw ma własną cenę zakupu po SKU w cenniku Subiekta. To ona jest podstawą marży; suma składników służy do porównania.</p>' : ''}</section>`;
}
function stateOf(row) {return offerStatus(row).style;}
function filterRows() {
  const query = $('search').value.trim().toLocaleLowerCase('pl');
  const account = $('account').value, mode = $('completeness').value;
  const result = offers.filter(r => {
    if (tab === 'allegro' && r.integration !== 'allegro' || tab === 'other' && r.integration === 'allegro') return false;
    if (account && String(r.account_id) !== account) return false;
    if (query && ![r.sku,r.ean,r.product_title,r.offer_title,r.offer_id,r.account].join(' ').toLocaleLowerCase('pl').includes(query)) return false;
    const purchase = currentPurchase(r), calc = displayCalculation(r);
    if (mode === 'fees_fetched' && !r.allegro_fees) return false;
    if (mode === 'fee_missing' && valid(num(savedInputs(r)?.fee))) return false;
    if (mode === 'matched' && purchase === null || mode === 'missing' && purchase !== null || mode === 'calculated' && !calc.ready || mode === 'loss' && (!calc.ready || calc.margin >= 0)) return false;
    return true;
  });
  if (sort) result.sort((a,b) => {
    const field = r => sort === 'sale' ? num(r.offer_price_sellasist) : sort === 'purchase' ? currentPurchase(r) : displayCalculation(r).ready ? displayCalculation(r).margin : null;
    const x = field(a), y = field(b);
    return x === null && y === null ? 0 : x === null ? 1 : y === null ? -1 : (x-y)*sortDirection;
  });
  return result;
}
function iconFor(row) {
  const title = (row.product_title || '').toUpperCase();
  if (title.includes('SODASTREAM')) return ['soda','SS'];
  if (title.includes('ORAL') || title.includes('PHILIPS')) return ['oral', title.includes('ORAL') ? 'OB' : 'PH'];
  return ['other', title.includes('ANGELCARE') ? 'AC' : title.includes('KINDII') ? 'KI' : title.slice(0,2)];
}
function render() {
  const rows = filterRows(), size = Number($('pageSize').value), pages = Math.max(1,Math.ceil(rows.length/size));
  page = Math.min(page,pages);
  $('resultCount').textContent = ni.format(rows.length);
  $('filterStatus').textContent = `${ni.format(rows.length)} aktywnych ofert${$('completeness').value !== 'all' || $('account').value || $('search').value ? ' · zastosowano filtry' : ' · wyświetlane są wyłącznie aktywne oferty'}`;
  $('offerRows').innerHTML = rows.slice((page-1)*size,page*size).map(r => {
    const c = displayCalculation(r), a = assumptions[key(r)], [kind,initials] = iconFor(r), info = offerStatus(r), state = info.style, purchase = currentPurchase(r);
    const label = info.label;
    const sale = num(r.offer_price_sellasist);
    return `<tr class="offer-row" data-key="${escapeHtml(key(r))}" tabindex="0" aria-label="Szczegóły: ${escapeHtml(r.offer_title || r.product_title)}"><td><div class="product-cell">${productThumbnail(r)}<div><div class="product-title" title="${escapeHtml(r.offer_title || r.product_title)}">${escapeHtml(r.offer_title || r.product_title)}</div><div class="product-meta"><span>SKU: ${escapeHtml(r.sku || '—')}</span><span>·</span><span>${escapeHtml(r.offer_id)}</span>${r.as_set === '1' ? '<span class="set-tag">ZESTAW</span>' : ''}</div></div></div></td><td class="account-cell"><strong title="${escapeHtml(r.account)}">${escapeHtml(r.account)}</strong><span class="market-name ${r.integration === 'allegro' ? 'allegro' : ''}">${r.integration === 'allegro' ? 'allegro' : 'marketplace'}</span></td><td>${salePriceCell(r)}</td><td>${purchasePriceCell(r)}</td><td>${feeCell(r,'commissionFee')}</td><td>${feeCell(r,'commissionFeatureFee')}</td><td>${shippingCell(r)}</td><td>${c.ready ? `<span class="money ${c.margin < 0 ? 'negative' : 'positive'}">${nf.format(c.margin)}<span>zł</span></span><span class="cell-sub">${nf.format(c.percent)}% · ${c.partial ? 'po zakupie, prowizjach i dostawie' : 'po podanych kosztach'}</span>` : '<span class="missing-price">—</span><span class="cell-sub">Niepełne dane</span>'}</td><td><span class="status-pill ${state}" title="${escapeHtml(info.note)}">${label}</span><span class="cell-sub status-note">${escapeHtml(info.note)}</span></td><td><button class="row-arrow" aria-label="Otwórz szczegóły oferty ${escapeHtml(r.offer_id)}">›</button></td></tr>`;
  }).join('') || '<tr><td colspan="10" class="empty">Brak ofert spełniających wybrane kryteria.<br><small>Wyczyść filtry lub zmień wyszukiwanie.</small></td></tr>';
  $('rangeLabel').textContent = rows.length ? `Pokazano ${ni.format((page-1)*size+1)}–${ni.format(Math.min(page*size,rows.length))} z ${ni.format(rows.length)} ofert` : '0 ofert';
  $('pageLabel').textContent = `${page} / ${pages}`;
  $('prev').disabled = page <= 1; $('next').disabled = page >= pages;
  $('calculated').textContent = ni.format(offers.filter(r => displayCalculation(r).ready).length);
  root.querySelectorAll('.nav-item').forEach(b => b.classList.toggle('selected', (b.dataset.marginView === 'all' && !['missing','calculated'].includes($('completeness').value)) || b.dataset.marginView === $('completeness').value));
}
function setView(view) {
  $('completeness').value = view;
  if (view === 'all') {$('search').value=''; $('account').value=''; tab='all'; updateTabs();}
  page=1; render();
}
function updateTabs() {root.querySelectorAll('[data-tab]').forEach(b=>{b.classList.toggle('current',b.dataset.tab===tab); b.setAttribute('aria-pressed',String(b.dataset.tab===tab));});}
function toast(message) {$('toast').textContent=message; $('toast').classList.add('show'); setTimeout(()=>$('toast').classList.remove('show'),3000);}
function inputValues() {
  return {currency:$('calcCurrency').value, vat:$('calcVat').value, purchase:$('calcPurchase').value, fee:$('calcFee').value, feeVat:$('calcFeeVat')?.value, other:$('calcOther').value, confirmVat:$('calcConfirm').checked, purchaseBasis:'nexo-explicit-pair-v1', purchaseRevision:data?.purchase_revision, shippingMode:$('calcShippingMode')?.value, shippingUnits:$('calcShippingUnits')?.value, shippingBasket:$('calcShippingBasket')?.value, shippingGross:$('calcShippingGross')?.value, shippingVat:$('calcShippingVat')?.value, shippingReviewed:$('calcShippingReviewed')?.checked};
}
function updateCalc() {
  const enteredPurchase=num($('calcPurchase').value), enteredSaleVat=num($('calcVat').value);
  const p=purchasePrices(selected), sourceNet=num(selected.purchase_price_net_pln);
  const grossPurchase=enteredPurchase===sourceNet?p.gross:p.components?null:(valid(enteredPurchase)&&valid(p.vat)?enteredPurchase*(1+p.vat/100):null);
  if($('calcPurchaseGross')) $('calcPurchaseGross').innerHTML='<span>Zakup brutto · '+(p.components?'kwoty składników z nexo':'VAT '+(valid(p.vat)?nf.format(p.vat)+'%':'nieznany'))+'</span><strong>'+(grossPurchase===null?'—':nf.format(grossPurchase)+' PLN')+'</strong><small>Kwota brutto z nexo; przy zmianie netto przeliczenie orientacyjne</small>';
  const input=inputValues(), shipping=shippingCost(selected,input);
  if($('shippingPreview'))$('shippingPreview').innerHTML=shipping.ready?(shipping.mode==='included'?'Dostawa jest już w pozostałych kosztach — nie odejmujemy jej ponownie.':`Koszt na sztukę: ${pricePair(shipping.net,shipping.gross,'PLN')}<small>${escapeHtml(shipping.label)} · koszt paczki ${nf.format(shipping.parcelGross)} zł brutto / ${shipping.units} szt. · VAT ${nf.format(shipping.vat)}%</small>`):escapeHtml(shipping.label);
  for(const id of ['calcShippingBasket','calcShippingUnits','calcShippingGross','calcShippingVat'])if($(id))$(id).disabled=input.shippingMode==='included'||(id==='calcShippingGross'&&input.shippingMode!=='manual')||(id==='calcShippingBasket'&&input.shippingMode!=='smart_delivery');
  const c=calculate(selected,input);
  if (!c.ready) {$('calcOutput').innerHTML = 'Uzupełnij wszystkie pola i potwierdź walutę, VAT oraz dostawę, aby zobaczyć marżę. Wpisz 0, jeżeli dany koszt nie występuje.'; return;}
  $('calcOutput').innerHTML = `<div class="calc-breakdown"><span>Sprzedaż netto</span><span>${nf.format(c.net)} zł</span></div><div class="calc-breakdown"><span>Zakup netto</span><span>− ${nf.format(c.purchase)} zł</span></div><div class="calc-breakdown"><span>Prowizja netto</span><span>− ${nf.format(c.fee)} zł</span></div><div class="calc-breakdown"><span>Dostawa netto / szt.</span><span>− ${nf.format(c.shipping.net)} zł${c.shipping.mode==='included'?' · już w innych kosztach':''}</span></div><div class="calc-breakdown"><span>Pozostałe koszty netto</span><span>− ${nf.format(c.other)} zł</span></div><hr style="border:0;border-top:1px solid #dce9e0"><span>Marża po podanych kosztach / szt.</span><strong style="color:${c.margin<0?'#b4665e':'#397459'}">${nf.format(c.margin)} zł <span style="font-size:13px;font-weight:500">· ${nf.format(c.percent)}%</span></strong>`;
}
function openDetail(row) {
  selected=row; lastFocus=document.activeElement;
  const a=savedInputs(row)||{}, original=num(row.purchase_price_net_pln);
  $('detailContent').innerHTML = `<span class="mini-badge">AKTYWNA OFERTA · ${escapeHtml(row.account)}</span><h2 id="margin-detailTitle">${escapeHtml(row.offer_title || row.product_title)}</h2><div class="detail-meta">SKU: ${escapeHtml(row.sku)} · EAN: ${escapeHtml(row.ean || '—')}<br>Oferta: ${escapeHtml(row.offer_id)}${row.integration === 'allegro' && /^\d+$/.test(row.offer_id) ? ` · <a class="detail-link" href="https://allegro.pl/oferta/${encodeURIComponent(row.offer_id)}" target="_blank" rel="noopener noreferrer">Otwórz na Allegro ↗</a>` : ''}</div><section class="detail-section"><h3>Dane źródłowe</h3><div class="detail-facts"><label>Cena sprzedaży${salePriceCell(row)}</label><label>Cena zakupu${purchasePriceCell(row)}</label><label>Kategoria marketplace<strong>${escapeHtml(row.marketplace_category_id || 'Brak danych')}</strong></label><label>Ostatnia synchronizacja oferty<strong>${escapeHtml(row.last_sync || 'Brak informacji')}</strong></label></div></section>${bundleDetails(row)}${allegroFeeDetails(row)}${partialResultDetails(row)}${shippingControls(row,a)}<section class="detail-section"><h3>Wyliczenie dla jednej sprzedanej sztuki</h3><p class="calc-note">Wpisz rzeczywistą prowizję netto w złotych, uwzględniając progi i opłaty danej oferty. Pozostałe koszty obejmują opakowanie i reklamę przypisane do sztuki. Dostawa jest odejmowana osobno; jeśli jest już w innych kosztach, zaznacz tryb „Już w pozostałych kosztach”.</p><div class="calc-grid"><label>Waluta sprzedaży<select id="margin-calcCurrency"><option value="">Potwierdź walutę</option><option value="PLN" ${a.currency==='PLN'?'selected':''}>PLN</option></select></label><label>VAT sprzedaży (%)<input id="margin-calcVat" type="number" min="0" max="100" step="0.01" value="${escapeHtml(a.vat ?? row.allegro_sale_vat ?? row.catalog_vat ?? '')}" placeholder="Stawka dla tej oferty"></label><label>Zakup netto (PLN)<input id="margin-calcPurchase" type="number" min="0" step="0.01" value="${escapeHtml((valid(num(a.purchase)) ? a.purchase : row.purchase_price_net_pln) ?? '')}" placeholder="Cena zakupu netto"></label><div class="calc-price-complement" id="margin-calcPurchaseGross"></div><label>Suma prowizji netto (PLN / szt.)<input id="margin-calcFee" type="number" min="0" step="0.01" value="${escapeHtml(a.fee ?? '')}" placeholder="Kwota, np. 8,50"></label>${row.allegro_fees ? `<label>VAT opłat Allegro (%)<input id="margin-calcFeeVat" type="number" min="0" max="100" step="0.01" value="${escapeHtml(a.feeVat ?? '23')}"><small>23% to założenie; potwierdź według faktury. Zmiana przeliczy prowizje na netto.</small></label>` : ''}<label>Pozostałe koszty netto (PLN / szt.; bez osobnej dostawy)<input id="margin-calcOther" type="number" min="0" step="0.01" value="${escapeHtml(a.other ?? '')}" placeholder="Wpisz 0, jeżeli brak"></label></div><label class="checkbox-label"><input id="margin-calcConfirm" type="checkbox" ${a.confirmVat?'checked':''}>Potwierdzam walutę, VAT sprzedaży oraz VAT opłat dla tej oferty. Liczę koszty netto z odliczeniem VAT od zakupów i opłat.</label>${row.integration==='allegro'?`<label class="checkbox-label"><input id="margin-calcShippingReviewed" type="checkbox" ${a.shippingReviewed?'checked':''}>Potwierdzam scenariusz dostawy i jej VAT. Dostawa nie jest policzona podwójnie w pozostałych kosztach.</label>`:''}<div class="calc-output" id="margin-calcOutput" aria-live="polite"></div><div class="dialog-actions"><button class="button primary-button" id="margin-saveCalc">Zapisz założenia w przeglądarce</button><button class="button" id="margin-clearCalc">Usuń założenia</button></div><p class="dialog-footnote">Założenia są zapisywane tylko w tej przeglądarce i nie zmieniają Sellasist ani cen ofert. Wyliczenie obejmuje podane koszty; nie jest zyskiem netto firmy. Dla sprzedaży w innych walutach potrzebne są kurs i zasady VAT — takie wyliczenia nie są jeszcze dostępne.</p></section>`;
  for(const id of ['calcCurrency','calcVat','calcPurchase','calcFee','calcOther','calcConfirm']) $(id).addEventListener('input',updateCalc);
  for(const id of ['calcShippingMode','calcShippingUnits','calcShippingBasket','calcShippingGross','calcShippingVat','calcShippingReviewed'])if($(id))$(id).addEventListener('input',updateCalc);
  if ($('calcFeeVat')) $('calcFeeVat').addEventListener('input',()=>{
    const fee=apiFeeNet(row,num($('calcFeeVat').value));$('calcFee').value=fee===null?'':fee;updateCalc();
  });
  $('saveCalc').addEventListener('click',()=>{
    const input=inputValues(); const previous=assumptions[key(row)];
    assumptions[key(row)]=input;
    try{localStorage.setItem(storageKey,JSON.stringify(assumptions));}catch{if(previous)assumptions[key(row)]=previous;else delete assumptions[key(row)];toast('Nie udało się zapisać. Sprawdź ustawienia przeglądarki.');return;}
    render();toast('Zapisano założenia dla tej oferty.');
  });
  $('clearCalc').addEventListener('click',()=>{
    const previous=assumptions[key(row)];delete assumptions[key(row)];
    try{localStorage.setItem(storageKey,JSON.stringify(assumptions));}catch{if(previous)assumptions[key(row)]=previous;toast('Nie udało się usunąć założeń.');return;}
    render();$('detailDialog').close();toast('Usunięto lokalne założenia.');
  });
  updateCalc();$('detailDialog').showModal();
}
function exportRows() {
  const rows=filterRows(); if(!rows.length){toast('Brak ofert do eksportu.');return;}
  const fields=['SKU','EAN','Produkt','Konto','Numer oferty','Cena sprzedaży brutto','Waluta potwierdzona lokalnie','Zakup netto PLN','Prowizja netto PLN','Pozostałe koszty netto PLN','Wynik PLN','Wynik %','Zakres wyniku','Stan danych','Źródło kosztu zakupu','Prowizja podstawowa brutto PLN - Allegro','Prowizja wyróżnienie brutto PLN - Allegro','Data wyceny Allegro','Cena sprzedaży netto','VAT sprzedaży %','Zakup brutto PLN','VAT zakupu % lub składniki','Dostawa netto na sztukę PLN','Dostawa brutto na sztukę PLN','Scenariusz dostawy','Wartość koszyka brutto PLN','Sztuk w paczce','VAT dostawy %'];
  const safe = v => {let s=String(v??'');if(/^[=+@\-\t\r]/.test(s) && !/^-?\d+(\.\d+)?$/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';};
  const lines=[fields,...rows.map(r=>{const c=displayCalculation(r),a=assumptions[key(r)],sh=shippingCost(r);return [r.sku,r.ean,r.offer_title||r.product_title,r.account,r.offer_id,r.offer_price_sellasist,(a?.currency || r.currency),currentPurchase(r),savedInputs(r)?.fee,a?.other,c.ready?c.margin.toFixed(2):'',c.ready?c.percent.toFixed(2):'',c.ready?(c.partial?'Częściowy: po zakupie, prowizjach i dostawie':'Po podanych kosztach'):'Brak wyliczenia',offerStatus(r).label,purchaseOrigin(r),r.allegro_fees?.commissions.find(f=>f.type==='commissionFee')?.fee.amount,r.allegro_fees?.commissions.find(f=>f.type==='commissionFeatureFee')?.fee.amount,r.allegro_checked_at,salePrices(r).net?.toFixed(2),salePrices(r).vat,purchasePrices(r).gross?.toFixed(2),purchasePrices(r).components?'Stawki składników Sellasist':purchasePrices(r).vat,sh.ready&&sh.mode!=='outside'?sh.net.toFixed(2):'',sh.ready&&sh.mode!=='outside'?sh.gross.toFixed(2):'',sh.label,sh.basket,sh.units,sh.vat];})];
  const url=URL.createObjectURL(new Blob(['\uFEFF'+lines.map(r=>r.map(safe).join(';')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='oms-marze-ofert.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast(`Wyeksportowano ${ni.format(rows.length)} ofert.`);
}
async function init() {
  try {
    const response=await fetch('/api/margins',{cache:'no-store'});if(!response.ok)throw new Error('HTTP '+response.status);
    data=await response.json();offers=data.offers;
    const report=data.purchase_import||{};
    $('sourceSummary').textContent=`Zakupy: ${report.filename||'nexo'} · ${report.uniqueSkus||0} SKU · ${report.direct||0} dopasowań po SKU · ${report.bundles||0} z sumy składników · ${report.missing||0} bez kosztu. Oferty Sellasist: 23.10.2026 · prowizje dana24online: 26.10.2026. To zapis historyczny, nie bieżący odczyt API.`;
    $('importDate').textContent=report.importedAt?'Ceny zakupu zaimportowano '+new Date(report.importedAt).toLocaleString('pl-PL'):'';
    if(!Array.isArray(offers)||offers.some(r=>r.status!=='active'))throw new Error('Invalid active-offer data');
    const m=offers.filter(matched).length,allegro=offers.filter(r=>r.integration==='allegro').length;
    $('total').textContent=ni.format(offers.length);$('matched').textContent=ni.format(m);$('missing').textContent=ni.format(offers.length-m);$('sideMissing').textContent=ni.format(offers.length-m);$('coverage').textContent=nf.format(m/offers.length*100)+'%';$('coverageBar').style.width=(m/offers.length*100)+'%';
    $('tabAll').textContent=ni.format(offers.length);$('tabAllegro').textContent=ni.format(allegro);$('tabOther').textContent=ni.format(offers.length-allegro);
    const accounts=[...new Map(offers.map(r=>[String(r.account_id),r.account])).entries()].sort((a,b)=>a[1].localeCompare(b[1],'pl'));
    for(const [id,name] of accounts){const o=document.createElement('option');o.value=id;o.textContent=name;$('account').append(o);}
    root.querySelectorAll('[data-margin-view]').forEach(b=>b.addEventListener('click',()=>setView(b.dataset.marginView)));
    root.querySelectorAll('[data-tab]').forEach(b=>b.addEventListener('click',()=>{tab=b.dataset.tab;page=1;updateTabs();render();}));
    for(const id of ['search','account','completeness','pageSize']) $(id).addEventListener(id==='search'?'input':'change',()=>{page=1;render();});
    $('reset').addEventListener('click',()=>setView('all'));
    $('prev').addEventListener('click',()=>{page--;render();});$('next').addEventListener('click',()=>{page++;render();});
    root.querySelectorAll('[data-sort]').forEach(b=>b.addEventListener('click',()=>{sortDirection=sort===b.dataset.sort?-sortDirection:1;sort=b.dataset.sort;page=1;render();}));
    $('offerRows').addEventListener('error',event=>{if(event.target.matches?.('.offer-thumbnail'))event.target.hidden=true;},true);
    $('offerRows').addEventListener('click',event=>{const tr=event.target.closest('[data-key]');if(tr)openDetail(offers.find(r=>key(r)===tr.dataset.key));});
    $('offerRows').addEventListener('keydown',event=>{if(event.key==='Enter'&&event.target.matches('tr')){event.preventDefault();openDetail(offers.find(r=>key(r)===event.target.dataset.key));}});
    $('detailDialog').addEventListener('close',()=>{lastFocus?.focus();});
    $('export').addEventListener('click',exportRows);updateTabs();render();
  }catch(error){$('offerRows').innerHTML='<tr><td colspan="10" class="empty error-state">Nie udało się wczytać danych ofert. Odśwież stronę lub sprawdź połączenie.</td></tr>';console.error('Offer data failed to load',error);}
}
let initialized=false;
window.OMSMargins={init:()=>{if(!initialized){initialized=true;init();}}, calculate, partialCalculation, shippingCost, currentPurchase, purchasePrices, pricePair};

})();
