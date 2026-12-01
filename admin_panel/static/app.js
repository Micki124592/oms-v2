'use strict';
const $=id=>document.getElementById(id);
const escapeHtml=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const csrf=document.querySelector('meta[name="csrf-token"]').content;
let state=null,view='overview',pane=null,terminalBusy=false,refreshBusy=false,formAction=null,toastTimer;
const drafts=new Map();
const titles={margins:['Rentowność pod kontrolą.','Ceny netto i brutto z nexo. Koszty zestawów, prowizje i dostawa w jednym widoku.'],overview:['Wszystko na swoim miejscu.','Twoje integracje, narzędzia i agenci. Jeden spokojny widok.'],integrations:['Twój ekosystem OMS.','Jasny podział integracji, kont i odpowiedzialności.'],herdr:['Miejsce dla Twoich agentów.','Trwałe sesje, rzeczywiste terminale i kontekst projektu OMS.'],tasks:['Praca w dobrym rytmie.','Lokalny plan operatora. Od pomysłu do wykonania.']};
const statusLabel=s=>({working:'pracuje',blocked:'czeka na odpowiedź',idle:'gotowy',done:'zakończył',unknown:'terminal',online:'połączony',offline:'zatrzymany',missing:'brak instalacji'}[s]||s||'terminal');
const toolLinks=[{name:'Marże ofert',text:'Zakupy, prowizje i dostawa',icon:'%',url:'#margins'},{name:'Asystent OMS',text:'Czat Codex i narzędzia MCP',icon:'✧',url:'http://127.0.0.1:8795/'},{name:'Kokpit programów',text:'Launcher lokalnych aplikacji',icon:'▦',url:'http://127.0.0.1:8788/'},{name:'Faktury eMAG',text:'Dokumenty z Sellasist',icon:'▤',url:'http://127.0.0.1:8766/'},{name:'Mapowanie AliExpress',text:'Powiązania, ceny i stany',icon:'◇',url:'http://127.0.0.1:8765/'},{name:'Raporty pracy',text:'Dziennik operacyjny',icon:'☷',url:'http://127.0.0.1:8792/'}];

