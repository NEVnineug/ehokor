"""Static site generator for the Ехокор redesign.

python3 tools/build.py            -> dist/     (production: root-absolute pretty URLs)
python3 tools/build.py --portable -> preview/  (relative links with index.html; works from any folder)
python3 tools/build.py --base=/ehokor --out=_site -> site served from a sub-path (e.g. GitHub Pages project site)
"""
import json, os, re, sys, shutil, math, html as H
from datetime import date
from bs4 import BeautifulSoup
from urllib.parse import unquote
from jinja2 import Environment, FileSystemLoader

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PORTABLE = '--portable' in sys.argv
_arg = lambda k: next((a.split('=', 1)[1] for a in sys.argv if a.startswith(k + '=')), None)
BASE = '' if PORTABLE else (_arg('--base') or '').rstrip('/')
OUT = os.path.abspath(_arg('--out') or os.path.join(ROOT, 'preview' if PORTABLE else 'dist'))
SITE_URL = 'https://ehokor.com.ua'
D = json.load(open(os.path.join(ROOT, 'data', 'site.json'), encoding='utf-8'))
# WordPress slugs with percent-encoded non-latin characters (apostrophe, emoji) -> clean ASCII slugs
_raw = json.dumps(D, ensure_ascii=False)
SLUG_FIX = {}
for _m in set(re.findall(r'/([a-z0-9-]*(?:%[0-9a-fA-F]{2})+[a-z0-9%-]*)/', _raw)):
    SLUG_FIX['/' + _m + '/'] = '/' + re.sub(r'-{2,}', '-', re.sub(r'(%[0-9a-fA-F]{2})+', lambda q: '' if unquote(q.group(0)) in ('ʼ', '’', "'") else '-', _m)).strip('-') + '/'
for _a, _b in SLUG_FIX.items():
    _raw = _raw.replace(_a, _b)
D = json.loads(_raw)

# ------------------------------------------------------------------ constants (from the original site)
C = {
    'name': 'Медичний центр «Ехокор»',
    'since': 2008,
    'address': 'м. Львів, вул. Угорська, 17',
    'address_short': 'вул. Угорська, 17',
    'maps': 'https://www.google.com/maps/search/?api=1&query=%D0%9C%D0%B5%D0%B4%D0%B8%D1%87%D0%BD%D0%B8%D0%B9+%D1%86%D0%B5%D0%BD%D1%82%D1%80+%D0%95%D1%85%D0%BE%D0%BA%D0%BE%D1%80+%D0%9B%D1%8C%D0%B2%D1%96%D0%B2+%D0%A3%D0%B3%D0%BE%D1%80%D1%81%D1%8C%D0%BA%D0%B0+17',
    'phone1': '098 881 4499', 'phone1_href': 'tel:+380988814499',
    'phone2': '050 430 5562', 'phone2_href': 'tel:+380504305562',
    'email': 'info@ehokor.com.ua',
    'telegram': 'https://t.me/Exocor_bot?start=AHa5Me4p9Su2sQBExY', 'telegram_num': '095 552 3101',
    'viber': 'viber://chat?number=%2B380988814499', 'viber_num': '098 881 4499',
    'facebook': 'https://www.facebook.com/profile.php?id=100063469216266',
    'instagram': 'https://www.instagram.com/ehokor_lviv/',
    'youtube': 'https://www.youtube.com/@medcenter_ehokor',
    'ai': 'https://sleepcheck-ai.ehokor.com.ua/',
    'license': 'Ліцензія МОЗ України №281981 від 28.11.2013 року',
    'hours': [('Понеділок – пʼятниця', '08:00 – 19:00'), ('Субота', '08:00 – 17:00'), ('Неділя', 'вихідний')],
    'hours_short': 'Пн–Пт 08:00–19:00 · Сб 08:00–17:00',
    'year': date.today().year,
}

# ------------------------------------------------------------------ helpers
def slugify(s):
    tr = dict(zip('абвгґдеєжзиіїйклмнопрстуфхцчшщьюя', ['a','b','v','h','g','d','e','ie','zh','z','y','i','i','i','k','l','m','n','o','p','r','s','t','u','f','kh','ts','ch','sh','shch','','iu','ia']))
    s = ''.join(tr.get(ch, ch) for ch in s.lower())
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:60] or 'section'

def parse_price(p):
    if not p or '%' in p: return None
    m = re.search(r'(\d[\d\s]*)', p.replace('\xa0', ' '))
    if not m: return None
    v = int(re.sub(r'\s', '', m.group(1)))
    return v if v >= 100 else None

def fmt_price(v):
    return f'{v:,}'.replace(',', '\u202f') + '\u00a0грн'

