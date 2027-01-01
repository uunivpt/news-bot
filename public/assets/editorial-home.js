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
function pickReads(stories) {
  const dialog = document.createElement("dialog");
  dialog.className = "ph-picks";
  dialog.setAttribute("aria-label", "Pick my reads");
  dialog.innerHTML = `<style>
 dialog.ph-picks{margin:auto;padding:0;border:0;border-radius:18px;background:#122e32;color:#fffcf5;width:min(94vw,480px);max-height:94dvh;overflow:auto;box-shadow:0 24px 88px #041f2955;font:15px/1.4 system-ui}
 .ph-picks::backdrop{background:#07181bdd}
 .ph-picks .pick-wrap{padding:16px;overflow:hidden}
 .ph-picks .pick-bar{display:flex;gap:8px;align-items:center;justify-content:space-between}
 .ph-picks button{min-height:44px;padding:8px 12px;border:1px solid #ffffff55;color:inherit;border-radius:30px;background:transparent;cursor:pointer;font:600 14px system-ui}
 .ph-picks button:disabled{opacity:.4;cursor:default}
 .ph-picks button[data-keep]{background:#ffd284;color:#102c31}
 .ph-picks button:focus-visible,.ph-picks a:focus-visible{outline:3px solid #669fff}
 .ph-picks .pick-meter{display:flex;gap:4px;margin:12px 0}
 .ph-picks .pick-meter i{height:4px;flex:1;background:#ffffff33;border-radius:4px}
 .ph-picks .pick-card{touch-action:pan-y pinch-zoom;background:#fff9eb;color:#172e30;padding:20px;border-radius:12px;margin-bottom:14px;overflow-wrap:anywhere}
 .ph-picks .pick-card h2{font:700 clamp(23px,5vw,31px)/1.13 Georgia,serif;letter-spacing:-.02em;color:inherit;margin:14px 0}
 .ph-picks .pick-card small{display:block;color:#87402b;font:700 12px/1.45 system-ui;text-transform:uppercase;letter-spacing:.05em}
 .ph-picks .pick-card p{font:16px/1.45 system-ui;color:inherit;margin:8px 0}
 .ph-picks .pick-card figure{margin:10px 0;display:block;width:100%;height:auto}
 .ph-picks .pick-card img{pointer-events:none;width:100%;height:clamp(100px,20dvh,200px);object-fit:cover;border-radius:6px}
 .ph-picks .pick-card figcaption{font:11px/1.3 system-ui;color:#465451;position:static}
 .ph-picks .pick-card a{display:block;color:#14393c;text-decoration:underline;font:700 20px/1.2 Georgia;padding:10px 0 16px}
 .ph-picks .pick-footer{position:sticky;bottom:0;background:#122e32;padding:10px 16px}
 .ph-picks .pick-footer button{flex:1}
 .ph-picks [hidden]{display:none!important}
 </style>
 <div class="pick-wrap">
 <div class="pick-bar"><strong>Pick my reads</strong><button data-review></button><button data-close aria-label="Close">✕</button></div>
 <div class="pick-meter" aria-hidden="true"></div>
 <div class="pick-card" aria-live="polite"></div>
 <div data-hint></div></div>
 <div class="pick-footer pick-bar"><button data-skip>← Skip</button><button data-undo>Undo</button><button data-keep>Keep →</button><button data-restart>Start over</button></div>`;
  const get = (s) => dialog.querySelector(s);
  const card = get(".pick-card"),
    meter = get(".pick-meter"),
    choices = [];
  let reviewing = false,
    start = null;
  const motion = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const picked = () => stories.filter((_, i) => choices[i]);
  function paint() {
    start = null;
    const selected = picked();
    const i = choices.length;
    const done = i === stories.length;
    const review = reviewing || done;
    get("[data-review]").textContent =
      review && !done ? "Continue" : "My picks · " + selected.length;
    get("[data-review]").disabled = done;
    get("[data-undo]").disabled = !i;
    get("[data-keep]").hidden = get("[data-skip]").hidden = review;
    get("[data-restart]").hidden = !review;
    meter.replaceChildren();
    stories.forEach((_, j) => {
      const line = document.createElement("i");
      if (j < i) line.style.background = choices[j] ? "#ffd284" : "#9fb5b5";
      else if (j === i) line.style.background = "#fff";
      meter.append(line);
    });
    if (review) {
      card.innerHTML =
        "<h2>" +
        (selected.length ? "Your reading list" : "No picks yet") +
        "</h2>" +
        selected
          .map(
            (item) =>
              "<small>" +
              esc(item.source || "News") +
              '</small><a target="_blank" rel="noopener" href="' +
              esc(articleHref(item)) +
              '">' +
              esc(item.title) +
              " ↗</a>",
          )
          .join("");
      get("[data-hint]").textContent =
        "Stories open in new tabs. Closing this picker clears your choices.";
    } else {
      const item = stories[i],
        summary = String(item.summary || "").trim();
      const excerpt =
        summary.length > 220
          ? summary.slice(0, 220).replace(/\s+\S*$/, "") + "…"
          : summary;
      card.innerHTML =
        "<small>" +
        (i + 1) +
        " / " +
        stories.length +
        " · " +
        esc(item.category || "News") +
        "</small>" +
        phMedia(item, false) +
        "<h2>" +
        esc(item.title) +
        "</h2>" +
        (excerpt ? "<p>" + esc(excerpt) + "</p>" : "") +
        "<small>" +
        esc(item.source || "News") +
        " · " +
        esc(ago(item.date) || fmt(item.date)) +
        "</small>";
      const image = card.querySelector("img");
      if (image) image.onerror = () => image.closest("figure")?.remove();
      get("[data-hint]").textContent =
        "Swipe left to skip, right to keep. Picks last until you close.";
    }
    dialog.scrollTop = 0;
  }
  function choose(keep) {
    if (reviewing || choices.length === stories.length) return;
    choices.push(keep);
    paint();
    if (motion && card.animate)
      card.animate(
        [
          {
            opacity: 0.5,
            transform: "translateX(" + (keep ? "-" : "") + "22px)",
          },
          { opacity: 1, transform: "translateX(0)" },
        ],
        { duration: 180 },
      );
  }
  get("[data-skip]").onclick = () => choose(false);
  get("[data-keep]").onclick = () => choose(true);
  get("[data-undo]").onclick = () => {
    choices.pop();
    reviewing = false;
    paint();
  };
  get("[data-review]").onclick = () => {
    reviewing = !reviewing;
    paint();
  };
  get("[data-restart]").onclick = () => {
    choices.length = 0;
    reviewing = false;
    paint();
  };
  get("[data-close]").onclick = () => dialog.close();
  dialog.onkeydown = (e) => {
    if (e.repeat || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
      e.preventDefault();
      choose(e.key === "ArrowRight");
    }
  };
  card.onpointerdown = (e) => {
    if (
      !e.isPrimary ||
      e.button !== 0 ||
      reviewing ||
      choices.length === stories.length
    )
      return;
    start = { id: e.pointerId, x: e.clientX, y: e.clientY };
    card.setPointerCapture(e.pointerId);
  };
  card.onpointercancel = () => {
    start = null;
  };
  card.onpointerup = (e) => {
    if (!start || start.id !== e.pointerId) return;
    const dx = e.clientX - start.x,
      dy = e.clientY - start.y;
    start = null;
    if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.4) choose(dx > 0);
  };
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  paint();
  dialog.showModal();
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
  const currentFeed = c==='hindi' ? S.hindiFeedCurrent : S.primaryFeedCurrent;
  if(!lead && !currentFeed && (document.querySelector('#app .edition-cards a.edition-story') ||
      (c==='all' && document.querySelector('#news-home-title'))))return;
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
   <section class="ph14-side"><div class="edition-heading"><h2>${(c==='all'||c==='latest')?'Latest news':esc(label)}</h2><a href="/archive/">Full archive　→</a></div>
    <div class="feed-options">
     <label>Publisher <select id="feedPublisher"><option value="">All publishers</option></select></label>
     <button type="button" id="headlinesOnly" aria-pressed="${headlinesOnly}">Headlines only</button>
     <button type="button" data-picks>Pick my reads →</button>
     <span role="status">${list.length} ${list.length === 1 ? 'story' : 'stories'}</span>
    </div>
    ${topNews}</section></div>
   <div class="ph14-section-head edition-heading"><h2>More stories</h2>${density}</div>
   <section class="ph14-feed" aria-label="Latest reports" data-density="comfortable"><div>${rowHtml}</div></section>
   </div>`;
  const root=$('#app .ph-ui-home');
  root.querySelector('[data-picks]').onclick = () => pickReads(list.slice(0,10));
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
