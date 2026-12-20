# How public feeds select stories

A publisher can put the newest item anywhere. The [RSS Advisory Board profile](https://www.rssboard.org/rss-profile) says channel element order is insignificant. [Atom section 4.1.1](https://www.rfc-editor.org/rfc/rfc4287#section-4.1.1) says the same for entries. The [RSS specification](https://www.rssboard.org/rss-specification) also allows an item to omit its publication date.

Each public builder fetches the configured feed once. It ranks the parsed metadata by publication time in UTC, using the update time if publication time is absent. Equal dates retain publisher order. Missing, malformed and excessively future-dated timestamps rank last and cannot publish. The existing 30-minute clock tolerance remains.

At most 200 entries per source go through title, link and excerpt processing. The main feed accepts up to 48-hour-old items and Hindi accepts up to 72 hours. Only distinct eligible URLs count towards each source's configured limit. The 200-entry processing cap can still exclude older eligible items if many newer entries fail editorial checks. Existing output caps, attribution, HTTP limits and release schedules remain in effect.

An automated RSS brief can be refreshed when the same source supplies the same ID and URL, a later publication time and a changed title or summary. A timestamp change alone does not qualify. The update preserves the ID and photo metadata. The refresh skips records with review markers, a manuscript or a separately edited bot summary.

## Evidence from the public feeds

On 19 December 2026, a read-only sample of the 12 enabled public RSS sources included 524 entries. The latest Aaj Tak item was at position 82 of 123, beyond its 25-item limit. GovInfo's newest item was last among 100 entries. Its document download descriptions still failed the main feed's excerpt rules.

The comparison used the same saved responses, a fixed 18:29:10 UTC clock and the snapshots at commit `94e6870`. It excluded NewsData and private sources. Replaying the builders in temporary files gave these counts of stories within three hours of the sample.

| Snapshot | Original selection | New selection | Total retained |
| --- | ---: | ---: | ---: |
| Main | 51 | 57 | 140 |
| Hindi | 35 | 38 | 100 |

The main count includes revised briefs. Ranking alone produced 51 for the main feed. These results describe one sample and do not predict future publisher availability. Repeating the replay on `d18bb34` also gave 35 versus 38 for Hindi. Two runs with identical input produced byte-identical outputs. No publisher response bodies are committed.

## Checking a run

Run `PYTHONPATH=. python scripts/check_sources.py --output artifacts/sources.json` to inspect enabled public RSS feeds without publishing. The report counts candidates (`items`), selected items after the source quota (`eligible`) and future outliers (`future_items`). Compare `latest_published_at` with `latest_eligible_at` to see whether recent items passed the editorial checks. A source can respond successfully while yielding zero eligible items. Eligible stories may already be present in the snapshot.

Run `python -m unittest discover -s tests -p 'test_public_rss_selection.py'` for deterministic offline regression tests.