def min_price(groups):
    vals = [parse_price(r.get('price')) for g in groups for r in g['rows'] if r.get('price')]
    vals = [v for v in vals if v]
    return min(vals) if vals else None

def consult_price(groups):
    for g in groups:
        for r in g['rows']:
            if r.get('price') and re.match(r'^Консультація', r.get('name', '')):
                v = parse_price(r['price'])
                if v: return v
    return None

def clean_price(p):
    p = (p or '').replace('\xa0', ' ').strip().rstrip('.')
    if re.fullmatch(r'[\d\s]+', p):
        p += ' грн'
    # thousands separator with a narrow no-break space: 3200 -> 3 200
    def _fmt(m):
        v = int(re.sub(r'\s', '', m.group(0)))
        return f'{v:,}'.replace(',', '\u202f') if v >= 1000 else m.group(0)
    p = re.sub(r'\d+(?: \d{3})*', _fmt, p)
    return p.replace(' грн', '\u00a0грн')

def first_sentence(t, limit=170):
    t = re.sub(r'\s+', ' ', t).strip()
    if len(t) <= limit: return t
    cut = t[:limit]
    m = list(re.finditer(r'[.!?](\s|$)', cut))
    if m and m[-1].end() > 60:
        return cut[:m[-1].end()].strip()
    return cut.rsplit(' ', 1)[0].rstrip(',;:—-') + '…'

def plain(html):
    return BeautifulSoup(html or '', 'html.parser').get_text(' ', strip=True)

def ua_date(iso):
    if not iso: return ''
    months = ['січня','лютого','березня','квітня','травня','червня','липня','серпня','вересня','жовтня','листопада','грудня']
    y, m, d = iso.split('-')
    return f'{int(d)} {months[int(m)-1]} {y}'

def read_minutes(html):
    return max(1, round(len(plain(html).split()) / 180))

# ------------------------------------------------------------------ URL handling
CUR = {'path': '/'}
def u(target):
    if not target: return '#'
    if re.match(r'^(https?:|mailto:|tel:|viber:|#|data:)', target): return target
    if target.startswith('IMG:'): target = '/img/' + target[4:]
    hash_ = ''
    if '#' in target:
        target, hash_ = target.split('#', 1); hash_ = '#' + hash_
    if not target: return hash_ or '#'
    if not PORTABLE:
        return BASE + target + hash_
    t = target
    if t.endswith('/'): t += 'index.html'
    cur_dir = CUR['path'] if CUR['path'].endswith('/') else os.path.dirname(CUR['path']) + '/'
    rel = os.path.relpath(t, cur_dir)
    return rel + hash_

def img(name):
    return u('/img/' + name) if name else ''

KNOWN = set()
def rewrite_html(html):
    def fix_href(m):
        href = m.group(2)
        if href.startswith('/wp-content') or href.startswith('/wp-'):
            return m.group(0)
        return f'{m.group(1)}"{u(href)}"'
    html = re.sub(r'(href=)"([^"]+)"', fix_href, html)
    html = re.sub(r'src="IMG:([^"]+)"', lambda m: f'src="{img(m.group(1))}" loading="lazy" decoding="async"', html)
    return html

