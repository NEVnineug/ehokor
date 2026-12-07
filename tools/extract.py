"""Extract content from downloaded original ehokor.com.ua pages into data/site.json.
Usage: python3 tools/extract.py <orig_dir>"""
import sys, os, re, json, glob, hashlib
from urllib.parse import urlparse, unquote
from bs4 import BeautifulSoup, NavigableString, Comment

ORIG = sys.argv[1]
OUT = os.path.join(os.path.dirname(__file__), '..', 'data')
BASE = 'https://ehokor.com.ua'
IMAGES = {}  # remote url -> local name

def soup(name):
    p = os.path.join(ORIG, 'pages', name + '.html')
    if not os.path.exists(p) or os.path.getsize(p) < 5000:
        return None
    return BeautifulSoup(open(p, encoding='utf-8').read(), 'html.parser')

def img_url(img):
    for k in ('data-src', 'data-lazy-src', 'src'):
        v = img.get(k)
        if v and not v.startswith('data:'):
            if v.startswith('/'):
                v = BASE + v
            return v
    ns = img.find_next_sibling('noscript')
    if ns:
        i2 = BeautifulSoup(ns.decode_contents(), 'html.parser').find('img')
        if i2 and i2.get('src'):
            return img_url(i2)
    return None

def reg_img(url):
    if not url:
        return None
    url = url.split('?')[0]
    if url not in IMAGES:
        base = os.path.basename(unquote(urlparse(url).path))
        stem, ext = os.path.splitext(base)
        stem = re.sub(r'[^a-zA-Z0-9_-]+', '-', stem).strip('-').lower()[:60] or 'img'
        h = hashlib.md5(url.encode()).hexdigest()[:6]
        local = f'{stem}-{h}' + ('.svg' if ext.lower() == '.svg' else '.webp')
        IMAGES[url] = local
    return IMAGES[url]

def local_link(href):
    if not href:
        return href
    href = href.strip()
    if href.startswith(BASE):
        href = href[len(BASE):] or '/'
    if href.startswith('//ehokor.com.ua'):
        href = href[len('//ehokor.com.ua'):]
    return href

def meta(s):
    t = s.title.get_text(strip=True) if s.title else ''
    d = s.find('meta', attrs={'name': 'description'})
    og = s.find('meta', property='og:image')
    pub = s.find('meta', property='article:published_time')
    return {'meta_title': t, 'meta_description': d['content'] if d else '',
            'og_image': reg_img(og['content']) if og else None,
            'published': pub['content'][:10] if pub else None}

ALLOWED = {'h2', 'h3', 'h4', 'p', 'ul', 'ol', 'li', 'a', 'strong', 'b', 'em', 'i', 'br', 'table', 'thead',
           'tbody', 'tr', 'td', 'th', 'figure', 'figcaption', 'img', 'blockquote', 'sup', 'sub'}