async function api(path,body){
 const response=await fetch(path,{cache:'no-store',...(body!==undefined?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(body)}:{})});
 const value=await response.json();if(!response.ok)throw new Error(value.message||'Nie udało się wykonać operacji.');return value;
}
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,4500);}
function switchView(next){
 if(!titles[next])return;
 view=next;document.querySelectorAll('[data-view]').forEach(e=>e.classList.toggle('active',e.dataset.view===next));
 document.querySelector('.stats').hidden=next==='margins';
 if(next==='margins')window.OMSMargins?.init();
 for(const name of Object.keys(titles))$(name+'View').hidden=name!==next;
 $('pageTitle').textContent=titles[next][0];$('pageSubtitle').textContent=titles[next][1];
 if(next==='herdr'){renderHerdr();readTerminal();}history.replaceState(null,'','#'+next);
}
function snapshot(){return state?.herdr?.snapshot||{panes:[],workspaces:[],tabs:[],agents:[]};}
function renderModules(){
 const mods=state?.modules||[],query=$('moduleSearch').value.toLocaleLowerCase('pl');
 $('modulePreview').innerHTML=mods.slice(0,6).map(m=>`<button class="module-tile" data-module="${escapeHtml(m.id)}"><span class="module-logo" style="color:${m.color}">${escapeHtml(m.initials)}</span><span><strong>${escapeHtml(m.name)}</strong><small>${m.available?'moduł dostępny':'brak modułu'}</small></span></button>`).join('');
 const filtered=mods.filter(m=>(m.name+' '+m.description).toLocaleLowerCase('pl').includes(query));
 $('moduleGrid').innerHTML=filtered.map(m=>`<article class="module-card"><header><span class="module-logo" style="color:${m.color}">${escapeHtml(m.initials)}</span><h3>${escapeHtml(m.name)}</h3></header><p>${escapeHtml(m.description)}</p><footer><span>${m.available?'Moduł dostępny':'Brak modułu'}</span><span>Połączenie: niesprawdzone</span></footer><code>${escapeHtml(m.module)}</code></article>`).join('')||'<p class="empty-copy">Nie znaleziono integracji.</p>';
}
function renderHerdr(){
 if(!state)return;
 const h=state.herdr,s=snapshot(),panes=s.panes||[],workspaces=s.workspaces||[];
 $('herdrStatus').textContent=statusLabel(h.state);$('startHerdr').hidden=h.state==='online';
 $('herdrVersion').textContent=s.version||'lokalny';
 $('paneCount').textContent=String(panes.length);$('herdrLabel').textContent=h.state==='online'?'terminali w sesji OMS':statusLabel(h.state);
 if(pane&&!panes.some(p=>p.pane_id===pane)){
  drafts.set(pane,$('terminalInput').value);pane=null;$('terminalInput').value='';$('terminalOutput').textContent='Terminal został zamknięty. Wybierz inny terminal.';
 }
 if(!pane&&panes.length)pane=panes[0].pane_id;
 const groups=workspaces.map(w=>`<div class="workspace-group"><strong>${escapeHtml(w.label||w.workspace_id)}</strong>${panes.filter(p=>p.workspace_id===w.workspace_id).map(p=>`<button class="workspace-button ${p.pane_id===pane?'active':''}" data-pane="${escapeHtml(p.pane_id)}">${escapeHtml((s.agents||[]).find(a=>a.pane_id===p.pane_id)?.name||p.label||p.pane_id)}<small>${escapeHtml(statusLabel(p.agent_status))}</small></button>`).join('')}</div>`).join('');
 $('workspaceList').innerHTML=groups||`<p class="empty-copy">${h.state==='online'?'Dodaj przestrzeń roboczą, aby otworzyć terminal OMS.':'Uruchom Herdr, aby zobaczyć terminale i agentów.'}</p>`;
 const current=panes.find(p=>p.pane_id===pane);
 $('terminalName').textContent=current?current.label||current.pane_id:'Wybierz terminal';
 $('terminalMeta').textContent=current?statusLabel(current.agent_status)+' · OMS · '+h.session:'Dedykowana sesja OMS';
 for(const id of ['terminalInput','draft','interrupt','startCodex'])$(id).disabled=!current;
 $('terminalForm').querySelector('[type="submit"]').disabled=!current;
 $('newWorkspace').disabled=h.state==='missing';
}
function outputText(value){
 if(typeof value==='string')return value;
 if(value&&typeof value==='object'){
  for(const key of ['text','content','output','lines'])if(value[key]!==undefined)return Array.isArray(value[key])?value[key].join('\n'):outputText(value[key]);
  if(value.result)return outputText(value.result);
 }
 return 'Nie udało się odczytać treści terminala.';
}
async function readTerminal(){
 if(!pane||view!=='herdr'||terminalBusy)return;
 const target=pane;terminalBusy=true;
 try{
  const result=await api('/api/terminal?pane='+encodeURIComponent(target));
  if(pane!==target)return;
  const pre=$('terminalOutput'),atEnd=pre.scrollTop+pre.clientHeight>=pre.scrollHeight-50;
  const text=outputText(result.output).replace(/\x1b\[[0-?]*[ -/]*[@-~]/g,'');
  if(pre.textContent!==text){pre.textContent=text;if(atEnd)pre.scrollTop=pre.scrollHeight;}
 }catch(error){if(pane===target)$('terminalOutput').textContent=error.message;}
 finally{terminalBusy=false;}
}
function renderTasks(){
 const tasks=state?.tasks||[];
 $('taskCount').textContent=String(tasks.filter(t=>t.status!=='done').length);
 const labels={todo:'Do zrobienia',doing:'W toku',done:'Gotowe'};
 $('taskBoard').innerHTML=Object.entries(labels).map(([status,label])=>{
  const rows=tasks.filter(t=>t.status===status);
  return `<section class="task-column"><h3>${label}<span>${rows.length}</span></h3>${rows.map(t=>`<article class="task-card"><p>${escapeHtml(t.title)}</p><time>${escapeHtml(new Date(t.created).toLocaleDateString('pl-PL'))}</time><div class="task-actions">${Object.entries(labels).filter(([s])=>s!==status).map(([s,l])=>`<button data-task="${t.id}" data-task-status="${s}">${l}</button>`).join('')}</div></article>`).join('')||'<p class="empty-copy">Przestrzeń na kolejne zadanie.</p>'}</section>`;
 }).join('');
}
function render(){
 if(!state)return;
 $('moduleCount').textContent=String(state.modules.filter(m=>m.available).length);
 const online=state.services.filter(s=>s.online).length;
 $('serviceCount').textContent=online+' / '+state.services.length;
 $('serviceLabel').textContent='odpowiadających usług lokalnych';
 $('serviceChart').innerHTML=state.services.map(s=>`<div class="service-bar"><a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.name)}</a><div class="service-track"><div class="service-fill ${s.online?'':'offline'}" style="width:${s.online?100:5}%"></div></div><span class="service-value">${s.online?'HTTP '+s.httpStatus:'offline'}</span></div>`).join('');
 $('checkedAt').textContent='Ostatni odczyt: '+new Date(state.checkedAt).toLocaleTimeString('pl-PL',{hour:'2-digit',minute:'2-digit',second:'2-digit'})+' · dostępność HTTP, nie stan logowania';
 $('activity').innerHTML=state.activity.length?state.activity.slice(0,4).map(a=>`<li><span class="activity-mark">◈</span><div>${escapeHtml(a.message)}<time datetime="${escapeHtml(a.created)}">${escapeHtml(new Date(a.created).toLocaleString('pl-PL',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}))}</time></div></li>`).join(''):'<li class="empty-copy">Tu pojawią się działania wykonane w tym panelu. Możesz zacząć od nowej przestrzeni Herdr lub zadania.</li>';
 renderModules();renderHerdr();renderTasks();
}
async function refresh(manual=false){
 if(refreshBusy)return;refreshBusy=true;$('refresh').disabled=true;
 try{state=await api(manual?'/api/refresh':'/api/state',manual?{}:undefined);render();$('connectionError').hidden=true;}
 catch(error){$('connectionError').textContent=error.message;$('connectionError').hidden=false;}
 finally{refreshBusy=false;$('refresh').disabled=false;}
}
async function action(button,path,body,success){
 button.disabled=true;
 try{const value=await api(path,body);toast(success);await refresh();await readTerminal();return value;}
 catch(error){toast(error.message);}
 finally{button.disabled=false;renderHerdr();}
}
function ask(title,label,hint,initial,callback,max=180){
 $('dialogTitle').textContent=title;$('dialogLabel').textContent=label;$('dialogHint').textContent=hint;$('dialogInput').value=initial;$('dialogInput').maxLength=max;formAction=callback;$('textDialog').showModal();$('dialogInput').focus();
}
$('textForm').addEventListener('submit',async event=>{event.preventDefault();const value=$('dialogInput').value.trim();if(!value)return;$('textDialog').close();await formAction(value);});
$('dialogCancel').addEventListener('click',()=>$('textDialog').close());
document.addEventListener('click',event=>{
 const marginLink=event.target.closest('a[href="#margins"]');if(marginLink){event.preventDefault();$('searchDialog').close();switchView('margins');}
 const nav=event.target.closest('[data-view]');if(nav)switchView(nav.dataset.view);
 const mod=event.target.closest('[data-module]');if(mod){$('moduleSearch').value=state.modules.find(m=>m.id===mod.dataset.module)?.name||'';switchView('integrations');renderModules();}
 const p=event.target.closest('[data-pane]');if(p){if(pane)drafts.set(pane,$('terminalInput').value);pane=p.dataset.pane;$('terminalInput').value=drafts.get(pane)||'';$('terminalOutput').textContent='Wczytuję terminal…';renderHerdr();readTerminal();}
 const task=event.target.closest('[data-task]');if(task)action(task,'/api/tasks/status',{id:Number(task.dataset.task),status:task.dataset.taskStatus},'Zapisano status zadania.');
});
$('moduleSearch').addEventListener('input',renderModules);
$('refresh').addEventListener('click',()=>refresh(true));
$('startHerdr').addEventListener('click',()=>action($('startHerdr'),'/api/herdr/start',{},'Herdr jest gotowy.'));
$('newWorkspace').addEventListener('click',()=>ask('Nowa przestrzeń Herdr','Nazwa przestrzeni','Otworzy nowy terminal w katalogu projektu OMS.','OMS',label=>action($('newWorkspace'),'/api/herdr/workspace',{label},'Utworzono przestrzeń roboczą.'),70));
$('startCodex').addEventListener('click',()=>{
 if(!pane)return;const target=pane;
 ask('Uruchom Codex','Nazwa agenta','Uruchomi interaktywny Codex w wybranym terminalu. Nie wysyła zadania i nie zmienia jego zasad zgód.','oms',name=>action($('startCodex'),'/api/herdr/codex',{pane:target,name},'Codex jest gotowy w terminalu.'),32);
});
async function send(submit){
 if(!pane||!$('terminalInput').value.trim())return;
 const target=pane,text=$('terminalInput').value,button=submit?$('terminalForm').querySelector('[type="submit"]'):$('draft');
 const value=await action(button,'/api/herdr/input',{pane:target,text,submit},submit?'Wysłano tekst z Enter.':'Wklejono szkic bez Enter.');
 if(value!==undefined){drafts.delete(target);if(pane===target)$('terminalInput').value='';}
}
$('terminalForm').addEventListener('submit',event=>{event.preventDefault();send(true);});
$('draft').addEventListener('click',()=>send(false));
$('interrupt').addEventListener('click',()=>pane&&action($('interrupt'),'/api/herdr/key',{pane,key:'ctrl+c'},'Wysłano Ctrl+C do wybranego terminala.'));
$('newTask').addEventListener('click',()=>ask('Dodaj zadanie','Co chcesz zrobić?','Zapis do lokalnego planu. Nie uruchamia zmian w marketplace.','',title=>action($('newTask'),'/api/tasks',{title},'Dodano zadanie.')));
$('tools').innerHTML=toolLinks.map(t=>`<a class="tool" href="${t.url}" ${t.url.startsWith('#')?'':'target="_blank" rel="noopener noreferrer"'}><span class="tool-icon">${t.icon}</span><span><strong>${t.name}</strong><small>${t.text}</small></span></a>`).join('');
const themes=['dusk','night','light'];
try{const saved=localStorage.getItem('oms.control.theme');if(themes.includes(saved))document.documentElement.dataset.theme=saved;}catch{}
$('theme').addEventListener('click',()=>{const theme=themes[(themes.indexOf(document.documentElement.dataset.theme)+1)%themes.length];document.documentElement.dataset.theme=theme;try{localStorage.setItem('oms.control.theme',theme);}catch{}});
function renderSearch(){
 const query=$('globalSearch').value.toLocaleLowerCase('pl');
 const choices=[...Object.entries(titles).map(([id])=>({name:{overview:'Przegląd OMS',integrations:'Integracje',herdr:'Herdr Studio',tasks:'Plan pracy',margins:'Marże ofert'}[id],type:'Widok',view:id})),...toolLinks.map(t=>({...t,type:'Narzędzie'})),...(state?.modules||[]).map(m=>({name:m.name,type:'Integracja',module:m.id}))].filter(x=>x.name.toLocaleLowerCase('pl').includes(query)).slice(0,12);
 $('searchResults').innerHTML=choices.map((c,i)=>c.url?`<a href="${c.url}" ${c.url.startsWith('#')?'':'target="_blank" rel="noopener noreferrer"'}>${escapeHtml(c.name)}<small>${c.type}</small></a>`:`<button data-search-index="${i}">${escapeHtml(c.name)}<small>${c.type}</small></button>`).join('')||'<p class="muted">Brak wyników.</p>';
 $('searchResults').querySelectorAll('[data-search-index]').forEach(b=>b.addEventListener('click',()=>{const c=choices[Number(b.dataset.searchIndex)];$('searchDialog').close();if(c.module){$('moduleSearch').value=c.name;switchView('integrations');renderModules();}else switchView(c.view);}));
}
function openSearch(){renderSearch();$('searchDialog').showModal();$('globalSearch').focus();}
$('searchOpen').addEventListener('click',openSearch);$('searchClose').addEventListener('click',()=>$('searchDialog').close());$('globalSearch').addEventListener('input',renderSearch);
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();openSearch();}});
function clock(){const date=new Date();$('today').textContent=new Intl.DateTimeFormat('pl-PL',{weekday:'long',day:'numeric',month:'long'}).format(date);$('clock').textContent=new Intl.DateTimeFormat('pl-PL',{hour:'2-digit',minute:'2-digit'}).format(date);}
clock();setInterval(clock,30000);switchView(location.hash.slice(1)||'overview');refresh();
setInterval(()=>{if(!document.hidden)refresh();},15000);
setInterval(()=>{if(!document.hidden)readTerminal();},1800);