def prepare_content(html, lead_from_content=True):
    """Add ids to headings, build TOC, youtube placeholders, optionally pull lead paragraph."""
    s = BeautifulSoup(html or '', 'html.parser')
    # paragraphs glued together with <br><br> become separate paragraphs
    for p in list(s.find_all('p')):
        if len(p.find_all('br')) and re.search(r'<br/?>\s*(<br/?>)?', str(p)) and len(p.get_text()) > 300:
            parts = re.split(r'(?:\s*<br/?>\s*)+', p.decode_contents())
            parts = [x.strip() for x in parts if BeautifulSoup(x, 'html.parser').get_text(strip=True)]
            if len(parts) > 1:
                for x in parts:
                    np_ = s.new_tag('p'); np_.append(BeautifulSoup(x, 'html.parser')); p.insert_before(np_)
                p.decompose()
    lead = ''
    if lead_from_content:
        els = [e for e in s.children if getattr(e, 'name', None)]
        if len(els) >= 2 and els[0].name == 'h2' and els[0].get_text(strip=True).lower() in ('вступ', 'опис') and els[1].name == 'p':
            if len(els[1].get_text()) <= 520:
                lead = str(els[1].decode_contents()); els[0].decompose(); els[1].decompose()
        elif els and els[0].name == 'p' and 40 < len(els[0].get_text()) <= 520 and not els[0].find('img'):
            lead = str(els[0].decode_contents()); els[0].decompose()
    # content that starts its outline at h3 (no h2) is promoted one level, so headings follow h1 in order
    if not s.find('h2') and s.find('h3'):
        for lvl in (3, 4, 5):
            for h in s.find_all(f'h{lvl}'): h.name = f'h{lvl-1}'
    # paragraphs written as "– item" become a real list
    run = []
    def flush():
        if len(run) >= 2:
            ul = s.new_tag('ul')
            run[0].insert_before(ul)
            for pp in run:
                li = s.new_tag('li')
                txt = pp.decode_contents().lstrip()
                txt = re.sub(r'^[–—-]\s*', '', txt)
                li.append(BeautifulSoup(txt, 'html.parser'))
                ul.append(li); pp.decompose()
        run.clear()
    for el in list(s.children):
        if getattr(el, 'name', None) == 'p' and re.match(r'^\s*[–—-]\s', el.get_text()):
            run.append(el)
        elif getattr(el, 'name', None):
            flush()
    flush()
    for st in s.find_all('strong'):
        if st.get_text(strip=True).startswith('Пропонований текст'):
            st.decompose()
    toc, used = [], set()
    for h in s.find_all(['h2', 'h3']):
        hid = slugify(h.get_text())
        while hid in used: hid += '-2'
        used.add(hid); h['id'] = hid
        if h.name == 'h2': toc.append({'id': hid, 'title': h.get_text(' ', strip=True)})
    for d in s.select('div[data-yt]'):
        vid = d['data-yt']
        d.replace_with(BeautifulSoup(
            f'<button class="yt" type="button" data-yt="{vid}" aria-label="Відтворити відео"><span class="yt__inner">'
            f'<span class="yt__play"><svg class="icon icon--fill icon--lg"><use href="#i-play"/></svg></span>'
            f'<span>Дивитися відео</span></span></button>', 'html.parser'))
    for t in s.find_all('table'):
        t['class'] = 'tbl'
    return str(s), toc, lead

def echo_svg(cls, variant='light', n=16, seed=0):
    """Flowing 'echo' lines derived from the logo ribbons."""
    gid = f'eg{variant}{seed}'
    if variant == 'night':
        stops = '<stop offset="0" stop-color="#4DC5D8" stop-opacity="0"/><stop offset=".35" stop-color="#4DC5D8" stop-opacity=".55"/><stop offset=".7" stop-color="#27AAE1" stop-opacity=".45"/><stop offset="1" stop-color="#00A651" stop-opacity="0"/>'
    else:
        stops = '<stop offset="0" stop-color="#00A651" stop-opacity="0"/><stop offset=".3" stop-color="#2BB673" stop-opacity=".55"/><stop offset=".65" stop-color="#27AAE1" stop-opacity=".5"/><stop offset="1" stop-color="#1C75BC" stop-opacity="0"/>'
    paths = []
    for i in range(n):
        k = i / (n - 1)
        y0 = 120 + i * 26
        a = 90 + 140 * math.sin(k * 3.1 + seed)
        b = 60 * math.cos(k * 2.3 + seed)
        d = f'M-40 {y0:.0f} C 260 {y0 - a:.0f}, 520 {y0 + 160 + b:.0f}, 820 {y0 + 20:.0f} S 1180 {y0 - 120 - b:.0f}, 1320 {y0 - 40:.0f}'
        paths.append(f'<path d="{d}" stroke-width="{1.1 + (i % 3) * .35:.2f}" opacity="{.35 + .65 * (1 - abs(k - .5) * 1.6):.2f}"/>')
    return (f'<svg class="{cls}" viewBox="0 0 1280 640" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">'
            f'<defs><linearGradient id="{gid}" x1="0" x2="1">{stops}</linearGradient></defs>'
            f'<g fill="none" stroke="url(#{gid})">{"".join(paths)}</g></svg>')

# ------------------------------------------------------------------ data model
by_path = {}
for coll in ('directions', 'diagnostics', 'uzd'):
    for p in D[coll]:
        by_path[p['path']] = p

ICON = {s['href']: s['icon'] for s in D['home']['services']}
DIR_ORDER = ['/napryamki/somnologiya-2/', '/napryamki/kardiologiya/', '/napryamki/nevrologiya/', '/napryamki/dityacha-nevrologiya/',
             '/napryamki/dytyacha-psyhiatriya/', '/napryamki/psyhiatriya/', '/napryamki/terapiya/', '/napryamki/endokrinologiya/',
             '/napryamki/revmatologiya/', '/napryamki/ginekologiya/', '/napryamki/otolaringologiya/', '/napryamki/proktologiya/',
             '/napryamki/travmatologiia/']
