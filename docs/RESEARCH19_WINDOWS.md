# Research30 in the newest integrated Windows release

The supplied V19.1 archive repaired an old installer. Its original helper targeted a legacy project and started a standalone observer. The adapted helper in this package targets the current `final_app.py` / `Start-Final.ps1` application and does **not** install into a legacy project or launch a second collector. The supplied original archive remains unchanged under `backups/research19-inputs/`.

## Preserve the original experiment

The authoritative database timestamps remain:

| Study boundary | Stored UTC | Asia/Jerusalem display |
|---|---|---|
| Original start | `2026-10-20T16:54:23Z` | 20 October 2026, 19:54:23 |
| Original scheduled completion | `2026-11-19T16:54:23Z` | 19 November 2026, 18:54:23 |

The local clock difference changes because Jerusalem daylight saving ends within the experiment. The stored UTC window is never rewritten to compensate for it. The previous reported heartbeat, `2026-10-21T03:53:31Z`, corresponds to 21 October at 06:53:31 in Jerusalem. Unobserved periods remain collection gaps, not synthesized prices or backdated observations.

The default existing journal is:

```text
C:\Users\user\AppData\Local\VILLAINTRADE\Research30\study.sqlite
```

The helper normally resolves the equivalent path through `%LOCALAPPDATA%`. An explicit `-ResearchDb` or `VT_RESEARCH30_DB_PATH` can select the actual existing file. The helper refuses to create a missing study, change a mismatched experiment window, or replace an existing snapshot.

## Validate and back up before continuation

Extract the complete newest application to its own update/release folder using the main release instructions. The Research30 module is already included; this helper does not overwrite application source or copy a second addon over customized files.

Pause/stop the old Research30 observer gracefully first. Use the integrated ownership-release control if the current application is collecting; stop an old CLI observer with Ctrl+C in its original terminal. Do not indiscriminately kill Python processes. The shared OS file lock blocks verification while another collector owns the database.

Run from the newest integrated project folder:

```powershell
.\Install-Research30-Resilient.ps1
```

For a separately staged current release or a non-default existing journal:

```powershell
.\Install-Research30-Resilient.ps1 `
  -ProjectRoot 'C:\VILLAINTRADE\VILLAINTRADE_FINAL_COMPLETE\releases\YOUR_CURRENT_RELEASE' `
  -ResearchDb 'C:\Users\user\AppData\Local\VILLAINTRADE\Research30\study.sqlite'
```

The helper defaults to `.venv-final`. A current staged release may explicitly reference its existing `.venv-final` Python with `VT_PYTHON_PATH` in `.env.final`; the helper honors that reference. It never prefers an unrelated `.venv` or changes the interpreter's packages.

Before any Research30 schema migration, the helper:

1. Confirms the current application and integrated manager files exist.
2. Obtains the same `research30.run.lock` ownership guard used by collectors.
3. Opens the existing SQLite file in read-only/query-only mode.
4. Checks integrity, the original schema, `READ_ONLY` metadata and the exact UTC study boundaries.
5. Creates a SQLite backup in a new private `upgrade_backups\integrated_research19_*` folder beside the study.
6. Checks backup integrity and compares the complete schema, every table's row count and a deterministic content fingerprint against the source snapshot.
7. Compiles the already included code and runs the relevant offline tests with isolated default application/research paths and no configured cloud model. The tests cannot accidentally resume the real study merely because the owner has saved credentials or an enabled collector.

The backup contains the original study, custom tables and records. `verification.json` records hashes/counts and the original clock, not raw observations or secrets. No source file, study date or historical observation is overwritten. Migration/continuation belongs to the integrated manager, which performs its own preservation and ownership checks.

`-SkipTests` explicitly skips the regression run and prints a warning; it is not treated as a passed validation. A failure leaves the original study intact and keeps any verified snapshot. Resolve the exact issue before resuming. A mismatched experiment or unreadable journal is never automatically reset.

## Run one application-owned collector

Launch the current `Start-Final.ps1`, authenticate and open its Research30 controls. Use the integrated start/pause/resume and health views. The app owns collection; `Run-Research30-Resilient.cmd` only opens a running dashboard whose public health response declares `research30_integrated: true`, or explains how to start the newest application. An older VILLAINTRADE backend on the same port is not accepted. The launcher defaults to port 8000 and honors a valid `VT_PORT` environment value. It does not invoke a standalone `research30_resilient.cli run` process.

Do not run the old CLI observer alongside the integrated one. A live heartbeat is distinct from recent valid quotes: check the collector state, last attempted/completed scan, last valid quote, provider failures, checkpoint and recorded gaps. No component can collect while Windows is asleep or the network is unavailable; recovery means resuming bounded collection and recording the missing interval after wake/restart.

Research classifications are hypotheses, not order permissions. A token can receive a bullish research thesis while its security, social authenticity, executable route or statistical edge remains unverified. Actual six-agent model opinions are distinct from deterministic feature lenses. Paper-trading outputs remain explicitly simulated, and real-money order submission stays disabled unless separately authorized through the existing gateway controls.

## What was tested

`tests/test_final_research19_installer.py` executes the Python preservation verifier embedded in the PowerShell helper against real temporary SQLite files. Five tests passed locally:

- complete schema/row/content backup and original-clock preservation;
- refusal of a different experiment without rewriting it;
- refusal to create a missing study or overwrite an existing backup;
- refusal while an existing collector holds ownership;
- refusal of a corrupt/unrelated database without replacing it.

These are Linux/Python/SQLite engineering checks. Native PowerShell ACLs, Windows file locking, the user's actual existing database, Windows sleep/wake behavior and live provider access require separate target-system verification. The user's real journal was not uploaded and was not opened in this development workspace.
