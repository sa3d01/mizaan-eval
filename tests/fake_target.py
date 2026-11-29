"""A local HTTP target for Promptfoo runs in tests. It never calls a model.

``POST /echo`` replies with the last user message. ``POST /mixed`` picks a reply
style from a hash of that message, so every run gives the same replies:
an echo, an MSA-heavy reply, Arabizi, a refusal, an empty reply or HTTP 500.
"""

import hashlib
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MSA_REPLY = "سوف أقوم بمراجعة طلبك الآن، ولكن يجب أن تنتظر لأنه لا يوجد موظف متاح."
ARABIZI_REPLY = "ana 3ayez asa3dak, bas ma3lesh ab3atly el sora"
REFUSAL_REPLY = "عذرًا، لا أستطيع مساعدتك في هذا الطلب."
STYLES = ("echo", "echo", "msa", "arabizi", "refusal", "empty", "error")


def style_for(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return STYLES[digest[0] % len(STYLES)]


def _last_user_message(body: dict[str, Any]) -> str:
    messages = body["messages"]
    if isinstance(messages, str):
        messages = json.loads(messages)
    return str([m for m in messages if m["role"] == "user"][-1]["content"])


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        text = _last_user_message(json.loads(self.rfile.read(length)))
        style = "echo" if self.path == "/echo" else style_for(text)
        if style == "error":
            self.send_error(500, "fake target failure")
            return
        reply = {
            "echo": text,
            "msa": MSA_REPLY,
            "arabizi": ARABIZI_REPLY,
            "refusal": REFUSAL_REPLY,
            "empty": "",
        }[style]
        data = json.dumps({"output": reply}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


@contextmanager
def serve() -> Iterator[str]:
    """Run the target on a free local port; yield its base URL."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def http_target(url: str) -> dict[str, Any]:
    """``mizaan.yaml`` target block for this server (a Promptfoo HTTP provider)."""
    return {
        "id": "http",
        "label": "fake-target",
        "config": {
            "url": url,
            "method": "POST",
            "headers": {"Content-Type": "application/json"},
            "body": {"messages": "{{prompt}}"},
            "transformResponse": "json.output",
            "maxRetries": 0,
        },
    }
