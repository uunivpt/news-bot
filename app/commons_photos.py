"""Conservative Wikimedia Commons file-photo enrichment for named news subjects.

No image generation, publisher scraping, guessed event photography or license bypass.
A Wikipedia article's pageimage is only an *illustrative file photo*, never a
photo of the event being reported. Refuse uncertain identity/license metadata.
"""
from __future__ import annotations

from bs4 import BeautifulSoup
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlencode, urlsplit, urlunsplit

from app.source_http import fetch_source, public_http_url

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "app/data/commons-photo-cache.json"
SNAPSHOT = ROOT / "public/news-data.json"

# Exact, distinctive named subjects, with a known encyclopedia identity.
# Never match a broad desk/location label such as "India", "news" or "Delhi".
TOPICS = (
    ("Supreme Court of India", "Supreme Court of India"),
    ("Supreme Court", "Supreme Court of India"),
    ("White House", "White House"),
    ("Narendra Modi", "Narendra Modi"),
    ("PM Modi", "Narendra Modi"),
    ("Rahul Gandhi", "Rahul Gandhi"),
    ("राहुल गांधी", "Rahul Gandhi"),
    ("Satej Patil", "Satej Patil"),
    ("सतेज पाटील", "Satej Patil"),
    ("Sonia Gandhi", "Sonia Gandhi"),
    ("Sharad Pawar", "Sharad Pawar"),
    ("शरद पवार", "Sharad Pawar"),
    ("Ajit Pawar", "Ajit Pawar"),
    ("अजित पवार", "Ajit Pawar"),
    ("Sunetra Pawar", "Sunetra Pawar"),
    ("सुनेत्रा पवार", "Sunetra Pawar"),
    ("Chandrakant Patil", "Chandrakant Patil"),
    ("चंद्रकांत पाटील", "Chandrakant Patil"),
    ("Rohit Pawar", "Rohit Pawar"),
    ("रोहित पवार", "Rohit Pawar"),
    ("Suresh Gopi", "Suresh Gopi"),
    ("Pinarayi Vijayan", "Pinarayi Vijayan"),
    ("Pinarayi", "Pinarayi Vijayan"),
    ("Akhilesh Yadav", "Akhilesh Yadav"),
    ("Red Fort", "Red Fort"),
    ("Delhi Metro", "Delhi Metro"),
    ("Donald Trump", "Donald Trump"),
    ("Elon Musk", "Elon Musk"),
    ("Vladimir Putin", "Vladimir Putin"),
    ("Volodymyr Zelenskyy", "Volodymyr Zelenskyy"),
    ("Pawan Kalyan", "Pawan Kalyan"),
    ("Uddhav Thackeray", "Uddhav Thackeray"),
    ("Amit Shah", "Amit Shah"),
    ("Rashtrapati Bhavan", "Rashtrapati Bhavan"),
    ("Parliament House, New Delhi", "Parliament House, New Delhi"),
    ("United Nations headquarters", "Headquarters of the United Nations"),
    ("Nvidia", "Nvidia"),
    ("Jensen Huang", "Jensen Huang"),
    ("Delhi air pollution", "Air pollution in Delhi"),
    ("Delhi AQI", "Air pollution in Delhi"),
    ("Air pollution in Delhi", "Air pollution in Delhi"),
    ("Delhi pollution", "Air pollution in Delhi"),
    ("Delhi smog", "Air pollution in Delhi"),
    ("अखिलेश यादव", "Akhilesh Yadav"),
    ("अमित शाह", "Amit Shah"),
    ("अमित शहा", "Amit Shah"),
    ("Arvind Kejriwal", "Arvind Kejriwal"),
    ("अरविंद केजरीवाल", "Arvind Kejriwal"),
    ("Benjamin Netanyahu", "Benjamin Netanyahu"),
    ("दिल्ली मेट्रो", "Delhi Metro"),
    ("Devendra Fadnavis", "Devendra Fadnavis"),
    ("देवेंद्र फडणवीस", "Devendra Fadnavis"),
    ("देवेन्द्र फडणवीस", "Devendra Fadnavis"),
    ("देवेंद्र फडणवीसांनी", "Devendra Fadnavis"),
    ("देवेंद्र फडणवीसांच्या", "Devendra Fadnavis"),
    ("देवेंद्र फडणवीसांना", "Devendra Fadnavis"),
    ("डोनाल्ड ट्रम्प", "Donald Trump"),
    ("डोनाल्ड ट्रंप", "Donald Trump"),
    ("President Trump", "Donald Trump"),
    ("Droupadi Murmu", "Droupadi Murmu"),
    ("द्रौपदी मुर्मू", "Droupadi Murmu"),
    ("Eknath Shinde", "Eknath Shinde"),
    ("एकनाथ शिंदे", "Eknath Shinde"),
    ("एलन मस्क", "Elon Musk"),
    ("इलॉन मस्क", "Elon Musk"),
    ("नरेंद्र मोदी", "Narendra Modi"),
    ("नरेन्द्र मोदी", "Narendra Modi"),
    ("पीएम मोदी", "Narendra Modi"),
    ("पंतप्रधान मोदी", "Narendra Modi"),
    ("प्रधानमंत्री मोदी", "Narendra Modi"),
    ("Nirmala Sitharaman", "Nirmala Sitharaman"),
    ("निर्मला सीतारमण", "Nirmala Sitharaman"),
    ("Nitish Kumar", "Nitish Kumar"),
    ("नीतीश कुमार", "Nitish Kumar"),
    ("Piyush Goyal", "Piyush Goyal"),
    ("Rajnath Singh", "Rajnath Singh"),
    ("राजनाथ सिंह", "Rajnath Singh"),
    ("राष्ट्रपति भवन", "Rashtrapati Bhavan"),
    ("लाल किला", "Red Fort"),
    ("S. Jaishankar", "S. Jaishankar"),
    ("सोनिया गांधी", "Sonia Gandhi"),
    ("सर्वोच्च न्यायालय", "Supreme Court of India"),
    ("सुप्रीम कोर्ट", "Supreme Court of India"),
    ("उद्धव ठाकरे", "Uddhav Thackeray"),
    ("व्लादिमीर पुतिन", "Vladimir Putin"),
    ("Yogi Adityanath", "Yogi Adityanath"),
    ("योगी आदित्यनाथ", "Yogi Adityanath"),
    ("Indian Railways", "Indian Railways"),
    ("भारतीय रेल्वे", "Indian Railways"),
    ("भारतीय रेलवे", "Indian Railways"),
    ("Bank of Maharashtra", "Bank of Maharashtra"),
    ("बँक ऑफ महाराष्ट्र", "Bank of Maharashtra"),
    ("बँक ऑफ महाराष्ट्रवर", "Bank of Maharashtra"),
    ("बँक ऑफ महाराष्ट्रातून", "Bank of Maharashtra"),
    ("बैंक ऑफ महाराष्ट्र", "Bank of Maharashtra"),
    ("Western Railway zone", "Western Railway zone"),
    ("Western Railway Mumbai", "Western Railway zone"),
    ("पश्चिम रेल्वे", "Western Railway zone"),
    ("Black Sea", "Black Sea"),
    ("काला सागर", "Black Sea"),
    ("Karnataka High Court", "Karnataka High Court"),
    ("Karnataka HC", "Karnataka High Court"),
    ("कर्नाटक हाईकोर्ट", "Karnataka High Court"),
    ("Sabarimala Temple", "Sabarimala Temple"),
    ("Sabarimala", "Sabarimala Temple"),
    ("सबरीमाला", "Sabarimala Temple"),
    ("Mumbai Metro", "Mumbai Metro"),
    ("मुंबई मेट्रो", "Mumbai Metro"),
    ("Virat Kohli", "Virat Kohli"),
    ("विराट कोहली", "Virat Kohli"),
    ("Gautam Gambhir", "Gautam Gambhir"),
    ("गौतम गंभीर", "Gautam Gambhir"),
    ("National Stock Exchange of India", "National Stock Exchange of India"),
    ("NSE India", "National Stock Exchange of India"),
    ("NSE hits", "National Stock Exchange of India"),
    ("Mallikarjun Kharge", "Mallikarjun Kharge"),
    ("मल्लिकार्जुन खड़गे", "Mallikarjun Kharge"),
    ("Coal mining in India", "Coal mining in India"),
    ("Asansol coal mine", "Coal mining in India"),
    ("West Bengal mine explosion", "Coal mining in India"),
    ("Chinakuri mine", "Coal mining in India"),
    ("आसनसोल हादसा", "Coal mining in India"),
    ("New Parliament House, New Delhi", "New Parliament House, New Delhi"),
    ("New Parliament building in Delhi", "New Parliament House, New Delhi"),
    ("Electronic voting in India", "Electronic voting in India"),
    ("VVPAT", "Electronic voting in India"),
    ("ईवीएम", "Electronic voting in India"),
    ("EVMs", "Electronic voting in India"),
    ("EVM", "Electronic voting in India"),
    ("मतदान यंत्र", "Electronic voting in India"),
    ("Mumbai local train", "Mumbai local train"),
    ("मुंबई लोकल", "Mumbai local train"),
    ("Bombay Stock Exchange", "Bombay Stock Exchange"),
    ("BSE Sensex", "Bombay Stock Exchange"),
    ("Brihanmumbai Municipal Corporation", "Brihanmumbai Municipal Corporation"),
    ("मुंबई महानगरपालिका", "Brihanmumbai Municipal Corporation"),
    ("मुंबई महापालिका", "Brihanmumbai Municipal Corporation"),
    ("Mumbai civic body", "Brihanmumbai Municipal Corporation"),
    ("Mumbai airport", "Mumbai airport"),
    ("मुंबई विमानतळ", "Mumbai airport"),
    ("West Bengal Legislative Assembly", "West Bengal Legislative Assembly"),
    ("Border Security Force", "Border Security Force"),
    ("BSF", "Border Security Force"),
    ("सीमा सुरक्षा बल", "Border Security Force"),
    ("Pune Municipal Corporation", "Pune Municipal Corporation"),
    ("पुणे महापालिका", "Pune Municipal Corporation"),
    ("पुणे मनपा", "Pune Municipal Corporation"),
    ("पुणे मनपातील", "Pune Municipal Corporation"),
    ("Reserve Bank of India", "Reserve Bank of India"),
    ("भारतीय रिजर्व बैंक", "Reserve Bank of India"),
    ("भारतीय रिझर्व्ह बँक", "Reserve Bank of India"),
    ("RBI", "Reserve Bank of India"),
    ("Lok Sabha", "Lok Sabha"),
    ("लोकसभा", "Lok Sabha"),
    ("Pune Metro", "Pune Metro"),
    ("पुणे मेट्रो", "Pune Metro"),
    ("Supreme Court of Pakistan", "Supreme Court of Pakistan"),
    ("Pakistan Supreme Court", "Supreme Court of Pakistan"),
    ("Nitin Gadkari", "Nitin Gadkari"),
    ("नितीन गडकरी", "Nitin Gadkari"),
    ("नितिन गडकरी", "Nitin Gadkari"),
    ("Manmohan Singh", "Manmohan Singh"),
    ("मनमोहन सिंह", "Manmohan Singh"),
    ("Vande Bharat Express", "Vande Bharat Express"),
    ("वंदे भारत", "Vande Bharat Express"),
    ("Vande Bharat", "Vande Bharat Express"),
    ("National Highways Authority of India", "National Highways Authority of India"),
    ("NHAI", "National Highways Authority of India"),
    ("Punjab and Haryana High Court", "Punjab and Haryana High Court"),
    ("Allahabad High Court", "Allahabad High Court"),
    ("इलाहाबाद हाईकोर्ट", "Allahabad High Court"),
    ("Palace of Westminster", "Palace of Westminster"),
    ("The Pentagon", "The Pentagon"),
)

