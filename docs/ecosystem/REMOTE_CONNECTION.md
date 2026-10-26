# Connect an iPhone to the authoritative Windows backend

The installed desktop application starts one loopback-only Python service. The phone never starts a collector, brokers or AI models. `127.0.0.1` on an iPhone means that iPhone, not the PC. The desktop stays usable without the phone. Both devices see the same selected backend database; never run a second backend against a copied database and call it synchronized.

Remote access is opt-in and uses **Tailscale private networking + HTTPS + a loopback Caddy proxy + the existing password and confirmed TOTP**. No service credentials are put in the phone. This build contains no remote proxy secret, provider key, Apple credential or real account session. Ordinary native desktop use does not require PowerShell, a browser URL or a manually started Uvicorn process. Optional remote-network setup requires administrator/service configuration.

## Prepare the Windows machine

1. Install and sign in to official Tailscale on the PC and iPhone. Use your actual private tailnet and restrict ACLs to your own authorized devices. Enable MagicDNS and tailnet HTTPS in your account. Do not enable Funnel, router port forwarding or public unauthenticated access.
2. Start VILLAINTRADE through its shortcut. On first launch choose the existing runtime data directory when upgrading. Complete password and TOTP enrollment in the desktop interface. Verify the actual Research30 journal and HFM/MT5 locally. MT5 requires a supported installed and signed-in Windows terminal.
3. Record the backend data directory and port shown in native desktop settings. Install Caddy from its official distribution. Stop/restart the app only through its native Quit control when changing configuration; do not kill unrelated Python processes.
4. From the separately extracted complete source package run the optional helper, replacing both values with your actual paths and hostname:

```powershell
.\scripts\Configure-Remote.ps1 `
  -DataDirectory 'C:\YOUR\ACTUAL\BACKEND-DATA' `
  -TailnetHostname 'YOUR-PC.YOUR-TAILNET.ts.net' `
  -BackendPort 8000
```

The helper requires an existing `villaintrade.sqlite`; it never creates a replacement database. It writes private `remote-access.json` and `Caddyfile.tailnet` in that data directory, generates a random server-only proxy secret and restricts the two files to the current Windows user and SYSTEM. The secret is injected only by Caddy. It must never be pasted into the phone, War Room or a model prompt. Rerunning rotates the secret and requires a proxy/app restart. Native Windows execution of this helper remains an acceptance step.

Restart the desktop app so the managed backend reads its private remote configuration. Validate and run the Caddy commands printed by the helper, then run:

```powershell
tailscale serve --bg --https=443 http://127.0.0.1:8463
```

Use `tailscale serve status` to confirm the actual assigned HTTPS URL, tailnet-only visibility and target port. Keep Caddy running or configure it as a supervised Windows service under the same protected account. Tailscale Serve terminates trusted HTTPS/WSS; Caddy listens only on loopback, strips/replaces its upstream authentication/protocol headers and exposes only `/api/v1/*`. The local backend rejects unknown origins, non-loopback sockets, forwarded requests without the secret and non-HTTPS proxy metadata. It does not export desktop bootstrap, broker/key configuration, live order approval, shutdown or arbitrary filesystem paths through v1.

## Connect the native app

Open Connection in VILLAINTRADE MOBILE and enter the **actual `https://...ts.net` origin** shown by Tailscale Serve, with no `/api` suffix. Sign in with the existing local administrator password and a current authenticator code. Device biometrics protect retrieval of the stored Keychain session; they do not replace server authentication. Session renewal rotates opaque tokens and retains the original absolute lifetime. After expiry, revocation or a lost renewal response, sign in again with password and TOTP. The app never stores your broker password or model key.

The public health endpoint is not evidence of account synchronization. Check the app's authenticated account source/timestamp, stale indicator, Research30 quote health and actual AI connection status. Missing terminal, credentials, provider access or market data is reported as unavailable. No successful source-code test certifies a live broker.

## Offline, sleep and reconnection

If Windows shuts down, sleeps, loses the network, quits VILLAINTRADE or stops the proxy, the phone marks the connection stale/offline. Previously received state is not presented as current. App backgrounding closes/paces refresh and the socket; foregrounding reconnects with backoff and refreshes the authoritative snapshot. A command with an uncertain response retains its idempotency key; do not generate a new key to force repetition. A conflicting control change requires refreshed state and a new deliberate action. Research recovery records gaps after wake/restart, never prices for time while asleep.

Native push registration and foreground local notifications depend on device entitlements/permission. Actual remote APNs delivery is not configured in this release and is not claimed. An inactive/suspended iPhone is not a background trading backend or a guaranteed alert delivery channel. Check health in the app and use a supervised always-on host for critical monitoring.

## Disable remote access

Run the helper with the same actual data path and hostname plus `-Disable`, restart the desktop app, stop the Caddy service and run `tailscale serve reset`. Removing the phone session in Security revokes server access. Uninstalling a client does not delete the authoritative backend or Research30 database.

## Always-on deployment

For continuous HFM/MT5 operation use a separately managed **always-on Windows host/VM** with the supported terminal, supervised backend and the same private HTTPS ingress. The desktop and phone may then be clients of that host; never run both collectors against network-shared SQLite. Linux can host the Python API for supported public/OANDA sources, but the official MT5 Python terminal binding cannot simply be moved to Linux/iOS. Moving authority requires a consistent encrypted backup and controlled one-time cutover; sharing a live SQLite file over a network is unsupported. No infrastructure or remote account was provisioned during this build.

## Working previews and PWA limits

The build includes a real mobile interface served at `/mobile/` by the development backend after `apps/mobile` is built, alongside the complete desktop interface at `/`. Local HTTP previews are for loopback engineering validation, not an iPhone remote deployment. Native iOS distribution uses the included Xcode project and the signing steps in `IOS_NATIVE.md`.

An optional web/PWA shell can be hosted separately over trusted HTTPS using `apps/mobile/dist`, an exact configured HTTPS origin and the same `/api/v1` proxy policy. Browser preview sessions intentionally stay in memory; native Keychain/biometrics/push are unavailable in a web browser. A web shell does not replace the requested native Xcode app. Do not cache authenticated responses, balances, tokens or research records in a service worker.
