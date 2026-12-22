# Production deployment marker: deterministic newsroom + public source attribution.
# Controlled production release: public quality, attribution and image-safety gates enabled.
from __future__ import annotations

import json, os, re, secrets, time, html, threading
from sqlite3 import Error as SQLiteError
from ipaddress import ip_address
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from flask import Flask, has_app_context, jsonify, request, session, g, send_from_directory, redirect, Response, render_template
from app.admin_roles import effective_role, permissions as role_permissions, required_permission, verifier_tag
from werkzeug.security import check_password_hash, generate_password_hash
from psycopg import Error as PostgresError
from app.article_fetcher import enrich_source_text
from app.database import NewsDatabase, DatabaseUnavailable, DatabaseBusy
from app.public_delivery import WindowLimiter, read_json_rows, remote_rows
from app.public_sessions import PublicSessionInterface
from app.briefing import DESKS as BRIEFING_DESKS, select_briefing, briefing_excerpt
from app.source_text import source_text as plain_source_text
from app.article_format import render_inline_markdown
from app.source_http import fetch_source, public_http_url
from app.admin_access import configured_users, verify_recovery_owner
from app.admin_backend import hosted_enabled
from app.admin_workspace import LIST_FIELDS as ADMIN_LIST_FIELDS, EDITORIAL_FIELDS, editorial_revision, project_rows as admin_project_rows, coverage as admin_coverage
from app.source_inventory import source_inventory
from app.newsroom_operations import source_triage, publication_operations
from app.newsroom_alerts import newsroom_alerts
from app.category_routing import normalize_category, is_political_headline
from app.seo_indexing import (
    CATEGORIES as CATEGORY_SLUGS,
    SITE_ORIGIN as CANONICAL_ORIGIN,
    STANDALONE_NEWS,
    canonical_path as article_path, clipping_url,
    eligible_articles,
    google_news_publication_date,
    google_news_sitemap_xml,
    is_indexable,
    is_report_eligible,
    selected_sitemap_xml,
    sitemap_index_xml,
    standalone_sitemap_url_xml,
    static_sitemap_xml,
)
from app.models import NewsItem
from app import public_archive
from app.news_numbers import news_number
from app.news_search import matching as matching_news, relevance as search_relevance
from app.factcheck import run_cross_source_check
from app.newsroom import process_news, story_score, is_breaking, dedupe_story_rows, quality_headline, is_telegram_image
from app.phase_system import AGENTS, phase_analytics, cluster_summary, train as train_agent
from app.reporting import operations_pdf
from app.advanced_ops import ensure_advanced_schema, live_dashboard, detailed_report, record_verification, audit_stage
from app.advanced_system import admin_snapshot, historical_analytics, event_timeline, ensure_schema as ensure_upgrade_schema
from app.newsletter import (
    GENERIC_SIGNUP, mail_configured, valid_email,
    request_optin, confirmation_link, send_mail, confirm_optin, send_welcome,
    send_owner_alert, verified_story, unsubscribe as unsubscribe_token,
    email_unsubscribe_link, ensure_tables as ensure_newsletter_tables, send_daily, iso,
)

app=Flask(__name__, static_folder="../public", static_url_path="", template_folder="../app/templates")
app.session_interface=PublicSessionInterface()
_secret=os.getenv("FLASK_SECRET_KEY") or os.getenv("ADMIN_TOKEN") or os.getenv("ADMIN_SETUP_KEY")
if not _secret:_secret=secrets.token_urlsafe(32)
app.secret_key=_secret
app.config["MAX_CONTENT_LENGTH"]=1*1024*1024
app.config.update(SESSION_COOKIE_NAME="__Host-politicshub_admin_session",SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SECURE=True,SESSION_COOKIE_SAMESITE="Strict",SESSION_COOKIE_PATH="/",SESSION_COOKIE_REFRESH_EACH_REQUEST=False)
_LOGIN_WINDOW_SECONDS=300; _LOGIN_MAX_FAILURES=8; _SETUP_MAX_FAILURES=5; _login_failures={}

@app.before_request
def maybe_proxy_private_phone_admin():
 # Public reads still use the GitHub feed. Only the protected Admin API is
 # forwarded when the HTTPS tunnel and shared signing secret are configured.
 if os.getenv("VERCEL")!="1" or hosted_enabled():
  return None
 from app.remote_admin_bridge import proxy_public_admin
 return proxy_public_admin()

_ADMIN_LOGIN_RATE=WindowLimiter(capacity=2048)


def recovery_session():
 return bool(session.get('admin_user') and session.get('admin_scope')=='recovery')


@app.before_request
def enforce_admin_session_scope():
 expiry=session.get('admin_expires_at')
 if expiry and time.time()>=expiry:session.clear()
 if hosted_enabled() and session.get('admin_user') and (recovery_session() or not session.get('admin_verifier_tag')) and request.path.startswith('/api/admin/') and request.path not in {'/api/admin/login','/api/admin/logout'}:
  session.clear()
  if request.path!='/api/admin/me':
   return jsonify({'error':'Sign in again for your full workspace permissions.','code':'reauthenticate'}),401
 if request.method not in {'GET','HEAD','OPTIONS'} and (request.path.startswith('/api/admin/') or request.path.startswith('/api/news/')):
  origin=request.headers.get('Origin')
  expected_origins={request.host_url.rstrip('/')}
  # TLS terminates at Vercel before the Python runtime's internal HTTP hop.
  if os.getenv('VERCEL')=='1':
   # Vercel's internal request host can differ from the public browser origin.
   # Only the two canonical PoliticsHub HTTPS origins are trusted here.
   expected_origins.update({'https://politicshub.in','https://www.politicshub.in','https://'+request.host})
  # The Termux origin accepts this value ONLY after HMAC verification in
  # its private before_request guard. The phone still requires CSRF tokens.
  if os.getenv('POLITICSHUB_LOCAL_ADMIN')=='1' and os.getenv('POLITICSHUB_ADMIN_BRIDGE_SECRET'):
   expected_origins.add('http://127.0.0.1:8765')
  if origin and origin.rstrip('/') not in expected_origins:
   return jsonify({'error':'Cross-origin admin requests are not allowed'}),403
 if recovery_session() and request.path.startswith('/api/') and request.path!='/api/admin/archive/search':
  if request.method not in {'GET','HEAD','OPTIONS'} and request.path not in {'/api/admin/logout','/api/admin/login'}:
   return jsonify({'error':'Recovery access is read-only. Restore the database and sign in again to make changes.','code':'recovery_read_only'}),403


def _signed_in(username, role, scope='owner', verifier=None):
 session.clear()
 session.update(admin_user=username,admin_role=role,admin_scope=scope,
  admin_expires_at=int(time.time())+(3600 if scope=='recovery' else 28800),
  csrf_token=secrets.token_urlsafe(32))
 if verifier:session['admin_verifier_tag']=verifier_tag(verifier)
 return jsonify({'ok':True,'username':username,'role':role,'scope':scope,
  'read_only':scope=='recovery','csrf_token':session['csrf_token'],
  'expires_at':session['admin_expires_at']})


@app.before_request
def validate_json_object():
 if request.method in {"POST","PUT","PATCH","DELETE"} and request.is_json:
  body=request.get_json(silent=True)
  if not isinstance(body,dict):
   return jsonify({"error":"Request body must be a JSON object"}),400


@app.errorhandler(DatabaseUnavailable)
@app.errorhandler(PostgresError)
def database_request_unavailable(error):
 # Includes query cancellation and an unavailable admin database. Never return
 # driver messages, hostnames or SQL to a public browser.
 return jsonify({"error":"News database temporarily unavailable. Please retry shortly."}),503,{"Retry-After":"30"}


def _ensure_admin_users(database):
 from app.schema_cache import schema_once
 import hashlib
 configured=users()
 identity=hashlib.sha256(json.dumps(configured,sort_keys=True).encode()).hexdigest()
 with schema_once(database,'admin-users:'+identity) as required:
  if not required:return
  database.conn.execute("CREATE TABLE IF NOT EXISTS admin_users (username TEXT PRIMARY KEY,password_hash TEXT NOT NULL,role TEXT NOT NULL DEFAULT 'owner',created_at TEXT NOT NULL)")
  from app.editorial_access import ensure_access_schema
  ensure_access_schema(database)
  if configured:
   row=database.conn.execute('SELECT COUNT(*) AS count FROM admin_users').fetchone()
   if int(row['count'])==0:
    ph='%s' if database._postgres else '?'
    for username,password_hash in configured.items():
     if not re.fullmatch(r'[A-Za-z0-9._-]{3,40}',str(username)):continue
     if not isinstance(password_hash,str) or not password_hash.startswith(('scrypt:','pbkdf2:')) or password_hash.count('$')!=2 or not 60<=len(password_hash)<=1000:continue
     database.conn.execute(f'INSERT INTO admin_users (username,password_hash,role,created_at) VALUES ({ph},{ph},{ph},{ph}) ON CONFLICT(username) DO NOTHING',
      (username,password_hash,'owner',datetime.now(timezone.utc).isoformat()))
  if not database._postgres:database.conn.commit()

def _bootstrap_news_snapshot(database):
 try:
  if database.count() != 0:return 0
  path=Path(app.static_folder or "public") / "news-data.json"
  if not path.exists():return 0
  payload=json.loads(path.read_text(encoding="utf-8"))
  if not isinstance(payload,list):return 0
  imported=0
  for item in payload[:500]:
   if not isinstance(item,dict) or not item.get("title") or not item.get("url"):continue
   news=NewsItem(
    source_name=str(item.get("source_name") or "PoliticsHub"),
    source_type=str(item.get("source_type") or "snapshot"),
    title=str(item.get("title")),
    url=str(item.get("url")),
    published_at=item.get("published_at"),
    summary=str(item.get("summary") or ""),
    external_id=None,
    category=str(item.get("category") or "general"),
    image_url=item.get("image_url"),
    public_source=bool(item.get("public_source")),
   )
   if not database.insert(news):continue
   ph="%s" if database._postgres else "?"
   row=database.conn.execute("SELECT id FROM news_items WHERE url = "+ph+" ORDER BY id DESC LIMIT 1",(news.url,)).fetchone()
   if not row:continue
   item_id=int(row["id"] if database._postgres else row[0])
   database.update(item_id,
    status="published",
    bot_summary=str(item.get("bot_summary") or item.get("summary") or ""),
    bot_article=str(item.get("bot_article") or ""),
    published_at_site=item.get("published_at_site") or item.get("published_at"),
    fact_check_status="pending",
   )
   imported+=1
  return imported
 except Exception as exc:
  print(f"News snapshot bootstrap skipped: {exc}")
  return 0


PUBLIC_BACKEND_ORIGIN=os.getenv("PUBLIC_BACKEND_ORIGIN","").rstrip("/")
_PUBLIC_API_TIMEOUT=8
_PUBLIC_RATE=WindowLimiter()

def _public_rate_key():
 # Vercel overwrites its own forwarding header. Outside that runtime, do not
 # trust arbitrary client-supplied proxy headers.
 if os.getenv("VERCEL")=="1":
  forwarded=request.headers.get("X-Vercel-Forwarded-For","").split(",",1)[0].strip()
  try:return str(ip_address(forwarded))
  except ValueError:pass
 return (request.remote_addr or "unknown")[:128]

def _public_rate_allowed(limit=120,window=60):
 key=(_public_rate_key(),request.endpoint,limit,window)
 return _PUBLIC_RATE.allow(key,limit,window)

def _proxy_public(path):
 if not PUBLIC_BACKEND_ORIGIN:return None
 try:
  import requests
  query=request.query_string.decode("utf-8")
  url=PUBLIC_BACKEND_ORIGIN+path+(("?" + query) if query else "")
  response=requests.get(url,timeout=_PUBLIC_API_TIMEOUT,headers={"Accept":"application/json","X-PoliticsHub-Proxy":"1"})
  return app.response_class(response.content,status=response.status_code,content_type=response.headers.get("Content-Type","application/json"))
 except Exception as exc:
  print(f"Public backend proxy failed: {exc}")
  return None

# Static assets live outside the Python function bundle on Vercel.
# During a database outage, read the latest production-branch snapshot without
# requiring a new Vercel deployment for every feed refresh.
_snapshot_remote_cache={"until":0.0,"payload":[]}
_snapshot_refresh_lock=threading.Lock()
PUBLIC_FEED_URL="https://raw.githubusercontent.com/uunivpt/news-bot/main/public/news-data.json"

# GitHub Actions publishes a link-only Hindi feed hourly, separately from Neon.
PUBLIC_HINDI_FEED_URL="https://raw.githubusercontent.com/uunivpt/news-bot/main/public/hindi-news.json"
_hindi_feed_cache={"until":0.0,"payload":[]}
_hindi_refresh_lock=threading.Lock()

def _hindi_rows():
 now=time.monotonic()
 if now < _hindi_feed_cache["until"]:
  return _validated_hindi_rows(_hindi_feed_cache['payload'])
 path=Path(app.static_folder or "public") / "hindi-news.json"
 local=read_json_rows(path)
 payload=_hindi_feed_cache["payload"] or local
 if os.getenv("VERCEL")=="1":
  payload=remote_rows(_hindi_feed_cache,_hindi_refresh_lock,local,
   (PUBLIC_HINDI_FEED_URL,),ttl=300,max_bytes=1_500_000,allow_empty=True)
 rows=_validated_hindi_rows(payload)
 if os.getenv("VERCEL")!="1":_hindi_feed_cache.update(until=now+300,payload=rows)
 return [dict(row) for row in rows]

def _validated_hindi_rows(payload):
 from app.live_publication import source_withheld
 return [dict(row) for row in payload if isinstance(row,dict) and row.get('title') and
  str(row.get('category') or '').lower()=='hindi' and row.get('status','published')=='published'
  and row.get('public_source') and _safe_source_url(row.get('url')) and not source_withheld(row['url'])]


def _official_exam_payload():
 # Vercel serves public files from its CDN; package the same source data
 # with the Python archive so API reads do not depend on static-file tracing.
 paths=[Path(app.static_folder)/'exam-notices.json',public_archive.ARCHIVE_PATH.parent/'official-exams.json']
 for path in paths:
  try:
   payload=json.loads(path.read_text())
   if isinstance(payload,dict) and isinstance(payload.get('items'),list):return payload
  except (OSError,ValueError,TypeError):pass
 return None

def _official_exam_rows():
 payload=_official_exam_payload() or {}
 return [dict(r) for r in payload.get('items',[]) if r.get('status')=='published' and r.get('public_source') and r.get('source_type')=='official_exam']

def _public_language_desk(row):
 """Keep regional-language publisher headlines out of English news desks."""
 source=str(row.get("source_name") or row.get("source") or row.get("publisher") or "").lower()
 language=str(row.get("language") or row.get("lang") or row.get("inLanguage") or "").lower().strip()
 title=str(row.get("title") or row.get("headline") or "")
 if any(name in source for name in ("tv9 marathi","abp majha","abp माझा","lokmat","loksatta","saamana","सामना")) or language in {"mr","mr-in","marathi"}:
  return "maharashtra"
 if language in {"hi","hi-in","hindi"} or re.search(r"[\u0900-\u097f]",title):
  return "hindi"
 return None

def _matches_public_desk(row, category):
 # This affects listings only; article IDs, canonical URLs and archive stay intact.
 actual=normalize_category(row.get("category"),row.get("title") or "",row.get("summary") or "")
 local=_public_language_desk(row)
 if not category or category=="all":return not local and actual in {"india","world"}
 if category=="latest":return not local and actual in {"india","politics","world"}
 if category=="maharashtra":return local=="maharashtra" or actual=="maharashtra"
 if category=="hindi":return local=="hindi" or (not local and actual=="hindi")
 if category in {"india","world"}:return not local and actual==category
 return actual==category or (category=="politics" and actual=="india"
                            and not local and is_political_headline(row.get("title")))

def _snapshot_rows(category="all", search=None, *, local_only=False):
 path=Path(app.static_folder or "public") / "news-data.json"
 payload=read_json_rows(path)
 if not local_only and os.getenv("VERCEL")=="1":
  payload=remote_rows(_snapshot_remote_cache,_snapshot_refresh_lock,payload,
   (PUBLIC_FEED_URL,SITE_ORIGIN+"/news-data.json"),ttl=15,max_bytes=2_000_000)
 # Keep manually verified election reports independent of rotating news snapshots.
 # These time-stamped leads are NOT certified final election results.
 if not isinstance(payload,list):payload=[]
 curated_path=Path(app.static_folder or "public") / "maharashtra-mlc-2026-verified.json"
 try:
  curated=read_json_rows(curated_path)
  if isinstance(curated,list):
   present={str(x.get("id")) for x in payload if isinstance(x,dict)}
   payload=[x for x in curated if isinstance(x,dict) and x.get("title") and str(x.get("id")) not in present] + payload
 except (OSError,ValueError):
  pass
 from app.live_publication import read_feed
 live=[] if local_only else read_feed()
 if live:
  payload=[dict(row,editorial_featured=False,editorial_featured_at=None) for row in payload if isinstance(row,dict)]
 ids={str(r["id"]) for r in live}
 live_urls={r.get("url") for r in live if r.get("source_type")!="manual"}
 payload=live+[row for row in payload if isinstance(row,dict) and str(row.get("id")) not in ids and row.get("url") not in live_urls]
 rows=[dict(x) for x in payload if isinstance(x,dict) and x.get("title") and x.get("status","published")=="published"]
 for row in rows:
  row.setdefault("status","published")
  row["category"]=normalize_category(row.get("category"), row.get("title"), row.get("bot_summary") or row.get("summary") or "")
 if category and category!="all":rows=[x for x in rows if _matches_public_desk(x,category)]
 if search:
  rows=matching_news(rows,search)
 return rows

def _public_timestamp(row):
 for key in ("published_at_site","published_at_iso","published_at","created_at","collected_at"):
  raw=str(row.get(key) or "").strip()
  if not raw:continue
  normalized=re.sub(r"\s*[·•]\s*"," ",raw).strip()
  try:
   dt=datetime.fromisoformat(normalized.replace("Z","+00:00"))
   if not dt.tzinfo:dt=dt.replace(tzinfo=timezone.utc)
   return dt.timestamp()
  except ValueError:
   pass
  try:
   dt=parsedate_to_datetime(normalized)
   if dt.tzinfo is not None:return dt.timestamp()
  except (ValueError,TypeError,OverflowError):
   pass
  for fmt in ("%d %b %Y %H:%M","%d %b %Y"):
   try:
    return datetime.strptime(normalized,fmt).replace(tzinfo=ZoneInfo("Asia/Kolkata")).timestamp()
   except ValueError:
    pass
 return 0.0


def _rank_public(rows,threshold=0.82):
 items=[dict(r) for r in rows]
 for item in items:
  item["category"]=normalize_category(item.get("category"),item.get("title"),item.get("bot_summary") or item.get("summary") or "")
  item["news_score"]=story_score(item.get("title",""),item.get("bot_summary") or item.get("summary") or "",item.get("category") or "general",item.get("source_name") or "")
  item["is_breaking"]=is_breaking(item.get("title",""),item.get("bot_summary") or item.get("summary") or "",item["news_score"])
 items.sort(key=lambda item:(bool(item.get("editorial_featured")),str(item.get("editorial_featured_at") or ""),_public_timestamp(item),int(item.get("id") or 0)),reverse=True)
 return dedupe_story_rows(items,threshold=threshold,keep_sources=True)
def _public_rows_for_section(category="all",limit=200):
 if category=="hindi":return _rank_public(_hindi_rows())[:limit]
 # Reuse the hosted or fallback feed for both the desk and navigation counts.
 rows=getattr(g,"section_snapshot_rows",None) if has_app_context() else None
 if rows is not None:
  return _rank_public([row for row in rows if _matches_public_desk(row,category)])[:limit]
 if hosted_enabled():
  rows=_hosted_snapshot_rows()
  if has_app_context():g.section_snapshot_rows=rows
  return _rank_public([row for row in rows if _matches_public_desk(row,category)])[:limit]
 try:
  database=db()
  try:
   rows=[dict(x) for x in database.latest_public(max(limit*6,limit),"all" if category in ("india","entertainment","politics") else category)]
   rows=_rank_public(rows)
   return [x for x in rows if _matches_public_desk(x,category)][:limit]
  finally:database.close()
 except (RuntimeError, PostgresError, SQLiteError):
  rows=_snapshot_rows("all")
  if has_app_context():g.section_snapshot_rows=rows
  return _rank_public([row for row in rows if _matches_public_desk(row,category)])[:limit]

