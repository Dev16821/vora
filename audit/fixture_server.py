"""Deterministic fixture server for scrapper.py recordings (port 8765)."""

import http.server
import os
import socketserver

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=FIXTURES, **kwargs)

    def do_GET(self):
        if self.path == "/redir-login":
            self.send_response(302)
            self.send_header("Location", "http://localhost:8765/login/")
            self.end_headers()
            return
        if self.path == "/huge.html":
            body = (b"<html><body>" + b"<p>chunk</p>" * 600_000 + b"</body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/badlength.html":
            body = b"<html><body><p>small body</p></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", "9223372036854775808")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *args):
        pass


with socketserver.TCPServer(("127.0.0.1", 8765), Handler) as httpd:
    httpd.serve_forever()
