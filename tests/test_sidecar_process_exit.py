"""Controlled WinAPI failure cases plus an actual process-handle check on Windows."""
from pathlib import Path
import ast
import ctypes
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

TARGET = Path(__file__).resolve().parents[1] / 'packaging' / 'backend' / 'smoke_sidecar.py'
spec = importlib.util.spec_from_file_location('vt_smoke_under_test', TARGET)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)

class Function:
    def __init__(self, action): self.action = action; self.calls = []
    def __call__(self, *args): self.calls.append(args); return self.action(*args)

class Kernel:
    def __init__(self, result=0, handle=0x123456789, wait=None, close=True):
        self.OpenProcess = Function(lambda *args: handle)
        self.WaitForSingleObject = Function(wait or (lambda *args: result))
        self.CloseHandle = Function(lambda *args: close)

class ExitTests(unittest.TestCase):
    def api(self, kernel, error=5):
        from contextlib import ExitStack
        stack=ExitStack()
        stack.enter_context(patch.object(smoke,'os',SimpleNamespace(name='nt',getpid=os.getpid)))
        stack.enter_context(patch.object(ctypes,'WinDLL',lambda *a,**k:kernel,create=True))
        stack.enter_context(patch.object(ctypes,'get_last_error',lambda:error,create=True))
        stack.enter_context(patch.object(ctypes,'WinError',lambda code:OSError(code,'mock WinAPI error'),create=True))
        return stack

    def test_signaled_process_is_waited_and_handle_closed(self):
        k=Kernel()
        with self.api(k):
            with smoke._WindowsSmokeChild(1234567) as child: child.wait(30)
        self.assertEqual(k.OpenProcess.calls,[(0x00100000,False,1234567)])
        self.assertEqual(k.WaitForSingleObject.calls,[(0x123456789,30000)])
        self.assertEqual(k.CloseHandle.calls,[(0x123456789,)])

    def test_timeout_is_failure_not_success(self):
        k=Kernel(result=258)
        with self.api(k), self.assertRaisesRegex(AssertionError,'did not exit'):
            with smoke._WindowsSmokeChild(1234567) as child: child.wait(.001)
        self.assertEqual(len(k.CloseHandle.calls),1)

    def test_wait_failed_is_error(self):
        k=Kernel(result=0xFFFFFFFF)
        with self.api(k), self.assertRaises(OSError):
            with smoke._WindowsSmokeChild(1234567) as child: child.wait()
        self.assertEqual(len(k.CloseHandle.calls),1)

    def test_open_access_denied_is_error(self):
        k=Kernel(handle=0)
        with self.api(k,error=5), self.assertRaises(OSError):
            smoke._WindowsSmokeChild(1234567)
        self.assertEqual(k.CloseHandle.calls,[])

    def test_already_exited_pid_is_accepted(self):
        k=Kernel(handle=0)
        with self.api(k,error=87):
            with smoke._WindowsSmokeChild(1234567) as child: child.wait()
        self.assertEqual(k.WaitForSingleObject.calls,[])

    def test_invalid_pid_is_rejected(self):
        for pid in [0,1,-1,True,'123',os.getpid()]:
            with self.subTest(pid=pid), self.assertRaises(AssertionError): smoke._WindowsSmokeChild(pid)

    def test_existing_assertion_is_not_swallowed(self):
        k=Kernel()
        with self.api(k), self.assertRaisesRegex(AssertionError,'original failed check'):
            with smoke._WindowsSmokeChild(1234567): raise AssertionError('original failed check')
        self.assertEqual(len(k.CloseHandle.calls),1)

    def test_close_failure_is_not_success(self):
        k=Kernel(close=False)
        with self.api(k), self.assertRaises(OSError):
            with smoke._WindowsSmokeChild(1234567) as child: child.wait()

    def test_unexpected_wait_result_is_failure(self):
        k=Kernel(result=128)
        with self.api(k), self.assertRaises(AssertionError):
            with smoke._WindowsSmokeChild(1234567) as child: child.wait()

    @unittest.skipUnless(os.name == 'nt', 'Native Windows API needs Windows')
    def test_native_windows_process_handle(self):
        child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(.5)'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with smoke._WindowsSmokeChild(child.pid) as waiter:
                self.assertIsNotNone(waiter.handle)
                waiter.wait(5)
            self.assertEqual(child.wait(timeout=2),0)
        finally:
            if child.poll() is None: child.kill(); child.wait()

    def test_wait_happens_before_success_and_cleanup(self):
        tree=ast.parse(TARGET.read_text(encoding='utf-8-sig'))
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        wait=next(n for n in ast.walk(main) if isinstance(n,ast.Call) and ast.unparse(n.func)=='child_exit.wait')
        report=next(n for n in ast.walk(main) if isinstance(n,ast.Expr) and 'windows_process_exit_wait_verified' in ast.unparse(n))
        manifests=next(n for n in ast.walk(main) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=='manifests')
        self.assertLess(wait.lineno,report.lineno)
        self.assertLess(report.lineno,manifests.lineno)

    def test_real_delayed_process_exit_uses_wait_not_ready_marker(self):
        # An actual Python child remains alive with an open fixture file after
        # announcing shutdown. Windows API calls alone are mocked on this host.
        with tempfile.TemporaryDirectory(prefix='vt-exit-wait-test-') as directory:
            marker=Path(directory)/'http-stopped'
            code='import pathlib,sys,time; d=pathlib.Path(sys.argv[1]); f=(d/"lock").open("w"); (d/"http-stopped").write_text("stopped"); time.sleep(.35); f.close()'
            child=subprocess.Popen([sys.executable,'-c',code,directory],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                until=time.monotonic()+5
                while not marker.exists() and time.monotonic()<until: time.sleep(.005)
                self.assertTrue(marker.exists())
                self.assertIsNone(child.poll(), 'Fixture should still be shutting down')
                def wait(handle,milliseconds):
                    try: child.wait(timeout=milliseconds/1000); return 0
                    except subprocess.TimeoutExpired: return 258
                k=Kernel(wait=wait)
                with self.api(k):
                    with smoke._WindowsSmokeChild(child.pid) as waiter: waiter.wait(5)
                self.assertEqual(child.poll(),0)
            finally:
                if child.poll() is None: child.kill(); child.wait()

if __name__=='__main__': unittest.main(verbosity=2)
