"""Builds the residents app from src/index.src.html.

index.html      everything inlined as data URIs (used for the claude.ai page via mkartifact.py)
index.web.html  with --web: photos and PDFs stay separate files under assets/, so phones parse a small page fast
The splash images are always inlined, pre-whitened, so the opening screen paints at once.
"""
import base64, io, json, pathlib, re, sys
from PIL import Image

root = pathlib.Path(__file__).parent
mime = {".jpg": "image/jpeg", ".png": "image/png", ".svg": "image/svg+xml", ".pdf": "application/pdf"}
files = sorted(p for p in (root / "assets").iterdir() if p.suffix in mime)
web = "--web" in sys.argv
# Real names only with --names, for the private claude.ai page. The web build goes to the public site and always gets job titles.
private = root / "team.private.json"
names = "--names" in sys.argv and private.exists()
assert not (web and "--names" in sys.argv), "the public site never gets real names"
team_file = private if names else root.parent / "ofer-admin" / "people.public.json"
team = [{k: p[k] for k in ("id", "name", "title", "vacant", "group", "en") if k in p} for p in json.loads(team_file.read_text(encoding="utf-8"))]

def data_uri(p):
    return f"data:{mime[p.suffix]};base64,{base64.b64encode(p.read_bytes()).decode()}"

def white_png(p):
    im = Image.open(p).convert("RGBA")
    alpha = im.getchannel("A")
    out = Image.new("RGBA", im.size, (255, 255, 255, 0))
    out.putalpha(alpha)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

src = (root / "src" / "index.src.html").read_text(encoding="utf-8")
assert "/*__ASSETS__*/" in src
assert "/*__TEAM__*/[]" in src
# Outside companies: only their role on the public site, the company names come from the private file.
if not names:
    team += [{"id": i, "name": t, "title": t, "group": 1} for i, t in (("con", "קבלן מבצע"), ("sup", "פיקוח מטעם היזם"))]
# The public site carries the real names only encrypted (AES-GCM). The key is in names.key, never committed, and travels only
# in the presentation QR code, after the # of the address, so it is not sent to the server.
# OPEN_NAMES: the page opens the names by itself, for everyone who has the address (asked for by the owner, for the presentation).
# To close it again: set to False and delete names.key so that a new key is made.
OPEN_NAMES = True
vault, vkey, key_file = "null", "null", root / "names.key"
if web and private.exists() and key_file.exists():
    import hashlib, hmac
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = base64.urlsafe_b64decode(key_file.read_text().strip() + "==")
    data = json.dumps([{k: p[k] for k in ("id", "name", "title", "vacant", "group", "en") if k in p}
                       for p in json.loads(private.read_text(encoding="utf-8"))], ensure_ascii=False).encode()
    iv = hmac.new(key, data, hashlib.sha256).digest()[:12]
    vault = json.dumps(base64.b64encode(iv + AESGCM(key).encrypt(iv, data, None)).decode())
    if OPEN_NAMES:
        vkey = json.dumps(key_file.read_text().strip())
assert "/*__VAULT__*/null" in src and "/*__VKEY__*/null" in src
src = src.replace("/*__VKEY__*/null", vkey)
src = src.replace("/*__VAULT__*/null", vault)
src = src.replace("/*__TEAM__*/[]", json.dumps(team, ensure_ascii=False))
en = root / "src" / "en.json"
words = json.loads(en.read_text(encoding="utf-8")) if en.exists() else {}
if words:
    words["x"].update({p["name"]: p["en"] for p in team if p.get("en")})
src = src.replace("/*__EN__*/{}", json.dumps(words, ensure_ascii=False))

# Splash: inline white images directly in the markup (no filter, no wait for scripts).
for key in ("bird", "wordmark", "embrace"):
    tag = f'data-a="{key}"'
    assert tag in src, key
    src = src.replace(f'<img class="{ {"bird": "bd", "wordmark": "wm", "embrace": "em"}[key] }" {tag}',
                      f'<img class="{ {"bird": "bd", "wordmark": "wm", "embrace": "em"}[key] }" src="{white_png(root / "assets" / (key + ".png"))}"', 1)
src = src.replace('<img class="of" data-a="ofer"', f'<img class="of" src="{data_uri(root / "assets" / "ofer.svg")}"', 1)

if web:
    assets = {p.stem: f"assets/{p.name}" for p in files}
    boot = "const A0=" + json.dumps(assets) + ";const A=A0;"
    out = root / "index.web.html"
else:
    assets = {p.stem: data_uri(p) for p in files}
    boot = ("const A0=" + json.dumps(assets) + ";const A={};for(const k in A0){try{const m=A0[k].match(/^data:(.*?);base64,(.*)$/),"
            "b=atob(m[2]),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);"
            "A[k]=URL.createObjectURL(new Blob([u],{type:m[1]}))}catch(e){A[k]=A0[k]}}")
    out = root / "index.html"
out.write_text(src.replace("/*__ASSETS__*/", boot), encoding="utf-8")
print("built", out.name, out.stat().st_size // 1024, "KB", "with names" if names else "titles only")
