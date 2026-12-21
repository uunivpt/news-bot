"""Render crawlable explainer pages and their dedicated sitemap from one catalog."""
import argparse
import json
import re
from html import escape
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
ORIGIN = "https://politicshub.in"
INDEX = "/explainers.html"
LICENSE = "https://data.gov.in/sites/default/files/Gazette_Notification_OGDL.pdf"
SOURCES = {
    "constitution": ("Constitution of India", "https://www.legislative.gov.in/constitution-of-india"),
    "lok": ("Lok Sabha · bills, debates and rules", "https://sansad.in/ls"),
    "rs": ("Rajya Sabha", "https://sansad.in/rs"),
    "gazette": ("Gazette of India", "https://egazette.gov.in/"),
    "acts": ("India Code · Acts and subordinate legislation", "https://indiacode.gov.in/"),
    "court": ("Supreme Court of India", "https://www.sci.gov.in/"),
    "budget": ("Union Budget documents", "https://www.indiabudget.gov.in/"),
    "eci": ("Election Commission of India", "https://www.eci.gov.in/"),
    "results": ("Election Commission results", "https://results.eci.gov.in/"),
    "municipal": ("Brihanmumbai Municipal Corporation", "https://portal.mcgm.gov.in/"),
    "cag": ("Comptroller and Auditor General of India", "https://cag.gov.in/"),
    "gst": ("GST Council · decisions and meeting records", "https://gstcouncil.gov.in/"),
    "sebi": ("Securities and Exchange Board of India", "https://www.sebi.gov.in/"),
    "procurement": ("Central Public Procurement Portal", "https://eprocure.gov.in/eprocure/app"),
    "expenditure": ("Department of Expenditure · rules and manuals", "https://doe.gov.in/"),
    "rbi": ("Reserve Bank of India", "https://www.rbi.org.in/"),
    "finance": ("Finance Commission of India", "https://fincomindia.nic.in/"),
    "lawcommission": ("Law Commission of India", "https://lawcommissionofindia.nic.in/"),
    "states": ("Inter-State Council Secretariat", "https://interstatecouncil.gov.in/"),
    "maharashtra": ("Government of Maharashtra", "https://www.maharashtra.gov.in/"),
    "sec": ("State Election Commission, Maharashtra", "https://mahasec.maharashtra.gov.in/"),
    "rti": ("Right to Information portal", "https://rti.gov.in/"),
    "cic": ("Central Information Commission", "https://cic.gov.in/"),
    "nalsa": ("National Legal Services Authority", "https://nalsa.gov.in/"),
    "census": ("Census of India", "https://censusindia.gov.in/"),
    "panchayat": ("Ministry of Panchayati Raj", "https://panchayat.gov.in/"),
    "upsc": ("Union Public Service Commission", "https://upsc.gov.in/"),
    "mmrda": ("Mumbai Metropolitan Region Development Authority", "https://mmrda.maharashtra.gov.in/"),
}
PHOTOS = {
    "house": ("Lok Sabha chamber, New Delhi", "Ministry of Parliamentary Affairs, Government of India",
              "View_of_Lok_Sabha_chamber_in_the_New_Parliament_building%2C_New_Delhi.jpg", "GODL-India", LICENSE),
    "vote": ("EVM and VVPAT", "Election Commission of India, Government of India",
             "EVM_VVPAT.jpg", "GODL-India", LICENSE),
    "court": ("Supreme Court of India, New Delhi", "Legaleagle86",
              "Supreme_Court_of_India_-_200705_%28cropped%29.jpg", "CC BY-SA 3.0", "https://creativecommons.org/licenses/by-sa/3.0/"),
    "city": ("Gateway of India, Mumbai", "A.Savin",
             "Mumbai_03-2016_30_Gateway_of_India.jpg", "Free Art License", "https://artlibre.org/licence/lal/en/"),

}


def path(guide):
    return f'/explainers/{guide["slug"]}.html'


def img_path(guide):
    return f'/assets/edition/{guide["photo"]}.jpg'


def figure(guide, *, wide=False):
    label, credit, name, license_name, license_url = PHOTOS[guide["photo"]]
    origin = "https://commons.wikimedia.org/wiki/File:" + name
    return (
        f'<figure><img src="{img_path(guide)}" alt="{escape(label)}" '
        f'loading="{"eager" if wide else "lazy"}" decoding="async">'
        f'<figcaption><a href="{origin}">{escape(label)}</a> · {escape(credit)} · '
        f'<a href="{license_url}">{license_name}</a> · Resized for web</figcaption></figure>'
    )


