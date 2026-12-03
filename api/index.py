from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import json, os, time, urllib.request, urllib.error

SUPA_URL = "https://pyukdpioujlrotbeauig.supabase.co"
SUPA_KEY = "sb_publishable_zrAhWcfQJyO-CGJ-5cGUwg_qyNeYmv0"
BUCKET   = "screenshots"

HEADERS = {
    "apikey": SUPA_KEY,
    "Authorization": f"Bearer {SUPA_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=minimal"
}

def supa_get(path):
    req = urllib.request.Request(SUPA_URL + path, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read())
    except: return []

def supa_post(path, data, method="POST"):
    body = json.dumps(data).encode()
    req = urllib.request.Request(SUPA_URL + path, data=body, headers=HEADERS, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.read()
    except: return b""

def supa_delete(path):
    req = urllib.request.Request(SUPA_URL + path, headers=HEADERS, method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=8): pass
    except: pass

def upload_sk(pc_name, data):
    h = dict(HEADERS)
    h["Content-Type"] = "image/bmp"
    h.pop("Prefer", None)
    url = f"{SUPA_URL}/storage/v1/object/{BUCKET}/sk_{pc_name}.bmp"
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15): pass
    except urllib.error.HTTPError as e:
        if e.code == 400:
            req2 = urllib.request.Request(url, data=data, headers=h, method="PUT")
            try:
                with urllib.request.urlopen(req2, timeout=15): pass
            except: pass

def get_sk_url(pc_name):
    return f"{SUPA_URL}/storage/v1/object/public/{BUCKET}/sk_{pc_name}.bmp"

def delete_sk(pc_name):
    h = dict(HEADERS)
    h.pop("Prefer", None)
    url = f"{SUPA_URL}/storage/v1/object/{BUCKET}/sk_{pc_name}.bmp"
    req = urllib.request.Request(url, headers=h, method="DELETE")
    try:
        with urllib.request.urlopen(req, timeout=8): pass
    except: pass

class handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(200)
        self.cors(); self.end_headers()

    def do_GET(self):
        p = urlparse(self.path)
        q = parse_qs(p.query)
        path = p.path.replace("/api", "", 1)

        if path == "/reg":
            name = q.get("name", [""])[0]
            if not name: self.reply(400, "no name"); return
            now = int(time.time())
            # upsert pc
            supa_post("/rest/v1/pcs",
                {"name": name, "last_seen": now, "enc_key": ""},
                method="POST")
            # clear old commands
            supa_delete(f"/rest/v1/commands?pc_name=eq.{urllib.parse.quote(name)}")
            self.reply(200, "ok")

        elif path == "/poll":
            name = q.get("name", [""])[0]
            if not name: self.reply(200, "[]"); return
            now = int(time.time())
            # update last_seen
            supa_post(f"/rest/v1/pcs?name=eq.{urllib.parse.quote(name)}",
                {"last_seen": now}, method="PATCH")
            # get commands
            cmds = supa_get(f"/rest/v1/commands?pc_name=eq.{urllib.parse.quote(name)}&order=id.asc&select=id,cmd")
            if cmds:
                ids = [str(c["id"]) for c in cmds]
                supa_delete(f"/rest/v1/commands?id=in.({','.join(ids)})")
            self.reply(200, json.dumps([c["cmd"] for c in cmds]))

        elif path == "/cmd":
            name = q.get("name", [""])[0]
            cmd  = q.get("cmd",  [""])[0]
            if not name or not cmd: self.reply(400, "bad"); return
            supa_post("/rest/v1/commands", {"pc_name": name, "cmd": cmd})
            self.reply(200, "ok")

        elif path == "/key":
            name = q.get("name", [""])[0]
            key  = q.get("key",  [""])[0]
            if name:
                supa_post(f"/rest/v1/pcs?name=eq.{urllib.parse.quote(name)}",
                    {"enc_key": key}, method="PATCH")
            self.reply(200, "ok")

        elif path == "/list":
            pcs = supa_get("/rest/v1/pcs?select=name,last_seen,enc_key&order=last_seen.desc")
            now = int(time.time())
            result = {}
            for pc in pcs:
                result[pc["name"]] = {
                    "last_seen": str(pc["last_seen"]),
                    "key": pc.get("enc_key", ""),
                    "online": (now - int(pc["last_seen"] or 0)) < 15
                }
            self.reply(200, json.dumps(result))

        elif path == "/getsk":
            name = q.get("name", [""])[0]
            # redirect to supabase storage public url
            url = get_sk_url(name)
            self.send_response(302)
            self.cors()
            self.send_header("Location", url)
            self.end_headers()

        elif path == "/delpc":
            name = q.get("name", [""])[0]
            if name:
                supa_delete(f"/rest/v1/pcs?name=eq.{urllib.parse.quote(name)}")
                supa_delete(f"/rest/v1/commands?pc_name=eq.{urllib.parse.quote(name)}")
                delete_sk(name)
            self.reply(200, "ok")

        elif path == "/ping":
            self.reply(200, "pong")

        else:
            self.reply(404, "not found")

    def do_POST(self):
        p = urlparse(self.path)
        q = parse_qs(p.query)
        path = p.path.replace("/api", "", 1)

        if path == "/upload_sk":
            name = q.get("name", [""])[0]
            length = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(length)
            upload_sk(name, data)
            # schedule auto-delete after 10 min via flag in pc record
            supa_post(f"/rest/v1/pcs?name=eq.{urllib.parse.quote(name)}",
                {"last_seen": int(time.time())}, method="PATCH")
            self.reply(200, "ok")
        else:
            self.reply(404, "not found")

    def reply(self, code, body):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(b))
        self.end_headers()
        self.wfile.write(b)

# fix missing import
import urllib.parse