def clean(el, drop_imgs=False):
    """Return cleaned HTML string of element's children."""
    el = BeautifulSoup(str(el), 'html.parser')
    for t in el.find_all(['script', 'style', 'noscript', 'form', 'button', 'svg', 'input', 'select', 'textarea']):
        t.decompose()
    for c in el.find_all(string=lambda x: isinstance(x, Comment)):
        c.extract()
    for t in el.select('.wp-block-spacer, .article-additional-information, .questions, .block-custom-header'):
        t.decompose()
    # youtube embeds
    for fig in el.select('figure.wp-block-embed'):
        a = fig.find('iframe') or fig
        src = a.get('src') or a.get('data-src') or a.get('data-litespeed-src') or ''
        m = re.search(r'(?:embed/|youtu\.be/|v=)([A-Za-z0-9_-]{11})', str(fig))
        new = el.new_tag('div')
        if m:
            new['data-yt'] = m.group(1)
            fig.replace_with(new)
        else:
            fig.decompose()
    for ifr in el.find_all('iframe'):
        m = re.search(r'(?:embed/)([A-Za-z0-9_-]{11})', str(ifr))
        if m:
            new = el.new_tag('div'); new['data-yt'] = m.group(1); ifr.replace_with(new)
        else:
            ifr.decompose()
    for h in el.find_all('h1'):
        h.name = 'h2'
    for h in el.find_all(['h5', 'h6']):
        h.name = 'h4'
    for img in el.find_all('img'):
        if drop_imgs:
            img.decompose(); continue
        u = img_url(img)
        if not u or u.endswith('.gif'):
            img.decompose(); continue
        img.attrs = {'src': 'IMG:' + reg_img(u), 'alt': img.get('alt', '')}
    # unwrap non-allowed tags (keep div[data-yt])
    for t in list(el.find_all(True)):
        if t.name == 'div' and t.get('data-yt'):
            t.attrs = {'data-yt': t['data-yt']}; continue
        if t.name not in ALLOWED:
            t.unwrap()
            continue
        keep = {}
        if t.name == 'a':
            href = local_link(t.get('href', ''))
            if not href or href == '#':
                t.unwrap(); continue
            keep['href'] = href
        elif t.name == 'img':
            keep = t.attrs
        elif t.name in ('td', 'th') and t.get('colspan'):
            keep['colspan'] = t['colspan']
        t.attrs = keep
    for b in el.find_all('b'):
        b.name = 'strong'
    # remove empty paragraphs / list items
    for t in el.find_all(['p', 'li', 'strong', 'em', 'h2', 'h3', 'h4', 'figure']):
        if not t.get_text(strip=True) and not t.find(['img']) and not t.find(attrs={'data-yt': True}):
            t.decompose()
    html = str(el).strip()
    html = re.sub(r'\n\s*\n+', '\n', html)
    html = html.replace('\xa0', ' ')
    return html

def text(el):
    return re.sub(r'\s+', ' ', el.get_text(' ', strip=True)).strip() if el else ''

def breadcrumbs(s):
    out = []
    for li in s.select('nav.breadcrumb li'):
        a = li.find('a')
        out.append({'title': text(li), 'href': local_link(a['href']) if a else None})
    return out

def h1(s):
    for h in s.find_all('h1'):
        t = text(h)
        if t: return t
    return ''

def price_tables(s, scope=None):
    groups = []
    for tbl in (scope or s).select('table.tablepress'):
        if tbl.find_parent(class_='entry-content'):
            continue
        rows = []
        for tr in tbl.find_all('tr'):
            cells = [text(td) for td in tr.find_all(['td', 'th'])]
            cells = [c for c in cells]
            if not any(cells):
                continue
            if len(cells) == 1 or (len(cells) >= 2 and not cells[1]):
                rows.append({'section': cells[0]})
            else:
                rows.append({'name': cells[0], 'price': cells[1]})
        # heading for this table
        hdr = None
        prev = tbl.find_previous(lambda t: t.name in ('h3', 'h6', 'h2') and t.get_text(strip=True))
        if prev: hdr = text(prev)
        groups.append({'heading': hdr, 'rows': rows})
    return groups

def faq(s):
    out = []
    for it in s.select('.questions__item'):
        q = it.select_one('.questions__question'); a = it.select_one('.questions__answer')
        if not q or not a: continue
        out.append({'q': text(q), 'a': clean(a, drop_imgs=True)})
    return out

def doctors_on(s):
    out = []
    for a in s.select('.doctors-block__item .doctors-block__item-name a, .doctors-block__item-content a'):
        m = re.search(r'/doctor/([^/]+)/', a.get('href', ''))
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out

def children(s):
    return [{'title': text(a), 'href': local_link(a['href'])} for a in s.select('nav.children-menu a')]

def hero_img(s):
    img = s.select_one('.image-column img') or s.select_one('main img[data-src*="uploads"]')
    if not img:
        for i in s.select('main img'):
            u = img_url(i)
            if u and '/uploads/' in u and not u.endswith('.svg'):
                img = i; break
    return reg_img(img_url(img)) if img else None

