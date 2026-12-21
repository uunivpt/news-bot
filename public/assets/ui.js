/* Lightweight chrome for static pages, server-rendered stories and the home app. */
(() => {
  const path = window.location.pathname;
  const skipMeasurement = document.currentScript?.hasAttribute('data-skip-measurement');
  // Make the existing GA4 consent bootstrap available on all public pages.
  // This loads only first-party code: no Google request, cookie or analytics
  // event is sent until Google's CMP supplies an applicable consent decision.
  // Pages that are private, administrative, or withheld from indexing stay out.
  if (!skipMeasurement && !/^\/(?:admin(?:\/|$)|api(?:\/|$)|newsroom-console|debug)/.test(path) &&
      !document.querySelector('meta[name="robots"][content*="noindex"]') &&
      !document.querySelector('script[src*="/assets/measurement.js"]')) {
    const measurement = document.createElement('script');
    measurement.src = '/assets/measurement.js?v=ga4coverage1';
    measurement.defer = true;
    measurement.dataset.ga4MeasurementId = 'G-2HVZQST08G';
    document.head.appendChild(measurement);
  }
  const desks = [
    ['all','Home','/'], ['latest','Latest','/archive/'], ['india','India','/india/'],
    ['politics','Politics','/politics/'], ['world','World','/world/'],
    ['explainers','Explainers','/explainers.html'], ['maharashtra','मराठी','/maharashtra/'],
    ['hindi','हिंदी','/hindi/']
  ];
  const utilityLinks = [
    ['/briefing/', 'Quick Briefing'], ['/sources.html', 'Sources & references'],
    ['/saved.html', 'Saved stories'], ['/exams/', 'India Exams'], ['/library/', 'Library'],
    ['/topics/', 'Topics & live coverage'], ['/#/settings', 'Settings'], ['/newsletter.html', 'Newsletter']
  ];
  const current = path.replace(/index\.html$/, '');
  function deskLinks() {
    return desks.map(([key,label,url]) => {
      const exact = current === url;
      const related = (url !== '/' && current.startsWith(url)) ||
        (key === 'explainers' && /^\/(guides|explainers)\//.test(current));
      const marker = exact ? ' aria-current="page"' : related ? ' aria-current="location"' : '';
      return '<a href="'+url+'" data-k="'+key+'"'+marker+'>'+label+'</a>';
    }).join('');
  }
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
  if (main && !document.querySelector('#hd') && main.querySelector('.art')) {
    const masthead = document.createElement('header');
    masthead.id = 'hd';
    masthead.innerHTML = '<div class="top"><a class="logo" href="/">PoliticsHub.in</a></div>';
    main.before(masthead);
  }
  const header = document.querySelector('#hd');
  const top = header?.querySelector('.top');
  const logo = top?.querySelector('.logo');
  const searchIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg>';
  if (logo) {
    logo.href = '/';
    logo.setAttribute('aria-label', 'PoliticsHub.in — home');
    if (!logo.querySelector('span')) logo.innerHTML = '<img id="lg" src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span>';
  }
  if (top && !document.querySelector('#dr')) {
    let menu = top.querySelector('#bg');
    if (!menu) {
      menu = document.createElement('button');
      menu.className = 'ib burger';
      menu.id = 'bg';
      top.prepend(menu);
    }
    const dialog = document.createElement('dialog'); dialog.className = 'ui-menu'; dialog.id = 'section-menu'; dialog.setAttribute('aria-label','News sections');
    dialog.innerHTML = '<button type="button" aria-label="Close menu">×</button><strong>Explore PoliticsHub</strong><nav aria-label="Sections">' +
      deskLinks() + utilityLinks.map(([url,label]) => '<a href="'+url+'">'+label+'</a>').join('') + '</nav>';
    document.body.append(dialog);
    menu.setAttribute('aria-label','Open menu'); menu.setAttribute('aria-controls',dialog.id); menu.setAttribute('aria-expanded','false');
    menu.onclick = () => { dialog.showModal(); menu.setAttribute('aria-expanded','true'); };
    dialog.addEventListener('close', () => { menu.setAttribute('aria-expanded','false'); menu.focus(); });
    dialog.querySelector('button').onclick = () => dialog.close();
    dialog.addEventListener('click', event => { if (event.target === dialog) { const r=dialog.getBoundingClientRect(); if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)dialog.close(); } });
    const nav = document.createElement('nav'); nav.className = 'ui-section-links'; nav.setAttribute('aria-label','News sections');
    nav.innerHTML = deskLinks();
    top.querySelector('nav')?.remove();
    top.append(nav);
    const searchLink = document.createElement('a');
    searchLink.href='/#/search'; searchLink.id='sbtn'; searchLink.className='ib';
    searchLink.setAttribute('aria-label','Search stories');
    top.querySelector('#sbtn')?.remove();
    top.append(searchLink);
  }
  const burger = top?.querySelector('#bg');
  if (burger) burger.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h10"/></svg>';
  const searchButton = top?.querySelector('#sbtn');
  if (searchButton) searchButton.innerHTML = searchIcon;
  // Keep the active desk visible inside the horizontally scrolling mobile nav.
  function showCurrentDesk() {
    const active = top?.querySelector('nav [aria-current]');
    if (!active) return;
    const strip = active.parentElement;
    const link = active.getBoundingClientRect();
    const bounds = strip.getBoundingClientRect();
    if (link.right > bounds.right) strip.scrollLeft += link.right - bounds.right + 12;
    if (link.left < bounds.left) strip.scrollLeft -= bounds.left - link.left + 12;
  }
  document.fonts?.ready.then(showCurrentDesk);
  window.addEventListener('resize', showCurrentDesk);
  if (main && header && !document.querySelector('body > footer')) {
    document.body.append(document.createElement('footer'));
  }
  const footer = document.querySelector('body > footer');
  if (footer && !footer.querySelector('.cp')) {
    const existing = Array.from(footer.querySelectorAll('a[href]'));
    footer.className = 'edition-footer';
    footer.innerHTML = `<div class="wrap">
<div><img src="/favicon.svg" alt="PoliticsHub.in" width="420" height="380"><p class="ser">Source-linked news. Clearly.</p></div>
<div><h4>Information</h4><ul><li><a href="/privacy.html">Privacy</a></li><li><a href="/cookies.html">Cookies</a></li><li><a href="/cookies.html" data-open-consent>Site preferences</a></li><li><a href="/terms.html">Terms</a></li><li><a href="/data-rights.html">Data rights</a></li><li><a href="/licenses.html">Licenses</a></li><li><a href="/disclaimer.html">Disclaimer</a></li><li><a href="/#/settings">Settings</a></li></ul></div>
<div><h4>News desks</h4><ul><li><a href="/maharashtra/">Maharashtra desk</a></li><li><a href="/india/">India news desk</a></li><li><a href="/politics/">Politics desk</a></li><li><a href="/world/">World news desk</a></li><li><a href="/archive/">All stories</a></li><li><a href="/library/">News library</a></li><li><a href="/exams/">Official exam notices</a></li><li><a href="/sources.html">Sources & references</a></li><li><a href="/guides/election-results.html">Election Results Guide</a></li><li><a href="/guides/maharashtra-mlc.html">Maharashtra Council Explainer</a></li></ul></div>
<div><h4>Contact &amp; social</h4><ul>
<li><a href="/contact.html">Contact Us</a></li>
<li><a href="mailto:politicshub.in@gmail.com">politicshub.in@gmail.com</a></li>
<li><a href="https://www.instagram.com/politicshub.in/" target="_blank" rel="noopener noreferrer">Instagram @politicshub.in</a></li>
<li><a href="https://t.me/politicshubin" target="_blank" rel="noopener noreferrer">Telegram</a></li>
<li><a href="/topics/">Topics &amp; live coverage</a></li>
<li><a href="/newsletter.html">Subscribe to daily news</a></li>
</ul></div>
</div><div class="wrap cp">© <span id="yr" data-year></span> PoliticsHub.in newsroom</div>`;
    footer.querySelector('[data-year]').textContent = new Date().getFullYear();
    const known = new Set(Array.from(footer.querySelectorAll('a'), link => link.href));
    for (const link of existing) {
      if (known.has(link.href) || link.href === location.origin + '/') continue;
      const item = document.createElement('li');
      item.append(link);
      footer.querySelector('ul').append(item);
      known.add(link.href);
    }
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
    const wrapper = image.closest('.ph14-media,.ph14-thumb,.ahero,.edition-cover,.edition-story figure,.related-photo');
    if (wrapper) { wrapper.remove(); return; }
    image.remove();
  }
  document.addEventListener('error', event => {
    if (event.target?.matches?.('[data-news-photo]')) removeUnusablePhoto(event.target);
  }, true);
  function checkPhoto(photo) {
    if (!photo?.matches?.('[data-news-photo]')) return;
    const width=photo.naturalWidth, height=photo.naturalHeight;
    const large=Boolean(photo.closest('.ph14-media,.ahero,.edition-cover'));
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
