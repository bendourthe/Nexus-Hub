"""Loopback Messages transport for the bounded T027 experiment.

The runner supplies a fixed upstream and a fresh local token per arm. Requests
carry no upstream credential. A full response is validated before any client
tool invocation becomes visible, including when the client requested SSE.
"""
from __future__ import annotations

import hmac
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from .t027_budget import Refused
from .t027_messages import dispatch


def stream_body(message):
    events = []
    def emit(kind, **fields):
        data = json.dumps(dict(type=kind, **fields), separators=(",", ":"))
        events.append(f"event: {kind}\ndata: {data}\n\n")
    emit("message_start", message=dict(message, content=[], stop_reason=None, stop_sequence=None))
    for index, block in enumerate(message["content"]):
        kind = block["type"]
        start = dict(block)
        deltas = []
        if kind == "tool_use":
            start["input"] = {}
            deltas.append(dict(type="input_json_delta", partial_json=json.dumps(block["input"])))
        elif kind == "text":
            start["text"] = ""
            deltas.append(dict(type="text_delta", text=block["text"]))
        elif kind == "thinking":
            start.update(thinking="", signature="")
            deltas.extend([dict(type="thinking_delta", thinking=block["thinking"]),
                           dict(type="signature_delta", signature=block["signature"])])
        emit("content_block_start", index=index, content_block=start)
        for delta in deltas:
            emit("content_block_delta", index=index, delta=delta)
        emit("content_block_stop", index=index)
    emit("message_delta", delta=dict(stop_reason=message["stop_reason"],
                                     stop_sequence=message.get("stop_sequence")),
         usage=dict(output_tokens=message["usage"]["output_tokens"]))
    emit("message_stop")
    return "".join(events).encode()


def server(path, arm, token, send):
    if not isinstance(token, str) or len(token) < 32 or not token.isascii():
        raise ValueError("Expected a private local token")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            # Request bodies, auth headers and upstream errors must stay private.
            pass

        def reply(self, status, content, mime="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self):
            if self.path.partition("?")[0] != "/v1/messages":
                self.reply(404, b"{}")
                return
            key = self.headers.get("x-api-key", "")
            if not hmac.compare_digest(key.encode(), token.encode()):
                self.reply(403, b"{}")
                return
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 4 * 1024 * 1024 or self.headers.get("Transfer-Encoding"):
                    raise Refused("Invalid request length")
                request = json.loads(self.rfile.read(size))
                result = dispatch(path, arm, request, send)
                if request.get("stream"):
                    self.reply(200, stream_body(result), "text/event-stream")
                else:
                    self.reply(200, json.dumps(result).encode())
            except (Refused, KeyError, ValueError, TypeError, RecursionError):
                self.reply(400, b'{"type":"error","error":{"type":"invalid_request_error","message":"Experiment request refused"}}')
            except Exception:
                self.reply(502, b'{"type":"error","error":{"type":"api_error","message":"Experiment transport stopped"}}')

    class LocalServer(HTTPServer):
        def get_request(self):
            sock, address = super().get_request()
            sock.settimeout(30)
            return sock, address

    return LocalServer(("127.0.0.1", 0), Handler)