def _local_section_feed(category):
 # Direct navigations must stay independent of database, archive and upstream requests.
 from app.live_publication import source_withheld
 if category=="hindi":
  path=Path(app.static_folder) / "hindi-news.json"
  return _validated_hindi_rows(read_json_rows(path))
 return [row for row in _snapshot_rows(local_only=True)
         if str(row.get("id") or "").isascii() and str(row.get("id") or "").isdigit()
         and row.get("public_source") and _safe_source_url(row.get("url"))
         and not source_withheld(row.get("url"))]


def _section_html(category="all", *, local=False):
 desk="all" if category=="latest" else category
 if local:
  rows=_local_section_feed(desk)
  ranked=_rank_public([row for row in rows if _matches_public_desk(row,category)])
  navigation_rows=[row for row in rows if _matches_public_desk(row,"all")][:200]
  rows=sorted(ranked,key=_public_timestamp,reverse=True)[:40]
 else:
  # The historical server-rendered homepage and briefing keep their live feeds.
  if desk=="all":
   navigation_rows=_public_rows_for_section("all",200)
   rows=sorted(navigation_rows,key=_public_timestamp,reverse=True)[:40]
  else:
   rows=_public_rows_for_section(desk,40)
   navigation_rows=_public_rows_for_section("all",200)
 language="hi" if category=="hindi" else "en"
 label="Latest news" if category in {"all","latest"} else str(category).title()+" news"
 canonical=SITE_ORIGIN+"/" if category=="all" else SITE_ORIGIN+"/"+category+"/"
 cards=[]
 for row in rows:
  try:
   row=_publicize(row)
   title=html.escape(str(row.get("title") or "Untitled"))
   href=article_path(row)
   date=html.escape(str(row.get("published_at_site") or row.get("published_at") or ""))
   summary=html.escape(briefing_excerpt(row.get("summary")))
   source=html.escape(str(row.get("source_name") or "PoliticsHub"))
   image=str(row.get("image_url") or "").strip()
   media=""
   if image.startswith(("http://","https://","/")):
    media='<img data-news-photo src="'+html.escape(image,quote=True)+'" alt="" loading="lazy" decoding="async">'
    if row.get("image_credit"):
     photo_label="Archive photo" if row.get("image_source")=="wikimedia-commons" else "Source photo"
     credit=html.escape(str(row["image_credit"])+" · "+str(row.get("image_license") or ""))
     media='<figure>'+media+'<figcaption>'+photo_label+' · '+credit+'</figcaption></figure>'
   card_class="edition-story"
   cards.append('<a class="'+card_class+'" href="'+html.escape(href,quote=True)+'">'+media+'<span class="chip">'+html.escape(str(row.get("category") or category or "News"))+'</span><h3>'+title+'</h3><p>'+summary+'</p><span class="m">'+source+" · "+date+"</span></a>")
   original=_safe_source_url(row.get("url"))
   links = ""
   if original:
    links = '<a href="'+html.escape(original,quote=True)+'">Original source ↗</a>'
   related=row.get("related_reports",[])
   if related:
    entries="".join('<li><a href="'+html.escape(r["url"],quote=True)+'">'+html.escape(r["title"])+'</a> · '+html.escape(r["source_name"])+' · '+html.escape(r["published_at"])+'</li>' for r in related)
    links='<details><summary>'+str(len(related))+' reports</summary><ul>'+entries+'</ul></details>'
   cards[-1]='<div>'+cards[-1]+'<small>'+row["report_type"]+' · '+links+'</small></div>'
  except Exception:
   pass
 jump=[]
 for cat in ("maharashtra","india","politics","world","hindi"):
  # Maharashtra and Hindi are separate feeds. Do not falsely show zero from
  # the English snapshot when their independent source was not counted here.
  if cat=="maharashtra":count="—"
  elif cat=="hindi":count=str(len(ranked) if local else len(_hindi_rows())) if category=="hindi" else "—"
  else:count=str(sum(1 for r in navigation_rows if _matches_public_desk(r,cat)))
  jump.append('<a href="/'+cat+'/">'+cat.title()+'<small>'+count+'</small></a>')
 body='<section class="edition-index"><h1>'+html.escape(label)+'</h1><p><a href="/archive/">Browse the full archive</a></p><nav class="pills" aria-label="News desks">'+"".join(jump)+'</nav></section>'
 body+='<div class="sh"><h2>Latest stories</h2><span class="lbl">'+str(len(rows))+' stories</span></div><div class="edition-cards">'+"".join(cards)+'</div>'
 return '<!doctype html><html lang="'+language+'" data-theme="light"><head><meta charset="utf-8"><meta name="color-scheme" content="dark light"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+html.escape(label)+' — PoliticsHub.in</title><meta name="description" content="'+html.escape(label)+' from PoliticsHub.in."><link rel="canonical" href="'+canonical+'"><meta name="google-adsense-account" content="ca-pub-1752666987448533"><meta property="og:type" content="website"><meta property="og:title" content="'+html.escape(label)+' — PoliticsHub.in"><meta property="og:image" content="'+SITE_ORIGIN+'/api/og-home?v=20261022"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="'+html.escape(label)+' — PoliticsHub.in"><meta name="twitter:image" content="'+SITE_ORIGIN+'/api/og-home?v=20261022"><link rel="icon" href="/favicon.svg"><link rel="manifest" href="/manifest.webmanifest"><link rel="stylesheet" href="/assets/site.css?v=edition4"><link rel="stylesheet" href="/assets/editorial.css?v=edition4"><link rel="stylesheet" href="/assets/polish.css?v=reader4"><link rel="stylesheet" href="/assets/newsroom-ui.css?v=focus1"><script src="/assets/ui.js?v=civics1" defer></script></head><body><header id="hd"><div class="top"><button class="ib burger" id="bg" aria-label="Open menu">☰</button><a class="logo" href="/" aria-label="PoliticsHub.in — home"><img id="lg" src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span></a><nav class="main" id="nav" aria-label="Sections"><a href="/">Home</a><a href="/latest/">Latest</a><a href="/india/">India</a><a href="/politics/">Politics</a><a href="/world/">World</a><a href="/explainers.html">Explainers</a><a href="/maharashtra/">मराठी</a><a href="/hindi/">हिंदी</a></nav><div class="acts"><button class="ib" id="sbtn" aria-label="Search">⌕</button></div></div><div class="tick" id="tick" hidden><span class="tag">LIVE <i class="dot"></i></span><div class="tk" id="tk"></div><button class="ib" id="pz" aria-label="Pause ticker" aria-pressed="false">Ⅱ</button></div></header><div id="bd"></div><aside id="dr" aria-hidden="true"><button class="ib" id="dx" aria-label="Close menu">×</button><nav id="dl"></nav><div class="ft">PoliticsHub.in<br><span>What matters, clearly.</span></div></aside><section id="sp" aria-hidden="true"><div class="sb"><form id="sf"><input id="si" type="search" autocomplete="off" placeholder="Search the full archive" aria-label="Search the full archive"><button class="ib" id="sx" type="button" aria-label="Close search">×</button></form><p id="sc" class="lbl" style="margin:18px 6px"></p><div id="sres"></div></div></section><main class="wrap"><div id="app">'+body+'</div></main><footer><div class="wrap"><div><img src="/favicon.svg" alt="PoliticsHub.in"><div class="ser">What matters,<br>clearly.</div></div><div><h4>EXPLORE</h4><p><a href="/">Home</a></p><p><a href="/about.html">About</a></p><p><a href="/archive/">All News Archive</a></p><p><a href="/guides/maharashtra-mlc.html">Maharashtra Council explainer</a></p><p><a href="/search.html">Search</a></p></div><div><h4>INFORMATION</h4><p><a href="/privacy.html">Privacy</a></p><p><a href="/cookies.html">Cookies</a></p><p><a href="/terms.html">Terms</a></p><p><a href="/settings.html">Settings</a></p><p><a href="/contact.html">Contact</a></p><p><small>© <span id="yr"></span> PoliticsHub.in</small></p></div></div></footer><script src="/assets/site.js?v=desks1"></script><script src="/assets/newsroom-ui.js?v=edition4"></script><script src="/assets/editorial-home.js?v=desks1"></script></body></html>'


def _enhance_section_seo(document, category):
 """Provide structured data and useful metadata on server-rendered news pages."""
 if category == "all":
  document = document.replace("<title>Latest news — PoliticsHub.in</title>", "<title>PoliticsHub.in | Latest India, World &amp; Politics News</title>", 1)
 section = category if category != "all" else "India and world"
 description = (
  "PoliticsHub.in brings you India, world and politics news, source-linked "
  "updates, original references and explainers. Explore the latest headlines."
  if category == "all" else
  f"Read the latest {section.title()} news and public affairs coverage on PoliticsHub.in, "
  "with source-linked reports, publication details and editorial transparency."
 )
 document = re.sub(
  r'<meta name="description" content="[^"]*">',
  '<meta name="description" content="' + html.escape(description, quote=True) + '">',
  document, count=1,
 )
 canonical = SITE_ORIGIN + ("/" if category == "all" else "/" + category + "/")
 publisher = {"@type": "Organization", "@id": SITE_ORIGIN + "/#publisher",
              "name": "PoliticsHub.in", "url": SITE_ORIGIN + "/",
              "logo": {"@type": "ImageObject", "url": SITE_ORIGIN + "/favicon.svg"}}
 website = {"@type": "WebSite", "@id": SITE_ORIGIN + "/#website", "name": "PoliticsHub.in",
            "alternateName": ["PoliticsHub", "Politics Hub"],
            "url": SITE_ORIGIN + "/", "publisher": {"@id": publisher["@id"]}}
 page = {"@type": "CollectionPage", "name": ("Latest news" if category in {"all","latest"} else section.title() + " news"),
         "url": canonical, "description": description, "isPartOf": {"@id": website["@id"]}}
 schema = json.dumps({"@context": "https://schema.org", "@graph": [publisher, website, page]}, ensure_ascii=False).replace("<", "\\u003c")
 if category=='all':page['name']='PoliticsHub.in | Latest India, World & Politics News'
 injection = ('<meta property="og:description" content="' + html.escape(description, quote=True) + '">'
              '<meta name="twitter:description" content="' + html.escape(description, quote=True) + '">'
              '<script type="application/ld+json">' + schema + '</script>')
 return document.replace("</head>", injection + "</head>", 1)

_db_retry_after=0.0

def db():
 global _db_retry_after
 # Hosted Admin Room uses the existing deployment database. Legacy feed-only
 # deployments keep their original restriction until explicitly configured.
 if not hosted_enabled() and (os.getenv("VERCEL") == "1" or os.getenv("POLITICSHUB_GITHUB_FEED_ONLY") == "1"):
  raise DatabaseUnavailable("Public website is GitHub-feed-only; editable data is local to Termux")
 if time.monotonic() < _db_retry_after:
  raise DatabaseUnavailable("Database temporarily unavailable")
 try:
  # Public HTTP requests fail over quickly; background collectors keep their
  # longer retry budget. Queries also have a server-side execution deadline.
  database=NewsDatabase(connect_attempts=1,connect_timeout=3,statement_timeout=5000,
   use_pool=True,initialize_schema=os.getenv("VERCEL")!="1")
 except DatabaseBusy:
  raise
 except DatabaseUnavailable:
  _db_retry_after=time.monotonic()+30
  raise
 # Public reads must never seed old snapshots into a production database.
 if request.path.startswith("/api/admin/"):
  try:_ensure_admin_users(database)
  except Exception:
   database.close()
   raise
 return database


def _hosted_snapshot_rows():
 """Current source feed plus durable, approved hosted editorial overrides."""
 rows=_snapshot_rows('all')
 database=None
 try:
  database=db()
  from app.hosted_publication import overlay
  return overlay(database,rows)
 except (DatabaseUnavailable,PostgresError,SQLiteError):
  return rows
 finally:
  if database:database.close()

def admin_ok():
 if recovery_session():return False
 if session.get("admin_user"):
  if request.method in {"GET","HEAD"} and request.path.startswith("/api/news") and getattr(g,"admin_policy",None):return False
  return True
 token=os.getenv("ADMIN_TOKEN",""); supplied=request.headers.get("X-Admin-Token",""); return bool(token and supplied and secrets.compare_digest(supplied,token))

def resolve_admin_identity():
 if not hasattr(g,'admin_permissions'):
  username=session.get('admin_user')
  stored_role=session.get('admin_role','owner')
  if session.get('admin_verifier_tag'):
   database=db()
   try:
    ph='%s' if database._postgres else '?'
    row=database.conn.execute('SELECT role,password_hash FROM admin_users WHERE username='+ph,(username,)).fetchone()
    from app.editorial_access import policy_for
    g.admin_policy=policy_for(database,username)
   finally:database.close()
   if not row or row['role']=='disabled' or not secrets.compare_digest(verifier_tag(row['password_hash']),session['admin_verifier_tag']):
    session.clear();return jsonify({'error':'Your account or password changed. Please sign in again.'}),401
   stored_role=row['role']
  # Legacy signed sessions retain operating access until expiry, but cannot
  # hire or manage staff until a fresh database-authenticated login.
  g.admin_permissions=role_permissions(username,stored_role)
  if getattr(g,'admin_policy',None) and stored_role!='disabled':g.admin_permissions=g.admin_policy['permissions']
  if not session.get('admin_verifier_tag') and 'users.manage' in g.admin_permissions:g.admin_permissions.remove('users.manage')
  g.admin_role=effective_role(username,stored_role)
  session['admin_role']=g.admin_role
 return None

@app.before_request
def revalidate_staff_session():
 if request.path.startswith('/api/') and session.get('admin_verifier_tag') and not recovery_session() and request.path not in {'/api/admin/login','/api/admin/logout'}:
  return resolve_admin_identity()


def require_admin():
 if recovery_session():
  if request.path=='/api/admin/workspace':return None
  return jsonify({'error':'This section needs a live database owner session. Recovery access is read-only.','code':'recovery_read_only'}),403
 if not admin_ok():return jsonify({"error":"admin authentication required"}),401
 err=resolve_admin_identity()
 if err:return err
 permission=required_permission(request.path,request.method)
 if permission not in g.admin_permissions:return jsonify({'error':'Your role does not permit this action.','permission':permission}),403
 policy=getattr(g,'admin_policy',None)
 if policy:
  match=re.match(r'^/api/(?:news/|admin/(?:story/|studio/|editorial/story/))(\d+)(?:/|$)',request.path)
  if match:
   database=db()
   try:
    from app.editorial_access import allowed_story
    if not allowed_story(database,int(match[1]),policy,session.get('admin_user')):return jsonify({'error':'This story is outside your assigned access.'}),403
   finally:database.close()
 return None
def require_csrf():
 if not session.get("admin_user"):return None
 token=request.headers.get("X-CSRF-Token",""); expected=session.get("csrf_token",""); return None if token and expected and secrets.compare_digest(token,expected) else (jsonify({"error":"invalid CSRF token"}),403)

from app.admin_team import register_team_routes
register_team_routes(app,lambda:db(),require_admin,require_csrf)
from app.live_publication import register_phone_public
register_phone_public(app,lambda:db())
from app.editorial_routes import register_editorial_routes
register_editorial_routes(app,lambda:db(),require_admin,require_csrf,_public_rate_allowed)

@app.get('/api/admin/diagnostics')
@app.get('/api/admin/diagnostics.pdf')
def admin_diagnosis():
 err=require_admin()
 if err:return err
 if not _public_rate_allowed(4,60):return jsonify({'error':'Please wait before generating another diagnosis.'}),429
 try:days=None if request.args.get('days','all')=='all' else max(1,min(int(request.args['days']),90))
 except ValueError:return jsonify({'error':'Select all history or a period from 1 to 90 days.'}),400
 from app.diagnostics import diagnosis,diagnosis_pdf
 database=db()
 try:payload=diagnosis(database,days,session.get('admin_user') or 'API administrator')
 finally:database.close()
 if request.path.endswith('.pdf'):
  return Response(diagnosis_pdf(payload),mimetype='application/pdf',headers={
   'Content-Disposition':'attachment; filename="politicshub-diagnosis-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'.pdf"',
   'Cache-Control':'private, no-store','X-Report-Generated-At':payload['generated_at']})
 return jsonify(payload)

def _strip_promo_nav(value):
 r=str(value or "")
 r=re.sub(r"\b(?:socials|donate|advertising)\b(?:\s*[|•·/,-]\s*\b(?:socials|donate|advertising)\b)*"," ",r,flags=re.I)
 return re.sub(r"\s{2,}"," ",r).strip(" |•·/-")

from app.source_text import complete_excerpt, reader_headline, HONORIFIC

def _public_title(title,source_text=""):
 raw=re.sub(r"\s+"," ",str(title or "")).strip()
 raw=re.sub(r"^[^\w]+","",raw).strip()
 raw=re.sub(r"\s*[,;:]\s*[A-Za-z]{1,2}$","",raw).strip(" .,:;-")
 raw=reader_headline(raw, source_text)
 words=raw.split()
 # Repair the characteristic ingestion truncation where the first 1–3
 # lowercase letters of a headline survive but the rest of the first word is lost.
 first=words[0] if words else ""
 damaged=bool(first and len(first)<=3 and first.islower() and len(words)>=4)
 if damaged or len(words)>24 or len(raw)>180 or "..." in raw or "…" in raw:
  candidate=quality_headline(raw,source_text)
  if candidate and not (len(candidate.split())<=3 and candidate==raw):
   raw=candidate
 # Never cut a headline to an arbitrary word cap: it can lose the actor,
 # outcome or final qualifier and turn a correct title into a false fragment.
 return raw or quality_headline(title,source_text)

def _with_article_photo(row):
 from app.commons_photos import article_photo, valid_photo
 row=dict(row)
 # Projected API items can already carry a verified first-party image URL.
 # Keep that photograph and its credit when rendering a canonical article.
 if _projected_photo_path(row):
  return row
 if not _is_source_supplied_image(row) and not valid_photo(row):
  illustrative=article_photo(row)
  if illustrative:row.update(illustrative)
 return row


def _publicize(row):
 row=_with_article_photo(row)
 from app.monetization import is_monetizable
 ads_eligible=is_monetizable(dict(row))
 # Public news documents use a positive projection. Unknown fields from old
 # database schemas never become JSON/API fields, even for an admin request.
 public_fields={"phone_public_id","public_revision","editorial_featured","editorial_featured_at","id","title","url","source_name","source_type","summary","bot_summary","bot_article",
  "article","body","published_at","published_at_site","published_at_iso","category","status",
  "image_url","image_source","image_license","image_credit","image_source_url","image_license_url","public_source",
  "view_count","last_viewed_at","editorial_value","source_count","exam_region","exam_authority"}
 r={k:v for k,v in dict(row).items() if k in public_fields}
 if not admin_ok():
  # Public readers may see the originating source and its public article URL.
  # Internal moderation, hashes and processing fields stay private.
  for key in ("normalized_url","external_id","url_hash","title_hash","collected_at","fact_check_status","fact_check_notes","approved_at","ai_summary","ai_article","published_at_site"):
   r.pop(key,None)
  raw=dict(row).get("published_at_site") or dict(row).get("published_at")
  if raw:
   try:
    dt=datetime.fromisoformat(str(raw).replace("Z","+00:00")); dt=dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    r["published_at"]=dt.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y · %H:%M")
    r["published_at_iso"]=dt.astimezone(timezone.utc).isoformat().replace("+00:00","Z")
   except ValueError:pass
  source_text=_strip_promo_nav(dict(row).get("bot_article") or dict(row).get("bot_summary") or dict(row).get("summary") or "")
  # The Hindi feed already bounds and cleans publisher headline metadata.
  # An editorial word cap can remove its final fact or qualifier.
  source_headline=r.get("source_type")=="rss" and r.get("category")=="hindi"
  r["title"]=plain_source_text(r.get("title")) if r.get("source_type")=="manual" or source_headline else _public_title(r.get("title"),source_text)
  r["summary"]=plain_source_text(_strip_promo_nav(dict(row).get("bot_summary") or dict(row).get("summary") or ""))
  if HONORIFIC.search(r["summary"]):
   r["summary"]=complete_excerpt(row.get("summary")) or complete_excerpt(row.get("bot_article")) or r["title"]
   if HONORIFIC.search(source_text):source_text=r["summary"]
  r["bot_summary"]=r["summary"]
  article_text=plain_source_text(_strip_promo_nav(source_text),paragraphs=True)
  article_text=re.sub(r"(?:\n|\s)*Why it matters:\s*$","",article_text,flags=re.I).strip()
  r["article"]=article_text
  r["url"]=_safe_source_url(r.get("url"))
  # Publisher photos require verified rights. Curated Commons archival files
  # are labelled illustrative, not shown as news-event photographs.
  r["image_url"]=_public_image_path(r)
  r.pop("editorial_context",None)
  if "editorial_value" in r: r["editorial_value"]=bool(r.get("editorial_value"))
  if "source_count" in r: r["source_count"]=int(r.get("source_count") or 0)
 r["news_number"]=news_number(dict(row))
 r["report_type"]="Detailed report" if int(row.get("article_spaces") or 0)>=499 or len(str(row.get("bot_article") or row.get("article") or "").split())>=500 else "Short brief"
 reports=row.get("related_reports") or []
 if len({report["source_name"] for report in reports})>1:
  r["related_reports"]=[{key:report[key] for key in ("title","url","source_name","published_at")} for report in reports if _safe_source_url(report["url"])]
 r["ads_eligible"]=ads_eligible
 # Preserve only the boolean search-eligibility review signal, not private review notes.
 r["seo_reviewed"]=str(dict(row).get("fact_check_status") or "").lower()=="reviewed"
 r["category"]=normalize_category(r.get("category"), r.get("title"), r.get("summary") or r.get("bot_summary") or "")
 score=story_score(r.get("title",""),r.get("summary",""),r.get("category") or "general",r.get("source_name") or "")
 r["news_score"]=score; r["is_breaking"]=is_breaking(r.get("title",""),r.get("summary",""),score)
 return r