NAV_TITLE = {'/napryamki/somnologiya-2/': 'Лабораторія сну'}

def page_title(p):
    return NAV_TITLE.get(p['path'], p['title'])

directions = []
for path in DIR_ORDER:
    p = by_path[path]
    conds, diags = [], []
    for ch in p['children']:
        (conds if ch['href'].startswith('/napryamki/') else diags).append(ch)
    # Терапія in the original menu also groups pulmonology/urology/ENT conditions
    _, _, lead = prepare_content(p['content'])
    directions.append({'path': path, 'title': page_title(p), 'h1': p['title'], 'icon': ICON.get(path), 'conditions': conds,
                       'diags': diags, 'image': p['image'], 'min_price': min_price(p['prices']), 'consult': consult_price(p['prices']),
                       'desc': first_sentence(plain(lead) or plain(p['content']), 150), 'doctors': p['doctors']})
MENU_EXTRA = {  # extra links present in the original mega menu
    '/napryamki/somnologiya-2/': [('/diagnostyka/polisomnografiya/', 'Полісомнографія'), ('/diagnostyka/mslt-test-v-somnologiyi/', 'MSLT тест')],
    '/napryamki/terapiya/': [('/napryamki/pulmonologiya/pnevmoniya/', 'Пневмонія'), ('/napryamki/pulmonologiya/gostrij-bronhit/', 'Гострий бронхіт'),
                             ('/napryamki/otolaringologiya/alergichnij-rinit/', 'Алергічний риніт'), ('/napryamki/urologiya/czistit/', 'Цистит')],
}
for d in directions:
    have = {c['href'] for c in d['conditions'] + d['diags']}
    for href, t in MENU_EXTRA.get(d['path'], []):
        if href not in have and href in by_path:
            (d['diags'] if href.startswith('/diagnostyka') else d['conditions']).append({'href': href, 'title': t})
DIR_BY_PATH = {d['path']: d for d in directions}

def svc_list(coll):
    out = []
    for p in D[coll]:
        out.append({'path': p['path'], 'title': p['title'], 'min_price': min_price(p['prices']), 'image': p['image']})
    return out
DIAG_ORDER = ['eeg-elektroenczefalografiya', 'nichnyj-dobovyj-eeg', 'ehoenczefalografiya', 'enmg', 'polisomnografiya', 'mslt-test-v-somnologiyi',
              'ekg', 'holter', 'dmat', 'veloergometriya', 'spirografiya', 'biomol-med-analiz-stanu-organizmu-na-mikroelementy-po-volossyu']
UZD_ORDER = ['uzd', 'eho-serczya', 'uzd-shhitopodibnoyi-zalozi', 'uzd-cherevnoyi-porozhnini', 'uzd-sudin', 'uzd-sudin-golovi-ta-shiyi', 'uzd-suglobiv',
             'uzd-kulshovogo-sugloba', 'uzd-kolinnogo-sugloba', 'uzd-peredmihurovoyi-zalozi', 'uzd-nirok', 'uzd-molochnih-zaloz', 'uzd-malogo-tazu',
             'uzd-vagitnih', 'uzd-limfovuzliv']
diags = sorted(svc_list('diagnostics'), key=lambda x: DIAG_ORDER.index(x['path'].split('/')[2]) if x['path'].split('/')[2] in DIAG_ORDER else 99)
uzds = sorted(svc_list('uzd'), key=lambda x: UZD_ORDER.index(x['path'].split('/')[2]) if x['path'].split('/')[2] in UZD_ORDER else 99)
for x in uzds:
    if x['path'] == '/uzd/uzd/': x['title'] = 'Що таке УЗД?'

# doctors
doctors = []
for slug in D['doctor_order']:
    d = D['doctors'].get(slug)
    if not d or d in doctors: continue
    doctors.append(d)
for d in D['doctors'].values():
    d['spec_line'] = ', '.join(d['specialties']) if d['specialties'] else ''
    d['first_name'] = d['name']
DOC = D['doctors']
def norm_spec(s):
    s = s.strip().lower()
    s = s.replace('невропатолог', 'невролог')
    return s[:1].upper() + s[1:]
spec_filter = []
for d in doctors:
    tags = set()
    for s in d['specialties']:
        for part in re.split(r',\s*', s):
            if part.strip(): tags.add(norm_spec(part))
    d['tags'] = sorted(tags)
    for t in d['tags']:
        if t not in spec_filter: spec_filter.append(t)
spec_filter.sort()

# posts
posts = D['posts']
CATS = D['categories']
for p in posts:
    p['date_h'] = ua_date(p['published'])
    p['cat_titles'] = [CATS.get(c, c) for c in p['categories']]
    p['minutes'] = read_minutes(p['content'])

