#!/usr/bin/env python3
"""アーティファクトのHTMLを、GitHub Pages用のPWAフォルダに変換する。

使い方:
  python3 build_pwa.py SRC.html OUTDIR --name "Dear Life" --color "#0b0c0a" [--orientation landscape]

- manifest.json / sw.js / アイコンを生成
- <head> にPWA用のmeta・manifest・SW登録を追加
- three.js の CDN import をローカル同梱（vendor/three.module.min.js）に置換
- sw.js のキャッシュ名に中身のハッシュを入れるので、更新すると古いキャッシュは自動で消える
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tarfile, tempfile

p = argparse.ArgumentParser()
p.add_argument("src"); p.add_argument("out")
p.add_argument("--name", required=True)
p.add_argument("--short")
p.add_argument("--color", default="#111111")
p.add_argument("--bg")
p.add_argument("--orientation", default="any")
p.add_argument("--icon", help="既存のアイコンPNG（512px）。無ければ名前の頭文字で作る")
a = p.parse_args()
short = a.short or a.name
bg = a.bg or a.color
os.makedirs(a.out, exist_ok=True)
html = open(a.src, encoding="utf-8").read()

# --- three.js をローカル同梱 ---
m = re.search(r"https://cdn\.jsdelivr\.net/npm/three@([\d.]+)/build/three\.module(?:\.min)?\.js", html)
if m:
    ver = m.group(1)
    vend = os.path.join(a.out, "vendor"); os.makedirs(vend, exist_ok=True)
    dst = os.path.join(vend, "three.module.min.js")
    tmp = tempfile.mkdtemp()
    subprocess.run(["npm", "pack", f"three@{ver}", "--silent"], cwd=tmp, check=True, capture_output=True)
    with tarfile.open(os.path.join(tmp, f"three-{ver}.tgz")) as t:
        t.extract("package/build/three.module.min.js", tmp)
    shutil.copy(os.path.join(tmp, "package/build/three.module.min.js"), dst)
    html = html.replace(m.group(0), "./vendor/three.module.min.js")
if "cdn.jsdelivr.net" in html or "unpkg.com" in html:
    print("注意: まだ外部CDNの読み込みが残っています（オフラインでは動かない部分あり）", file=sys.stderr)

# --- アイコン ---
from PIL import Image, ImageDraw, ImageFont
if a.icon:
    base = Image.open(a.icon).convert("RGB").resize((512, 512))
else:
    base = Image.new("RGB", (512, 512), a.color)
    d = ImageDraw.Draw(base)
    font = None
    for f in ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
        if os.path.exists(f): font = ImageFont.truetype(f, 220); break
    letters = "".join(w[0] for w in a.name.split()[:2]).upper()
    d.text((256, 256), letters, fill="#d8cfb4", font=font, anchor="mm")
for s in (192, 512):
    base.resize((s, s)).save(os.path.join(a.out, f"icon-{s}.png"), optimize=True)

# --- manifest ---
json.dump({
    "name": a.name, "short_name": short, "start_url": "./", "scope": "./",
    "display": "fullscreen" if a.orientation == "landscape" else "standalone",
    "orientation": a.orientation, "background_color": bg, "theme_color": a.color, "lang": "ja",
    "icons": [
        {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
}, open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

# --- head に追加 ---
head_add = f'''
<link rel="manifest" href="manifest.json">
<meta name="theme-color" content="{a.color}">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="{short}">
<link rel="icon" href="icon-192.png" type="image/png">
<link rel="apple-touch-icon" href="icon-192.png">
<script>if('serviceWorker' in navigator)addEventListener('load',()=>navigator.serviceWorker.register('sw.js').catch(()=>{{}}));</script>
'''
if "rel=\"manifest\"" not in html:
    html = re.sub(r"(<head[^>]*>)", r"\1" + head_add.replace("\\", "\\\\"), html, count=1)
open(os.path.join(a.out, "index.html"), "w", encoding="utf-8").write(html)

# --- service worker（中身のハッシュでキャッシュ名を変える） ---
files = ["./", "./index.html", "./manifest.json", "./icon-192.png", "./icon-512.png"]
if m: files.append("./vendor/three.module.min.js")
h = hashlib.sha256()
for f in files[1:]:
    h.update(open(os.path.join(a.out, f[2:]), "rb").read())
cache = re.sub(r"[^a-z0-9]+", "-", a.name.lower()).strip("-") + "-" + h.hexdigest()[:10]
sw = f"""const CACHE='{cache}';
const CORE={json.dumps(files)};
self.addEventListener('install',e=>{{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(CORE)).then(()=>self.skipWaiting()));}});
self.addEventListener('activate',e=>{{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));}});
self.addEventListener('fetch',e=>{{
  const req=e.request; if(req.method!=='GET') return;
  const url=new URL(req.url);
  if(url.origin===location.origin){{
    e.respondWith(fetch(req).then(r=>{{const cp=r.clone();caches.open(CACHE).then(c=>c.put(req,cp));return r;}})
      .catch(()=>caches.match(req).then(r=>r||caches.match('./index.html'))));
  }}else if(/fonts\\.(googleapis|gstatic)\\.com/.test(url.host)){{
    e.respondWith(caches.match(req).then(hit=>hit||fetch(req).then(r=>{{const cp=r.clone();caches.open(CACHE).then(c=>c.put(req,cp));return r;}})));
  }}
}});
"""
open(os.path.join(a.out, "sw.js"), "w").write(sw)
print("built", a.out, "cache", cache)
