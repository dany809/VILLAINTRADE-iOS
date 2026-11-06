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
# This release's added behavior must be exercised in BOTH the source window and
# the installed executable. Keep the historical release verifier reusable; an
# older successful native report cannot satisfy this newer delivery contract.
UI_CHECKS = {'stock_clock_review': ('Stock future-time diagnostics show the active UTC basis and skew; contextual review opens the real clock dialog without an '
                        'automatic policy write',
                        'An unconfirmed clock change is rejected without changing the policy or issuing replacement market requests',
                        'Confirmed stock clock changes reload quote and candles while the old requests are pending; late old-policy responses cannot '
                        'overwrite the fresh chart or price',
                        'Reopening clock settings reads the explicitly saved market profile and preserves the separate UTC history interpretation'),
 'agent_motion': ('Real V11 canvas stops steady repaint work when the user pauses animation',
                  'Selecting a specialist repaints the paused worlds correctly and then returns to idle',
                  'OS reduced motion takes effect while the actual canvas is running, retaining specialist selection'),
 'presentation_reuse': ('Unchanged icon labels avoid repeated text-tree walks; replaced and changed labels still receive one real SVG icon',),
 'workspace_refresh': ('Identical workspace refresh preserves focused controls, six-agent cards and unchanged visible execution-history rows',
                       'Changed account equity and timestamps update immediately without rebuilding unrelated history or proposals',
                       'Unchanged table refresh preserves reading position and selected text',
                       'Broker execution history pagination keeps all 1000 fixture records reachable, retains the selected page across polls and '
                       'clamps shortened results',
                       'Changed records and stale-account status render correctly; externally cleared sections rebuild despite identical payloads',
                       'A pending proposal action stays disabled across polling; one explicit fixture request updates the changed proposal',
                       'Unchanged council messages retain their DOM while new journal messages still appear',
                       'Retained council decisions still expire to STALE on the independent clock without losing focused explanations',
                       'Research refresh preserves comparison selection and focus while heartbeat and changed thesis evidence stay current',
                       'Research pagination bounds 1000 theses to 50 visible cards while preserving cross-page comparison and current-page focus'),
 'chart_workstation': ('Compact chart navigation retains all 21 timeframes, keyboard selection and the single native MT5 launcher',
                       'Black chart canvas and focus shortcut preserve provider candles and the selected viewport',
                       'Crosshair OHLC and source-price markers preserve tiny token values and high-price fractional changes',
                       'Visible candles retain a readable price scale despite distant overlays; manual zoom and original price data remain intact',
                       'Saved automatic and manual price modes survive reload; horizontal pan and logarithmic scale preserve the intended viewport',
                       'Chart positions require the current broker account, symbol and source; simulated positions and cross-account quote updates '
                       'remain excluded',
                       'Quote-only updates preserve studies, RSI reference levels and candles; mismatched or stale observations cannot appear live',
                       'Study chips edit and remove real studies; shared cache avoids hover work and invalidates on provider corrections',
                       'Chart-only long and short plans validate geometry, support edit/undo/save and never imply orders or net profit',
                       'Private reset cancels pending price overlays and rejects late quote updates'),
 'independent_market_delivery': ('Fresh quote appears before delayed history; no candles are invented while the history request is held',
                                 'Provider candles render before a delayed quote, with an explicit pending quote state',
                                 'A slow last-observation fallback does not block the chart and remains explicitly historical and non-executable',
                                 'History failure preserves a separately successful quote and shows no stale candle trace',
                                 'A genuine tiny positive quote retains significant digits instead of being displayed as zero',
                                 'Late independent quote and candle replies cannot overwrite a newer instrument selection',
                                 'Account disconnect invalidates both pending delivery paths before an old response can restore private prices',
                                 'A delayed stock catalog cannot populate or be mislabeled as the newly selected Forex instrument list',
                                 'Selecting a Market Watch instrument retains the same-account catalog for the next selection',
                                 'Account changes clear Market Watch and a delayed previous-account catalog cannot restore it'),
 'signals_workspace': ('Signals opens a real ninth workspace with Scout status and measured coverage while preserving six original council worlds',
                       'Scout start, pause and scan controls call authenticated backend operations and suppress duplicate pending scans',
                       'Scanner settings preserve unsaved input during polls and submit bounded market, timeframe and coverage configuration',
                       'Only complete seven-agent model-approved records render as signals; missing and duplicate votes are visibly withheld',
                       'Expandable signal evidence shows all seven recorded rationales safely and unchanged polling preserves focus and expanded '
                       'cards',
                       'Published signals expire on the independent UI clock without requiring a new provider response',
                       'Signal history pagination and authenticated filters search stored records without inventing or discarding history',
                       'Signal feed outages retain explicitly cached records with expiry warnings and recover on a successful refresh',
                       'View on chart loads the exact signal instrument and timeframe and shows read-only levels before a delayed quote completes',
                       'A delayed earlier signal selection cannot replace a newer chart inspection or its exact timeframe',
                       'Signals polling pauses when its workspace is hidden without stopping the authoritative backend scanner',
                       'Account boundaries clear cached signal records and chart overlays before a new account can be inspected'),
 'signals_chart': ('Spectating an approved seven-agent signal adds read-only levels while preserving provider candles, studies and zoom',
                   'Signal overlay rejects mismatched instruments, malformed geometry and incomplete or fabricated approval sets',
                   'Signal inspection requires live research with execution disabled and refuses to relabel simulated historical records',
                   'Approved levels cannot become editable saved drawings; real user drawing drag and layout save remain functional',
                   'Signal expiry changes the independent historical warning and line styling without recomputing candles or studies',
                   'Removing a signal preserves user objects; context changes and private reset reject late signal overlays'),
 'signals_diagnostics': ('Scanner diagnostics group repeated failures with readable reasons while preserving exact expandable records and safely '
                         'rendered text',),
 'strategy_workspace': ('Strategy Lab carries the exact instrument into council review and retains unsaved rules across navigation without '
                        'activating trading',
                        'Guided strategy edits reach the shared backend and historical tests retain exact context with separate held-out results and '
                        'live broker cost requirements',
                        'Strategy chart and signal handoffs retain the same subject without issuing monitoring, live-authorization or order '
                        'requests'),
 'live_controls': ('The live product removes simulated controls and balances while preserving explicit historical research and read-only navigation',
                   'Unverified broker economics visibly block live authorization without inventing costs or rendering provider markup',
                   'A matching fresh readiness response remains read-only and requires explicit acknowledgment of one bounded live order attempt',
                   'A server-side live-start rejection remains visible, clears consent and never reports an authorized session',
                   'Explicit live Start sends the exact instrument once and displays only the server-confirmed bounded session',
                   'Stop remains available during pending Start, never liquidates positions and ignores a late authorization response',
                   'Live authorization expires on the UI clock with no automatic restart or replayed consent',
                   'Instrument and account boundaries discard stale readiness, revoke local consent and prevent delayed responses from enabling '
                   'Start')}
