#!/usr/bin/env python3
"""The film's stand-in pages, served from loopback addresses of their own on one port, as the trial's web apps have
hosts of their own (a Chromium --app window's ID names its host and path, and a notification names its origin).

    serve.py PAGES_DIR

Runs as the user unit floe-film-pages (film.py prepare writes it, put-back removes it), so the pages are there again
after the film's restart. The film drives the pages through it: ``/command?app=A&do=D&title=T&body=B`` queues a
command that the page's long poll (``/control``) takes; ``/said?app=A&event=E`` lists what the page reported (``/log``).
"""

import http.server
import json
from pathlib import Path
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

PORT = 8040
HOSTS = {"design": "127.0.0.6", "article": "127.0.0.5", "chat": "127.0.0.2", "assistant": "127.0.0.3",
         "messages": "127.0.0.4"}


def main(pages):
    lock = threading.Condition()
    commands = {app: {"seq": 0} for app in HOSTS}
    events = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, kind="application/json"):
            data = data if isinstance(data, bytes) else data.encode()
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            here = next((a for a, h in HOSTS.items() if h == self.server.server_address[0]), None)
            app = query.get("app", here)
            if url.path in ("/style.css", "/control.js"):
                kind = "text/css" if url.path.endswith(".css") else "text/javascript"
                return self.reply((pages / url.path[1:]).read_bytes(), kind)
            if url.path == f"/{here}/":
                return self.reply((pages / f"{here}.html").read_bytes(), "text/html; charset=utf-8")
            if app not in HOSTS:
                return self.send_error(404)
            if url.path == "/control":
                after = int(query.get("after", "0"))
                with lock:
                    lock.wait_for(lambda: commands[app]["seq"] > after, timeout=15)
                    return self.reply(json.dumps(commands[app]))
            if url.path == "/log":
                with lock:
                    events.append({"at": time.time(), "app": app, "event": query.get("event"),
                                   "extra": query.get("extra", "")})
                    lock.notify_all()
                return self.reply("{}")
            if url.path == "/command":
                with lock:
                    seq = commands[app]["seq"] + 1
                    commands[app] = {"seq": seq, "do": query.get("do"), "title": query.get("title", ""),
                                     "body": query.get("body", "")}
                    lock.notify_all()
                return self.reply(json.dumps({"seq": seq}))
            if url.path == "/said":
                with lock:
                    return self.reply(json.dumps([e for e in events if e["app"] == app
                                                  and e["event"] == query.get("event", e["event"])]))
            self.send_error(404)

    servers = []
    for host in HOSTS.values():
        server = http.server.ThreadingHTTPServer((host, PORT), Handler)
        server.daemon_threads = True
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"serving {', '.join(HOSTS.values())} on port {PORT}", flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
