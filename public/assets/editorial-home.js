(function(){
 function phTs(v){var raw=String(v||'').trim();if(!raw)return 0;raw=raw.split('·').join(' ').split('•').join(' ');var t=Date.parse(raw);return Number.isFinite(t)?t:0}
 function phSorted(items){return Array.from(items).sort(function(a,b){return Number(!!b.editorial_featured)-Number(!!a.editorial_featured)||phTs(b.editorial_featured_at)-phTs(a.editorial_featured_at)||phTs(b.date)-phTs(a.date)||Number(b.id||0)-Number(a.id||0)})}
 function reportType(i){return i.report_type || (String(i.body||'').trim().split(/\s+/).length>=500?'Detailed report':'Short brief')}
 function sourceActions(item){
  var reports=item.related_reports||[];
  var valid=url=>/^https?:\/\//i.test(url||'');
  if(reports.length>1){
   return '<details class="ph14-sources"><summary>'+reports.length+' reports</summary><ul>'+reports.filter(r=>valid(r.url)).map(r=>'<li><a href="'+esc(r.url)+'">'+esc(r.title)+'</a> · '+esc(r.source_name)+' · '+esc(fmt(r.published_at))+'</li>').join('')+'</ul></details>';
  }
  return valid(item.url)?'<a class="ph14-source-link" href="'+esc(item.url)+'">Original source ↗</a>':'';
 }
 function phMeta(i){return '<span class="meta"><b>'+esc(i.category||'News')+' · '+reportType(i)+'</b><span>'+esc(ago(i.date)||fmt(i.date))+'</span><span>'+esc(i.source||'PoliticsHub')+'</span></span>'}
 const guides = [
  {
    "key": "house",
    "topic": "Parliament",
    "title": "How a bill becomes law in India",
    "summary": "From its first reading to the President’s assent, follow an ordinary bill through both Houses of Parliament.",
    "caption": "Lok Sabha, New Delhi"
  },
  {
    "key": "vote",
    "topic": "Elections",
    "title": "What happens to your vote after polling ends?",
    "summary": "At closing time, the presiding officer closes the voting machine and records how many votes were cast. Polling agents can obtain a copy of that account.",
    "caption": "EVM and VVPAT"
  },
  {
    "key": "court",
    "topic": "Judiciary",
    "title": "When can you go directly to the Supreme Court?",
    "summary": "Article 32 gives people the right to approach the Supreme Court to enforce fundamental rights. The Court can issue orders known as writs to protect those rights.",
    "caption": "Supreme Court, New Delhi"
  },
  {
    "key": "city",
    "topic": "Maharashtra",
    "title": "Who runs Mumbai? A guide to the city’s civic bodies",
    "summary": "Mumbai’s municipal corporation handles local services such as water supply, waste collection and many streets. The state government also runs agencies with duties in the city.",
    "caption": "Gateway of India, Mumbai"
  }
];
 let activeGuide=0;
 function guidePhoto(g,eager){
  return '<img data-news-photo src="/assets/edition/'+g.key+'.jpg" alt="'+esc(g.caption)+'" loading="'+(eager?'eager':'lazy')+'" decoding="async">';
 }
 function showGuide(root){
  const g=guides[activeGuide],url='/explainers.html#'+g.key;
  root.querySelector('.edition-slide').innerHTML=`
   <a class="edition-cover" href="${url}">${guidePhoto(g,true)}<small>${esc(g.caption)}</small></a>
   <div class="edition-copy">
    <span class="edition-topic">The big read　/　${esc(g.topic)}</span>
    <h2><a href="${url}">${esc(g.title)}</a></h2>
    <p>${esc(g.summary)}</p>
    <a class="edition-read" href="${url}">Read explainer　→</a>
   </div>`;
  root.querySelector('.edition-position').textContent='0'+(activeGuide+1)+' / 04';
  root.querySelector('.edition-guides').innerHTML=guides.filter(item=>item!==g).map(item=>`
   <a href="/explainers.html#${item.key}">${guidePhoto(item,false)}
   <div><span class="edition-topic">${esc(item.topic)}</span><h3>${esc(item.title)}</h3><small>Explainer</small></div></a>`).join('');
 }
 function latest(item,index,published){
  const date=phTs(item.date),clock=date?new Date(date).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'}):'';
  const title=index?'h3':'h1';
  return `<div class="edition-item"><a class="${index?'ph14-brief':'ph14-lead'} ph-ui-card" href="${esc(articleHref(item))}" title="${reportType(item)==='Short brief'?'Read source-linked brief':'Read detailed report'}">
   <span class="edition-time">${esc(clock)}</span>
   <div><${title}>${esc(item.title)}</${title}>
   <small class="ph14-source-label">${esc(item.source||'Original publisher')} · <span class="${index?'':'ph14-kicker'}">${esc(item.category||'News')}</span></small>
   ${published||''}</div>${phMedia(item,!index)}</a>${sourceActions(item)}</div>`;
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
 home=function(c){
  document.documentElement.lang=c==='hindi'?'hi':'en';
  setActive(c);document.title=(c==='all'?'':(CATS.find(function(x){return x[0]===c})||['',''])[1]+' — ')+'PoliticsHub.in';
  var list=phSorted(S.items.filter(function(i){return inCat(i,c)})),lead=list[0],briefs=list.slice(1,4),rows=list.slice(4,24),remaining=list.slice(24);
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
  var subscribeHtml='<section class="ph14-newsletter" aria-labelledby="ph14NlTitle"><div><span class="ph14-newsletter-eyebrow">THE POLITICSHUB BRIEF</span><h2 id="ph14NlTitle">One important story.<br>Delivered daily.</h2><p>A clear, source-linked news briefing delivered to your email. Free, opt-in, and easy to unsubscribe.</p></div><form id="homeNl"><label for="homeNlEmail" class="ph14-newsletter-label">Your email address</label><div class="ph14-newsletter-fields"><input id="homeNlEmail" type="email" placeholder="you@example.com" autocomplete="email" required><button class="btn" type="submit">Subscribe free →</button></div><label class="ph14-newsletter-check"><input name="privacy" type="checkbox" required> I agree to receive daily emails and the <a href="/privacy.html">Privacy Policy</a>.</label><label class="ph14-newsletter-check"><input name="adult" type="checkbox" required> I confirm I am 18 or older.</label><p id="homeNlMsg" class="ph14-newsletter-message" role="status" aria-live="polite"></p><p class="ph14-newsletter-hint">We email you a confirmation link first. Unsubscribe anytime.</p></form></section>';
  var density='<div class="ph-ui-density" role="group" aria-label="Story list spacing"><button type="button" data-news-density="comfortable" aria-pressed="true">Comfortable</button><button type="button" data-news-density="compact" aria-pressed="false">Compact</button></div>';
  const topNews=[lead,...briefs].map((item,index)=>latest(item,index,index?'':leadPublishedMarkup)).join('');
  const feature=c==='all'?`<section class="edition-feature" aria-label="Featured explainers">
    <div class="edition-slide" aria-live="polite"></div>
    <div class="edition-controls"><button aria-label="Previous explainer" data-step="-1">←</button>
    <span class="edition-position"></span><button aria-label="Next explainer" data-step="1">→</button></div>
   </section>`:'';
  const focus=c==='all'?`<section class="edition-focus"><div class="edition-heading"><h2>In focus</h2>
   <a href="/explainers.html">All explainers　→</a></div><div class="edition-guides"></div></section>`:'';
  const tape=$('#tick');
  $('#app').innerHTML=start+feature+`<div class="ph14-hero">${focus}
   <section class="ph14-side"><div class="edition-heading"><h2>${c==='all'?'Latest news':esc(label)}</h2><a href="/archive/">View all　→</a></div>
    ${topNews}</section></div>
   <div class="ph14-section-head edition-heading"><h2>More stories</h2>${density}</div>
   <section class="ph14-feed" aria-label="Latest reports" data-density="comfortable"><div>${rowHtml}</div></section>
   ${subscribeHtml}</div>`;
  const root=$('#app .ph-ui-home');
  if(tape){root.querySelector('.ph14-section-head').before(tape);tape.hidden=!lead}
  if(feature){
   showGuide(root);
   root.querySelectorAll('[data-step]').forEach(button=>button.addEventListener('click',()=>{
    activeGuide=(activeGuide+Number(button.dataset.step)+guides.length)%guides.length;
    showGuide(root);
   }));
  }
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

  if(typeof bindNewsletter==='function')bindNewsletter();
  if(ui)ui.bind($('#app .ph-ui-home'));
 };
 if(S&&S.items&&S.items.length)render();
})();