def _safe_source_url(value):
 try:
  parts=urlsplit(str(value or "").strip())
  return str(value).strip() if parts.scheme in {"http","https"} and parts.hostname and not parts.username and not parts.password else ""
 except ValueError:return ""


def _is_source_supplied_image(row):
 if not isinstance(row,dict):return False
 url=str(row.get("image_url") or "").strip()
 if not url.startswith(("http://","https://")):return False
 source=str(row.get("image_source") or "").strip().lower()
 license_key=str(row.get("image_license") or "").strip().lower().split(" ",1)[0]
 # Publisher feed thumbnails without verified reuse rights are not public
 # website media. Explicitly licensed/owned source photographs remain allowed.
 # These are the same rights categories accepted by the manual editor.
 credit=str(row.get("image_credit") or "").strip()
 if source!="article-source" or not public_http_url(url):return False
 # Public-domain/CC0 media may not have a named author. Contractually
 # licensed and rights-owned media must carry a verified source credit.
 if license_key in {"cc0","pdm"}:return True
 return license_key in {"rights-owned","licensed"} and bool(credit)


def _projected_photo_path(row):
 item_id=str(row.get("id") or "")
 if row.get("status","published")=="published" and re.fullmatch(r"[1-9][0-9]*",item_id):
  path=f"/api/image/{item_id}"
  if row.get("image_url")==path:return path
 return ""


def _public_image_path(row):
 from app.commons_photos import valid_photo
 if not isinstance(row,dict) or row.get("status","published")!="published":return ""
 try:item_id=int(row.get("id"))
 except (TypeError,ValueError,OverflowError):return ""
 if item_id<=0:return ""
 if valid_photo(row):return row["image_url"]
 if _is_source_supplied_image(row):return f"/api/image/{item_id}"
 return _projected_photo_path(row)


def _safe_public_image_origin(url):
 return public_http_url(url)


@app.get("/api/x-card/<int:item_id>")
def x_post_quote_card(item_id):
 database=db()
 try:
  row=database.get_by_id(item_id,"published")
  if not row or row["source_type"]!="x":return Response(status=404)
  from app.x_quote_poster import render_x_quote_card
  image=render_x_quote_card(dict(row))
  return Response(image,mimetype="image/jpeg",headers={"Cache-Control":"public, max-age=3600"})
 finally:database.close()


@app.get("/api/poster/<int:item_id>")
def public_editorial_poster(item_id):
 database=db()
 try:
  row=database.get_by_id(int(item_id),"published")
  row=dict(row) if row else None
 finally:
  database.close()
 if not row:return Response(status=404)
 try:
  from pathlib import Path
  from app.editorial_poster import render_editorial_poster
  target=Path("/tmp")/("politicshub_editorial_"+str(int(item_id))+".jpg")
  render_editorial_poster(row,output_path=target)
  response=Response(target.read_bytes(),mimetype="image/jpeg")
  response.headers["Cache-Control"]="public, max-age=3600, s-maxage=86400, stale-while-revalidate=604800"
  response.headers["X-Content-Type-Options"]="nosniff"
  return response
 except Exception as exc:
  app.logger.warning("Editorial poster unavailable for story %s: %s",item_id,type(exc).__name__)
  return Response(status=404)


@app.get("/api/image/<int:item_id>")
def public_story_image(item_id):
 database=db()
 try:
  row=database.get_by_id(int(item_id),"published")
  row=dict(row) if row else None
 finally:
  database.close()
 if not row or not _is_source_supplied_image(row):
  return Response(status=404)
 source_url=str(row.get("image_url") or "").strip()
 if not _safe_public_image_origin(source_url):
  return Response(status=404)
 try:
  from urllib.parse import urlsplit
  parts=urlsplit(source_url)
  headers={
   "User-Agent":"Mozilla/5.0 (compatible; PoliticsHubImageProxy/1.0; +https://politicshub.in)",
   "Accept":"image/avif,image/webp,image/png,image/jpeg,image/gif",
   "Referer":parts.scheme+"://"+parts.netloc+"/",
  }
  upstream=fetch_source(source_url,headers=headers,timeout=12,max_bytes=8*1024*1024)
  content_type=upstream.content_type.split(";",1)[0].strip()
  if content_type not in {"image/avif","image/webp","image/png","image/jpeg","image/gif"}:
   raise ValueError("Source image must use a supported raster format")
  response=Response(upstream.content,mimetype=content_type)
  response.headers["Cache-Control"]="public, max-age=86400, s-maxage=86400, stale-while-revalidate=604800"
  response.headers["X-Content-Type-Options"]="nosniff"
  return response
 except Exception as exc:
  print(f"Public source image unavailable for item {item_id}: {type(exc).__name__}")
  return Response(status=404)


SITE_ORIGIN=CANONICAL_ORIGIN
EDITORIAL_DESK="PoliticsHub Editorial Desk"
EDITORIAL_EMAIL="politicshub.in@gmail.com"
_archive_discovery_lock=threading.Lock()
_archive_discovery_cache=(None,())
_archive_discovery_until=0.0

def _archive_rows(database=None, search=None,discovery=False, *, news_now=None):
 global _archive_discovery_cache,_archive_discovery_until
 if news_now is not None:
  # Google News only needs the recent tail. Keep the raw archive available
  # for old article URLs without cleaning every historical title and body.
  rows=[dict(row) for row in public_archive._load() if google_news_publication_date(row,news_now)]
 elif discovery:
  # Concurrent crawlers must not rebuild the full archive in parallel.
  with _archive_discovery_lock:
   records=public_archive._load()
   if _archive_discovery_cache[0] is not records or time.monotonic()>=_archive_discovery_until:
    normalized=[_discovery_row(row) for row in records]
    eligible=eligible_articles(normalized)
    for row in eligible:row['_discovery_ready']=True
    _archive_discovery_cache=(records,tuple(eligible))
    _archive_discovery_until=time.monotonic()+300
   snapshot=_archive_discovery_cache[1]
  rows=[dict(row) for row in snapshot]
 else:rows=public_archive.rows(search)
 if database is not None and hosted_enabled():
  from app.hosted_publication import overlay
  return overlay(database,rows)
 if database is not None:
  overrides=[dict(row) for row in database.archive_overrides(rows)]
  ids={str(row["id"]) for row in overrides}
  urls={row["url"] for row in overrides}
  rows=[row for row in rows if str(row["id"]) not in ids and row["url"] not in urls]
 return rows

def _archive_row(item_id,database=None):
 row=public_archive.by_id(item_id)
 if row is None:return None
 if database is not None:
  # Honor current publication status, including a changed ID after migration.
  overrides=[dict(record) for record in database.archive_overrides([row])]
  for record in overrides:
   if str(record["id"])==str(item_id) or record["url"]==row["url"]:
    if hosted_enabled():
     from app.hosted_publication import is_editorial_override,is_publication
     current=database.get_by_id(record['id'])
     if not current or not is_editorial_override(database,dict(current)):continue
     if str(current['id'])!=str(row['id']) and (current['source_type']=='manual' or row.get('source_type')=='manual'):continue
     if not is_publication(dict(current)):return None
    return database.get_by_id(record["id"],"published") if record["status"]=="published" else None
 return row


def _snapshot_article(item_id, database=None):
 """Use the saved public copy only if no current publication decision overrides it."""
 from app.live_publication import source_withheld
 row=next((item for item in _snapshot_rows("all") if str(item.get("id"))==str(item_id)),None)
 if row is None or source_withheld(row.get("url")):
  return None
 if database is None:
  return row
 # The archive helper handles aliases and withdrawals for archived identities.
 # A miss there must not reintroduce a withdrawn story via the rotating feed.
 if public_archive.by_id(item_id):
  return None
 # Independent manual articles can cite the same source without replacing it.
 if row.get("source_type")=="manual":
  return row
 current=[]
 for match in database.archive_overrides([row]):
  record=database.get_by_id(match["id"],"all")
  if record and record["source_type"]!="manual":
   current.append(record)
 if any(record["status"]!="published" for record in current):
  return None
 return max(current,key=lambda record:record["id"]) if current else row


def _hosted_article_row(item_id):
 """Use edited cloud copy while retaining current source and archive URLs."""
 snapshot=None
 for load_rows in (lambda: _snapshot_rows('all'), _hindi_rows, _official_exam_rows):
  snapshot=next((row for row in load_rows() if str(row.get('id'))==str(item_id)),None)
  if snapshot is not None:
   break
 database=None
 try:
  database=db()
  from app.hosted_publication import overlay,is_editorial_override,is_publication
  if snapshot:
   merged=overlay(database,[snapshot])
   visible=next((row for row in merged if str(row.get('id'))==str(item_id) or
     (snapshot.get('source_type')!='manual' and row.get('source_type')!='manual' and row.get('url')==snapshot.get('url'))),None)
   if not visible:return None
   current=database.get_by_id(int(visible['id']))
   if current and is_editorial_override(database,dict(current)):
    return dict(current) if is_publication(dict(current)) else None
   return snapshot
  current=database.get_by_id(int(item_id))
  if current:
   row=dict(current)
   from app.live_publication import source_withheld
   if source_withheld(row.get('url')):return None
   if is_editorial_override(database,row):return row if is_publication(row) else None
   # Untouched imports are not a new publication decision. Only their
   # previously public archive copy may remain readable.
   return _archive_row(item_id,database)
  return _archive_row(item_id,database)
 except (DatabaseUnavailable,PostgresError,SQLiteError):
  return snapshot or _archive_row(item_id)
 finally:
  if database:database.close()

def _public_row_by_id(item_id):
 if hosted_enabled():
  row=_hosted_article_row(item_id)
  return _publicize(row) if row else None
 from app.live_publication import lookup
 handled,live=lookup(item_id)
 if handled:return _publicize(live) if live else None
 if os.getenv("VERCEL")=="1" or os.getenv("POLITICSHUB_GITHUB_FEED_ONLY")=="1":
  revision=request.args.get('v') if request else None
  if revision and re.fullmatch(r'[0-9a-f]{40}',revision):
   from app.reviewed_delivery import reviewed_article
   reviewed=reviewed_article(app.static_folder,item_id,revision)
   if reviewed:return _publicize(reviewed)
 # Stable, content-addressed IDs for the Hindi RSS desk live outside Neon.
 for item in _hindi_rows()+_official_exam_rows():
  if str(item.get("id"))==str(item_id):return _publicize(item)
 try:
  database=db()
  try:
   row=database.get_by_id(int(item_id),"all")
   if row:return _publicize(row) if row["status"]=="published" else None
   row=_archive_row(item_id,database) or _snapshot_article(item_id,database)
   return _publicize(row) if row else None
  finally: database.close()
 except (RuntimeError, PostgresError, SQLiteError):
  # Continue to the public snapshot and durable archive if Neon is unavailable.
  pass
 item=_snapshot_article(item_id)
 if item:return _publicize(item)
 if os.getenv("VERCEL")=="1" or os.getenv("POLITICSHUB_GITHUB_FEED_ONLY")=="1":
  from app.reviewed_delivery import reviewed_article
  reviewed=reviewed_article(app.static_folder,item_id)
  if reviewed:return _publicize(reviewed)
 archived=_archive_row(item_id)
 if archived:return _publicize(archived)
 proxied=_proxy_public("/api/news/"+str(int(item_id)))
 return proxied.get_json(silent=True) if proxied is not None and proxied.status_code<400 else None

def _article_publication_datetime(row):
 """Return an actual timestamp for a news article, not the current time.

 Use site publication timestamp when present; otherwise label a source
 publication timestamp as such. Ignore unparseable or timezone-less dates.
 """
 for key in ("published_at_site", "published_at_iso", "published_at"):
  raw=str(row.get(key) or "").strip()
  if not raw:continue
  try:
   date=datetime.fromisoformat(raw.replace("Z","+00:00"))
   markup_iso=raw  # Preserve original valid ISO precision and timezone offset.
  except ValueError:
   try:date=parsedate_to_datetime(raw)
   except (ValueError,TypeError,IndexError):continue
   markup_iso=date.isoformat()
  if date.tzinfo is None:continue
  if date > datetime.now(timezone.utc)+timedelta(hours=24):continue
  return date.astimezone(timezone.utc), "Published" if key=="published_at_site" else "Source published", markup_iso
 return None, None, None


@app.get("/api/seo-clipping/<number>.png")
@app.get("/clippings/<number>.png")
def news_clipping(number):
 if not re.fullmatch(r"[1-9][0-9]{11}",number) or request.args:
  return Response(status=404)
 row=_public_row_by_id(_resolve_news_id(int(number)))
 if not row or news_number(row)!=number or not is_indexable(row):
  return Response(status=404,headers={"Cache-Control":"no-store"})
 from app.news_clipping import paper_png
 summary=plain_source_text(row.get("summary") or row.get("bot_summary"))
 title=reader_headline(str(row.get("title") or ""),summary).strip() or "PoliticsHub.in"
 body=plain_source_text(row.get("article") or row.get("bot_article") or row.get("body") or summary,paragraphs=True)
 if HONORIFIC.search(body):body=complete_excerpt(body,len(body)) or ""
 excerpt=next((p.strip() for p in body.splitlines() if p.strip() and p.strip()!=title),"")
 published,_,_=_article_publication_datetime(row)
 date=published.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p IST") if published else "Publication date unavailable"
 data=paper_png(title[:500],excerpt[:1200],str(row.get("source_name") or "PoliticsHub.in")[:150],date,CANONICAL_ORIGIN+article_path(row))
 response=Response(data,mimetype="image/png",headers={"Cache-Control":"public, max-age=300, s-maxage=3600"})
 response.add_etag()
 return response.make_conditional(request)


