function approvalCard(a){
 const div=document.createElement('form');div.className='approval';const p=a.params||{};
 const title=document.createElement('strong');title.textContent='Asystent czeka na Twoją odpowiedź';div.append(title);
 const description=document.createElement('p');description.textContent=p.message||p.reason||'Sprawdź operację i zdecyduj, czy ją zatwierdzić.';div.append(description);
 const fields=[];const questions=p.questions||[];const properties=p.requestedSchema?.properties||{};
 function field(key,spec,question=false){
  const label=document.createElement('label');label.textContent=spec.title||spec.question||key;
  let input;const options=spec.enum||spec.oneOf?.map(x=>x.const)||spec.options?.map(x=>x.label);
  if(options){input=document.createElement('select');input.append(new Option('Wybierz odpowiedź',''));for(const [i,v]of options.entries())input.append(new Option(spec.enumNames?.[i]||spec.oneOf?.[i]?.title||v,v));}
  else{input=document.createElement('input');input.type=spec.type==='boolean'?'checkbox':spec.type==='number'||spec.type==='integer'?'number':spec.isSecret?'password':'text';if(input.type==='number')input.step=spec.type==='integer'?'1':'any';}
  input.required=question||(p.requestedSchema?.required||[]).includes(key);if(input.type==='checkbox')input.required=false;
  label.append(input);div.append(label);fields.push({key,spec,input,question});
 }
 for(const q of questions)field(q.id,q,true);
 for(const [key,spec]of Object.entries(properties))field(key,spec);
 if(!questions.length&&!Object.keys(properties).length){const pre=document.createElement('pre');pre.textContent=JSON.stringify(p,null,2);div.append(pre);}
 if(p.mode==='url'&&p.url){try{const url=new URL(p.url);if(url.protocol==='https:'){const link=document.createElement('a');link.textContent='Otwórz stronę autoryzacji';link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';div.append(link);}}catch{}}
 const send=document.createElement('button');send.type='submit';send.textContent=questions.length?'Wyślij odpowiedź':'Zatwierdź';div.append(send);
 if(!questions.length){const decline=document.createElement('button');decline.type='button';decline.textContent='Odrzuć';decline.onclick=()=>action('approval',{id:a.id,accept:false});div.append(decline);}
 div.onsubmit=e=>{e.preventDefault();const content={},answers={};for(const {key,spec,input,question}of fields){let value=input.type==='checkbox'?input.checked:input.value;if(question)answers[key]=[value];else{if(spec.type==='number'||spec.type==='integer')value=Number(value);if(spec.type==='array'){try{value=JSON.parse(value);}catch{error(Error('Wpisz listę w formacie JSON.'));return;}}content[key]=value;}}action('approval',{id:a.id,accept:true,content,answers:questions.length?answers:null});};return div;
}
