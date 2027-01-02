#!/usr/bin/env python3
"""
build.py — Fetches data from the ORCID public API and generates a static index.html.
Run locally or via GitHub Actions.
"""

import json
import urllib.request
import urllib.error
import re
import sys
from datetime import datetime, timezone

ORCID_ID = '0000-0002-0809-2427'
API_BASE = f'https://pub.orcid.org/v3.0/{ORCID_ID}'
HEADERS  = {'Accept': 'application/json'}

# ── Helpers ──────────────────────────────────────────────────────────────────

def fetch(path):
    url = API_BASE + path
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        # Abort, so that an ORCID outage never overwrites the live page with an empty one.
        sys.exit(f'Error: could not fetch {path}: {e}')

def esc(s):
    """Minimal HTML escaping."""
    if not s:
        return ''
    return (str(s)
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('"', '&quot;'))

def years(start, end):
    s = (start or {}).get('year', {}).get('value', '')
    e = (end   or {}).get('year', {}).get('value', '')
    if not s:
        return ''
    return f'{s}–{e}' if e else f'{s}–'

# ── Fetch all data ────────────────────────────────────────────────────────────

print('Fetching ORCID data...')

d_edu        = fetch('/educations')    or {}
d_qual       = fetch('/qualifications') or {}
d_emp        = fetch('/employments')   or {}
d_kw         = fetch('/keywords')      or {}
d_urls       = fetch('/researcher-urls') or {}
d_works      = fetch('/works')         or {}
d_fundings   = fetch('/fundings')      or {}

# ── Education ─────────────────────────────────────────────────────────────────

def extract_affiliations(data, summary_key):
    return [
        s[summary_key]
        for g in (data.get('affiliation-group') or [])
        for s in (g.get('summaries') or [])
        if s.get(summary_key)
    ]

edu_items = (
    extract_affiliations(d_edu,  'education-summary') +
    extract_affiliations(d_qual, 'qualification-summary')
)
edu_items.sort(key=lambda e: int(
    (e.get('end-date') or e.get('start-date') or {}).get('year', {}).get('value', 0) or 0
), reverse=True)

def render_cv_rows(items):
    if not items:
        return '<tr><td colspan="2" style="color:var(--ink-faint);padding:1rem 0;font-size:.85rem;">Keine Einträge in ORCID.</td></tr>'
    rows = []
    for e in items:
        org  = esc(e.get('organization', {}).get('name', ''))
        dept = esc(e.get('department-name', '') or '')
        org_full = f'{org}, {dept}' if dept else org
        rows.append(f'''<tr>
          <td>{esc(years(e.get("start-date"), e.get("end-date")))}</td>
          <td><strong>{esc(e.get("role-title", ""))}</strong>
          <em>{org_full}</em></td>
        </tr>''')
    return '\n'.join(rows)

education_html   = render_cv_rows(edu_items)

# ── Employment ────────────────────────────────────────────────────────────────

emp_items = [
    s['employment-summary']
    for g in (d_emp.get('affiliation-group') or [])
    for s in (g.get('summaries') or [])
    if s.get('employment-summary')
]
emp_items.sort(key=lambda e: e.get('end-date', {}).get('year', {}).get('value', '9999') if e.get('end-date') else '9999', reverse=True)
employment_html = render_cv_rows(emp_items)

# ── Keywords ──────────────────────────────────────────────────────────────────

kws = [k['content'] for k in (d_kw.get('keyword') or []) if k.get('content')]
if kws:
    keywords_html = '<div class="keyword-cloud">' + ''.join(f'<span class="keyword">{esc(k)}</span>' for k in kws) + '</div>'
    keywords_section_style = ''
else:
    keywords_html = ''
    keywords_section_style = 'display:none;'

# ── Researcher URLs ───────────────────────────────────────────────────────────

urls = d_urls.get('researcher-url') or []
if urls:
    urls_html  = '<br>'.join(
        f'<a href="{esc(u.get("url", {}).get("value", ""))}" target="_blank" rel="noopener">'
        f'{esc(u.get("url-name") or u.get("url", {}).get("value", ""))} →</a>'
        for u in urls
    )
    urls_card_style = ''
else:
    urls_html       = ''
    urls_card_style = 'display:none;'

# ── Publications ──────────────────────────────────────────────────────────────

