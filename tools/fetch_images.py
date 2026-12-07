"""Download and optimize all images referenced in data/site.json into src/img/."""
import json, os, sys, io, subprocess, concurrent.futures as cf
from PIL import Image
D = json.load(open('data/site.json'))
OUT = 'src/img'; os.makedirs(OUT, exist_ok=True)
MAXW = 1600
def get(item):
    url, name = item
    dst = os.path.join(OUT, name)
    if os.path.exists(dst): return name, 'cached'
    r = subprocess.run(['curl', '-sfL', '-A', 'Mozilla/5.0', url], capture_output=True)
    if r.returncode or not r.stdout: return name, 'FAIL'
    if name.endswith('.svg'):
        open(dst, 'wb').write(r.stdout); return name, 'svg'
    try:
        im = Image.open(io.BytesIO(r.stdout))
        im = im.convert('RGBA') if im.mode in ('P', 'LA', 'RGBA') else im.convert('RGB')
        if im.width > MAXW:
            im = im.resize((MAXW, round(im.height * MAXW / im.width)), Image.LANCZOS)
        im.save(dst, 'WEBP', quality=78, method=6)
        return name, f'{im.width}x{im.height}'
    except Exception as e:
        return name, f'ERR {e}'
with cf.ThreadPoolExecutor(12) as ex:
    res = list(ex.map(get, D['images'].items()))
bad = [r for r in res if r[1].startswith(('FAIL', 'ERR'))]
print(len(res), 'bad:', bad)