def content(s):
    parts = []
    for ec in s.select('.entry-content'):
        if ec.find_parent(class_='entry-content'): continue
        parts.append(clean(ec))
    return '\n'.join(p for p in parts if p)

def article_page(name, kind):
    s = soup(name)
    if not s: return None
    d = {'kind': kind, 'path': '/' + name.replace('__', '/') + '/', 'title': h1(s), **meta(s),
         'breadcrumbs': breadcrumbs(s), 'children': children(s), 'image': hero_img(s),
         'prices': price_tables(s), 'doctors': doctors_on(s), 'content': content(s), 'faq': faq(s)}
    return d

data = {'directions': [], 'diagnostics': [], 'uzd': [], 'doctors': {}, 'posts': [], 'pages': {}}
REMOVED = {'napryamki__pulmonologiya', 'napryamki__mslt-test', 'napryamki__pulmonologiya__bronhialna-astma',
           'napryamki__pulmonologiya__hozl', 'doctor__yurynecz-svyatoslav-volodymyrovych'}

names = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(ORIG, 'pages', '*.html')))
for n in names:
    if n in REMOVED: continue
    if n.startswith('napryamki__'):
        d = article_page(n, 'direction' if n.count('__') == 1 else 'condition')
        if d: data['directions'].append(d)
    elif n.startswith('diagnostyka__'):
        d = article_page(n, 'diagnostic'); d and data['diagnostics'].append(d)
    elif n.startswith('uzd__'):
        d = article_page(n, 'uzd'); d and data['uzd'].append(d)

# ---- doctors
lst = soup('doctors')
order = []
spec = {}
for it in lst.select('.doctors-block__item'):
    a = it.select_one('.doctors-block__item-content a')
    slug = re.search(r'/doctor/([^/]+)/', a['href']).group(1)
    order.append(slug)
    cats = it.select_one('.doctors-block__item-categories')
    lines = [x.strip() for x in cats.get_text('\n').split('\n') if x.strip()] if cats else []
    spec[slug] = [l for l in lines if 'досвід' not in l]
for n in names:
    if not n.startswith('doctor__') or n in REMOVED: continue
    s = soup(n)
    if not s: continue
    slug = n.split('__')[1]
    main = s.select_one('main')
    photo = None
    for i in s.select('main img'):
        u = img_url(i)
        if u and '/uploads/' in u:
            photo = reg_img(u); break
    raw = text(main)
    exp = re.search(r'Професійний досвід:\s*(.+?)\s*Практикує з (\d{4})', raw)
    sections = []
    for sec in s.select('.doctor-profile-section'):
        h = sec.find('h2'); title = text(h)
        if h: h.decompose()
        sections.append({'title': title, 'html': clean(sec), 'kind': [c for c in sec.get('class', []) if '--' in c][0].split('--')[1]})
    if not sections:
        sections = [{'title': 'Про лікаря', 'html': content(s), 'kind': 'about'}]
    data['doctors'][slug] = {'slug': slug, 'path': f'/doctor/{slug}/', 'name': h1(s), **meta(s), 'photo': photo,
                             'specialties': spec.get(slug, []), 'listed': slug in order,
                             'experience': exp.group(1) if exp else None, 'since': exp.group(2) if exp else None,
                             'sections': sections}
data['doctor_order'] = order

# ---- posts
catmap = {}
cat_titles = {}
for f in sorted(glob.glob(os.path.join(ORIG, 'cats', '*.html'))):
    c = re.match(r'(.+)-\d+\.html', os.path.basename(f)).group(1)
    cs = BeautifulSoup(open(f, encoding='utf-8').read(), 'html.parser')
    cat_titles[c] = h1(cs)
    for a in cs.select('.wp-block-post-title a, h2 a, h6 a'):
        catmap.setdefault(local_link(a['href']), []).append(c)