TYPE_MAP = {
    'book':              {'key': 'book',         'de': 'Buch',                 'en': 'Book'},
    'edited-book':       {'key': 'book',         'de': 'Herausgeberband',      'en': 'Edited Volume'},
    'journal-article':   {'key': 'article',      'de': 'Zeitschriftenartikel', 'en': 'Journal Article'},
    'journal-issue':     {'key': 'specialissue', 'de': 'Themenheft',           'en': 'Special Issue'},
    'book-chapter':      {'key': 'chapter',      'de': 'Buchkapitel',          'en': 'Book Chapter'},
    'conference-paper':  {'key': 'chapter',      'de': 'Konferenzbeitrag',     'en': 'Conference Paper'},
    'report':            {'key': 'report',       'de': 'Bericht',              'en': 'Report'},
    'working-paper':     {'key': 'report',       'de': 'Working Paper',        'en': 'Working Paper'},
    'dissertation':      {'key': 'book',         'de': 'Dissertation',         'en': 'Dissertation'},
    'magazine-article':  {'key': 'other',        'de': 'Magazinartikel',       'en': 'Magazine Article'},
    'newspaper-article': {'key': 'other',        'de': 'Zeitungsartikel',      'en': 'Newspaper Article'},
    'book-review':       {'key': 'other',        'de': 'Rezension',            'en': 'Book Review'},
    'review':            {'key': 'other',        'de': 'Rezension',            'en': 'Review'},
    'online-resource':   {'key': 'other',        'de': 'Online-Ressource',     'en': 'Online Resource'},
    'lecture-speech':    {'key': 'other',        'de': 'Vortrag',              'en': 'Lecture / Speech'},
    'translation':       {'key': 'other',        'de': 'Übersetzung',          'en': 'Translation'},
    'other':             {'key': 'other',        'de': 'Sonstiges',            'en': 'Other'},
    'undefined':         {'key': 'other',        'de': 'Sonstiges',            'en': 'Other'},
}

def map_type(t):
    key = (t or '').lower().replace('_', '-')
    return TYPE_MAP.get(key, {'key': 'other', 'de': t or 'Sonstiges', 'en': t or 'Other'})

groups = d_works.get('group') or []
works = []
for g in groups:
    summaries = g.get('work-summary') or []
    best = next((s for s in summaries if s.get('title')), summaries[0] if summaries else None)
    if best:
        works.append(best)

works.sort(key=lambda w: int((w.get('publication-date') or {}).get('year', {}).get('value', 0) or 0), reverse=True)
pub_count = len(works)

by_year = {}
for w in works:
    y = (w.get('publication-date') or {}).get('year', {}).get('value') or 'n.d.'
    by_year.setdefault(y, []).append(w)

pub_items_html = []
for year in sorted(by_year.keys(), key=lambda y: '0000' if y == 'n.d.' else y, reverse=True):
    pub_items_html.append(f'<div class="pub-year-group"><div class="pub-year">{esc(year)}</div>')
    for w in by_year[year]:
        title     = esc(w.get('title', {}).get('title', {}).get('value', '') or '(Kein Titel)')
        type_info = map_type(w.get('type'))
        ext_ids   = (w.get('external-ids') or {}).get('external-id') or []
        doi_entry = next((e for e in ext_ids if e.get('external-id-type') == 'doi'), None)
        doi_url   = f'https://doi.org/{doi_entry["external-id-value"]}' if doi_entry else None
        title_html = f'<a href="{esc(doi_url)}" target="_blank" rel="noopener">{title}</a>' if doi_url else title
        journal = esc((w.get('journal-title') or {}).get('value', '') or '')
        journal_html = f'<div class="pub-meta">{journal}</div>' if journal else ''
        pub_items_html.append(f'''<div class="pub-item" data-type="{esc(type_info["key"])}">
          <div class="pub-bar"></div>
          <div>
            <div class="pub-title">{title_html}</div>
            {journal_html}
            <span class="pub-type-tag de">{esc(type_info["de"])}</span>
            <span class="pub-type-tag en">{esc(type_info["en"])}</span>
          </div>
        </div>''')
    pub_items_html.append('</div>')

publications_html = '\n'.join(pub_items_html) if pub_items_html else '<p style="color:var(--ink-faint);font-style:italic;">Keine Publikationen gefunden.</p>'

# ── Funding ───────────────────────────────────────────────────────────────────

