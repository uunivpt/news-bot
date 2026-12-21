"""Render crawlable explainer pages and their dedicated sitemap from one catalog."""
import argparse
import json
from html import escape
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
{image_meta}
<link rel="icon" href="/favicon.svg">
<link rel="stylesheet" href="/assets/site.css?v=edition4">
<link rel="stylesheet" href="/assets/polish.css?v=reader4">
<link rel="stylesheet" href="/assets/explainers.css?v=civics1">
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
    sections = "\n".join(f"<section><h2>{escape(title)}</h2><p>{escape(text)}</p></section>"
                         for title, text in guide["sections"])
    sources = "".join(f'<li><a href="{url}">{escape(label)}</a></li>'
                      for label, url in (SOURCES[key] for key in guide["sources"]))
    related = [row for row in catalog if row != guide and row["topic"] == guide["topic"]]
    if len(related) < 3:
        related += [row for row in catalog if row != guide and row not in related]
    related_links = "".join(f'<li><a href="{path(row)}">{escape(row["title"])}</a></li>' for row in related[:3])
    content = f"""<main class="civics civics-article">
<p class="civics-back"><a href="{INDEX}">← All explainers</a></p>
<article>
<header class="civics-heading"><p class="civics-topic">{escape(guide["topic"])}</p>
<h1>{escape(guide["title"])}</h1><p class="civics-intro">{escape(guide["intro"])}</p></header>
{figure(guide, wide=True)}
<div class="civics-body">{sections}
<section class="civics-reference"><h2>Official references</h2><ul>{sources}</ul></section>
<section><h2>Related explainers</h2><ul>{related_links}</ul></section>
</div></article></main>"""
    schema = {
        "@context": "https://schema.org", "@type": "Article",
        "headline": guide["title"], "description": guide["intro"],
        "image": ORIGIN + img_path(guide), "mainEntityOfPage": ORIGIN + path(guide),
        "author": {"@type": "Organization", "name": "PoliticsHub News Desk"},
        "publisher": {"@type": "Organization", "name": "PoliticsHub.in", "url": ORIGIN},
        "articleSection": guide["topic"], "inLanguage": "en",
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
                         f'<p>{escape(guide["intro"])}</p></article>')
        sections.append(f'<section id="topic-{i}"><h2>{escape(topic)}</h2><div class="civics-grid">{"".join(cards)}</div></section>')
    content = f"""<main class="civics civics-index">
<header class="civics-heading"><h1>Explainers</h1><p class="civics-intro">{description}</p></header>
<div class="civics-feature" id="house">{figure(lead, wide=True)}
<div><p class="civics-topic">{lead["topic"]}</p><h2><a href="{path(lead)}">{escape(lead["title"])}</a></h2>
<p>{escape(lead["intro"])}</p><a class="btn" href="{path(lead)}">Read explainer →</a></div></div>
<nav class="civics-topics" aria-label="Explainer topics">{jump}</nav>
{"".join(sections)}
<section><h2>More guides</h2><ul class="civics-more">
<li><a href="/guides/election-results.html">How to verify election results</a></li>
<li><a href="/guides/maharashtra-mlc.html">How Maharashtra Legislative Council elections work</a></li>
<li><a href="/guides/government-notifications.html">How to verify government notifications</a></li>
<li><a href="/guides/reading-breaking-news.html">How to read breaking news</a></li>
<li><a href="/guides/verify-political-claims.html">How to verify political claims</a></li>
</ul></section></main>"""
    return shell("Explainers on Indian politics, government and law", description, INDEX, content)


def documents():
    catalog = json.loads((ROOT / "content/explainers.json").read_text())
    output = {PUBLIC / INDEX.lstrip("/"): index(catalog)}
    for guide in catalog:
        url = path(guide)
        if not (PUBLIC / img_path(guide).lstrip("/")).is_file():
            raise ValueError(f"Missing photo for {url}")
        filename = PUBLIC / url.lstrip("/")
        if filename in output:
            raise ValueError(f"Duplicate explainer URL {url}")
        output[filename] = article(guide, catalog)
    entries = "\n".join(f"  <url><loc>{ORIGIN + url}</loc></url>" for url in [INDEX, *(path(guide) for guide in catalog)])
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
