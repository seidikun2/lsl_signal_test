function fitSheet(){
  if(!document.body.classList.contains('brief'))return;
  const sheet=document.getElementById('sheet');
  sheet.classList.add('paper');
  // Size the visible summary even when the user has expanded the data table.
  const table=sheet.querySelector('.numeric');
  if(table)table.hidden=true;
  sheet.style.zoom=1;
  sheet.style.width='700px';
  // Fit the printable area of A4 with a margin for browser rounding.
  for(let i=0;i<3;i++){
    const scale=Math.min(1,1020/sheet.offsetHeight,700/sheet.scrollWidth);
    sheet.style.width=(700/scale)+'px';
    sheet.style.zoom=scale;
  }
}
window.addEventListener('beforeprint',fitSheet);
window.addEventListener('afterprint',()=>{
  const sheet=document.getElementById('sheet');
  const table=sheet.querySelector('.numeric');
  if(table)table.hidden=false;
  sheet.classList.remove('paper');sheet.style.zoom='';sheet.style.width='';
});