FUNDING_TYPE_LABELS = {
    'grant':    {'de': 'Grant',        'en': 'Grant'},
    'contract': {'de': 'Auftrag',      'en': 'Contract'},
    'award':    {'de': 'Auszeichnung', 'en': 'Award'},
    'salary':   {'de': 'Stipendium',   'en': 'Salary'},
    'salary-award': {'de': 'Stipendium', 'en': 'Salary Award'},
    'other':    {'de': 'Sonstiges',    'en': 'Other'},
}

funding_summaries = [
    s
    for g in (d_fundings.get('group') or [])
    for s in (g.get('funding-summary') or [])
    if s
]
funding_summaries.sort(key=lambda s: int(
    (s.get('end-date') or s.get('start-date') or {}).get('year', {}).get('value', 0) or 0
), reverse=True)

print(f'  Fetching {len(funding_summaries)} funding details...')
funding_cards_html = []
for s in funding_summaries:
    put_code  = s.get('put-code')
    detail    = fetch(f'/funding/{put_code}') if put_code else None
    title     = esc(s.get('title', {}).get('title', {}).get('value', '') or '(Kein Titel)')
    type_key  = (s.get('type') or 'other').lower()
    type_label = FUNDING_TYPE_LABELS.get(type_key, FUNDING_TYPE_LABELS['other'])
    funder    = esc(s.get('organization', {}).get('name', '') or '')
    ext_url = ((detail or {}).get('url') or {}).get('value') if detail else None
    href      = esc(ext_url or f'https://orcid.org/{ORCID_ID}')
    funder_html = f'<div class="project-funder">{funder}</div>' if funder else ''
    funding_cards_html.append(f'''<div class="project-card">
        <div class="project-type-band" data-type="{esc(type_key)}">
          <span class="de">{esc(type_label["de"])}</span>
          <span class="en">{esc(type_label["en"])}</span>
        </div>
        <div class="project-body">
          <h3 class="project-title">{title}</h3>
          {funder_html}
          <a class="project-link" href="{href}" target="_blank" rel="noopener">
            <span class="de">Mehr erfahren →</span>
            <span class="en">Read more →</span>
          </a>
        </div>
      </div>''')

funding_html = '\n'.join(funding_cards_html) if funding_cards_html else '<p style="color:var(--ink-faint);font-style:italic;">Keine Einträge in ORCID.</p>'

# ── Research years ────────────────────────────────────────────────────────────

research_years = str(datetime.now().year - 2013) + '+'

# ── Build timestamp ───────────────────────────────────────────────────────────

build_date = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')

# ── Assemble HTML ─────────────────────────────────────────────────────────────

