"""Verify and assemble this runner's Windows artifacts; never build or publish.

Called only after the normal Windows workflow has completed every test and the
actual installer/upgrade checks. Publication remains a separately guarded step.
Only explicit evidence paths are copied: no private workspace is traversed.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = 'dany809/VILLAINTRADE-iOS'
EVIDENCE_FILES = (
    'apps/desktop/dist/VILLAINTRADE-FINAL-Setup.exe',
    'apps/desktop/dist/SHA256SUMS.txt',
    'windows-backend-tests.xml', 'windows-backend-output.txt',
    'desktop-unit-tests.xml', 'mobile-unit-tests.xml', 'windows-release-gates.xml',
    'packaging/backend/dist/villaintrade-backend/BUILD-MANIFEST.json',
    'packaging/backend/WINDOWS_BUILD_DEPENDENCIES.txt',
    'docs/WINDOWS_MOBILE_NPM_AUDIT.json', 'docs/WINDOWS_DESKTOP_NPM_AUDIT.json',
    'docs/WINDOWS_SIDECAR_SMOKE.json', 'docs/DESKTOP_NATIVE_E2E.json',
    'docs/WINDOWS_INSTALLED_E2E.json', 'docs/WINDOWS_INSTALLER_ACCEPTANCE.json',
    'docs/WINDOWS_UPGRADE_OLD.json', 'docs/WINDOWS_UPGRADE_NEW.json',
    'docs/windows-installed-preview.png',
)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


gate = module('windows_release_gate', ROOT / '.github/scripts/verify_final_release.py')
exporter = module('windows_source_export', ROOT / 'scripts/package_final_source.py')


def captured_backend_summary(path: Path) -> dict:
    """Parse actual Tee-Object output, not an invented GitHub job-log header.

    The same Windows job records the command's nonzero exit as a failing step.
    The caller cross-checks these exact parent/subtest counts against strict
    JUnit evidence. Failed, skipped or ambiguous summaries cannot be accepted.
    """
    gate.require(path.stat().st_size <= 32 * 1024 * 1024, 'Oversized captured backend output')
    summaries = []
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        line = re.sub(r'\x1b\[[0-9;]*m', '', raw).strip()
        match = re.fullmatch(r'(\d+ passed(?:, \d+ (?:warnings?|subtests passed))*) in \d+(?:\.\d+)?s(?: \([^\r\n]+\))?', line)
        if not match:
            continue
        counts = {}
        for part in match[1].split(', '):
            count, label = part.split(' ', 1)
            label = 'warnings' if label in ('warning', 'warnings') else label
            gate.require(label not in counts, 'Repeated captured backend summary counter')
            counts[label] = int(count)
        summaries.append({'tests': counts['passed'], 'subtests_passed': counts.get('subtests passed', 0)})
    gate.require(len(summaries) == 1, 'Missing or ambiguous passing captured backend summary')
    return summaries[0]


def ci_identity(environment: dict, checkout: Path) -> tuple[str, int]:
    gate.require(environment.get('GITHUB_ACTIONS') == 'true'
                 and environment.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
                 and environment.get('GITHUB_REPOSITORY') == REPOSITORY
                 and environment.get('RUNNER_OS') == 'Windows',
                 'Direct Windows release requires the explicit private-repository Windows workflow')
    commit = environment.get('GITHUB_SHA', '')
    run_id = environment.get('GITHUB_RUN_ID', '')
    gate.require(gate.COMMIT.fullmatch(commit) and re.fullmatch(r'[1-9][0-9]*', run_id), 'Invalid CI source or run identity')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=checkout).decode().strip()
    gate.require(actual == commit, 'Checkout differs from the dispatched source commit')
    return commit, int(run_id)


def stage_evidence(checkout: Path, destination: Path) -> None:
    checkout = checkout.resolve()
    for relative in EVIDENCE_FILES:
        source = checkout / relative
        gate.require(source.is_file() and not source.is_symlink()
                     and checkout in source.resolve().parents,
                     'Missing or unsafe required Windows evidence: ' + relative)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def assemble(checkout: Path, output: Path, commit: str, run_id: int) -> dict:
    checkout = checkout.resolve()
    output = output.resolve()
    gate.require(gate.COMMIT.fullmatch(commit) and type(run_id) is int and run_id > 0, 'Invalid release identity')
    gate.require(checkout != output and checkout in output.parents, 'Release output must be a new directory within the checkout')
    gate.require(not output.exists(), 'Release output already exists; previous assets are never overwritten')
    output.mkdir(parents=True)
    evidence = output / 'evidence'
    stage_evidence(checkout, evidence)
    summary = captured_backend_summary(evidence / 'windows-backend-output.txt')
    # This is the same strict native-payload gate used for the combined release:
    # PE/checksum, exact frozen inputs, SDK import, three process lifecycles,
    # DPAPI, real install/reinstall/uninstall/upgrade and zero skipped tests.
    windows = gate.verify_windows_payload(evidence, commit, checkout, minimum=935,
                                         final_commit=commit, backend_summary=summary)
    release_tests = gate.verify_junit(evidence / 'windows-release-gates.xml', minimum=113)
    source_path = output / 'VILLAINTRADE-FINAL-SOURCE.zip'
    exporter.export(checkout, source_path, ref=commit)
    source = gate.verify_source(source_path, checkout)
    gate.require(source['source_commit'] == commit, 'Source export differs from native build')
    installer = output / gate.INSTALLER
    shutil.copy2(gate.unique(evidence, gate.INSTALLER), installer)
    gate.require(gate.file_sha(installer) == windows['installer_sha256'], 'Installer changed after verification')
    installed = gate.read_json(gate.unique(evidence, 'WINDOWS_INSTALLED_E2E.json'))
    native = gate.read_json(gate.unique(evidence, 'DESKTOP_NATIVE_E2E.json'))
    run_url = f'https://github.com/{REPOSITORY}/actions/runs/{run_id}'
    report = {
        'verified': True, 'scope': 'Windows CI evaluation candidate',
        'release_tag': 'windows-21.0.0-' + commit[:7],
        'repository': REPOSITORY, 'source_commit': commit,
        'workflow_run_id': run_id, 'workflow_run': run_url,
        'windows': windows, 'source': source, 'release_gate_tests': release_tests,
        'native_development_checks': native['passed'], 'native_installed_checks': installed['passed'],
        'backend_summary_origin': 'Actual pytest stdout captured in this same Windows job; cross-checked against JUnit',
        'external_provider_authentication_verified': False, 'physical_windows_hfm_verified': False,
        'ios_native_rebuilt': False, 'financial_transactions': 0,
        'limitations': [
            'Native acceptance uses isolated fixtures, not the owner\'s Windows installation or HFM terminal.',
            'Official MT5 SDK import was verified inside the frozen executable; real terminal/account/feed acceptance remains pending.',
            'No live provider credentials or real-money transactions were used.',
            'This Windows release does not rebuild or re-sign the separately released iPhone app.',
        ],
    }
    (output / 'WINDOWS-VERIFICATION.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    notes = f'''# VILLAINTRADE Windows — build {commit[:7]}

Source: `{commit}`. [Actual Windows build and acceptance]({run_url}).

This installer contains the tested frozen backend, desktop interface and current bundled mobile web assets. Its application version is 21.0.0; the exact source/build identifier distinguishes this build. Review the source changes and the included verification report for its implemented scope. It is an evaluation candidate, not a claim of real-provider or physical-device acceptance.

| Check | Verified result |
|---|---|
| Backend parent tests | {windows['backend']['tests']} passed; zero failures/errors/skips |
| Successful unittest subtests | {windows['backend'].get('subtests_passed', 0)}; correlated with actual pytest output |
| Desktop / mobile unit tests | {windows['desktop_tests']['tests']} / {windows['mobile_tests']['tests']} passed |
| Release rejection checks | {release_tests['tests']} passed |
| Frozen backend and official MT5 SDK | Native Windows executable; SDK 5.0.6231 imported |
| Native development / installed UI checks | {native['passed']} / {installed['passed']} passed |
| Install, shortcut launch, reinstall, uninstall and upgrade | Passed with isolated database/key/Research30/session preservation |
| Full desktop and mobile dependency audits | Zero vulnerabilities |
| Publisher signature | {windows['authenticode_status']} |
| Owner HFM terminal, provider credentials and physical PC | Not verified by CI |
| Financial transactions | Zero |

Installer SHA-256: `{windows['installer_sha256']}`. Full asset checksums are in SHA256SUMS.txt. The evidence ZIP contains only explicitly selected test reports, build metadata, captured backend test output and an isolated native preview; no private runtime database or signing key is included.

Close VILLAINTRADE before updating. Keep a protected backup of the existing Windows workspace and its matching master.key, plus the original Research30 journal. Install over the existing app and retain its workspace path. The installer does not include HFM's separate MT5 terminal. After launch, confirm the source/build identifier, then check the intended terminal/account and quote/candle timestamps using read-only diagnostics. Do not enable real-money execution for verification.

The timestamp interpretation must match the actual broker feed. A supported, explicitly selected HFM clock profile is not automatic clock correction; it does not relax future/stale-data checks. The exact stock feed and owner PC still require validation.

For rollback, close the app and retain the current private workspace before installing a prior verified application. Do not mix a database with another encryption key or overwrite newer research history. Preserve both copies when recovering data. The separately released iPhone app remains available from its own release; this Windows build does not claim a new native iPhone compilation.
'''
    (output / 'WINDOWS-RELEASE.md').write_text(notes, encoding='utf-8')
    with zipfile.ZipFile(output / 'VILLAINTRADE-WINDOWS-VERIFICATION.zip', 'x', zipfile.ZIP_DEFLATED) as archive:
        for relative in EVIDENCE_FILES:
            if relative.endswith('.exe'):
                continue
            archive.write(evidence / relative, 'evidence/' + relative)
        archive.write(output / 'WINDOWS-VERIFICATION.json', 'WINDOWS-VERIFICATION.json')
    assets = [output / name for name in (
        gate.INSTALLER, 'VILLAINTRADE-FINAL-SOURCE.zip', 'VILLAINTRADE-WINDOWS-VERIFICATION.zip',
        'WINDOWS-VERIFICATION.json', 'WINDOWS-RELEASE.md',
    )]
    (output / 'SHA256SUMS.txt').write_text(''.join(gate.file_sha(path) + '  ' + path.name + '\n' for path in assets), encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    commit, run_id = ci_identity(dict(os.environ), ROOT)
    result = assemble(ROOT, args.output, commit, run_id)
    print(json.dumps({'release_tag': result['release_tag'], 'source_commit': commit,
                      'installer_sha256': result['windows']['installer_sha256'],
                      'backend_tests': result['windows']['backend'],
                      'native_installed_checks': result['native_installed_checks']}, indent=2))


if __name__ == '__main__':
    main()
