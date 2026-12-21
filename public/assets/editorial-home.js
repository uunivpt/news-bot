(function(){
 function phTs(v){var raw=String(v||'').trim();if(!raw)return 0;raw=raw.split('·').join(' ').split('•').join(' ');var t=Date.parse(raw);return Number.isFinite(t)?t:0}
 function phSorted(items){return Array.from(items).sort(function(a,b){return phTs(b.date)-phTs(a.date)||Number(b.id||0)-Number(a.id||0)})}
 function reportType(i){return i.report_type || (String(i.body||'').trim().split(/\s+/).length>=500?'Detailed report':'Short brief')}
 function sourceActions(item){
  var reports=Array.isArray(item.related_reports)?item.related_reports.filter(r=>r&&/^https?:\/\//i.test(r.url)):[];
  var valid=url=>/^https?:\/\//i.test(url||'');
  if(reports.length>1){
   return '<details class="ph14-sources"><summary>'+reports.length+' reports</summary><ul>'+reports.map(r=>'<li><a href="'+esc(r.url)+'">'+esc(r.title)+'</a> · '+esc(r.source_name)+' · '+esc(fmt(r.published_at))+'</li>').join('')+'</ul></details>';
  }
  return valid(item.url)?'<a class="ph14-source-link" href="'+esc(item.url)+'">Original source ↗</a>':'';
 }
 function phMeta(i){return '<span class="meta"><b>'+esc(i.category||'News')+' · '+esc(reportType(i))+'</b><span>'+esc(ago(i.date)||fmt(i.date))+'</span><span>'+esc(i.source||'PoliticsHub')+'</span></span>'}
 function latest(item,index,published){
  const date=phTs(item.date),clock=date?new Date(date).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'}):'';
  const title=index?'h3':'h1';
  return `<div class="edition-item"><a class="${index?'ph14-brief':'ph14-lead'} ph-ui-card" href="${esc(articleHref(item))}" title="${reportType(item)==='Short brief'?'Read source-linked brief':'Read detailed report'}">
   <span class="edition-time">${esc(clock)}</span>
   <div><${title}>${esc(item.title)}</${title}>
   <small class="ph14-source-label">${esc(item.source||'Original publisher')} · <span class="${index?'':'ph14-kicker'}">${esc(item.category||'News')}</span></small>
   ${!index&&item.summary?'<p class="lead-summary">'+esc(item.summary)+'</p>':''}${published||''}</div>${phMedia(item,!index)}</a>${sourceActions(item)}</div>`;
 }
 function phMedia(i,lead){
  var photo=typeof newsPhoto==='function'?newsPhoto(i):'';
  // Render only approved article photographs, never generated headline posters.
  // When no licensed image exists, preserve the text-led layout instead.
  if(!photo || /^\/api\/(?:og|x-card|poster)\//.test(photo))return '';
  var kind=lead?'ph14-media':'ph14-thumb';
  var alt=i.image_source==='wikimedia-commons'?'Illustrative archive photo, not this news event':'Licensed source photograph (see photo credit)';
  var credit=i.image_credit
   ?'<figcaption class="ph14-photo-credit">'+(i.image_source==='wikimedia-commons'?'Archive photo — not this event':'Source photo')+' · '+esc(String(i.image_credit).slice(0,140))+' · '+esc(i.image_license||'Licensed')+'</figcaption>':'';
  return '<figure class="'+kind+'"><img data-news-photo src="'+esc(photo)+'" alt="'+esc(alt)+'" loading="'+(lead?'eager':'lazy')+'" decoding="async" referrerpolicy="no-referrer">'+credit+'</figure>';
 }
 let selectedPublisher = '';
 let currentDesk = '';
 let headlinesOnly = false;
 home=function(c){
  document.documentElement.lang=c==='hindi'?'hi':'en';
  setActive(c);document.title=(c==='all'?'':(CATS.find(function(x){return x[0]===c})||['',''])[1]+' — ')+'PoliticsHub.in';
  const deskStories = S.items.filter(item => inCat(item,c));
  const publishers = [...new Set(deskStories.map(item => item.source).filter(Boolean))].sort();
  if (currentDesk !== c || !publishers.includes(selectedPublisher)) selectedPublisher = '';
  currentDesk = c;
  const list = phSorted(deskStories.filter(item => !selectedPublisher || item.source === selectedPublisher));
  const lead = list[0], briefs = list.slice(1,4), rows = list.slice(4,24), remaining = list.slice(24);
  var found=CATS.find(function(x){return x[0]===c}),label=found?found[1]:'Home',day=new Date().toLocaleDateString('en-IN',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'Asia/Kolkata'});
  var ui=window.PHNewsroomUI;
  const nav=$('nav.main');
  if(nav)nav.classList.add('ph14-cats');
  const trigger=$('#sbtn');
  if(trigger&&ui){trigger.innerHTML=ui.icon('search');trigger.setAttribute('data-news-search','')}
  const start=`<div class="ph14-home ph-ui-home"><div class="edition-day">
   <span><b>${esc(c==='all'?'India edition':label)}</b>${esc(day)}</span>
   <div class="ph-ui-intro-actions"><a href="/briefing/">Quick briefing　→</a></div></div>`;
  if(!lead&&c==='all'&&document.querySelector('#news-home-title'))return;
  if(!lead){$('#app').innerHTML=start+'<div class="msg"><h1>No reports in this desk yet</h1><p>Browse another desk or return when more stories are published.</p><p><a class="btn secondary" href="/archive/">Browse the archive</a></p></div>'+'</div>';if(ui)ui.bind($('#app .ph-ui-home'));return}
  var leadPublished=phTs(lead.date);
  var leadPublishedMarkup=leadPublished>0 && leadPublished<Date.now()+86400000
    ? '<time class="ph14-published-date" datetime="'+new Date(leadPublished).toISOString()+'">Published: '+esc(new Date(leadPublished).toLocaleString('en-IN',{day:'numeric',month:'short',year:'numeric',hour:'numeric',minute:'2-digit',timeZone:'Asia/Kolkata'}))+' IST</time>'
    : '';
  function phRow(i){return '<div><a class="ph14-row ph-ui-card ph-ui-reveal" href="'+esc(articleHref(i))+'"><div>'+phMeta(i)+'<h3>'+esc(i.title)+'</h3>'+(i.summary?'<p>'+esc(i.summary)+'</p>':'')+'</div>'+phMedia(i,false)+'</a>'+sourceActions(i)+'</div>'}
  var rowHtml=rows.map(phRow).join('');
  var density='<div class="ph-ui-density" role="group" aria-label="Story list spacing"><button type="button" data-news-density="comfortable" aria-pressed="true">Comfortable</button><button type="button" data-news-density="compact" aria-pressed="false">Compact</button></div>';
  const topNews=[lead,...briefs].map((item,index)=>latest(item,index,index?'':leadPublishedMarkup)).join('');
  const tape=$('#tick');
  $('#app').innerHTML=start+`<div class="ph14-hero">
   <section class="ph14-side"><div class="edition-heading"><h2>${c==='all'?'Latest news':esc(label)}</h2><a href="/archive/">View all　→</a></div>
    <div class="feed-options">
     <label>Publisher <select id="feedPublisher"><option value="">All publishers</option></select></label>
     <button type="button" id="headlinesOnly" aria-pressed="${headlinesOnly}">Headlines only</button>
     <span role="status">${list.length} ${list.length === 1 ? 'story' : 'stories'}</span>
    </div>
    ${topNews}</section></div>
   <div class="ph14-section-head edition-heading"><h2>More stories</h2>${density}</div>
   <section class="ph14-feed" aria-label="Latest reports" data-density="comfortable"><div>${rowHtml}</div></section>
   </div>`;
  const root=$('#app .ph-ui-home');
  const publisher = root.querySelector('#feedPublisher');
  for (const name of publishers) publisher.add(new Option(name, name));
  publisher.value = selectedPublisher;
  publisher.addEventListener('change', () => {
   selectedPublisher = publisher.value;
   home(c);
   document.getElementById('feedPublisher').focus({preventScroll:true});
  });
  const toggle = root.querySelector('#headlinesOnly');
  root.classList.toggle('headlines-only', headlinesOnly);
  toggle.addEventListener('click', () => {
   headlinesOnly = !headlinesOnly;
   toggle.setAttribute('aria-pressed', String(headlinesOnly));
   root.classList.toggle('headlines-only', headlinesOnly);
  });
  if (!rows.length) {
   root.querySelector('.ph14-section-head').hidden = true;
   root.querySelector('.ph14-feed').hidden = true;
  }
  if(tape){root.querySelector('.ph14-section-head').before(tape);tape.hidden=!lead || !!selectedPublisher}
  if(remaining.length){
   var listEl=$('#app .ph14-feed > div:first-child');
   if(listEl){
    var button=document.createElement('button'),offset=0;
    button.type='button';button.className='btn secondary ph14-more';
    button.textContent='Load more stories';
    button.addEventListener('click',function(){
     var batch=remaining.slice(offset,offset+20);
     var restoreFocus=document.activeElement===button;
     button.insertAdjacentHTML('beforebegin',batch.map(phRow).join(''));
     var inserted=button.previousElementSibling;
     for(var n=1;n<batch.length;n++)inserted=inserted.previousElementSibling;
     offset+=batch.length;
     if(offset>=remaining.length)button.remove();
     else button.textContent='Load more stories';
     if(ui)ui.observe($('#app .ph-ui-home'));
     if(restoreFocus&&inserted){inserted.classList.add('is-visible');(inserted.querySelector('a')||inserted).focus()}
    });
    listEl.append(button);
   }
  }


  if(ui)ui.bind($('#app .ph-ui-home'));
 };
 if(S&&S.items&&S.items.length)render();
})();