GODL_INDIA = "https://data.gov.in/sites/default/files/Gazette_Notification_OGDL.pdf"
LICENSES = {
    "godl-india": ("godl-india", GODL_INDIA),
    "cc0": ("cc0", "https://creativecommons.org/publicdomain/zero/1.0/"),
    "public domain": ("pdm", "https://creativecommons.org/publicdomain/mark/1.0/"),
    "cc by 4.0": ("cc-by-4.0", "https://creativecommons.org/licenses/by/4.0/"),
    "cc by-sa 4.0": ("cc-by-sa-4.0", "https://creativecommons.org/licenses/by-sa/4.0/"),
    "cc by 3.0": ("cc-by-3.0", "https://creativecommons.org/licenses/by/3.0/"),
    "cc by-sa 3.0": ("cc-by-sa-3.0", "https://creativecommons.org/licenses/by-sa/3.0/"),
    "cc by 2.0": ("cc-by-2.0", "https://creativecommons.org/licenses/by/2.0/"),
    "cc by-sa 2.0": ("cc-by-sa-2.0", "https://creativecommons.org/licenses/by-sa/2.0/"),
}


# Match full names and unambiguous titles, including inflected Marathi forms.
# A surname alone (Pawar, Gandhi, Trump, etc.) is not a reliable identity.
_ALIASES = {
    "Bank of Maharashtra": ('बँक ऑफ महाराष्ट्राला', 'बँक ऑफ महाराष्ट्रावर', 'बँक ऑफ महाराष्ट्राच्या', 'बँक ऑफ महाराष्ट्रात', 'बँक ऑफ महाराष्ट्राची', 'बँक ऑफ महाराष्ट्राचे', 'बँक ऑफ महाराष्ट्रातून'),
    "Benjamin Netanyahu": ('Israeli PM Netanyahu', 'PM Netanyahu', 'बेंजामिन नेतन्याहू'),
    "Devendra Fadnavis": ('CM Fadnavis', 'Chief Minister Fadnavis', 'CM देवेंद्र फडणवीस', 'मुख्यमंत्री फडणवीस'),
    "Donald Trump": ('Trump administration', 'US President Trump', 'अमेरिकी राष्ट्रपति ट्रंप', 'राष्ट्राध्यक्ष ट्रम्प', 'ट्रंप प्रशासन'),
    "Election Commission of India": ('Election Commission of India', 'भारत निर्वाचन आयोग', 'भारतीय निवडणूक आयोग', 'भारतीय चुनाव आयोग'),
    "Gold bar": ('gold bullion', 'gold bars', 'gold bar', 'सोने की सिल्लियां', 'सोन्याची बिस्किटे'),
    "Karnataka High Court": ('High Court of Karnataka', 'कर्नाटक उच्च न्यायालय'),
    "Kerala High Court": ('Kerala High Court', 'Keralam High Court', 'Kerala HC', 'Keralam HC', 'High Court of Kerala', 'केरल हाईकोर्ट', 'केरल उच्च न्यायालय'),
    "Lok Sabha": ('लोकसभेत', 'लोकसभेच्या', 'लोकसभेतील', 'लोकसभेचे'),
    "Madras High Court": ('Madras High Court', 'Madras HC', 'High Court of Madras', 'मद्रास हाईकोर्ट', 'मद्रास उच्च न्यायालय'),
    "Mallikarjun Kharge": ('Congress president Kharge', 'Congress chief Kharge', 'मल्लिकार्जुन खरगे', 'कांग्रेस अध्यक्ष खरगे', 'काँग्रेस अध्यक्ष खरगे'),
    "Mumbai airport": ('मुंबई एयरपोर्ट', 'मुंबई विमानतळावर', 'Chhatrapati Shivaji Maharaj International Airport'),
    "Mumbai local train": ('मुंबई लोकलची', 'मुंबई लोकलमध्ये', 'मुंबई लोकल ट्रेन'),
    "Narendra Modi": ('PM Narendra Modi', 'India’s Prime Minister Modi', 'Indian PM Modi', 'Prime Minister Modi', 'Modi government', 'Modi govt', 'मोदी सरकार', 'मोदी सरकारने', 'पंतप्रधान नरेंद्र मोदी', 'पंतप्रधान मोदींनी', 'पंतप्रधान मोदींच्या', 'पंतप्रधान मोदींना', 'पंतप्रधान मोदींचे'),
    "National Highway 48 (India)": ('Mumbai-Bengaluru highway', 'Mumbai-Bengaluru NH 48'),
    "New Delhi railway station": ('New Delhi railway station', 'नई दिल्ली रेलवे स्टेशन', 'नवी दिल्ली रेल्वे स्थानक'),
    "Reserve Bank of India": ('भारतीय रिज़र्व बैंक', 'रिझर्व्ह बँक ऑफ इंडिया'),
    "S. Jaishankar": ('EAM Jaishankar', 'S Jaishankar', 'External Affairs Minister Jaishankar', 'एस जयशंकर', 'एस. जयशंकर', 'विदेश मंत्री जयशंकर'),
    "Supreme Court of India": ('भारत का सर्वोच्च न्यायालय', 'भारताचे सर्वोच्च न्यायालय', 'भारत के सुप्रीम कोर्ट', 'सर्वोच्च न्यायालयाने', 'सर्वोच्च न्यायालयात', 'सर्वोच्च न्यायालयाच्या', 'सुप्रीम कोर्टात', 'सुप्रीम कोर्टाने'),
    "Virat Kohli": ('विराट कोहलीच्या', 'विराट कोहलीने', 'विराट कोहलीला'),
    "Vladimir Putin": ('President Putin', 'Russian leader Putin', 'राष्ट्रपति पुतिन', 'रशियाचे राष्ट्राध्यक्ष पुतिन'),
    "Volodymyr Zelenskyy": ('Volodymyr Zelensky', 'President Zelensky', 'President Zelenskyy'),
}

