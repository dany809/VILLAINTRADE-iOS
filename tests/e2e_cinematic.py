"""Launch actual FastAPI and the shared browser/installed-Electron presentation checks.

Uses a fresh temporary database and deliberately unconfigured providers. Synthetic
journal/council responses exist only in Playwright interception, never live data.
"""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def run():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="vt-cinematic-browser-") as directory:
        env = {
            **os.environ,
            "VT_DATA_DIR": directory,
            "VT_PORT": str(port),
            "VT_ENABLE_LIVE_EXECUTION": "false",
            "VT_AI_PROVIDER": "ollama",
            "VT_AI_MODEL": "",
            "VT_AI_API_KEY": "",
            "GROQ_API_KEY": "",
            "OPENAI_API_KEY": "",
            "VT_RESEARCH30_DB_PATH": str(Path(directory) / "absent-original-study.sqlite"),
        }
        with open(Path(directory) / "backend.log", "w") as log:
            backend = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "final_app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                cwd=ROOT, env=env, stdout=log, stderr=log,
            )
            try:
                for _ in range(150):
                    if backend.poll() is not None:
                        raise RuntimeError("Isolated cinematic backend exited during startup")
                    try:
                        with urllib.request.urlopen(url + "/api/final/health", timeout=.5):
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError("Isolated cinematic backend did not become healthy")
                result = subprocess.run(
                    ["node", "apps/desktop/test/cinematic-fixture.cjs"], cwd=ROOT,
                    env={**env, "VT_CINEMATIC_URL": url, "VT_CHROMIUM": os.getenv("VT_TEST_CHROMIUM", "/usr/bin/chromium")},
                    timeout=180, check=False,
                )
                if result.returncode:
                    raise SystemExit(result.returncode)
            finally:
                backend.terminate()
                try:
                    backend.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    backend.kill()
                    backend.wait(timeout=5)


if __name__ == "__main__":
    run()