CSS = '''
@font-face { font-family: 'Roboto Slab'; src: url('fonts/roboto-slab-latin-400-normal.woff2') format('woff2'); font-weight: 400; font-style: normal; font-display: swap; }
@font-face { font-family: 'Roboto Slab'; src: url('fonts/roboto-slab-latin-700-normal.woff2') format('woff2'); font-weight: 700; font-style: normal; font-display: swap; }
@font-face { font-family: 'Roboto'; src: url('fonts/roboto-latin-400-normal.woff2') format('woff2'); font-weight: 400; font-style: normal; font-display: swap; }
@font-face { font-family: 'Roboto'; src: url('fonts/roboto-latin-400-italic.woff2') format('woff2'); font-weight: 400; font-style: italic; font-display: swap; }

:root { --ink:#1a1a1a; --light:#666; --rule:#ddd; --green:#488a54; --slab:'Roboto Slab',Georgia,serif; --sans:'Roboto',system-ui,sans-serif; --big:clamp(1.15rem,2.5vw,1.75rem); }
* { box-sizing:border-box; margin:0; padding:0; }
body { background:#fff; color:var(--ink); font:400 1rem/1.6 var(--sans); min-height:100vh; display:flex; flex-direction:column; }
a { color:inherit; }
body.lang-en .de, body.lang-de .en { display:none; }
.nav { font:400 var(--big)/1.22 var(--slab); }
.nav a { text-decoration:none; }
.nav a:hover { color:var(--green); }
.nav a.active { color:var(--green); font-weight:700; }

/* start page */
#home { position:relative; min-height:calc(100vh - 3rem); }
.name { position:absolute; top:3vw; left:2.7vw; font:400 var(--big)/1.22 var(--slab); }
#home .nav { position:absolute; top:3vw; left:70%; display:flex; flex-direction:column; }
#home img { display:block; width:min(44vw,70vh); margin:0 auto; padding-top:0; position:relative; top:13vw; mix-blend-mode:multiply; pointer-events:none; }

/* section pages */
#sub { display:none; flex:1; flex-direction:column; padding:3vw 4vw 2rem; }
body.inner #home { display:none; }
body.inner #sub { display:flex; }
#sub .nav { display:flex; flex-wrap:wrap; column-gap:.5em; }
#sub .nav a:not(:last-child)::after { content:'·'; margin-left:.5em; color:var(--ink); font-weight:400; }
.layout { flex:1; display:grid; grid-template-columns:minmax(0,69fr) minmax(0,23fr); gap:3vw; align-items:start; padding-top:3rem; }
.side { display:block; width:46%; margin:0 auto; }
.layout > a { position:sticky; top:35vh; margin-top:22vh; }
.layout > div { align-self:stretch; display:flex; flex-direction:column; }
.view { display:none; }
.view.current { display:block; }
#forschung.current { margin:auto 0; }
.research { font:italic 400 clamp(1.1rem,2.3vw,1.6rem)/1.28 var(--sans); text-align:center; }
h2 { font:700 1.3rem/1.3 var(--slab); margin:2rem 0 .8rem; }
.view h2:first-child { margin-top:0; }

.cv-table { width:100%; border-collapse:collapse; }
.cv-table tr { border-bottom:1px solid var(--rule); }
.cv-table td { padding:.8rem 0; vertical-align:top; }
.cv-table td:first-child { width:8rem; color:var(--light); white-space:nowrap; padding-right:1rem; }
.cv-table em { display:block; color:var(--light); }

.pub-filters { display:flex; flex-wrap:wrap; gap:.2rem 1.2rem; margin-bottom:2rem; }
.pub-filter, .lang button { background:none; border:0; cursor:pointer; font:400 1rem var(--slab); color:var(--ink); }
.pub-filter.active, .lang button.active { color:var(--green); font-weight:700; }
.pub-year-group { margin-bottom:2rem; }
.pub-year { font:700 1.1rem var(--slab); border-bottom:1px solid var(--rule); }
.pub-item { padding:.7rem 0; }
.pub-title { font-style:italic; font-size:1.1rem; line-height:1.4; }
.pub-meta, .pub-type-tag, .project-funder { color:var(--light); font-size:.85rem; }

.project-card { padding:1rem 0; border-bottom:1px solid var(--rule); }
.project-type-band { color:var(--green); font-size:.85rem; }
.project-title { font:700 1.1rem/1.35 var(--slab); }
.contact p { margin-bottom:1.2rem; }

footer { display:flex; flex-wrap:wrap; justify-content:space-between; gap:.5rem; padding:.6rem 2.7vw; font-size:.75rem; color:var(--light); }
.lang button { font-size:.8rem; margin-left:.6rem; }

/* drawing stands on the bottom edge of the start page */
#home { min-height:100vh; min-height:100svh; }
#home img { position:absolute; top:auto; bottom:0; left:50%; transform:translateX(-50%); }
body:not(.inner) footer { position:absolute; bottom:0; left:0; right:0; pointer-events:none; }
body:not(.inner) footer a, body:not(.inner) footer button { pointer-events:auto; }
body:not(.inner) .source { display:none; }
.who { align-self:flex-start; font:400 1.05rem var(--slab); color:var(--light); text-decoration:none; margin-bottom:.6rem; }
.who:hover { color:var(--green); }
.pub-filters { gap:.3rem 1rem; }
.pub-filter { font:400 .85rem var(--sans); color:var(--light); padding:0; }
.pub-filter.active { color:var(--green); font-weight:400; text-decoration:underline; text-underline-offset:.35em; }

@media (max-width:700px) {
  .name { top:1.5rem; left:1.2rem; }
  #home .nav { top:6rem; left:1.2rem; }
  #home img { width:90vw; }
  #home { min-height:max(100svh, calc(17rem + 90vw)); }
  body:not(.inner) footer { top:6rem; bottom:auto; left:auto; right:1.2rem; padding:0; flex-direction:column; align-items:flex-end; }
  #sub { padding:1.5rem 1.2rem; }
  .layout { grid-template-columns:1fr; padding-top:2rem; }
  .layout > a { display:none; }
  .cv-table td:first-child { width:6rem; white-space:normal; }
}
'''

