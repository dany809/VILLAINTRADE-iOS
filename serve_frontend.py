"""Compatibility entrypoint. Never serve raw dashboard files over port 5500.

All private UI/API are now delivered by FastAPI on loopback port 8000,
protected by password, TOTP and an HttpOnly session cookie.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse

class RedirectHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(302)
        self.send_header('Location','http://127.0.0.1:8000/login')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length','0')
        self.end_headers()
    def do_POST(self):
        self.send_error(405)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--lan',action='store_true')
    opts=parser.parse_args()
    if opts.lan:
        parser.error('LAN HTTP disabled by the security hardening stage. Use a reviewed HTTPS solution instead.')
    print('Compatibility redirect only. Secure login: http://127.0.0.1:8000/login')
    ThreadingHTTPServer(('127.0.0.1',5500),RedirectHandler).serve_forever()