# Attach case endings to the full name only. This avoids interpreting a
# surname alone or a longer, unrelated word as a match.
_MARATHI_NAMES = (
    "शरद पवार", "अजित पवार", "रोहित पवार", "सुनेत्रा पवार", "देवेंद्र फडणवीस",
    "मुख्यमंत्री फडणवीस", "अमित शाह", "अमित शहा", "उद्धव ठाकरे", "एकनाथ शिंदे",
    "नरेंद्र मोदी", "नितीन गडकरी", "राहुल गांधी", "सोनिया गांधी",
)
_ENDING = r"(?:कडून|कडे|नंतर|मुळे|बद्दल|सोबत|साठी|सह|शी|नी|ना|वर|च्या|चा|ची|चे|चं)(?:ही|च)?"


def _normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


# A single compiled lookup avoids scanning each headline once per alias.
# Python's \w does not include vowel signs or the virama in Devanagari.
_WORD = r"\w\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963"
_SUBJECTS = {_normalize(term): subject for term, subject in TOPICS}
_SUBJECTS.update({_normalize(alias): name for name, aliases in _ALIASES.items() for alias in aliases})
_INFLECTED = re.compile(
    rf"(?<![{_WORD}])(" + "|".join(re.escape(name) for name in _MARATHI_NAMES)
    + rf")ा?ं{_ENDING}(?![{_WORD}])"
)
_TERMS = re.compile(
    rf"(?<![{_WORD}])(?:"
    + "|".join(re.escape(name) for name in sorted(_SUBJECTS, key=len, reverse=True))
    + rf")(?![{_WORD}])"
)