def shell(title, description, url, content, *, image="", schema=None):
    lab_css = '<link rel="stylesheet" href="/assets/vote-lab.css?v=1">' if 'id="vote-lab"' in content else ''
    canonical = ORIGIN + url
    description = escape(description)
    image_meta = f'<meta property="og:image" content="{ORIGIN + image}">' if image else ""
    json_ld = (
        '<script type="application/ld+json">' + json.dumps(schema, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
        if schema else ""
    )
    return f"""<!doctype html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} | PoliticsHub.in</title>
<meta name="description" content="{description}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{canonical}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:type" content="{'article' if image else 'website'}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{canonical}">
{image_meta}{lab_css}
<link rel="icon" href="/favicon.svg">
<link rel="stylesheet" href="/assets/site.css?v=edition4">
<link rel="stylesheet" href="/assets/polish.css?v=reader4">
<link rel="stylesheet" href="/assets/explainers.css?v=library2">
<script src="/assets/ui.js?v=civics1" defer></script>
{json_ld}
</head>
<body>
<header id="hd"><div class="top"><a class="logo" href="/"><img src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span></a>
<nav class="ui-section-links" aria-label="Sections"><a href="/">Home</a><a href="/archive/">Latest</a><a href="/india/">India</a><a href="/politics/">Politics</a><a href="/world/">World</a><a href="{INDEX}" aria-current="location">Explainers</a><a href="/maharashtra/">मराठी</a><a href="/hindi/">हिंदी</a></nav>
</div></header>
{content}
<footer><div class="wrap"><p><a href="{INDEX}">All explainers</a> · <a href="/editorial-policy.html">Editorial policy</a> · <a href="/corrections.html">Corrections</a></p></div></footer>
</body>
</html>
"""


def article(guide, catalog):
    contents = []
    sections = []
    for number, (title, text) in enumerate(guide["sections"], 1):
        contents.append(f'<li><a href="#part-{number}">{escape(title)}</a></li>')
        paragraphs = "".join(f"<p>{escape(p)}</p>" for p in text.split("\n\n"))
        sections.append(f'<section id="part-{number}"><h2>{escape(title)}</h2>{paragraphs}</section>')
    words = word_count(guide)
    sources = "".join(f'<li><a href="{url}">{escape(label)}</a></li>'
                      for label, url in (SOURCES[key] for key in guide["sources"]))
    start = catalog.index(guide) + 1
    neighbours = catalog[start:] + catalog[:start - 1]
    related = [row for row in neighbours if row["topic"] == guide["topic"]]
    if len(related) < 3:
        related += sorted((row for row in neighbours if row not in related),
                          key=lambda row: -len(set(row["sources"]) & set(guide["sources"])))
    related_links = "".join(f'<li><a href="{path(row)}">{escape(row["title"])}</a></li>' for row in related[:3])
    content = f"""<main class="civics civics-article">
<p class="civics-back"><a href="{INDEX}">← All explainers</a></p>
<article>
<header class="civics-heading"><p class="civics-topic">{escape(guide["topic"])} · {ceil(words / 200)} min read</p>
<h1>{escape(guide["title"])}</h1><p class="civics-intro">{escape(guide["intro"])}</p></header>
{figure(guide, wide=True)}
<link rel="stylesheet" href="/assets/challenge.css">
<aside id="challenge" data-next="{path(neighbours[0])}#challenge" hidden>
<strong class="civics-topic">Civic challenge · {start} / {len(catalog)}</strong>
<div tabindex="-1"></div>
</aside>
<script src="/assets/challenge.js" defer></script>
<div class="civics-body">
<nav class="civics-contents" aria-label="On this page"><strong>In this explainer</strong><ol>{"".join(contents)}</ol></nav>
{(ROOT / "scripts/vote_lab.html").read_text() if guide["slug"] == "how-a-bill-becomes-law" else ""}{chr(10).join(sections)}
<section class="civics-reference"><h2>Official references</h2><ul>{sources}</ul></section>
<section><h2>Related explainers</h2><ul>{related_links}</ul></section>
</div></article></main>"""
    schema = {
        "@context": "https://schema.org", "@type": "Article",
        "headline": guide["title"], "description": guide["intro"],
        "image": ORIGIN + img_path(guide), "mainEntityOfPage": ORIGIN + path(guide),
        "author": {"@type": "Organization", "name": "PoliticsHub News Desk"},
        "publisher": {"@type": "Organization", "name": "PoliticsHub.in", "url": ORIGIN},
        "wordCount": words, "url": ORIGIN + path(guide), "articleSection": guide["topic"], "inLanguage": "en",
    }
    return shell(guide["title"], guide["intro"], path(guide), content, image=img_path(guide), schema=schema)


def index(catalog):
    description = "Source-linked answers about Indian government, Parliament, laws, elections, courts and local bodies."
    topics = list(dict.fromkeys(guide["topic"] for guide in catalog))
    jump = "".join(f'<a href="#topic-{i}">{escape(topic)}</a>' for i, topic in enumerate(topics))
    lead = catalog[0]
    sections = []
    for i, topic in enumerate(topics):
        cards = []
        for guide in catalog:
            if guide is lead or guide["topic"] != topic:
                continue
            anchor = f' id="{guide["anchor"]}"' if guide.get("anchor") else ""
            cards.append(f'<article{anchor}>{figure(guide) if guide.get("anchor") else ""}<h3><a href="{path(guide)}">{escape(guide["title"])}</a></h3>'
                         f'<p>{escape(guide["intro"])}</p><a href="{path(guide)}#challenge">Play challenge →</a></article>')
        sections.append(f'<section id="topic-{i}"><h2>{escape(topic)}</h2><div class="civics-grid">{"".join(cards)}</div></section>')
    content = f"""<main class="civics civics-index">
<header class="civics-heading"><h1>Explainers</h1><p class="civics-topic">{len(catalog)} guides · {len(topics)} subjects</p><p class="civics-intro">{description}</p></header>
<p><a class="btn" href="/fieldbook.html">The Civic Fieldbook · Try 100 experiments →</a></p>
<div class="civics-feature" id="house">{figure(lead, wide=True)}
<div><p class="civics-topic">{lead["topic"]}</p><h2><a href="{path(lead)}">{escape(lead["title"])}</a></h2>
<p>{escape(lead["intro"])}</p><a class="btn" href="{path(lead)}">Read explainer →</a></div></div>
<p><a class="btn" href="{path(lead)}#vote-lab">Vote Lab · Can one abstention change the result? →</a></p>
<p><strong>{len(catalog)} civic challenges</strong> · Match the headline, restore a missing word and find the evidence. <a href="{path(lead)}#challenge">Start the series →</a></p>
<div class="civics-search" hidden><label for="find-guide">Find an explainer</label>
<input type="search" id="find-guide" placeholder="Search by title, topic or keyword" autocomplete="off">
<p role="status"></p></div>
<script src="/assets/explainers.js?v=1" defer></script>
<nav class="civics-topics" aria-label="Explainer topics">{jump}</nav>
{"".join(sections)}
<section><h2>More guides</h2><ul class="civics-more">
<li><a href="/guides/election-results.html">How to verify election results</a></li>
<li><a href="/guides/maharashtra-mlc.html">How Maharashtra Legislative Council elections work</a></li>
<li><a href="/guides/government-notifications.html">How to verify government notifications</a></li>
<li><a href="/guides/reading-breaking-news.html">How to read breaking news</a></li>
<li><a href="/guides/verify-political-claims.html">How to verify political claims</a></li>
</ul></section></main>"""
    listing = {
        "@context": "https://schema.org", "@type": "CollectionPage", "url": ORIGIN + INDEX,
        "name": "Explainers", "mainEntity": {"@type": "ItemList", "numberOfItems": len(catalog),
            "itemListElement": [{"@type": "ListItem", "position": i, "name": guide["title"],
                                 "url": ORIGIN + path(guide)} for i, guide in enumerate(catalog, 1)]},
    }
    return shell("Explainers on Indian politics, government and law", description, INDEX, content, schema=listing)


def word_count(guide):
    return sum(len(text.split()) for _, text in guide["sections"])


def read_guide(file, existing=None):
    header, *blocks = ("\n" + file.read_text(encoding="utf-8").strip()).split("\n## ")
    if existing:
        if header.strip():
            raise ValueError(f"Unexpected duplicate metadata in {file}")
        guide = dict(existing)
    else:
        title, metadata, intro = header.strip().splitlines()
        topic, photo, sources = metadata.split(" | ")
        guide = dict(title=title, topic=topic, photo=photo, sources=sources.split(),
                     intro=intro, slug=file.stem)
    sections = [[field.strip() for field in block.strip().split("\n", 1)] for block in blocks]
    if (not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", file.stem)
            or not guide["sources"] or not set(guide["sources"]) <= SOURCES.keys()
            or guide["photo"] not in PHOTOS or len(sections) < 4
            or any(len(pair) != 2 or not all(pair) for pair in sections)
            or len({pair[0].casefold() for pair in sections}) != len(sections)):
        raise ValueError(f"Invalid explainer in {file}")
    guide["sections"] = sections
    words = word_count(guide)
    if not 1200 <= words <= 1500 or words + len(guide["intro"].split()) > 1500:
        raise ValueError(f"{file} has {words} body words. Expected 1200–1500 including room for intro.")
    return guide


def load_catalog():
    content = ROOT / "content"
    original = json.loads((content / "explainers.json").read_text())
    folder = content / "explainers"
    guides = {g["slug"]: g for g in original}
    if len(guides) != len(original):
        raise ValueError("Duplicate legacy explainer")
    missing = set(guides) - {file.stem for file in folder.glob("*.txt")}
    if missing:
        raise ValueError(f"Missing long-form articles for {sorted(missing)}")
    for file in sorted(folder.glob("*.txt")):
        guides[file.stem] = read_guide(file, guides.get(file.stem))
    ordered = list(guides.values())
    titles = set()
    seen = {}
    for guide in ordered:
        title = guide["title"].casefold()
        if title in titles:
            raise ValueError(f"Repeated explainer title {title}")
        titles.add(title)
        for _, text in guide["sections"]:
            for paragraph in text.split("\n\n"):
                key = " ".join(paragraph.casefold().split())
                if len(key.split()) >= 30:
                    if key in seen:
                        raise ValueError(f"Repeated paragraph in {seen[key]} and {guide['slug']}")
                    seen[key] = guide["slug"]
    return ordered


def fieldbook():
    items = json.loads((ROOT / 'content/fieldbook.json').read_text())
    cards = "".join(
        f'<a data-id="{i}" href="#{i}"><small>{i:02} · {escape(topic)}</small>'
        f'<strong>{escape(title)}</strong><span>{escape(task)}</span></a>'
        for i, (topic, title, task) in enumerate(items, 1)
    )
    content = f"""<main id="fieldbook">
<link rel="stylesheet" href="/assets/fieldbook.css">
<small>POLITICSHUB / INTERACTIVE</small>
<h1>The Civic Fieldbook</h1>
<p>100 experiments in public life. Try a fictional scenario and watch the outcome change.
These simplified models use illustrative numbers and rules. Use fictional text only.</p>
<button>Surprise me ↗</button> <a href="#directory">Browse all 100 ↓</a>
<article tabindex="-1">Enable JavaScript to try the experiments.</article>
<section id="directory"><h2>Find an experiment</h2>
<input type="search" placeholder="Try water, ward or tax" aria-label="Search experiments">
<details open><summary>100 experiments</summary><div>{cards}</div></details></section>
<script src="/assets/fieldbook.js" defer></script></main>"""
    return shell("The Civic Fieldbook · 100 interactive experiments",
                 "Explore elections, budgets, public services and journalism with 100 hands-on civic models.",
                 "/fieldbook.html", content)


def documents():
    catalog = load_catalog()
    output = {PUBLIC / INDEX.lstrip("/"): index(catalog), PUBLIC / "fieldbook.html": fieldbook()}
    for guide in catalog:
        url = path(guide)
        if not (PUBLIC / img_path(guide).lstrip("/")).is_file():
            raise ValueError(f"Missing photo for {url}")
        filename = PUBLIC / url.lstrip("/")
        if filename in output:
            raise ValueError(f"Duplicate explainer URL {url}")
        output[filename] = article(guide, catalog)
    entries = "\n".join(f"  <url><loc>{ORIGIN + url}</loc></url>" for url in [INDEX, "/fieldbook.html", *(path(guide) for guide in catalog)])
    output[PUBLIC / "explainers-sitemap.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + entries + '\n</urlset>\n'
    )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    stale = []
    for file, content in documents().items():
        if args.check:
            if not file.is_file() or file.read_text() != content:
                stale.append(str(file.relative_to(ROOT)))
        else:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content)
    if stale:
        raise SystemExit("Regenerate explainers with python scripts/build_explainers.py: " + ", ".join(stale))


if __name__ == "__main__":
    main()
