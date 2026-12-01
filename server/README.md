# Site Crawl Audit API (server)

The online version behind [colchislab.com/full-site-audit](https://colchislab.com/full-site-audit/): a visitor types a domain,
the server crawls up to 500 pages with SiteOne Crawler, and the page shows the results.

- `crawl_api.py`: small HTTP API (Python standard library). One crawl at a time, 1 audit per domain per day,
  per-IP and global daily limits, public-address-only guard, progress, results JSON, optional email of the full report.
- `analyze.py`: turns `crawl.json` + sitemap URLs into a prioritised "fix first / safe to ignore / already good" JSON.
- `i18n.py`, `report_html.py`: Georgian (ka) translations, the HTML email and the HTML version of the full report.
- `install.sh`: installs it on Ubuntu/Debian with nginx and systemd, behind an existing HTTPS vhost at `/crawl-api/`.

```bash
curl -fsSL https://raw.githubusercontent.com/colchislab/site-crawl-audit/main/server/install.sh | sudo bash -s -- your-vhost.example.com
```

Settings live in `/etc/crawl-audit.env` (page limit, daily limits, allowed page origins, optional SMTP).

API: `POST /crawl-api/audit {"domain","lang"}`, `GET /crawl-api/audit/<id>?lang=ka`, `GET /crawl-api/audit/<id>/report.md` or `report.html` (`?lang=ka`),
`POST /crawl-api/audit/<id>/email {"email","consent":true,"lang"}`, `GET /crawl-api/health`.
Everything visible exists in English and Georgian (`lang=ka`).

Email: with `SMTP_*` set, the visitor gets an HTML email (score + what to fix first) with the full report attached as an HTML file,
in the language of the page they used; we get a Bcc. A failed send is retried 3 times. Test the SMTP settings without an audit:
`python3 /opt/crawl-audit/crawl_api.py --test-email you@example.com [ka]`.

`wordpress-page.html` (English) and `wordpress-page-ka.html` (Georgian) are the pages we run on colchislab.com (one WordPress Custom HTML block; `%%W3F_KEY%%` is a Web3Forms key for the lead notice).