# Only a named city skyline, never a generic state/country or a desk default.
_CITY_VIEWS = {'Nashik': ['नाशिक', 'नाशिकमध्ये'], 'Pune': ['पुणे', 'पुण्यात', 'पुण्यातील', 'पुण्याच्या', 'पुण्यातून', 'पुण्यातल्या'], 'Mumbai': ['मुंबई', 'मुंबईत', 'मुंबईतील', 'मुंबईच्या', 'मुंबईतून', 'मुंबईला', 'मुंबईतल्या', 'मुंबईतच'], 'Bengaluru': ['Bangalore', 'बेंगलुरु'], 'Hyderabad': ['हैदराबाद'], 'Visakhapatnam': ['Vizag'], 'Tehran': ['तेहरान']}
_CITY_PATTERNS = {city: re.compile(rf"(?<![{_WORD}])(?:" + "|".join(re.escape(_normalize(a)) for a in [city, *aliases]) + rf")(?![{_WORD}])")
                  for city, aliases in _CITY_VIEWS.items()}


_FOREIGN_COURT = re.compile(
    r"\b(?:us|usa|uk|pakistan|nepal|israel|bangladesh|american|united states|canada|australia)\b"
    r"|\bu\.s\.|अमेरिका|पाकिस्तान|नेपाल|बांग्लादेश|ब्रिटेन|कनाडा"
)


