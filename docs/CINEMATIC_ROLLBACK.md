# Cinematic release: backup, upgrade and rollback

The engineering checkpoints below preserve source. They do not contain the owner's private database, encryption key, account settings or Research30 observations. The physical Windows installation and its current source directory were not accessible in this session. A source rollback cannot establish which executable is installed or restore a missing private key.

## Preserve the existing Windows workspace before an upgrade

1. Keep the installer that currently works on the PC. Record the application's displayed version/build identifier and retain its corresponding local source if available. The supplied `VTBuild-79ee89734418` directory name is not a verified Git revision.
2. Pause collection/paper automation, then use **Quit** in the app/tray. Ensure its managed backend has exited before copying private files. Do not delete a lock or run another backend to force access.
3. Make a private local copy of the **entire** `C:\Users\user\AppData\Roaming\VILLAINTRADE\backend-data` directory, including hidden files. Preserve the database and its corresponding encryption key together. Include any SQLite `-wal`/`-shm` sidecars still present; never copy only the database from an active process.
4. If Research30 uses a separately configured original journal directory, back up that complete directory too. Preserve its original study and checkpoints; do not initialize another study. Also retain the surrounding VILLAINTRADE settings directory if it contains user preferences outside `backend-data`. OS-protected credentials are tied to the Windows account; a file copy does not make them portable to another account or machine.
5. Verify the copied file set, byte sizes and SHA-256 hashes against the stopped originals. Store any manifest beside the private backup, not in source control or a release ZIP. If files are still changing, the app has not fully stopped: do not use that copy as a verified backup.
6. Keep this backup outside the source checkout and installer directories, under the same account's protected storage or encrypted offline storage. Do not upload databases, keys, passwords, tokens or their backups for diagnostics.

The app's verified snapshot mechanism remains available, but it does not replace confirming that a recoverable copy contains all separately configured research data and the matching encryption key.

## Upgrade and application rollback

Install only the Windows artifact whose exact commit and native acceptance results are listed in [CINEMATIC_RELEASE_VERIFICATION.md](CINEMATIC_RELEASE_VERIFICATION.md). Install under the same Windows account without uninstalling/resetting setup. Keep the existing workspace and private remote configuration. Source ZIP contents must never be extracted over `backend-data`.

After an upgrade, verify login, the saved account configuration, original Research30 dates and history, and a read-only market request before resuming paper collection. These checks require the actual PC; source-level tests are not substitutes. Keep real-money execution disabled.

To roll back application code, fully Quit the new application and retain a second private copy of its current data. Use the retained known-working installer under the same Windows account. Keep the current database/key in place unless the older application explicitly reports an incompatible schema. Do not overwrite newer observations with an older database merely to make the app start.

If a schema or key mismatch is reported, stop. Preserve both the pre-upgrade and current private copies intact. Recovery must select a consistent database/key pair and account for observations since the backup; never reset the workspace, swap just a key, merge SQLite files manually or silently discard new history. The cinematic source comparison preserves the existing schema/migration modules, but it cannot certify compatibility with unseen local changes on the owner's PC.

## Engineering source checkpoints

Created before integration in `/workspace/cinematic-backups-20261102`:

| Source checkpoint | SHA-256 |
|---|---|
| `repository-before.bundle` | `0095aa9a2a23d306bc40b91eb664246256d6f1e6dcf938c990568c60acd8141e` |
| `verified-main-c0d00fc.tar.gz` | `e90684da2763165274552df524e8cfac71aed55c4210810434cf20514ee19c5f` |

The original uploaded `VILLAINTRADE-CODEX-AVAILABLE-SOURCE-AND-VIDEO.zip` remains untouched, SHA-256 `25c313d15bff5d6ac0542ee32c354eabe056ec00bda20095e23c954f49fbf693`. Its separately preserved extracted candidate is `/workspace/cinematic-input-20261102/VILLAINTRADE-CODEX-HANDOFF`. These are engineering locations, not promised downloadable attachments. The uploaded archive contains the reference video and must never be reused as the final source deliverable.

The Git bundle passes `git bundle verify` and contains complete history. The intended verified anchor is explicitly `c0d00fce47a59f9880f14549d037c3a6a9896673`, whose tree matches release-source `99b0338e0fcfe3725ac1032554d5da69de5619a1`: `c40dc22ec2ff57976f643a974655b4ee02e9debc`. The bundle's local `main` is older. Do not rely on its default branch when restoring.

Restore into a **new empty engineering directory**, never the active checkout or a private runtime directory. After verifying the bundle's SHA-256, use:

```sh
git clone /path/to/repository-before.bundle VILLAINTRADE-source-rollback
git -C VILLAINTRADE-source-rollback switch --detach c0d00fce47a59f9880f14549d037c3a6a9896673
git -C VILLAINTRADE-source-rollback rev-parse HEAD HEAD^{tree}
```

Expected outputs are the anchor and tree IDs above. This restoration was exercised in a separate engineering clone; the explicit anchor and tree matched and `git status --short` was empty. That verifies source recoverability, not restoration of the owner's unavailable runtime data. The source tarball is an alternative copy of the same anchor; verify its SHA-256 and extract into a separate empty folder. Neither route installs an application or restores private runtime state.

The verified anchor predates the reconstructed Intelligent Council and terminal additions. Retain that supplied candidate and the integrated release commit when diagnosing regressions; rolling back to the anchor alone does not preserve every later feature. [CINEMATIC_BASELINE_VERIFICATION.md](CINEMATIC_BASELINE_VERIFICATION.md) records the reconciliation and provenance limits.

## Release export boundary

Export only reviewed source from the release commit using `scripts/package_final_source.py` and its release checks. Exclude the reference video, frame collections, credentials, signing material, private settings, runtime databases and all sensitive backups. Keep new source/archive checksums with the public release evidence; do not publish private runtime backup manifests.
