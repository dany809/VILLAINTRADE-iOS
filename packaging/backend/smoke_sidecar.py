"""Exercise the actual frozen sidecar twice using disposable data and no orders."""
from pathlib import Path
import argparse,hashlib,json,os,secrets,socket,subprocess,sys,tempfile,time,urllib.error,urllib.request


def request(url, *, nonce=None, method='GET'):
    headers={'X-VT-Desktop-Nonce':nonce} if nonce else {}
    with urllib.request.urlopen(urllib.request.Request(url,method=method,headers=headers),timeout=2) as response:
        return json.loads(response.read())


# VT_SIDECAR_EXIT_WAIT_V1_BEGIN
class _WindowsSmokeChild:
    """Wait for the exact test child, not just disappearance of its HTTP port.

    Open the handle immediately after the test launcher exits. The handle pins
    the process object, avoiding PID reuse while shutdown is being observed.
    No process is terminated, and access errors/timeouts remain test failures.
    """
    def __init__(self, pid):
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1 or pid == os.getpid():
            raise AssertionError('Invalid isolated smoke child PID')
        self.pid = pid
        self.handle = None
        self.kernel = None
        if os.name != 'nt':
            return
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel = kernel
        # SYNCHRONIZE only: this handle cannot terminate or modify the backend.
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            error = ctypes.get_last_error()
            if error == 87:  # ERROR_INVALID_PARAMETER: the PID has already exited.
                return
            raise ctypes.WinError(error)
        self.handle = handle

    def wait(self, timeout=30):
        if self.handle is None:
            return
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 120:
            raise ValueError('Smoke exit timeout must be in (0, 120] seconds')
        result = self.kernel.WaitForSingleObject(self.handle, int(timeout * 1000))
        if result == 0:  # WAIT_OBJECT_0: the process has actually terminated.
            return
        if result == 258:  # WAIT_TIMEOUT
            raise AssertionError(
                'Frozen backend stopped responding but did not exit within '
                + str(timeout) + ' seconds after parent exit; lock cleanup is not accepted as success')
        if result == 0xFFFFFFFF:  # WAIT_FAILED
            raise self.ctypes.WinError(self.ctypes.get_last_error())
        raise AssertionError('Unexpected process wait result: ' + str(result))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.handle is not None:
            handle, self.handle = self.handle, None
            if not self.kernel.CloseHandle(handle) and exc_type is None:
                raise self.ctypes.WinError(self.ctypes.get_last_error())
        if exc is not None:
            # A later TemporaryDirectory cleanup error must not hide the cause.
            print('PARENT-EXIT SMOKE FAILURE: ' + str(exc), file=sys.stderr, flush=True)
        return False
# VT_SIDECAR_EXIT_WAIT_V1_END


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--binary',required=True,type=Path);parser.add_argument('--report',type=Path);args=parser.parse_args()
    if not args.binary.is_file():raise SystemExit('Frozen executable is missing; no successful package is claimed.')
    checks=[]
    manifest=json.loads((args.binary.parent/'BUILD-MANIFEST.json').read_text(encoding='utf-8'))
    expected_identity=manifest['build_identity']
    actual_sdk=None
    with tempfile.TemporaryDirectory(prefix='vt-frozen-smoke-') as isolated:
        directory=Path(isolated)/'private-data';nonce=secrets.token_hex(32);first_key=None
        for cycle in range(3):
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
                assert health['frozen'] is True, 'Smoke must exercise the actual frozen executable'
                assert health['build_identity']==expected_identity, 'Running backend identity differs from the built payload manifest'
                diagnostic=request(url+'/api/desktop/diagnostics',nonce=nonce)
                assert diagnostic['build_identity']==expected_identity
                actual_sdk=diagnostic['native_sdk']
                assert not actual_sdk['terminal_initialized'] and not actual_sdk['account_queried']
                if os.name=='nt':
                    assert actual_sdk['module_available'] and actual_sdk['code']=='MT5_NATIVE_IMPORT_OK', 'Official MT5 native module failed inside actual frozen executable: '+json.dumps(actual_sdk,sort_keys=True)
                    assert actual_sdk['sdk_version']=='5.0.6231'
                with socket.socket() as duplicate_sock:
                    duplicate_sock.bind(('127.0.0.1',0));duplicate_port=duplicate_sock.getsockname()[1]
                duplicate=subprocess.Popen([str(args.binary.resolve()),'--port',str(duplicate_port),'--data-dir',str(directory),'--parent-pid',str(os.getpid())],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    assert duplicate.wait(timeout=30)==2, 'A duplicate frozen backend accepted the same writable database'
                finally:
                    if duplicate.poll() is None:duplicate.kill();duplicate.wait(timeout=5)
                try:request(url+'/api/desktop/shutdown',nonce='wrong-token',method='POST')
                except urllib.error.HTTPError as exc:assert exc.code==403
                else:raise AssertionError('Incorrect native shutdown token was accepted.')
                key=(directory/'master.key').read_bytes()
                if first_key is None:first_key=key
                else:assert key==first_key,'Restart replaced the existing encryption key'
                assert not (Path(isolated)/'missing-study.sqlite').exists()
                if cycle==1:
                    # Terminate the actual native process without app shutdown;
                    # next cycle must recover its OS lock and preserved vault.
                    process.kill();process.wait(timeout=15)
                else:
                    result=request(url+'/api/desktop/shutdown',nonce=nonce,method='POST')
                    assert result['stopping'] and not result['positions_closed']
                    process.wait(timeout=15)
                    assert process.returncode==0
                checks.append({'cycle':cycle+1,'booted':True,'instance_verified':True,'build_identity_verified':True,'duplicate_database_owner_rejected':True,'incorrect_shutdown_rejected':True,'live_execution_disabled':True,'original_study_created':False,'graceful_shutdown':cycle!=1,'forced_crash':cycle==1,'matching_key_preserved':True})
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
        parent_state=json.loads(parent_marker.read_text())
        assert parent_state['ready']
        with _WindowsSmokeChild(parent_state['child_pid']) as child_exit:
            for attempt in range(100):
                try:request('http://127.0.0.1:'+str(parent_port)+'/api/final/health')
                except (OSError,ValueError,urllib.error.URLError):break
                time.sleep(.1)
            else:raise AssertionError('Frozen backend kept serving after its parent exited')
            # Uvicorn closes its listener BEFORE completing lifespan shutdown.
            # Windows still forbids removal of .desktop-backend.lock until the
            # backend has exited. Waiting on its process handle closes this race.
            child_exit.wait(timeout=30)
        checks.append({'parent_exit':'actual separate parent process exited after verified readiness','backend_stopped_serving':True,'windows_process_exit_wait_verified':os.name=='nt','passed':True})
        manifests=list((directory/'desktop_backups').glob('native_*/verification.json'))
        assert len(manifests)==1 and json.loads(manifests[0].read_text())['original_database_modified'] is False
    report={'type':'Actual frozen executable smoke test','binary':str(args.binary),'build_identity':expected_identity,'native_sdk':actual_sdk,'crash_recovery_verified':True,'checks':checks,'verified_backup_after_restart':True,'financial_transactions':0,'real_broker_authentication':False,'private_model_credentials_used':False,'passed':True}
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
