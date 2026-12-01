#!/usr/bin/env python3
"""Site Crawl Audit by Colchis Lab: turn a run-site-audit output folder into a Markdown report.
https://github.com/colchislab/site-crawl-audit  (MIT)

Usage: python3 summarize.py <out-folder> [report.md] [en|ka]   (standard library only; ka = Georgian)

Adds the checks the crawler does not do for us:
  - sitemap vs crawl: sitemap URLs never reached by links (orphans), sitemap URLs that are not 200,
    crawled 200 pages missing from the sitemap, noindex pages listed in the sitemap
  - page families (grouped by first path segment: /blog/, /products/, ...) with response time and noindex counts
  - title length (>60 chars gets cut in Google), missing/duplicate descriptions, missing H1
  - PageSpeed (mobile) scores + Core Web Vitals for key pages
"""
import json, sys, re, glob, os
from collections import Counter, defaultdict
from urllib.parse import urlparse

folder = sys.argv[1]
report_path = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else os.path.join(folder, "AUDIT-REPORT.md")
LANG = "ka" if len(sys.argv) > 3 and sys.argv[3] == "ka" else "en"


def L(en, ka):
    """English or Georgian string, by the report language."""
    return ka if LANG == "ka" else en


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "server"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from i18n import crawler_text, cat_name, label_of as _label
except ImportError:  # standalone copy without i18n.py: English only
    crawler_text = cat_name = lambda s, lang="en": s
    _label = None


def load(p):
    with open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def path_of(u):
    """Host-independent, trailing-slash-normalised path (www vs non-www and /x vs /x/ must not
    show up as fake orphans)."""
    p = urlparse(u.strip())
    path = p.path or "/"
    last = path.rsplit("/", 1)[-1]
    if not path.endswith("/") and "." not in last:
        path += "/"
    return path + (("?" + p.query) if p.query else "")


def family(path):
    if path == "/":
        return L("home", "მთავარი")
    if re.search(r"/(page/\d+|category|tag|author)/", path):
        return L("archive (category/tag/author/page)", "არქივი (კატეგორია/თეგი/ავტორი/გვერდი)")
    parts = path.strip("/").split("/")
    if len(parts) == 1:
        return L("top-level page", "პირველი დონის გვერდი")
    return "/" + parts[0] + "/"


def label_of(score):
    if _label:
        return _label(score, LANG)
    return "Excellent" if score >= 9 else "Good" if score >= 7 else "Fair" if score >= 5 else "Poor"


def heading_skips(headings):
    """True if the heading outline jumps a level (H1 -> H3, or H3 before any H1/H2)."""
    prev = 0
    for lv in (int(x) for x in re.findall(r"<h([1-6])>", headings or "")):
        if lv > prev + 1:
            return True
        prev = lv
    return False


def adjust_scores(qs, no_h1_index, no_h1_noindex):
    """Crawler scores minus deductions that aren't real for this crawl (noindex-only findings,
    checks an HTML-only crawl can't measure). Same logic as server/analyze.py."""
    cats = []
    for cat in qs.get("categories", []):
        score = float(cat.get("score") or 0)
        deds = []
        for d in cat.get("deductions", []):
            reason, pts = d.get("reason", ""), float(d.get("points") or 0)
            note, refund = "", False
            if re.search(r"without <h1>", reason) and no_h1_noindex and not no_h1_index:
                refund, note = True, L(f"all {len(no_h1_noindex)} are noindex pages (Google doesn't index them), not counted", f"ყველა {len(no_h1_noindex)} noindex გვერდია (Google მათ არ აინდექსირებს), არ ითვლება")
            elif re.search(r"brotli|webp|avif", reason, re.I):
                refund, note = True, L("not measured: this crawl reads HTML only, not counted", "არ გაზომილა: ეს კრაული მხოლოდ HTML-ს კითხულობს, არ ითვლება")
            elif re.search(r"critical security", reason, re.I):
                note = L("mostly a missing Content-Security-Policy header: nice to have, not an incident", "ძირითადად აკლია Content-Security-Policy ჰედერი: სასურველია, მაგრამ ინციდენტი არ არის")
            if refund:
                score += pts
            deds.append({"points": pts, "reason": crawler_text(reason, LANG), "note": note, "counted": not refund})
        score = round(min(10.0, score), 1)
        cats.append({"name": cat_name(cat.get("name"), LANG), "score": score, "weight": cat.get("weight"),
                     "crawler_score": cat.get("score"), "deductions": deds})
    raw = qs.get("overall", {}).get("score")
    overall = round(sum(c["score"] * float(c["weight"]) for c in cats), 1) if cats and all(c["weight"] is not None for c in cats) else raw
    return overall, cats, raw


