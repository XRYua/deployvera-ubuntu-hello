#!/usr/bin/env python3
"""Lightweight HTTP-polling desktop for DeployVera Free.

No WebSocket and no extra TCP port are exposed: nginx (8080) proxies
/desktop, /screen.jpg and /input to this stdlib-only server on
127.0.0.1:8082. Auth is HTTP Basic Auth against the DESKTOP_PASSWORD
environment variable (any username). If it is unset/empty, every
desktop endpoint returns 503. The password is never hardcoded or logged.
"""
import base64
import binascii
import hmac
import json
import os
import re
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HOST = os.environ.get("DESKTOP_HOST", "127.0.0.1")
PORT = int(os.environ.get("DESKTOP_PORT", "8082"))
DISPLAY = os.environ.get("DISPLAY", ":99")
WIDTH = int(os.environ.get("DESKTOP_WIDTH", "1024"))
HEIGHT = int(os.environ.get("DESKTOP_HEIGHT", "640"))
SHOT_LOCK = threading.Lock()

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<title>DeployVera Desktop</title>
<style>
body{margin:0;background:#111;color:#eee;font-family:system-ui,sans-serif}
#bar{display:flex;flex-wrap:wrap;gap:6px;padding:8px;align-items:center}
button,input{font-size:16px;padding:8px;border-radius:6px;border:1px solid #555}
button{background:#2b2b2b;color:#eee}input{flex:1;min-width:140px}
#screen{display:block;width:100%;height:auto;touch-action:none;user-select:none;-webkit-user-select:none;background:#000}
#status{font-size:13px;color:#9c9}
</style></head><body>
<div id="bar">
<form id="textform" style="display:contents">
<input id="text" placeholder="Type text, then Send" autocomplete="off" autocapitalize="off">
<button type="submit">Send text</button></form>
<button data-key="Return">Enter</button><button data-key="Tab">Tab</button>
<button data-key="Escape">Esc</button><button data-key="BackSpace">⌫</button>
<button data-key="Up">↑</button><button data-key="Down">↓</button>
<button data-key="Left">←</button><button data-key="Right">→</button>
<button data-key="ctrl+c">Ctrl+C</button>
<label><input type="checkbox" id="right" style="flex:none;min-width:0"> Right-click</label>
<span id="status">connecting…</span></div>
<img id="screen" alt="Ubuntu desktop" draggable="false">
<script>
var img=document.getElementById('screen'),statusEl=document.getElementById('status');
var queue=Promise.resolve(),down=false,lastMove=0,url=null;
function send(obj){queue=queue.then(function(){return fetch('/input',{method:'POST',credentials:'same-origin',
headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)}).then(function(r){
if(!r.ok)statusEl.textContent='input error '+r.status;}).catch(function(){statusEl.textContent='input offline';});});return queue;}
function pos(e){var r=img.getBoundingClientRect(),w=img.naturalWidth||1024,h=img.naturalHeight||640;
return{x:Math.round((e.clientX-r.left)*w/r.width),y:Math.round((e.clientY-r.top)*h/r.height)};}
function btn(e){return document.getElementById('right').checked||e.button===2?3:(e.button===1?2:1);}
img.addEventListener('contextmenu',function(e){e.preventDefault();});
img.addEventListener('pointerdown',function(e){e.preventDefault();img.setPointerCapture(e.pointerId);down=true;
var p=pos(e);send({type:'down',x:p.x,y:p.y,button:btn(e)});});
img.addEventListener('pointermove',function(e){var now=Date.now();
if(!down&&e.pointerType!=='mouse')return;if(now-lastMove<60)return;lastMove=now;
var p=pos(e);send({type:'move',x:p.x,y:p.y});});
function up(e){if(!down)return;down=false;var p=pos(e);send({type:'up',x:p.x,y:p.y,button:btn(e)});}
img.addEventListener('pointerup',up);img.addEventListener('pointercancel',up);
img.addEventListener('wheel',function(e){e.preventDefault();var p=pos(e);
send({type:'scroll',x:p.x,y:p.y,button:e.deltaY>0?5:4});},{passive:false});
document.getElementById('textform').addEventListener('submit',function(e){e.preventDefault();
var t=document.getElementById('text');if(t.value)send({type:'text',text:t.value});t.value='';});
var btns=document.querySelectorAll('[data-key]');
for(var i=0;i<btns.length;i++)btns[i].addEventListener('click',function(){send({type:'key',key:this.dataset.key});});
document.addEventListener('keydown',function(e){if(e.target.tagName==='INPUT')return;
var map={' ':'space',Enter:'Return',Backspace:'BackSpace',Tab:'Tab',Escape:'Escape',Delete:'Delete',
ArrowUp:'Up',ArrowDown:'Down',ArrowLeft:'Left',ArrowRight:'Right',Home:'Home',End:'End',PageUp:'Prior',PageDown:'Next'};
var k=map[e.key];
if(e.ctrlKey||e.altKey||e.metaKey){if(e.key.length===1){e.preventDefault();
send({type:'key',key:(e.ctrlKey?'ctrl+':'')+(e.altKey?'alt+':'')+(e.metaKey?'super+':'')+e.key.toLowerCase()});}return;}
if(k){e.preventDefault();send({type:'key',key:k});}
else if(e.key.length===1)send({type:'text',text:e.key});
else if(/^F([1-9]|1[0-2])$/.test(e.key))send({type:'key',key:e.key});});
function poll(){var t0=Date.now();fetch('/screen.jpg?t='+t0,{credentials:'same-origin',cache:'no-store'})
.then(function(r){if(!r.ok)throw new Error(r.status);return r.blob();})
.then(function(b){var old=url;url=URL.createObjectURL(b);img.src=url;if(old)URL.revokeObjectURL(old);
statusEl.textContent='live · polling ~3 fps';})
.catch(function(err){statusEl.textContent='screen error '+err.message;})
.then(function(){setTimeout(poll,Math.max(0,333-(Date.now()-t0)));});}
poll();
</script></body></html>""".encode()

NAMED_KEYS = {"Return", "Tab", "Escape", "BackSpace", "Delete", "space",
              "Up", "Down", "Left", "Right", "Home", "End", "Prior",
              "Next", "minus", "equal", "comma", "period", "slash"}
MODIFIERS = {"ctrl", "alt", "shift", "super"}


def clamp(v, hi):
    return max(0, min(hi - 1, int(round(float(v)))))


def run_xdotool(args):
    env = dict(os.environ, DISPLAY=DISPLAY)
    subprocess.run(["xdotool"] + args, env=env, timeout=5,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=True)


def screenshot():
    """JPEG of the X root window via scrot, falling back to ImageMagick."""
    env = dict(os.environ, DISPLAY=DISPLAY)
    with SHOT_LOCK:
        fd, path = tempfile.mkstemp(suffix=".jpg", dir="/tmp")
        os.close(fd)
        try:
            subprocess.run(["scrot", "-z", "-o", "-q", "65", path], env=env,
                           timeout=5, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True)
            with open(path, "rb") as f:
                data = f.read()
            if data[:2] == b"\xff\xd8":
                return data
            raise RuntimeError("scrot produced no JPEG")
        except Exception:
            out = subprocess.run(
                ["import", "-window", "root", "-quality", "65", "jpg:-"],
                env=env, timeout=5, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, check=True)
            return out.stdout
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass


def valid_key(key):
    if not isinstance(key, str) or not 1 <= len(key) <= 32:
        return None
    parts = key.split("+")
    if any(p not in MODIFIERS for p in parts[:-1]):
        return None
    last = parts[-1]
    if last in NAMED_KEYS or re.fullmatch(r"[A-Za-z0-9]", last) or \
            re.fullmatch(r"F([1-9]|1[0-2])", last):
        return "+".join(parts)
    return None


def handle_input(data):
    kind = data.get("type")
    if kind in ("move", "click", "down", "up", "drag", "scroll"):
        x, y = clamp(data["x"], WIDTH), clamp(data["y"], HEIGHT)
        button = str(int(data.get("button", 1)))
        if button not in ("1", "2", "3", "4", "5"):
            raise ValueError("bad button")
        if kind == "move":
            run_xdotool(["mousemove", "--sync", str(x), str(y)])
        elif kind == "click":
            run_xdotool(["mousemove", "--sync", str(x), str(y), "click", button])
        elif kind == "down":
            run_xdotool(["mousemove", "--sync", str(x), str(y), "mousedown", button])
        elif kind == "up":
            run_xdotool(["mousemove", "--sync", str(x), str(y), "mouseup", button])
        elif kind == "scroll":
            run_xdotool(["mousemove", "--sync", str(x), str(y), "click", button])
        else:  # drag from x,y to x2,y2
            x2, y2 = clamp(data["x2"], WIDTH), clamp(data["y2"], HEIGHT)
            run_xdotool(["mousemove", "--sync", str(x), str(y),
                         "mousedown", button,
                         "mousemove", "--sync", str(x2), str(y2),
                         "mouseup", button])
    elif kind == "key":
        key = valid_key(data.get("key"))
        if not key:
            raise ValueError("bad key")
        run_xdotool(["key", "--clearmodifiers", key])
    elif kind == "text":
        text = data.get("text")
        if not isinstance(text, str) or not 1 <= len(text) <= 1000:
            raise ValueError("bad text")
        text = "".join(c for c in text if c in "\n\t" or ord(c) >= 32)
        if text:
            run_xdotool(["type", "--clearmodifiers", "--delay", "0", "--", text])
    else:
        raise ValueError("unknown type")


class Handler(BaseHTTPRequestHandler):
    server_version = "DesktopPolling/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # never log paths, queries or credentials
        pass

    def send_body(self, code, body, ctype, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def authorized(self):
        """True, or sends 503 (password unset) / 401 and returns False."""
        password = os.environ.get("DESKTOP_PASSWORD", "")
        if not password:
            self.send_body(503, b"Desktop disabled: DESKTOP_PASSWORD is not set.\n",
                           "text/plain; charset=utf-8")
            return False
        header = self.headers.get("Authorization", "")
        ok = False
        if header.startswith("Basic "):
            try:
                decoded = base64.b64decode(header[6:], validate=True)
                supplied = decoded.split(b":", 1)[1]  # any username
                ok = hmac.compare_digest(supplied, password.encode())
            except (binascii.Error, IndexError, ValueError):
                ok = False
        if not ok:
            self.send_body(401, b"Authentication required.\n",
                           "text/plain; charset=utf-8",
                           [("WWW-Authenticate",
                             'Basic realm="DeployVera Desktop", charset="UTF-8"')])
        return ok

    def do_GET(self):
        path = urlsplit(self.path).path
        if path not in ("/desktop", "/screen.jpg"):
            self.send_body(404, b"Not found.\n", "text/plain; charset=utf-8")
            return
        if not self.authorized():
            return
        if path == "/desktop":
            csp = ("default-src 'self'; img-src 'self' blob:; "
                   "script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                   "connect-src 'self'; base-uri 'none'; "
                   "form-action 'self'; frame-ancestors 'none'")
            self.send_body(200, PAGE, "text/html; charset=utf-8",
                           [("Content-Security-Policy", csp)])
        else:
            try:
                self.send_body(200, screenshot(), "image/jpeg")
            except Exception:
                self.send_body(500, b"Screenshot failed.\n",
                               "text/plain; charset=utf-8")

    do_HEAD = do_GET

    def do_POST(self):
        if urlsplit(self.path).path != "/input":
            self.send_body(404, b"Not found.\n", "text/plain; charset=utf-8")
            return
        if not self.authorized():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                raise ValueError("bad length")
            handle_input(json.loads(self.rfile.read(length)))
            self.send_body(200, b'{"ok":true}', "application/json")
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            self.send_body(400, b'{"ok":false}', "application/json")
        except Exception:
            self.send_body(500, b'{"ok":false}', "application/json")


if __name__ == "__main__":
    if not os.environ.get("DESKTOP_PASSWORD"):
        print("DESKTOP_PASSWORD not set; desktop endpoints return 503", flush=True)
    print(f"desktop polling server on {HOST}:{PORT} (display {DISPLAY})", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
