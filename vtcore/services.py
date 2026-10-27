"""Local availability discovery only; never collects or returns signing secrets."""
import importlib.util,os
from pathlib import Path

def mt5_availability():
    available=importlib.util.find_spec('MetaTrader5') is not None
    paths=set()
    if os.name=='nt':
        for env in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
            base=os.getenv(env)
            if not base:continue
            for directory in Path(base).glob('*'):
                if any(tag in directory.name.lower() for tag in ('metatrader','metaquotes','hfm','hf markets','hotforex')):
                    for name in ('terminal64.exe','terminal.exe'):
                        p=directory/name
                        if p.is_file():paths.add(str(p))
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
                for branch in (r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'):
                    try:
                        with winreg.OpenKey(hive,branch) as parent:
                            for i in range(winreg.QueryInfoKey(parent)[0]):
                                try:
                                    with winreg.OpenKey(parent,winreg.EnumKey(parent,i)) as k:
                                        name=winreg.QueryValueEx(k,'DisplayName')[0]
                                        if not any(x in name.lower() for x in ('metatrader','hfm','hf markets','hotforex')):continue
                                        location=Path(winreg.QueryValueEx(k,'InstallLocation')[0])
                                        for executable in ('terminal64.exe','terminal.exe'):
                                            path=location/executable
                                            if path.is_file():paths.add(str(path))
                                except OSError:continue
                    except OSError:continue
        except ImportError:pass
    return {'platform_supported':os.name=='nt','python_package_installed':available,'terminal_paths':sorted(paths),'attach_existing_session_supported':True,
            'message':'Use the signed-in MT5 terminal; an explicit login/server is optional for attachment.' if os.name=='nt' and available else 'Run on Windows with the official MetaTrader5 package and your broker terminal. This environment cannot provide a Windows terminal session.'}
