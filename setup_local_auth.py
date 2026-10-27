"""Set up a unique local API access key for Stage 9 without printing secrets.

Run: py -3.12 setup_local_auth.py
Only touches the local .env; creates a timestamped backup if it exists.
Never uploads secrets or enables live trading.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import os
import re
import secrets
import shutil

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"
TEMPLATE = ROOT / ".env.example"
KEY = re.compile(r"^\s*API_ACCESS_KEY\s*=.*$", re.MULTILINE)


def setup_local_auth(root: Path = ROOT) -> tuple[bool, Path]:
    env = root / ".env"
    template = root / ".env.example"
    if env.exists():
        content = env.read_text(encoding="utf-8-sig")
    else:
        if not template.is_file():
            raise FileNotFoundError(".env.example not found; no file changed")
        content = template.read_text(encoding="utf-8-sig")
    match = KEY.search(content)
    current = match.group(0).partition("=")[2].strip().strip('"\'') if match else ""
    if current and not current.startswith("REPLACE_WITH_"):
        return False, env
    replacement = "API_ACCESS_KEY=" + secrets.token_urlsafe(32)
    result = KEY.sub(replacement, content, count=1) if match else content.rstrip() + "\n" + replacement + "\n"
    if env.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f_UTC")
        backup = root / (".env.backup_" + stamp)
        shutil.copy2(env, backup)
    temporary = root / ".env.pending"
    try:
        temporary.write_text(result, encoding="utf-8")
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        temporary.replace(env)
    finally:
        if temporary.exists():
            temporary.unlink()
    return True, env


def main():
    changed, path = setup_local_auth()
    if changed:
        print("Local API access key generated and stored in .env (key deliberately NOT printed).")
    else:
        print("Existing non-placeholder API access key left unchanged.")
    print("Open the local .env file on your own PC; copy API_ACCESS_KEY into Settings > Backend Connection.")
    print("Restart FastAPI after updating .env. Never upload .env or share the key.")
    print("Base/0x credentials are not needed for Solana monitoring; Groq requires your own provider key.")


if __name__ == "__main__":
    main()
