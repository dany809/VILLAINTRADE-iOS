"""Source packaging never includes application profiles or private configuration."""
from pathlib import Path
import pytest
import package_ecosystem as package


def test_package_preserves_native_sources_and_mobile_build_but_excludes_runtime(tmp_path,monkeypatch):
    files=['final_app.py','apps/mobile/dist/index.html','apps/mobile/ios/App/App/Info.plist','.github/workflows/ios.yml','.env.final.example','apps/desktop/node_modules/private.js','apps/desktop/dist/native.exe','packaging/backend/dist/native','remote-access.json','Caddyfile.tailnet','signing.P12','phone.MOBILEPROVISION','token.KEY','custom-profile/MASTER.KEY','custom-profile/session.json']
    for name in files:
        path=tmp_path/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fixture')
    monkeypatch.setattr(package,'ROOT',tmp_path)
    included={p.relative_to(tmp_path).as_posix() for p in package.sources()}
    assert included=={'final_app.py','apps/mobile/dist/index.html','apps/mobile/ios/App/App/Info.plist','.github/workflows/ios.yml','.env.final.example'}


def test_package_refuses_runtime_in_source_root_instead_of_exporting_profile(tmp_path,monkeypatch):
    (tmp_path/'MASTER.KEY').write_text('private fixture')
    monkeypatch.setattr(package,'ROOT',tmp_path)
    with pytest.raises(RuntimeError,match='Runtime data'):list(package.sources())
