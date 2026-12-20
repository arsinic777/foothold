#!/usr/bin/env python3
"""Dev server for the new Foothold page (python3 stdlib only).

  python3 dev_server.py            -> http://127.0.0.1:8099/

  /                    serves ./index.html (re-read on every request)
                       /?mock=<name>   sets a cookie so that /api/ai replays streams/<name>.jsonl
                       /?mock=off      clears it (back to the real server)
                       /?speed=<n>     replay speed multiplier (cookie; default 1 = recorded pacing)
  /api/status, /api/k  proxied to the real server (http://127.0.0.1:8080) - free, no model call
  /api/ai              mock cookie set (or q starts with "mock:<name> ") -> SSE replay, no model call
                       otherwise streamed through to the real server (COSTS a model call; capped, see MAX_REAL)
  /mock/<name>         SSE replay of streams/<name>.jsonl regardless of cookies   (?speed=<n>)
  /mock/_log           JSON list of every /api/ai request this process has seen
  /mock/_reset         clears that list

Stream files: one JSON object per line: {"t": seconds_from_start, "ev": "<event>", "data": {...}}
Special lines:  {"ev":"__http","status":500}   answer with that HTTP status instead of a stream
                {"ev":"__close"}                drop the connection right here (no done event)
If <name>__deep.jsonl exists it is used when the request has deep=1 (to test the automatic Deep re-run).
"""
import http.server, json, os, socketserver, sys, threading, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STREAMS = os.path.join(HERE, "streams")
UPSTREAM = os.environ.get("FOOTHOLD_UPSTREAM", "http://127.0.0.1:8080")
PORT = int(os.environ.get("FOOTHOLD_DEV_PORT", "8099"))
MAX_REAL = int(os.environ.get("FOOTHOLD_MAX_REAL", "6"))          # hard cap on real /api/ai calls (they cost money)
COUNT_FILE = os.path.join(HERE, "real_calls.json")
LOG, LOCK = [], threading.Lock()


def real_count(bump=False):
    with LOCK:
        try:
            n = json.load(open(COUNT_FILE))["n"]
        except Exception:
            n = 0
        if bump:
            n += 1
            json.dump({"n": n}, open(COUNT_FILE, "w"))
        return n


def cookies(h):
    out = {}
    for part in (h.headers.get("Cookie") or "").split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            out[k] = urllib.parse.unquote(v)
    return out


def safe_name(n):
    n = (n or "").strip()
    return n if n and all(c.isalnum() or c in "_-" for c in n) else ""


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        sys.stderr.write("[dev] " + (fmt % a) + "\n")

    def send_bytes(self, code, body, ctype, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    # ---- SSE replay -------------------------------------------------------
    def replay(self, name, speed):
        path = os.path.join(STREAMS, name + ".jsonl")
        if not os.path.isfile(path):
            return self.send_bytes(404, ("no stream " + name).encode(), "text/plain")
        evs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
        if evs and evs[0].get("ev") == "__http":
            return self.send_bytes(int(evs[0].get("status", 500)), b"mock server error", "text/plain")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            self.wfile.write(b"retry: 1000\n\n")        # a reconnect loop would show up within a second
            self.wfile.flush()
            prev = 0.0
            for e in evs:
                t = float(e.get("t", prev))
                if t > prev:
                    time.sleep(min((t - prev) / speed, 30))
                prev = max(prev, t)
                if e.get("ev") == "__close":
                    return
                msg = "event: %s\ndata: %s\n\n" % (e["ev"], json.dumps(e.get("data", {}), ensure_ascii=False))
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
            time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---- proxy ------------------------------------------------------------
    def proxy(self, stream=False):
        url = UPSTREAM + self.path
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": self.headers.get("Accept", "*/*")}), timeout=180)
        except urllib.error.HTTPError as e:
            return self.send_bytes(e.code, e.read() or b"upstream error", "text/plain")
        except Exception as e:
            return self.send_bytes(502, ("upstream unreachable: %s" % e).encode(), "text/plain")
        if not stream:
            return self.send_bytes(r.status, r.read(), r.headers.get("Content-Type", "application/json"))
        self.send_response(r.status)
        self.send_header("Content-Type", r.headers.get("Content-Type", "text/event-stream"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        cap = open(os.path.join(HERE, "live_%d.sse" % int(time.time())), "wb")   # keep a copy of every paid stream
        t0 = time.time()
        try:
            while True:
                chunk = r.read1(8192)
                if not chunk:
                    break
                cap.write(b"#t=%.2f\n" % (time.time() - t0) + chunk)
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            cap.close()
            r.close()

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(u.query)
        ck = cookies(self)
        if u.path in ("/", "/index.html"):
            extra = []
            if "mock" in qs:
                n = safe_name(qs["mock"][0])
                extra.append(("Set-Cookie", "kbmock=%s; Path=/; SameSite=Lax%s" % (n if n != "off" else "", "" if n and n != "off" else "; Max-Age=0")))
            if "speed" in qs:
                extra.append(("Set-Cookie", "kbspeed=%s; Path=/; SameSite=Lax" % urllib.parse.quote(qs["speed"][0])))
            return self.send_bytes(200, open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8", extra)
        if u.path == "/mock/_log":
            return self.send_bytes(200, json.dumps(LOG).encode(), "application/json")
        if u.path == "/mock/_reset":
            del LOG[:]
            return self.send_bytes(200, b"[]", "application/json")
        if u.path.startswith("/mock/"):
            try:
                sp = float(qs.get("speed", ["1"])[0])
            except ValueError:
                sp = 1.0
            return self.replay(safe_name(u.path[6:]), max(sp, 0.05))
        if u.path in ("/api/status", "/api/k"):
            return self.proxy()
        if u.path == "/api/ai":
            q = qs.get("q", [""])[0]
            name = safe_name(ck.get("kbmock", ""))
            if q.startswith("mock:"):
                name = safe_name(q[5:].split()[0]) or name
            try:
                sp = float(ck.get("kbspeed", "1"))
            except ValueError:
                sp = 1.0
            deep = qs.get("deep", ["0"])[0] == "1"
            if name and deep and os.path.isfile(os.path.join(STREAMS, name + "__deep.jsonl")):
                name += "__deep"
            LOG.append({"t": time.time(), "path": self.path, "mock": name, "q": q})
            if name:
                return self.replay(name, max(sp, 0.05))
            if real_count() >= MAX_REAL:
                body = 'event: error\ndata: {"message":"dev_server: real /api/ai budget (%d) used up - use ?mock=<name>"}\n\n' % MAX_REAL
                return self.send_bytes(200, body.encode(), "text/event-stream")
            real_count(bump=True)
            sys.stderr.write("[dev] REAL /api/ai call #%d: %s\n" % (real_count(), q))
            return self.proxy(stream=True)
        return self.send_bytes(404, b"not found", "text/plain")


class Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    print("Foothold dev server: http://127.0.0.1:%d/   (mock streams: %s)" % (PORT, STREAMS))
    print("real /api/ai calls used so far: %d of %d" % (real_count(), MAX_REAL))
    Srv(("127.0.0.1", PORT), H).serve_forever()
