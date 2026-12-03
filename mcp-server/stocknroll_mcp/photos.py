"""Foto-Upload per Einmal-Link.

Claude kann Bilder aus dem Chat nicht an den MCP-Server übergeben. Stattdessen
erzeugt das Tool `photo_upload_link` einen signierten, zeitlich begrenzten Link
auf eine kleine Upload-Seite. Dort kann man am Handy direkt fotografieren oder
am Rechner Dateien auswählen bzw. hineinziehen. Die Bilder landen beim Teil in
InvenTree (erstes Bild als Hauptbild, weitere als Anhänge).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import time
from pathlib import Path

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from .inventree import InvenTreeError
from .service import Inventar

MAX_FILES = 10
MAX_BYTES = 25 * 1024 * 1024
LINK_MINUTES = int(os.environ.get("MCP_PHOTO_LINK_MINUTES", "15"))

_used: dict[str, float] = {}  # nonce -> Ablaufzeit (Einmal-Nutzung)


def _secret() -> bytes:
    env = os.environ.get("MCP_LINK_SECRET")
    if env:
        return env.encode()
    state = Path(os.environ.get("MCP_STATE_DIR", "/state"))
    f = state / "link_secret"
    try:
        if f.exists():
            return f.read_bytes()
        state.mkdir(parents=True, exist_ok=True)
        key = secrets.token_bytes(32)
        f.write_bytes(key)
        f.chmod(0o600)
        return key
    except OSError:
        # Notlösung (z. B. Tests ohne Schreibrechte): nur bis zum Neustart gültig
        global _fallback_key
        try:
            return _fallback_key
        except NameError:
            _fallback_key = secrets.token_bytes(32)
            return _fallback_key


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(part_pk: int, minutes: int = LINK_MINUTES) -> tuple[str, int]:
    exp = int(time.time()) + minutes * 60
    payload = _b64(json.dumps({"p": part_pk, "e": exp, "n": secrets.token_hex(8)}).encode())
    sig = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()[:18])
    return f"{payload}.{sig}", exp


def check_token(token: str) -> dict:
    try:
        payload, sig = token.split(".", 1)
        good = _b64(hmac.new(_secret(), payload.encode(), hashlib.sha256).digest()[:18])
        if not hmac.compare_digest(sig, good):
            raise ValueError
        data = json.loads(_unb64(payload))
    except Exception:
        raise PermissionError("Ungültiger Link.")
    if data["e"] < time.time():
        raise PermissionError("Der Link ist abgelaufen – bitte in Claude einen neuen anfordern.")
    if data["n"] in _used:
        raise PermissionError("Der Link wurde bereits verwendet – bitte in Claude einen neuen anfordern.")
    return data


def _mark_used(nonce: str, exp: float) -> None:
    now = time.time()
    for n, e in list(_used.items()):
        if e < now:
            del _used[n]
    _used[nonce] = exp


def public_base() -> str:
    return os.environ.get("MCP_PUBLIC_URL", "http://localhost:8181").rstrip("/")


async def create_link(inv: Inventar, part: str | int) -> dict:
    p = await inv.resolve_part(part)
    token, exp = make_token(p["pk"])
    return {
        "teil": p["full_name"],
        "teil_id": p["pk"],
        "link": f"{public_base()}/foto/{token}",
        "gueltig_bis": time.strftime("%H:%M Uhr", time.localtime(exp)),
        "hat_schon_hauptbild": bool(p.get("image")),
        "hinweis": "Link dem Nutzer anzeigen. Am Handy: Foto aufnehmen oder aus Galerie; "
                   "am Rechner: Datei auswählen oder hineinziehen. Einmal verwendbar.",
    }


# ------------------------------------------------------------------ HTTP-Routen
HEAD = """<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#11181E">
<link rel="icon" href="/assets/favicon.ico">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<title>{title} · Stock'n'Roll</title>
<style>
 :root{{--bg:#11181E;--card:#18222A;--line:#2A3842;--text:#E8EEF2;--muted:#93A3B0;--cyan:#1FD5F2;--cyan-d:#0FA9C2}}
 *{{box-sizing:border-box}}
 body{{margin:0;min-height:100vh;font-family:Inter,system-ui,sans-serif;color:var(--text);
   background:radial-gradient(1200px 600px at 50% -10%,#0E4F5F 0%,transparent 60%),var(--bg)}}
 main{{max-width:560px;margin:0 auto;padding:22px 16px 40px}}
 .logo{{display:block;width:min(300px,78%);height:auto;margin:6px auto 22px}}
 .card{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px 18px 20px;
   box-shadow:0 10px 40px rgba(0,0,0,.35)}}
 .sub{{color:var(--cyan);font-size:.8rem;letter-spacing:.12em;text-transform:uppercase;font-weight:600}}
 h1{{font-size:1.2rem;margin:.35rem 0 1rem;line-height:1.3}}
 .btns{{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}}
 label.btn,button{{flex:1;min-width:140px;text-align:center;padding:14px;border-radius:12px;border:0;
   background:var(--cyan);color:#062028;font-weight:600;font-size:1rem;cursor:pointer;font-family:inherit}}
 label.btn:hover,button:hover:not([disabled]){{background:#5EE6FA}}
 label.btn.alt{{background:transparent;color:var(--text);border:1px solid var(--line)}}
 label.btn.alt:hover{{border-color:var(--cyan)}}
 button[disabled]{{opacity:.4;cursor:default}}
 input[type=file]{{display:none}}
 #drop{{border:2px dashed var(--line);border-radius:12px;padding:22px;text-align:center;color:var(--muted);margin:8px 0}}
 #drop.over{{border-color:var(--cyan);background:rgba(31,213,242,.08);color:var(--text)}}
 #prev{{display:grid;grid-template-columns:repeat(auto-fill,minmax(90px,1fr));gap:8px;margin:10px 0}}
 #prev img{{width:100%;aspect-ratio:1;object-fit:cover;border-radius:10px;border:1px solid var(--line)}}
 .opt{{margin:12px 0;font-size:.95rem;color:var(--muted)}} .opt input[type=checkbox]{{accent-color:var(--cyan)}}
 input[type=text]{{width:100%;padding:11px 12px;border-radius:10px;border:1px solid var(--line);
   background:#0F171C;color:var(--text);font:inherit}}
 input[type=text]:focus{{outline:none;border-color:var(--cyan)}}
 #send{{width:100%;margin-top:4px}}
 #msg{{margin-top:14px;padding:12px 14px;border-radius:10px;display:none}}
 #msg.ok{{display:block;background:rgba(46,230,197,.12);border:1px solid rgba(46,230,197,.45)}}
 #msg.err{{display:block;background:rgba(255,90,90,.12);border:1px solid rgba(255,90,90,.45)}}
 footer{{text-align:center;color:var(--muted);font-size:.75rem;margin-top:18px}}
</style></head><body><main>
<img class="logo" src="/assets/logo.png" alt="Stock'n'Roll">
"""

PAGE = HEAD + """<div class="card">
<div class="sub">Foto hinzufügen</div>
<h1>{name}</h1>
<div class="btns">
 <label class="btn">📷 Foto aufnehmen<input id="cam" type="file" accept="image/*" capture="environment"></label>
 <label class="btn alt">🖼️ Datei auswählen<input id="pick" type="file" accept="image/*" multiple></label>
</div>
<div id="drop">… oder Bilder hierher ziehen</div>
<div id="prev"></div>
<div class="opt"><label><input type="checkbox" id="main" {main_checked}> Erstes Bild als Hauptbild verwenden</label></div>
<div class="opt"><input type="text" id="comment" placeholder="Kommentar (optional)"></div>
<button id="send" disabled>Hochladen</button>
<div id="msg"></div>
</div>
<footer>Link ist einmal verwendbar und läuft automatisch ab.</footer>
<script>
const files=[];const prev=document.getElementById('prev'),send=document.getElementById('send');
function add(list){{for(const f of list){{if(!f.type.startsWith('image/'))continue;if(files.length>={max_files})break;
 files.push(f);const i=document.createElement('img');i.src=URL.createObjectURL(f);prev.appendChild(i);}}
 send.disabled=!files.length;}}
cam.onchange=e=>add(e.target.files);pick.onchange=e=>add(e.target.files);
const d=document.getElementById('drop');
['dragenter','dragover'].forEach(t=>d.addEventListener(t,e=>{{e.preventDefault();d.classList.add('over')}}));
['dragleave','drop'].forEach(t=>d.addEventListener(t,e=>{{e.preventDefault();d.classList.remove('over')}}));
d.addEventListener('drop',e=>add(e.dataTransfer.files));
document.addEventListener('paste',e=>add([...e.clipboardData.items].filter(i=>i.kind=='file').map(i=>i.getAsFile())));
async function shrink(f){{ // große Fotos verkleinern (max. 2560 px), spart Upload-Zeit
 if(f.size<1.5e6||!window.createImageBitmap)return f;
 try{{const b=await createImageBitmap(f);const s=Math.min(1,2560/Math.max(b.width,b.height));
  const c=document.createElement('canvas');c.width=b.width*s;c.height=b.height*s;
  c.getContext('2d').drawImage(b,0,0,c.width,c.height);
  const blob=await new Promise(r=>c.toBlob(r,'image/jpeg',0.88));
  return blob&&blob.size<f.size?new File([blob],f.name.replace(/\\.[^.]+$/,'')+'.jpg',{{type:'image/jpeg'}}):f;}}catch(e){{return f}}}}
send.onclick=async()=>{{send.disabled=true;send.textContent='Lade hoch …';const fd=new FormData();
 for(const f of files)fd.append('files',await shrink(f));
 fd.append('main',document.getElementById('main').checked?'1':'0');
 fd.append('comment',document.getElementById('comment').value);
 const m=document.getElementById('msg');
 try{{const r=await fetch(location.href,{{method:'POST',body:fd}});const j=await r.json();
  if(!r.ok)throw new Error(j.fehler||r.statusText);
  m.className='ok';m.textContent='✔ '+j.meldung;send.textContent='Fertig';
 }}catch(e){{m.className='err';m.textContent='✘ '+e.message;send.disabled=false;send.textContent='Erneut versuchen';}}}};
</script></main></body></html>"""


def _error_page(text: str, status: int) -> HTMLResponse:
    body = HEAD.format(title="Hinweis") + (
        f'<div class="card"><div class="sub">Hinweis</div><h1>{html.escape(text)}</h1></div>'
        "</main></body></html>"
    )
    return HTMLResponse(body, status_code=status)


ASSET_DIR = Path(__file__).resolve().parent / "assets"
ASSETS = {"logo.png": "image/png", "favicon.ico": "image/x-icon", "apple-touch-icon.png": "image/png"}


def register(mcp, inv: Inventar) -> None:
    @mcp.custom_route("/assets/{name}", methods=["GET"])
    async def asset(request: Request):
        name = request.path_params["name"]
        if name not in ASSETS:
            return Response(status_code=404)
        return Response((ASSET_DIR / name).read_bytes(), media_type=ASSETS[name],
                        headers={"Cache-Control": "public, max-age=86400"})

    @mcp.custom_route("/favicon.ico", methods=["GET"])
    async def favicon(_: Request):
        return Response((ASSET_DIR / "favicon.ico").read_bytes(), media_type="image/x-icon")

    @mcp.custom_route("/foto/{token}", methods=["GET"])
    async def foto_page(request: Request):
        try:
            data = check_token(request.path_params["token"])
            p = await inv.resolve_part(data["p"])
        except PermissionError as e:
            return _error_page(str(e), 403)
        except InvenTreeError as e:
            return _error_page(str(e), 404)
        return HTMLResponse(PAGE.format(
            title="Foto hinzufügen",
            name=html.escape(p["full_name"]),
            main_checked="" if p.get("image") else "checked",
            max_files=MAX_FILES,
        ))

    @mcp.custom_route("/foto/{token}", methods=["POST"])
    async def foto_upload(request: Request):
        try:
            data = check_token(request.path_params["token"])
        except PermissionError as e:
            return JSONResponse({"fehler": str(e)}, status_code=403)
        form = await request.form(max_files=MAX_FILES, max_fields=10, max_part_size=MAX_BYTES)
        uploads = [f for f in form.getlist("files") if hasattr(f, "read")]
        if not uploads:
            return JSONResponse({"fehler": "Keine Bilder erhalten."}, status_code=400)
        as_main = form.get("main") == "1"
        comment = str(form.get("comment") or "")[:200]
        api = inv.api
        saved_main, saved_att = False, 0
        try:
            for i, f in enumerate(uploads):
                content = await f.read()
                ctype = f.content_type or "application/octet-stream"
                if not ctype.startswith("image/"):
                    return JSONResponse({"fehler": f"{f.filename}: kein Bild"}, status_code=400)
                if len(content) > MAX_BYTES:
                    return JSONResponse({"fehler": f"{f.filename}: zu groß (max. 25 MB)"}, status_code=400)
                name = f.filename or f"foto_{i + 1}.jpg"
                if i == 0 and as_main:
                    await api.request("PATCH", f"/api/part/{data['p']}/", files={"image": (name, content, ctype)})
                    saved_main = True
                else:
                    await api.request("POST", "/api/attachment/", data={
                        "model_type": "part", "model_id": str(data["p"]), "comment": comment,
                    }, files={"attachment": (name, content, ctype)})
                    saved_att += 1
        except InvenTreeError as e:
            return JSONResponse({"fehler": str(e)}, status_code=502)
        _mark_used(data["n"], data["e"])
        parts = []
        if saved_main:
            parts.append("Hauptbild gesetzt")
        if saved_att:
            parts.append(f"{saved_att} Bild(er) als Anhang gespeichert")
        return JSONResponse({"meldung": ", ".join(parts) + ". Du kannst das Fenster schließen."})
