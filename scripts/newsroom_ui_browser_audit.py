"""Exercise the PoliticsHub edition against isolated local fixtures.

Run from the repository root:
  python scripts/newsroom_ui_browser_audit.py --output artifacts/newsroom-ui

The existing temporary SQLite fixture serves application assets. Feed responses
and newsletter requests are intercepted in the browser; no production requests,
subscriptions, credentials or writes are used.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.browser_audit import fixture_server


def run(base: str, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    checks, errors = [], []
    now = datetime.now(timezone.utc)
    feed = [
        {
            'id': 880000 + index,
            'news_number': 880000 + index,
            'title': f'Newsroom fixture {index + 1}: India policy and public affairs update',
            'summary': 'A deterministic source-linked briefing for testing the story cards and navigation.',
            'category': ['india', 'politics', 'world'][index % 3],
            'source_name': ['Fixture News Desk', 'Fixture World Wire'][index % 2],
            'published_at': (now - timedelta(minutes=index + 1)).isoformat(),
            'url': 'https://example.com/original-report',
        }
        for index in range(48)
    ]
    newsletter = {'available': True, 'posts': 0}

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise AssertionError(message)

    def check(name, callback):
        start = time.monotonic()
        try:
            callback()
        except Exception as error:
            failure = {
                'check': name, 'error': str(error), 'browser_errors': errors,
                'page_state': page.evaluate("""() => ({
                    active: document.activeElement?.outerHTML.slice(0, 1000),
                    search: document.querySelector('#sp')?.outerHTML.slice(0, 1000),
                    searchVisibility: getComputedStyle(document.querySelector('#sp')).visibility,
                    inputVisibility: getComputedStyle(document.querySelector('#si')).visibility,
                    hasFocus: document.hasFocus(), hidden: document.hidden,
                    scrollY, bodyClass: document.body.className
                })""")
            }
            # Hosted runners do not retain the output directory after failure.
            # Capture state before screenshots finish CSS animations.
            print('FAIL ' + json.dumps(failure), flush=True)
            (output / 'failure.json').write_text(json.dumps(failure, indent=2))
            page.screenshot(path=str(output / 'failure.png'), animations='disabled')
            raise
        checks.append({'check': name, 'status': 'passed', 'seconds': round(time.monotonic() - start, 3)})
        print('PASS ' + name, flush=True)

    def intercept(route):
        url = urlsplit(route.request.url)
        if not route.request.url.startswith(base + '/'):
            route.abort()
        elif url.path == '/__newsroom_static_fixture':
            route.fulfill(content_type='text/html', body=(Path(__file__).resolve().parents[1] / 'public' / 'index.html').read_text())
        elif url.path in {'/api/news', '/news-data.json'}:
            route.fulfill(json=feed, headers={'X-News-Mode': 'live'})
        elif url.path in {'/api/hindi-feed', '/hindi-news.json', '/api/trending'}:
            route.fulfill(json=[])
        elif url.path == '/api/maharashtra':
            route.fulfill(json={'items': [], 'sources': []})
        elif url.path == '/api/news/version':
            route.fulfill(json={'version': 'newsroom-ui-fixture-v1'})
        elif url.path == '/api/newsletter':
            if route.request.method == 'POST':
                newsletter['posts'] += 1
                route.fulfill(json={'message': 'Fixture confirmation link sent.'})
            else:
                route.fulfill(json={'available': newsletter['available'], 'message': 'Fixture subscriptions unavailable.'})
        else:
            route.continue_()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=['--no-sandbox'])
        context = browser.new_context(viewport={'width': 1440, 'height': 1050}, service_workers='block')
        context.route('**/*', intercept)
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))

        def home():
            response = page.goto(base + '/', wait_until='networkidle')
            require(response.status == 200, 'Homepage did not load')
            page.wait_for_selector('.ph14-home')
            consent = page.locator('[data-consent-choice="essential"]')
            if consent.count() and consent.first.is_visible():
                consent.first.click()

        check('homepage loads the story UI without Reading Room statistics', home)
        require(page.locator('.ph-ui-dashboard, .ph-ui-stats, #ph-ui-overview-tab, #ph-ui-desks-tab').count() == 0, 'Reading Room still appears publicly')

        def edition():
            require(page.locator('#hd').evaluate("e=>getComputedStyle(e).position") == 'static', 'Header stays fixed while reading')
            require(page.locator('#hd .logo').bounding_box()['x'] < page.locator('#sbtn').bounding_box()['x'], 'Search moved before the brand')
            require(page.locator('#hd a[href="/saved.html"], #app a[href="/saved.html"]').count() == 0, 'Saved link escaped the menu')
            require(page.locator('#dl a[href="/saved.html"]').count() == 1, 'Saved stories missing from menu')
            require(not page.locator('#app .edition-feature,#app .edition-focus,#homeNl').count(), 'Homepage must only show news')
            page.goto(base + '/explainers.html#house')
            search = page.locator('#find-guide')
            search.fill('fiscal deficit')
            require(page.locator('.civics-grid a[href$="how-to-read-indias-fiscal-deficit.html"]').is_visible(),
                    'Explainer search missed fiscal deficit')
            search.fill('unmatched987654')
            require(page.locator('.civics-grid article:visible,.civics-feature:visible').count() == 0,
                    'Unmatched guides remain visible')
            search.fill('')
            page.locator('.civics-feature .btn').click()
            page.locator('.civics-reference a').first.wait_for()
            require(page.locator('.civics-article img').first.evaluate('img=>img.naturalWidth>0'), 'Explainer image missing')
            page.locator('.civics-contents a').nth(1).click()
            page.wait_for_url('**#part-2')
            home()
        check('news and explainers have separate working routes', edition)

        def related_stories():
            page.set_viewport_size({'width': 390, 'height': 844})
            page.route('**/api/image/880003', lambda route: route.fulfill(
                path=Path('public/assets/edition/court.jpg').resolve(), content_type='image/jpeg'))
            page.evaluate('''() => {
                const lead = S.items.find(item => item.id === '880000');
                lead.body = 'Reader fixture';
                Object.assign(S.items.find(item => item.id === '880003'),
                    {image:'/api/image/880003',image_credit:'Fixture author', image_license:'licensed'});
                location.hash = '/article/880000';
            }''')
            photos = page.locator('.edition-related .related-photo')
            page.wait_for_function("() => document.querySelector('.related-photo img')?.naturalWidth > 0")
            require(photos.count() == 1 and 'Fixture author' in photos.inner_text(), 'Lost image or credit')
            require(page.locator('#prog,#cr,.card,.edition-related [src*="/api/poster/"]').count() == 0, 'Legacy UI remains')
            page.eval_on_selector('.related-photo img', "img => img.src='/missing-related-photo.jpg'")
            photos.wait_for(state='detached')
            links = page.locator('.edition-related a.related-story[href]')
            require(links.count() == 3, 'Removing an image removed its article link')
            for width in (320, 390, 1440):
                page.set_viewport_size({'width': width, 'height': 900})
                require(links.evaluate_all('''nodes => nodes.every(node =>
                    node.offsetHeight < node.firstElementChild.offsetHeight + 36 &&
                    getComputedStyle(node).minHeight !== '340px')'''), 'Text-only story retained an empty media slot')
                require(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Article overflow')
            page.unroute('**/api/image/880003')
            home()
        check('related story photos keep credits and collapse without removing links', related_stories)

        def delivery_paths():
            for path in ('/india/', '/__newsroom_static_fixture'):
                response = page.goto(base + path, wait_until='networkidle')
                require(response.status == 200, path + ' did not load')
                page.wait_for_selector('.ph14-home')
                require(page.evaluate("typeof window.PHNewsroomUI?.bind === 'function'"), path + ' omits the newsroom controller')
                require(page.evaluate("Array.from(document.styleSheets).some(sheet => sheet.href && new URL(sheet.href).pathname === '/assets/newsroom-ui.css')"), path + ' omits newsroom styles')
                if path == '/india/':
                    require(page.locator('.ph14-cats a[aria-current="page"]').inner_text() == 'India', 'Server category route lost the active news desk')
                    require(page.locator('.ph14-kicker').inner_text().lower() == 'india', 'Server category route mixed the lead story desk')
                else:
                    require(page.evaluate("Array.from(document.styleSheets).some(sheet => sheet.href && new URL(sheet.href).pathname === '/assets/home-critical.css')"), 'Static homepage fixture did not load its bundled stylesheet')
            home()
        check('server-rendered categories and the static homepage both load the newsroom assets', delivery_paths)

        def stalled_news_navigation():
            isolated = browser.new_context(viewport={'width': 1440, 'height': 1050}, service_workers='block')
            blocked = []
            held = []
            def route_request(route):
                path = urlsplit(route.request.url).path
                if route.request.is_navigation_request() and path in ('/latest/', '/india/', '/world/'):
                    blocked.append(path)
                    route.fulfill(status=502, body='Fixture gateway error')
                elif path == '/api/news':
                    held.append(route)
                else:
                    intercept(route)
            isolated.route('**/*', route_request)
            isolated.add_init_script("localStorage.setItem('ph-consent-v1','essential')")
            try:
                reader = isolated.new_page()
                reader.goto(base + '/__newsroom_static_fixture', wait_until='domcontentloaded')
                reader.locator('.ph14-lead').wait_for(timeout=4000)
                require(bool(held), 'Live feed was not held by the outage fixture')
                for key, label in (('latest', 'Latest'), ('india', 'India'), ('world', 'World')):
                    reader.locator(f'nav.main a[data-k="{key}"]').click()
                    require(urlsplit(reader.url).path == f'/{key}/', 'Desk URL did not change')
                    require(reader.locator('nav.main a[aria-current="page"]').inner_text() == label,
                            'Desk selection was not announced')
                    require(reader.locator('.ph14-lead').is_visible(), 'Desk lost its visible stories')
                reader.go_back()
                require(urlsplit(reader.url).path == '/india/', 'Back button lost the prior desk')
                require(reader.locator('nav.main a[aria-current="page"]').inner_text() == 'India',
                        'Back button did not restore the active desk')
                require(not blocked, 'In-page navigation requested a new gateway page')
            finally:
                for route in held:
                    route.abort()
                isolated.close()

        check('Latest and desks work while the live API stalls and document requests would fail',
              stalled_news_navigation)

        def empty_snapshot_replaces_saved_headlines():
            def feed_response(route):
                path = urlsplit(route.request.url).path
                if path in ('/api/news', '/api/hindi-feed'):
                    route.fulfill(status=502, body='Fixture upstream outage')
                elif path in ('/news-data.json', '/hindi-news.json'):
                    route.fulfill(json=[])
                else:
                    intercept(route)

            for cached in (False, True):
                isolated = browser.new_context(viewport={'width': 390, 'height': 844}, service_workers='block')
                isolated.route('**/*', feed_response)
                if cached:
                    isolated.add_init_script(
                        """localStorage.setItem('ph-consent-v1','preferences');
                        localStorage.setItem('ph-news-cache-v6', JSON.stringify({items:[{
                          id:700,category:'india',title:'Withdrawn fixture headline',source:'Fixture'
                        }]}));"""
                    )
                else:
                    isolated.add_init_script("localStorage.setItem('ph-consent-v1','essential')")
                try:
                    reader = isolated.new_page()
                    reader.goto(base + '/__newsroom_static_fixture', wait_until='domcontentloaded')
                    reader.get_by_role('heading', name='No reports in this desk yet').wait_for()
                    require(not reader.locator('#news-home-title').count(), 'Old static headlines remained visible')
                    require('Withdrawn fixture headline' not in reader.locator('#app').inner_text(),
                            'A cached headline survived the validated empty feed')
                    if cached:
                        require(reader.evaluate("JSON.parse(localStorage.getItem('ph-news-cache')).items.length") == 0,
                                'The validated empty list was not saved')
                finally:
                    isolated.close()

        check('valid empty snapshots replace old static headlines and optional cache',
              empty_snapshot_replaces_saved_headlines)



        def density():
            compact = page.locator('[data-news-density="compact"]')
            compact.click()
            require(compact.get_attribute('aria-pressed') == 'true', 'Compact control state did not update')
            require(page.locator('.ph14-feed').get_attribute('data-density') == 'compact', 'Feed density did not update')
            page.evaluate('render(true)')
            require(page.locator('[data-news-density="compact"]').get_attribute('aria-pressed') == 'true', 'A feed refresh lost density preference')
            require(page.locator('.ph14-feed').get_attribute('data-density') == 'compact', 'A feed refresh reset compact rows')
            page.locator('[data-news-density="comfortable"]').click()
            require(page.locator('.ph14-feed').get_attribute('data-density') == 'comfortable', 'Comfortable density did not restore')
        check('density controls update the feed and survive a background rerender', density)

        def load_more():
            # Home intentionally includes only English India and World stories;
            # Politics-only fixtures are excluded, unlike the old mixed feed.
            visible = [row for row in feed if row['category'] in {'india', 'world'}]
            expected_rows = len(visible) - 4  # lead plus three brief cards
            before = page.locator('.ph14-row').count()
            require(before == min(expected_rows, 20), 'Initial home pagination count is incorrect')
            require(page.locator('.ph14-more').count() == 1, 'Fixture should expose the load-more control')
            while page.locator('.ph14-more').count():
                more = page.locator('.ph14-more')
                more.focus()
                page.keyboard.press('Enter')
                next_count = min(before + 20, expected_rows)
                require(page.locator('.ph14-row').count() == next_count,
                        'Load more did not append the next page')
                require(page.locator('.ph14-row').nth(before).evaluate(
                    '(node) => node === document.activeElement'),
                    'Loading rows lost keyboard continuation')
                before = next_count
            require(page.locator('.ph14-row').count() == expected_rows,
                    'Final page dropped reports or included non-Home categories')
        check('loading more reports appends every row and continues keyboard focus', load_more)

        def search():
            # Delay visibility deterministically: the old 50 ms focus timer
            # could run while a newly opened dialog was still hidden.
            transition = page.add_style_tag(content='#sp {transition: opacity .3s, visibility .2s step-end}')
            try:
                page.keyboard.press('Control+k')
                page.wait_for_selector('#sp.open')
                page.wait_for_function("() => document.querySelector('#si') === document.activeElement")
                page.keyboard.press('Escape')
                page.wait_for_selector('#sp.open', state='hidden')
                trigger = page.locator('[data-news-search]')
                require(trigger.count() > 0, 'Homepage search trigger missing')
                trigger.first.click()
                page.wait_for_selector('#sp.open')
                page.wait_for_function("() => document.querySelector('#si') === document.activeElement")
                page.keyboard.press('Escape')
                page.wait_for_selector('#sp.open', state='hidden')
                # Closing before the delayed focus must preserve its opener.
                page.evaluate("document.querySelector('#sbtn').focus(); openS(); closeS()")
                page.wait_for_timeout(300)
                require(page.locator('#sbtn').evaluate('(node) => node === document.activeElement'), 'A closed dialog stole focus')
            finally:
                transition.evaluate('(node) => node.remove()')
        check('Ctrl+K and the homepage search control open the existing search dialog', search)

        def newsletter_form():
            page.goto(base + '/newsletter.html')
            form = page.locator('#newsletterForm')
            form.locator('input[type="email"]').fill('fixture@example.com')
            form.locator('#newsletterPrivacy').check()
            form.locator('#newsletterAdult').check()
            form.locator('button[type="submit"]').click()
            page.wait_for_function("() => document.querySelector('#newsletterMessage').textContent.includes('Fixture confirmation')")
            require(newsletter['posts'] == 1, 'Expected one intercepted subscription request')
            require(form.locator('input[type="email"]').input_value() == '', 'Successful subscription did not reset the form')
            newsletter['available'] = False
            page.reload()
            page.wait_for_function("() => document.querySelector('#newsletterForm button[type=submit]').disabled")
            require('unavailable' in page.locator('#newsletterMessage').inner_text().lower(), 'Unavailable newsletter state lacks a visible explanation')
            home()
        check('newsletter keeps confirmation feedback and its unavailable state', newsletter_form)

        def responsive():
            for width in (320, 390, 768, 1000, 1440):
                page.set_viewport_size({'width': width, 'height': 1050})
                require(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Homepage overflows at {width}px')
                require(page.locator('.ph-ui-dashboard').count() == 0, 'Removed Reading Room appeared on responsive layout')
                if width == 1000:
                    require(page.locator('.ph14-side').evaluate('(node) => getComputedStyle(node).display') == 'block', 'Tablet lead sidebar retained the stacked mobile grid')
                if width in (390, 1440):
                    page.evaluate('scrollTo(0, 0)')
                    page.screenshot(path=str(output / f'newsroom-home-{width}.png'), animations='disabled')
            page.evaluate("document.documentElement.dataset.theme = 'dark'")
            page.evaluate('scrollTo(0, 0)')
            page.screenshot(path=str(output / 'newsroom-home-dark-1440.png'), animations='disabled')
            page.evaluate("document.documentElement.dataset.theme = 'light'")
        check('mobile, tablet and desktop layouts fit the viewport in both themes', responsive)

        def reduced_motion():
            reduced = browser.new_context(viewport={'width': 390, 'height': 844}, reduced_motion='reduce', service_workers='block')
            reduced.route('**/*', intercept)
            reader = reduced.new_page()
            reader.on('pageerror', lambda error: errors.append(str(error)))
            try:
                reader.goto(base + '/', wait_until='networkidle')
                reader.wait_for_selector('.ph14-home')
                require(reader.locator('.ph-ui-home').evaluate('(node) => !node.classList.contains("ph-ui-motion-ready")'), 'Reduced motion enabled scroll reveal')
                require(reader.locator('.ph-ui-reveal').evaluate_all('(nodes) => nodes.every(node => getComputedStyle(node).opacity === "1")'), 'Reduced-motion content is hidden')
                require(reader.locator('.ph-ui-dashboard').count() == 0, 'Removed Reading Room returned in reduced-motion mode')
            finally:
                reduced.close()
        check('reduced motion keeps all story content visible', reduced_motion)

        def reader_pages():
            home()
            links = "#hd .top nav a"
            read_links = "nodes => nodes.map(a => [a.pathname, a.textContent.trim()])"
            expected = page.locator(links).evaluate_all(read_links)
            require(len(expected) == 8, 'Edition navigation is incomplete')
            page.set_viewport_size({'width': 375, 'height': 812})
            page.evaluate("""() => {
                localStorage.setItem('ph-consent-v1', 'preferences');
                localStorage.setItem('ph-theme', 'dark');
            }""")
            for path in ('/archive/', '/topics/', '/briefing/', '/saved.html', '/maharashtra/',
                         '/guides/election-results.html', '/library/', '/exams/', '/about.html'):
                response = page.goto(base + path, wait_until='domcontentloaded')
                require(response.status == 200, f'{path} failed to load')
                page.evaluate('document.fonts.ready')
                require(page.locator(links).evaluate_all(read_links) == expected, f'{path} has a different masthead')
                require(page.locator('html').get_attribute('data-theme') == 'dark', f'{path} lost theme')
                require(page.locator('body > footer [data-open-consent]').count() == 1, f'{path} missing preferences')
                require(page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'{path} overflows')
                require(page.locator('#hd #sbtn').get_attribute('href') == '/#/search', f'{path} search missing')
                page.locator('#bg').click()
                require(page.locator('#section-menu a[href="/saved.html"]').is_visible(), f'{path} menu missing')
                page.keyboard.press('Escape')
                page.locator('#section-menu').wait_for(state='hidden')
                if path == '/maharashtra/':
                    page.locator('#mhEnglish').click()
                    require(page.locator('html').get_attribute('lang') == 'en', 'Language switch broken')
            page.evaluate("localStorage.removeItem('ph-theme')")
        check('reader pages share the edition navigation, footer and mobile theme', reader_pages)

        require(not errors, 'Browser errors: ' + '; '.join(errors))
        context.close()
        browser.close()
    (output / 'report.json').write_text(json.dumps({
        'base_url': base, 'checks': checks, 'browser_errors': errors,
        'scope': 'Isolated local fixture server, deterministic intercepted feeds and newsletter responses; no production requests or subscriptions.'
    }, indent=2))
    print(f'{len(checks)} browser checks passed; report: {output / "report.json"}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8012')
    parser.add_argument('--output', type=Path, default=Path('artifacts/newsroom-ui'))
    args = parser.parse_args()
    if urlsplit(args.base_url).hostname not in {'localhost', '127.0.0.1'}:
        raise SystemExit('Run browser fixtures only against a local development server.')
    with fixture_server(args.base_url):
        run(args.base_url.rstrip('/'), args.output)
