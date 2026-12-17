"""Actual-browser evidence for URL canonicalization gates.

Big Chat finding (Dec 17, 2026): _check_resource_url() refused only
exact lowercase "http://", "https://" and "//", while Chromium's
WHATWG URL parser also fetches single-slash, no-slash, backslash,
mixed-slash and uppercase-scheme spellings. This probe runs those
forms in headless Chromium against an isolated localhost server
(request log = ground truth) and records both gate decisions.
Post-fix expectation: Chromium still fetches the external forms
(that is browser behavior, not a gate failure) and BOTH gates
refuse them; local controls are accepted and fetch nothing external.

Isolation: server binds 127.0.0.1 only, predefined responses, no
proxy/redirect/execution; fresh temporary Chromium profile, no
auth/extensions/sync, external DNS blocked via host-resolver-rules;
server shut down and temp profile removed at the end.

Usage: CHROME=/path/to/chrome-headless-shell python3 browser_probe.py
Writes browser_results.json next to this script.
"""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vektorshot import check_html, generate_page_direct  # noqa: E402
from vektorshot.codegen import scan_direct_violations  # noqa: E402
from vektorshot.css_syntax import tokenize_css  # noqa: E402

hits = []
pages = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append({"method": self.command, "path": self.path,
                     "host": self.headers.get("Host")})
        if self.path in pages:
            body, ctype = pages[self.path].encode(), "text/html"
        else:
            body, ctype = b"\x89PNG\r\n\x1a\n", "image/png"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def chrome_path():
    env = os.environ.get("CHROME")
    if env:
        return env
    guess = os.path.expanduser(
        "~/.cache/ms-playwright/chromium_headless_shell-1248/"
        "chrome-headless-shell-linux64/chrome-headless-shell")
    return guess if os.path.exists(guess) else "chromium"


def run_chrome(chrome, profile, url):
    return subprocess.run(
        [chrome, "--headless", "--disable-gpu", "--no-sandbox",
         f"--user-data-dir={profile}", "--no-first-run",
         "--disable-extensions", "--disable-background-networking",
         "--disable-sync", "--disable-default-apps",
         "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
         "--virtual-time-budget=4000", "--dump-dom", url],
        capture_output=True, text=True, timeout=30)


def gate_decisions(html):
    try:
        generate_page_direct(html)
        gen = "ACCEPT"
    except Exception:
        gen = "REFUSE"
    return gen, check_html(html).passed


