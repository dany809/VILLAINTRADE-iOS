"""Locally enroll the dashboard password and authenticator app (TOTP).
Never commit or share .security_auth.json or the seed printed once below.
"""
from getpass import getpass
from pathlib import Path
import os
import secrets
import sys
import security_gate

ROOT=Path(__file__).resolve().parent
if __name__=='__main__':
    if security_gate.CREDENTIAL_FILE.exists():
        sys.exit('Existing 2FA setup detected; refusing to overwrite your security credentials.')
    print('VILLAINTRADE: local dashboard login setup (password + authenticator).')
    pwd=getpass('Choose unique password (15+ characters): ')
    confirm=getpass('Repeat password: ')
    if pwd != confirm:
        sys.exit('Passwords do not match. Nothing was saved.')
    try:
        data,seed=security_gate.make_credentials(pwd)
    except ValueError as exc:
        sys.exit(str(exc))
    security_gate.save_credentials(data)
    # Initialize API key if missing, while preserving any existing .env values.
    env=ROOT/'.env'
    if not env.exists():
        text=(ROOT/'.env.example').read_text(encoding='utf-8') if (ROOT/'.env.example').exists() else ''
    else:
        text=env.read_text(encoding='utf-8')
    import re
    found=re.search(r'^\s*API_ACCESS_KEY\s*=\s*(.*)$',text,re.M)
    if not found or not found.group(1).strip() or found.group(1).strip().startswith('REPLACE_WITH_'):
        if env.exists():
            from datetime import datetime,timezone
            import shutil
            shutil.copy2(env, ROOT/('.env.backup_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_UTC')))
        key=secrets.token_urlsafe(48)
        if found:
            text=text[:found.start()]+f'API_ACCESS_KEY={key}'+text[found.end():]
        else:
            text+='\nAPI_ACCESS_KEY='+key+'\n'
        env.write_text(text,encoding='utf-8')
        if os.name!='nt': os.chmod(env,0o600)
    print('\nIMPORTANT: add this MANUAL setup key to an authenticator app; do not share it:')
    print(seed)
    print('Issuer: VILLAINTRADE | Account: Local Admin | Type: time-based | 6 digits / 30s')
    print('\nSecurity enabled. Start FastAPI on 127.0.0.1:8000 and open http://127.0.0.1:8000/login')
    print('Do NOT use http.server 5500 to access private dashboard files.')
