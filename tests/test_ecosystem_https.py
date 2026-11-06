"""Actual TLS loopback proxy fixture; not a Tailscale or physical-device test."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import ipaddress,json,secrets,socket,ssl,threading,time
import httpx
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from final_app import create_app
from vtcore.security import totp_code


def test_real_trusted_https_proxy_mobile_auth_sync_and_dedup(tmp_path,monkeypatch):
    secret=secrets.token_hex(32)
    monkeypatch.setenv('VT_REMOTE_ENABLED','true');monkeypatch.setenv('VT_REMOTE_ORIGINS','capacitor://localhost');monkeypatch.setenv('VT_REMOTE_PROXY_SECRET',secret)
    monkeypatch.setenv('VT_AI_PROVIDER','ollama');monkeypatch.setenv('VT_AI_MODEL','');monkeypatch.setenv('VT_RESEARCH30_DB_PATH',str(tmp_path/'missing-study.sqlite'))
    with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
    monkeypatch.setenv('VT_PORT',str(port))
    app=create_app(tmp_path/'private');runtime=app.state.runtime
    password='TLS-fixture-admin-'+secrets.token_hex(12);enrollment=runtime.security.setup(password)
    before=runtime.security.login(password)
    runtime.security.enable_totp(before['token'],totp_code(enrollment['secret'],int(time.time()//30)-1))
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,proxy_headers=False,log_level='error',access_log=False))
    backend=threading.Thread(target=server.run,daemon=True);backend.start()
    with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=5) as local:
        for _ in range(100):
            try:
                if local.get('/api/final/health').status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.02)
        else:raise AssertionError('Local TLS-test backend startup timed out')
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'VILLAINTRADE ephemeral TLS fixture')]);now=datetime.now(timezone.utc)
        certificate=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(hours=1)).add_extension(x509.BasicConstraints(ca=True,path_length=None),critical=True).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),critical=False).sign(key,hashes.SHA256())
        cert=tmp_path/'fixture.crt';private=tmp_path/'fixture.key';cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM));private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()));private.chmod(0o600)
        class Proxy(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):self.forward()
            def do_POST(self):self.forward()
            def do_OPTIONS(self):self.forward()
            def forward(self):
                if not self.path.startswith('/api/v1/'):
                    self.send_error(404);return
                headers={k:v for k,v in self.headers.items() if k.lower() in ('authorization','origin','content-type','idempotency-key')}
                headers.update({'X-VT-Proxy-Token':secret,'X-Forwarded-Proto':'https'})
                body=self.rfile.read(int(self.headers.get('content-length',0)))
                response=local.request(self.command,self.path,headers=headers,content=body)
                self.send_response(response.status_code)
                for k,v in response.headers.items():
                    if k.lower() in ('content-type','access-control-allow-origin','access-control-allow-headers'):self.send_header(k,v)
                self.send_header('Content-Length',str(len(response.content)));self.end_headers();self.wfile.write(response.content)
        proxy=ThreadingHTTPServer(('127.0.0.1',0),Proxy)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,private);proxy.socket=tls.wrap_socket(proxy.socket,server_side=True)
        worker=threading.Thread(target=proxy.serve_forever,daemon=True);worker.start()
        try:
            context=ssl.create_default_context(cafile=str(cert))
            with httpx.Client(base_url=f'https://127.0.0.1:{proxy.server_port}',verify=context,trust_env=False,timeout=10,headers={'Origin':'capacitor://localhost'}) as phone:
                assert phone.get('/api/v1/sync/snapshot').status_code==401
                assert phone.get('/api/final/auth/setup').status_code==404
                assert local.get('/api/v1/health',headers={'X-Forwarded-Proto':'https','Origin':'capacitor://localhost'}).status_code==403
                login=phone.post('/api/v1/auth/login',json={'password':password,'totp':totp_code(enrollment['secret'],int(time.time()//30))});assert login.status_code==200,login.text
                phone.headers['Authorization']='Bearer '+login.json()['token']
                response=phone.get('/api/v1/sync/snapshot');assert response.status_code==200
                assert response.headers['Access-Control-Allow-Origin']=='capacitor://localhost'
                snapshot=response.json();assert snapshot['state']['account'] is None
                payload={'operation':'notifications.configure','payload':{'preferences':{'system':False}},'expected_version':snapshot['version']}
                import uuid
                duplicate={'Idempotency-Key':str(uuid.uuid4())}
                first=phone.post('/api/v1/sync/commands',json=payload,headers=duplicate);assert first.status_code==200
                again=phone.post('/api/v1/sync/commands',json=payload,headers=duplicate);assert again.status_code==200 and again.json()['replayed'] is True
                assert first.json()['version']==again.json()['version']
                preferences=phone.get('/api/v1/notifications').json()['preferences']
                assert preferences['system'] is False and 'paper' not in preferences
                assert phone.post('/api/v1/proposals/example/approve',json={}).status_code==404
                assert not (tmp_path/'missing-study.sqlite').exists()
        finally:
            proxy.shutdown();proxy.server_close();worker.join(timeout=5)
            server.should_exit=True;backend.join(timeout=10)
            assert not backend.is_alive()
