#!/usr/bin/env python3
"""A tiny "Agent Studio": a web page for people who do not use Git.

It shows the agent folder, lets you change it, and turns every save into a
Git commit on the current branch. It re-reads the folder every second, so
changes made by a coding tool in the same folder show up here too.

    python3 studio/server.py            # then open http://localhost:8765
"""
import json
import pathlib
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent).resolve()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from runtime.engine import Agent  # noqa: E402

PAGE = (pathlib.Path(__file__).parent / "index.html").read_text()


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True).stdout.strip()


def state():
    files = {}
    for p in sorted((REPO / "agent").rglob("*")):
        if p.is_file():
            files[str(p.relative_to(REPO))] = p.read_text()
    log = []
    for line in git("log", "-8", "--pretty=%h\x1f%an\x1f%s").splitlines():
        h, author, subject = line.split("\x1f")
        log.append({"hash": h, "author": author, "subject": subject})
    try:
        agent = Agent(REPO)
        checks, sims, limit = agent.lint(), agent.simulate(), agent.kb.get("auto_approve_limit")
    except Exception as e:
        checks, sims, limit = [f"could not load the agent: {e}"], [], None
    return {"files": files, "log": log, "checks": checks, "sims": sims, "limit": limit,
            "branch": git("rev-parse", "--abbrev-ref", "HEAD")}


class Handler(BaseHTTPRequestHandler):
    def send(self, body, kind):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/state":
            self.send(json.dumps(state()), "application/json")
        else:
            self.send(PAGE, "text/html; charset=utf-8")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        target = (REPO / body["path"]).resolve()
        if (REPO / "agent").resolve() not in target.parents:
            self.send_error(400, "only files under agent/ can be edited")
            return
        target.write_text(body["content"])
        git("add", body["path"])
        git("-c", f"user.name={body['author']}", "-c", "user.email=studio@example.com",
            "commit", "-m", body["message"])
        self.send(json.dumps(state()), "application/json")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Studio for {REPO} on http://localhost:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
