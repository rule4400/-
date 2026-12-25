"""起動するとブラウザに画面を開く。このパソコンの中からしか使えない。"""
import json
import secrets
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import redact
import transcribe

HERE = Path(__file__).resolve().parent
PAGE = (HERE / "index.html").read_bytes()
TOKEN = secrets.token_urlsafe(24)
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "connect-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'")

job = {"state": "idle"}
lock = threading.Lock()


def run(f):
    def progress(msg, ratio):
        job.update(message=msg, ratio=ratio)
    try:
        with f:
            rows = transcribe.transcribe(f, progress)
        job.update(state="done", rows=rows)
    except Exception as e:
        job.update(state="error", message=f"処理できませんでした：{e}")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, code=200, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        # 他のサイトやほかの端末から読まれないようにする
        host = f"127.0.0.1:{self.server.server_address[1]}"
        return self.headers.get("Host") == host and secrets.compare_digest(
            self.headers.get("X-Token") or "", TOKEN)

    def do_GET(self):
        if self.path == "/":
            return self.send(PAGE, kind="text/html")
        if not self.allowed():
            return self.send({"error": "forbidden"}, 403)
        if self.path == "/status":
            out = dict(job)
            if job["state"] == "done":
                job.clear()
                job["state"] = "idle"  # 渡したら、こちら側には残さない
            return self.send(out)
        self.send({"error": "not found"}, 404)

    def do_POST(self):
        if not self.allowed():
            self.close_connection = True
            return self.send({"error": "forbidden"}, 403)
        size = int(self.headers.get("Content-Length") or 0)
        if self.path == "/redact":
            q = json.loads(self.rfile.read(size))
            return self.send(redact.redact(q["texts"], q["words"], q["manual"], q["allow"]))
        if self.path == "/transcribe":
            with lock:
                if job["state"] == "running":
                    self.close_connection = True
                    return self.send({"error": "ほかのファイルを処理中です。"}, 409)
                job.clear()
                job.update(state="running", message="ファイルを読み込み中", ratio=0)
            f = tempfile.TemporaryFile()  # 閉じると自動で消える
            while size > 0 and (b := self.rfile.read(min(size, 1 << 20))):
                f.write(b)
                size -= len(b)
            f.seek(0)
            threading.Thread(target=run, args=(f,), daemon=True).start()
            return self.send({"ok": True})
        self.send({"error": "not found"}, 404)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/#{TOKEN}"
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print("ブラウザに画面が開きます。開かないときは、次のアドレスを貼り付けてください。")
    print(url)
    print("終わるときは、このウィンドウを閉じてください。", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