UI_SOURCE_FILES = {'apps/desktop/test/agent-motion-fixture.cjs',
 'apps/desktop/test/chart-workstation-fixture.cjs',
 'apps/desktop/test/cinematic-fixture.cjs',
 'apps/desktop/test/electron-smoke.cjs',
 'apps/desktop/test/icon-reuse-fixture.cjs',
 'apps/desktop/test/live-controls-fixture.cjs',
 'apps/desktop/test/market-clock-fixture.cjs',
 'apps/desktop/test/market-loading-fixture.cjs',
 'apps/desktop/test/signal-chart-fixture.cjs',
 'apps/desktop/test/signals-fixture.cjs',
 'apps/desktop/test/strategy-workspace-fixture.cjs',
 'apps/desktop/test/workspace-performance-fixture.cjs',
 'apps/mobile/src/signal-diagnostics.ts',
 'apps/mobile/src/signals.css',
 'apps/mobile/src/signals.ts',
 'apps/mobile/tests/browser-signal-diagnostics.py',
 'apps/mobile/tests/signal-diagnostics.test.ts',
 'apps/mobile/tests/signals.test.ts',
 'docs/CHART_WORKSTATION.md',
 'docs/LIVE_WORKSPACE_RELEASE.md',
 'docs/WINDOWS_CHART_RELEASE.md',
 'public/assets/cinematic.css',
 'public/assets/cinematic.js',
 'public/assets/council-decisions.js',
 'public/assets/final.js',
 'public/assets/signals.css',
 'public/assets/signals.js',
 'public/assets/strategy-workspace.css',
 'public/assets/strategy-workspace.js',
 'public/assets/v11-worlds.js',
 'public/assets/vt-pro-chart.js',
 'public/assets/vt-terminal.css',
 'public/assets/workflow.js',
 'tests/e2e_ecosystem.py',
 'tests/e2e_product.py',
 'tests/test_connected_workspace.py',
 'tests/test_live_gateway.py',
 'tests/test_live_product.py',
 'tests/test_live_risk.py',
 'vtcore/live.py',
 'vtcore/live_risk.py',
 'vtcore/paper.py',
 'vtcore/signal_risk.py',
 'vtcore/signals.py'}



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