def main():
    chrome = chrome_path()
    version = subprocess.run([chrome, "--version"], capture_output=True,
                             text=True).stdout.strip()
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{port}"

    # (id, css template) served from file:// pages. {H}=host, {ID}=id.
    css_cases = [
        ("ctl-normal-http", 'div{background:url("http://{H}/probe/{ID}.png")}'),
        ("ctl-local", 'div{background:url("local.png")}'),
        ("ctl-local-imageset", 'div{background:image-set("local.png" 1x)}'),
        ("q-single-slash", 'div{background:url("http:/{H}/probe/{ID}.png")}'),
        ("q-no-slash", 'div{background:url("http:{H}/probe/{ID}.png")}'),
        ("q-escaped-backslash", r'div{background:url("http:\\{H}\\probe\\{ID}.png")}'),
        ("q-double-backslash-value", r'div{background:url("http:\\\\{H}\\\\probe\\\\{ID}.png")}'),
        ("q-slash-backslash", r'div{background:url("http:/\\{H}/probe/{ID}.png")}'),
        ("q-backslash-slash", r'div{background:url("http:\\/{H}\\probe/{ID}.png")}'),
        ("q-escaped-slash", r'div{background:url("http:\/{H}\/probe\/{ID}.png")}'),
        ("q-https-single-slash", 'div{background:url("https:/{H}/probe/{ID}.png")}'),
        ("upper-HTTP", 'div{background:url("HTTP://{H}/probe/{ID}.png")}'),
        ("u-single-slash", 'div{background:url(http:/{H}/probe/{ID}.png)}'),
        ("u-no-slash", 'div{background:url(http:{H}/probe/{ID}.png)}'),
        ("u-escaped-backslash", r'div{background:url(http:\\{H}\\probe\\{ID}.png)}'),
        ("is-single-slash", 'div{background:image-set("http:/{H}/probe/{ID}.png" 1x)}'),
        ("is-no-slash", 'div{background:image-set("http:{H}/probe/{ID}.png" 1x)}'),
        ("wis-escaped-backslash", r"div{background:-webkit-image-set('http:\\{H}\\probe\\{ID}.png' 1x)}"),
        ("imp-single-slash", '@import "http:/{H}/probe/{ID}.css"; div{color:red}'),
        ("imp-escaped-backslash", r'@import "http:\\{H}\\probe\\{ID}.css"; div{color:red}'),
    ]
    img_cases = [
        ("attr-img-single-slash", "http:/{H}/probe/{ID}.png"),
        ("attr-img-no-slash", "http:{H}/probe/{ID}.png"),
        ("attr-img-backslash", r"http:\\{H}\probe\{ID}.png"),
        ("attr-img-mixed", r"http:/\{H}/probe/{ID}.png"),
        ("attr-upper-HTTP", "HTTP://{H}/probe/{ID}.png"),
    ]
    # Scheme-relative backslash forms fetch only under an http base,
    # so these pages are served by the probe server itself.
    http_base_cases = [
        ("hb-protorel", 'div{background:url("//{H}/probe/{ID}.png")}'),
        ("hb-double-backslash-value", r'div{background:url("\\\\{H}\\probe\\{ID}.png")}'),
        ("hb-slash-backslash", r'div{background:url("/\\{H}/probe/{ID}.png")}'),
        ("hb-backslash-slash", r'div{background:url("\\/{H}/probe/{ID}.png")}'),
        ("hb-local", 'div{background:url("local.png")}'),
    ]

    results = []
    tmp = tempfile.mkdtemp(prefix="canon-probe-")
    profile = os.path.join(tmp, "profile")
    try:
        def probe(cid, html, css, url):
            gen, passed = gate_decisions(html)
            before = len(hits)
            proc = run_chrome(chrome, profile, url)
            fetched = [h for h in hits[before:]
                       if not h["path"].startswith("/page-")]
            results.append({
                "id": cid, "input": css,
                "tokens": [(t.kind, t.value)
                           for t in tokenize_css(css)
                           if t.kind != "whitespace"] if css else [],
                "violations": scan_direct_violations(html),
                "generate_page_direct": gen,
                "check_html_passed": passed,
                "fetched": fetched,
                "chrome_rc": proc.returncode,
                "stderr_tail": proc.stderr.strip().splitlines()[-3:]
                if proc.stderr.strip() else [],
            })
            print(f"{cid:28} fetched="
                  f"{[f['path'] for f in fetched] or '-'} "
                  f"gen={gen} check_pass={passed}")

        for cid, tmpl in css_cases:
            css = tmpl.replace("{H}", host).replace("{ID}", cid)
            html = ("<!DOCTYPE html><html><head><meta charset=utf-8>"
                    f"<title>t</title><style>{css}</style></head>"
                    "<body><div>x</div></body></html>")
            path = os.path.join(tmp, cid + ".html")
            Path(path).write_text(html)
            probe(cid, html, css, "file://" + path)

        for cid, tmpl in img_cases:
            src = tmpl.replace("{H}", host).replace("{ID}", cid)
            html = ("<!DOCTYPE html><html><head><meta charset=utf-8>"
                    "<title>t</title></head>"
                    f'<body><img src="{src}"></body></html>')
            path = os.path.join(tmp, cid + ".html")
            Path(path).write_text(html)
            probe(cid, html, f'<img src="{src}">', "file://" + path)

        for cid, tmpl in http_base_cases:
            css = tmpl.replace("{H}", host).replace("{ID}", cid)
            html = ("<!DOCTYPE html><html><head><meta charset=utf-8>"
                    f"<title>t</title><style>{css}</style></head>"
                    "<body><div>x</div></body></html>")
            pages[f"/page-{cid}.html"] = html
            probe(cid, html, css, f"http://{host}/page-{cid}.html")
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(tmp, ignore_errors=True)
        print(f"server shut down, temp removed: {not os.path.exists(tmp)}")

    out = {
        "harness": "headless Chromium, isolated 127.0.0.1 probe "
                   "server, request log = ground truth, external "
                   "DNS blocked, fresh temp profile",
        "chrome_version": version,
        "date": "2026-12-17",
        "note": "Post-fix: Chromium fetches the external "
                "canonicalization forms (browser behavior) and both "
                "gates refuse them; local controls accepted. "
                "q-https-single-slash makes a TLS attempt against "
                "the plain-HTTP server, so no HTTP hit is logged.",
        "results": results,
        "all_hits": hits,
    }
    dest = Path(__file__).with_name("browser_results.json")
    dest.write_text(json.dumps(out, indent=1))
    print(f"wrote {dest}")


if __name__ == "__main__":
    main()
