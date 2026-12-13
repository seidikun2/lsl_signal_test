function fitSheet(){
  if(!document.body.classList.contains('brief'))return;
  const sheet=document.getElementById('sheet');
  sheet.classList.add('paper');
  sheet.style.zoom=1;
  sheet.style.width='700px';
  // Fit the printable area of A4 with a margin for browser rounding.
  const scale=Math.min(1,1020/sheet.offsetHeight);
  sheet.style.width=(700/scale)+'px';
  sheet.style.zoom=scale;
}
window.addEventListener('beforeprint',fitSheet);
window.addEventListener('afterprint',()=>{
  const sheet=document.getElementById('sheet');
  sheet.classList.remove('paper');sheet.style.zoom='';sheet.style.width='';
});
