# CI-only acceptance of the actual NSIS artifact. Never target a user's install.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$InstallerPath,
    [string]$PreviousInstallerPath='',
    [string]$ReportPath='docs/WINDOWS_INSTALLER_ACCEPTANCE.json'
)
$ErrorActionPreference='Stop'
if ($env:OS -ne 'Windows_NT') { throw 'NSIS acceptance requires an actual Windows runner.' }
if ($env:GITHUB_ACTIONS -ne 'true' -or !$env:RUNNER_TEMP) { throw 'This destructive packaging test is restricted to a disposable GitHub Actions runner. It must not run against a user installation.' }
Add-Type -Path (Join-Path $PSScriptRoot 'WindowsShellLink.cs')
$vtRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$vtInstaller=(Resolve-Path -LiteralPath $InstallerPath).Path
$vtPreviousInstaller=if ($PreviousInstallerPath) { (Resolve-Path -LiteralPath $PreviousInstallerPath).Path } else { $null }
$vtReportPath=if ([IO.Path]::IsPathRooted($ReportPath)) { $ReportPath } else { Join-Path $vtRoot $ReportPath }
$vtRegistryRoots=@('HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall','HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall','HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall')
function Test-VtSameFile([string]$Left,[string]$Right) {
    # Windows shell links/process APIs may return an 8.3 alias or a different
    # Unicode/case spelling. Compare the actual volume/file identity, never
    # loosen this to a filename or hash-of-another-copy comparison.
    if (!$Left -or !$Right -or !(Test-Path -LiteralPath $Left -PathType Leaf) -or !(Test-Path -LiteralPath $Right -PathType Leaf)) { return $false }
    $vtIdentity=& python -c 'import os,sys;print(1 if os.path.samefile(sys.argv[1],sys.argv[2]) else 0)' $Left $Right
    if ($LASTEXITCODE -ne 0) { throw 'Windows executable file-identity verification could not complete.' }
    return ([string]$vtIdentity -eq '1')
}
function Get-VtRegisteredInstallations {
    $vtFound=@()
    foreach ($vtRegistry in $vtRegistryRoots) {
        if (Test-Path $vtRegistry) {
            foreach ($vtEntry in Get-ChildItem $vtRegistry) {
                $vtValue=Get-ItemProperty $vtEntry.PSPath
                if ($vtValue.DisplayName -like 'VILLAINTRADE*') { $vtFound+=@($vtValue) }
            }
        }
    }
    return $vtFound
}
if (@(Get-VtRegisteredInstallations).Count) { throw 'A pre-existing VILLAINTRADE installation is registered. Refusing to modify or uninstall it.' }
$vtTemporary=Join-Path $env:RUNNER_TEMP ('vt-installer-'+[Guid]::NewGuid().ToString('N'))
$vtInstall=Join-Path $vtTemporary 'Program Files 日本語 café With Spaces'
$vtWorkspace=Join-Path $vtTemporary 'acceptance-workspace 日本語 café'
New-Item -ItemType Directory -Path $vtTemporary -Force | Out-Null
$vtEnvironmentNames=@('VT_INSTALLED_EXECUTABLE','VT_NATIVE_E2E_WORKSPACE','VT_NATIVE_E2E_REPORT')
$vtBeforeEnvironment=@{}
foreach ($vtName in $vtEnvironmentNames) { $vtBeforeEnvironment[$vtName]=[Environment]::GetEnvironmentVariable($vtName,'Process') }
$vtReport=[ordered]@{
    type='Actual Windows NSIS installation, installed native app, same-version reinstall and uninstall acceptance'
    passed=$false; isolated_runner=$true; preexisting_installations_found=0
    install_directory=$vtInstall; actual_installer=$vtInstaller
    financial_transactions=0; real_broker_authentication=$false; private_model_credentials_used=$false
    checks=@(); failed_installer_rollback_injected=$false;version_upgrade=@{performed=$false}
    limitations=@('No actual broker account or order was used.','Native notification delivery and Windows login autostart are separate acceptance checks.','Failure-injected installer rollback and signed automatic update acceptance are not claimed.')
}
$vtInstalledExe=$null;$vtUninstaller=$null
function Invoke-VtSilentInstaller {
    param([string]$Path=$vtInstaller)
    # NSIS /D= must be the final argument and deliberately has no surrounding
    # quotes; NSIS consumes the remainder, including spaces, as its directory.
    $vtProcess=Start-Process -FilePath $Path -ArgumentList @('/S','/currentuser',"/D=$vtInstall") -PassThru
    $null=$vtProcess.Handle
    if (!$vtProcess.WaitForExit(180000)) { $vtProcess.Kill(); throw 'Silent NSIS installation timed out.' }
    if ($vtProcess.ExitCode -ne 0) { throw "Silent NSIS installation failed (exit $($vtProcess.ExitCode))." }
}
function Invoke-VtSilentUninstaller {
    if (!$vtUninstaller -or !(Test-Path -LiteralPath $vtUninstaller)) { return }
    # _?= avoids NSIS's temporary-copy launcher so WaitForExit follows the
    # actual uninstaller. Polling below also verifies the payload disappeared.
    $vtProcess=Start-Process -FilePath $vtUninstaller -ArgumentList @('/S','/currentuser',"_?=$vtInstall") -PassThru
    $null=$vtProcess.Handle
    if (!$vtProcess.WaitForExit(120000)) { $vtProcess.Kill(); throw 'Silent NSIS uninstall timed out.' }
    if ($vtProcess.ExitCode -ne 0) { throw "Silent NSIS uninstall failed (exit $($vtProcess.ExitCode))." }
    for ($vtAttempt=0;$vtAttempt -lt 100;$vtAttempt++) {
        if (!(Test-Path -LiteralPath $vtInstalledExe)) { return }
        Start-Sleep -Milliseconds 200
    }
    throw 'Uninstaller returned but the installed application executable remains.'
}
try {
    Invoke-VtSilentInstaller
    $vtExecutables=@(Get-ChildItem -LiteralPath $vtInstall -File -Filter '*.exe' | Where-Object { $_.Name -notlike '*Uninstall*' })
    if ($vtExecutables.Count -ne 1) { throw 'Installed native application executable is missing or ambiguous.' }
    $vtInstalledExe=$vtExecutables[0].FullName
    $vtUninstallers=@(Get-ChildItem -LiteralPath $vtInstall -File -Filter '*Uninstall*.exe')
    if ($vtUninstallers.Count -ne 1) { throw 'Installed NSIS uninstaller is missing or ambiguous.' }
    $vtUninstaller=$vtUninstallers[0].FullName
    if (!(Test-Path (Join-Path $vtInstall 'resources/backend/villaintrade-backend.exe'))) { throw 'Installed frozen Windows backend is missing.' }
    if (!(Test-Path (Join-Path $vtInstall 'resources/app.asar'))) { throw 'Installed application archive is missing.' }
    if (@(Get-VtRegisteredInstallations).Count -ne 1) { throw 'The isolated per-user installation was not registered exactly once.' }
    $vtReport.checks+=@('Silent per-user installer succeeds in an isolated path containing spaces and non-ASCII characters','Installed Electron archive, native executable, bundled frozen Windows backend and uninstaller exist')
    $vtShell=New-Object -ComObject WScript.Shell
    # NSIS obtains shell folders through Windows Shell APIs. Include their
    # current/common and redirected equivalents; do not assume .NET returns
    # the same folder spelling used by the installer on every runner.
    $vtLinkRoots=@(
        @{name='DesktopDirectory';path=[Environment]::GetFolderPath('DesktopDirectory')},
        @{name='Programs';path=[Environment]::GetFolderPath('Programs')},
        @{name='CommonDesktopDirectory';path=[Environment]::GetFolderPath('CommonDesktopDirectory')},
        @{name='CommonPrograms';path=[Environment]::GetFolderPath('CommonPrograms')}
    )
    foreach ($vtSpecial in @('Desktop','Programs','AllUsersDesktop','AllUsersPrograms')) {
        try { $vtLinkRoots+=@(@{name=('Shell.'+$vtSpecial);path=[string]$vtShell.SpecialFolders.Item($vtSpecial)}) } catch { }
    }
    $vtShortcutFound=$false;$vtShortcutPath=$null
    $vtSeenRoots=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $vtShortcutDiagnostics=[ordered]@{expected_target=$vtInstalledExe;shell_roots=@();candidates=@()}
    foreach ($vtLinkRoot in $vtLinkRoots) {
        $vtPath=[string]$vtLinkRoot.path
        $vtExists=$vtPath -and (Test-Path -LiteralPath $vtPath -PathType Container)
        $vtShortcutDiagnostics.shell_roots+=@(@{name=$vtLinkRoot.name;path=$vtPath;exists=[bool]$vtExists})
        if (!$vtExists -or !$vtSeenRoots.Add($vtPath)) { continue }
        try { $vtLinks=@(Get-ChildItem -LiteralPath $vtPath -Filter '*VILLAINTRADE*.lnk' -File -Recurse) }
        catch { $vtShortcutDiagnostics.shell_roots[-1].scan_error=$_.Exception.GetType().Name;continue }
        foreach ($vtLink in $vtLinks) {
            $vtAnsiTarget=[string]$vtShell.CreateShortcut($vtLink.FullName).TargetPath
            $vtWideLink=[Villaintrade.Acceptance.WindowsShellLink]::Read($vtLink.FullName)
            $vtTarget=$vtWideLink.Target
            $vtTargetExists=$vtTarget -and (Test-Path -LiteralPath $vtTarget -PathType Leaf)
            $vtSame=Test-VtSameFile $vtTarget $vtInstalledExe
            $vtShortcutDiagnostics.candidates+=@(@{link=$vtLink.FullName;target=$vtTarget;legacy_wscript_target=$vtAnsiTarget;unicode_reader='IShellLinkW/IPersistFile';target_exists=[bool]$vtTargetExists;same_installed_file=$vtSame;literal_path_match=($vtTarget -eq $vtInstalledExe)})
            if ($vtSame) { $vtShortcutFound=$true;$vtShortcutPath=$vtLink.FullName }
        }
    }
    # Only installer-owned link locations and temporary CI paths are recorded.
    # No workspace contents, credentials, account IDs or environment dump.
    $vtReport.shortcut_diagnostics=$vtShortcutDiagnostics
    if (!$vtShortcutFound) {
        Write-Host ($vtShortcutDiagnostics | ConvertTo-Json -Depth 5 -Compress)
        if (!$vtShortcutDiagnostics.candidates.Count) { throw 'The installer created no discoverable VILLAINTRADE shortcut in the Windows desktop or Start menu shell folders; see shortcut_diagnostics.' }
        throw 'Installer shortcut candidates do not resolve to the actual installed executable file identity; see shortcut_diagnostics.'
    }
    $vtReport.checks+=@('A normal desktop or Start menu shortcut targets the actual installed application')
    # Launch a copy of the actual installer-created shortcut with only a private
    # test profile appended. The original user's shortcuts are never edited.
    $vtProfile=Join-Path $vtWorkspace 'native'
    $vtData=Join-Path $vtWorkspace 'backend'
    New-Item -ItemType Directory -Path $vtProfile -Force | Out-Null
    $vtListener=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,0)
    $vtListener.Start();$vtShortcutPort=$vtListener.LocalEndpoint.Port;$vtListener.Stop()
    @{dataDir=$vtData;port=$vtShortcutPort;closeToTray=$false;notifications=$false;launchAtLogin=$false} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $vtProfile 'desktop-settings.json') -Encoding utf8NoBOM
    $vtTestShortcut=Join-Path $vtTemporary 'Installed shortcut 日本語.lnk'
    Copy-Item -LiteralPath $vtShortcutPath -Destination $vtTestShortcut
    $vtShortcutArguments='--user-data-dir="'+$vtProfile+'"'
    $vtShortcutWorkingDirectory=[Environment]::GetFolderPath('MyDocuments')
    if (!$vtShortcutWorkingDirectory) { $vtShortcutWorkingDirectory=$vtTemporary }
    [Villaintrade.Acceptance.WindowsShellLink]::ConfigureCopy($vtTestShortcut,$vtShortcutArguments,$vtShortcutWorkingDirectory)
    $vtCopiedLink=[Villaintrade.Acceptance.WindowsShellLink]::Read($vtTestShortcut)
    if (!(Test-VtSameFile $vtCopiedLink.Target $vtInstalledExe) -or $vtCopiedLink.Arguments -ne $vtShortcutArguments -or $vtCopiedLink.WorkingDirectory -ne $vtShortcutWorkingDirectory) { throw 'The Unicode test-copy shortcut did not preserve its installed target and explicit isolated profile/working directory.' }
    $vtReport.shortcut_unicode_api_verified=$true
    $vtShortcutStart=[DateTime]::UtcNow
    Start-Process -FilePath $vtTestShortcut | Out-Null
    $vtShortcutHealthy=$false
    for ($vtAttempt=0;$vtAttempt -lt 120;$vtAttempt++) {
        try {
            $vtHealth=Invoke-RestMethod -Uri "http://127.0.0.1:$vtShortcutPort/api/final/health" -TimeoutSec 2
            $vtReport.shortcut_health=@{app=$vtHealth.app;version=$vtHealth.version;frozen=$vtHealth.frozen;build_identity=$vtHealth.build_identity;live_execution_enabled=$vtHealth.live_execution_enabled}
            if ($vtHealth.app -eq 'VILLAINTRADE' -and $vtHealth.frozen -eq $true -and $vtHealth.build_identity.build_id) { $vtShortcutHealthy=$true;break }
        } catch { $vtReport.shortcut_last_transport_error=$_.Exception.GetType().Name }
        Start-Sleep -Milliseconds 500
    }
    if (!$vtShortcutHealthy) {
        Write-Host (@{health=$vtReport.shortcut_health;transport_error=$vtReport.shortcut_last_transport_error} | ConvertTo-Json -Depth 4 -Compress)
        throw 'The installed shortcut did not start its verified frozen backend from a normal user working directory.'
    }
    $vtReport.shortcut_start_to_backend_ms=[Math]::Round(([DateTime]::UtcNow-$vtShortcutStart).TotalMilliseconds)
    $vtShortcutProcess=@(Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($vtInstalledExe)) -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and (Test-VtSameFile $_.Path $vtInstalledExe) })
    if ($vtShortcutProcess.Count -ne 1 -or !$vtShortcutProcess[0].CloseMainWindow()) { throw 'The installed shortcut did not create exactly one normal application window.' }
    if (!$vtShortcutProcess[0].WaitForExit(30000)) { throw 'The installed shortcut application did not close gracefully.' }
    for ($vtAttempt=0;$vtAttempt -lt 50;$vtAttempt++) {
        $vtRemaining=@(Get-Process -Name 'villaintrade-backend' -ErrorAction SilentlyContinue | Where-Object { Test-VtSameFile $_.Path (Join-Path $vtInstall 'resources/backend/villaintrade-backend.exe') })
        if (!$vtRemaining.Count) { break }
        Start-Sleep -Milliseconds 200
    }
    if ($vtRemaining.Count) { throw 'An installed backend process survived normal shortcut application shutdown.' }
    $vtReport.checks+=@('Actual installer shortcut starts its window and verified bundled backend from a normal user working directory with a Unicode private workspace','Closing the shortcut-launched window leaves no orphaned installed backend process')
    $vtSignature=Get-AuthenticodeSignature -FilePath $vtInstaller
    $vtReport.authenticode_status=[string]$vtSignature.Status
    $vtReport.publisher_signed=($vtSignature.Status -eq 'Valid')
    $env:VT_INSTALLED_EXECUTABLE=$vtInstalledExe
    $env:VT_NATIVE_E2E_WORKSPACE=$vtWorkspace
    $env:VT_NATIVE_E2E_REPORT=Join-Path $vtRoot 'docs/WINDOWS_INSTALLED_E2E.json'
    Push-Location (Join-Path $vtRoot 'apps/desktop')
    try {
        & node test/electron-smoke.cjs
        if ($LASTEXITCODE -ne 0) { throw 'The actual installed native application or its bundled backend acceptance failed.' }
    } finally { Pop-Location }
    $vtNativeReport=Get-Content -Raw -LiteralPath $env:VT_NATIVE_E2E_REPORT | ConvertFrom-Json
    if (!$vtNativeReport.packaged -or !$vtNativeReport.native_windows_verified -or !$vtNativeReport.user_data_isolated -or @($vtNativeReport.page_errors).Count) { throw 'Installed-app report does not establish native Windows, packaged identity and isolation.' }
    $vtReport.installed_native_checks_passed=$vtNativeReport.passed
    $vtReport.checks+=@('Actual installed app and bundled frozen backend pass native password/2FA, planets, nine workspaces, real journal, private settings and graceful quit checks','Explicit temporary Electron profile verified; default Windows user data was not used')
    $vtFiles=@{}
    foreach ($vtName in @('villaintrade.sqlite','master.key')) {
        $vtPath=Join-Path $vtWorkspace ('backend/'+$vtName)
        $vtHash=(Get-FileHash -Algorithm SHA256 -LiteralPath $vtPath).Hash.ToLower()
        if ($vtHash -ne $vtNativeReport.backend_files_sha256.$vtName) { throw "Backend fixture changed after native quit: $vtName" }
        $vtFiles[$vtPath]=$vtHash
    }
    $vtMarker=Join-Path $vtWorkspace 'backend/installer-preservation-fixture.txt'
    Set-Content -LiteralPath $vtMarker -Value 'Disposable engineering marker. No live account or real study.' -Encoding UTF8
    $vtFiles[$vtMarker]=(Get-FileHash -Algorithm SHA256 -LiteralPath $vtMarker).Hash.ToLower()
    $vtSettings=Join-Path $vtWorkspace 'native/desktop-settings.json'
    $vtFiles[$vtSettings]=(Get-FileHash -Algorithm SHA256 -LiteralPath $vtSettings).Hash.ToLower()
    Invoke-VtSilentInstaller
    foreach ($vtPath in $vtFiles.Keys) {
        if (!(Test-Path -LiteralPath $vtPath) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $vtPath).Hash.ToLower() -ne $vtFiles[$vtPath]) { throw 'Reinstall modified isolated account/history/key/settings data.' }
    }
    $vtReport.checks+=@('Same-version silent reinstall preserves exact database, authenticator vault key, persisted history, settings and fixture marker')
    Invoke-VtSilentUninstaller
    if (@(Get-VtRegisteredInstallations).Count) { throw 'Uninstall left its VILLAINTRADE registration behind.' }
    foreach ($vtPath in $vtFiles.Keys) {
        if (!(Test-Path -LiteralPath $vtPath) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $vtPath).Hash.ToLower() -ne $vtFiles[$vtPath]) { throw 'Uninstall removed or modified isolated account/history/key/settings data.' }
    }
    $vtReport.checks+=@('Silent uninstall removes the installed executable and registration','Uninstall preserves exact fixture database/history, protected key, native settings and marker')
    $vtReport.data_preservation_verified=$true
    $vtReport.preserved_database_sha256=$vtNativeReport.backend_files_sha256.'villaintrade.sqlite'
    $vtReport.journal_fixture_sha256=$vtNativeReport.journal_fixture_sha256
    if ($vtPreviousInstaller) {
        $vtPreviousHash=(Get-FileHash -Algorithm SHA256 -LiteralPath $vtPreviousInstaller).Hash.ToLower()
        if ($vtPreviousHash -ne '42c6761c22a525b5f1f8834fa495fca55e40b2d175989fa1839c317c69037092') { throw 'Prior installer does not match the verified immutable20.0.0 release.' }
        $vtUpgradeWorkspace=Join-Path $vtTemporary 'upgrade-workspace 日本語 café'
        $vtFixtureScript=Join-Path $PSScriptRoot 'upgrade_fixture.py'
        & python $vtFixtureScript research --workspace $vtUpgradeWorkspace | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Disposable Research30 upgrade fixture creation failed.' }
        Invoke-VtSilentInstaller -Path $vtPreviousInstaller
        if (!(Test-Path -LiteralPath $vtInstalledExe) -or !(Test-Path -LiteralPath $vtUninstaller)) { throw 'Prior native application installation is incomplete.' }
        $vtOldReport=Join-Path $vtRoot 'docs/WINDOWS_UPGRADE_OLD.json'
        $vtNewReport=Join-Path $vtRoot 'docs/WINDOWS_UPGRADE_NEW.json'
        Push-Location (Join-Path $vtRoot 'apps/desktop')
        try {
            & node test/upgrade-smoke.cjs --phase prepare --exe $vtInstalledExe --workspace $vtUpgradeWorkspace --expected-version '20.0.0' --report $vtOldReport
            if ($LASTEXITCODE -ne 0) { throw 'The actual previous installed app could not prepare its authenticated isolated workspace.' }
        } finally { Pop-Location }
        $vtOldIdentity=Get-Content -Raw -LiteralPath $vtOldReport | ConvertFrom-Json
        if (!$vtOldIdentity.passed -or $vtOldIdentity.source_commit -ne '3bb38979b3213430f6accdc2f721f0bcdf250974') { throw 'The previous app source identity differs from the verified20.0.0 release.' }
        $vtUpgradeSnapshot=& python $vtFixtureScript snapshot --workspace $vtUpgradeWorkspace
        if ($LASTEXITCODE -ne 0) { throw 'Could not snapshot the stopped previous application workspace.' }
        Invoke-VtSilentInstaller
        $vtBeforeLaunch=& python $vtFixtureScript before-launch --workspace $vtUpgradeWorkspace
        if ($LASTEXITCODE -ne 0) { throw 'Version upgrade changed original database, key, research, protected session or settings before application launch.' }
        Push-Location (Join-Path $vtRoot 'apps/desktop')
        try {
            & node test/upgrade-smoke.cjs --phase verify --exe $vtInstalledExe --workspace $vtUpgradeWorkspace --expected-version '21.0.0' --report $vtNewReport
            if ($LASTEXITCODE -ne 0) { throw 'The upgraded installed app did not restore its original authenticated workspace and journal.' }
        } finally { Pop-Location }
        $vtNewIdentity=Get-Content -Raw -LiteralPath $vtNewReport | ConvertFrom-Json
        $vtRecovered=& python $vtFixtureScript recovered --workspace $vtUpgradeWorkspace
        if ($LASTEXITCODE -ne 0) { throw 'The upgraded app lost or rewrote original journal/research/settings/encrypted fixture state.' }
        $vtReport.version_upgrade=[ordered]@{performed=$true;previous_installer_sha256=$vtPreviousHash;from_version='20.0.0';to_version='21.0.0';old_application=$vtOldIdentity;new_application=$vtNewIdentity;before_launch=($vtBeforeLaunch | ConvertFrom-Json);recovered=($vtRecovered | ConvertFrom-Json);private_fixture_data_uploaded=$false}
        $vtReport.checks+=@('Actual immutable20.0.0 installer and packaged app create an isolated authenticated DPAPI/journal workspace','Actual21.0.0 installer upgrades20.0.0 without changing database, key, Research30, DPAPI credential or preferences before launch','Upgraded native app restores original remembered authentication and journal; encrypted fixture, Research30 dates/observations and original rows remain intact')
        Invoke-VtSilentUninstaller
        if (@(Get-VtRegisteredInstallations).Count) { throw 'Upgrade acceptance teardown left a registered application.' }
        & python $vtFixtureScript recovered --workspace $vtUpgradeWorkspace | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Upgrade teardown removed preserved workspace data.' }
    }
    $vtReport.windows_installer_verified=$true
    $vtReport.passed=$true
} catch {
    $vtReport.error=$_.Exception.Message
    throw
} finally {
    foreach ($vtName in $vtEnvironmentNames) { [Environment]::SetEnvironmentVariable($vtName,$vtBeforeEnvironment[$vtName],'Process') }
    # Restrict cleanup to executables inside this generated temporary install.
    if (!$vtReport.passed -and $vtInstalledExe) {
        Get-Process -Name @([IO.Path]::GetFileNameWithoutExtension($vtInstalledExe),'villaintrade-backend') -ErrorAction SilentlyContinue | Where-Object { $_.Path -and ((Test-VtSameFile $_.Path $vtInstalledExe) -or (Test-VtSameFile $_.Path (Join-Path $vtInstall 'resources/backend/villaintrade-backend.exe'))) } | Stop-Process -Force -ErrorAction SilentlyContinue
        try { Invoke-VtSilentUninstaller } catch { $vtReport.cleanup_error=$_.Exception.Message }
    }
    New-Item -ItemType Directory -Path (Split-Path -Parent $vtReportPath) -Force | Out-Null
    $vtReport | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $vtReportPath -Encoding UTF8
    for ($vtAttempt=0;$vtAttempt -lt 20;$vtAttempt++) {
        try { Remove-Item -LiteralPath $vtTemporary -Recurse -Force; break } catch { Start-Sleep -Milliseconds 200 }
    }
}