data['categories'] = cat_titles
post_urls = [l.strip() for l in open(os.path.join(ORIG, 'sm_post.txt'))]
for u in post_urls:
    path = local_link(u)
    n = path.strip('/').replace('/', '__')
    s = soup(n)
    if not s: continue
    d = {'kind': 'post', 'path': path, 'title': h1(s), **meta(s), 'content': content(s), 'faq': faq(s),
         'categories': sorted(set(catmap.get(path, ['news'])))}
    # excerpt
    first = BeautifulSoup(d['content'], 'html.parser').find('p')
    d['excerpt'] = text(first)[:260] if first else ''
    d['image'] = d['og_image']
    data['posts'].append(d)
data['posts'].sort(key=lambda p: p['published'] or '', reverse=True)

# ---- home
s = soup('home')
data['home'] = {**meta(s),
    'slides': [reg_img(img_url(i)) for i in s.select('.n2-ss-slide-background img, .n2-ss-slide img') if img_url(i) and 'slider' in img_url(i)][:3],
    'services': [{'title': text(a), 'href': local_link(a['href']), 'icon': reg_img(img_url(a.find('img'))) if a.find('img') else None}
                 for a in s.select('.services-block a')],
    'gallery': [reg_img(img_url(i)) for i in s.select('figure.wp-block-image img') if img_url(i) and '/uploads/20' in img_url(i) and img_url(i).endswith('.jpg')]}
# why us (from about page)
ab = soup('information__about-us')
why = []
grid = ab.select_one('.ehokor-why-grid')
if grid:
    for col in grid.select('.wp-block-columns'):
        t = [x for x in col.stripped_strings]
        icon = col.find('img')
        if len(t) >= 2:
            why.append({'title': t[0], 'text': ' '.join(t[1:]), 'icon': reg_img(img_url(icon)) if icon else None})
data['why'] = why

# ---- static pages
def simple(name, kind='page'):
    s = soup(name)
    d = {'kind': kind, 'path': '/' + name.replace('__', '/') + '/', 'title': h1(s), **meta(s),
         'breadcrumbs': breadcrumbs(s), 'image': hero_img(s), 'content': content(s)}
    return d
for n in ['information__about-us', 'information__online-consultation', 'information__partners', 'privacy-policy']:
    data['pages'][n] = simple(n)
# partners logos
ps = soup('information__partners')
partners = []
seen = set()
for a in ps.select('main a[href^="http"]'):
    href = a['href']
    if 'ehokor' in href: continue
    key = href.rstrip('/')
    img = a.find('img')
    if key not in seen:
        partners.append({'href': href, 'name': '', 'logo': None}); seen.add(key)
    p = [x for x in partners if x['href'].rstrip('/') == key][0]
    if img: p['logo'] = reg_img(img_url(img))
    t = text(a)
    if t: p['name'] = (p['name'] + t) if len(t) < 3 or p['name'].endswith('Л') else (p['name'] or t)
data['partners'] = partners
# prices page
ts = soup('tsiny')
groups = []
for h in ts.select('h6'):
    title = text(h)
    tables = []
    sib = h.find_next()
    for t in h.find_all_next(['table', 'h6']):
        if t.name == 'h6': break
        if 'tablepress' in t.get('class', []):
            tables.append(t)
    rows = []
    for tbl in tables:
        for tr in tbl.find_all('tr'):
            cells = [text(td) for td in tr.find_all(['td', 'th'])]
            if not any(cells): continue
            if len(cells) == 1 or not cells[1]:
                rows.append({'section': cells[0]})
            else:
                rows.append({'name': cells[0], 'price': cells[1]})
    groups.append({'title': title, 'rows': rows})
data['prices'] = {**meta(ts), 'groups': groups}
data['checkups'] = json.load(open(os.path.join(ORIG, 'checkup-data.json'), encoding='utf-8'))['checkups']
# checkup page texts
ks = soup('kompleksni-obstezhennya')
data['checkup_page'] = {**meta(ks)}

data['images'] = IMAGES
json.dump(data, open(os.path.join(OUT, 'site.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('directions', len(data['directions']), 'diag', len(data['diagnostics']), 'uzd', len(data['uzd']),
      'doctors', len(data['doctors']), 'posts', len(data['posts']), 'images', len(IMAGES))
