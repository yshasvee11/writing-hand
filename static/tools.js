const download = document.getElementById('cvl');
if (download) download.onclick = async () => {
  const feedback = document.getElementById('feedback');
  feedback.textContent = 'Preparing private notebook…';
  download.disabled = true;
  try {
    const response = await fetch('/tools/evaluation',{method:'POST',headers:{
      'X-Studio-Token':document.querySelector('meta[name=studio-token]').content
    }});
    if (!response.ok) throw new Error((await response.json()).error || 'Unable to prepare notebook.');
    const link=document.createElement('a');
    link.href=URL.createObjectURL(await response.blob());
    link.download='writing-hand-cvl-t4.ipynb';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),5000);
    feedback.textContent='Notebook ready. Select a T4 runtime in Colab, then run all cells.';
  } catch(error) { feedback.textContent=error.message; }
  finally { download.disabled=false; }
};