# ------------------------------------------------------------------ jinja
env = Environment(loader=FileSystemLoader(os.path.join(ROOT, 'src', 'templates')), autoescape=True, trim_blocks=True, lstrip_blocks=True)
env.globals.update(u=u, img=img, C=C, directions=directions, diags=diags, uzds=uzds, fmt_price=fmt_price, clean_price=clean_price,
                   echo=echo_svg, DOC=DOC, PORTABLE=PORTABLE, CATS=CATS, checkups=D['checkups'], why=D['why'])
env.filters['rw'] = rewrite_html
env.filters['price'] = fmt_price

PAGES = []
def render(path, tpl, **ctx):
    CUR['path'] = path
    ctx.setdefault('canonical', SITE_URL + path)
    ctx['cur'] = path
    ctx['root'] = u('/')
    html = env.get_template(tpl).render(**ctx)
    html = re.sub(r'\n\s*\n+', '\n', html)
    f = os.path.join(OUT, path.lstrip('/'), 'index.html') if path.endswith('/') else os.path.join(OUT, path.lstrip('/'))
    os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, 'w', encoding='utf-8').write(html)
    if path.endswith('/') and ctx.get('index', True): PAGES.append(path)

def doc_cards(slugs):
    return [DOC[s] for s in slugs if s in DOC]

def faq_ok(faq):
    return [f for f in faq if f['q'] and plain(f['a'])]

# ------------------------------------------------------------------ build
if os.path.exists(OUT): shutil.rmtree(OUT)
os.makedirs(OUT)
for sub in ('css', 'js', 'fonts', 'img'):
    shutil.copytree(os.path.join(ROOT, 'src', sub), os.path.join(OUT, sub))

# checkups
CK_IMG = {'adult-checkup': 'ck-adult-general.webp', 'male-checkup': 'ck-adult-men.webp', 'female-checkup': 'ck-adult-women.webp',
          'child-checkup': 'ck-child.webp', 'somnology-checkup': 'ck-somnologic.webp', 'sport-checkup': 'ck-sport.webp'}
CK_TEXT = {  # descriptions from the original checkup page
    'adult-checkup': 'Комплексне обстеження для дорослих, спрямоване на контроль стану серцево-судинної, ендокринної та інших систем організму.',
    'female-checkup': 'Обстеження для жінок, що включає оцінку гормонального фону, репродуктивного здоров’я та профілактику онкологічних ризиків.',
    'male-checkup': 'Чекап, спрямований на контроль ключових показників чоловічого здоров’я: серцево-судинної системи, гормонального фону та простати. Дозволяє виявити ризики на ранніх етапах і підтримувати стабільну фізичну форму.',
    'child-checkup': 'Профілактичне обстеження для дітей різного віку, що дозволяє своєчасно виявити відхилення у розвитку та стані здоров’я.',
    'somnology-checkup': 'Комплексне обстеження для виявлення порушень сну: апное, безсоння та інших розладів, що впливають на якість відпочинку та загальний стан організму.',
    'sport-checkup': 'Обстеження для оцінки фізичної готовності та стану здоров’я спортсменів і любителів активного способу життя. Дозволяє уникнути перевантажень і травм.',
}
CK_ORDER = ['adult-checkup', 'female-checkup', 'male-checkup', 'child-checkup', 'somnology-checkup', 'sport-checkup']
cks = sorted(D['checkups'], key=lambda c: CK_ORDER.index(c['id']))
for c in cks:
    c['img'] = CK_IMG[c['id']]; c['text'] = CK_TEXT[c['id']]; c['title'] = c['name'] + ' чекап'
    c['from'] = min(p['base_price'] for p in c['packages'].values())
env.globals['cks'] = cks
latest = posts[:4]
home_photos = ['dsc05855-hd.webp', D['home']['slides'][1], D['home']['slides'][2]]
counts = {'dirs': len(directions), 'docs': len(doctors), 'diag': len(diags) + len(uzds), 'years': C['year'] - C['since']}
render('/', 'home.html', meta_title=D['home']['meta_title'], meta_description=D['home']['meta_description'],
       slides=D['home']['slides'], photos=home_photos, doctors=doctors, posts=latest, counts=counts, spec_filter=spec_filter,
       sleep=DIR_BY_PATH['/napryamki/somnologiya-2/'], page_kind='home')

