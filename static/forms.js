'use strict';
const $ = id => document.getElementById(id);
const create = (tag,text,cls) => {
  const e=document.createElement(tag);
  if (text!=null) e.textContent=text;
  if (cls) e.className=cls;
  return e;
};
const button=(text,fn)=>{const b=create('button',text); b.onclick=fn; return b;};
const url=raw=>'data:image/png;base64,'+raw;
let source, documentId, pages=[], fields=[], docs=[], payments=[], active, page=0, drawing='', zoom=1, busy=false, stop=false;
const pending=f=>!f.value || f.error || f.review || f.ink?.verify && !f.verified;
function status(message,problem=false){
  $('message').textContent=message;
  $('message').classList.toggle('problem',problem);
  document.querySelector('.desk').scrollTop=0;
}
async function post(action,data){
  const headers={'X-Studio-Token':document.querySelector('meta[name=studio-token]').content};
  if (!(data instanceof FormData)){ headers['Content-Type']='application/json'; data=JSON.stringify(data); }
  const response=await fetch('/forms/'+action,{method:'POST',headers,body:data});
  if (!response.ok) {
    const problem=await response.json().catch(()=>({}));
    throw new Error(problem.error||'Could not complete the request ('+response.status+'). Check the file and try again.');
  }
  return response;
}
async function task(fn){
  if (busy) return;
  busy=true;
  for (const id of ['render','match','file','support','load','save','forget','writer','engine','approved']) $(id).disabled=true;
  try {await fn();} catch(e){status(e.message,true);}
  finally{
    busy=false;
    for (const id of ['render','match','file','support','load','save','forget','writer','engine','approved']) $(id).disabled=false;
    counts();
  }
}
function invalidate(f){

  if(f){delete f.ink;delete f.error;delete f.verified;}
  $('approved').checked=false;
  counts();
}
function counts(){
  const targets=fields.filter(f=>!f.protected&&!f.occupied);
  const ready=targets.filter(f=>f.ink).length;
  const empty=targets.filter(f=>!f.value && f.kind!=='tick').length;
  $('count').textContent=ready+' rendered · '+empty+' empty text fields. Unused rows can stay blank.';
  const disabled=busy||!ready||!$('approved').checked||targets.some(f=>f.value&&!f.ink||f.ink?.verify&&!f.verified);
  $('pdf').disabled=disabled;
  $('image').disabled=disabled||!targets.some(f=>f.ink&&f.page===page);
}
function ignore(f){return f.protected||f.occupied;}
function setPage(n){
  page=n;
  const p=pages[n];
  $('original').src=url(p.image);
  $('page').textContent=(n+1)+' / '+pages.length;
  $('prev').disabled=n===0; $('next').disabled=n+1===pages.length;
  $('transcript').textContent=p.text;
  $('hints').replaceChildren(...p.instructions.map(t=>create('p',t)));
  $('viewport').scrollTop=0;
  $('viewport').scrollLeft=0;
  if (active?.page!==n) active=null;
  paint(); editor();counts();
}
function position(el,box){
  const [x,y,w,h]=box,p=pages[page];
  Object.assign(el.style,{left:100*x/p.width+'%',top:100*y/p.height+'%',width:100*w/p.width+'%',height:100*h/p.height+'%'});
}
function paint(){
  const layer=$('layer');
  layer.replaceChildren();
  layer.classList.toggle('clean',!$('guides').checked);
  for(const f of fields.filter(f=>f.page===page&&!ignore(f))){
    const el=create('div',null,'target'+(active===f?' active':'')+(f.ink?' filled':''));
    el.dataset.key=f.id;
    el.title=f.label+(f.value?' · '+f.value:'');
    position(el,f.box);
    if (f.ink){const img=new Image();img.src=url(f.ink.image);img.alt=f.value;el.append(img);}
    if (active===f) el.append(create('i'));
    layer.append(el);
  }
}
function editor(){
  $('edit').hidden=!active;
  if(!active)return;
  $('selected').textContent=(active.section||'')+' '+active.label;
  ['x','y','w','h'].forEach((id,i)=>$(id).value=active.box[i]);
  $('retry').disabled=!active.value;
}
function focusField(f,scroll=false){
  active=f;
  if(f.page!==page)setPage(f.page);
  document.querySelectorAll('.field').forEach(e=>e.classList.toggle('active',e.dataset.key===f.id));
  paint();editor();
  const rect=$('layer').querySelector('[data-key="'+f.id+'"]');
  if (scroll&&rect) {
    $('viewport').scrollTop=rect.offsetTop-$('viewport').clientHeight/2;
    $('viewport').scrollLeft=rect.offsetLeft-$('viewport').clientWidth/2;
  }
}
function locate(){
  if(!active)return;
  if ($('pending').checked){$('pending').checked=false; fieldList();}
  const input=$('v-'+active.id);
  input?.focus();input?.scrollIntoView({block:'center'});
}
function fieldList(){
  const list=$('fields');list.replaceChildren();
  let prior='';
  for (const f of fields){
    if ($('pending').checked && !pending(f)) continue;
    const heading=(pages.length>1?'Page '+(f.page+1)+' · ':'')+(f.section||'Details');
    if(heading!==prior){list.append(create('h3',heading));prior=heading;}
    const row=create('div',null,'field'+(active===f?' active':''));row.dataset.key=f.id;
    const label=create('label',f.label);
    row.append(label);
    if (ignore(f)){
      row.append(create('small',f.occupied?'Existing information preserved':'Leave for personal approval.'));
    }else{
      const input=create('input');input.id='v-'+f.id;input.autocomplete='off';input.maxLength=180;
      if (f.kind==='tick'){
        label.className='check'; input.type='checkbox';input.checked=!!f.value;
        label.prepend(input);
      }else{
        input.value=f.value||'';input.placeholder='Enter or leave blank';
        label.append(input);
      }
      input.onfocus=()=>focusField(f,true);
      input.oninput=()=>{
        f.value=f.kind==='tick'?(input.checked?'yes':''):input.value.trim();
        f.manual=true; f.source='Edited';f.review=false;
        invalidate(f);paint();editor();
        row.querySelectorAll('.note').forEach(n=>n.remove());
      };
      if(f.source||f.review)row.append(create('small',[f.source,f.review?'Check placement and value':''].filter(Boolean).join(' · '),'note'));
      if(f.error)row.append(create('small',f.error,'note flag'));
      if(f.ink?.verify){
        const verify=create('label','I checked the written entry against the source','check note flag');
        const box=create('input');box.type='checkbox';box.checked=!!f.verified;
        box.onchange=()=>{f.verified=box.checked;invalidate();};
        verify.prepend(box);row.append(verify);
      }
      if(f.ink){
        row.append(create('small',f.ink.method+(f.ink.reading!=null?' · OCR read “'+f.ink.reading+'”':''),'note'+(f.ink.reading!=null&&f.ink.reading!==f.value?' flag':'')));
      }
      if(f.kind!=='tick'&&(f.value||f.error)){
        const mode=$('engine').cloneNode(true);mode.removeAttribute('id');mode.disabled=false;
        mode.prepend(new Option('Use default ink',''));mode.value=f.mode||'';mode.setAttribute('aria-label',f.label+' ink');
        mode.onchange=()=>{f.mode=mode.value;invalidate(f);focusField(f,true);};
        row.append(mode);
      }
    }
    list.append(row);
  }
  counts();
}
function load(file){
  if(!file||busy)return;
  if(source&&fields.some(f=>f.value)&&!confirm('Replace the current form and its entries?'))return;
  task(async()=>{
    status('Reading the document and locating fields…');
    const body=new FormData();body.set('form',file);
    const result=await (await post('analyze',body)).json();
    source=file;documentId=result.document;pages=result.pages;active=null;docs=[];payments=[];
    fields=pages.flatMap(p=>p.fields).map(f=>({...f,initial:[...f.box],value:'',seed:0}));
    $('filename').textContent=file.name;$('empty').hidden=true;$('preview').hidden=$('workspace').hidden=false;
    $('pending').checked=false;$('sources').replaceChildren();$('warnings').replaceChildren();$('receipts').replaceChildren();
    invalidate();setPage(0);fieldList();
    status(fields.filter(f=>!ignore(f)).length+' targets detected. Check the guides and draw any missing fields.');
  });
}
$('file').onchange=e=>{load(e.target.files[0]);e.target.value='';};
document.addEventListener('dragover',e=>e.preventDefault());
document.addEventListener('drop',e=>{e.preventDefault();load(e.dataTransfer.files[0]);});
function sources(){
  $('sources').replaceChildren(...docs.map((doc,i)=>{
    const detail=create('details');detail.append(create('summary',doc[0]+' · check extracted text'));
    const area=create('textarea');area.value=doc[1];area.rows=5;
    area.oninput=()=>{doc[1]=area.value;invalidate();};
    detail.append(area,button('Remove attachment',()=>{docs.splice(i,1);sources();invalidate();}));
    return detail;
  }));
}
$('support').onchange=e=>{
  const files=[...e.target.files];e.target.value='';if(!files.length)return;
  task(async()=>{
    status('Reading supporting files locally…');
    const body=new FormData();files.forEach(f=>body.append('support',f));
    const data=await (await post('evidence',body)).json();
    const batch=docs.length+1;
    for(const [label,text] of data.documents) docs.push([batch+' · '+label,text]);
    sources();await match(false);
  });
};
function receipts(){
  const area=$('receipts');area.replaceChildren();
  payments.forEach((payment,i)=>{
    const detail=create('details');
    detail.open=!!payment.warning||!payment.category;
    detail.append(create('summary','Payment '+(i+1)+' · '+(payment.category||'Choose type')+' · '+(payment.amount||'Check amount')));
    detail.append(create('small',payment.source));
    const grid=create('div',null,'receipt');
    for(const [k,title] of Object.entries({category:'Fee type',amount:'Amount',transaction:'Transaction ID',date:'Payment date',method:'Payment method'})){
      const label=create('label',title);
      const input=create(k==='category'?'select':'input');
      if(k==='category')for(const opt of ['','tuition','hostel','mess']) input.add(new Option(opt||'Choose…',opt));
      input.value=payment[k]||'';
      input.oninput=()=>{payment[k]=input.value.trim();invalidate();};
      label.append(input);grid.append(label);
    }
    detail.append(grid);
    if(payment.warning){
      const label=create('label','I verified this payment · '+payment.warning,'check');
      const ok=create('input');ok.type='checkbox';const original=payment.warning;ok.onchange=()=>{payment.warning=ok.checked?'':original;invalidate();};
      label.prepend(ok);detail.append(label);
    }
    detail.append(button('Remove payment',()=>{payments.splice(i,1);receipts();invalidate();}));
    area.append(detail);
  });
  area.append(button('+ Payment',()=>{payments.push({source:'Manual payment'});receipts();invalidate();}));
  if(payments.length)area.append(button('Apply payment edits',()=>task(()=>match(true))));
}
async function match(reuse){
  const info={fields:fields.map(({ink,initial,...f})=>f),notes:$('notes').value,documents:docs};
  if(reuse)info.payments=payments;
  const response=await (await post('match',info)).json();
  payments=response.payments;
  for(const f of fields){
    if(f.manual||ignore(f))continue;
    const item=response.proposals.find(p=>p.id===f.id);
    const next=item?.value||'';
    if(next!==f.value)invalidate(f);
    f.value=next;f.source=item?.source||'';
  }
  $('warnings').replaceChildren(...response.warnings.map(m=>create('p',m)));
  receipts();fieldList();paint();editor();invalidate();
  const first=fields.find(f=>!f.value&&!ignore(f)&&f.kind==='text'&&!f.row);
  status('Matched '+response.proposals.length+' entries. '+(first?'What should go in “'+first.label+'”?':'Check the suggestions, then preview the ink.'));
}
$('match').onclick=()=>task(()=>match(false));
$('notes').oninput=()=>invalidate();
for(const [id,action] of [['save','save'],['load','load'],['forget','delete']]){
  $(id).onclick=()=>task(async()=>{
    const writer=$('writer').value;
    if(!writer)throw new Error('Select a writer first.');
    if(action==='delete'&&!confirm('Delete the saved details for this writer?'))return;
    if(action==='load'&&$('notes').value&&!confirm('Replace the details text with the saved version?'))return;
    const data=await (await post('profile/'+writer,{action,password:$('password').value,notes:$('notes').value})).json();
    $('password').value='';
    if(action==='load'){$('notes').value=data.notes;invalidate();}
    status(action==='load'?'Details loaded. Match them to the current form.':action==='save'?'Details saved with your passphrase.':'Saved details deleted.');
  });
}
$('writer').onchange=()=>{
  $('password').value='';
  for(const f of fields)invalidate(f);
  paint();fieldList();status('Writer changed. Verify that the details belong to this writer before rendering.');
};
$('engine').onchange=()=>{
  for(const f of fields)if(!f.mode)invalidate(f);
  $('method').textContent=$('engine').value==='print'?'Printed text selected. No handwriting imitation.':$('engine').value==='neural'?'Allow time for each field. Verify every digit and letter.':'A calibration sheet works best for names, digits and IDs.';
  paint();fieldList();
};
function payload(f){
  return {document:documentId,page:f.page,kind:f.kind,label:f.label,widget:f.widget,value:f.value,seed:f.seed,engine:f.mode||$('engine').value,profile:$('writer').value};
}
async function render(list){
  stop=false;$('stop').hidden=false;
  let failed=0;
  try{
    for(const [i,f] of list.entries()){
      if(stop)break;
      status('Rendering '+(i+1)+' of '+list.length+' · '+f.label);
      const body=payload(f);
      try{
        const ink=await (await post('ink',body)).json();
        if(JSON.stringify(payload(f))!==JSON.stringify(body))continue;
        f.ink=ink;delete f.error;
        if(f.kind!=='tick'&&Math.min(f.box[2]*ink.height/ink.width,f.box[3])<pages[f.page].width/100)f.review=true;
      }catch(e){f.error=e.message;failed++;}
      paint();counts();
    }
    fieldList();editor();
    const uncertain=fields.filter(f=>f.ink?.verify&&!f.verified);
    if(failed){
      $('pending').checked=false;
      fieldList();
      focusField(fields.find(f=>f.error),true);
    }
    if(!failed && uncertain.length && !stop){
      focusField(uncertain[0],true);
      status(uncertain.length+' entries need a separate visual check. Verify or regenerate each flagged field in the list.',true);
      return;
    }
    status(stop?'Paused. Preview again to continue.':failed?failed+' entries need attention. Choose another ink method for the flagged fields.':'Preview ready. Verify numbers, dates, positions and any empty fields.',failed>0);
  }finally{$('stop').hidden=true;}
}
$('render').onclick=()=>task(async()=>{
  const list=fields.filter(f=>f.value&&!ignore(f)&&!f.ink);
  if(!list.length)return status('No new entries. Enter values or match your details first.');
  invalidate();await render(list);
});
$('stop').onclick=()=>{stop=true;};
$('retry').onclick=()=>task(async()=>{
  if(!active?.value)return;
  active.seed++;invalidate(active);await render([active]);
});
$('pending').onchange=fieldList;
$('next-empty').onclick=()=>{
  const choices=fields.filter(f=>!f.value&&!ignore(f)&&f.kind!=='tick');
  if(!choices.length)return status('All text fields have values.');
  focusField(choices[(choices.indexOf(active)+1)%choices.length],true);locate();
};
$('locate').onclick=locate;
$('prev').onclick=()=>setPage(page-1);$('next').onclick=()=>setPage(page+1);
$('guides').onchange=paint;
$('zoom').onclick=()=>{zoom=zoom===1?1.5:zoom===1.5?2:1;$('paper').style.width=zoom*100+'%';$('zoom').textContent=zoom*100+'%';};
$('remove').onclick=()=>{
  if(!active)return;
  fields=fields.filter(f=>f!==active);active=null;invalidate();paint();editor();fieldList();
};
$('reset').onclick=()=>{active.box=[...active.initial];invalidate();paint();editor();};
function clampBox(box){
  const {width,height}=pages[page];
  const w=Math.min(width,Math.max(6,Math.round(box[2]))),h=Math.min(height,Math.max(6,Math.round(box[3])));
  return [Math.min(width-w,Math.max(0,Math.round(box[0]))),Math.min(height-h,Math.max(0,Math.round(box[1]))),w,h];
}
for(const [i,id] of ['x','y','w','h'].entries())$(id).onchange=()=>{
  if(!active)return;
  const box=[...active.box];box[i]=Number($(id).value);active.box=clampBox(box);invalidate();editor();paint();
};
function drawMode(kind){
  drawing=drawing===kind?'':kind;
  $('layer').classList.toggle('drawing-mode',!!drawing);
  $('guides').checked=true;paint();
  status(drawing?'Drag over the empty area on the page.':'Drawing cancelled.');
}
$('draw').onclick=()=>drawMode('text');$('check').onclick=()=>drawMode('tick');
function point(e){
  const r=$('layer').getBoundingClientRect(),p=pages[page];
  return [(e.clientX-r.left)*p.width/r.width,(e.clientY-r.top)*p.height/r.height];
}
let drag;
$('layer').onpointerdown=e=>{
  if(e.button!==0)return;
  const [x,y]=point(e);
  if(drawing){
    const ghost=create('div',null,'target active');$('layer').append(ghost);
    drag={x,y,ghost};
  }else{
    const target=e.target.closest('.target');
    if(!target)return;
    const f=fields.find(t=>t.id===target.dataset.key);
    drag={x,y,initial:[...f.box],resize:e.target.tagName==='I',f};
    focusField(f);
  }
  $('layer').setPointerCapture(e.pointerId);
};
$('layer').onpointermove=e=>{
  if(!drag)return;
  const [x,y]=point(e),dx=x-drag.x,dy=y-drag.y;
  if(drag.ghost){
    drag.box=clampBox([Math.min(x,drag.x),Math.min(y,drag.y),Math.abs(dx),Math.abs(dy)]);
    position(drag.ghost,drag.box);
  }else{
    const [a,b,c,d]=drag.initial;
    drag.f.box=clampBox(drag.resize?[a,b,c+dx,d+dy]:[a+dx,b+dy,c,d]);
    invalidate();position($('layer').querySelector('.active'),drag.f.box);editor();
  }
};
$('layer').onpointerup=()=>{
  if(!drag)return;
  const state=drag;drag=null;
  if(!state.ghost)return;
  state.ghost.remove();
  if(!state.box)return;
  const label=prompt('Field label',drawing==='tick'?'Option':'')?.trim();
  if(label){
    const f={id:crypto.randomUUID(),page,label,box:state.box,initial:[...state.box],value:drawing==='tick'?'yes':'',kind:drawing,seed:0,manual:drawing==='tick'};
    fields.push(f);invalidate();fieldList();focusField(f);locate();
  }
  drawMode(drawing);
};
$('layer').onpointercancel=()=>{drag=null;paint();};
$('approved').onchange=()=>{if($('approved').checked){$('guides').checked=false;paint();}counts();};
for(const format of ['pdf','png']){
  $(format==='pdf'?'pdf':'image').onclick=()=>task(async()=>{
    if(!$('approved').checked)return;
    const data=new FormData();data.set('form',source);data.set('page',page);data.set('format',format);data.set('approved','yes');
    const entries=fields.filter(f=>f.ink&&(format==='pdf'||f.page===page)).map(f=>({...payload(f),image:f.ink.image,signature:f.ink.signature,verify:f.ink.verify,verified:f.verified,box:f.box}));
    data.set('entries',new Blob([JSON.stringify(entries)],{type:'application/json'}),'entries.json');
    const blob=await (await post('export',data)).blob();
    const link=create('a');link.href=URL.createObjectURL(blob);link.download='writing-hand-form.'+format;link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),5000);
    status('Saved a filled copy. The original file is unchanged.');
  });
}

if (location.hash === '#details') document.getElementById('profile-help').hidden = false;
