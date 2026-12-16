(() => {
  let draft, page, index = 0, words = [], busy = false, generation = 0;
  let roles = {};
  byId("role").onchange = event => { if (current()) roles[current().id] = event.target.value; draw(); };
  const transcript = byId('enroll').elements.essay;
  const current = () => page?.lines[index];
  function clear() {
    roles = {};
    draft = undefined;
    page = undefined;
    selected = undefined;
    words = [];
    transcript.readOnly = false;
    byId('review').hidden = true;
    byId('manual-words').hidden = false;
    if (image?.complete && canvas.width) draw();
  }
  window.activeAlignment = () => Boolean(draft);
  window.discardAlignment = () => {
    generation++;
    const prior = draft;
    clear();
    if (prior) post('/enrollment/'+prior+'/discard').catch(() => {});
  };
  window.saveAlignment = async form => {
    if (busy || !page.lines.some(line => line.confirmed && !line.ignored)) throw new Error('Confirm at least one line before saving.');
    const body = new FormData();
    for (const name of ['name','consent','calibration','append','retain']) if (form.has(name)) body.set(name,form.get(name));
    body.set('roles',JSON.stringify(roles));
    body.set('revision',page.revision);
    const result = await (await post('/enrollment/'+draft+'/save',body)).json();
    clear();
    return result;
  };
  window.drawAlignment = context => {
    if (!page) return;
    const outline = (rect,color) => {
      context.strokeStyle = color;
      context.strokeRect(rect[0],rect[1],rect[2]-rect[0],rect[3]-rect[1]);
    };
    const body = page.lines.filter(l => !l.ignored && !['heading','list'].includes(roles[l.id]));
    context.save();
    outline([1,1,canvas.width-1,canvas.height-1],'#645364');
    if (body.length) {
      context.setLineDash([14,10]);
      outline([0,1,2,3].map(k => (k<2?Math.min:Math.max)(...body.map(l=>l.box[k]))),'#7e518f');
      context.setLineDash([]);
    }
    for (const line of body) {
      const [x,y,r,b] = line.box;
      if (line.baseline) {
        context.beginPath();
        context.strokeStyle='#b0471d';
        context.moveTo(x,line.baseline);
        context.lineTo(r,line.baseline);
        context.stroke();
      }
      if (roles[line.id]==='start') {
        context.fillStyle='#7e518f';
        context.fillRect(x-9,y,8,b-y);
      }
    }
    context.restore();
    page.lines.forEach((line,i) => outline(line.box,i === index ? '#174ea6' : line.ignored ? '#999' : '#b98222'));
    for (const word of words) outline(word.box,'#28845e');
  };
  const action = (id, fn) => { byId(id).onclick = async () => {
    if (busy) return;
    busy = true;
    try { await fn(); } catch (err) { feedback(err.message); } finally { busy = false; }
  }; };
  function renderWords() {
    const rows = byId('word-rows');
    rows.replaceChildren();
    words.forEach((word,i) => {
      const label = document.createElement('label');
      label.textContent = 'Word '+(i+1);
      const field = document.createElement('input');
      field.value = word.word;
      field.oninput = () => { word.word = field.value.trim(); };
      label.append(field);
      const adjust = document.createElement('button');
      adjust.type = 'button';
      adjust.textContent = 'Use drawn box';
      adjust.onclick = () => {
        if (!selected) return feedback('Draw the replacement word box on the page.');
        word.box = [...selected]; selected = undefined; draw();
      };
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = 'Remove word';
      remove.onclick = () => { words.splice(i,1); renderWords(); draw(); };
      rows.append(label,adjust,remove);
    });
  }
  function refresh() {
    const list = byId('review-line');
    list.replaceChildren(...page.lines.map((l,i) => new Option((i+1)+'. '+(l.ignored?'Ignored':l.confirmed?'Confirmed':'Review')+' — '+l.text,i)));
    index = Math.max(0,Math.min(index,page.lines.length-1));
    list.value = String(index);
    const line = current();
    byId('role').value = roles[line?.id] || 'body';
    byId('line-text').value = line?.text || '';
    byId('line-span').value = line?.span.join(', ') || '';
    byId('review-evidence').textContent = [line?.evidence, line?.recognized_text && 'OCR read “'+line.recognized_text+'”',
      ...((line?.alternate_spans || []).map(span=>'Alternative span '+span.join('–'))),...(page.warnings || [])].filter(Boolean).join('. ');
    const tokens = line?.text?.trim().split(/\s+/) || [];
    words = (line?.words || []).length ? line.words.map(w=>({word:w.word,box:[...w.box]}))
      : (line?.word_boxes || []).map((box,i)=>({box:[...box],word:tokens.length === line.word_boxes.length ? tokens[i] : ''}));
    selected = undefined;
    renderWords(); draw();
  }
  byId('review-line').onchange = () => { index = Number(byId('review-line').value); refresh(); };
  async function revise(op) {
    const response = await fetch('/enrollment/'+draft+'/review',{method:'POST',headers:{
      'Content-Type':'application/json','X-Studio-Token':document.querySelector('meta[name=studio-token]').content
    },body:JSON.stringify({revision:page.revision,operations:[op]})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'Could not save this review edit.');
    page = result.analysis; refresh(); feedback('Line review saved.');
  }
  action('detect',async () => {
    const upload = byId('image').files[0];
    if (!transcript.value.trim() || !upload) throw new Error('Provide the typed essay and handwritten page first.');
    const epoch = ++generation;
    const text = transcript.value.trim();
    const data = new FormData(); data.set('essay',text); data.set('image',upload);
    if (byId('use-ocr')?.checked) data.set('ocr','yes');
    feedback('Detecting and aligning handwriting lines…');
    const result = await (await post('/enrollment/analyze',data)).json();
    if (epoch !== generation || text !== transcript.value.trim()) {
      await post('/enrollment/'+result.draft+'/discard');
      throw new Error('The enrollment inputs changed. Run detection again.');
    }
    if (draft) await post('/enrollment/'+draft+'/discard');
    draft = result.draft; page = result.analysis; index=0;
    transcript.readOnly = true; byId('manual-words').hidden = true; byId('review').hidden = false;
    refresh(); feedback('Review '+page.lines.length+' detected lines against the page.');
  });
  action('edit-line',async () => {
    const line = current();
    if (!line) throw new Error('Select a line first.');
    const op = {op:'edit',line:line.id};
    const span = byId('line-span').value.split(',').map(Number);
    if (span.some((n,i)=>n!==line.span[i])) op.span=span;
    if (byId('line-text').value!==line.text) op.text=byId('line-text').value;
    if (selected) op.box=[...selected];
    await revise(op);
  });
  action('merge-line',()=>revise({op:'merge',line:current()?.id,count:2}));
  action('split-line',async () => {
    const line = current();
    if (!line) throw new Error('Select a line first.');
    const boundary = prompt('Horizontal split position in page pixels',Math.round((line.box[1]+line.box[3])/2));
    if (boundary === null) return;
    const offset = prompt('Transcript offset for the second line',Math.round((line.span[0]+line.span[1])/2));
    if (offset !== null) await revise({op:'split',line:line.id,boundary:Number(boundary),offset:Number(offset)});
  });
  action('ignore-line',()=>revise({op:'ignore',line:current()?.id}));
  action('append-word',async () => {
    if (!selected) throw new Error('Drag a word box on the page first.');
    words.push({word:'',box:[...selected]}); words.sort((a,b)=>a.box[0]-b.box[0]); selected=undefined; renderWords(); draw();
  });
  action('add-line',async () => {
    if (!selected) throw new Error('Drag a box around the missing line first.');
    const text=prompt('Exact transcript of the line');
    if (text) await revise({op:'add',box:[...selected],text});
  });
  action('confirm-line',()=>revise({op:'confirm',line:current()?.id,words}));
  action('exit-review',async () => { window.discardAlignment(); feedback('Manual word selection is ready.'); });
})();
