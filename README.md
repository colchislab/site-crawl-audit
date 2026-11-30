# Site Crawl Audit

A free, read-only technical SEO audit of a **whole website**, not just one page.
It crawls every page it can reach, compares that with your sitemap, runs Google PageSpeed on key pages,
and writes a plain-English Markdown report of what to fix first.

Built by [Colchis Lab](https://colchislab.com/audit/) on top of
[SiteOne Crawler](https://github.com/janreges/siteone-crawler) (MIT) and the
[PageSpeed Insights API](https://developers.google.com/speed/docs/insights/v5/get-started) (Lighthouse).
We use it monthly on our own sites. Don't want to run it yourself?
**[Run it online for free](https://colchislab.com/full-site-audit/)**.

## What it checks

| Area | Checks |
|---|---|
| Crawl health | status codes for every page, broken internal links (404), server errors and timeouts, internal links that redirect, slowest pages, p90 response time |
| Sitemap vs. reality | orphan pages (in the sitemap but no link reaches them), sitemap URLs that aren't 200, `noindex` pages listed in the sitemap, indexable pages missing from the sitemap, duplicate/stray sitemaps (e.g. `wp-sitemap.xml` next to a plugin sitemap) |
| On-page SEO | titles over 60 characters, duplicate titles, duplicate or missing meta descriptions, missing or multiple H1, skipped heading levels |
| Security (from outside) | TLS versions, security headers (HSTS, CSP, X-Content-Type-Options, Referrer-Policy, Permissions-Policy) |
| Accessibility | form fields without labels, broken ARIA references, duplicate ids |
| Speed | PageSpeed Insights (mobile) scores, LCP / CLS / TBT, real-user field data when Google has it, the most common speed opportunities |
| Structure | pages grouped by section (`/blog/`, `/products/`, ...) with page counts, average response time and noindex counts |

Each finding in the report says whether it's a real problem or just the crawler being strict
(for example, a missing Content-Security-Policy header shows up as "critical" on every page, but it's not an incident).
Real reports from our own sites: [squarecosts.com](examples/squarecosts.com-2026-12-01.md) (2,025 pages, 9 minutes) and [colchislab.com](examples/colchislab.com-2026-12-01.md) (297 pages, 3 minutes).

## Online version and server

Try it without installing anything: [colchislab.com/full-site-audit](https://colchislab.com/full-site-audit/) (up to 500 pages, results in a few minutes).
The API behind it is in [`server/`](server/) if you want to host your own.

## It's polite and read-only

- Only public pages, no logins, nothing installed on the server.
- 2 workers, max 4 requests per second, max 4,000 URLs, `robots.txt` respected, query strings dropped.
- Skips `/wp-admin`, `/wp-login`, `/wp-json`, `xmlrpc`, feeds, embeds and PDFs. Images, CSS and JS are not downloaded.
- A preflight request stops the run before crawling if Cloudflare (or another WAF) challenges it.

Only audit sites you own or have permission to test.

## Run it (Windows, PowerShell)

```powershell
git clone https://github.com/colchislab/site-crawl-audit
cd site-crawl-audit
powershell -ExecutionPolicy Bypass -File .\run-site-audit.ps1 -Site example.com
# PageSpeed on more pages:
powershell -ExecutionPolicy Bypass -File .\run-site-audit.ps1 -Site example.com -Pages "/","/pricing/","/blog/"
python summarize.py .\out\example.com-2026-12-01
```

The first run downloads the SiteOne Crawler release for Windows (~10 MB) into `bin\`.
Results go to `out\<site>-<date>\`: `crawl.json`, `crawl.html` (the crawler's own visual report),
`sitemap-urls.csv`, `psi-*.json`, and `AUDIT-REPORT.md` after `summarize.py`.

Options: `-Workers 2`, `-MaxReqsPerSec 4`, `-MaxUrls 4000`, `-TimeZone UTC`, `-SkipPsi`, `-SkipCrawl`.

`summarize.py` needs Python 3.8+ and nothing else (standard library only).

### PageSpeed quota

Without a key, Google's anonymous PageSpeed quota runs out quickly (HTTP 429). Get a free key
(Google Cloud console → enable "PageSpeed Insights API" → Credentials → API key) and set it before running:

```powershell
$env:PSI_KEY = "your-key"
```

### If Cloudflare blocks the crawler

If the preflight stops with "Cloudflare challenge": in Cloudflare → Security → WAF → Custom rules, add a **Skip** rule
for your own IP address, run the audit, then remove the rule.

## Limits (honest list)

- It sees what a crawler sees: pages that only render with JavaScript may look empty.
- Assets are skipped on purpose, so the crawler's WebP / AVIF / Brotli notes are not measured. Use the PageSpeed section for those.
- "Orphans" are only reliable if the crawl didn't hit the URL cap and wasn't throttled. The report warns you when that happens.
- It's not a backlink or keyword tool.

## Licence

MIT. SiteOne Crawler is MIT-licensed by its author; this repo downloads its official release and does not redistribute it.

Questions or a site you'd like us to look at: [colchislab.com/audit](https://colchislab.com/audit/).
