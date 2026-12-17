"""Actual-browser negative/positive controls for CSS comment
tokenization (Big Chat HOLD/FIX FIRST, Dec 17, 2026).

Serves probe targets from a local HTTP server, loads one page per
case in headless Chromium, and records which targets were actually
fetched. Positive controls must fetch or the harness is invalid.
Safe local fixtures only; no external network.

Usage: CHROME=/path/to/chrome-headless-shell python3 browser_probe.py
"""
import http.server, json, os, subprocess, sys, tempfile, threading

hits = []

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        body = b"div{color:rgb(1,2,3)}"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass

def main():
    chrome = os.environ.get("CHROME", "chromium")
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}/probe"

    def page(css, body="<div>x</div>"):
        return ("<!DOCTYPE html><html><head><meta charset=utf-8>"
                f"<style>{css}</style></head><body>{body}</body></html>")

    cases = {
        # Positive controls: must fetch.
        "pos-url": page(f"div{{background:url({base}/pos-url.png)}}"),
        "pos-import-string": page(f'@import "{base}/pos-import.css";'),
        "pos-import-comment-before-url":
            page(f"@import/**/url({base}/pos-import-comment.css);"),
        "pos-import-comment-before-string":
            page(f'@import/**/"{base}/pos-import-comment-string.css";'),
        "pos-bg-comment-url":
            page(f"div{{background:/**/url({base}/pos-bg-comment.png)}}"),
        "pos-url-quoted-comment-after":
            page(f'div{{background:url("{base}/pos-quoted-comment.png"/**/)}}'),
        "pos-url-unquoted-comment-literal":
            page(f"div{{background:url({base}/pos-literal.png/**/)}}"),
        # Big Chat suspects: comment-split keywords.
        "u-comment-rl": page(f"div{{background:u/**/rl({base}/u-rl.png)}}"),
        "at-im-comment-port-string":
            page(f'@im/**/port "{base}/im-port.css";'),
        "at-im-comment-port-url":
            page(f"@im/**/port url({base}/im-port-url.css);"),
        "url-comment-paren":
            page(f"div{{background:url/**/( {base}/url-paren.png)}}".replace("( ", "(")),
        "import-url-comment-paren":
            page(f"@import url/**/( {base}/import-url-paren.css);".replace("( ", "(")),
        "at-comment-import": page(f'@/**/import "{base}/at-import.css";'),
        # Adjacent comment positions.
        "url-paren-comment-inside":
            page(f"div{{background:url(/**/{base}/inside.png)}}"),
        "url-paren-comment-quoted":
            page(f'div{{background:url(/**/"{base}/inside-quoted.png")}}'),
        "comment-hides-url":
            page(f"/* div{{background:url({base}/hidden.png)}} */ div{{color:red}}"),
        "style-attr-u-comment-rl":
            page("", f'<div style="background:u/**/rl({base}/attr-u-rl.png)">x</div>'),
    }
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, html in cases.items():
            path = os.path.join(tmp, name + ".html")
            with open(path, "w") as fh:
                fh.write(html)
            before = len(hits)
            subprocess.run(
                [chrome, "--headless", "--disable-gpu", "--no-sandbox",
                 "--virtual-time-budget=4000", "--dump-dom",
                 "file://" + path],
                capture_output=True, text=True, timeout=30)
            results[name] = hits[before:]
            print(name, "FETCHED", results[name] or "-")
    print(json.dumps(results, indent=1))
    return 0

if __name__ == "__main__":
    sys.exit(main())