def topic_for(title, category=None):
    text = _normalize(str(title or ""))
    matched = {_SUBJECTS[m.group(1)] for m in _INFLECTED.finditer(text)}
    for match in _TERMS.finditer(text):
        subject = _SUBJECTS[match.group()]
        if subject == "Supreme Court of India" and match.group() != "supreme court of india":
            if str(category or "").lower() not in {"india", "maharashtra", "hindi", "politics"} or _FOREIGN_COURT.search(text):
                continue
        matched.add(subject)
        if len(matched) > 1:
            return None
    if not matched:
        matched = {city for city, pattern in _CITY_PATTERNS.items() if pattern.search(text)}
    return next(iter(matched)) if len(matched) == 1 else None


def valid_photo(photo):
    if not isinstance(photo, dict):
        return False
    url = str(photo.get("image_url") or "")
    try:
        parsed = urlsplit(url)
        page = urlsplit(str(photo.get("image_source_url") or ""))
        lic = urlsplit(str(photo.get("image_license_url") or ""))
        if parsed.scheme != "https" or parsed.hostname not in {"upload.wikimedia.org", "thumb.wikimedia.org"}:
            return False
        if not parsed.path.startswith("/wikipedia/commons/") or parsed.query or parsed.fragment:
            return False
        if not re.search(r"\.(?:jpe?g|png|webp)$", parsed.path, re.I):
            return False
        if re.search(r"(?:logo|favicon|avatar|icon|emblem|flag|coat.of.arms|placeholder|diagram)", parsed.path, re.I):
            return False
        if page.scheme != "https" or page.hostname != "commons.wikimedia.org" or not page.path.startswith("/wiki/File:"):
            return False
        if photo.get("image_license") == "godl-india":
            if lic.geturl() != GODL_INDIA:
                return False
        elif (lic.scheme, lic.hostname) != ("https", "creativecommons.org"):
            return False
    except ValueError:
        return False
    if photo.get("image_source") != "wikimedia-commons":
        return False
    allowed = {license for license, _ in LICENSES.values()}
    if str(photo.get("image_license") or "") not in allowed:
        return False
    if not str(photo.get("image_credit") or "").strip() or len(str(photo.get("image_credit"))) > 220:
        return False
    return public_http_url(url)