out = []
w = out.append
crawl = load(os.path.join(folder, "crawl.json")) if os.path.exists(os.path.join(folder, "crawl.json")) else None
sitemap = []
smf = os.path.join(folder, "sitemap-urls.txt")
if os.path.exists(smf):
    sitemap = [l.strip().lstrip("﻿") for l in open(smf, encoding="utf-8-sig") if l.strip()]

site = os.path.basename(os.path.normpath(folder))
w(L(f"# Site audit: {site}\n", f"# საიტის აუდიტი: {site}\n"))
w(L("_Generated by summarize.py from SiteOne Crawler + PageSpeed data. Heuristics are marked; check before acting._\n",
  "_შექმნილია summarize.py-ით SiteOne Crawler-ისა და PageSpeed-ის მონაცემებიდან. სავარაუდო შეფასებები მონიშნულია; მოქმედებამდე გადაამოწმეთ._\n"))

import csv
smcsv = os.path.join(folder, "sitemap-urls.csv")
if os.path.exists(smcsv):
    rows = list(csv.DictReader(open(smcsv, encoding="utf-8-sig")))
    per = Counter((r.get("sitemap"), r.get("via")) for r in rows)
    w(L("## Sitemaps found\n", "## ნაპოვნი საიტმეპები\n"))
    for (sm, via), n in sorted(per.items()):
        w(f"- `{sm}` ({via}): {n} URLs")
    strays = [sm for (sm, via) in per if re.search(r"/(wp-sitemap|sitemap_index)", sm or "")]
    if strays:
        w(L(f"- **Note:** WordPress/plugin sitemap(s) also live: {', '.join(strays)}. "
            "If you serve another sitemap too, check they don't duplicate each other or expose pages you don't want indexed.",
            f"- **შენიშვნა:** WordPress-ის/პლაგინის საიტმეპიც მუშაობს: {', '.join(strays)}. "
            "თუ სხვა საიტმეპიც გაქვთ, შეამოწმეთ, რომ ერთმანეთს არ იმეორებენ და არ აჩენენ გვერდებს, რომელთა ინდექსაციაც არ გინდათ."))
    w("")

