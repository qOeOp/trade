# api.telegram.org of this host: prints each message it is sent
import http.server, json, ssl
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        b = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        open("/tmp/telegram.log", "a").write(b + "\n")
        out = json.dumps({"ok": True, "result": {"message_id": 1}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    def log_message(self, *a): pass
c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain("/tls/s.pem", "/tls/s.key")
s = http.server.ThreadingHTTPServer(("127.0.0.1", 443), H); s.socket = c.wrap_socket(s.socket, server_side=True); s.serve_forever()
