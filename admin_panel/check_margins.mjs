import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import vm from 'node:vm';

const source=readFileSync(new URL('./static/margins.js',import.meta.url),'utf8');
const root={querySelectorAll:()=>[]};
const scope={Intl,console,URL,window:{},localStorage:{getItem:()=>null},document:{getElementById:()=>root}};
vm.createContext(scope);vm.runInContext(source,scope);
const f=scope.window.OMSMargins;
assert.equal(typeof f.init,'function');
const row={account_id:'1',offer_id:'test',integration:'allegro',currency:'PLN',offer_price_sellasist:'123',purchase_price_net_pln:'60',purchase_price_gross_pln:'73.79',purchase_vat_rate:'23'};
assert.equal(f.purchasePrices(row).net,60);
assert.equal(f.purchasePrices(row).gross,73.79); // exact gross column, not 60 * 1.23
const input={currency:'PLN',vat:'23',purchase:'60',fee:'10',other:'5',confirmVat:true,shippingReviewed:true};
const result=f.calculate(row,input);
assert.equal(result.ready,true);
assert.ok(Math.abs(result.margin-(25-6.19/1.23))<1e-9);
assert.equal(f.calculate(row,{...input,purchase:''}).ready,false);
assert.equal(f.calculate(row,{...input,fee:''}).ready,false);
assert.equal(f.calculate(row,{...input,other:''}).ready,false);
assert.equal(f.calculate(row,{...input,confirmVat:false}).ready,false);
assert.equal(f.calculate(row,{...input,shippingReviewed:false}).ready,false);
for(const [sale,charge] of [[30,.99],[44.99,.99],[45,1.99],[64.99,1.99],[65,3.69],[99.99,3.69],[100,6.19],[149.99,6.19],[150,7.99]]){
 assert.equal(f.shippingCost({...row,offer_price_sellasist:String(sale)},input).gross,charge);
}
assert.equal(f.shippingCost({...row,offer_price_sellasist:'29.99'},input).ready,false);
assert.equal(f.shippingCost(row,{...input,shippingMode:'manual',shippingGross:'0'}).net,0);
assert.equal(f.shippingCost(row,{...input,shippingUnits:'2'}).gross,7.99/2);

// Run the real loader against the imported dataset with scoped DOM elements.
const data=JSON.parse(readFileSync(new URL('../data/admin-panel/margins/current.json',import.meta.url),'utf8'));
const html=readFileSync(new URL('./static/margins.fragment.html',import.meta.url),'utf8');
const elements={};
for(const match of html.matchAll(/id="([^"]+)"/g))elements[match[1]]={value:'',textContent:'',innerHTML:'',style:{},addEventListener(){},append(){}};
elements['margin-completeness'].value='all';elements['margin-pageSize'].value='25';
scope.document.getElementById=id=>id==='marginsView'?root:elements[id];
scope.document.createElement=()=>({});
scope.fetch=async url=>{assert.equal(url,'/api/margins');return {ok:true,json:async()=>data};};
f.init();
await new Promise(resolve=>setImmediate(resolve));
assert.equal(elements['margin-total'].textContent,'1091');
assert.equal(elements['margin-matched'].textContent,'955');
assert.equal(elements['margin-missing'].textContent,'136');
assert.ok(elements['margin-offerRows'].innerHTML.includes('offer-thumbnail'));
assert.ok(elements['margin-sourceSummary'].textContent.includes('400 SKU'));
assert.ok(elements['margin-sourceSummary'].textContent.includes('historyczny'));
assert.ok(elements['margin-offerRows'].innerHTML.includes('brutto'));
assert.ok(elements['margin-offerRows'].innerHTML.includes('netto'));
assert.ok(!elements['margin-offerRows'].innerHTML.includes('error-state'));
console.log('Migrated calculations, shipping thresholds, exact gross prices and live scoped DOM loader passed for 1091 offers / 955 costs.');