def _article_html(row):
 from app.commons_photos import valid_photo
 row=_with_article_photo(row)
 from app.article_visuals import for_article,render as render_visual
 from app.story_visuals import render as render_story_visuals
 visual_html=render_visual(for_article(row.get('id'))) or render_story_visuals(row)
 indexable=is_indexable(row)
 from app.monetization import is_monetizable
 ads_eligible=(row["ads_eligible"] is True and is_report_eligible(row)) if "ads_eligible" in row else is_monetizable(row)
 clipping=""
 if indexable:
  png=clipping_url(row).removeprefix(CANONICAL_ORIGIN)
  alt=html.escape("PoliticsHub news clipping — "+str(row["title"]),quote=True)
  clipping=f'<figure style="margin:24px auto;max-width:300px"><a href="{png}"><img data-paper-clip src="{png}" width="1080" height="1350" style="width:100%;height:auto" alt="{alt}" loading="lazy" decoding="async"><br>Open news clipping (PNG)</a></figure>'
 robots_meta = '<meta name="robots" content="max-image-preview:large">' if indexable else '<meta name="robots" content="noindex,follow,max-image-preview:large">'
 # Search eligibility never substitutes for a recorded review of this copy.
 article_ad_code = ('<meta name="google-adsense-account" content="ca-pub-1752666987448533"><script src="/assets/measurement.js?v=consent1" defer></script><script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1752666987448533" crossorigin="anonymous"></script>' if ads_eligible else '')
 title=str(row.get("title") or "PoliticsHub.in"); category=str(row.get("category") or "India")
 canonical=SITE_ORIGIN+article_path(row)
 published_at,published_label,pub_iso=_article_publication_datetime(row)
 pub_iso=pub_iso or ""
 from app.public_story_history import public_updates,newest_modified,render_history
 update_history=public_updates(row,db)
 history_html=render_history(update_history)
 modified_iso=newest_modified(update_history,pub_iso)
 date_html=('<time class="article-published" datetime="'+html.escape(pub_iso,quote=True)+'">'+html.escape(published_label)+': '+html.escape(published_at.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p IST"))+'</time>') if published_at else '<span class="article-published">Publication date unavailable</span>'
 og_published_meta='<meta property="article:published_time" content="'+html.escape(pub_iso,quote=True)+'">' if pub_iso else ''
 og_modified_meta='<meta property="article:modified_time" content="'+html.escape(modified_iso,quote=True)+'">' if modified_iso else ''
 summary=plain_source_text(row.get("summary") or row.get("bot_summary"))
 title=reader_headline(title,summary)
 if HONORIFIC.search(summary):summary=complete_excerpt(row.get("bot_article")) or title
 from app.seo_indexing import _news_language
 language=_news_language(row)
 body=plain_source_text(row.get("article") or row.get("bot_article") or row.get("body") or summary,paragraphs=True)
 if HONORIFIC.search(body):body=complete_excerpt(body, len(body)) or summary
 source=str(row.get("source_name") or "PoliticsHub.in")
 source_url=_safe_source_url(row.get("url"))
 topic_key="world" if category.lower()=="world" else "maharashtra" if re.search(r"maharashtra|mumbai|pune|nagpur|marathi|महाराष्ट्र|मुंबई|पुणे",title,re.I) else "elections" if re.search(r"election|polling|vote|निवडणूक|चुनाव",title,re.I) else "parliament" if re.search(r"parliament|lok sabha|rajya sabha|policy|संसद",title,re.I) else "all"
 photo_url=_public_image_path(row)
 image=(SITE_ORIGIN+photo_url if photo_url.startswith("/") else photo_url) or SITE_ORIGIN+"/api/og/"+str(row.get("id"))+"?v=20261031-deva"
 image_size='' if photo_url else '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
 data={
  "@context":"https://schema.org","@type":"NewsArticle","headline":title,"inLanguage":language,
  "description":summary,"image":[image],
  "author":[{"@type":"Organization","name":EDITORIAL_DESK,"url":SITE_ORIGIN+"/author/politicshub-news-desk"}],
  "publisher":{"@type":"Organization","name":"PoliticsHub.in","url":SITE_ORIGIN,"logo":{"@type":"ImageObject","url":SITE_ORIGIN+"/favicon.svg"}},
  "mainEntityOfPage":{"@type":"WebPage","@id":canonical},"isAccessibleForFree":True
 }
 if row.get("source_type")=="official_exam":data["@type"]="Article"
 if published_at:
  data["datePublished"]=pub_iso
 if modified_iso:
  data["dateModified"]=modified_iso
 if source_url:
  data["isBasedOn"]=source_url
 json_ld=json.dumps(data,ensure_ascii=False).replace("<", "\\u003c")
 repeated_lead=re.sub(r"\s+"," ",body).strip()==re.sub(r"\s+"," ",summary).strip()
 lead_html="" if repeated_lead else '<p class="dek">'+render_inline_markdown(summary)+'</p>'
 paras="".join(f"<p>{render_inline_markdown(p.strip())}</p>" for p in re.split(r"\n+",body) if p.strip())
 word_count=len(body.split())
 minutes=max(1,(word_count+199)//200)
 reading_time=f'<span>{minutes} min read</span>' if word_count else ''
 jumps=['<a href="#story-text">Read story</a>']
 if visual_html:jumps.append('<a href="#story-data">Charts and data</a>')
 if history_html:jumps.append('<a href="#story-updates">Updates and corrections</a>')
 if source_url:jumps.append('<a href="#story-source">Original source</a>')
 jump_links="".join(jumps)
 photo_html=""
 if photo_url:
  caption=""
  alt="Photo: "
  if valid_photo(row) and photo_url==row["image_url"]:
   alt="Illustrative archive photo: "
   caption=alt+html.escape(str(row.get("image_credit") or "Wikimedia Commons"))
   for label,key in (("Photo source","image_source_url"),("License","image_license_url")):
    caption+=' · <a rel="noopener noreferrer" href="'+html.escape(row[key],quote=True)+'">'+label+'</a>'
  elif photo_url.startswith("/api/image/"):
   alt="Photo: "
   caption=alt+html.escape(str(row.get("image_credit") or row.get("source_name") or "Public domain"))
   caption+=" · "+html.escape(str(row.get("image_license") or ""))
  photo_html="<figure class='ahero'><img data-news-photo src='"+html.escape(photo_url,quote=True)+"' alt='"+alt+html.escape(title,quote=True)+"' loading='eager' decoding='async' fetchpriority='high'><figcaption class='ph-photo-credit'>"+caption+"</figcaption></figure>"

 return f"""<!doctype html>
<html lang="{language}"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} — PoliticsHub.in</title>
{robots_meta}
<meta name="description" content="{html.escape(summary[:160])}">
<link rel="canonical" href="{html.escape(canonical)}">
{article_ad_code}<meta property="og:type" content="article"><meta property="og:site_name" content="PoliticsHub.in">
<meta property="og:title" content="{html.escape(title)}"><meta property="og:description" content="{html.escape(summary[:200])}">
<meta property="og:url" content="{html.escape(canonical)}"><meta property="og:image" content="{html.escape(image)}">{image_size}
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{html.escape(title)}"><meta name="twitter:description" content="{html.escape(summary[:200])}"><meta name="twitter:image" content="{html.escape(image)}">
<meta property="article:section" content="{html.escape(category)}">{og_published_meta}{og_modified_meta}
<link rel="icon" href="/favicon.svg"><link rel="manifest" href="/manifest.webmanifest"><link rel="stylesheet" href="/assets/home-critical.css?v=reader4"><link rel="stylesheet" href="/assets/share.css?v=phshare2"><link rel="stylesheet" href="/assets/story-tools.css?v=3">
<script type="application/ld+json">{json_ld}</script>
{'<link rel="stylesheet" data-article-data-style href="/assets/article-data.css?v=4"><script type="module" src="/assets/article-data.js?v=4"></script>' if visual_html else ""}
<script src="/assets/ui.js?v=civics1" defer></script><script src="/assets/share.js?v=phshare2" defer></script></head><body>
<header id="hd"><div class="top"><button class="ib burger" id="bg" aria-label="Open menu">☰</button><a class="logo" href="/" aria-label="PoliticsHub.in — home"><img id="lg" src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span></a></div></header>
<main class="wrap"><article class="art" data-k="{html.escape(category.lower())}">
<div class="ah"><span class="chip">{html.escape(category)}</span><h1>{html.escape(title)}</h1>{lead_html}
<div class="by"><small>News No. {html.escape(news_number(row))}</small><span>{"Reviewed by" if ads_eligible else "Compiled by"} <a href="/author/politicshub-news-desk">{EDITORIAL_DESK}</a></span>{date_html}{reading_time}<span>{html.escape(source)}</span></div>
<nav class="story-tools" aria-label="In this story">{jump_links}<button type="button" data-print-story hidden>Print / Save PDF</button></nav></div>
{photo_html}
{('<div id="story-data" tabindex="-1">'+visual_html+'</div>') if visual_html else ""}
<div id="story-text" class="body" tabindex="-1">{paras}</div>
{('<div id="story-updates" tabindex="-1">'+history_html+'</div>') if history_html else ""}
<div class="src"><strong>Content type:</strong> {"PoliticsHub editorial copy. Readers can check the cited sources and correction history." if row.get("source_type")=="manual" else "Source-linked brief based on the originating publisher. This is not an independently reported PoliticsHub article; consult the original link for full context."}</div>
<div id="story-source" class="src" tabindex="-1">Source: {html.escape(source)}. {"<a href='"+html.escape(source_url,quote=True)+"' rel='nofollow noopener noreferrer' target='_blank'>Read the original report</a>" if source_url else ""}</div>
<div class="src"><strong>Follow this subject:</strong> <a href="/topics/?topic={topic_key}">Related headlines and publication timeline</a> · <a href="/guides/reading-breaking-news.html">How to verify evolving claims</a>. Topic grouping is based on headlines, not a fact-check.</div>
{clipping}
<button type="button" class="article-share" data-share-title="{html.escape(title,quote=True)}" data-share-url="{html.escape(canonical,quote=True)}" aria-haspopup="dialog"><span>↗</span><b>Share this story</b></button>
</article></main>
<footer><div class="wrap"><div><img src="/favicon.svg" alt="PoliticsHub.in"><p class="ser">Source-linked news. Clearly.</p></div><div><h4>Navigate</h4><ul><li><a href="/">Home</a></li><li><a href="/archive/">News Archive</a></li><li><a href="/about.html">About</a></li><li><a href="/editorial-policy.html">Editorial Policy</a></li><li><a href="/corrections.html">Corrections</a></li><li><a href="/contact.html">Contact</a></li><li><a href="/disclaimer.html">Disclaimer</a></li><li><a href="/privacy.html">Privacy</a></li><li><a href="/cookies.html">Cookies</a></li><li><a href="/terms.html">Terms</a></li><li><a href="/newsletter.html">Newsletter</a></li><li><a href="/settings.html">Settings</a></li></ul></div><div><h4>Contact</h4><ul><li><a href="mailto:politicshub.in@gmail.com">politicshub.in@gmail.com</a></li></ul></div></div></footer>
<script src="/assets/story-page.js?v=reader-tools2" defer></script>
</body></html>"""

def _og_image(item_id):
  row = _public_row_by_id(item_id)
  if not row:
    return None
  from app.social_preview import render_story
  return render_story(row.get("title") or "Latest PoliticsHub report", row.get("category") or "News")

def _editorial_page(title,lead,kind="page"):
 links=["Home","About","Editorial Policy","Corrections","Contact","Disclaimer","Privacy","Cookies","Terms","Newsletter","Settings"]
 hrefs={"Home":"/","About":"/about.html","Editorial Policy":"/editorial-policy.html","Corrections":"/corrections.html","Contact":"/contact.html","Disclaimer":"/disclaimer.html","Privacy":"/privacy.html","Cookies":"/cookies.html","Terms":"/terms.html","Newsletter":"/newsletter.html","Settings":"/settings.html"}
 nav="<ul>"+"".join("<li><a href=\""+hrefs[x]+"\">"+html.escape(x)+"</a></li>" for x in links)+"</ul>"
 body="<p>PoliticsHub.in is a source-linked digital newsroom focused on politics, public affairs, India and the world.</p>" if kind=="author" else ""
 robots_meta='<meta name="robots" content="noindex,follow">' if kind=="author" else ""
 page='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+html.escape(title)+' — PoliticsHub.in</title><meta name="description" content="'+html.escape(lead[:160])+'">'+robots_meta+'<link rel="canonical" href="'+SITE_ORIGIN+request.path+'"><link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/assets/site.css?v=edition4"><link rel="stylesheet" href="/assets/polish.css?v=reader4"><script src="/assets/ui.js?v=civics1" defer></script></head><body><header id="hd"><div class="top"><a class="logo" href="/" aria-label="PoliticsHub.in — home"><img id="lg" src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span></a></div></header><main class="wrap"><article class="art"><div class="ah"><span class="lbl red">PoliticsHub.in</span><h1>'+html.escape(title)+'</h1><p class="dek">'+html.escape(lead)+'</p></div><div class="body">'+body+'</div></article></main><footer><div class="wrap"><div><img src="/favicon.svg" alt="PoliticsHub.in"><p class="ser">What matters, clearly.</p></div><div><h4>Navigate</h4>'+nav+'</div></div></footer></body></html>'
 return Response(page,mimetype="text/html",headers={"X-Robots-Tag":"noindex, follow"} if kind=="author" else {})
def rows_json(rows,compact=False):
 out=[]
 for row in rows:
  if not (admin_ok() or row.get("status")=="published"):continue
  item=_publicize(row)
  if compact and admin_ok():
   item={k:item.get(k) for k in ("id","title","source_name","category","status","fact_check_status","bot_summary","news_score","is_breaking","view_count")}
  out.append(item)
 return out
def users():
 return configured_users()
def _client_key():return _public_rate_key()
def _auth_key(username):return "login:user:"+str(username).strip().lower()[:128]
def _ip_key():return "login:ip:"+_client_key()
def _setup_key():return "setup:global"
def _auth_allowed(database,attempt_key,maximum):
 now=datetime.now(timezone.utc); since=(now-timedelta(seconds=_LOGIN_WINDOW_SECONDS)).isoformat(); return database.login_failures(attempt_key,since)<maximum
def _auth_failed(database,attempt_key):database.record_login_failure(attempt_key,datetime.now(timezone.utc).isoformat())
def _auth_clear(database,attempt_key):database.clear_login_failures(attempt_key)
def _india_day_bounds():
 tz=ZoneInfo("Asia/Kolkata"); today=datetime.now(tz).date(); start=datetime.combine(today,datetime.min.time(),tzinfo=tz).astimezone(timezone.utc); return start.isoformat(),(start+timedelta(days=1)).isoformat()

def log_admin(database,action,item_id=None,details=None):
 try:database.log_activity(session.get("admin_user") or "token",action,item_id,details)
 except Exception:pass

@app.get("/admin/", strict_slashes=False)
def admin_page():
 return send_from_directory(app.static_folder,"admin/index.html")

@app.after_request
def security_headers(response):
 response.headers["X-Content-Type-Options"]="nosniff"
 response.headers["X-Frame-Options"]="DENY"
 response.headers.setdefault("Referrer-Policy","strict-origin-when-cross-origin")
 response.headers["Permissions-Policy"]="camera=(), microphone=(), geolocation=(), payment=(), usb=()"
 response.headers["Strict-Transport-Security"]="max-age=63072000; includeSubDomains; preload"
 response.headers["Content-Security-Policy"]="default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; script-src 'self' https://fundingchoicesmessages.google.com https://www.gstatic.com https://tpc.googlesyndication.com https://pagead2.googlesyndication.com https://www.google.com https://www.googletagmanager.com https://www.googleadservices.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; img-src 'self' data: https:; media-src 'self' https:; font-src 'self' data: https://fonts.gstatic.com; connect-src 'self' https://fundingchoicesmessages.google.com https://www.google.com https://pagead2.googlesyndication.com https://googleads.g.doubleclick.net https://www.google.com https://www.googleadservices.com https://www.google-analytics.com https://region1.google-analytics.com https://www.googletagmanager.com; frame-src 'self' https://fundingchoicesmessages.google.com https://www.google.com https://googleads.g.doubleclick.net https://tpc.googlesyndication.com; worker-src 'self'; upgrade-insecure-requests"
 response.headers["Cross-Origin-Opener-Policy"]="same-origin"
 response.headers["Cross-Origin-Resource-Policy"]="same-origin"
 response.headers["X-Permitted-Cross-Domain-Policies"]="none"
 if os.getenv("POLITICSHUB_LOCAL_ADMIN")=="1":
  # Loopback-only HTTP: avoid redirecting local JavaScript to HTTPS.
  response.headers.pop("Strict-Transport-Security",None)
  response.headers["Content-Security-Policy"]=response.headers["Content-Security-Policy"].replace("; upgrade-insecure-requests","")
 if request.path.startswith(("/admin/", "/newsletter/", "/newsroom-console")) or "token" in request.args:
  response.headers["Referrer-Policy"]="no-referrer"
  response.headers["Cache-Control"]="private, no-store"
  response.headers["X-Robots-Tag"]="noindex"
 if request.path.startswith("/api/admin") or (request.path.startswith("/api/") and admin_ok()):
  response.headers["Cache-Control"]="no-store, no-cache, must-revalidate, max-age=0"
 elif request.path=="/api/health" or response.status_code>=400:
  response.headers["Cache-Control"]="no-store"
 elif request.method=="GET" and request.path.startswith("/api/") and "Cache-Control" not in response.headers:
  response.headers["Cache-Control"]="public, max-age=10, s-maxage=10, stale-while-revalidate=20"
 from app.live_publication import enabled as live_public_enabled
 if request.method in {'GET','HEAD'} and live_public_enabled() and (request.path.startswith('/api/news') or response.mimetype=='text/html'):
  response.headers['Cache-Control']='no-store, max-age=0'
  response.headers['Vercel-CDN-Cache-Control']='no-store'
  response.headers['CDN-Cache-Control']='no-store'
 if response.status_code==429:
  response.headers["Retry-After"]="60"
 # Never let a logged-in browser populate a shared public HTML cache either.
 if session.get('admin_user') or admin_ok():
  response.headers["Cache-Control"]="private, no-store"
  response.headers["Vercel-CDN-Cache-Control"]="no-store"
  response.vary.add("Cookie")
 if request.method in ("GET","HEAD") and response.status_code==200 and response.cache_control.public and not response.is_streamed:
  response.add_etag()
  response.make_conditional(request)
 return response

@app.post("/api/admin/setup")
def setup_owner():
 if session.get("admin_user"):return jsonify({"error":"owner setup is disabled after sign-in"}),403
 key=os.getenv("ADMIN_SETUP_KEY","").strip() or os.getenv("ADMIN_TOKEN","").strip(); body=request.get_json(silent=True) or request.form.to_dict() or {}
 if not key:return jsonify({"error":"owner setup is disabled; configure ADMIN_SETUP_KEY or ADMIN_TOKEN first"}),503
 database=db()
 try:
  if not _auth_allowed(database,_setup_key(),_SETUP_MAX_FAILURES):return jsonify({"error":"too many setup attempts; try again later"}),429
  if not secrets.compare_digest(str(body.get("setup_key","")),key):
   _auth_failed(database,_setup_key()); return jsonify({"error":"invalid setup key"}),403
  username=str(body.get("username","")).strip(); password=str(body.get("password",""))
  if len(username)<3 or len(username)>40 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for c in username):return jsonify({"error":"invalid username"}),400
  if len(password)<12:return jsonify({"error":"password must be at least 12 characters"}),400
  count=int(database.conn.execute("SELECT COUNT(*) AS count FROM admin_users").fetchone()["count"] if database._postgres else database.conn.execute("SELECT COUNT(*) AS count FROM admin_users").fetchone()[0])
  if count:return jsonify({"error":"owner already exists; setup is permanently closed"}),409
  now=datetime.now(timezone.utc).isoformat(); ph="%s" if database._postgres else "?"; database.conn.execute(f"INSERT INTO admin_users (username,password_hash,role,created_at) VALUES ({ph},{ph},{ph},{ph})",(username,generate_password_hash(password),"owner",now))
  if not database._postgres:database.conn.commit()
  _auth_clear(database,_setup_key()); session.clear(); session["admin_user"]=username; session["admin_role"]="owner"; session["csrf_token"]=secrets.token_urlsafe(32); return jsonify({"ok":True,"username":username,"role":"owner","csrf_token":session["csrf_token"]})
 finally:database.close()

@app.post("/api/admin/login")
def login():
 body=request.get_json(silent=True) or request.form.to_dict() or {}
 username=str(body.get("username","")).strip()
 password=str(body.get("password",""))
 if not re.fullmatch(r'[A-Za-z0-9._-]{3,40}',username) or not 1<=len(password)<=256:
  return jsonify({'error':'invalid username or password'}),401
 # This guard works even when the persistent login-attempt table is unavailable.
 if not _ADMIN_LOGIN_RATE.allow(('ip',_client_key()),20,300) or not _ADMIN_LOGIN_RATE.allow(('user',username),12,300):
  return jsonify({'error':'too many login attempts; try again later'}),429
 try:database=db()
 except (DatabaseUnavailable,PostgresError):
  if hosted_enabled():
   session.clear()
   return jsonify({'error':'Admin storage is temporarily unavailable. Retry sign-in shortly.','code':'admin_storage_unavailable'}),503
  if verify_recovery_owner(username,password):return _signed_in(username,'recovery','recovery')
  return jsonify({'error':'invalid username or password'}),401
 attempt_key=_auth_key(username)
 ip_attempt_key=_ip_key()
 try:
  if not _auth_allowed(database,attempt_key,_LOGIN_MAX_FAILURES) or not _auth_allowed(database,ip_attempt_key,20):
   return jsonify({"error":"too many login attempts; try again later"}),429
  ph="%s" if database._postgres else "?"
  row=database.conn.execute("SELECT username,password_hash,role FROM admin_users WHERE username = "+ph,(username,)).fetchone()
  try:
   valid=bool(row and row['role']!='disabled' and check_password_hash(row["password_hash"] if database._postgres else row[1],password))
  except (ValueError,TypeError):
   valid=False
  role=(row["role"] if database._postgres else row[2]) if row else None
  if not valid:
   _auth_failed(database,attempt_key)
   _auth_failed(database,ip_attempt_key)
   return jsonify({"error":"invalid username or password"}),401
  _auth_clear(database,attempt_key)
  _auth_clear(database,ip_attempt_key)
  return _signed_in(username,effective_role(username,role or 'owner'),verifier=row['password_hash'])
 except (DatabaseUnavailable,PostgresError):
  if hosted_enabled():
   session.clear()
   return jsonify({'error':'Admin storage is temporarily unavailable. Retry sign-in shortly.','code':'admin_storage_unavailable'}),503
  if verify_recovery_owner(username,password):return _signed_in(username,'recovery','recovery')
  return jsonify({'error':'invalid username or password'}),401
 finally:
  database.close()

# Render owns the root/www canonical redirect for the custom domain.
# Keep application routing host-neutral so assets and pages never enter a
# second redirect chain.

@app.get("/robots.txt")
def robots():
 return send_from_directory(app.static_folder, "robots.txt", mimetype="text/plain")

@app.get("/api/og-home")
def og_home():
  from app.social_preview import render_home
  return Response(render_home(),mimetype="image/png",
                  headers={"Cache-Control":"public, max-age=86400, s-maxage=86400",
                           "X-Content-Type-Options":"nosniff"})

@app.get("/api/og/<int:item_id>")
def og_image(item_id):
 payload=_og_image(item_id)
 if not payload:return jsonify({"error":"not found"}),404
 return Response(payload,mimetype="image/png",headers={"Cache-Control":"public, max-age=86400, s-maxage=86400, stale-while-revalidate=604800"})

@app.get("/api/newsletter")
def newsletter_status():
 delivery=mail_configured(); storage=False; database=None
 if delivery:
  try:
   database=db(); database.conn.execute('SELECT 1'); storage=True
  except (RuntimeError,PostgresError):pass
  finally:
   if database is not None:database.close()
 available=delivery and storage
 message='' if available else ('Subscriptions are temporarily unavailable. Please try again later.' if delivery else 'Email delivery is being activated. Please check back soon.')
 response=jsonify({"ok":True,"available":available,"delivery_configured":delivery,"storage_available":storage,
  "message":message,"double_opt_in":True,"daily_brief":True})
 response.headers['Cache-Control']='public, max-age=15, s-maxage=60, stale-while-revalidate=30'
 return response

def _newsletter_page(title, lead, form="", notice=""):
 """Unsubscribe and confirmation links never activate on a GET from a mail scanner."""
 body = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
 '<meta name="robots" content="noindex,nofollow"><title>'+html.escape(title)+' — PoliticsHub.in</title>'
 '<link rel="stylesheet" href="/assets/site.css?v=edition4"><link rel="stylesheet" href="/assets/polish.css?v=reader4"><script src="/assets/ui.js?v=civics1" defer></script></head><body><main class="wrap" style="max-width:690px;padding:70px 24px">'
 '<a href="/" class="lbl">PoliticsHub.in</a><article class="art"><div class="ah"><span class="lbl red">PoliticsHub Brief</span>'
 '<h1>'+html.escape(title)+'</h1><p class="dek">'+html.escape(lead)+'</p></div><div class="body">'+form+
 '<p style="margin-top:25px"><a href="/newsletter.html">Newsletter</a> · <a href="/privacy.html">Privacy Policy</a></p></div></article></main></body></html>')
 return Response(body, mimetype="text/html",headers={"Cache-Control":"no-store","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex, nofollow"})

def _newsletter_current_story():
 try:return verified_story(_public_rows_for_section("all",80))
 except Exception:return None

@app.post("/api/newsletter")
def newsletter_subscribe():
 if not _public_rate_allowed(8,3600):return jsonify({"error":"Too many attempts. Please try again later."}),429
 if not mail_configured():return jsonify({"error":"Newsletter delivery is being configured. Please try again later."}),503
 body=request.get_json(silent=True) or request.form.to_dict() or {}
 email=str(body.get("email") or "").strip().lower()
 if not valid_email(email):return jsonify({"error":"Enter a valid email address."}),400
 if str(body.get("consent","")).lower() not in {"1","true","on","yes"}:
  return jsonify({"error":"Please agree to newsletter email delivery and the Privacy Policy."}),400
 if str(body.get("adult","")).lower() not in {"1","true","on","yes"}:
  return jsonify({"error":"Newsletter signup is available only to adults aged 18 and older."}),400
 try:
  database=db()
  try:
   token=request_optin(database,email)
   if token:
    try:
     send_mail(email,"Confirm your PoliticsHub Brief subscription","Confirm your email address",[
      "You requested the free PoliticsHub Brief newsletter.",
      "Click the button to confirm your subscription. We will send one sourced news briefing a day. This link expires in 48 hours.",
      "If you did not request this email, you can ignore it. You will not receive any news emails."
     ],action=("Confirm subscription",confirmation_link(token)))
    except Exception:
     # Avoid falsely claiming success or blocking retry for 30 minutes after SMTP failure.
     ph="%s" if database._postgres else "?"
     database.conn.execute(f"UPDATE newsletter_optins SET requested_at={ph} WHERE email={ph} AND status='pending'",((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),email))
     if not database._postgres:database.conn.commit()
     return jsonify({"error":"We couldn't send your confirmation email. Please try again later."}),503
  finally:database.close()
  return jsonify({"ok":True,"message":GENERIC_SIGNUP}),202
 except RuntimeError:
  return jsonify({"error":"Newsletter database is temporarily unavailable. No subscription was recorded."}),503

@app.route("/newsletter/confirm",methods=["GET","POST"])
def newsletter_confirm():
 token=str(request.values.get("token") or "")
 if request.method=="GET":
  if not token or len(token)>256:
   return _newsletter_page("Invalid confirmation link","Request a new confirmation email on the newsletter page."),400
  form='<form method="post" action="/newsletter/confirm"><input type="hidden" name="token" value="'+html.escape(token,quote=True)+'"><button class="btn" type="submit">Confirm my subscription</button></form>'
  return _newsletter_page("Confirm subscription","Confirm that you want a daily source-linked news briefing from PoliticsHub.in.",form)
 try:
  database=db()
  try:
   reader=confirm_optin(database,token)
   if not reader:return _newsletter_page("Link invalid or expired","Please subscribe again to request a new confirmation link."),400
   story=_newsletter_current_story()
   for sender in (lambda:send_welcome(database,reader,story,app.secret_key),
                  lambda:send_owner_alert(database,reader)):
    try:sender()
    except Exception as exc:app.logger.warning("Newsletter follow-up delivery delayed (%s)",type(exc).__name__)
   return _newsletter_page("You're subscribed!","Thank you for joining PoliticsHub Brief. Your welcome email and daily news briefings will follow.")
  finally:database.close()
 except RuntimeError:
  return _newsletter_page("Please try again later","The subscription service is temporarily unavailable."),503

@app.route("/newsletter/unsubscribe",methods=["GET","POST"])
def newsletter_unsubscribe_page():
 token=str(request.values.get("token") or "")
 if request.method=="GET":
  form='<form method="post" action="/newsletter/unsubscribe"><input type="hidden" name="token" value="'+html.escape(token[:1000],quote=True)+'"><button class="btn" type="submit">Unsubscribe from emails</button></form>'
  return _newsletter_page("Unsubscribe","Stop receiving PoliticsHub Brief emails immediately, without logging in.",form)
 try:
  database=db()
  try:unsubscribe_token(database,token,app.secret_key)
  finally:database.close()
 except RuntimeError:return _newsletter_page("Please try again later","We could not process this right now."),503
 return _newsletter_page("Unsubscribed","This subscription has been stopped. No further PoliticsHub Brief emails will be sent.")

@app.post("/api/newsletter/one-click")
def newsletter_one_click():
 # Mailbox providers send this explicit POST. GET requests never unsubscribe.
 if request.form.get("List-Unsubscribe")!="One-Click":
  return jsonify({"error":"Invalid unsubscribe request"}),400
 try:
  database=db()
  try:unsubscribe_token(database,str(request.args.get("token") or ""),app.secret_key)
  finally:database.close()
 except RuntimeError:return jsonify({"error":"Temporary error"}),503
 return Response(status=204)

@app.delete("/api/newsletter")
def newsletter_unsubscribe_by_email():
 """No third party may remove an account by merely knowing its email address."""
 if not _public_rate_allowed(8,3600):return jsonify({"error":"Too many requests."}),429
 email=str((request.get_json(silent=True) or {}).get("email") or "").strip().lower()
 if not valid_email(email):return jsonify({"error":"Enter a valid email address."}),400
 if not mail_configured():return jsonify({"error":"Email service temporarily unavailable"}),503
 try:
  database=db()
  try:
   ensure_newsletter_tables(database)
   ph="%s" if database._postgres else "?"
   row=database.conn.execute(f"SELECT * FROM newsletter_optins WHERE email={ph} AND status='active'",(email,)).fetchone()
   if row:
    row=dict(row)
    last=row.get("last_manage_mail_at")
    can_send=True
    if last:
     try:can_send=datetime.now(timezone.utc)-datetime.fromisoformat(last.replace("Z","+00:00"))>timedelta(minutes=30)
     except ValueError:pass
    if can_send:
     send_mail(email,"Manage your PoliticsHub Brief subscription","Unsubscribe confirmation link",[
      "We received a request to stop PoliticsHub Brief emails for this address.",
      "Use the secure button to confirm. If you didn't request this, simply ignore this message."
     ],action=("Unsubscribe",email_unsubscribe_link(row["subscriber_id"],app.secret_key)))
     database.conn.execute(f"UPDATE newsletter_optins SET last_manage_mail_at={ph} WHERE email={ph}",(iso(),email))
     if not database._postgres:database.conn.commit()
  finally:database.close()
  return jsonify({"ok":True,"message":"If this email is subscribed, we've sent a secure unsubscribe link."})
 except Exception:return jsonify({"error":"Could not send the link right now. Please try again later."}),503

@app.get("/api/newsletter/daily")
def newsletter_daily():
 expected=os.getenv("CRON_SECRET","")
 supplied=request.headers.get("Authorization","")
 if not expected or not secrets.compare_digest(supplied,"Bearer "+expected):
  return jsonify({"error":"Unauthorized"}),401
 if not mail_configured():return jsonify({"error":"Gmail delivery is not configured"}),503
 story=_newsletter_current_story()
 if not story:return jsonify({"ok":True,"sent":0,"reason":"No recent source-linked story"}),200
 try:
  database=db()
  try:
   # Retry delayed welcome and owner mail before sending new daily briefs.
   ensure_newsletter_tables(database)
   pending=database.conn.execute("""SELECT * FROM newsletter_optins WHERE status='active'
     AND (welcome_sent_at IS NULL OR owner_sent_at IS NULL) ORDER BY confirmed_at LIMIT 5""").fetchall()
   for row in pending:
    record=dict(row)
    if not record.get("welcome_sent_at"):
     try:send_welcome(database,record,story,app.secret_key)
     except Exception:pass
    if not record.get("owner_sent_at"):
     try:send_owner_alert(database,record)
     except Exception:pass
   sent=send_daily(database,story,app.secret_key)
   return jsonify({"ok":True,"sent":sent,"story":story["title"]}),200
  finally:database.close()
 except RuntimeError:return jsonify({"error":"Newsletter database unavailable"}),503

@app.get("/api/briefing")
@app.get("/briefing/", strict_slashes=False)
def quick_briefing():
 desk=str(request.args.get("desk","all"))
 period=str(request.args.get("period","day"))
 if desk not in dict(BRIEFING_DESKS) or period not in {"day","week"}:
  return redirect("/briefing/",code=302)
 selected=select_briefing(_public_rows_for_section(desk,200),timestamp=_public_timestamp,
                         desk=desk,days=7 if period=="week" else 1,matches_desk=_matches_public_desk)
 stories=[]
 for row in selected:
  published=datetime.fromtimestamp(_public_timestamp(row),timezone.utc)
  item=_publicize(row)
  summary=briefing_excerpt(item.get("summary"))
  stories.append({"title":item["title"],"category":item["category"],"href":article_path(item),
   "report_type":item["report_type"],"summary":summary,"source":item.get("source_name") or urlsplit(item["url"]).hostname,
   "url":item["url"],"iso":published.isoformat(),
   "date":published.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M")})
 return Response(render_template("briefing.html",stories=stories,desks=BRIEFING_DESKS,
  desk=desk,desk_label=dict(BRIEFING_DESKS)[desk],period=period),mimetype="text/html",
  headers={"Cache-Control":"public,max-age=60,s-maxage=180"})


@app.get("/api/seo-section/<category>")
@app.get("/<category>/", strict_slashes=False)
def seo_section(category):
 category=category.lower().strip()
 if category in {"business","technology","sports","entertainment","science","health"}:
  return redirect("/", code=301)
 if category=="maharashtra":
  return send_from_directory(app.static_folder,"maharashtra/index.html")
 if category!="latest" and category not in CATEGORY_SLUGS.values():
  if request.path.startswith("/api/"):return jsonify({"error":"not found"}),404
  return send_from_directory(app.static_folder,category)
 return Response(_enhance_section_seo(_section_html(category, local=True), category),mimetype="text/html",headers={"Cache-Control":"public,max-age=60,s-maxage=180"})

@app.get("/search.html")
def search_page():return redirect("/#/search",code=302)

@app.get("/status")
def public_status_page():return redirect('/admin/#system',code=302)

@app.get("/author/politicshub-news-desk")
def author_page(): return _editorial_page("PoliticsHub News Desk","The PoliticsHub Editorial Desk publishes and edits newsroom stories, source links and public corrections.","author")

def _resolve_news_id(value):
 row=public_archive.by_id(value)
 if row:return int(row['id'])
 # Stop at the first matching feed: avoid unnecessary Hindi/official-source
 # network reads when the story already exists in the public news snapshot.
 for load_rows in (lambda: _snapshot_rows('all'), _hindi_rows, _official_exam_rows):
  for row in load_rows():
   if str(row.get('id'))==str(value) or news_number(row)==str(value):return int(row['id'])
 # Public news numbers have exactly twelve digits. Other numeric inputs
 # can only be raw IDs, so do not scan the database for a hash match.
 if len(str(value))!=12:
  return int(value)
 try:
  database=db()
  try:
   matches=[int(r['id']) for r in database.conn.execute('SELECT id FROM news_items').fetchall() if news_number(dict(r))==str(value)]
   if len(matches)==1:return matches[0]
  finally:database.close()
 except (RuntimeError, PostgresError, SQLiteError):pass
 return int(value)

@app.get("/api/seo-article/<category>/<int:item_id>-<slug>")
@app.get("/<category>/<int:item_id>-<slug>")
@app.get("/api/seo-article/<category>/<int:item_id>")
@app.get("/<category>/<int:item_id>")
def seo_article(category,item_id,slug=None):
 revision=request.args.get('v','')
 if re.fullmatch(r'[0-9a-f]{40}',revision) and not _public_rate_allowed(60,60):
  return Response('Please retry shortly',status=429,headers={'Retry-After':'60','Cache-Control':'no-store'})
 category=category.lower()
 if category not in CATEGORY_SLUGS.values():
  return jsonify({"error":"not found"}),404
 item_id=_resolve_news_id(item_id)
 row=_public_row_by_id(item_id)
 if not row:
  # A feed-only deployment deliberately has no database. A miss after
  # checking the live feed and durable archive is not a database outage.
  if (os.getenv("POLITICSHUB_GITHUB_FEED_ONLY")=="1" and not hosted_enabled()
      and _snapshot_rows("all") and public_archive._load()
      and (category!="hindi" or _hindi_rows())):
   return Response('<title>Story not found</title><h1>Story not found</h1><a href="/">Latest news</a>',
                   status=404,mimetype="text/html",headers={"Cache-Control":"no-store"})
  # During a database outage, historical items absent from the bounded
  # snapshot are temporarily inaccessible, not permanently deleted.
  try:
   database=db()
   database.close()
  except (RuntimeError, PostgresError, SQLiteError):
   message=('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    '<title>Story currently unavailable — PoliticsHub.in</title><body style="font:16px/1.6 system-ui;max-width:680px;margin:8vh auto;padding:24px">'
    '<a href="/">PoliticsHub.in</a><h1>This story is temporarily unavailable</h1>'
    '<p>Our archive is temporarily unable to retrieve this article. It has not been deleted. '
    'Try again later, or browse the latest India, World and Politics news.</p>'
    '<a href="/">Back to latest news</a></body></html>')
   return Response(message,status=503,mimetype="text/html",headers={"Retry-After":"300","Cache-Control":"no-store"})
  return jsonify({"error":"not found"}),404
 canonical_path=article_path(row); requested=request.path.removeprefix("/api/seo-article")
 if requested.rstrip("/")!=canonical_path.rstrip("/"):
  target=SITE_ORIGIN+canonical_path
  if re.fullmatch(r'[0-9a-f]{40}',revision):target+='?v='+revision
  return redirect(target,code=301)
 return Response(_article_html(row),mimetype="text/html",headers={"Cache-Control":"public,max-age=60,s-maxage=180"})

@app.post("/api/admin/logout")
def logout():
 err=require_csrf()
 if err:return err
 session.clear(); return jsonify({"ok":True})

@app.get("/api/admin/me")
def me():
 if session.get('admin_user') and not recovery_session():
  err=require_admin()
  if err:return err
 return jsonify({"authenticated":bool(session.get("admin_user")),"username":session.get("admin_user"),"role":session.get("admin_role"),"permissions":getattr(g,'admin_permissions',[]),"scope":session.get('admin_scope','owner'),"read_only":recovery_session(),"expires_at":session.get('admin_expires_at'),"csrf_token":session.get("csrf_token") if session.get("admin_user") else None})


@app.get('/api/admin/workspace')
def admin_workspace():
 err=require_admin()
 if err:return err
 if not _public_rate_allowed(30,60):return jsonify({'error':'Workspace refresh limit reached. Please wait.'}),429
 started=time.monotonic(); database=None; connected=False; stats={}; settings={}; activity=[]; latest_collected=None; latest_published=None; inventory=None; operations=None; alerts=None
 try:
  database=db(); connected=True
  if not recovery_session():
   # Transfer a bounded projection, never 200 complete articles per refresh.
   fields=','.join(ADMIN_LIST_FIELDS)
   from app.editorial_access import scope_sql
   restriction,scope_args=scope_sql(database,getattr(g,'admin_policy',None),session.get('admin_user'))
   scope_where=' WHERE '+restriction if restriction else ''
   raw=database.conn.execute(f"SELECT {fields},LENGTH(COALESCE(bot_article,'')) AS article_length FROM news_items{scope_where} ORDER BY id DESC LIMIT 200",scope_args).fetchall()
   counts=database.conn.execute("SELECT COUNT(*) AS total,COALESCE(SUM(CASE WHEN status='published' THEN 1 ELSE 0 END),0) AS published,COALESCE(SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END),0) AS pending,COALESCE(SUM(CASE WHEN fact_check_status='needs_review' THEN 1 ELSE 0 END),0) AS review_needed,MAX(collected_at) AS latest_collected_at,MAX(CASE WHEN status='published' THEN COALESCE(NULLIF(published_at_site,''),published_at) END) AS latest_published_at FROM news_items"+scope_where,scope_args).fetchone()
   stats={key:int(counts[key]) for key in ('total','published','pending','review_needed')}
   latest_collected=counts['latest_collected_at']; latest_published=counts['latest_published_at']
   settings=database.get_settings()
   activity=[dict(row) for row in database.recent_activity(8)] if 'activity.read' in getattr(g,'admin_permissions',[]) else []
   rows=admin_project_rows(raw)
   inventory=source_inventory(database,where=scope_where,params=scope_args)
   if 'operations.read' in getattr(g,'admin_permissions',[]):
    try:
     operations=publication_operations(database,where=scope_where,params=scope_args)
    except Exception:
     # Optional read-only history can fail on older phone schemas; never
     # turn an otherwise working authenticated workspace into a 503.
     operations={'scope':'unavailable','error':'Private publication history unavailable'}
    try:
     alerts=newsroom_alerts(database,inventory,where=scope_where,params=scope_args)
    except Exception:
     # Older phone versions can lack the Phase 4 collector history table.
     # Fail closed rather than fabricate incident counts or expose SQL errors.
     alerts={'scope':'unavailable','status':'unavailable','note':'Private operational alerts unavailable'}
 except (DatabaseUnavailable,PostgresError):
  connected=False
 finally:
  if database:database.close()
 snapshot=not connected or recovery_session()
 if snapshot:
  snapshot_rows=sorted(_snapshot_rows(),key=_public_timestamp,reverse=True)
  rows=admin_project_rows(snapshot_rows[:200],snapshot=True)
  inventory=source_inventory(rows=snapshot_rows)
  stats={'total':None,'published':len(rows),'pending':None,'review_needed':None}
 now=datetime.now(timezone.utc)
 latest=(_public_timestamp({'published_at':latest_published}) or None) if connected and not recovery_session() else max((r['timestamp'] for r in rows if r['timestamp'] is not None),default=None)
 writable=connected and not recovery_session()
 return jsonify({'version':2,'generated_at':now.isoformat(),'mode':'snapshot' if snapshot else 'live',
   'data_origin':'hosted_database' if hosted_enabled() and writable else 'github_feed' if hosted_enabled() else 'termux_database' if writable and os.getenv('POLITICSHUB_LOCAL_ADMIN')=='1' else 'termux_github' if os.getenv("VERCEL")=="1" or os.getenv("POLITICSHUB_GITHUB_FEED_ONLY")=="1" else 'local_database',
  'access':{'username':session.get('admin_user') or 'API token','role':getattr(g,'admin_role','recovery'),'policy':getattr(g,'admin_policy',None),'permissions':getattr(g,'admin_permissions',[]),'scope':'recovery' if recovery_session() else 'owner','read_only':not writable,'expires_at':session.get('admin_expires_at')},
  'capabilities':{'publish':writable and 'news.publish' in getattr(g,'admin_permissions',[]),'settings':writable and 'settings.manage' in getattr(g,'admin_permissions',[]),'telemetry':writable and 'operations.read' in getattr(g,'admin_permissions',[]),'export':True},
  'health':{'database':'connected' if connected else 'unavailable','snapshot_available':bool(rows) if snapshot else None,
   'latest_published_at':datetime.fromtimestamp(latest,timezone.utc).isoformat() if latest else None,
   'latest_age_seconds':max(0,int(now.timestamp()-latest)) if latest else None,
   'latest_collected_at':latest_collected,
   'response_ms':round((time.monotonic()-started)*1000),'reauthenticate':connected and recovery_session()},
  'stats':stats,'settings':settings,'activity':activity,'stories':rows,
  'coverage':admin_coverage(rows),'source_inventory':inventory,
  'source_triage':source_triage(inventory),
  'newsroom_operations':operations if operations is not None else {'scope':'unavailable','note':'Private publication metrics are not available in this session.'},
  'newsroom_alerts':alerts if alerts is not None else {'scope':'unavailable','status':'unavailable','note':'Private operations access is required.'},
  'limits':{'stories':200,'coverage_scope':'loaded stories','source_inventory_scope':inventory['scope'],'refresh_seconds':60},
  'notice':(('Hosted storage is temporarily unavailable; editorial changes are paused.' if snapshot else '') if hosted_enabled() else 'Termux is the primary news database. This website reads the published GitHub feed; editorial changes happen on the phone.' if os.getenv("VERCEL")=="1" else
   'Database restored. Sign out and sign in again for owner access.' if connected and recovery_session() else
   'Database unavailable. Showing the latest public snapshot; editorial changes are paused.' if snapshot else '')})


@app.get('/api/admin/stories')
def admin_story_queue():
 err=require_admin()
 if err:return err
 if not _public_rate_allowed(60,60):return jsonify({'error':'Please wait before refreshing the queue.'}),429
 try:
  page=max(1,min(int(request.args.get('page','1')),1000))
 except ValueError:return jsonify({'error':'Invalid page'}),400
 filters={key:str(request.args.get(key,'all')).strip()[:120] for key in ('category','source','status','review')}
 if filters['status'] not in {'all','pending','published','rejected'}:return jsonify({'error':'Invalid publication status'}),400
 query=str(request.args.get('search','')).strip()[:120]
 database=db()
 try:
  ph='%s' if database._postgres else '?'; clauses=[]; params=[]
  from app.editorial_access import scope_sql
  restriction,scope_args=scope_sql(database,getattr(g,'admin_policy',None),session.get('admin_user'))
  if restriction:clauses.append(restriction);params.extend(scope_args)
  for key,column in (('category','category'),('source','source_name'),('status','status'),('review','fact_check_status')):
   if filters[key]!='all':clauses.append(f'{column}={ph}');params.append(filters[key])
  if query.isdigit():
   archived=public_archive.by_id(query)
   clauses.append(f'id={ph}'); params.append(int(archived['id']) if archived else _resolve_news_id(query))
  elif query:
   clauses.append(f'(LOWER(title) LIKE LOWER({ph}) OR LOWER(COALESCE(summary,bot_summary,\'\')) LIKE LOWER({ph}) OR LOWER(source_name) LIKE LOWER({ph}))')
   params.extend([f'%{query}%']*3)
  quality="(COALESCE(NULLIF(bot_summary,''),summary,'')='' OR COALESCE(image_url,'')='' OR COALESCE(url,'')='' OR COALESCE(bot_article,'')='' OR fact_check_status='needs_review')"
  if request.args.get('quality')=='1':clauses.append(quality)
  where=' WHERE '+' AND '.join(clauses) if clauses else ''
  sorts={'newest':'id DESC','oldest':'id ASC','views':'COALESCE(view_count,0) DESC,id DESC','quality':f'CASE WHEN {quality} THEN 1 ELSE 0 END DESC,id DESC'}
  order=sorts.get(request.args.get('sort','newest'),'id DESC')
  count=database.conn.execute('SELECT COUNT(*) AS total FROM news_items'+where,tuple(params)).fetchone()['total']
  fields=','.join(ADMIN_LIST_FIELDS)
  raw=database.conn.execute(f"SELECT {fields},LENGTH(COALESCE(bot_article,'')) AS article_length FROM news_items{where} ORDER BY {order} LIMIT {ph} OFFSET {ph}",(*params,25,(page-1)*25)).fetchall()
  projected=admin_project_rows(raw)
  if not projected and query.isdigit() and page==1:
   archived=public_archive.by_id(query)
   if archived and not database.archive_overrides([archived]) and not restriction:
    projected=admin_project_rows([archived],snapshot=True)
    projected[0]['archived']=True; count=1
  return jsonify({'stories':projected,'total':int(count),'page':page,'page_size':25,'mode':'live'})
 finally:database.close()

@app.get("/api/health")
def health():
 # Public liveness reveals no storage, provider, queue or diagnostic details.
 # Full system checks belong to the authenticated Admin Room.
 available=bool(_snapshot_rows("all"))
 return jsonify({"ok":available}),(200 if available else 503)


@app.get("/api/maharashtra")
def maharashtra_public_feed():
 from api.maharashtra_feed import get_feed
 try:
  data=get_feed(request.args.get('lang','mr'))
  from app.commons_photos import article_photo
  data={**data,"items":[{**item,**(article_photo({**item,"category":"maharashtra"}) or {})} for item in data.get("items",[])]}
  response=jsonify(data)
  # The published RSS headlines are refreshed at most once per 20 minutes.
  ttl=60 if data.get('status') in {'stale','unavailable'} else 1200
  response.headers["Cache-Control"]=f"public, max-age=0, s-maxage={ttl}, stale-while-revalidate=60"
  return response
 except Exception:
  return jsonify({"items":[],"sources":{},"status":"unavailable","refresh_minutes":20}),503

@app.get("/api/hindi-feed")
def public_hindi_feed():
 rows=_rank_public(_hindi_rows())[:120]
 response=jsonify([_with_article_photo(row) for row in rows])
 response.headers["Cache-Control"]="public, max-age=60, s-maxage=300"
 return response

@app.get('/api/news/version')
def public_publication_version():
 if not _public_rate_allowed(90,60):return jsonify({'error':'Please retry shortly'}),429
 if hosted_enabled():
  database=None
  try:
   database=db()
   from app.hosted_publication import version
   return jsonify({'version':version(database)}),200,{'Cache-Control':'no-store'}
  except (DatabaseUnavailable,PostgresError):
   return jsonify({'version':None}),200,{'Cache-Control':'no-store'}
  finally:
   if database:database.close()
 from app.live_publication import enabled,signed_read
 if enabled():
  try:
   data,status=signed_read('/api/phone-public/version')
   if status==200:return jsonify({'version':data.get('publication_version')}),200,{'Cache-Control':'no-store'}
  except Exception:pass
 return jsonify({'version':None}),200,{'Cache-Control':'no-store'}

@app.get("/api/news")
@app.get("/api/admin/news")
def news():
 if request.path.startswith('/api/admin/'):
  err=require_admin()
  if err:return err
 if not _public_rate_allowed():return jsonify({"error":"rate limit exceeded"}),429
 category=request.args.get("category","all").lower().strip(); status=request.args.get("status","published"); review=request.args.get("review_status","all"); search=request.args.get("search"); compact=request.args.get("compact","0")=="1"
 if category!="all" and category not in {"general","india","world","politics","business","technology","sports","entertainment","science","health","hindi"}:return jsonify({"error":"invalid category"}),400
 if search is not None: search=str(search).strip()[:120]
 try:limit=min(max(int(request.args.get("limit","200")),1),200)
 except ValueError:limit=100
 if not admin_ok():status,review="published","all"
 if hosted_enabled() and request.path=='/api/news':
  records=_hosted_snapshot_rows()
  records=[row for row in records if _matches_public_desk(row,category)]
  if search:records=matching_news(records,search)
  payload=rows_json(_rank_public(records,threshold=0.78)[:limit],compact=compact)
  for item in payload:
   for key in ('article','bot_article','bot_summary'):item.pop(key,None)
  response=jsonify(payload)
  response.headers['X-News-Mode']='live'
  response.headers['Cache-Control']='public, max-age=0, s-maxage=5, stale-while-revalidate=5'
  return response
 try:database=db()
 except Exception:
  # When the database is unavailable, publish only a valid saved snapshot.
  rows=_snapshot_rows(category,search)
  # A category or search can have zero matches while the snapshot is healthy.
  if not rows and not _snapshot_rows("all"):
   return jsonify({"error":"news backend unavailable"}),503
  rows=_rank_public(rows,threshold=0.78)
  if not admin_ok():rows=[row for row in rows if _matches_public_desk(row,category)]
  payload=rows_json(rows[:limit],compact=compact)
  if not admin_ok():
   for item in payload:
    for key in ("article","bot_article","bot_summary"):item.pop(key,None)
  response=jsonify(payload)
  response.headers["X-News-Mode"]="snapshot"
  response.headers["Cache-Control"]="public, max-age=5, s-maxage=10, stale-while-revalidate=15"
  return response
 try:
  public_listing=not admin_ok()
  if public_listing:
   # Listing cards never need the full editorial article/AI fields.
   records=database.latest_public(max(limit*6,limit),"all" if category in ("india","entertainment","politics") else category,search)
  else:
   records=database.latest(max(limit*6,limit),"all" if category in ("india","entertainment") else category,status,search,review)
  if getattr(g,'admin_policy',None):
   from app.editorial_access import allowed_story
   records=[row for row in records if allowed_story(database,row['id'],g.admin_policy,session.get('admin_user'))]
  rows=_rank_public(records,threshold=0.78)
  rows=[x for x in rows if (_matches_public_desk(x,category) if public_listing else (category=="all" or x.get("category")==category))]
  # A healthy database is authoritative; never resurrect removed stories.
  payload=rows_json(rows[:limit],compact=compact)
  if public_listing:
   for item in payload:
    for key in ('article','bot_article','bot_summary'):item.pop(key,None)
  response=jsonify(payload)
  # Public news is refreshed by a 30-minute collection cadence. CDN caching
  # avoids waking a free-tier Postgres compute on every visitor refresh.
  # Admin API responses remain uncacheable through the after_request policy.
  if not admin_ok() and status=="published" and not search:
   response.headers["Cache-Control"]="public, max-age=30, s-maxage=600, stale-while-revalidate=300"
  return response
 finally:database.close()

@app.get('/api/library')
def public_library_counts():
 from app.library import counts
 result=counts(public_archive.rows(),_snapshot_rows('all'),_hindi_rows(),_official_exam_rows(),_discovery_row)
 result['checked_at']=datetime.now(timezone.utc).isoformat()
 return jsonify(result),200,{'Cache-Control':'public,max-age=60,s-maxage=300'}

@app.get('/library/')
def public_library_page():return send_from_directory(app.static_folder,'library/index.html')

@app.get('/topics/', strict_slashes=False)
def public_topics_page():return send_from_directory(app.static_folder,'topics/index.html')

@app.get('/exams/')
def official_exams_page():return send_from_directory(app.static_folder,'exams/index.html')

@app.get('/api/exams')
def official_exams_api():
 payload=_official_exam_payload()
 if payload is None:return jsonify({'items':[],'sources':[],'notice':'Official notice collection has not completed.'}),503
 return jsonify(payload),200,{'Cache-Control':'public,max-age=60,s-maxage=300'}

@app.get("/api/search")
def public_search():
 if not _public_rate_allowed():return jsonify({"error":"rate limit exceeded"}),429
 q=str(request.args.get("q","")).strip()[:120]
 if len(q)<2:return jsonify([])
 try:
  limit=min(max(int(request.args.get("limit","30")),1),50)
  offset=max(int(request.args.get("offset","0")),0)
 except ValueError:return jsonify({"error":"Invalid search pagination"}),400
 category=str(request.args.get("category","all")).lower()
 if category not in {"all","india","world","politics","hindi","maharashtra"}:
  return jsonify({"error":"Invalid search category"}),400
 if offset>100000:return jsonify({"error":"Search offset is too large"}),400
 source=str(request.args.get("source","")).strip()[:120].casefold()
 period=str(request.args.get("period","all"))
 if period not in {"all","day","week","month"}:return jsonify({"error":"Invalid search period"}),400
 cutoff=time.time()-{"day":1,"week":7,"month":30}[period]*86400 if period!="all" else 0
 database=None
 overlay_applied=False
 try:
  database=db()
  if hosted_enabled():
   from app.hosted_publication import overlay
   rows=overlay(database,_archive_rows(search=q)+_snapshot_rows('all',q)+matching_news(_hindi_rows()+_official_exam_rows(),q))
   rows=matching_news(rows,q)
   overlay_applied=True
  else:rows=[dict(row) for row in database.search_public(q)]+_archive_rows(database,q)
 except RuntimeError:
  rows=_snapshot_rows("all",q)+_archive_rows(search=q)
 finally:
  if database is not None:database.close()
 if not overlay_applied:rows+=matching_news(_hindi_rows()+_official_exam_rows(),q)
 # Deduplicate identities, not similar headlines across different news dates.
 unique=[]; ids=set(); urls=set()
 for row in rows:
  if str(row["id"]) in ids or row.get("url") in urls:continue
  ids.add(str(row["id"])); urls.add(row.get("url"))
  row["category"]=normalize_category(row.get("category"),row.get("title"),row.get("bot_summary") or row.get("summary"))
  if category!="all" and not _matches_public_desk(row,category):continue
  if source and str(row.get("source_name") or row.get("source") or "").casefold()!=source:continue
  if cutoff and _public_timestamp(row)<cutoff:continue
  unique.append(row)
 unique.sort(key=lambda row:(search_relevance(row,q),public_archive.timestamp(row),int(row["id"])),reverse=True)
 payload=rows_json(unique[offset:offset+limit])
 if not admin_ok():
  for item in payload:
   for key in ("article","bot_article","bot_summary"):item.pop(key,None)
 response=jsonify(payload)
 response.headers["X-Search-Total"]=str(len(unique))
 response.headers["Cache-Control"]="public, max-age=0, s-maxage=30, stale-while-revalidate=30"
 return response

@app.get('/data/', strict_slashes=False)
@app.get('/api/data-desk')
def public_data_desk():
 from app.data_desk import page
 return Response(page(SITE_ORIGIN),mimetype='text/html',headers={'Cache-Control':'public,max-age=60,s-maxage=300'})

@app.get('/api/data-desk/cards')
def public_data_cards():
 from app.data_desk import highlights
 return jsonify({'html':highlights()}),200,{'Cache-Control':'public,max-age=60,s-maxage=300'}

@app.get('/api/article-visuals/<int:item_id>')
def article_visual_data(item_id):
 # Reviewed registry figures remain available; other figures are derived only
 # from the corresponding published article through the existing public reader.
 from app.article_visuals import for_article,render
 if not _public_rate_allowed():return jsonify({'error':'rate limit exceeded'}),429
 known=for_article(item_id)
 if known:return jsonify({'html':render(known)}),200,{'Cache-Control':'public,max-age=60,s-maxage=300'}
 # Resolve through the existing public article path, including hosted/archive
 # overlays. Never cache a private editor's pending story as public chart HTML.
 response=app.make_response(article(item_id))
 row=response.get_json(silent=True) if response.status_code==200 else None
 from app.story_visuals import render as render_story_visuals
 visual=render_story_visuals(row) if isinstance(row,dict) and row.get('status')=='published' else ''
 return jsonify({'html':visual}),200,{'Cache-Control':'private,no-store'}

def _figure_csv_response(content, identity):
 # Both callers derive the filename from a validated registry ID or integer.
 filename='politicshub-'+re.sub(r'[^a-zA-Z0-9-]','',str(identity))[:100]+'.csv'
 return Response(content,mimetype='text/csv',headers={
  'Content-Disposition':'attachment; filename="'+filename+'"',
  'Cache-Control':'private,no-store',
  'X-Robots-Tag':'noindex',
 })

@app.get('/api/data-desk/<dataset_id>/csv')
def download_reviewed_figures(dataset_id):
 from app.article_visuals import catalog
 from app.figure_downloads import dataset_csv
 if not _public_rate_allowed():return jsonify({'error':'rate limit exceeded'}),429
 data=next((entry for entry in catalog() if entry['id']==dataset_id),None)
 if not data:return jsonify({'error':'figures not found'}),404
 return _figure_csv_response(dataset_csv(data),dataset_id)

@app.get('/api/article-visuals/<int:item_id>/csv')
def download_article_figures(item_id):
 from app.article_visuals import for_article
 from app.figure_downloads import article_csv,dataset_csv
 if not _public_rate_allowed():return jsonify({'error':'rate limit exceeded'}),429
 known=for_article(item_id)
 if known:return _figure_csv_response(dataset_csv(known),known['id'])
 response=app.make_response(article(item_id))
 if response.status_code!=200:return response
 row=response.get_json(silent=True)
 if not isinstance(row,dict) or row.get('status')!='published':return jsonify({'error':'figures not found'}),404
 content=article_csv(row,SITE_ORIGIN+article_path(row))
 if content is None:return jsonify({'error':'figures not found'}),404
 return _figure_csv_response(content,item_id)

@app.get("/api/trending")
def trending():
 if not _public_rate_allowed():return jsonify({"error":"rate limit exceeded"}),429
 try:limit=min(max(int(request.args.get("limit","10")),1),30)
 except ValueError:limit=10
 if hosted_enabled():
  rows=[row for row in _hosted_snapshot_rows() if int(row.get('view_count') or 0)>0]
  rows.sort(key=lambda row:int(row.get('view_count') or 0),reverse=True)
  return jsonify(rows_json(rows[:limit]))
 try:database=db()
 except RuntimeError:
  # Counts and breaking alerts cannot be reconstructed faithfully from an
  # archived snapshot; return an explicit empty fallback, not stale live claims.
  if not _snapshot_rows():return jsonify({"error":"news backend unavailable"}),503
  response=jsonify([])
  response.headers["X-News-Mode"]="snapshot"
  response.headers["Cache-Control"]="no-store"
  return response
 try:return jsonify(rows_json([dict(row) for row in database.trending(limit)]))
 finally:database.close()

@app.get("/api/breaking")
def breaking():
 if not _public_rate_allowed():return jsonify({"error":"rate limit exceeded"}),429
 if hosted_enabled():
  rows=_rank_public(_hosted_snapshot_rows())
  return jsonify(rows_json([row for row in rows if row.get('is_breaking')][:12]))
 try:database=db()
 except RuntimeError:
  # Counts and breaking alerts cannot be reconstructed faithfully from an
  # archived snapshot; return an explicit empty fallback, not stale live claims.
  if not _snapshot_rows():return jsonify({"error":"news backend unavailable"}),503
  response=jsonify([])
  response.headers["X-News-Mode"]="snapshot"
  response.headers["Cache-Control"]="no-store"
  return response
 try:
  rows=_rank_public(database.latest_public(100,"all"))
  return jsonify(rows_json([r for r in rows if r.get("is_breaking")][:12]))
 finally:database.close()

@app.post("/api/news/<int:item_id>/view")
def article_view(item_id):
 if not _public_rate_allowed(60,60):return jsonify({"error":"rate limit exceeded"}),429
 try:database=db()
 except RuntimeError:return jsonify({"ok":False,"tracked":False}),200
 try:
  # Canonical story URLs use a stable public number, not the database row ID.
  # Resolve this compatibility identity before touching local view counters.
  internal_id=_resolve_news_id(item_id) if item_id>=100_000_000_000 else item_id
  if not database.increment_view(internal_id):return jsonify({"error":"not found"}),404
  return jsonify({"ok":True,"tracked":True})
 finally:database.close()

@app.get("/api/news/<int:item_id>")
def article(item_id):
 if not _public_rate_allowed(120,60):return jsonify({"error":"rate limit exceeded"}),429
 from app.live_publication import lookup
 handled,live=lookup(item_id)
 if handled:return (jsonify(_publicize(live)),200) if live else (jsonify({"error":"not found"}),404)
 item_id=_resolve_news_id(item_id)
 if hosted_enabled():
  row=_hosted_article_row(item_id)
  return (jsonify(_publicize(row)),200) if row else (jsonify({'error':'not found'}),404)
 try:
  database=db()
  try:
   row=database.get_by_id(item_id,"all")
   if row:
    return jsonify(_publicize(row)) if row["status"]=="published" or admin_ok() else (jsonify({"error":"not found"}),404)
   hindi=next((x for x in _hindi_rows() if str(x.get("id"))==str(item_id)),None)
   if hindi:return jsonify(_publicize(hindi))
   saved=_archive_row(item_id,database) or _snapshot_article(item_id,database)
   if saved:return jsonify(_publicize(saved))
   return jsonify({"error":"not found"}),404
  finally:database.close()
 except (RuntimeError, PostgresError, SQLiteError):
  snapshot=_snapshot_article(item_id)
  if not snapshot:
   # Hindi and exam listings have their own validated published feeds.
   snapshot=next((x for x in _official_exam_rows()+_hindi_rows() if str(x.get("id"))==str(item_id)),None)
  if snapshot:return jsonify(_publicize(snapshot))
  if os.getenv("VERCEL")=="1" or os.getenv("POLITICSHUB_GITHUB_FEED_ONLY")=="1":
   from app.reviewed_delivery import reviewed_article
   reviewed=reviewed_article(app.static_folder,item_id)
   if reviewed:return jsonify(_publicize(reviewed))
  archived=_archive_row(item_id)
  if archived:return jsonify(_publicize(archived))
  proxied=_proxy_public("/api/news/"+str(item_id))
  return proxied or (jsonify({"error":"news backend unavailable"}),503)


@app.get("/api/stats")
def stats():
 err=require_admin()
 if err:return err
 database=db()
 try:
  settings=database.get_settings()
  return jsonify({"total":database.count(),"pending":database.count_status("pending"),"review_needed":database.count_status("published","needs_review"),"published":database.count_status("published"),"website_enabled":settings.get("website_enabled","true")=="true"})
 finally:database.close()


@app.get("/api/admin/content-quality")
def admin_content_quality():
 err=require_admin()
 if err:return err
 from app.public_quality import quality_report
 # A non-invasive audit of the current public feeds; no editor draft text is returned.
 report=quality_report(_snapshot_rows("all"),_official_exam_payload())
 return jsonify(report),200,{"Cache-Control":"private,no-store"}

@app.get("/api/admin/dashboard")
def admin_dashboard():
 err=require_admin()
 if err:return err
 database=db()
 try:
  settings=database.get_settings()
  return jsonify({"settings":settings,"stats":{"total":database.count(),"pending":database.count_status("pending"),"review_needed":database.count_status("published","needs_review"),"published":database.count_status("published"),"website_enabled":settings.get("website_enabled","true")=="true"},"activity":rows_json(database.recent_activity(20))})
 finally:database.close()

@app.get("/api/admin/health")
def admin_health():
 err=require_admin()
 if err:return err
 database=db()
 try:return jsonify({"ok":True,"database":"connected","website_enabled":database.get_settings().get("website_enabled","true")=="true","news_count":database.count()})
 finally:database.close()

@app.get("/api/admin/activity")
def admin_activity():
 err=require_admin()
 if err:return err
 database=db()
 try:return jsonify([dict(r) for r in database.recent_activity(request.args.get("limit",50))])
 finally:database.close()


@app.get("/api/admin/live")
def admin_live():
 err=require_admin()
 if err:return err
 database=db()
 try:
  ensure_advanced_schema(database)
  return jsonify(live_dashboard(database))
 finally: database.close()

@app.get("/api/admin/upgrade")
def admin_upgrade():
 err=require_admin()
 if err:return err
 database=db()
 try:
  ensure_upgrade_schema(database)
  snapshot=admin_snapshot(database)
  event_id=str(request.args.get("event_id","")).strip()
  if event_id:
   snapshot["event_timeline"]=event_timeline(database,event_id)
  else:
   snapshot["event_timeline"]=[]
  return jsonify(snapshot)
 finally: database.close()

@app.get("/api/admin/history")
def admin_history():
 err=require_admin()
 if err:return err
 try: days=max(1,min(int(request.args.get("days","30")),365))
 except ValueError: days=30
 database=db()
 try:
  ensure_upgrade_schema(database)
  return jsonify(historical_analytics(database,days))
 finally: database.close()

@app.get("/api/admin/report")
def admin_detailed_report():
 err=require_admin()
 if err:return err
 try: days=max(1,min(int(request.args.get("days","7")),90))
 except ValueError: days=7
 database=db()
 try:
  payload=detailed_report(database,days)
  payload["generated_at"]=datetime.now(timezone.utc).isoformat()
  return jsonify(payload)
 finally: database.close()

@app.post("/api/admin/verification/<int:item_id>")
def admin_verify(item_id):
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 body=request.get_json(silent=True) or {}
 database=db()
 try:
  classification=record_verification(database,item_id,int(body.get("source_count",0)),body.get("source_names") or [],body.get("conflicts") or [])
  audit_stage(database,item_id,"VERIFICATION","completed",{"classification":classification})
  return jsonify({"ok":True,"classification":classification})
 finally: database.close()

@app.get("/api/admin/operations")
def admin_operations():
 err=require_admin()
 if err:return err
 database=db()
 try:
  # A dashboard refresh is a read, not a completed reporting-agent task.
  # Collection workers own clustering and the actual task telemetry.
  ops=phase_analytics(database,7)
  recent_errors=[dict(r) for r in database.conn.execute("SELECT agent_id,operation,error,started_at FROM ph_agent_runs WHERE status='failed' ORDER BY id DESC LIMIT 20").fetchall() if r["agent_id"] in AGENTS]
  clusters=cluster_summary(database)
  coverage=database.published_coverage()
  published=coverage["published"]
  with_article=coverage["with_article"]
  images=coverage["with_image"]
  ops["content_quality"]={"published":published,"with_article":with_article,"article_coverage_percent":round(with_article/published*100,1) if published else None,"with_image":images,"image_coverage_percent":round(images/published*100,1) if published else None,"cluster_count":len(clusters)}
  ops["recent_errors"]=recent_errors
  return jsonify(ops)
 finally:database.close()

@app.get("/api/admin/operations.pdf")
def admin_operations_pdf():
 err=require_admin()
 if err:return err
 database=db()
 try:
  pdf=operations_pdf(database,7)
  from flask import Response
  return Response(pdf,mimetype="application/pdf",headers={"Content-Disposition":"attachment; filename=politicshub-operations-report.pdf","Cache-Control":"no-store"})
 finally:database.close()

@app.post("/api/admin/training")
def admin_training():
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 body=request.get_json(silent=True) or {}
 agent_id=str(body.get("agent_id","")).strip()
 notes=str(body.get("notes","")).strip()
 if not agent_id or agent_id not in __import__("app.phase_system",fromlist=["AGENTS"]).AGENTS:return jsonify({"error":"unknown agent"}),400
 database=db()
 try:
  with __import__("app.phase_system",fromlist=["run"]).run(database,"hr","record_training",metadata={"agent_id":agent_id}):
   train_agent(database,agent_id,str(body.get("event_type") or "knowledge_update"),notes)
  log_admin(database,"agent.training",None,agent_id)
  return jsonify({"ok":True,"agent_id":agent_id})
 finally:database.close()

@app.get("/api/admin/settings")
def admin_settings():
 err=require_admin()
 if err:return err
 database=db()
 try:return jsonify(database.get_settings())
 finally:database.close()

@app.post("/api/admin/settings")
def save_settings():
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 body=request.get_json(silent=True)
 if not isinstance(body,dict) or set(body)-{"website_enabled"}:return jsonify({"error":"Unsupported settings"}),400
 values={}
 if "website_enabled" in body:
  if not isinstance(body["website_enabled"],bool):return jsonify({"error":"website_enabled must be a boolean"}),400
  values["website_enabled"]="true" if body["website_enabled"] else "false"
 database=db()
 try:
  database.set_settings(values)
  log_admin(database,"settings.update",None,",".join(values))
  return jsonify({"ok":True,"settings":database.get_settings()})
 finally:database.close()

def change(item_id,status=None,**extra):
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 if status=="published":return _verify_and_publish(item_id)
 database=db()
 try:
  fields=dict(extra)
  existing=database.get_by_id(item_id)
  if not existing:return jsonify({'error':'story not found'}),404
  if status is not None:fields["status"]=status
  database.update(item_id,**fields)
  log_admin(database,"news.update",item_id,",".join(fields.keys()))
  return jsonify({"ok":True,**fields})
 finally:database.close()


def _verify_and_publish(item_id):
 """An authenticated editor's Verify action is the publication decision.

 No corroboration/originality is inferred from the click. Source briefs remain
 readable without ads, and source timestamps are never refreshed to make old
 reporting look new. Row locking makes approval+publication one durable action.
 """
 data=request.get_json(silent=True) or {}
 expected=request.headers.get("If-Match","").strip('"') or str(data.get("revision") or "")
 database=db()
 changed=False
 try:
  ph="%s" if database._postgres else "?"
  with database.conn.transaction() if database._postgres else database.conn:
   if not database._postgres:database.conn.execute("BEGIN IMMEDIATE")
   lock=" FOR UPDATE" if database._postgres else ""
   row=database.conn.execute("SELECT * FROM news_items WHERE id="+ph+lock,(item_id,)).fetchone()
   if not row:return jsonify({"error":"Story not found"}),404
   current=dict(row)
   if expected and expected!=editorial_revision(current):
    return jsonify({"error":"This story changed. Refresh the story before verifying.","code":"story_changed"}),409
   if (current.get("status")!="published" or not current.get("approved_at")
       or current.get("fact_check_status")!="reviewed"):
    title=str(current.get("title") or "").strip()
    summary=str(current.get("bot_summary") or current.get("summary") or "").strip()
    article=str(current.get("bot_article") or current.get("article") or summary).strip()
    source_url=str(current.get("url") or "").strip()
    try:
     parsed=urlsplit(source_url)
     public_url=parsed.scheme=="https" and bool(parsed.hostname) and not parsed.username and not parsed.password
    except ValueError:public_url=False
    from app.live_publication import source_withheld
    if source_withheld(source_url):return jsonify({"error":"This source is under editorial review and cannot be republished. Use a current reporting source.","code":"source_withheld"}),409
    if not current.get("public_source") or not public_url:
     return jsonify({"error":"A public HTTPS source is required before publication.","code":"source_unavailable"}),409
    if not title or not plain_source_text(article):
     return jsonify({"error":"No readable story text is available. Process or edit this story first.","code":"content_unavailable"}),409
    # Match the public export contract without inventing source copy. A
    # missing excerpt uses existing article text; missing credit uses its host.
    if len(title)>500:return jsonify({"error":"Headline must be at most 500 characters","code":"headline_too_long"}),409
    summary=plain_source_text(summary or article)[:6000].strip()
    source_name=str(current.get("source_name") or "").strip() or parsed.hostname
    from scripts.mobile_editorial_approve import parse_published
    original=None
    for value in (current.get("published_at"),current.get("published_at_site")):
     original=parse_published(value)
     if original is None and value:
      try:
       legacy=datetime.fromisoformat(str(value).replace("Z","+00:00"))
       original=legacy.replace(tzinfo=legacy.tzinfo or timezone.utc)
      except (ValueError,TypeError):pass
     if original is not None:break
    stamp=datetime.now(timezone.utc)
    if original and original>stamp+timedelta(minutes=30):
     return jsonify({"error":"The source publication time is in the future. Correct it before publishing.","code":"future_source_date"}),409
    # Existing full-copy editorial evidence is preserved only when it still
    # matches this copy. A normal Verify click never manufactures such proof.
    from app.monetization import is_monetizable
    genuine_review=is_monetizable(dict(current,status="published"))
    notes=(current.get("fact_check_notes") if genuine_review else
      "Editor approved publication in the Admin Room. Independent corroboration and originality were not recorded by this action.")
    approved=current.get("approved_at") if genuine_review else stamp.isoformat()
    published=(original.isoformat() if original else current.get("published_at_site") or stamp.isoformat())
    database.conn.execute(
     f"UPDATE news_items SET status={ph},fact_check_status={ph},fact_check_notes={ph},approved_at={ph},published_at_site={ph},bot_summary={ph},bot_article={ph},source_name={ph} WHERE id={ph}",
     ("published","reviewed",notes,approved,published,summary,article,source_name,item_id))
    database.conn.execute(
     "INSERT INTO admin_activity (username,action,item_id,details,created_at) VALUES ("+",".join([ph]*5)+")",
     (session.get("admin_user") or "API token","news.verify_publish",item_id,"Editor verified and published this story in one action",stamp.isoformat()))
    current.update(status="published",fact_check_status="reviewed",fact_check_notes=notes,
      approved_at=approved,published_at_site=published,bot_summary=summary,bot_article=article,source_name=source_name)
    changed=True
  telemetry_recorded=None
  if changed:
   try:
    from app.advanced_system import record_editorial_publication
    record_editorial_publication(database,current)
    telemetry_recorded=True
   except Exception as exc:
    # Metrics cannot undo the already-committed editorial decision.
    print("Editorial publication telemetry unavailable: "+type(exc).__name__)
    telemetry_recorded=False
  try:
   from app.phone_publication import deliver_publication
   delivery=deliver_publication(item_id,database=database)
  except Exception as exc:
   print("Publication delivery unavailable: "+type(exc).__name__)
   delivery={"state":"failed","code":"delivery_unavailable"}
  return jsonify({"ok":True,"id":item_id,"status":"published","fact_check_status":current.get("fact_check_status"),
    "changed":changed,"url":SITE_ORIGIN+article_path(current),"telemetry_recorded":telemetry_recorded,"public_delivery":delivery})
 finally:database.close()


@app.post("/api/news/<int:item_id>/approve")
def approve(item_id):
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 return _verify_and_publish(item_id)

@app.post("/api/news/<int:item_id>/reject")
def reject(item_id):return change(item_id,status="rejected")

@app.post("/api/news/<int:item_id>/publish")
def publish(item_id):
 # Compatibility for an already-open Admin Room using the previous endpoint.
 return approve(item_id)

@app.get('/api/admin/archive/search')
def search_archived_story():
 if not session.get('admin_user'):return jsonify({'error':'Sign in required'}),401
 if not recovery_session():
  err=require_admin()
  if err:return err
 number=str(request.args.get('number','')).strip()
 row=public_archive.by_id(number) if number.isdigit() else None
 rows=admin_project_rows([row],snapshot=True) if row else []
 if rows:rows[0]['archived']=True
 return jsonify({'stories':rows,'total':len(rows)})

@app.post('/api/admin/archive/restore')
def restore_archived_story():
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 if getattr(g,'admin_policy',None) and (getattr(g,'admin_policy')['categories'] or getattr(g,'admin_policy').get('own_only')):
  return jsonify({'error':'Archive restoration requires unrestricted owner access'}),403
 body=request.get_json(silent=True) or {}
 row=public_archive.by_id(str(body.get('number','')))
 if not row:return jsonify({'error':'Archived story not found'}),404
 database=db()
 try:
  existing=database.archive_overrides([row])
  if existing:return jsonify({'error':'A live version already exists; search its number instead'}),409
  from app.normalize import normalize_url,fingerprint
  normalized=normalize_url(row['url']); url_hash,title_hash=fingerprint(normalized,row['title'])
  record={key:row.get(key) for key in public_archive.FIELDS if key not in {'image_license_url','legacy_ids','news_number','phone_public_id','canonical_public_id','editorial_featured','editorial_featured_at'}}
  record.update(normalized_url=normalized,url_hash=url_hash,title_hash=title_hash,
   collected_at=datetime.now(timezone.utc).isoformat(),status='published',fact_check_status='pending',external_id='archive-restored:'+str(row['id']))
  ph='%s' if database._postgres else '?'
  database.conn.execute('INSERT INTO news_items ('+','.join(record)+') VALUES ('+','.join([ph]*len(record))+')',tuple(record.values()))
  if not database._postgres:database.conn.commit()
  log_admin(database,'archive.restore',row['id'],'Restored public copy for editing; no verification inferred')
  return jsonify({'ok':True,'id':row['id'],'news_number':news_number(row)})
 finally:database.close()

@app.post("/api/admin/news/create")
def create_manual_story():
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 body=request.get_json(silent=True)
 if not isinstance(body,dict):return jsonify({"error":"JSON body required"}),400
 publish_now=body.get("publish_now") is True
 if publish_now and "news.publish" not in getattr(g,"admin_permissions",[]):return jsonify({"error":"Your role cannot publish stories."}),403
 title=str(body.get("title") or "").strip()
 summary=str(body.get("summary") or "").strip()
 article=str(body.get("article") or "").strip()
 category=str(body.get("category") or "india").lower().strip()
 original=str(body.get("source_url") or "").strip()
 source=str(body.get("source_name") or "PoliticsHub Editorial").strip()
 image=str(body.get("image_url") or "").strip()
 image_license=str(body.get("image_license") or "").strip().lower()
 image_credit=str(body.get("image_credit") or "").strip()
 if not 20<=len(title)<=250 or not 60<=len(summary)<=1800 or not 600<=len(article)<=50000:
  return jsonify({"error":"Headline 20-250 chars, summary 60-1800 chars and article 600-50000 chars required"}),400
 if category not in {"india","world","politics","maharashtra","hindi","general"}:
  return jsonify({"error":"Select a supported news desk"}),400
 from urllib.parse import urlsplit
 src=urlsplit(original)
 if src.scheme!="https" or not src.hostname or src.username or len(original)>2000 or not public_http_url(original):
  return jsonify({"error":"A valid HTTPS reporting/source URL is required"}),400
 if image:
  parsed=urlsplit(image)
  if parsed.scheme!="https" or not parsed.hostname or parsed.username or len(image)>2000:
   return jsonify({"error":"Image must be an HTTPS URL"}),400
  if image_license not in {"cc0","pdm","rights-owned","licensed"}:
   return jsonify({"error":"Specify image rights before using an image"}),400
  if not image_credit:return jsonify({"error":"Image credit is required"}),400
 if len(source)>160:return jsonify({"error":"Source name too long"}),400
 import uuid
 from app.normalize import normalize_url,fingerprint
 now=datetime.now(timezone.utc).isoformat()
 reference=normalize_url(original)
 unique=str(uuid.uuid4())
 normalized=reference+"#manual-"+unique
 url_hash,title_hash=fingerprint(normalized,title)
 # Manual articles have their own identity even when they cite the same report.
 # fingerprint() normalizes away fragments, so hash the manual UUID explicitly.
 import hashlib
 url_hash=hashlib.sha256(normalized.encode()).hexdigest()
 database=db()
 try:
  ph="%s" if database._postgres else "?"
  keys=("source_name","source_type","title","url","normalized_url",
        "published_at","summary","external_id","url_hash","title_hash",
        "collected_at","category","image_url","public_source","bot_summary",
        "bot_article","image_source","image_license","image_credit","image_source_url",
        "fact_check_status","status")
  policy=getattr(g,"admin_policy",None)
  if policy and policy["categories"] and category not in policy["categories"]:return jsonify({"error":"That desk is outside your assigned access."}),403
  params=(source,"manual",title,original,normalized,now,summary,
          "manual-"+unique,url_hash,title_hash,now,category,image,1,summary,
          article,"article-source" if image else "",image_license,image_credit,
          image if image else "","pending","pending")
  from app.manual_requests import reserve,complete
  try:
   with database.conn.transaction() if database._postgres else database.conn:
    request_key,existing_item=reserve(database,session.get('admin_user') or 'API administrator',body)
    if existing_item:
     from app.editorial_access import allowed_story
     if not allowed_story(database,existing_item,getattr(g,'admin_policy',None),session.get('admin_user')):return jsonify({'error':'This story is outside your current assignment.'}),403
     item_id=existing_item
    else:
     if database._postgres:
      result=database.conn.execute(
       "INSERT INTO news_items ("+",".join(keys)+") VALUES ("
       +",".join([ph]*len(keys))+") RETURNING id",params)
      item_id=result.fetchone()["id"]
     else:
      result=database.conn.execute(
       "INSERT INTO news_items ("+",".join(keys)+") VALUES ("
       +",".join([ph]*len(keys))+")",params)
      item_id=result.lastrowid
     database.conn.execute(
      "INSERT INTO admin_activity (username,action,item_id,details,created_at) VALUES ("
      +",".join([ph]*5)+")",
      (session.get("admin_user"),"news.manual.create",item_id,"Manual editorial draft created, verification pending",now))
     from app.editorial_access import assign_story
     assign_story(database,item_id,session.get("admin_user"),commit=False)
     complete(database,session.get('admin_user') or 'API administrator',request_key,item_id)
  except ValueError as error:return jsonify({'error':str(error)}),409
  if publish_now:
   database.close();database=None
   result=_verify_and_publish(item_id)
   if isinstance(result,Response):result.status_code=201
   return result
  return jsonify({"ok":True,"id":item_id,"status":"pending","message":"Draft saved. Verify and approve before publishing."}),201
 finally:
  if database:database.close()


@app.post("/api/news/<int:item_id>/edit")
def edit_news(item_id):
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 body=request.get_json(silent=True) or {}; fields={k:str(body[k] or "").strip() for k in ("title","summary","category","image_url","image_source","image_license","image_credit","image_source_url","image_license_url","bot_summary","bot_article") if k in body}
 if not fields:return jsonify({"error":"no editable fields supplied"}),400
 policy=getattr(g,"admin_policy",None)
 if policy and policy["categories"] and fields.get("category") and fields["category"] not in policy["categories"]:return jsonify({"error":"That desk is outside your assigned access."}),403
 if "title" in fields and not fields["title"]:return jsonify({"error":"title cannot be empty"}),400
 if 'title' in fields and len(fields['title'])>500:return jsonify({'error':'Headline must be at most 500 characters'}),400
 if any(len(fields.get(key,''))>6000 for key in ('summary','bot_summary')):return jsonify({'error':'Summary must be at most 6000 characters'}),400
 if 'category' in fields and fields['category'] not in {'general','india','world','politics','business','technology','sports','entertainment','science','health','hindi','maharashtra'}:
  return jsonify({'error':'Invalid editorial desk'}),400
 database=db()
 try:
  existing=database.get_by_id(item_id)
  if not existing:return jsonify({'error':'story not found'}),404
  if any(key in fields for key in ("image_url","image_source","image_license","image_credit","image_source_url","image_license_url")):
   proposed={**dict(existing),**fields}
   image_url=str(proposed.get("image_url") or "").strip()
   if image_url:
    from urllib.parse import urlsplit
    parsed=urlsplit(image_url)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or len(image_url)>2000 or not public_http_url(image_url):
     return jsonify({"error":"Image must be a publicly accessible HTTPS URL"}),400
    from app.commons_photos import valid_photo
    if not (_is_source_supplied_image(proposed) or valid_photo(proposed)):
     return jsonify({"error":"Image requires verified reuse rights and appropriate image source, license and credit; Google Images alone does not grant image rights."}),400
   else:
    for key in ("image_source","image_license","image_credit","image_source_url","image_license_url"):
     fields[key]=""
  if existing["approved_at"]:
   fields.update(fact_check_status="pending",fact_check_notes="",approved_at=None,status="pending")
  revision=request.headers.get('If-Match','').strip('"')
  if revision:
   current=dict(existing)
   if revision!=editorial_revision(current):return jsonify({'error':'This story changed in another session. Reopen the inspector before saving.'}),409
   ph='%s' if database._postgres else '?'
   assignments=','.join(f'{key}={ph}' for key in fields)
   conditions=' AND '.join(f"COALESCE({key},'')={ph}" for key in EDITORIAL_FIELDS)
   updated=database.conn.execute(f'UPDATE news_items SET {assignments} WHERE id={ph} AND {conditions}',(*fields.values(),item_id,*(str(current.get(key) or '') for key in EDITORIAL_FIELDS))).rowcount
   if not database._postgres:database.conn.commit()
   if not updated:return jsonify({'error':'This story changed during your edit. Reopen the inspector before saving.'}),409
  else:database.update(item_id,**fields)
  log_admin(database,"news.edit",item_id,",".join(fields.keys())); return jsonify({"ok":True,"fields":fields})
 finally:database.close()


@app.get('/api/admin/story/<int:item_id>/delivery')
def admin_story_delivery(item_id):
 err=require_admin()
 if err:return err
 database=db()
 try:
  if not database.get_by_id(item_id):return jsonify({'error':'Story not found'}),404
  from app.phone_publication import delivery_status
  status=delivery_status(database,item_id)
  from app.live_publication import phone_enabled,confirm_publication
  if phone_enabled() and not getattr(g,'phone_bridge_verified',False) and status.get('state')=='verifying':
   result=confirm_publication({'id':item_id,'status':'published','public_delivery':status},database=database)
   return jsonify(result)
  return jsonify(status)
 finally:database.close()


@app.get('/api/admin/story/<int:item_id>/article')
def admin_private_article(item_id):
 # Public /api/news/<id> intentionally hides pending editorial manuscripts.
 # The same-origin signed bridge exposes the full text only to a logged-in
 # owner/editor. It is never cached by Vercel or included in the public feed.
 err=require_admin()
 if err:return err
 database=db()
 try:
  row=database.get_by_id(item_id)
  if not row:return jsonify({'error':'story not found'}),404
  row=dict(row)  # Also supports sqlite3.Row during isolated browser tests.
  text=str(row.get('bot_article') or row.get('article') or row.get('summary') or '')
  response=jsonify({'id':item_id,'article':text,'status':row.get('status')})
  response.headers['Cache-Control']='private, no-store'
  return response
 finally:database.close()


@app.get('/api/admin/story/<int:item_id>')
def admin_editorial_draft(item_id):
 err=require_admin()
 if err:return err
 database=db()
 try:
  row=database.get_by_id(item_id)
  if not row:return jsonify({'error':'story not found'}),404
  row=dict(row)
  return jsonify({'id':item_id,'status':row.get('status'),'news_number':news_number(row),'title':row.get('title') or '',
   'summary':row.get('bot_summary') or row.get('summary') or '',
   'category':row.get('category') or 'general','revision':editorial_revision(row),
   'article':row.get('bot_article') or row.get('article') or '', 'image_url':row.get('image_url') or ''})
 finally:database.close()

def _editorial_source_packets(database, row, limit=4):
 """Collect distinct source material for factual cross-source curation."""
 target_hash=str(row.get("title_hash") or "").strip()
 target_title=str(row.get("title") or "").strip()
 target_source=str(row.get("source_name") or "").strip()
 candidates=[]
 for item in database.latest(1000,status="all"):
  item=dict(item)
  if int(item.get("id") or 0)==int(row.get("id") or 0): continue
  source_name=str(item.get("source_name") or "").strip()
  if not source_name or source_name==target_source: continue
  same_hash=bool(target_hash and str(item.get("title_hash") or "").strip()==target_hash)
  a=set(re.findall(r"[a-z0-9]+",target_title.lower()))
  b=set(re.findall(r"[a-z0-9]+",str(item.get("title") or "").lower()))
  similarity=len(a&b)/max(1,len(a|b))
  if same_hash or similarity>=0.62:
   candidates.append(item)
  if len(candidates)>=12: break

 packets=[]
 seen=set()
 # Primary source first.
 primary=enrich_source_text(target_title,str(row.get("summary") or ""),str(row.get("url") or ""))
 if primary.get("text"):
  packets.append({"source_name":target_source or "Primary source","url":primary.get("url") or row.get("url") or "","text":primary.get("text")})
  seen.add(target_source or "Primary source")

 for item in candidates:
  name=str(item.get("source_name") or "").strip()
  if not name or name in seen: continue
  fetched=enrich_source_text(str(item.get("title") or ""),str(item.get("summary") or ""),str(item.get("url") or ""))
  text_value=fetched.get("text") or ""
  if len(text_value)<80: continue
  packets.append({"source_name":name,"url":fetched.get("url") or item.get("url") or "","text":text_value})
  seen.add(name)
  if len(packets)>=limit: break
 return packets


@app.post("/api/news/<int:item_id>/process")
def process_item(item_id):
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 database=db()
 try:
  row=(dict(database.get_by_id(item_id,"all")) if database.get_by_id(item_id,"all") else None)
  if not row:return jsonify({"error":"not found"}),404
  source=enrich_source_text(row.get("title") or "",row.get("summary") or "",row.get("url") or ""); material=source.get("text") or row.get("summary") or row.get("title") or ""; packets=_editorial_source_packets(database,row); result=process_news(row["title"],material,row.get("category") or "general",source_materials=packets)
  if not result:return jsonify({"error":"bot could not produce complete content from available material"}),422
  fields={"fact_check_status":"pending","fact_check_notes":"","approved_at":None,"title":result["headline"],"summary":result["summary"],"bot_summary":result["summary"],"bot_article":result["article"],"editorial_context":result.get("editorial_context") or "", "editorial_value":1 if result.get("editorial_value") else 0, "source_count":int(result.get("source_count") or 0)}
  if row.get("approved_at"):fields["status"]="pending"
  # Never persist Telegram CDN images as site assets. A branded OG image is generated server-side.
  if source.get("image_url") and not is_telegram_image(source.get("image_url")) and not row.get("image_url"):fields["image_url"]=source["image_url"]
  elif row.get("image_url") and is_telegram_image(row.get("image_url")):fields["image_url"]=None
  database.update(item_id,**fields); log_admin(database,"news.process",item_id,"deterministic_bot"); return jsonify({"ok":True,"mode":"deterministic_bot","headline":result["headline"],"summary":result["summary"],"article":result["article"]})
 finally:database.close()

@app.post("/api/news/<int:item_id>/ai")
def legacy_process(item_id):return process_item(item_id)


@app.post("/api/fact-check")
def fact_check():
 err=require_admin()
 if err:return err
 err=require_csrf()
 if err:return err
 database=db()
 try:
  checked=run_cross_source_check(database); log_admin(database,"fact_check.run",None,str(checked)); return jsonify({"ok":True,"checked":checked})
 finally:database.close()


def _discovery_feed():
 # IDs retired by archive consolidation resolve to a newer canonical article.
 from app.live_publication import source_withheld
 result=[]
 for row in _snapshot_rows("all")+_hindi_rows():
  if source_withheld(row.get("url")):continue
  current=public_archive.by_id(row.get("id"))
  if current and str(current["id"])!=str(row.get("id")):continue
  result.append(row)
 return result


def _published_sitemap_rows(*, index_only=False, news_now=None):
 # In index-only mode a nonempty subset suffices when the raw total fits
 # on one page. Child sitemaps always request the full publication list.
 try:
  database=db()
  try:
   if hosted_enabled():
    from app.hosted_publication import overlay
    visible=overlay(database,_discovery_feed()+_archive_rows(discovery=True,news_now=news_now))
    approved=[int(row['id']) for row in visible if row.get('approved_at')]
    bodies={}
    ph='%s' if database._postgres else '?'
    for start in range(0,len(approved),200):
     batch=approved[start:start+200]
     records=database.conn.execute("SELECT id,bot_article FROM news_items WHERE status='published' AND approved_at IS NOT NULL AND id IN ("+','.join([ph]*len(batch))+')',tuple(batch)).fetchall()
     bodies.update({str(record['id']):record['bot_article'] for record in records})
    for row in visible:
     if str(row['id']) in bodies:row['bot_article']=bodies[str(row['id'])]
    return visible
   rows=database.conn.execute(
    "SELECT id,title,category,published_at_site,published_at,bot_article,"
    "bot_summary,summary,source_type,public_source,url,status,fact_check_status "
    "FROM news_items WHERE status='published' AND public_source<>0 "
    "AND LOWER(COALESCE(source_type,''))<>'telegram' "
    "ORDER BY COALESCE(NULLIF(published_at_site,''),published_at) DESC,id DESC"
   ).fetchall()
   hindi=_hindi_rows()
   overrides=database.archive_overrides(hindi) if hindi else []
   hidden_ids={str(r["id"]) for r in overrides}
   hidden_urls={r["url"] for r in overrides}
   from app.live_publication import source_withheld
   current=[r for r in hindi if str(r["id"]) not in hidden_ids and r["url"] not in hidden_urls and not source_withheld(r["url"])]
   feed=[dict(row) for row in rows]+current
   if index_only and feed and len(feed)+len(public_archive._load())<=SITEMAP_PAGE_SIZE:
    return feed
   return feed+_archive_rows(database,discovery=True,news_now=news_now)
  finally:
   database.close()
 except (RuntimeError, PostgresError, SQLiteError):
  # A transient PostgreSQL outage must not turn sitemap discovery into HTTP 500.
  feed=_discovery_feed()
  if index_only and feed:
   # Eligibility checks can only reduce the count. If even the unfiltered
   # archive fits on one page, the index needs no per-story processing.
   records=public_archive._load()
   if len(feed)+len(records)<=SITEMAP_PAGE_SIZE:
    return feed
  return feed+_archive_rows(discovery=True,news_now=news_now)


def _discovery_row(row):
 # Sitemap/archive listings need canonical titles and indexability, not image
 # work, score computation, local-time formatting or a duplicate article body.
 item=dict(row)
 if item.get('_discovery_ready'):return item
 source_text=item.get('bot_article') or item.get('bot_summary') or item.get('summary') or ''
 clean_body=_strip_promo_nav(source_text)
 item['title']=_public_title(item.get('title'),clean_body)
 summary=item.get('bot_summary') or item.get('summary') or ''
 item['summary']=clean_body if summary==source_text else _strip_promo_nav(summary)
 item['bot_summary']=item['summary']
 item['article']=clean_body
 item['category']=normalize_category(item.get('category'),item['title'],item['summary'])
 return item


def _archive_indexable(row, now=None):
 return row.get("_discovery_ready") is True or is_indexable(row, now=now)


@app.get("/api/seo-archive")
@app.get("/archive/")
def seo_archive():
 # Only genuinely index-eligible, available stories receive discovery links.
 raw=request.args.get("page","1")
 if not raw.isascii() or not raw.isdigit() or len(raw)>5 or int(raw)<1:
  return Response("Not found",status=404)
 page=int(raw)
 try:
  # The retained archive cache has already normalized and validated these rows.
  # The eligibility pass still deduplicates against current feed/DB entries.
  stories=eligible_articles((_discovery_row(r) for r in _published_sitemap_rows()),
                            predicate=_archive_indexable)
 except RuntimeError:
  return Response("Archive temporarily unavailable",status=503,headers={"Retry-After":"300"})
 # Avoid HTTP 503 for a public archive during a database outage.
 per_page=100
 start=(page-1)*per_page
 if start>=len(stories) and not (page==1 and not stories):return Response("Not found",status=404)
 shown=stories[start:start+per_page]
 canonical=SITE_ORIGIN+"/archive/"+("?page="+str(page) if page>1 else "")
 items=[]
 for item in shown:
  title=html.escape(str(item.get("title") or "Latest report"))
  href=html.escape(article_path(item),quote=True)
  source=html.escape(str(item.get("source_name") or "PoliticsHub.in"))
  category=html.escape(str(item.get("category") or "news").title())
  date=html.escape(str(item.get("published_at_iso") or item.get("published_at") or ""))
  summary=html.escape(str(item.get("bot_summary") or item.get("summary") or "")[:220])
  items.append('<li><article><a href="'+href+'"><h2>'+title+'</h2></a><p>'+category+' · '+source+' · <time datetime="'+date+'">'+date+'</time></p><p>'+summary+'</p></article></li>')
 pager=""
 if page==1:
  for story in STANDALONE_NEWS:
   items.insert(0,'<li><article><a href="'+html.escape(story["path"],quote=True)+'"><h2>'+html.escape(story["title"])+'</h2></a><p>India · PoliticsHub News Desk · '+html.escape(story["published_at"])+'</p><p>Dated report, with sources linked on the article page.</p></article></li>')
 if page>1:
  prev="/archive/" if page==2 else "/archive/?page="+str(page-1)
  pager+='<a href="'+prev+'">← Newer stories</a> '
 if start+per_page<len(stories):
  pager+='<a href="/archive/?page='+str(page+1)+'">Older stories →</a>'
 total=(len(stories)+per_page-1)//per_page
 if total>1:
  # Halve the distance to either end, keeping adjacent links for reading.
  jumps={1,(page+1)//2,(page+total+1)//2,total}
  pager+=' <span aria-current="page">Page '+str(page)+' of '+str(total)+'</span>'
  for target in sorted(jumps):
   if abs(target-page)<=1:continue
   href="/archive/" if target==1 else "/archive/?page="+str(target)
   pager+=' · <a href="'+href+'">Page '+str(target)+'</a>'
 if not stories and page==1:
  items.append('<li><p>No additional long-form reports are currently available. Read our <a href="/guides/election-results.html">election verification guide</a> or visit <a href="/maharashtra/">Maharashtra coverage</a>.</p></li>')
 page_html='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>News Archive'+(" · Page "+str(page) if page>1 else "")+' — PoliticsHub.in</title><meta name="description" content="Browse the source-linked, published news reports from PoliticsHub.in."><link rel="canonical" href="'+html.escape(canonical,quote=True)+'"><link rel="stylesheet" href="/assets/site.css?v=edition4"><link rel="icon" href="/favicon.svg"><link rel="stylesheet" href="/assets/polish.css?v=reader4"><script src="/assets/ui.js?v=civics1" defer></script></head><body><header id="hd"><div class="top"><a class="logo" href="/" aria-label="PoliticsHub.in — home"><img id="lg" src="/favicon.svg" alt=""><span>Politics<span>Hub</span><small>.in</small></span></a><nav><a href="/">Home</a> · <a href="/india/">India</a> · <a href="/politics/">Politics</a> · <a href="/world/">World</a></nav></div></header><main class="wrap reader-page archive-page"><div class="lbl">Latest reports</div><h1>News Archive</h1><p>Browse individual published reports. Every headline opens its dedicated article page.</p><ol class="archive-stories">'+''.join(items)+'</ol><nav aria-label="Archive pages">'+pager+'</nav></main><footer><div class="wrap"><p>PoliticsHub.in · <a href="/">Home</a> · <a href="/editorial-policy.html">Editorial policy</a> · <a href="/contact.html">Contact</a></p></div></footer></body></html>'
 if not stories:
  page_html=page_html.replace("<head>","<head><meta name='robots' content='noindex,follow'>",1)
 return Response(page_html,mimetype="text/html",headers={"Cache-Control":"public,max-age=60,s-maxage=180"})

SITEMAP_PAGE_SIZE = 40000

def _sitemap_articles():
 rows=_published_sitemap_rows()
 if not rows:
  return None
 return eligible_articles((_discovery_row(r) for r in rows),predicate=_archive_indexable)

@app.get("/api/seo-sitemap-index")
@app.get("/sitemap.xml")
def sitemap_index():
 rows=_published_sitemap_rows(index_only=True)
 if not rows:
  return Response("Sitemap temporarily unavailable",status=503,headers={"Retry-After":"300"})
 pages=1
 if len(rows)>SITEMAP_PAGE_SIZE:
  selected=eligible_articles((_discovery_row(r) for r in rows),predicate=_archive_indexable)
  pages=max(1,(len(selected)+SITEMAP_PAGE_SIZE-1)//SITEMAP_PAGE_SIZE)
 return Response(sitemap_index_xml(pages),mimetype="application/xml",headers={"Cache-Control":"public,max-age=300"})

@app.get("/static-sitemap.xml")
def static_sitemap():
 return Response(static_sitemap_xml(),mimetype="application/xml",headers={"Cache-Control":"public,max-age=3600"})

@app.get("/api/seo-news-sitemap")
@app.get("/news-sitemap.xml")
def news_sitemap_first():
 return _news_sitemap_page(1)

@app.get("/api/seo-google-news")
@app.get("/google-news.xml")
def google_news_sitemap_page():
 now=datetime.now(timezone.utc)
 rows=_published_sitemap_rows(news_now=now)
 selected=(_discovery_row(r) for r in rows if google_news_publication_date(r,now))
 body=google_news_sitemap_xml(selected,now=now)
 return Response(body,mimetype="application/xml",headers={"Cache-Control":"public,max-age=300,s-maxage=300"})

@app.get("/api/seo-news-sitemap/<int:page>")
@app.get("/news-sitemap-<int:page>.xml")
def news_sitemap_page(page):
 return _news_sitemap_page(page)

def _news_sitemap_page(page):
 if page<1:return Response("Not found",status=404)
 selected=_sitemap_articles()
 if selected is None:
  return Response("Sitemap temporarily unavailable",status=503,headers={"Retry-After":"300"})
 chunk=SITEMAP_PAGE_SIZE
 if (page-1)*chunk >= len(selected) and page!=1:
  return Response("Not found",status=404)
 xml=selected_sitemap_xml(selected[(page-1)*chunk:page*chunk])
 if page==1:
  xml=xml.replace("</urlset>",standalone_sitemap_url_xml()+"</urlset>")
 return Response(xml,mimetype="application/xml",headers={"Cache-Control":"public,max-age=300,s-maxage=300"})

@app.get("/")
@app.get("/api/seo-home")
def seo_home():
 category=request.args.get("category","").lower().strip()
 if category:
  category=CATEGORY_SLUGS.get(category,category)
  if category in CATEGORY_SLUGS.values(): return redirect("/"+category+"/",code=301)
 return Response(_enhance_section_seo(_section_html("all"), "all"),mimetype="text/html",headers={"Cache-Control":"public,max-age=60,s-maxage=180"})

@app.get("/article.html")
def legacy_article():
 raw=request.args.get("id","").strip()
 if not raw.isdigit(): return redirect("/",code=301)
 row=_public_row_by_id(int(raw))
 if not row:return redirect("/",code=301)
 return redirect(SITE_ORIGIN+article_path(row),code=301)

@app.get("/home.html")
def legacy_home():
 return redirect("/",code=301)

# Explicit static routes for files that must never be normalized with a
# trailing slash by a proxy or catch-all route.
@app.get("/favicon.svg", strict_slashes=False)
def favicon():
 return send_from_directory(app.static_folder,"favicon.svg",max_age=86400)

@app.get("/manifest.webmanifest", strict_slashes=False)
def manifest():
 return send_from_directory(app.static_folder,"manifest.webmanifest",max_age=300)

@app.get("/service-worker.js", strict_slashes=False)
def service_worker():
 return send_from_directory(app.static_folder,"service-worker.js",max_age=0)

@app.get("/brand.svg", strict_slashes=False)
def brand():
 return send_from_directory(app.static_folder,"brand.svg",max_age=86400)

# Render web-service compatibility: serve remaining static assets/pages.

@app.post("/api/ai/translate")
def ai_translate():
    err=require_admin()
    if err:return err
    err=require_csrf()
    if err:return err
    body=request.get_json(silent=True) or {}
    text_value=str(body.get("text") or "").strip()
    language=str(body.get("target_language") or "").strip()
    if not text_value or language.lower() not in {"english","hindi","marathi"}:
        return jsonify({"error":"text and target_language (English/Hindi/Marathi) are required"}),400
    try:
        from app.phi4 import translate
        return jsonify({"ok":True,"provider":"microsoft_phi4","translation":translate(text_value,language)})
    except Exception as exc:
        return jsonify({"error":str(exc)[:500]}),503


@app.post("/api/ai/neutrality")
def ai_neutrality():
    err=require_admin()
    if err:return err
    err=require_csrf()
    if err:return err
    body=request.get_json(silent=True) or {}
    title=str(body.get("title") or "").strip()
    article=str(body.get("article") or "").strip()
    if not title or not article:return jsonify({"error":"title and article are required"}),400
    try:
        from app.phi4 import neutrality_check
        result=neutrality_check(title,article)
        return jsonify({"ok":True,"provider":"microsoft_phi4","result":result})
    except Exception as exc:
        return jsonify({"error":str(exc)[:500]}),503


@app.post("/api/ai/assistant")
def ai_assistant():
    err=require_admin()
    if err:return err
    err=require_csrf()
    if err:return err
    body=request.get_json(silent=True) or {}
    instruction=str(body.get("instruction") or "").strip()
    context=str(body.get("context") or "").strip()
    if not instruction:return jsonify({"error":"instruction is required"}),400
    try:
        from app.phi4 import newsroom_assistant
        return jsonify({"ok":True,"provider":"microsoft_phi4","answer":newsroom_assistant(instruction,context)})
    except Exception as exc:
        return jsonify({"error":str(exc)[:500]}),503


@app.route("/<path:path>")
def _render_public(path):
 if path.startswith("api/"): return jsonify({"error":"not found"}),404
 if path in {"politics","india","world","business","technology","sports","entertainment","hindi"}: return redirect("/#/"+("c/"+path))
 return send_from_directory(app.static_folder,path)