SEO = '''
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="canonical" href="https://michaelgeiss.net">
  <title>Michael Geiss</title>

  <!-- SEO: Meta-Tags -->
  <meta name="description" content="Michael Geiss – Professor für Erziehungswissenschaft an der Pädagogischen Hochschule Zürich. Forschung zu Bildungsgeschichte, Technologie und Governance.">
  <meta name="author" content="Michael Geiss">
  <meta name="robots" content="index, follow">

  <!-- SEO: Open Graph -->
  <meta property="og:title" content="Michael Geiss – Professor of Education">
  <meta property="og:description" content="Research at the intersection of history of education, technology, and governance.">
  <meta property="og:type" content="profile">
  <meta property="og:url" content="https://michaelgeiss.net">
  <meta property="og:image" content="https://michaelgeiss.net/drawing.jpg">

  <!-- SEO: Strukturierte Daten -->
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "Person",
    "name": "Michael Geiss",
    "jobTitle": "Professor of Education",
    "affiliation": {
      "@type": "Organization",
      "name": "Pädagogische Hochschule Zürich"
    },
    "email": "michael.geiss@phzh.ch",
    "sameAs": ["https://orcid.org/0000-0002-0809-2427"]
  }
  </script>

'''

JS = r'''<script>
function setLang(lang) {
  document.body.classList.remove('lang-de', 'lang-en');
  document.body.classList.add('lang-' + lang);
  document.documentElement.lang = lang;
  document.getElementById('btn-de').classList.toggle('active', lang === 'de');
  document.getElementById('btn-en').classList.toggle('active', lang === 'en');
  try { localStorage.setItem('lang', lang); } catch (e) {}
}
let saved; try { saved = localStorage.getItem('lang'); } catch (e) {}
setLang(saved || 'en');

function route() {
  const id = location.hash.slice(1);
  const view = [...document.querySelectorAll('.view')].find(v => v.id === id);
  document.body.classList.toggle('inner', !!view);
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('current', v === view));
  document.querySelectorAll('.nav a').forEach(a => a.classList.toggle('active', a.hash === '#' + id));
  window.scrollTo(0, 0);
}
addEventListener('hashchange', route);
route();

function filterPubs(type) {
  document.querySelectorAll('.pub-filter').forEach(b => b.classList.toggle('active', b.dataset.filter === type));
  document.querySelectorAll('.pub-item').forEach(i => { i.style.display = (type === 'all' || i.dataset.type === type) ? '' : 'none'; });
  document.querySelectorAll('.pub-year-group').forEach(g => {
    g.style.display = [...g.querySelectorAll('.pub-item')].some(i => i.style.display !== 'none') ? '' : 'none';
  });
}
</script>
</body>
</html>
'''

