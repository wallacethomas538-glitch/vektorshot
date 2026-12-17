"""Actual-browser controls for CSS string-URL image functions.

Independent testing of fix/css-comment-tokenization (c5f4041)
found background:image-set("https://evil.example/x.png" 1x) --
the string form, no url() -- allowed by both gates while
Chromium fetches it. This probe establishes, against a local
HTTP server in headless Chromium, which CSS functions fetch a
bare string argument: image-set / -webkit-image-set,
cross-fade, image(), element(), and @font-face src().
Positive controls must fetch or the harness is invalid.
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
        "pos-image-set-string":
            page(f'div{{background:image-set("{base}/pos-image-set.png" 1x)}}'),
        "pos-webkit-image-set-string":
            page(f"div{{background:-webkit-image-set('{base}/pos-webkit-image-set.png' 1x)}}"),
        "pos-image-set-url":
            page(f"div{{background:image-set(url({base}/pos-image-set-url.png) 1x)}}"),
        # Audit: other string-URL CSS functions.
        "cross-fade-string":
            page(f'div{{background:cross-fade("{base}/cross-fade.png" 50%, url({base}/cross-fade-b.png))}}'),
        "webkit-cross-fade-string":
            page(f'div{{background:-webkit-cross-fade("{base}/wk-cross-fade.png", url({base}/wk-cross-fade-b.png), 50%)}}'),
        "image-fn-string":
            page(f'div{{background:image("{base}/image-fn.png")}}'),
        "element-string":
            page(f'div{{background:element("{base}/element.png")}}'),
        "fontface-src-string":
            page(f'@font-face{{font-family:x;src:"{base}/font.woff2"}} div{{font-family:x}}'),
        "fontface-src-fn-string":
            page(f'@font-face{{font-family:x;src:src("{base}/font2.woff2")}} div{{font-family:x}}'),
        "image-set-comment-split":
            page(f'div{{background:image/**/ -set("{base}/split.png" 1x)}}'.replace("/**/ -", "/**/-")),
        "image-set-type-string":
            page(f'div{{background:image-set("{base}/typed.png" type("image/png") 1x)}}'),
        # Negative control: local relative target, no server hit.
        "local-image-set-string":
            page('div{background:image-set("local.png" 1x)}'),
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
