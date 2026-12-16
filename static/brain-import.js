// Import an editable draft. Rendering and profile selection remain explicit studio actions.
(() => {
  const nonce = new URLSearchParams(location.hash.slice(1)).get('brain');
  if (!window.opener || !/^[a-f0-9-]{36}$/.test(nonce || '')) return;
  const opener = window.opener;
  function receive(event) {
    if (event.source !== opener || event.data?.nonce !== nonce || event.data.type !== 'brain-note') return;
    if (!/^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$/.test(event.origin)) {
      if (!event.origin.startsWith('https://') ||
          !confirm('Import a note from ' + event.origin +
            (event.data.keep ? ' and send your handwritten PDF or PNG back to this site on export?' : '?'))) return;
    }
    const text = event.data.text;
    if (typeof text !== 'string' || !text.trim() || text.length > 4000) return;
    window.removeEventListener('message', receive);
    const source = document.getElementById('source');
    source.value = text;
    source.dispatchEvent(new Event('input'));
    history.replaceState(null, '', '#compose');
    source.focus();
    opener.postMessage({type:'writing-hand-imported',nonce}, event.origin);
    if(event.data.keep) window.addEventListener('writing-hand-export', e=>{
      if (!opener.closed && e.detail instanceof Blob && ['application/pdf','image/png'].includes(e.detail.type))
        opener.postMessage({type:'writing-hand-file',nonce,file:e.detail}, event.origin);
    });
    window.opener = null;
  }
  window.addEventListener('message', receive);
  opener.postMessage({type:'writing-hand-ready',nonce}, '*');
})();
