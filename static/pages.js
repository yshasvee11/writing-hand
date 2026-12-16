(() => {
  const writer = byId('writer'), settings = byId('page-settings'), proof = byId('proof');
  const png = data => 'data:image/png;base64,' + data;
  let saved, reference, result, page = 0, locks = new Set(), busy = false;
  const field = name => settings.elements.namedItem(name);
  const button = (name, action) => {
    const el = document.createElement('button');
    el.textContent = name;
    el.type = 'button';
    el.onclick = action;
    return el;
  };
  const tool = new URLSearchParams(location.search).get('tool');
  if (tool === 'colab') byId('format').dispatchEvent(new Event('change'));
  function defaults() {
    settings.reset();
    for (const [key,value] of Object.entries(saved?.settings || {})) {
      if (field(key) && key !== 'flow') field(key).value = value;
    }
    if (tool === 'personal' || tool === 'review') field('layout').value = 'personal';
    byId('tuning').open = field('layout').value === 'personal';
    if (!saved) return;
    const measured = saved.settings.measured;
    byId('evidence').textContent = measured.length
      ? 'Estimated from confirmed lines — ' + measured.join(', ') + '. Other values use defaults.'
      : 'Using defaults. Confirm at least two body lines on a full page to estimate spacing.';
  }
  byId('defaults').onclick = () => { defaults(); field('layout').value = 'personal'; };
  settings.onsubmit = e => e.preventDefault();
  byId('layout').onchange = () => { byId('tuning').open = field('layout').value === 'personal'; };
  byId('append').onchange = event => {
    const select = event.target, name = byId('enroll').elements.name;
    name.readOnly = Boolean(select.value);
    name.value = select.value ? select.selectedOptions[0].text : '';
  };
  byId('add-sheet').onclick = () => {
    byId('append').value = writer.value;
    byId('append').dispatchEvent(new Event('change'));
    byId('profile').scrollIntoView();
  };
  async function loadWriter() {
    proof.close();
    saved = reference = result = null;
    locks.clear();
    byId('unlock-all').hidden = true;
    defaults();
    byId('sheets').hidden = true;
    byId('sheet-list').replaceChildren();
    byId('evidence').textContent = 'Select a writer to load page settings.';
    const hint = byId('resume-hint');
    if (hint) hint.textContent = 'Choose a writer to check for a saved draft.';
    if (!writer.value) return;
    try {
      const path = writerPath();
      const response = await fetch(path + '/pages');
      const data = await response.json();
      if (!writer.value || path !== writerPath()) return;
      saved = data;
      defaults();
      byId('sheets').hidden = false;
      byId('resume').hidden = !saved.document;
      if (hint) hint.textContent = saved.document ? 'Choose Restore last draft to reopen your work.' : 'No draft saved for this writer.';
      reference = saved.pages[0];
      saved.pages.forEach((sheet,i) => {
        const line = document.createElement('div');
        const url = path+'/pages/'+sheet.id;
        const link = document.createElement('a');
        link.href = url;
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = 'Sheet '+(i+1)+' · '+sheet.lines.length+' measured lines'+(sheet.retained?'':' · guides only');
        line.append(link);
        if (saved.pages.length>1) {
          line.append(button('Compare this sheet', () => {
            reference = sheet;
            feedback('Sheet '+(i+1)+' selected for the comparison.');
          }), button('Remove', async () => {
            if (!confirm('Remove this sheet and clear the saved draft and ink for this writer?')) return;
            try { await post(url+'/delete'); await loadWriter(); } catch(e) { feedback(e.message); }
          }));
        }
        byId('sheet-list').append(line);
      });
    } catch(e) { feedback(e.message); }
  }
  byId('unlock-all').onclick = () => {
    locks.clear();
    byId('unlock-all').hidden = true;
    feedback('All lines unlocked for this edit.');
  };
  writer.addEventListener('change',loadWriter);
  loadWriter();
  byId('clear-ink').onclick = async () => {
    if (!confirm('Remove saved drafts and generated lines for this writer? Enrollment samples will stay.')) return;
    try { await post(writerPath()+'/clear'); await loadWriter(); feedback('Saved draft and cached lines cleared.'); }
    catch(e) { feedback(e.message); }
  };
  byId('resume').onclick = async () => {
    const path = writerPath();
    const response = await fetch(path+'/pages');
    const doc = (await response.json()).document;
    if (!doc || writerPath() !== path) return;
    if (byId('approved').value && !confirm('Replace the text to render with the saved draft?')) return;
    defaults();
    for (const [key,value] of Object.entries(doc)) {
      const el = field(key);
      if (el?.type === 'checkbox') el.checked = value === 'yes';
      else if (el) el.value = value;
    }
    byId('approved').value = doc.text;
    byId('engine').value = doc.engine;
    if (byId('quality')) byId('quality').value = doc.quality;
    byId('engine').onchange();
    locks = new Set(JSON.parse(doc.locks || '[]'));
    byId('unlock-all').hidden = !locks.size;
    feedback('Draft restored. Compare or export to resume.');
  };
  window.layoutForm = form => {
    if (!settings.reportValidity()) throw new Error('Check the page settings.');
    for (const [key,value] of new FormData(settings)) form.set(key,value);
    if (form.get('format')==='ipynb' && locks.size) throw new Error('Local line locks cannot transfer to a new Colab job. Unlock the lines first.');
    form.set('locks',JSON.stringify([...locks]));
  };
  function drawReference() {
    byId('source-figure').hidden = !reference;
    if (reference) {
      byId('reference').src = writerPath()+'/pages/'+reference.id+'?guides='+(byId('guides').checked || !reference.retained?'yes':'no');
      byId('sheet-title').textContent = reference.retained?'Reference sheet':'Reference geometry';
    }
    byId('guides').parentElement.hidden = !reference?.retained;
  }
  byId('guides').onchange = drawReference;
  function display() {
    byId('unlock-all').hidden = !locks.size;
    const total = Math.max(result.grid.length,result.personal.length);
    page = Math.min(page,total-1);
    byId('counter').textContent = (page+1)+' / '+total;
    byId('prev').disabled = page===0;
    byId('next').disabled = page+1===total;
    drawReference();
    for (const mode of ['grid','personal']) {
      const el = byId(mode);
      el.hidden = !result[mode][page];
      if (!el.hidden) el.src = png(result[mode][page]);
    }
    const list = byId('line-list');
    list.replaceChildren();
    const visible = new Set([...result.grid_boxes,...result.personal_boxes].filter(p=>p.page===page+1).map(p=>p.line));
    for (const line of result.lines.filter(l=>visible.has(l.number))) {
      const row = document.createElement('article');
      const heading = document.createElement('strong');
      heading.textContent = 'Line '+line.number+'  ·  '+line.text;
      const img = new Image();
      img.src = png(line.image);
      img.alt = 'Rendered line '+line.number;
      const reading = document.createElement('p');
      reading.textContent = line.info.original ? 'Confirmed source line' : line.info.reading == null
        ? 'No recognition check' : 'Recognized as “'+line.info.reading+'”';
      if (line.mismatch || line.critical) {
        row.classList.add('check-ink');
        reading.textContent += line.mismatch?' · Check wording':' · Check names and numbers';
      }
      row.append(heading,img,reading);
      if (!locks.has(line.id)) {
        row.append(button('Edit approved text', () => {
          const draft = byId('approved');
          const source = [], positions = [];
          let col = 0;
          for (let i=0;i<draft.value.length;i++) {
            const ch = draft.value[i], count = ch==='\t' ? 4-col%4 : 1;
            for (let j=0;j<count;j++) { source.push(ch==='\t'?' ':ch); positions.push(i); }
            col = ch==='\n' ? 0 : col+count;
          }
          const offset = source.join('').indexOf(line.text,line.span[0]);
          if (offset<0 || offset>=line.span[1]) return;
          proof.close();
          draft.focus();
          draft.setSelectionRange(positions[offset],positions[offset+line.text.length-1]+1);
          feedback('Edit the selected wording, then compare again. Unchanged lines reuse the cached handwriting.');
        }));
      }
      if (byId('engine').value==='diffbrush' && !line.genuine) {
        const locked = locks.has(line.id);
        row.append(button(locked?'Unlock':'Keep & lock',async () => {
          if (busy) return;
          if (locked) locks.delete(line.id); else locks.add(line.id);
          await compare();
        }));
        if (!locked) {
          row.append(button('Regenerate line',()=>compare(line.id)));
          for (const [i,alt] of (line.info.alternatives||[]).entries()) {
            const other = new Image();
            other.src = png(alt.image);
            other.alt = 'Alternative '+(i+1);
            row.append(other,button('Use alternative '+(i+1)+' · '+alt.reading,()=>compare(line.id,i)));
          }
        }
      }
      list.append(row);
    }
    byId('proof-status').textContent = result.printed.length ?
      result.printed.length+' distinct words use print. '+result.printed.slice(0,12).join(', ') :
      'Check the visible lines against your approved text. Close this view to edit the text or adjust spacing.';
  }
  async function compare(retry,choice) {
    if (busy) return;
    busy = true;
    byId('export').disabled = byId('compare').disabled = true;
    try {
      const path = writerPath();
      const engine = byId('engine').value;
      const form = new URLSearchParams({format:'preview',text:byId('approved').value,engine,quality:byId('quality')?.value||'best'});
      window.layoutForm(form);
      if (retry) form.set('retry',retry);
      if (choice!==undefined) form.set('choice',choice);
      feedback('Preparing the same ink for both layouts…');
      byId('proof-status').textContent = 'Updating preview…';
      const res = engine === 'diffbrush' ? await neuralExport(path,form) : await post(path+'/render',form);
      const data = await res.json();
      if (path!==writerPath() || byId('approved').value!==form.get('text')) throw new Error('Draft changed. Preview again.');
      result = data;
      byId('resume').hidden = false;
      display();
      if (!proof.open) { proof.showModal(); proof.scrollTop = 0; }
      feedback('Preview ready. Select a layout to export.');
    } catch(e) { feedback(e.message); byId('proof-status').textContent = e.message; }
    finally { busy = false; byId('export').disabled = byId('compare').disabled = false; }
  }
  byId('prev').onclick = () => { page--; display(); };
  byId('next').onclick = () => { page++; display(); };
  byId('compare').onclick = () => { page=0; compare(); };
  byId('close-proof').onclick = () => proof.close();
  for (const mode of ['personal','grid']) byId(mode+'-export').onclick = () => {
    field('layout').value = mode;
    byId('layout').onchange();
    proof.close();
    feedback('Layout selected. Choose Export page to save it.');
  };
})();
