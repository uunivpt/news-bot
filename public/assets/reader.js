(() => {
 'use strict';
 const $=s=>document.querySelector(s);
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let storage;
 try{storage=window.localStorage}catch(_){storage={getItem:()=>null,setItem:()=>{throw Error('Unavailable')},removeItem:()=>{}}}
 const allowed=()=>{try{return storage.getItem('ph-consent-v1')==='preferences'}catch(_){return false}};
 const sizeKey='ph-reader-size-v1',sizes=['normal','large','larger'];
 function readingSize(){if(!allowed())return 'normal';try{const size=storage.getItem(sizeKey);return sizes.includes(size)?size:'normal'}catch(_){return 'normal'}}
 const list=window.PHReadingList.create(storage,location.origin,allowed);
 const storageError="Your browser couldn't update saved stories. Check browser storage settings.";
 let current=null,scheduled=false;
 function notice(text){let node=$('#readerNotice');if(!node){node=document.createElement('p');node.id='readerNotice';node.className='reader-notice';node.setAttribute('role','status');$('.reader-tools')?.append(node)}if(node)node.textContent=text}
 function referenceText(article){
  const line=value=>String(value||'').replace(/\s+/g,' ').trim();
  const title=line(article.querySelector('h1')?.textContent);
  const reading=window.PHReadingList.clean({url:location.href,title},location.origin);
  if(!reading)return '';
  const source=line(article.querySelector('.by > span:last-child')?.textContent)||'Source unavailable';
  const published=line(article.querySelector('.by .article-published')?.textContent)||'Publication date unavailable';
  const parts=[title,'Source: '+source,published,'Read on PoliticsHub: '+new URL(reading.url,location.origin).href];
  const original=[...article.querySelectorAll('.src a[href]')].find(link=>line(link.textContent)==='Read the original report');
  try{
   const value=original?.getAttribute('href')||'';
   if(/^https?:\/\//i.test(value)){
    const url=new URL(value);
    if(!url.username&&!url.password)parts.push('Original report: '+url.href);
   }
  }catch(_){}
  return parts.join('\n');
 }
 async function copyReference(button){
  const article=button.closest('article.art'),tools=button.closest('.reader-tools');
  if(!article||!tools||button.dataset.copying)return;
  const text=referenceText(article);if(!text)return;
  const active=()=>article.isConnected&&tools.isConnected&&$('article.art')===article;
  let status=tools.querySelector('[data-reference-status]');
  if(!status){status=document.createElement('p');status.dataset.referenceStatus='';status.className='reader-notice';status.setAttribute('role','status');tools.append(status)}
  tools.querySelector('[data-reference-text]')?.remove();
  button.dataset.copying='true';button.setAttribute('aria-busy','true');status.textContent='Copying reference…';
  try{
   if(!navigator.clipboard?.writeText)throw Error('Clipboard unavailable');
   await navigator.clipboard.writeText(text);
   if(active())status.textContent='Reference copied with source and publication details.';
  }catch(_){
   if(!active())return;
   status.textContent='Could not copy automatically. Select and copy the reference below:';
   const field=document.createElement('textarea');field.dataset.referenceText='';field.readOnly=true;
   field.setAttribute('aria-label','Article reference');field.rows=7;field.style.cssText='width:100%;color:var(--ink);background:var(--card);border:1px solid var(--line);padding:12px';field.value=text;
   tools.append(field);field.focus();field.select();
  }finally{delete button.dataset.copying;button.removeAttribute('aria-busy')}
 }
 function sync(){
  const button=$('[data-reader-save]');if(!button||!current)return;
  const saved=list.read().some(x=>x.url===current.url);
  button.textContent=saved?'Saved ✓':'Save story';button.setAttribute('aria-pressed',String(saved));
 }
 let clipAssets;
 function loadClipScript(file){
  return new Promise((resolve,reject)=>{
   const script=document.createElement('script');
   script.src='/assets/'+file;
   script.onload=resolve;script.onerror=reject;
   document.head.append(script);
  });
 }
 async function clipStory(button,article,path){
  button.disabled=true;
  try{
   clipAssets??=Promise.all([loadClipScript('qr-generator.js'),loadClipScript('clipping.js')]);
   await clipAssets;
   if(article.isConnected&&current?.url===path)window.PHClip(article,'https://politicshub.in'+path);
  }catch(_){
   clipAssets=null;
   if(article.isConnected)notice('Could not create a clipping. Try again or use Copy reference.');
  }finally{button.disabled=false}
 }
function attachStoryTools(article, tools, title) {
  const listen = tools.querySelector("[data-listen]");
  const rewind = tools.querySelector("[data-rewind]");
  const speech = window.speechSynthesis;
  const isHindi = location.pathname.startsWith("/hindi/");
  const lang = /[\u0900-\u097f]/.test(title)
    ? isHindi
      ? "hi-IN"
      : "mr-IN"
    : "en-IN";
  const el = (parent, tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  };
  listen.onclick = () => {
    if (!speech || !window.SpeechSynthesisUtterance) {
      notice(
        "Speech is unavailable in this browser. Try the device read-aloud feature.",
      );
      return;
    }
    const existing = tools.querySelector(".ph-audio");
    if (existing) {
      existing.querySelector("button:not(:disabled)").focus();
      return;
    }
    const pieces = [
      title,
      ...Array.from(article.querySelectorAll(".body p"), (p) =>
        p.textContent.trim(),
      ),
    ]
      .filter(Boolean)
      .flatMap((p) => p.split(/(?<=[.!?।])\s+/))
      .flatMap((s) => s.match(/.{1,160}(?:\s|$)|.{1,160}/gu) || []);
    const box = el(tools, "section", "");
    box.className = "ph-audio";
    box.style.cssText =
      "flex:1 0 100%;min-width:0;border-radius:12px;background:#103331;color:#fffbef;padding:16px;box-sizing:border-box;overflow-wrap:anywhere";
    const counter = el(box, "small", "");
    const caption = el(box, "div", "");
    caption.style.cssText = "font:20px/1.4 Georgia,serif;margin:12px 0";
    const controls = el(box, "div", "");
    controls.style.cssText = "display:flex;flex-wrap:wrap;gap:6px";
    const prev = el(controls, "button", "Back");
    const toggle = el(controls, "button", "Pause");
    const next = el(controls, "button", "Next");
    const rate = el(controls, "select", "");
    rate.setAttribute("aria-label", "Speech speed");
    for (const speed of [0.8, 1, 1.25, 1.5, 2])
      rate.add(new Option(speed + "×", speed));
    rate.value = "1";
    const language = el(controls, "select", "");
    language.setAttribute("aria-label", "Reading voice language");
    for (const [name, code] of [["English", "en-IN"], ["मराठी", "mr-IN"], ["हिन्दी", "hi-IN"]]) {
      language.add(new Option(name, code));
    }
    language.value = lang;
    const end = el(controls, "button", "Close");
    for (const b of controls.children)
      b.style.cssText =
        "color:#103331;background:#fff8e6;padding:8px;border-radius:6px;border:none;min-height:40px";
    const hint = el(
      box,
      "small",
      "Voice depends on your browser and may use an online service. Changing voice does not translate text. Resume repeats the current passage.",
    );
    hint.setAttribute("role", "status");
    let index = 0,
      active = null,
      finished = false;
    function stop() {
      if (active) {
        active = null;
        speech.cancel();
      }
      toggle.textContent = "Resume";
    }
    function close() {
      stop();
      observer.disconnect();
      window.removeEventListener("pagehide", close);
      box.remove();
    }
    const observer = new MutationObserver(() => {
      if (!box.isConnected) close();
    });
    observer.observe(document.body, { childList: true, subtree: true });
    window.addEventListener("pagehide", close);
    function play(i) {
      stop();
      if (!box.isConnected) return;
      if (i >= pieces.length) {
        finished = true;
        toggle.textContent = "Replay";
        return;
      }
      finished = false;
      index = i;
      counter.textContent =
        "READ ALONG   /   " + (index + 1) + " of " + pieces.length;
      caption.textContent = pieces[i];
      prev.disabled = i === 0;
      next.disabled = i === pieces.length - 1;
      const u = new SpeechSynthesisUtterance(pieces[i]);
      active = u;
      u.lang = language.value;
      u.rate = Number(rate.value);
      u.onend = () => {
        if (active === u) {
          active = null;
          play(i + 1);
        }
      };
      u.onerror = () => {
        if (active === u) {
          active = null;
          toggle.textContent = "Retry";
          hint.textContent =
            "Voice unavailable. Check your device speech settings or try another browser.";
        }
      };
      toggle.textContent = "Pause";
      try { speech.speak(u); } catch { u.onerror(); }
    }
    toggle.onclick = () => (active ? stop() : play(finished ? 0 : index));
    prev.onclick = () => play(index - 1);
    next.onclick = () => play(index + 1);
    language.onchange = rate.onchange = () => {
      if (active) play(index);
    };
    end.onclick = () => {
      close();
      listen.focus();
    };
    play(0);
  };
  rewind.onclick = () => {
    const d = document.createElement("dialog");
    d.className = "ph-rewind";
    d.setAttribute("aria-label", "Story rewind");
    d.innerHTML = `<style>
 .ph-rewind{margin:auto;box-sizing:border-box;width:min(94vw,800px);max-height:90dvh;overflow:auto;background:#fbf8ef;color:#142e2c;padding:clamp(16px,4vw,34px);border:none;border-radius:16px;overflow-wrap:anywhere;font:16px/1.45 system-ui}
 .ph-rewind::backdrop{background:#071e20b8}
 .ph-rewind :is(button,input,select){font:inherit;max-width:100%;min-width:0;border-radius:6px;padding:8px;border:1px solid #bcc7c4;color:inherit;background:white;min-height:44px;cursor:pointer}
 .ph-rewind button:hover,.ph-rewind button[type=submit]{background:#113f3c;color:white}
 .ph-rewind form,.ph-rewind nav{display:flex;gap:6px;margin:14px 0;flex-wrap:wrap}
 .ph-rewind input{flex:1}
 .ph-rewind header{font: bold 32px Georgia}
 .ph-rewind .pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,265px),1fr));gap:12px;margin-top:16px}
 .ph-rewind section{min-width:0;padding:15px;background:#ecebde;border-top:4px solid #aa4226}
 .ph-rewind a{display:block;font:bold 21px/1.2 Georgia;text-decoration:underline;color:#123c39;margin:12px 0}
 .ph-rewind summary{cursor:pointer;margin:16px 0}
 .ph-rewind li{border-left:2px solid #93ada4;padding:8px 12px;list-style:none}
 </style>
 <button style="float:right" aria-label="Close">✕</button><header>Story rewind</header>
 <small>Pick a headline term or search the archive. Compare two reports in time.</small>
 <form><input type="search" aria-label="Archive topic" placeholder="Name, place or topic" required minlength="2" maxlength="120"><button type="submit">Trace</button></form>
 <nav aria-label="Headline terms"></nav><div role="status"></div><div class="results"></div>`;
    const input = d.querySelector("input"),
      form = d.querySelector("form"),
      status = d.querySelector("[role=status]"),
      results = d.querySelector(".results");
    const skip = new Set(
      "with from that this after before over about their into says will have they when amid more under were what against first than been".split(
        " ",
      ),
    );
    const terms = [
      ...new Set(title.match(/[\p{L}][\p{L}\p{M}]{2,}/gu) || []),
    ].filter((w) => !skip.has(w.toLowerCase()));
    terms.sort((a, b) => Number(/^[A-Z]/.test(b)) - Number(/^[A-Z]/.test(a)));
    for (const word of terms.slice(0, 6)) {
      el(d.querySelector("nav"), "button", word).onclick = () => {
        input.value = word;
        form.requestSubmit();
      };
    }
    let request;
    const date = (r) =>
      new Date(r.published_at_iso).toLocaleDateString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "numeric",
        month: "short",
        year: "numeric",
      });
    function story(parent, r) {
      el(
        parent,
        "small",
        date(r) + " · " + (r.source_name || "Unknown source"),
      );
      const a = el(parent, "a", r.title);
      const desk = ["politics", "world", "hindi"].includes(r.category)
        ? r.category
        : "india";
      a.href = "/" + desk + "/" + (r.news_number || r.id);
    }
    form.onsubmit = async (event) => {
      event.preventDefault();
      const q = input.value.trim();
      if (q.length < 2) {
        status.textContent = "Enter two or more characters.";
        return;
      }
      request?.abort();
      const op = (request = new AbortController());
      const timer = setTimeout(() => op.abort(), 20000);
      results.replaceChildren();
      status.textContent = "Searching the archive…";
      try {
        const response = await fetch(
          "/api/search?limit=50&q=" + encodeURIComponent(q),
          { signal: op.signal },
        );
        if (!response.ok) throw Error();
        const data = await response.json();
        if (request !== op || !d.isConnected) return;
        const rows = data
          .filter(
            (r) =>
              r?.title &&
              /^\d+$/.test(r.news_number || r.id) &&
              Number.isFinite(Date.parse(r.published_at_iso)),
          )
          .sort(
            (a, b) =>
              Date.parse(a.published_at_iso) - Date.parse(b.published_at_iso),
          );
        if (!rows.length) {
          status.textContent =
            "No dated reports found. Try another name or a shorter phrase.";
          return;
        }
        status.textContent =
          rows.length +
          " dated reports for “" +
          q +
          "” from the top 50 matches, oldest first. Shared terms can refer to different events.";
        if (rows.length > 1) {
          const pair = el(results, "div", "");
          pair.className = "pair";
          for (const [label, index] of [
            ["Report A", 0],
            ["Report B", rows.length - 1],
          ]) {
            const panel = el(pair, "section", "");
            const select = el(panel, "select", "");
            select.setAttribute("aria-label", label);
            rows.forEach((r, i) =>
              select.add(
                new Option(i + 1 + " · " + date(r) + " · " + r.title, i),
              ),
            );
            select.selectedIndex = index;
            const body = el(panel, "div", "");
            select.onchange = () => {
              const r = rows[select.selectedIndex];
              body.replaceChildren();
              story(body, r);
              if (r.summary) el(body, "div", r.summary);
            };
            select.onchange();
          }
        }
        const timeline = el(results, "details", "");
        el(timeline, "summary", "Timeline · " + rows.length + " reports");
        timeline.open = true;
        const list = el(timeline, "ol", "");
        rows.forEach((r) => story(el(list, "li", ""), r));
      } catch (_) {
        if (request === op)
          status.textContent = "Archive unavailable. Try again shortly.";
      } finally {
        clearTimeout(timer);
      }
    };
    d.querySelector("button").onclick = () => d.close();
    d.onclose = () => {
      request?.abort();
      d.remove();
    };
    article.append(d);
    d.showModal();
  };
}

 function enhanceArticle(){
  const article=$('article.art'),heading=article?.querySelector('h1');if(!heading)return;
  const url=location.href;
  const text=Array.from(article.querySelectorAll('.body p'),p=>p.textContent.trim()).filter(Boolean).join('\n\n');
  current=window.PHReadingList.clean({url,title:heading.textContent,text,source:article.querySelector('.by')?.textContent||''},location.origin);
  if(!current||article.querySelector('.reader-tools'))return;
  const words=(article.querySelector('.body')?.textContent||'').trim().split(/\s+/).filter(Boolean).length;
  const tools=document.createElement('div');tools.className='reader-tools';tools.setAttribute('aria-label','Reading tools');
  tools.innerHTML='<span>'+Math.max(1,Math.ceil(words/220))+' min read</span><button type="button" data-listen>▶ Listen</button><button type="button" data-rewind>Story rewind</button><button type="button" data-clip>Make clipping</button><button type="button" data-reader-save aria-pressed="false">Save story</button><a href="/saved.html">Saved stories</a><label>Text size <select data-reader-size aria-label="Article text size"><option value="normal">Standard</option><option value="large">Large</option><option value="larger">Extra large</option></select></label><button type="button" data-reader-reference>Copy reference</button><button type="button" data-reader-print>Print</button>';
  attachStoryTools(article,tools,heading.textContent);
  const storyPath=current.url;
  tools.querySelector('[data-clip]').onclick=event=>clipStory(event.currentTarget,article,storyPath);
  (article.querySelector('.ah')||heading).insertAdjacentElement('afterend',tools);
  const size=readingSize();article.setAttribute('data-reader-size',size);tools.querySelector('[data-reader-size]').value=size;sync();
 }
 function renderSaved(){
  const root=$('#savedList');if(!root)return;
  const items=list.read(),query=$('#savedQuery')?.value||'';
  const rows=window.PHReadingList.select(items,query,$('#savedOrder')?.value||'recent');
  const count=$('#savedCount');if(count)count.textContent=(items.length&&query.trim()?rows.length+' of '+items.length:items.length)+' saved '+(items.length===1?'story':'stories');
  const filters=$('#savedFilters');if(filters)filters.hidden=!items.length;
  const choices=$('#savedConsent');if(choices)choices.hidden=allowed();
  const clear=$('[data-reader-clear]');if(clear)clear.disabled=!items.length;
  const exporter=$('[data-reader-export]');if(exporter)exporter.disabled=!items.length;
  root.innerHTML=rows.length?rows.map(row=>'<article class="saved-story"><div><h2><a href="'+esc(row.url)+'">'+esc(row.title)+'</a></h2><p>Saved '+esc(new Date(row.savedAt).toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'}))+'</p>'+(row.text?'<details class="saved-copy"><summary>Read saved text</summary><p>'+esc(row.text)+'</p><button type="button" data-download-copy="'+esc(row.url)+'">Download text</button></details>':'')+'</div><button type="button" data-reader-remove="'+esc(row.url)+'" aria-label="Remove '+esc(row.title)+' from saved stories">Remove</button></article>').join(''):items.length?'<div class="reader-empty"><h2>No matching saved stories.</h2><p>Try another headline word or reset the filters to see your full list.</p></div>':'<div class="reader-empty"><h2>Your next read belongs here.</h2><p>Open a report and choose Save story. Your list stays on this browser, with up to 100 stories.</p><a class="btn" href="/">Explore latest news ↗</a></div>';
 }
 $('#savedFilters')?.addEventListener('submit',event=>event.preventDefault());
 $('#savedQuery')?.addEventListener('input',renderSaved);
 $('#savedOrder')?.addEventListener('change',renderSaved);
 $('#savedReset')?.addEventListener('click',()=>{
  $('#savedQuery').value='';$('#savedOrder').value='recent';renderSaved();$('#savedQuery').focus();
 });
 document.addEventListener('click',event=>{
  const download=event.target.closest('[data-download-copy]');
  if(download){
   const item=list.read().find(row=>row.url===download.dataset.downloadCopy);
   if(!item?.text)return;
   const copy=[item.title,item.source,new URL(item.url,location.origin).href,item.text].join('\n\n');
   const fileURL=URL.createObjectURL(new Blob([copy],{type:'text/plain;charset=utf-8'}));
   const link=document.createElement('a');link.href=fileURL;link.download='politicshub-article.txt';
   document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(fileURL),10000);
   return;
  }
  if(event.target.closest('[data-reader-export]')){
   let url;
   try{
    const file=window.PHReadingList.bookmarks(list.read(),location.origin);
    if(!file.count){notice('Allow preferences and save a story before exporting bookmarks.');return}
    url=URL.createObjectURL(new Blob([file.html],{type:'text/html;charset=utf-8'}));
    const link=document.createElement('a');link.href=url;link.download='politicshub-saved-stories.html';
    document.body.append(link);link.click();link.remove();
    notice('Prepared '+file.count+' saved '+(file.count===1?'link':'links')+'. Import the file using your browser’s bookmarks manager.');
   }catch(_){notice('Your browser could not prepare the bookmark file. Try again.')}
   finally{if(url)setTimeout(()=>URL.revokeObjectURL(url),10000)}
  }
  const reference=event.target.closest('[data-reader-reference]');if(reference)copyReference(reference);
  if(event.target.closest('[data-reader-save]')){
   if(!allowed()){notice('Allow preferences in Settings to save stories on this device.');return}
   const saved=list.read().some(x=>x.url===current?.url);
   const ok=saved?list.remove(current.url):list.add(current);
   sync();notice(ok?(saved?'Removed from saved stories.':'Saved on this device.'):storageError);
  }
  const remove=event.target.closest('[data-reader-remove]');
  if(remove){const ok=list.remove(remove.dataset.readerRemove);if(ok){renderSaved();$('#savedCount')?.focus()}notice(ok?'Removed from saved stories.':storageError)}
  if(event.target.closest('[data-reader-clear]')){const ok=list.clear();if(ok){renderSaved();$('#savedCount')?.focus()}notice(ok?'Saved stories cleared.':storageError)}
  if(event.target.closest('[data-reader-print]'))window.print();
  if(event.target.closest('[data-reader-consent]')){
   try{storage.setItem('ph-consent-v1','preferences')}catch(_){notice("Your browser couldn't enable preferences. Check browser storage settings.");return}
   window.dispatchEvent(new Event('ph-preferences-changed'));
   renderSaved();sync();notice('Preferences enabled. You can now save stories on this device.');
  }
 });
 document.addEventListener('change',event=>{
  if(!event.target.matches('[data-reader-size]')||!sizes.includes(event.target.value))return;
  $('article.art')?.setAttribute('data-reader-size',event.target.value);
  if(allowed())try{storage.setItem(sizeKey,event.target.value)}catch(_){notice("Text size changed for this article, but your browser couldn't remember it.")}
 });
 const refresh=()=>{renderSaved();sync()};
 window.addEventListener('storage',refresh);window.addEventListener('ph-preferences-cleared',refresh);window.addEventListener('ph-preferences-changed',refresh);
 document.addEventListener('click',event=>{if(event.target.closest('[data-consent-choice]'))queueMicrotask(refresh)});
 const app=$('#app');if(app)new MutationObserver(()=>{if(!scheduled){scheduled=true;queueMicrotask(()=>{scheduled=false;enhanceArticle()})}}).observe(app,{childList:true,subtree:true});
 enhanceArticle();renderSaved();
})();