if crawl:
    c = crawl.get("crawler", {})
    st = crawl.get("stats", {})
    w(L(f"Crawled {st.get('totalUrls')} URLs in {round(st.get('totalExecutionTime', 0) / 60, 1)} min "
        f"(SiteOne Crawler {c.get('version')}, {c.get('executedAt')}).\n",
        f"შემოწმდა {st.get('totalUrls')} URL {round(st.get('totalExecutionTime', 0) / 60, 1)} წუთში "
        f"(SiteOne Crawler {c.get('version')}, {c.get('executedAt')}).\n"))
    qs = crawl.get("qualityScores", {})
    _seo = crawl.get("tables", {}).get("seo", {}).get("rows", [])
    _noh1 = [path_of("https://x" + (r.get("urlPathAndQuery") or "/")) for r in _seo if not r.get("h1", "").strip()]
    no_h1_noindex = [p for p, r in zip(_noh1, [r for r in _seo if not r.get("h1", "").strip()]) if r.get("robotsIndex") == "0"]
    no_h1_index_all = [p for p in _noh1 if p not in set(no_h1_noindex)]
    if qs:
        ov, cats, raw = adjust_scores(qs, no_h1_index_all, no_h1_noindex)
        w(L("## Quality scores (0-10)\n", "## ხარისხის ქულები (0-10)\n"))
        w(L(f"- **Overall {ov} ({label_of(ov or 0)})**", f"- **საერთო {ov} ({label_of(ov or 0)})**")
          + (L(f" (crawler's raw score {raw}; we don't count the items marked *not counted* below)",
               f" (კრაულერის საწყისი ქულა {raw}; ქვემოთ *არ ითვლება*-თი მონიშნულს არ ვითვლით)") if raw is not None and ov != raw else ""))
        for cat in cats:
            w(f"- {cat['name']}: {cat['score']} ({label_of(cat['score'])})")
            for d in cat["deductions"]:
                line = f"  - {'−' if d['counted'] else '~~−'}{d['points']}: {d['reason']}{'' if d['counted'] else '~~'}"
                w(line + (f" ({d['note']})" if d["note"] else ""))
        w("")
    w(L("## Status codes\n", "## სტატუს-კოდები\n"))
    for k, v in sorted(st.get("countByStatus", {}).items()):
        w(f"- {k}: {v}")
    w(L(f"- p90 HTML response time: {round(st.get('totalRequestsTimesP90', 0) * 1000)} ms\n",
        f"- HTML პასუხის დრო (p90): {round(st.get('totalRequestsTimesP90', 0) * 1000)} ms\n"))

    results = crawl.get("results", [])
    # Reliability checks first: a capped or blocked crawl makes "orphans" meaningless.
    opts = crawl.get("options", {})
    cap = opts.get("maxVisitedUrls") or opts.get("max_visited_urls")
    blocked = sum(v for k, v in st.get("countByStatus", {}).items() if k in ("403", "429", "503"))
    unreliable = False
    if cap and st.get("totalUrls", 0) >= int(cap) * 0.98:
        unreliable = True
        w(L(f"> ⚠️ Crawl hit the URL cap ({cap}). Orphan / missing-from-sitemap numbers below are NOT reliable; rerun with a higher -MaxUrls.\n",
            f"> ⚠️ კრაული URL-ების ლიმიტს ({cap}) მიადგა. ქვემოთ ობოლი და საიტმეპიდან გამოტოვებული გვერდების რიცხვები სანდო არ არის.\n"))
    if st.get("totalUrls") and blocked / st["totalUrls"] > 0.05:
        unreliable = True
        w(L(f"> ⚠️ {blocked} responses were 403/429/503: Cloudflare or the server throttled the crawl. Treat errors and orphans with caution.\n",
            f"> ⚠️ {blocked} პასუხი იყო 403/429/503: Cloudflare-მა ან სერვერმა კრაული შეზღუდა. შეცდომებსა და ობოლ გვერდებს სიფრთხილით მოეკიდეთ.\n"))
    tables = crawl.get("tables", {})
    seo_rows = tables.get("seo", {}).get("rows", [])
    for r in seo_rows:
        r["urlPathAndQuery"] = path_of("https://x" + (r.get("urlPathAndQuery") or "/"))
    seo_by_path = {r.get("urlPathAndQuery"): r for r in seo_rows}

    html_ok = {path_of(r["url"]) for r in results if str(r.get("status")) == "200" and r.get("type") == 1}
    # /x and /x/ normalise to the same path: if either answered 200, the page is fine
    # (the slashless 301 is reported separately under "Internal links that redirect").
    status_by_path = {}
    for r in results:
        p_, s_ = path_of(r["url"]), str(r.get("status"))
        if status_by_path.get(p_) != "200":
            status_by_path[p_] = s_

    # Problems first
    w(L("## Must fix\n", "## აუცილებლად გასასწორებელი\n"))
    n404 = tables.get("404", {}).get("rows", [])
    w(L(f"### Broken links (404): {len(n404)}", f"### გატეხილი ბმულები (404): {len(n404)}"))
    for r in n404[:40]:
        w(L(f"- `{path_of(r.get('url',''))}` linked from `{r.get('sourceUqId')}`", f"- `{path_of(r.get('url',''))}`, ბმული გვერდიდან `{r.get('sourceUqId')}`"))
    bad = [(p, s) for p, s in status_by_path.items() if s.startswith("5") or s.startswith("-")]
    w(L(f"\n### Server errors / timeouts: {len(bad)}", f"\n### სერვერის შეცდომები / დროის ამოწურვა: {len(bad)}"))
    for p, s in bad[:30]:
        w(f"- {s} `{p}`")
    red = tables.get("redirects", {}).get("rows", [])
    w(L(f"\n### Internal links that redirect: {len(red)} (update the link to the final URL)", f"\n### შიდა ბმულები, რომლებიც გადამისამართდება: {len(red)} (ბმული საბოლოო მისამართზე გადაიტანეთ)"))
    for r in red[:25]:
        w(f"- {r.get('statusCode')} `{path_of(r.get('url',''))}` → `{r.get('targetUrl')}` ({L('from', 'გვერდიდან')} `{r.get('sourceUqId')}`)")
    w("")

    # Sitemap vs crawl
    if sitemap:
        sm_paths = {path_of(u) for u in sitemap}
        orphans = sorted(p for p in sm_paths if p not in status_by_path)
        sm_not200 = sorted((p, status_by_path[p]) for p in sm_paths if p in status_by_path and status_by_path[p] != "200")
        not_in_sm = sorted(p for p in html_ok if p not in sm_paths and "?" not in p)
        noindex_in_sm = sorted(p for p in sm_paths if seo_by_path.get(p, {}).get("robotsIndex") == "0")
        w(L("## Sitemap vs. what links actually reach\n", "## საიტმეპი და ის, სადაც ბმულები რეალურად მიდის\n"))
        w(L(f"- Sitemap URLs: {len(sm_paths)}; crawled HTML 200 pages: {len(html_ok)}", f"- საიტმეპის URL-ები: {len(sm_paths)}; შემოწმებული HTML 200 გვერდები: {len(html_ok)}"))
        w(L(f"- **Orphans** (in sitemap, no plain HTML link reaches them; links built by JavaScript don't count here){' (UNRELIABLE, see warning)' if unreliable else ''}: {len(orphans)}",
            f"- **ობოლი გვერდები** (საიტმეპშია, მაგრამ ჩვეულებრივი HTML ბმული არ მიდის; JavaScript-ით აწყობილი ბმულები აქ არ ითვლება){' (არასანდო, იხ. გაფრთხილება)' if unreliable else ''}: {len(orphans)}"))
        fam = Counter(family(p) for p in orphans)
        for f_, n in fam.most_common():
            w(f"  - {f_}: {n}")
        for p in orphans[:20]:
            w(f"  - `{p}`")
        w(L(f"- Sitemap URLs not returning 200: {len(sm_not200)}", f"- საიტმეპის URL-ები, რომლებიც 200-ს არ აბრუნებს: {len(sm_not200)}"))
        for p, s in sm_not200[:20]:
            w(f"  - {s} `{p}`")
        w(L(f"- Noindex pages listed in sitemap: {len(noindex_in_sm)}", f"- საიტმეპში ჩაწერილი noindex გვერდები: {len(noindex_in_sm)}"))
        for p in noindex_in_sm[:20]:
            w(f"  - `{p}`")
        _n = len([p for p in not_in_sm if seo_by_path.get(p, {}).get('robotsIndex') != '0'])
        w(L(f"- Indexable 200 pages missing from sitemap (pages without a noindex; archives may be fine): {_n}",
            f"- ინდექსირებადი 200 გვერდები, რომლებიც საიტმეპში არ არის (არქივები შეიძლება ნორმალური იყოს): {_n}"))
        for f_, n in Counter(family(p) for p in not_in_sm if seo_by_path.get(p, {}).get('robotsIndex') != '0').most_common():
            w(f"  - {f_}: {n}")
        not_in_sm = [p for p in not_in_sm if seo_by_path.get(p, {}).get('robotsIndex') != '0']
        for p in not_in_sm[:20]:
            w(f"  - `{p}`")
        w("")

    # On-page
    w(L("## On-page SEO\n", "## გვერდის SEO\n"))
    long_t = [(r.get("urlPathAndQuery"), r.get("title", "")) for r in seo_rows if len(r.get("title", "")) > 60]
    no_desc = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("description", "").strip() and r.get("robotsIndex") != "0"]
    no_h1 = [r.get("urlPathAndQuery") for r in seo_rows if not r.get("h1", "").strip() and r.get("robotsIndex") != "0"]
    desc_count = Counter(r.get("description", "").strip() for r in seo_rows if r.get("description", "").strip())
    dup_desc = [(d, n) for d, n in desc_count.items() if n > 1]
    title_count = Counter(r.get("title", "").strip() for r in seo_rows if r.get("title", "").strip())
    dup_title = [(t, n) for t, n in title_count.items() if n > 1]
    w(L(f"- Titles over 60 chars (heuristic: Google cuts by pixel width, ~50-60 chars): {len(long_t)}. "
        "Don't bulk-edit titles that already get clicks; check Search Console first.",
        f"- 60 სიმბოლოზე გრძელი სათაურები (სავარაუდოდ: Google პიქსელის სიგანით ჭრის, ~50-60 სიმბოლო): {len(long_t)}. "
        "სათაურებს, რომლებიც უკვე იღებს კლიკებს, მასობრივად ნუ შეცვლით; ჯერ Search Console შეამოწმეთ."))
    by_fam = Counter(family(p) for p, _ in long_t)
    for f_, n in by_fam.most_common():
        w(f"  - {f_}: {n}")
    w(L(f"- Duplicate titles: {len(dup_title)}", f"- განმეორებული სათაურები: {len(dup_title)}"))
    for t, n in sorted(dup_title, key=lambda x: -x[1])[:10]:
        w(f"  - {n}× “{t}”")
    w(L(f"- Missing meta description (indexable): {len(no_desc)}", f"- მეტა აღწერის გარეშე (ინდექსირებადი): {len(no_desc)}"))
    for p in no_desc[:10]:
        w(f"  - `{p}`")
    w(L(f"- Duplicate descriptions: {len(dup_desc)}", f"- განმეორებული აღწერები: {len(dup_desc)}"))
    for d, n in sorted(dup_desc, key=lambda x: -x[1])[:5]:
        w(f"  - {n}× “{d[:110]}”")
    w(L(f"- Missing H1 (indexable): {len(no_h1)}", f"- H1-ის გარეშე (ინდექსირებადი): {len(no_h1)}"))
    for p in no_h1[:10]:
        w(f"  - `{p}`")
    if no_h1_noindex:
        w(L(f"- Missing H1 on noindex pages (Google doesn't index these, so it doesn't matter): {len(no_h1_noindex)}",
            f"- H1-ის გარეშე noindex გვერდებზე (Google მათ არ აინდექსირებს, ამიტომ მნიშვნელობა არ აქვს): {len(no_h1_noindex)}"))
        for p in no_h1_noindex[:25]:
            w(f"  - `{p}` (noindex)")
    skips = [r for r in tables.get("seo-headings", {}).get("rows", []) if heading_skips(r.get("headings"))]
    if skips:
        w(L(f"- Pages whose heading outline skips a level (e.g. H1 → H3): {len(skips)}. Usually one template element; examples:",
            f"- გვერდები, სადაც სათაურების დონე გამოტოვებულია (მაგ. H1 → H3): {len(skips)}. ჩვეულებრივ ერთი შაბლონის ელემენტია; მაგალითები:"))
        for r in skips[:8]:
            p = path_of("https://x" + (r.get("urlPathAndQuery") or "/"))
            outline = " ".join(re.findall(r"<h[1-6]>", r.get("headings", "")))[:80]
            w(f"  - `{p}`{' (noindex)' if seo_by_path.get(p, {}).get('robotsIndex') == '0' else ''}: {outline}")
    w("")

    # Page families
    w(L("## Page families\n", "## გვერდების ჯგუფები\n"))
    fam_stats = defaultdict(lambda: [0, 0.0, 0])
    for r in results:
        if r.get("type") != 1:
            continue
        p = path_of(r["url"])
        f_ = family(p)
        fam_stats[f_][0] += 1
        fam_stats[f_][1] += float(r.get("elapsedTime") or 0)
        if seo_by_path.get(p, {}).get("robotsIndex") == "0":
            fam_stats[f_][2] += 1
    w(L("| family | pages | avg response | noindex |", "| ჯგუფი | გვერდები | საშ. პასუხი | noindex |"))
    w("|---|---|---|---|")
    for f_, (n, t, ni) in sorted(fam_stats.items(), key=lambda x: -x[1][0]):
        w(f"| {f_} | {n} | {round(t / n * 1000) if n else 0} ms | {ni} |")
    w("")
    slow = tables.get("slowest-urls", {}).get("rows", [])
    if slow:
        w(L("### Slowest pages", "### ყველაზე ნელი გვერდები"))
        for r in slow[:10]:
            w(f"- {round(float(r.get('requestTime', 0)) * 1000)} ms `{path_of(r.get('url', ''))}`")
        w("")

    rl = opts.get("rowsLimit")
    if rl and len(seo_rows) >= int(rl):
        w(L(f"> WARNING: crawler tables were capped at {rl} rows, so the on-page SEO section above covers only {len(seo_rows)} pages. Rerun with --rows-limit=10000 (current script does).\n",
            f"> გაფრთხილება: კრაულერის ცხრილები {rl} სტრიქონით შეიზღუდა, ამიტომ ზემოთ SEO ნაწილი მხოლოდ {len(seo_rows)} გვერდს მოიცავს.\n"))
    w(L("> Note: the crawl skips assets on purpose, so WebP/AVIF/Brotli/image findings below are NOT measured; "
        "CSP 'critical' is the crawler's opinion (missing Content-Security-Policy header), not an incident.\n",
        "> შენიშვნა: კრაული ფაილებს (სურათები, CSS, JS) განზრახ არ ტვირთავს, ამიტომ ქვემოთ WebP/AVIF/Brotli/სურათების შედეგები არ არის გაზომილი; "
        "CSP-ის „კრიტიკული“ შეფასება კრაულერის აზრია (აკლია Content-Security-Policy ჰედერი) და ინციდენტი არ არის.\n"))
    crit = [i for i in crawl.get("summary", {}).get("items", []) if i.get("status") in ("CRITICAL", "WARNING")]
    if crit:
        w(L("## Crawler findings (critical / warning)\n", "## კრაულერის შენიშვნები (კრიტიკული / გაფრთხილება)\n"))
        for i in crit[:30]:
            extra = ""
            if i.get("aplCode") == "pages-without-h1" and no_h1_noindex and not no_h1_index_all:
                extra = L(" (all noindex pages, listed under On-page SEO: ignore)", " (ყველა noindex გვერდია, ჩამოთვლილია გვერდის SEO-ში: ყურადღება არ მიაქციოთ)")
            elif i.get("aplCode") in ("brotli-support", "webp-support", "avif-support"):
                extra = L(" (not measured in this crawl)", " (ამ კრაულში არ გაზომილა)")
            _st = {"CRITICAL": "კრიტიკული", "WARNING": "გაფრთხილება"}.get(i.get("status"), i.get("status")) if LANG == "ka" else i.get("status")
            w(f"- **{_st}** {crawler_text(i.get('text'), LANG)}{extra}")
        w("")

