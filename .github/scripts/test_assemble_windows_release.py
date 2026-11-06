"""Direct Windows delivery rejection tests; all files and CI identities are fixtures."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import zipfile

import pytest

spec = importlib.util.spec_from_file_location('assemble_windows_release', Path(__file__).with_name('assemble_windows_release.py'))
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def test_captured_output_keeps_actual_parent_and_subtest_counts(tmp_path):
    log = tmp_path / 'pytest-output.txt'
    log.write_text('progress\n935 passed, 2 warnings, 6 subtests passed in 21.12s (0:00:21)\n')
    assert release.captured_backend_summary(log) == {'tests': 935, 'subtests_passed': 6}
    log.write_text('935 passed in 1.20s\n')
    assert release.captured_backend_summary(log) == {'tests': 935, 'subtests_passed': 0}


@pytest.mark.parametrize('text', [
    '', 'no test summary', '934 passed, 1 failed in 2.00s',
    '935 passed, 1 skipped in 2.00s', '935 passed, 1 error in 2.00s',
    '935 passed in 2.00s\n935 passed in 2.00s',
    '935 passed, 1 warning, 2 warnings in 2.00s',
])
def test_missing_failed_skipped_or_ambiguous_stdout_is_rejected(tmp_path, text):
    log = tmp_path / 'pytest-output.txt'; log.write_text(text)
    with pytest.raises(ValueError):
        release.captured_backend_summary(log)


def test_captured_counts_cannot_disguise_junit_mismatch_or_failure(tmp_path):
    xml = tmp_path / 'result.xml'
    xml.write_text('<testsuites><testsuite name="pytest" tests="3" failures="0" errors="0" skipped="0">'
                   '<testcase name="parent"/></testsuite></testsuites>')
    assert release.gate.verify_junit(xml, minimum=1, backend_summary={'tests': 1, 'subtests_passed': 2})['subtests_passed'] == 2
    with pytest.raises(ValueError):
        release.gate.verify_junit(xml, minimum=1, backend_summary={'tests': 1, 'subtests_passed': 1})
    xml.write_text(xml.read_text().replace('<testcase name="parent"/>', '<testcase name="parent"><failure/></testcase>'))
    with pytest.raises(ValueError):
        release.gate.verify_junit(xml, minimum=1, backend_summary={'tests': 1, 'subtests_passed': 2})


def evidence_tree(root):
    for relative in release.EVIDENCE_FILES:
        path = root / relative; path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('ISOLATED ENGINEERING FIXTURE: ' + relative)


def test_evidence_staging_copies_only_explicit_reports_never_private_runtime(tmp_path):
    checkout = tmp_path / 'checkout'; checkout.mkdir(); evidence_tree(checkout)
    private = checkout / 'data-final/master.key'; private.parent.mkdir(); private.write_text('NOT_A_REAL_KEY')
    unknown = checkout / 'docs/unrequested-sensitive-report.json'; unknown.write_text('NOT_A_REAL_SECRET')
    staged = tmp_path / 'evidence'; release.stage_evidence(checkout, staged)
    actual = {path.relative_to(staged).as_posix() for path in staged.rglob('*') if path.is_file()}
    assert actual == set(release.EVIDENCE_FILES)
    for relative in actual:
        assert (staged / relative).read_bytes() == (checkout / relative).read_bytes()


def test_missing_required_native_evidence_prevents_final_deliverables(tmp_path):
    checkout = tmp_path / 'checkout'; checkout.mkdir(); evidence_tree(checkout)
    (checkout / 'docs/WINDOWS_INSTALLER_ACCEPTANCE.json').unlink()
    output = checkout / 'release/new'
    with pytest.raises(ValueError, match='Missing or unsafe required Windows evidence'):
        release.assemble(checkout, output, 'a' * 40, 123)
    assert not (output / 'VILLAINTRADE-FINAL-Setup.exe').exists()
    assert not (output / 'WINDOWS-VERIFICATION.json').exists()
    assert not (output / 'SHA256SUMS.txt').exists()


def test_existing_or_external_release_destination_is_never_replaced(tmp_path):
    checkout = tmp_path / 'checkout'; checkout.mkdir()
    existing = checkout / 'release'; existing.mkdir(); keep = existing / 'owner.txt'; keep.write_text('preserve')
    for output in (existing, tmp_path / 'outside'):
        with pytest.raises(ValueError):
            release.assemble(checkout, output, 'a' * 40, 123)
    assert keep.read_text() == 'preserve'


def fixture_ci(tmp_path):
    subprocess.run(['git', 'init', str(tmp_path)], check=True, capture_output=True)
    (tmp_path / 'fixture.txt').write_text('ENGINEERING FIXTURE')
    subprocess.run(['git', '-C', str(tmp_path), 'add', '.'], check=True, capture_output=True)
    subprocess.run(['git', '-C', str(tmp_path), '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                    'commit', '-m', 'fixture'], check=True, capture_output=True)
    head = subprocess.check_output(['git', '-C', str(tmp_path), 'rev-parse', 'HEAD']).decode().strip()
    return {'GITHUB_ACTIONS': 'true', 'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REPOSITORY': release.REPOSITORY,
            'RUNNER_OS': 'Windows', 'GITHUB_SHA': head, 'GITHUB_RUN_ID': '123'}


def test_ci_identity_requires_actual_selected_checkout(tmp_path):
    environment = fixture_ci(tmp_path)
    assert release.ci_identity(environment, tmp_path) == (environment['GITHUB_SHA'], 123)
    environment['GITHUB_SHA'] = 'a' * 40
    with pytest.raises(ValueError, match='Checkout differs'):
        release.ci_identity(environment, tmp_path)


@pytest.mark.parametrize('field,value', [
    ('GITHUB_ACTIONS', 'false'), ('GITHUB_EVENT_NAME', 'pull_request'),
    ('GITHUB_REPOSITORY', 'other/fork'), ('RUNNER_OS', 'Linux'),
    ('GITHUB_SHA', 'not-a-commit'), ('GITHUB_RUN_ID', '0'),
])
def test_non_manual_non_windows_foreign_or_invalid_ci_is_rejected(tmp_path, field, value):
    environment = fixture_ci(tmp_path); environment[field] = value
    with pytest.raises(ValueError):
        release.ci_identity(environment, tmp_path)


def ui_evidence():
    checks = [check for group in release.UI_CHECKS.values() for check in group]
    return {'checks': checks, 'passed': len(checks), 'page_errors': []}


def test_release_ui_scope_requires_both_native_modes_and_records_each_feature_group():
    report = release.verify_ui_scope(ui_evidence(), ui_evidence())
    expected = {name: len(checks) for name, checks in release.UI_CHECKS.items()}
    assert report == {'development': expected, 'installed': expected}


@pytest.mark.parametrize('installed', [False, True])
@pytest.mark.parametrize('missing', [check for group in release.UI_CHECKS.values() for check in group])
def test_an_older_or_partially_tested_ui_cannot_be_published(installed, missing):
    native, package = ui_evidence(), ui_evidence()
    report = package if installed else native
    report['checks'].remove(missing)
    report['passed'] = len(report['checks'])
    with pytest.raises(ValueError, match='Missing .* release UI acceptance'):
        release.verify_ui_scope(native, package)


@pytest.mark.parametrize('field,value', [
    ('failed', True), ('failure', 'Native renderer error'), ('page_errors', ['Uncaught exception']),
    ('passed', 0), ('passed', True),
])
def test_failed_or_inconsistent_new_native_evidence_cannot_pass_ui_gate(field, value):
    failed = ui_evidence(); failed[field] = value
    with pytest.raises(ValueError, match='Failed or inconsistent'):
        release.verify_ui_scope(ui_evidence(), failed)


def test_repeated_native_check_does_not_count_as_new_feature_acceptance():
    repeated = ui_evidence(); repeated['checks'].append(repeated['checks'][0]); repeated['passed'] += 1
    with pytest.raises(ValueError, match='Invalid or repeated'):
        release.verify_ui_scope(repeated, ui_evidence())


def ui_source_archive(path, omitted=None):
    files = {name: 'a' * 64 for name in release.UI_SOURCE_FILES if name != omitted}
    # Only the additive scope gate is isolated here. The assembler first calls
    # the existing full source verifier, which checks every hash against Git.
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('VILLAINTRADE/FILES_SHA256.json', json.dumps({'files': files}))


def test_clean_export_retains_the_new_chart_and_market_fixture_sources(tmp_path):
    source = tmp_path / 'source.zip'; ui_source_archive(source)
    release.verify_ui_source(source)
    assert all(release.exporter.include_path(name) for name in release.UI_SOURCE_FILES)


@pytest.mark.parametrize('omitted', sorted(release.UI_SOURCE_FILES))
def test_release_source_cannot_omit_ui_or_installed_regression_input(tmp_path, omitted):
    source = tmp_path / 'source.zip'; ui_source_archive(source, omitted)
    with pytest.raises(ValueError, match='source or regression fixtures were omitted'):
        release.verify_ui_source(source)


@pytest.mark.parametrize('name', [
    'data-final/master.key', 'data-final/villaintrade.sqlite', 'data-final/research30.db',
    'private/master.key', 'private/.env', 'private/remembered-session.json',
    'private/credentials.json', 'private/profile.mobileprovision', 'private/apple.p12',
    'apps/desktop/dist/old-installer.exe', 'reference-video.mp4',
])
def test_release_export_policy_rejects_private_runtime_signing_and_generated_files(name):
    assert not release.exporter.include_path(name)
