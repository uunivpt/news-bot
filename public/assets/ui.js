/* Lightweight chrome for static pages, server-rendered stories and the home app. */
(() => {
  const path = window.location.pathname;
  // Make the existing GA4 consent bootstrap available on all public pages.
  // This loads only first-party code: no Google request, cookie or analytics
  // event is sent until Google's CMP supplies an applicable consent decision.
  // Pages that are private, administrative, or withheld from indexing stay out.
  if (!/^\/(?:admin(?:\/|$)|api(?:\/|$)|newsroom-console|debug)/.test(path) &&
      !document.querySelector('meta[name="robots"][content*="noindex"]') &&
      !document.querySelector('script[src*="/assets/measurement.js"]')) {
    const measurement = document.createElement('script');
    measurement.src = '/assets/measurement.js?v=ga4coverage1';
    measurement.defer = true;
    measurement.dataset.ga4MeasurementId = 'G-2HVZQST08G';
    document.head.appendChild(measurement);
  }
  const desks = [['','Home'],['maharashtra','Maharashtra'],['india','India'],['politics','Politics'],['world','World'],['hindi','Hindi']];
  try {
    if (localStorage.getItem('ph-consent-v1') === 'preferences') {
      document.documentElement.dataset.theme = localStorage.getItem('ph-theme') === 'dark' ? 'dark' : 'light';
    }
  } catch (_) {}
  // Publication text already declares its provenance and an explicit IST timezone.
  document.querySelectorAll('time[datetime]:not(.article-published):not(.ph14-published-date)').forEach(time => {
    const date = new Date(time.dateTime);
    if (!Number.isNaN(date.getTime())) time.textContent = date.toLocaleString('en-IN', {day:'numeric',month:'short',year:'numeric',hour:'numeric',minute:'2-digit'});
  });
  const search = document.querySelector('#sp');
  if (search) { search.setAttribute('role','dialog'); search.setAttribute('aria-modal','true'); search.setAttribute('aria-label','Search stories'); }
  const main = document.querySelector('main');
  if (main) {
    if (!main.id) main.id = 'main-content';
    main.tabIndex = -1;
    const skip = document.createElement('a');
    skip.className = 'skip-link'; skip.href = '#' + main.id; skip.textContent = 'Skip to content';
    skip.addEventListener('click', event => { event.preventDefault(); main.focus(); main.scrollIntoView(); });
    document.body.prepend(skip);
  }
  const header = document.querySelector('#hd');
  if (header) {
    const logo=header.querySelector('.logo');
    if(logo && !logo.querySelector('span')){
      logo.innerHTML='<img id="lg" src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span>';
    }
    const button=header.querySelector('#bg');
    if(button)button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16M4 12h16M4 19h16"/></svg>';
  }
  if (header && !document.querySelector('#dr')) {
    const top = header.querySelector('.top');
    const logo = header.querySelector('.logo');
    if (logo) { logo.href = '/'; logo.setAttribute('aria-label', 'PoliticsHub.in — home'); }
    let menu = document.querySelector('#bg');
    if (!menu && top) { menu = document.createElement('button'); menu.className = 'ib burger'; menu.id = 'bg'; menu.textContent = '☰'; top.prepend(menu); }
    const dialog = document.createElement('dialog'); dialog.className = 'ui-menu'; dialog.id = 'section-menu'; dialog.setAttribute('aria-label','News sections');
    dialog.innerHTML = '<button type="button" aria-label="Close menu">×</button><strong>Explore PoliticsHub</strong><nav aria-label="Sections">' + desks.map(([key,label]) => '<a href="/'+(key ? key+'/' : '')+'">'+label+'</a>').join('') + '<a href="/briefing/">Quick Briefing</a><a href="/explainers.html">Explainers</a><a href="/exams/">India Exams</a><a href="/#/settings">Settings</a><a href="/topics/">Topics &amp; live coverage</a><a href="/archive/">Archive</a><a href="/sources.html">Sources & references</a><a href="/saved.html">Saved stories</a><a href="/newsletter.html">Newsletter</a><a href="/search.html">Search</a></nav>';
    document.body.append(dialog);
    if (menu) {
      menu.setAttribute('aria-label','Open menu'); menu.setAttribute('aria-controls',dialog.id); menu.setAttribute('aria-expanded','false');
      menu.onclick = () => { dialog.showModal(); menu.setAttribute('aria-expanded','true'); };
      dialog.addEventListener('close', () => { menu.setAttribute('aria-expanded','false'); menu.focus(); });
    }
    dialog.querySelector('button').onclick = () => dialog.close();
    dialog.addEventListener('click', event => { if (event.target === dialog) { const r=dialog.getBoundingClientRect(); if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close(); } });
    const nav = document.createElement('nav'); nav.className = 'ui-section-links'; nav.setAttribute('aria-label','News sections');
    nav.innerHTML = desks.map(([key,label]) => '<a href="/'+(key ? key+'/' : '')+'"'+(key && location.pathname.startsWith('/'+key+'/') ? ' aria-current="page"' : '')+'>'+label+'</a>').join('');
    if (top && logo) {
      top.querySelector('nav')?.remove();
      top.append(nav);
      if (!top.querySelector('#sbtn')) {
        const searchLink = document.createElement('a');
        searchLink.href='/#/search'; searchLink.id='sbtn'; searchLink.className='ib';
        searchLink.setAttribute('aria-label','Search stories');
        searchLink.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M15 15l6 6"/></svg>';
        top.append(searchLink);
      }
    } else header.append(nav);
  }
  document.querySelectorAll('form p.msg').forEach(el => {el.setAttribute('role','status'); el.setAttribute('aria-live','polite');});
  // Load local reading tools after the shared chrome; dependency order is explicit.
  const storeScript=document.createElement('script');storeScript.src='/assets/reading-list.js?v=edition3';
  storeScript.onload=()=>{const readerScript=document.createElement('script');readerScript.src='/assets/reader.js?v=edition3';document.head.append(readerScript)};
  document.head.append(storeScript);
  // Site-preference consent for non-SPA pages; advertising consent is separately
  // handled by the Google-certified CMP, not by these buttons.
  if (!document.querySelector('script[src*="/assets/site.js"]') &&
      !['/admin','/newsroom-console','/debug'].some(prefix => path.startsWith(prefix))) {
    const preferenceReturnFocus = new WeakMap();
    let mode = '';
    try { mode = localStorage.getItem('ph-consent-v1') || ''; } catch (_) {}
    const showSitePreferences = () => {
      document.querySelector('#privacyConsent')?.remove();
      const banner = document.createElement('section');
      banner.id = 'privacyConsent';
      banner.className = 'privacy-consent';
      banner.setAttribute('role', 'region');
      banner.setAttribute('aria-label', 'Site preference choices');
      banner.innerHTML = '<div><strong>Site preferences</strong><p>Essential storage keeps your choice. Optional storage saves reading preferences and bookmarked stories. Google advertising consent is separate and uses its own privacy message where available.</p><a href="/privacy.html">Privacy Policy</a> · <a href="/cookies.html">Cookie Policy</a></div><div class="privacy-actions"><button type="button" class="btn secondary" data-site-preference="essential">Reject All</button><button type="button" class="btn" data-site-preference="preferences">Allow preferences</button></div>';
      document.body.append(banner);
      const dismissIfChosen = () => {
        try { if (['essential','preferences'].includes(localStorage.getItem('ph-consent-v1'))) banner.remove(); } catch (_) {}
      };
      window.addEventListener('ph-preferences-changed', dismissIfChosen);
      window.addEventListener('storage', dismissIfChosen);
      banner.addEventListener('click', event => {
        const button = event.target.closest('[data-site-preference]');
        if (!button) return;
        const choice = button.dataset.sitePreference === 'preferences' ? 'preferences' : 'essential';
        try {
          localStorage.setItem('ph-consent-v1', choice);
          if (choice === 'essential') {
            ['ph-news-cache','ph-news-cache-v6','ph-news-cache-v5','ph-news-cache-v4',
             'ph-theme','ph-cookie','ph-ls','ph-reading-list-v1','ph-reader-size-v1','ph-topic-v1','ph-topic-visits']
              .forEach(key => localStorage.removeItem(key));
            document.documentElement.dataset.theme = 'light';
          }
        } catch (_) {
          let message = banner.querySelector('[role="status"]');
          if (!message) { message = document.createElement('p'); message.setAttribute('role', 'status'); banner.append(message); }
          message.textContent = "Your browser couldn't save this choice. Check browser storage settings and try again.";
          return;
        }
        const restoreFocus = banner.contains(document.activeElement);
        const opener = preferenceReturnFocus.get(banner);
        window.dispatchEvent(new Event('ph-preferences-changed'));
        banner.remove();
        if (restoreFocus && opener?.isConnected) opener.focus();
      });
    };
    if (!mode) showSitePreferences();
    document.addEventListener('click', event => {
      const reopen = event.target.closest('[data-open-consent]');
      if (!reopen) return;
      event.preventDefault();
      showSitePreferences();
      const banner = document.querySelector('#privacyConsent');
      if (banner) {
        preferenceReturnFocus.set(banner, reopen);
        banner.querySelector('[data-site-preference]')?.focus();
      }
    });
    const footer = document.querySelector('footer');
    if (footer && !footer.querySelector('[data-open-consent]')) {
      const reopen = document.createElement('a');
      reopen.href = '/cookies.html';
      reopen.dataset.openConsent = '';
      reopen.textContent = 'Site preferences';
      reopen.style.cssText = 'display:inline-block;margin:12px 16px;text-decoration:underline';
      footer.appendChild(reopen);
    }
  }

  // Hide broken, thumbnail-sized and extreme-aspect images; never let a
  // publisher's low-res icon occupy a full story photo slot.
  function removeUnusablePhoto(image) {
    if (!image?.matches?.('[data-news-photo]')) return;
    const wrapper = image.closest('.ph14-media,.ph14-thumb,.ahero,.edition-cover,.edition-story figure');
    if (wrapper) { wrapper.remove(); return; }
    const card = image.closest('.card');
    if (card) { card.classList.remove('im'); card.classList.add('tx'); }
    image.remove();
  }
  document.addEventListener('error', event => {
    if (event.target?.matches?.('[data-news-photo]')) removeUnusablePhoto(event.target);
  }, true);
  function checkPhoto(photo) {
    if (!photo?.matches?.('[data-news-photo]')) return;
    const width=photo.naturalWidth, height=photo.naturalHeight;
    const large=Boolean(photo.closest('.ph14-media,.ahero,.tile.cv'));
    if (!width || !height || width < (large ? 480 : 280) ||
        height < (large ? 210 : 140) ||
        width / height > 3.5 || width / height < 0.5) {
      removeUnusablePhoto(photo);
    }
  }
  document.addEventListener('load',event=>checkPhoto(event.target),true);
  document.querySelectorAll('img[data-news-photo]').forEach(photo=>{
    if(photo.complete)checkPhoto(photo);
  });
})();
