"""Exercise the actual frozen sidecar twice using disposable data and no orders."""
from pathlib import Path
import argparse,hashlib,json,os,secrets,socket,subprocess,sys,tempfile,time,urllib.error,urllib.request


def request(url, *, nonce=None, method='GET'):
    headers={'X-VT-Desktop-Nonce':nonce} if nonce else {}
    with urllib.request.urlopen(urllib.request.Request(url,method=method,headers=headers),timeout=2) as response:
        return json.loads(response.read())


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--binary',required=True,type=Path);parser.add_argument('--report',type=Path);args=parser.parse_args()
    if not args.binary.is_file():raise SystemExit('Frozen executable is missing; no successful package is claimed.')
    checks=[]
    with tempfile.TemporaryDirectory(prefix='vt-frozen-smoke-') as isolated:
        directory=Path(isolated)/'private-data';nonce=secrets.token_hex(32);first_key=None
        for cycle in range(2):
            with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
            env={**os.environ,'VT_DESKTOP_NONCE':nonce,'VT_ENABLE_LIVE_EXECUTION':'false','VT_AI_PROVIDER':'ollama','VT_AI_MODEL':'','VT_AI_API_KEY':'','VT_RESEARCH30_DB_PATH':str(Path(isolated)/'missing-study.sqlite')}
            process=subprocess.Popen([str(args.binary.resolve()),'--port',str(port),'--data-dir',str(directory),'--parent-pid',str(os.getpid())],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                url='http://127.0.0.1:'+str(port)
                for _ in range(300):
                    if process.poll() is not None:
                        raise AssertionError('Frozen backend exited before health response (code '+str(process.returncode)+').')
                    try:
                        health=request(url+'/api/final/health')
                        break
                    except (OSError,ValueError,urllib.error.URLError):time.sleep(.1)
                else:raise AssertionError('Frozen backend did not become ready within 30 seconds.')
                assert health['instance_id']==hashlib.sha256(nonce.encode()).hexdigest()
                assert health['live_execution_enabled'] is False
                assert health['research30_integrated'] is True
                try:request(url+'/api/desktop/shutdown',nonce='wrong-token',method='POST')
                except urllib.error.HTTPError as exc:assert exc.code==403
                else:raise AssertionError('Incorrect native shutdown token was accepted.')
                key=(directory/'master.key').read_bytes()
                if first_key is None:first_key=key
                else:assert key==first_key,'Restart replaced the existing encryption key'
                assert not (Path(isolated)/'missing-study.sqlite').exists()
                result=request(url+'/api/desktop/shutdown',nonce=nonce,method='POST')
                assert result['stopping'] and not result['positions_closed']
                process.wait(timeout=15)
                assert process.returncode==0
                checks.append({'cycle':cycle+1,'booted':True,'instance_verified':True,'incorrect_shutdown_rejected':True,'live_execution_disabled':True,'original_study_created':False,'graceful_shutdown':True,'matching_key_preserved':True})
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
        # A separate real parent process exits after its child reports ready.
        # The backend must then stop serving without an explicit shutdown call.
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));parent_port=sock.getsockname()[1]
        parent_marker=Path(isolated)/'parent-exit.json'
        launcher="""
import hashlib,json,os,subprocess,sys,time,urllib.request
binary,directory,port,nonce,marker=sys.argv[1:]
env={**os.environ,'VT_DESKTOP_NONCE':nonce,'VT_ENABLE_LIVE_EXECUTION':'false','VT_AI_PROVIDER':'ollama','VT_AI_MODEL':'','VT_AI_API_KEY':''}
child=subprocess.Popen([binary,'--data-dir',directory,'--port',port,'--parent-pid',str(os.getpid())],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
for attempt in range(300):
    if child.poll() is not None:raise SystemExit('Child stopped before parent-exit verification')
    try:
        with urllib.request.urlopen('http://127.0.0.1:'+port+'/api/final/health',timeout=1) as response:health=json.load(response)
        assert health['instance_id']==hashlib.sha256(nonce.encode()).hexdigest()
        with open(marker,'w') as output:json.dump({'child_pid':child.pid,'ready':True},output)
        raise SystemExit(0)
    except (OSError,ValueError):time.sleep(.1)
child.terminate();raise SystemExit('Parent-exit child failed readiness')
"""
        subprocess.run([sys.executable,'-c',launcher,str(args.binary.resolve()),str(directory),str(parent_port),nonce,str(parent_marker)],env=env,check=True,timeout=35)
        assert json.loads(parent_marker.read_text())['ready']
        for attempt in range(100):
            try:request('http://127.0.0.1:'+str(parent_port)+'/api/final/health')
            except (OSError,ValueError,urllib.error.URLError):break
            time.sleep(.1)
        else:raise AssertionError('Frozen backend kept serving after its parent exited')
        checks.append({'parent_exit':'actual separate parent process exited after verified readiness','backend_stopped_serving':True,'passed':True})
        manifests=list((directory/'desktop_backups').glob('native_*/verification.json'))
        assert len(manifests)==1 and json.loads(manifests[0].read_text())['original_database_modified'] is False
    report={'type':'Actual frozen executable smoke test','binary':str(args.binary),'checks':checks,'verified_backup_after_restart':True,'financial_transactions':0,'real_broker_authentication':False,'private_model_credentials_used':False,'passed':True}
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