def verify_ui_scope(native: dict, installed: dict) -> dict:
    """Additional release-specific acceptance after the full native gate."""
    required = tuple(check for group in UI_CHECKS.values() for check in group)
    gate.require(len(required) == len(set(required)), 'Repeated UI acceptance requirement')
    result = {}
    for name, report in (('development', native), ('installed', installed)):
        checks = report.get('checks')
        gate.require(isinstance(checks, list) and all(isinstance(check, str) for check in checks)
                     and len(checks) == len(set(checks)), 'Invalid or repeated ' + name + ' UI acceptance checks')
        gate.require(type(report.get('passed')) is int and report['passed'] == len(checks)
                     and report.get('page_errors') == [] and report.get('failed', False) is False
                     and not report.get('failure'), 'Failed or inconsistent ' + name + ' UI acceptance')
        missing = [check for check in required if check not in checks]
        gate.require(not missing, 'Missing ' + name + ' release UI acceptance: ' + '; '.join(missing))
        result[name] = {group: len(values) for group, values in UI_CHECKS.items()}
    return result


def verify_ui_source(archive: Path) -> None:
    """Ensure the clean source includes the same UI and fixture inputs."""
    with zipfile.ZipFile(archive) as source:
        files = json.loads(source.read('VILLAINTRADE/FILES_SHA256.json'))['files']
        gate.require(UI_SOURCE_FILES <= files.keys(), 'Release UI source or regression fixtures were omitted')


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
    windows = gate.verify_windows_payload(evidence, commit, checkout, minimum=1655,
                                         final_commit=commit, backend_summary=summary)
    release_tests = gate.verify_junit(evidence / 'windows-release-gates.xml', minimum=374)
    installed = gate.read_json(gate.unique(evidence, 'WINDOWS_INSTALLED_E2E.json'))
    native = gate.read_json(gate.unique(evidence, 'DESKTOP_NATIVE_E2E.json'))
    ui_scope = verify_ui_scope(native, installed)
    source_path = output / 'VILLAINTRADE-FINAL-SOURCE.zip'
    exporter.export(checkout, source_path, ref=commit)
    source = gate.verify_source(source_path, checkout)
    gate.require(source['source_commit'] == commit, 'Source export differs from native build')
    verify_ui_source(source_path)
    installer = output / gate.INSTALLER
    shutil.copy2(gate.unique(evidence, gate.INSTALLER), installer)
    gate.require(gate.file_sha(installer) == windows['installer_sha256'], 'Installer changed after verification')
    run_url = f'https://github.com/{REPOSITORY}/actions/runs/{run_id}'
    report = {
        'verified': True, 'scope': 'Windows CI evaluation candidate',
        'release_tag': 'windows-21.2.0-' + commit[:7],
        'repository': REPOSITORY, 'source_commit': commit,
        'workflow_run_id': run_id, 'workflow_run': run_url,
        'windows': windows, 'source': source, 'release_gate_tests': release_tests,
        'native_development_checks': native['passed'], 'native_installed_checks': installed['passed'],
        'release_ui_acceptance': ui_scope,
        'market_and_provider_fixture_evidence_only': True,
        'backend_summary_origin': 'Actual pytest stdout captured in this same Windows job; cross-checked against JUnit',
        'external_provider_authentication_verified': False, 'physical_windows_hfm_verified': False,
        'ios_native_rebuilt': False, 'financial_transactions': 0,
        'limitations': [
            'Native acceptance uses isolated fixtures, not the owner\'s Windows installation or HFM terminal.',
            'Official MT5 SDK import was verified inside the frozen executable; real terminal/account/feed acceptance remains pending.',
            'No live provider credentials or real-money transactions were used.',
            'The matching iPhone build requires its separate macOS workflow and owner signing; this Windows job does not compile or sign iOS.',
        ],
    }
    (output / 'WINDOWS-VERIFICATION.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    notes = f'''# VILLAINTRADE Windows — build {commit[:7]}

Source: `{commit}`. [Actual Windows build and acceptance]({run_url}).

This installer contains the tested frozen backend, desktop interface and current bundled mobile web assets. Its application version is 21.2.0; the exact source/build identifier distinguishes this build. Review the source changes and the included verification report for its implemented scope. It is an evaluation candidate, not a claim of real-provider or physical-device acceptance.

This connected workspace shares the exact chart instrument, timeframe and source with Council, Strategy Lab and Signals. Strategy edits remain drafts until explicitly saved; historical tests retain their subject and separate held-out results. Research30 dates and observations, saved credentials, broker settings and archived simulation records remain intact. Active paper controls, simulated account figures and paper notifications have been retired; archived records are not relabeled as broker results.

Live research uses verified account exposure, instrument specifications and broker preflight estimates. A published signal requires the Scout and all six council roles to approve the same evidence, followed by deterministic freshness, strategy and account-risk checks. Shared evidence does not become seven independent sources. Signals carry `execution_authorized=false`; chart inspection cannot authorize an order. Missing economics, dissent or a provider outage withhold eligibility rather than inventing approvals or prices.

Only the desktop offers live Start. It requires fresh password/2FA authentication, a current server-bound readiness revision and explicit consent for one selected instrument/timeframe. A grant expires no later than five minutes after that authentication and permits at most one order attempt. Every attempt revalidates seven approvals, account, exposure, prices and costs. Stop invalidates queued Start requests and prevents new submissions; it does not liquidate positions or undo an already-submitted broker request. Restart, logout, expiration or changed account/settings cannot silently resume execution. The phone can observe and Stop an existing session; it cannot Start or submit an order.

**Current execution availability:** the MT5 and OANDA adapters do not establish verified account-specific commission, financing and total costs. Their live Start remains blocked. MT5 Market/Exchange execution modes also cannot satisfy the supported price-deviation bound; only Request/Instant modes are eligible for that separate check. No owner broker, AI-provider or physical-device acceptance is claimed. All financial paths in these tests use isolated fixtures and no real transaction was sent.

Signals preserve grouped, instrument-specific diagnostics, readable reasons and exact expandable records. View on chart opens the exact instrument/timeframe with read-only levels. Its automatic/manual price range remains useful even with distant overlays; horizontal pan, logarithmic scales and saved viewport preferences are tested. Positions require the current account, instrument and provider; simulated or cross-account overlays remain excluded.

The desktop retains the coherent dark blue background, black chart and original six-agent identities. Pausing agent motion or enabling the operating system's reduced-motion preference stops continuous canvas repainting while preserving specialist selection.

Stock timestamp errors expose the selected broker clock interpretation and a contextual review control. Saving a confirmed interpretation immediately reloads the market; responses from the previous interpretation cannot replace the newer result. Quotes and historical candles now appear independently as their requests finish. An unavailable quote cannot hide valid history; missing history cannot erase a valid quote. A cached last observation is explicitly historical and non-executable. Changing the instrument or disconnecting the account invalidates pending responses.

The chart workstation has a black plotting surface, a Focus control and F10 shortcut, crosshair OHLC values, adaptive price precision, editable study chips and chart-only long/short risk-reward plans. Plans validate price geometry and retain edit/undo/save support; they are not sized orders or net-profit estimates. Quote-only updates preserve candle traces and study calculations. Seven common timeframe buttons and the More menu retain all 21 timeframes, with keyboard selection. The native MT5 launcher has one location in Tools. [Chart controls and limits](https://github.com/{REPOSITORY}/blob/{commit}/docs/CHART_WORKSTATION.md).

Dashboard polling now preserves unchanged controls, rows, agent cards and council messages, retaining keyboard focus, reading position and selection. Changed account values and research evidence still update; council verdicts still expire to STALE. Broker execution history and research theses use 50-record pages, retaining access to every loaded record and comparisons across thesis pages. Repeated icon decoration reuses unchanged labels. These changes reduce unnecessary rendering; provider and network delays remain visible.

| Check | Verified result |
|---|---|
| Backend parent tests | {windows['backend']['tests']} passed; zero failures/errors/skips |
| Successful unittest subtests | {windows['backend'].get('subtests_passed', 0)}; correlated with actual pytest output |
| Desktop / mobile unit tests | {windows['desktop_tests']['tests']} / {windows['mobile_tests']['tests']} passed |
| Release rejection checks | {release_tests['tests']} passed |
| Frozen backend and official MT5 SDK | Native Windows executable; SDK 5.0.6231 imported |
| Native development / installed UI checks | {native['passed']} / {installed['passed']} passed |
| Stock clock review, chart workstation, independent market delivery and agent motion | Required feature assertions passed in both native windows; controlled fixtures |
| Workspace refresh, pagination, focus and icon reuse | Required feature assertions passed in both native windows; controlled fixtures |
| Signals workspace, all-seven display validation, expiry and chart inspection | Required feature assertions passed in both native windows; controlled fixtures, not real AI approvals |
| Scoped scanner diagnostics and grouped readable records | Required assertions passed in both native windows; controlled missing-data and rejected-candidate fixtures |
| Connected Strategy Lab, live readiness, bounded Start, urgent Stop and expiry | Required assertions passed in both native windows; isolated fixtures, no real order |
| Install, shortcut launch, reinstall, uninstall and upgrade | Passed with isolated database/key/Research30/session preservation |
| Full desktop and mobile dependency audits | Zero vulnerabilities |
| Publisher signature | {windows['authenticode_status']} |
| Owner HFM terminal, provider credentials and physical PC | Not verified by CI |
| Financial transactions | Zero |

Installer SHA-256: `{windows['installer_sha256']}`. Full asset checksums are in SHA256SUMS.txt. The evidence ZIP contains only explicitly selected test reports, build metadata, captured backend test output and an isolated native preview; no private runtime database or signing key is included.

Close VILLAINTRADE before updating. Keep a protected backup of the existing Windows workspace and its matching master.key, plus the original Research30 journal. Install over the existing app and retain its workspace path. The installer does not include HFM's separate MT5 terminal. After launch, confirm the source/build identifier, then check the intended terminal/account and quote/candle timestamps using read-only diagnostics. Keep live Start unused during this read-only verification. An unavailable readiness check must remain a blocker; do not replace missing economics with guesses.

The timestamp interpretation must match the actual broker feed. A supported, explicitly selected HFM clock profile is not automatic clock correction; it does not relax future/stale-data checks. The exact stock feed and owner PC still require validation.

For rollback, close the app and retain the current private workspace before installing a prior verified application. Do not mix a database with another encryption key or overwrite newer research history. Preserve both copies when recovering data. Use an iPhone release with this same source commit and version; its independent macOS verification report establishes simulator/device compilation. This Windows report alone does not establish iPhone compilation, signing or physical-device acceptance.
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