# service pages
def service_page(p, kind):
    content, toc, lead = prepare_content(p['content'])
    parent = None
    crumbs = [{'title': 'Головна', 'href': '/'}]
    if kind in ('direction', 'condition'):
        crumbs.append({'title': 'Напрямки', 'href': '/napryamki/'})
        if kind == 'condition':
            par_path = '/'.join(p['path'].split('/')[:3]) + '/'
            parent = by_path.get(par_path)
            if parent: crumbs.append({'title': page_title(parent), 'href': par_path})
    elif kind == 'diagnostic':
        crumbs.append({'title': 'Діагностика', 'href': '/diagnostika/'})
    else:
        crumbs.append({'title': 'УЗД', 'href': '/diagnostika/#uzd'})
    crumbs.append({'title': p['title'], 'href': None})
    conds = [c for c in p['children'] if c['href'].startswith('/napryamki/') and c['href'] in by_path]
    dlinks = [c for c in p['children'] if not c['href'].startswith('/napryamki/') and c['href'] in by_path]
    siblings = []
    if parent:
        siblings = [c for c in parent['children'] if c['href'] != p['path'] and c['href'] in by_path]
        if not conds and not dlinks:
            conds, dlinks = [], []
    docs = doc_cards(p['doctors'])
    prices = [g for g in p['prices'] if g['rows']]
    faqs = faq_ok(p['faq'])
    mp = min_price(prices)
    ctx_label = p['title']
    sections = []
    if prices: sections.append(('prices', 'Ціни'))
    if docs: sections.append(('doctors', 'Лікарі'))
    if content.strip(): sections.append(('about', 'Детальніше'))
    if faqs: sections.append(('faq', 'Питання й відповіді'))
    render(p['path'], 'service.html', p=p, kind=kind, content=content, toc=toc, lead=lead, crumbs=crumbs, conds=conds, dlinks=dlinks,
           siblings=siblings, parent=parent, docs=docs, prices=prices, faqs=faqs, min_price=mp, consult=consult_price(prices), sections=sections, ctx_label=ctx_label,
           meta_title=p['meta_title'], meta_description=p['meta_description'], og=p.get('og_image') or p['image'], page_kind='service')

for p in D['directions']:
    service_page(p, p['kind'])
for p in D['diagnostics']:
    service_page(p, 'diagnostic')
for p in D['uzd']:
    service_page(p, 'uzd')

# hubs
render('/napryamki/', 'directions.html', meta_title='Напрямки лікування — медичний центр «Ехокор», Львів',
       meta_description='Усі напрямки медичного центру «Ехокор» у Львові: лабораторія сну, кардіологія, неврологія, дитяча неврологія та психіатрія, терапія, ендокринологія, ревматологія, гінекологія, ЛОР, проктологія, травматологія.',
       page_kind='hub')
render('/diagnostika/', 'diagnostics.html', meta_title='Діагностика та УЗД у Львові — медичний центр «Ехокор»',
       meta_description='Функціональна діагностика та УЗД у медичному центрі «Ехокор»: ЕЕГ, нічний ЕЕГ-відеомоніторинг, ЕНМГ, полісомнографія, ЕКГ, Холтер, ДМАТ, велоергометрія, спірографія, УЗД серця, судин, органів.',
       page_kind='hub')

# doctors
render('/doctors/', 'doctors.html', doctors=doctors, spec_filter=spec_filter, meta_title='Лікарі медичного центру «Ехокор» у Львові',
       meta_description='Лікарі медичного центру «Ехокор»: кардіолог, невролог, сомнолог, ревматолог, гінеколог, ендокринолог, отоларинголог, проктолог, травматолог, лікарі функціональної та УЗ-діагностики. Запис на прийом.',
       page_kind='doctors')
for d in D['doctors'].values():
    same = [x for x in doctors if x['slug'] != d['slug'] and set(x.get('tags', [])) & set(d.get('tags', []) or [norm_spec(s) for s in d['specialties']])]
    others = same + [x for x in doctors if x['slug'] != d['slug'] and x not in same]
    secs = []
    for s in d['sections']:
        html_ = s['html']
        items = []
        if s['kind'] == 'services':
            items = [t for t in (x.strip() for x in plain(html_).replace('✓', '\n').split('\n')) if t]
        secs.append({**s, 'items': items})
    render(d['path'], 'doctor.html', d=d, secs=secs, others=others[:8], meta_title=d['meta_title'], meta_description=d['meta_description'],
           og=d['photo'], page_kind='doctor')

# prices
pgroups = []
for g in D['prices']['groups']:
    rows = [dict(r, price=clean_price(r['price'])) if r.get('price') else r for r in g['rows']]
    pgroups.append({'id': slugify(g['title']), 'title': g['title'], 'rows': rows})
render('/tsiny/', 'prices.html', groups=pgroups, meta_title=D['prices']['meta_title'], meta_description=D['prices']['meta_description'], page_kind='prices')