def _json_query(host, params, transport):
    endpoint = "https://" + host + "/w/api.php?" + urlencode({**params, "action": "query", "format": "json", "formatversion": "2"})
    response = transport(endpoint, headers={"User-Agent": "PoliticsHubMediaAttributionBot/1.0 (+https://politicshub.in/contact.html)"}, timeout=8, max_bytes=300_000)
    return json.loads(response.content)


def lookup_photo(subject, *, transport=fetch_source):
    """Resolve exactly one subject's encyclopedia page image and its license."""
    if subject not in {value for _, value in TOPICS}:
        return None
    first = _json_query("en.wikipedia.org", {"prop": "pageimages", "piprop": "name", "titles": subject}, transport)
    pages = first.get("query", {}).get("pages", [])
    if len(pages) != 1 or pages[0].get("missing") or not pages[0].get("pageimage"):
        return None
    filename = str(pages[0]["pageimage"])
    if not re.search(r"\.(?:jpe?g|png|webp)$", filename, re.I) or re.search(
        r"(?:logo|favicon|avatar|icon|emblem|flag|coat.of.arms|placeholder|diagram)", filename, re.I
    ):
        return None
    second = _json_query(
        "commons.wikimedia.org",
        {"prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": "1200", "titles": "File:" + filename},
        transport,
    )
    files = second.get("query", {}).get("pages", [])
    if len(files) != 1 or not files[0].get("imageinfo"):
        return None
    info = files[0]["imageinfo"][0]
    if int(info.get("width") or 0) < 800 or int(info.get("height") or 0) < 380:
        return None
    aspect = int(info["width"]) / int(info["height"])
    if not 0.5 <= aspect <= 3.5:
        return None
    fields = info.get("extmetadata") or {}
    license_name = BeautifulSoup(str((fields.get("LicenseShortName") or {}).get("value") or ""), "html.parser").get_text(" ", strip=True).lower()
    normalized = LICENSES.get(re.sub(r"\s+", " ", license_name))
    if not normalized:
        return None
    artist = BeautifulSoup(str((fields.get("Artist") or {}).get("value") or ""), "html.parser").get_text(" ", strip=True)
    if not artist or artist.casefold() in {"unknown", "anonymous"}:
        if normalized[0] not in {"cc0", "pdm"}:
            return None
        artist = "Wikimedia Commons public-domain archive"
    artist = " ".join(artist.split())[:220]
    source_image = str(info.get("thumburl") or info.get("url") or "")
    parts = urlsplit(source_image)
    if parts.scheme != "https" or parts.hostname not in {"upload.wikimedia.org", "thumb.wikimedia.org"}:
        return None
    # Wikimedia adds tracking parameters to imageinfo CDN URLs. Discard them.
    clean_image_url = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    result = {
        "image_url": clean_image_url,
        "image_source": "wikimedia-commons",
        "image_credit": artist,
        "image_license": normalized[0],
        "image_license_url": normalized[1],
        "image_source_url": info.get("descriptionurl") or "",
    }
    return result if valid_photo(result) else None