# PageSpeed
psi = sorted(glob.glob(os.path.join(folder, "psi-*.json")))
if psi:
    w(L("## PageSpeed Insights (mobile, Lighthouse)\n", "## PageSpeed Insights (მობილური, Lighthouse)\n"))
    w("| page | perf | SEO | a11y | best pr. | LCP | CLS | TBT | field LCP (real users) |")
    w("|---|---|---|---|---|---|---|---|---|")
    for p in psi:
        d = load(p)
        lr = d.get("lighthouseResult", {})
        cats = lr.get("categories", {})
        a = lr.get("audits", {})
        sc = lambda k: round((cats.get(k, {}).get("score") or 0) * 100)
        dv = lambda k: a.get(k, {}).get("displayValue", "")
        fld = d.get("loadingExperience", {}).get("metrics", {}).get("LARGEST_CONTENTFUL_PAINT_MS", {})
        fl = f"{fld.get('percentile')} ms ({fld.get('category')})" if fld else L("no data", "მონაცემი არ არის")
        w(f"| `{path_of(lr.get('finalUrl', d.get('id', '')))}` | {sc('performance')} | {sc('seo')} | {sc('accessibility')} | "
          f"{sc('best-practices')} | {dv('largest-contentful-paint')} | {dv('cumulative-layout-shift')} | {dv('total-blocking-time')} | {fl} |")
    w("")
    # Top opportunities across pages
    opp = Counter()
    for p in psi:
        a = load(p).get("lighthouseResult", {}).get("audits", {})
        for k, v in a.items():
            if v.get("details", {}).get("type") == "opportunity" and v.get("score") is not None and v["score"] < 0.9:
                opp[v.get("title")] += 1
    if opp:
        w(L("Most common speed opportunities:", "სისწრაფის ყველაზე ხშირი შესაძლებლობები:"))
        for t, n in opp.most_common(8):
            w(f"- {t} ({n} {L('pages', 'გვერდი')})")
        w("")

from urllib.parse import unquote  # noqa: E402
_txt = re.sub(r"`([^`]*%[0-9A-Fa-f]{2}[^`]*)`", lambda m: "`" + unquote(m.group(1)) + "`", "\n".join(out))  # Georgian etc. slugs readable
open(report_path, "w", encoding="utf-8").write(_txt + "\n")
print(report_path)