render('/kompleksni-obstezhennya/', 'checkups.html', meta_title=D['checkup_page']['meta_title'] or 'Комплексні обстеження (чекап) — «Ехокор»',
       meta_description=D['checkup_page']['meta_description'] or 'Чекапи в медичному центрі «Ехокор»: дорослий, жіночий, чоловічий, дитячий, сомнологічний та спортивний. Базовий і розширений пакети.',
       page_kind='checkups')

# blog
def blog_page(path, title, cat=None, intro=None):
    ps = [p for p in posts if (cat is None or cat in p['categories'])]
    crumbs = [{'title': 'Головна', 'href': '/'}, {'title': 'Блог', 'href': '/blog/' if cat else None}] + ([{'title': title, 'href': None}] if cat else [])
    render(path, 'blog.html', ps=ps, title=title, cat=cat, crumbs=crumbs, intro=intro,
           meta_title=f'{title} — блог медичного центру «Ехокор»' if cat else 'Блог медичного центру «Ехокор» — статті лікарів, новини та акції',
           meta_description=intro or 'Статті лікарів медичного центру «Ехокор» про сон, неврологію, кардіологію, здоров’я дітей і жінок, а також новини клініки.',
           page_kind='blog')
cat_counts = {c: sum(1 for p in posts if c in p['categories']) for c in CATS}
env.globals['cat_counts'] = cat_counts
blog_page('/blog/', 'Блог', intro='Пояснюємо складні діагнози простими словами, ділимося новинами клініки та порадами лікарів.')
for c, t in CATS.items():
    if cat_counts.get(c):
        blog_page(f'/category/{c}/', t, cat=c)
for p in posts:
    content, toc, _ = prepare_content(p['content'], lead_from_content=False)
    rel = [x for x in posts if x is not p and set(x['categories']) & set(p['categories'])][:3]
    if len(rel) < 3: rel += [x for x in posts if x is not p and x not in rel][:3 - len(rel)]
    render(p['path'], 'post.html', p=p, content=content, toc=toc, faqs=faq_ok(p['faq']), related=rel,
           meta_title=p['meta_title'], meta_description=p['meta_description'], og=p['image'], page_kind='post')

# static pages
pg = D['pages']
def info_page(key, path, tpl, **kw):
    p = pg[key]
    content, toc, lead = prepare_content(p['content'], lead_from_content=kw.pop('lead', False))
    render(path, tpl, p=p, content=content, toc=toc, lead=lead, meta_title=p['meta_title'], meta_description=p['meta_description'],
           og=p.get('image'), page_kind='info', **kw)
ab_html, _, _ = prepare_content(pg['information__about-us']['content'], lead_from_content=False)
ab = BeautifulSoup(ab_html, 'html.parser')
about = {'videos': [b['data-yt'] for b in ab.select('button[data-yt]')], 'quote': '', 'intro': [], 'unique': [], 'outro': []}
stage = 'intro'
for el in [e for e in ab.children if getattr(e, 'name', None)]:
    t = el.get_text(' ', strip=True)
    if el.name == 'button': continue
    if 'Герофіл' in t: about['quote'] = t.replace('» (Герофіл).', '').replace('(Герофіл).', '').strip(' «»'); continue
    if el.name == 'ul': about['unique'] = [li.decode_contents() for li in el.find_all('li')]; stage = 'outro'; continue
    if 'унікальність' in t: about['unique_title'] = t; continue
    about[stage].append(t)
render('/information/about-us/', 'about.html', p=pg['information__about-us'], about=about, photos=home_photos + D['home']['slides'][1:3],
       partners=D['partners'], meta_title=pg['information__about-us']['meta_title'], meta_description=pg['information__about-us']['meta_description'],
       og=pg['information__about-us'].get('image'), page_kind='info')
info_page('information__online-consultation', '/information/online-consultation/', 'online.html')
info_page('information__partners', '/information/partners/', 'partners.html', partners=D['partners'])
info_page('privacy-policy', '/privacy-policy/', 'page.html')
render('/information/', 'info-hub.html', meta_title='Пацієнтам — медичний центр «Ехокор»', meta_description='Інформація для пацієнтів медичного центру «Ехокор»: про центр, онлайн-консультація, партнери, блог і новини.', page_kind='info')
render('/kontakty/', 'contacts.html', meta_title='Контакти медичного центру «Ехокор» — Львів, вул. Угорська, 17',
       meta_description='Медичний центр «Ехокор»: м. Львів, вул. Угорська, 17. Пн–Пт 08:00–19:00, Сб 08:00–17:00. Запис: 098 881 4499, 050 430 5562. Viber, Telegram, email.',
       page_kind='contacts')