def _cache_is_recent(entry, now):
    try:
        checked = datetime.fromisoformat(entry["checked_at"])
        if checked.tzinfo is None:
            checked = checked.replace(tzinfo=timezone.utc)
        return now - checked.astimezone(timezone.utc) < timedelta(days=21)
    except (KeyError, TypeError, ValueError):
        return False


@lru_cache(maxsize=2)
def _photo_catalog(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    photos = {}
    for subject, entry in data.items():
        if isinstance(entry, dict):
            photo = entry.get("photo", entry)
            if valid_photo(photo):
                photos[subject] = {k: photo[k] for k in (
                    "image_url", "image_source", "image_license", "image_credit",
                    "image_source_url", "image_license_url"
                )}
    return photos


REVIEWED = CACHE.with_name("reviewed-photos.json")


def article_photo(row):
    """The deployed archive may have no feed snapshot. Match the full headline locally."""
    exact = snapshot_photo_for_url(row.get("url"))
    if exact:
        return exact
    subject = topic_for(row.get("title"), row.get("category"))
    if subject:
        return _photo_catalog(REVIEWED).get(subject) or _photo_catalog(CACHE).get(subject)
    return None


def enrich(rows, cache, *, lookup=lookup_photo, max_lookup=4, now=None):
    """Add media only to exact subject matches. Never replace approved story art."""
    now = now or datetime.now(timezone.utc)
    stored = dict(cache or {})
    output = []
    matched = 0
    queried = 0
    for raw in rows:
        row = dict(raw)
        subject = topic_for(row.get("title"), row.get("category"))
        # Preserve valid photos explicitly supplied by and licensed to the editor.
        if row.get("image_source") == "article-source" and row.get("image_url"):
            output.append(row)
            continue
        if row.get("image_source") == "wikimedia-commons":
            for key in ("image_url", "image_source", "image_credit", "image_license", "image_source_url", "image_license_url"):
                row.pop(key, None)
        if subject:
            reviewed = _photo_catalog(REVIEWED).get(subject)
            if reviewed:
                row.update(reviewed)
                matched += 1
                output.append(row)
                continue
            entry = stored.get(subject)
            if not isinstance(entry, dict) or not _cache_is_recent(entry, now):
                if queried < max_lookup:
                    queried += 1
                    try:
                        photo = lookup(subject)
                    except Exception:
                        # Connectivity errors are retried next run; do not poison cache.
                        photo = None
                    else:
                        entry = {"checked_at": now.isoformat(), "photo": photo if valid_photo(photo) else None}
                        stored[subject] = entry
            if isinstance(entry, dict) and _cache_is_recent(entry, now) and valid_photo(entry.get("photo")):
                row.update(entry["photo"])
                matched += 1
        output.append(row)
    return output, stored, matched, queried


@lru_cache(maxsize=1)
def snapshot_photo_index():
    """Read only locally deployed, preapproved Commons metadata by exact source URL."""
    try:
        rows = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(rows, list):
        return {}
    return {str(row["url"]): {k: row[k] for k in (
        "image_url", "image_source", "image_credit", "image_license", "image_source_url", "image_license_url"
    ) if k in row} for row in rows if isinstance(row, dict) and row.get("url") and valid_photo(row)}


def snapshot_photo_for_url(url):
    return snapshot_photo_index().get(str(url or ""))
