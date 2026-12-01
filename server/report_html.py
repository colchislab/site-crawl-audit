"""HTML for the audit email and the attached full report (English or Georgian). Standard library only.

- md_to_html(md, title, lang): the Markdown report from summarize.py as a standalone HTML page
  (opens in any browser; the subset of Markdown that summarize.py writes).
- email_parts(domain, result, lang, links): (subject, plain text, HTML) of the email to the visitor.
"""
import html, re

ACCENT, TEXT, MUTED, LINE, BG = "#b87333", "#1d1c1c", "#6b6461", "#ddd6d2", "#f6f4f2"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Noto Sans Georgian','BPG Arial',Arial,sans-serif"


def _inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r'<code>\1</code>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<i>\1</i>", s)
    return s


def md_to_html(md, title, lang="en"):
    out, list_depth, in_table = [], 0, False

    def close_lists(to=0):
        nonlocal list_depth
        while list_depth > to:
            out.append("</ul>")
            list_depth -= 1

    for raw in md.splitlines():
        line = raw.rstrip()
        m = re.match(r"^(\s*)- (.*)$", line)
        if in_table and not line.startswith("|"):
            out.append("</table></div>")
            in_table = False
        if m:
            depth = len(m.group(1)) // 2 + 1
            while list_depth < depth:
                out.append("<ul>")
                list_depth += 1
            close_lists(depth)
            out.append(f"<li>{_inline(m.group(2))}</li>")
            continue
        close_lists()
        if not line:
            continue
        h = re.match(r"^(#{1,3}) (.*)$", line)
        if h:
            n = len(h.group(1))
            out.append(f"<h{n}>{_inline(h.group(2))}</h{n}>")
        elif line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r"-+", c) for c in cells):
                continue
            if not in_table:
                out.append('<div class="tw"><table>')
                in_table = True
                out.append("<tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells) + "</tr>")
            else:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in cells) + "</tr>")
        elif line.startswith(">"):
            out.append(f'<p class="note">{_inline(line.lstrip("> "))}</p>')
        elif re.fullmatch(r"_(.+)_", line):
            out.append(f'<p class="muted"><i>{_inline(line[1:-1])}</i></p>')
        else:
            out.append(f"<p>{_inline(line)}</p>")
    close_lists()
    if in_table:
        out.append("</table></div>")
    foot = ("ანგარიში შექმნა Colchis Lab-ის საიტის სრულმა აუდიტმა: " if lang == "ka" else "Report by the Colchis Lab full site crawl audit: ")
    return f"""<!doctype html>
<html lang="{'ka' if lang == 'ka' else 'en'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title>
<style>
body{{margin:0;background:{BG};color:{TEXT};font:16px/1.55 {FONT}}}
main{{max-width:860px;margin:0 auto;padding:24px 16px 48px}}
h1{{font-size:1.7rem;line-height:1.25;margin:0 0 8px}} h2{{font-size:1.25rem;margin:32px 0 10px;padding-top:16px;border-top:1px solid {LINE}}} h3{{font-size:1.05rem;margin:20px 0 6px}}
ul{{margin:6px 0;padding-left:22px}} li{{margin:3px 0}}
code{{font-family:ui-monospace,Consolas,monospace;font-size:.85em;background:#fff;border:1px solid {LINE};border-radius:6px;padding:1px 5px;word-break:break-all}}
.note{{background:#fff;border-left:3px solid {ACCENT};padding:10px 12px;border-radius:6px}} .muted{{color:{MUTED}}}
.tw{{overflow-x:auto}} table{{border-collapse:collapse;width:100%;background:#fff;font-size:.9rem}} th,td{{border:1px solid {LINE};padding:6px 8px;text-align:left}}
footer{{margin-top:40px;color:{MUTED};font-size:.85rem}} a{{color:{ACCENT}}}
</style></head><body><main>
{chr(10).join(out)}
<footer>{foot}<a href="https://colchislab.com/{'ka/saitis-sruli-auditi/' if lang == 'ka' else 'full-site-audit/'}">colchislab.com</a></footer>
</main></body></html>
"""


