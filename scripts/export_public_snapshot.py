from __future__ import annotations

import json
from pathlib import Path

from app.database import NewsDatabase
from app.category_routing import normalize_category

PUBLIC_LIMIT = 100


def main():
    db = NewsDatabase()
    try:
        rows = [dict(r) for r in db.latest(PUBLIC_LIMIT, status="published")]
    finally:
        db.close()

    public = []
    for row in rows:
        if not row.get("bot_article"):
            continue
        public.append(
            {
                "id": row.get("id"),
                "source_name": row.get("source_name"),
                "source_type": row.get("source_type"),
                "title": row.get("title"),
                "url": row.get("url"),
                "published_at": row.get("published_at"),
                "summary": row.get("summary") or "",
                "bot_summary": row.get("bot_summary") or row.get("summary") or "",
                "bot_article": row.get("bot_article") or "",
                "category": normalize_category(
                    row.get("category") or "general",
                    row.get("title") or "",
                    row.get("bot_summary") or row.get("summary") or "",
                ),
                "image_url": row.get("image_url"),
                "public_source": bool(row.get("public_source")),
                "published_at_site": row.get("published_at_site")
                or row.get("published_at"),
            }
        )

    Path("public").mkdir(exist_ok=True)
    from app.news_numbers import news_number, number_index

    number_index(public)
    for row in public:
        row["news_number"] = news_number(row)
    Path("public/news-data.json").write_text(
        json.dumps(public, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    # Sitemap XML is generated live by /api/seo-news-sitemap from the database,
    # with this snapshot as the outage fallback. Never publish stale archive URLs.
    print(f"Public snapshot rows: {len(public)}; sitemap served dynamically.")


if __name__ == "__main__":
    main()