render('/forma-zapysu/', 'booking.html', meta_title='Запис на прийом — медичний центр «Ехокор»', meta_description='Онлайн-запис на прийом до лікаря або на діагностику в медичному центрі «Ехокор» у Львові.', page_kind='booking')
render('/404.html', '404.html', meta_title='Сторінку не знайдено — «Ехокор»', meta_description='', page_kind='404', index=False)

# redirects for pages that redirect / were replaced on the original site
REDIRECTS = {'/napryamki/pulmonologiya/': '/', '/napryamki/mslt-test/': '/diagnostyka/mslt-test-v-somnologiyi/',
             '/napryamki/pulmonologiya/bronhialna-astma/': '/', '/napryamki/pulmonologiya/hozl/': '/',
             '/doctor/yurynecz-svyatoslav-volodymyrovych/': '/doctors/', '/kompleksni-obstezhennya/detali-chekapu/': '/kompleksni-obstezhennya/',
             '/chekap-detali/': '/kompleksni-obstezhennya/', '/category/news/page/2/': '/category/news/'}
for src, dst in REDIRECTS.items():
    render(src, 'redirect.html', to=dst, index=False, meta_title='Переадресація', meta_description='')
with open(os.path.join(OUT, '_redirects'), 'w') as f:
    for src, dst in REDIRECTS.items(): f.write(f'{src} {dst} 301\n')
    for src, dst in SLUG_FIX.items(): f.write(f'{src} {dst} 301\n')  # old encoded WordPress URLs

# search index
CUR['path'] = '/'
def surl(path):
    return u(path).lstrip('./') if PORTABLE else BASE + path
idx = []
for d in directions:
    idx.append({'t': d['title'], 'u': surl(d['path']), 'g': 'Напрямки', 's': d['desc'][:90]})
for p in D['directions']:
    if p['kind'] == 'condition':
        par = by_path.get('/'.join(p['path'].split('/')[:3]) + '/')
        idx.append({'t': p['title'], 'u': surl(p['path']), 'g': 'Що лікуємо', 's': page_title(par) if par else ''})
for x in diags:
    idx.append({'t': x['title'], 'u': surl(x['path']), 'g': 'Діагностика', 's': ('від ' + fmt_price(x['min_price'])) if x['min_price'] else 'Функціональна діагностика'})
for x in uzds:
    idx.append({'t': x['title'], 'u': surl(x['path']), 'g': 'УЗД', 's': ('від ' + fmt_price(x['min_price'])) if x['min_price'] else 'Ультразвукова діагностика'})
for d in doctors:
    idx.append({'t': d['name'], 'u': surl(d['path']), 'g': 'Лікарі', 's': d['spec_line']})
for c in cks:
    idx.append({'t': c['title'], 'u': surl('/kompleksni-obstezhennya/') + '#' + c['id'], 'g': 'Чекапи', 's': 'від ' + fmt_price(c['from'])})
for p in posts:
    idx.append({'t': p['title'], 'u': surl(p['path']), 'g': 'Статті', 's': p['date_h']})
for t, pth in [('Ціни', '/tsiny/'), ('Контакти', '/kontakty/'), ('Про медичний центр', '/information/about-us/'), ('Онлайн-консультація', '/information/online-consultation/'),
               ('Партнери', '/information/partners/'), ('Комплексні обстеження (чекап)', '/kompleksni-obstezhennya/'), ('Блог', '/blog/'), ('Новини', '/category/news/')]:
    idx.append({'t': t, 'u': surl(pth), 'g': 'Сторінки', 's': ''})
json.dump(idx, open(os.path.join(OUT, 'search-index.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))

# sitemap / robots
with open(os.path.join(OUT, 'sitemap.xml'), 'w', encoding='utf-8') as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
    for p in PAGES: f.write(f'  <url><loc>{SITE_URL}{p}</loc></url>\n')
    f.write('</urlset>\n')
open(os.path.join(OUT, 'robots.txt'), 'w').write(f'User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n')

# drop images that no page, stylesheet or search entry references
_used = set()
for dp, _, fs in os.walk(OUT):
    for fn in fs:
        if fn.endswith(('.html', '.css', '.json', '.js', '.webmanifest')):
            _used.update(re.findall(r'img/([^"\'()\s?#]+)', open(os.path.join(dp, fn), encoding='utf-8').read()))
_imgdir = os.path.join(OUT, 'img'); _removed = 0
for fn in os.listdir(_imgdir):
    if fn not in _used:
        os.remove(os.path.join(_imgdir, fn)); _removed += 1
print('built', len(PAGES), 'pages ->', OUT, f'(pruned {_removed} unused images)')