def _t(lang):
    ka = lang == "ka"
    return (lambda en, k: k if ka else en)


PRIO = {1: ("fix now", "გაასწორეთ ახლავე", "#e0533d"), 2: ("important", "მნიშვნელოვანი", "#d0703f"), 3: ("nice to fix", "კარგი იქნება", MUTED)}


def email_parts(domain, r, lang="en", links=None):
    """r = analyze() result in that language. links = {"page": results page URL, "md": Markdown report URL}."""
    L = _t(lang)
    links = links or {}
    e = lambda s: html.escape(str(s if s is not None else ""), quote=True)  # noqa: E731
    s = r.get("scores") or {}
    ov = s.get("overall")
    color = "#2f9e75" if (ov or 0) >= 8 else "#c98a1c" if (ov or 0) >= 6 else "#e0533d"
    subject = L(f"Your full site audit: {domain}", f"მთელი საიტის აუდიტი: {domain}")
    fixes = r.get("fix") or []
    sm = r.get("sitemap") or {}
    bad = sum(v for k, v in (r.get("status") or {}).items() if k not in ("200", "301", "302"))

    # ---------- plain text ----------
    t = [L("Hi,", "გამარჯობა,"), "",
         L(f"Here is the full crawl audit for {domain}.", f"გიგზავნით {domain}-ის მთელი საიტის აუდიტს."),
         L(f"Score: {ov}/10 ({s.get('label', '')}). {r.get('pages')} pages checked.",
           f"ქულა: {ov}/10 ({s.get('label', '')}). შემოწმდა {r.get('pages')} გვერდი."), "",
         L("Fix these first:", "ჯერ ეს გაასწორეთ:")]
    for i, f in enumerate(fixes[:12], 1):
        t.append(f"{i}. [{PRIO[f['prio']][1 if lang == 'ka' else 0]}] {f['title']}")
        if f.get("advice"):
            t.append(f"   {f['advice']}")
        for x in (f.get("examples") or [])[:3]:
            t.append(f"   - {x}")
    if not fixes:
        t.append(L("Nothing important to fix. Nice work.", "მნიშვნელოვანი გასასწორებელი არაფერია. კარგი საქმეა."))
    t += ["", L("The detailed report (all issues, with page lists) is attached as an HTML file: open it in any browser.",
                "დეტალური ანგარიში (ყველა პრობლემა, გვერდების სიებით) მიმაგრებულია HTML ფაილად: გახსენით ნებისმიერ ბრაუზერში.")]
    if links.get("page"):
        t.append(L(f"Results page: {links['page']}", f"შედეგების გვერდი: {links['page']}"))
    if links.get("md"):
        t.append(L(f"Markdown version for your developer: {links['md']}", f"Markdown ვერსია დეველოპერისთვის: {links['md']}"))
    t += ["", L("Want a hand fixing anything? Just reply to this email.", "გჭირდებათ დახმარება გასწორებაში? უბრალოდ უპასუხეთ ამ წერილს."),
          "", "Colchis Lab", L("https://colchislab.com/full-site-audit/", "https://colchislab.com/ka/saitis-sruli-auditi/"), "",
          L("You got this email because you asked for this report on our audit page. We send the report and one follow-up, nothing else.",
            "ეს წერილი მიიღეთ, რადგან ეს ანგარიში ჩვენი აუდიტის გვერდზე მოითხოვეთ. გიგზავნით მხოლოდ ანგარიშს და ერთ შემდგომ წერილს.")]
    text = "\n".join(t) + "\n"

    # ---------- HTML (tables + inline styles for mail clients) ----------
    def tile(v, label):
        return (f'<td style="padding:10px 12px;border:1px solid {LINE};border-radius:10px;background:{BG};width:25%">'
                f'<div style="font-size:20px;font-weight:700">{e(v)}</div><div style="font-size:12px;color:{MUTED}">{e(label)}</div></td>')

    cats = " ".join(f'<span style="display:inline-block;margin:2px 4px 2px 0;padding:2px 9px;border:1px solid {LINE};border-radius:999px;font-size:12px">'
                    f'{e(c.get("name"))} {e(c.get("score"))}/10</span>' for c in s.get("categories") or [])
    fx = []
    for f in fixes[:15]:
        lab, labk, col = PRIO.get(f["prio"], PRIO[3])
        ex = "".join(f'<div style="font-family:Consolas,monospace;font-size:12px;color:{MUTED};word-break:break-all">{e(x)}</div>'
                     for x in (f.get("examples") or [])[:5])
        fx.append(f'<tr><td style="padding:12px 14px;border:1px solid {LINE};border-radius:10px;background:#fff">'
                  f'<span style="font-size:11px;color:{col};border:1px solid {col};border-radius:999px;padding:1px 8px">{e(labk if lang == "ka" else lab)}</span> '
                  f'<b>{e(f["title"])}</b>'
                  + (f'<div style="color:{MUTED};font-size:14px;margin-top:4px">{e(f.get("advice"))}</div>' if f.get("advice") else "")
                  + (f'<div style="margin-top:6px">{ex}</div>' if ex else "")
                  + '</td></tr><tr><td style="height:8px"></td></tr>')
    if not fixes:
        fx.append(f'<tr><td><b>{e(L("Nothing important to fix. Nice work.", "მნიშვნელოვანი გასასწორებელი არაფერია. კარგი საქმეა."))}</b></td></tr>')
    more = len(fixes) - 15
    ign = "".join(f'<li><b>{e(i.get("title"))}</b> {e(i.get("why"))}</li>' for i in r.get("ignore") or [])
    good = "".join(f"<li>{e(g)}</li>" for g in r.get("good") or [])
    btn = (f'<a href="{e(links["page"])}" style="display:inline-block;background:{ACCENT};color:#17120e;text-decoration:none;font-weight:600;'
           f'padding:12px 20px;border-radius:999px">{e(L("Open the results page", "შედეგების გვერდის გახსნა"))}</a>') if links.get("page") else ""
    md = (f'<p style="font-size:13px;color:{MUTED}">{e(L("Markdown version for your developer:", "Markdown ვერსია დეველოპერისთვის:"))} '
          f'<a href="{e(links["md"])}" style="color:{ACCENT}">report.md</a></p>') if links.get("md") else ""
    h = f"""<!doctype html><html lang="{'ka' if lang == 'ka' else 'en'}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(subject)}</title></head>
<body style="margin:0;background:{BG};color:{TEXT};font:15px/1.5 {FONT}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG}"><tr><td align="center" style="padding:20px 10px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:640px">
<tr><td style="font-size:13px;color:{MUTED};padding-bottom:8px"><b style="color:{ACCENT}">//</b> Colchis Lab · {e(L("Full site crawl audit", "მთელი საიტის აუდიტი"))}</td></tr>
<tr><td style="background:#fff;border:1px solid {LINE};border-radius:16px;padding:22px">
<h1 style="font-size:22px;line-height:1.3;margin:0 0 6px">{e(L("Your site audit:", "თქვენი საიტის აუდიტი:"))} {e(domain)}</h1>
<p style="margin:0 0 14px;color:{MUTED};font-size:14px">{e(L(f"{r.get('pages')} pages crawled in {r.get('minutes')} min", f"შემოწმდა {r.get('pages')} გვერდი {r.get('minutes')} წუთში"))}</p>
<table role="presentation" cellpadding="0" cellspacing="0"><tr>
<td style="width:84px;height:84px;border-radius:50%;border:6px solid {color};text-align:center;font-size:26px;font-weight:700">{e(ov if ov is not None else '–')}</td>
<td style="padding-left:16px"><div style="font-size:18px;font-weight:600">{e(s.get('label', ''))}</div><div style="margin-top:6px">{cats}</div></td></tr></table>
<table role="presentation" width="100%" cellpadding="0" cellspacing="6" style="margin-top:14px"><tr>
{tile(r.get('pages'), L('pages crawled', 'შემოწმებული გვერდი'))}{tile(bad, L('error pages', 'შეცდომიანი გვერდი'))}
{tile(sm.get('urls') if sm.get('found') else L('none', 'არ არის'), L('sitemap URLs', 'საიტმეპის URL'))}{tile(sm.get('orphans', '–') if sm.get('found') else '–', L('orphan pages', 'ობოლი გვერდი'))}
</tr></table>
{('<p style="font-size:13px;color:' + MUTED + '">' + e(L(f"We stopped at {r.get('cap')} pages.", f"შემოწმება {r.get('cap')} გვერდზე შევაჩერეთ.")) + '</p>') if r.get('capped') else ''}
</td></tr>
<tr><td style="height:16px"></td></tr>
<tr><td><h2 style="font-size:18px;margin:0 0 10px">{e(L("Fix these first", "ჯერ ეს გაასწორეთ"))}</h2>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{''.join(fx)}</table>
{('<p style="color:' + MUTED + ';font-size:14px">' + e(L(f"+ {more} more in the attached report.", f"+ კიდევ {more} მიმაგრებულ ანგარიშში.")) + '</p>') if more > 0 else ''}
</td></tr>
<tr><td style="background:#fff;border:1px solid {LINE};border-radius:16px;padding:18px 22px">
<p style="margin:0 0 12px">{e(L("The detailed report (all issues, with page lists) is attached as an HTML file. Open it in any browser or forward it to your developer.",
                                "დეტალური ანგარიში (ყველა პრობლემა, გვერდების სიებით) მიმაგრებულია HTML ფაილად. გახსენით ნებისმიერ ბრაუზერში ან გადაუგზავნეთ დეველოპერს."))}</p>
{btn}{md}
<p style="margin:14px 0 0">{e(L("Want a hand fixing anything? Just reply to this email and tell us what matters most. We reply with what's worth fixing first and a fixed price.",
                               "გჭირდებათ დახმარება გასწორებაში? უბრალოდ უპასუხეთ ამ წერილს და მოგვწერეთ, რა არის თქვენთვის მთავარი. გიპასუხებთ, რისი გასწორება ღირს პირველ რიგში და რა ეღირება."))}</p>
</td></tr>
<tr><td style="height:16px"></td></tr>
{('<tr><td style="font-size:14px"><h2 style="font-size:16px;margin:0 0 6px">' + e(L("Safe to ignore", "შეგიძლიათ ყურადღება არ მიაქციოთ")) + '</h2><ul style="margin:0;padding-left:18px;color:' + MUTED + '">' + ign + '</ul></td></tr>') if ign else ''}
{('<tr><td style="font-size:14px;padding-top:12px"><h2 style="font-size:16px;margin:0 0 6px">' + e(L("What's already good", "რა არის უკვე კარგად")) + '</h2><ul style="margin:0;padding-left:18px;color:' + MUTED + '">' + good + '</ul></td></tr>') if good else ''}
<tr><td style="font-size:12px;color:{MUTED};padding-top:22px">Colchis Lab · <a href="{L('https://colchislab.com/', 'https://colchislab.com/ka/')}" style="color:{MUTED}">colchislab.com</a><br>
{e(L("You got this email because you asked for this report on our audit page. We send the report and one follow-up, nothing else.",
     "ეს წერილი მიიღეთ, რადგან ეს ანგარიში ჩვენი აუდიტის გვერდზე მოითხოვეთ. გიგზავნით მხოლოდ ანგარიშს და ერთ შემდგომ წერილს."))}</td></tr>
</table></td></tr></table></body></html>"""
    return subject, text, h
