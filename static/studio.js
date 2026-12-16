const byId = id => document.getElementById(id);
const feedback = message => { byId('status').textContent = message; };
const samples = [];
let selected, anchor, image;
const canvas = byId('crop');
const context = canvas.getContext('2d');
function draw() {
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  context.strokeStyle = '#00823d';
  context.lineWidth = Math.max(2, canvas.width / 450);
  for (const rect of [...samples.map(s => s.box), selected].filter(Boolean)) {
    context.strokeRect(rect[0],rect[1],rect[2]-rect[0],rect[3]-rect[1]);
  }
  window.drawAlignment?.(context);
  byId('samples').textContent = samples.map(s => s.word).join(' · ');
}
byId('image').onchange = async event => {
  window.discardAlignment?.();
  samples.length = 0;
  selected = undefined;
  byId('editor').hidden = true;
  const file = event.target.files[0];
  if (!file) return;
  const url = URL.createObjectURL(file);
  try {
    image = new Image();
    image.src = url;
    await image.decode();
    if (image.width * image.height > 20000000) throw new Error('Choose a page under 20 megapixels.');
    canvas.width = image.width;
    canvas.height = image.height;
    byId('editor').hidden = false;
    draw();
  } catch (err) { feedback(err.message); }
  finally { URL.revokeObjectURL(url); }
};
function point(event) {
  const r = canvas.getBoundingClientRect();
  return [Math.round(Math.max(0, Math.min(1,(event.clientX-r.left)/r.width))*canvas.width),
          Math.round(Math.max(0, Math.min(1,(event.clientY-r.top)/r.height))*canvas.height)];
}
canvas.onpointerdown = event => {
  anchor = point(event);
  canvas.setPointerCapture(event.pointerId);
};
canvas.onpointermove = event => {
  if (!anchor) return;
  const [x,y] = point(event);
  selected = [Math.min(x,anchor[0]),Math.min(y,anchor[1]),Math.max(x,anchor[0]),Math.max(y,anchor[1])];
  draw();
};
canvas.onpointerup = event => { canvas.onpointermove(event); anchor = undefined; };
canvas.onpointercancel = () => { anchor = undefined; selected = undefined; draw(); };
byId('add').onclick = () => {
  const word = byId('word').value.trim();
  if (!selected || selected[0] === selected[2] || selected[1] === selected[3] ||
      !byId('enroll').elements.essay.value.split(/\s+/).includes(word) || !word) {
    feedback('Select a word in the image and enter its exact transcript.');
    return;
  }
  samples.push({word,box:selected});
  selected = undefined;
  byId('word').value = '';
  draw();
  feedback('Word sample added.');
};
byId('undo').onclick = () => { samples.pop(); selected = undefined; draw(); };
async function post(path,data) {
  const response = await fetch(path,{method:'POST',headers:{'X-Studio-Token':document.querySelector('meta[name=studio-token]').content},body:data});
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.error || 'Request failed ('+response.status+').');
  }
  return response;
}
byId('enroll').onsubmit = async event => {
  event.preventDefault();
  if (!samples.length && !window.activeAlignment?.()) { feedback('Add at least one labeled word sample.'); return; }
  try {
    const form = new FormData(event.target);
    form.set('regions',JSON.stringify(samples));
    const {profile} = window.activeAlignment?.() ? await window.saveAlignment(form) : await (await post('/profiles',form)).json();
    if (!form.get('append')) {
      byId('writer').add(new Option(form.get('name'),profile,true,true));
      byId('append').add(new Option(form.get('name'),profile));
    }
    byId('writer').value = profile;
    byId('writer').dispatchEvent(new Event('change'));
    event.target.reset();
    event.target.elements.name.readOnly = false;
    byId('editor').hidden = true;
    samples.length = 0;
    feedback('Profile saved on this computer.');
  } catch (err) { feedback(err.message); }
};
function writerPath() {
  if (!byId('writer').value) throw new Error('Select a writer profile.');
  return '/profiles/'+byId('writer').value;
}
byId('source').oninput = () => { byId('approved').value = byId('source').value; };
byId('engine').onchange = () => {
  if (byId('quality-field')) byId('quality-field').hidden = byId('engine').value !== 'diffbrush';
  byId('method').textContent = byId('engine').value === 'glyphs'
    ? 'Composes each word from the letters on your calibrated sheet.'
    : byId('engine').value === 'diffbrush' ? (byId('quality')?.value === 'fast' ? 'Uses 15 sampling steps and retries OCR discrepancies when available.' : 'Uses longer sampling and compares candidates when OCR is available. Allow around 30 minutes. Long passages can take longer.')
    : byId('engine').value === 'essay_letters' ? 'Composes words from separable letters in your essay samples. Use calibration if letters are missing.'
    : 'Enrolled words use your actual crops. Other words appear in print. Word spacing and wrapping adjust to the page.';
};
if (byId('quality')) byId('quality').onchange = byId('engine').onchange;
byId('rewrite').onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    feedback('Generating a suggestion…');
    const path = writerPath(), source = byId('source').value, prior = byId('approved').value;
    const response = await post(path+'/rewrite',new URLSearchParams({text:source}));
    const suggestion = await response.json();
    if (writerPath() !== path || byId('source').value !== source || byId('approved').value !== prior)
      throw new Error('The draft changed during generation. Request another rewrite.');
    byId('approved').value = suggestion.text;
    feedback(['Review the suggested text before exporting.', ...(suggestion.warnings || [])].join(' '));
  } catch (err) { feedback(err.message); }
  finally { button.disabled = false; }
};
async function neuralExport(path, form) {
  const start = await post(path + '/exports', form);
  const {job} = await start.json();
  const url = path + '/exports/' + job;
  const cancel = byId('cancel-export');
  cancel.hidden = false;
  cancel.disabled = false;
  cancel.onclick = async () => {
    cancel.disabled = true;
    try {
      await post(url + '/cancel', new URLSearchParams());
      feedback('Cancelling export…');
    } catch (error) {
      feedback(error.message);
      cancel.disabled = false;
    }
  };
  try {
    for (;;) {
      const status = await fetch(url);
      if (!status.ok) throw new Error('Export status unavailable.');
      const {state, error} = await status.json();
      if (state === 'ready') {
        const file = await fetch(url + '/file');
        if (!file.ok) throw new Error('Export file unavailable.');
        return file;
      }
      if (state === 'cancelled') throw new Error('Export cancelled. Choose Export page to retry.');
      if (state === 'failed') throw new Error(error || 'Export failed. Choose Export page to retry.');
      await new Promise(resolve => setTimeout(resolve, 800));
    }
  } finally {
    cancel.hidden = true;
    cancel.onclick = null;
  }
}
byId('format').addEventListener('change', () => {
  const notebook = byId('format').value === 'ipynb';
  byId('engine').disabled = notebook;
  if (byId('quality')) byId('quality').disabled = notebook;
  if (notebook) feedback('Colab uses highest-quality DiffBrush. The notebook includes your approved text and selected crops. Drive recovery is on by default when you run it.');
});
byId('export').onclick = async event => {
  const button = event.currentTarget;
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
  feedback(byId('format').value !== 'ipynb' && byId('engine').value === 'diffbrush' ? 'Rendering on this laptop. Longer passages take several minutes.' : 'Preparing your export…');
  try {
    const fmt = byId('format').value;
    const engine = byId('engine').value;
    const form = new URLSearchParams({text: byId('approved').value, engine, quality: byId('quality')?.value || 'fast', format: fmt});
    window.layoutForm(form);
    const path = writerPath();
    const response = fmt === 'ipynb' ? await post(path+'/notebook', form) : engine === 'diffbrush' ? await neuralExport(path, form) : await post(path+'/render', form);
    if (fmt !== "ipynb") byId("resume").hidden = false;
    const file = await response.blob();
    const url = URL.createObjectURL(file);
    if (fmt !== 'ipynb') window.dispatchEvent(new CustomEvent('writing-hand-export',{detail:file}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'writing-hand.'+fmt;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url),5000);
    if (fmt === 'ipynb') {
      feedback('Notebook ready. Upload it to Google Colab, select a GPU runtime, then run all cells to download your pages.');
      return;
    }
    const review = response.headers.get('X-Review-Lines');
    feedback(review === null ? engine==='diffbrush' ? 'Export ready. No OCR check was available. Review each line.' : 'Export ready. Distinct words rendered in print: '+response.headers.get('X-Printed-Word-Types')+'.' : review ? 'Export ready. OCR discrepancies require visual review on lines '+review+'.' : 'Export ready. No generated lines were flagged for review.');
  } catch (err) { feedback(err.message); }
  finally { button.disabled = false; button.removeAttribute('aria-busy'); }
};
byId('delete').onclick = async () => {
  try {
    const path = writerPath(), select = byId('writer'), option = select.selectedOptions[0];
    if (!confirm('Delete '+option.text+' and its saved writing samples from this computer?')) return;
    await post(path+'/delete');
    Array.from(byId('append').options).find(o=>o.value===option.value)?.remove();
    option.remove();
    byId('writer').dispatchEvent(new Event('change'));
    byId('append').dispatchEvent(new Event('change'));
    feedback('Profile deleted.');
  } catch (err) { feedback(err.message); }
};
