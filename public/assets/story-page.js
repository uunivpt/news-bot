/* Count canonical article visits in deployments with local view storage. */
(() => {
 const match=location.pathname.match(/^\/(?:india|world|politics|business|technology|sports|entertainment|science|health|hindi|maharashtra)\/(\d+)(?:-[^/]+)?\/?$/);
 const printButton=document.querySelector?.('[data-print-story]');
 if(printButton){
  const focus = document.createElement('button');
  focus.type = 'button';
  focus.textContent = 'Focus mode';
  focus.setAttribute('aria-pressed', 'false');
  function setFocus(active) {
   document.body.classList.toggle('reading-focus', active);
   focus.setAttribute('aria-pressed', String(active));
   focus.textContent = active ? 'Exit focus' : 'Focus mode';
  }
  focus.addEventListener('click', () => setFocus(!document.body.classList.contains('reading-focus')));
  document.addEventListener('keydown', event => {
   if (event.key === 'Escape' && !event.defaultPrevented) setFocus(false);
  });
  printButton.before(focus);
  printButton.hidden=false;
  printButton.addEventListener('click',()=>window.print());
 }
 if(!match)return;
 let sent=false;
 const track=()=>{
  if(sent||document.hidden)return;
  sent=true;
  try{navigator.sendBeacon('/api/news/'+match[1]+'/view',new Blob(['{}'],{type:'application/json'}))}catch(_){}
 };
 if(document.hidden)document.addEventListener('visibilitychange',track);else track();
})();
