# Windows CLI example (experimental)

This standalone example applies the [CLI egress policy](../../skills/claude-ip-shield/references/architecture-and-layers.md) to a native Windows installation of Claude Code. The supported Skill remains macOS-only. Nothing in the plugin installs or runs these files.

- A foreground sing-box process exposes an HTTP proxy on `127.0.0.1:17896`. It has exactly one AnyTLS outbound. A change to the selected server, port, TLS name or core binary requires review.
- Windows Filtering Platform (WFP) blocks other outbound destinations, ports and protocols for the specified `claude.exe` paths. Rules persist after the listener exits. An offline upstream can leave the port listening while requests fail.

## Scope and prerequisites

Use a trusted Windows machine, PowerShell 7.4+, a reviewed v2rayN installation with a sing-box core, and a native `claude.exe`. The example expects an IP-based AnyTLS server with TLS and SNI in the generated `binConfigs/config.json`. It reads the selected outbound, including its password, locally. The generated config goes to sing-box via stdin. Keep the source configuration, binding and any key digest private and outside the checkout.

WFP matches executable paths across users. This example covers one installation with up to four paths. Browsers, MCP processes, WSL, other executables and system DNS are outside that boundary. Local TCP integrations on other ports may stop working. The guard trusts the owner of port 17896. Another local process occupying that port could receive proxy traffic. Always check ownership before starting Claude.

## Build and test

Run from this directory in PowerShell. Build with a trusted x64 MinGW-w64 toolchain. The fixture test uses `sing-box check` with synthetic data under a temporary directory. It does not install filters, contact the test server or change Claude settings.

```powershell
$root = Read-Host 'Full path to the v2rayN directory'
$core = Join-Path $root 'bin/sing_box/sing-box.exe'
.\Test-Tunnel.ps1 -Core $core
gcc -std=c11 -O2 -Wall -Wextra -municode guard.c -lfwpuclnt -o guard.exe
```

## Configure the dedicated listener

1. Start v2rayN, select the intended node and verify the generated endpoint and core independently. Use a standard user shell. The first binding records what is currently on disk. It does not authenticate that choice.
2. Choose a new binding file under a private directory. For a self-signed server or a source with pinning, add `-PublicKeyFile` to the **bind** command with the path to a trusted file containing one Base64 SHA-256 SPKI digest. The example never copies `insecure: true` into the listener. Supplying a pin selects sing-box public key verification.

```powershell
$binding = Join-Path $env:LOCALAPPDATA 'claude-cli-binding.json'
.\Tunnel.ps1 -Root $root -Binding $binding -Bind
.\Tunnel.ps1 -Root $root -Binding $binding -Check
.\Tunnel.ps1 -Root $root -Binding $binding -Run
```

`-Check` validates the binding and generated configuration offline. `-Run` stays in the foreground and checks for a core exit or config rewrite once per second. Restart it after a reload. A deliberate endpoint or binary change requires a fresh binding. Stop with Ctrl+C and verify the listener closed, especially after a forced terminal exit.

## Protect Claude Code

Exit Claude first. Back up `~/.claude/settings.json` and merge only the six `env` entries from the [existing template](../../skills/claude-ip-shield/templates/claude-settings.env.json). Preserve unrelated settings. Check any project or managed overrides.

Review the source and use an elevated PowerShell window **only** for the WFP operations. For npm, inspect the shim returned by `Get-Command claude` to find the native executable. Include the resolved path, any installation aliases and the native package executable you actually use. Never target a shared runtime. Check the list before installing.

```powershell
$paths = @((Resolve-Path -LiteralPath (Read-Host 'Full path to claude.exe')).ProviderPath)
# Append additional full paths to $paths here if needed.
.\guard.exe install @paths
if ($LASTEXITCODE) { throw 'Filter installation failed' }
.\guard.exe check @paths
if ($LASTEXITCODE) { throw 'Filter verification failed' }
```

Recheck with the same ordered list after updates. Verify that the current launch path is still covered. A changed installation path requires a review and reinstall with Claude stopped. The filter set has a single machine-wide namespace. Coordinate with other users before making changes.

## Verify and roll back

In a second shell, confirm the only listener is on IPv4 loopback and belongs to the expected dedicated sing-box process. The following optional network probe sends no account credentials. A healthy unauthenticated request normally returns HTTP 401.

```powershell
Get-NetTCPConnection -State Listen -LocalPort 17896 | Select-Object LocalAddress, OwningProcess
curl.exe -q --silent --noproxy '' --proxy http://127.0.0.1:17896 --max-time 8 -o NUL -w '%{http_code}' https://api.anthropic.com/v1/models
```

With Claude closed, stop the dedicated listener and repeat the probe. Expect a connection failure. Restart the listener and repeat the healthy check. This probe tests the proxy path. A separate `guard.exe check` verifies installed WFP conditions. Neither measures a browser's network traffic.

To undo changes, exit Claude, stop the listener and restore the six previous settings. In the elevated shell run `.\guard.exe remove` to delete this example's filters, including entries for paths that no longer exist. Check that it exits with code 0. Delete the local binding if no longer needed. No startup task or system proxy is installed.