BODY = f'''<body class="lang-en">
<noscript><style>#sub{{display:flex}} .view{{display:block;margin-bottom:3rem}}</style></noscript>

<div id="home">
  <h1 class="name">Michael Geiss<br><span class="de">Erziehungswissenschaft</span><span class="en">Education Studies</span></h1>
  <nav class="nav"><a href="#vita"><span class="de">Vita</span><span class="en">Vita</span></a><a href="#forschung"><span class="de">Forschung</span><span class="en">Research</span></a><a href="#publikationen"><span class="de">Publikationen</span><span class="en">Publications</span></a><a href="#projekte"><span class="de">Projekte</span><span class="en">Projects</span></a><a href="#kontakt"><span class="de">Kontakt</span><span class="en">Contact</span></a></nav>
  <img src="drawing.jpg" alt="">
</div>

<div id="sub">
  <a class="who" href="#">Michael Geiss</a>
  <nav class="nav"><a href="#vita"><span class="de">Vita</span><span class="en">Vita</span></a><a href="#forschung"><span class="de">Forschung</span><span class="en">Research</span></a><a href="#publikationen"><span class="de">Publikationen</span><span class="en">Publications</span></a><a href="#projekte"><span class="de">Projekte</span><span class="en">Projects</span></a><a href="#kontakt"><span class="de">Kontakt</span><span class="en">Contact</span></a></nav>
  <main class="layout">
    <div>
      <section class="view" id="vita">
        <p class="de">Leiter Zentrum Bildung und Digitaler Wandel &amp; Professor für Erziehungswissenschaft, Pädagogische Hochschule Zürich</p>
        <p class="en">Head of the Centre for Education and Digital Transformation &amp; Professor of Education, Zurich University of Teacher Education</p>
        <h2 class="de">Ausbildung</h2><h2 class="en">Education</h2>
        <table class="cv-table">{education_html}</table>
        <h2 class="de">Anstellungen</h2><h2 class="en">Employment</h2>
        <table class="cv-table">{employment_html}</table>
      </section>
      <section class="view" id="forschung">
        <p class="research de">In meiner Forschung beschäftige ich mich mit der Rolle von Bildungspolitik und öffentlicher Verwaltung im digitalen Wandel. Politik hat viel mit Geld und Interessen zu tun, daher versuche ich, politische Einflusssphären und ökonomische Ressourcen systematisch mitzudenken.  Aktuelle Entwicklungen lassen sich aus meiner Sicht nur verstehen, wenn man ihre Geschichte kennt. Wer nicht jedem Trend hinterherlaufen möchte, sollte wissen, wie das öffentliche Bildungswesen zu dem geworden ist, was es heute ist.</p>
        <p class="research en">My research examines the role of education policy and public administration in digital transformation. Politics is closely tied to money and interests, so I try to take political spheres of influence and economic resources systematically into account. In my view, current developments can only be understood by knowing their history. Anyone who does not want to chase every trend should know how public education became what it is today.</p>
      </section>
      <section class="view" id="publikationen">
        <div class="pub-filters">
      <button class="pub-filter active" onclick="filterPubs('all')" data-filter="all">
        <span class="de">Alle</span><span class="en">All</span>
      </button>
      <button class="pub-filter" onclick="filterPubs('book')" data-filter="book">
        <span class="de">Bücher und Herausgeberbände</span><span class="en">Books and Edited Volumes</span>
      </button>
      <button class="pub-filter" onclick="filterPubs('specialissue')" data-filter="specialissue">
        <span class="de">Thementeile</span><span class="en">Special Issues</span>
      </button>
      <button class="pub-filter" onclick="filterPubs('article')" data-filter="article">
        <span class="de">Artikel</span><span class="en">Articles</span>
      </button>
      <button class="pub-filter" onclick="filterPubs('chapter')" data-filter="chapter">
        <span class="de">Buchkapitel</span><span class="en">Chapters</span>
      </button>
      <button class="pub-filter" onclick="filterPubs('report')" data-filter="report">
        <span class="de">Berichte</span><span class="en">Reports</span>
      </button>
      <button class="pub-filter" onclick="filterPubs('other')" data-filter="other">
        <span class="de">Andere</span><span class="en">Other</span>
      </button>
    </div>
        <div id="publications-list">{publications_html}</div>
      </section>
      <section class="view" id="projekte">{funding_html}</section>
      <section class="view contact" id="kontakt">
        <p>Pädagogische Hochschule Zürich<br>Zentrum Bildung und Digitaler Wandel</p>
        <p><a href="mailto:michael.geiss@phzh.ch">michael.geiss@phzh.ch</a></p>
        <p><a href="https://orcid.org/{ORCID_ID}" target="_blank" rel="noopener">ORCID {ORCID_ID}</a></p>
        <p style="{urls_card_style}">{urls_html}</p>
      </section>
    </div>
    <a href="#"><img class="side" src="drawing.jpg" alt="Home"></a>
  </main>
</div>

<footer>
  <span>© {datetime.now().year} Michael Geiss · <a href="/impressum.html">Impressum</a><span class="source"> · <span class="de">Daten via</span><span class="en">Data via</span> ORCID · Built {build_date}</span></span>
  <span class="lang"><button onclick="setLang('de')" id="btn-de">DE</button><button onclick="setLang('en')" id="btn-en">EN</button></span>
</footer>
'''

html = '<!DOCTYPE html>\n<html lang="en">\n<head>' + SEO + '<style>' + CSS + '</style>\n</head>\n' + BODY + JS

with open('index.html', 'w', encoding='utf-8') as f:
    f.write(html)

print(f'Done. index.html written ({pub_count} publications, {len(funding_summaries)} funding entries, built {build_date})')
