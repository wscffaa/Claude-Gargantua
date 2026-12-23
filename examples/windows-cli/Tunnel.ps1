#Requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Root,
    [Parameter(Mandatory)][string] $Binding,
    [Parameter(Mandatory, ParameterSetName='Bind')][switch] $Bind,
    [Parameter(ParameterSetName='Bind')][string] $PublicKeyFile,
    [Parameter(Mandatory, ParameterSetName='Check')][switch] $Check,
    [Parameter(Mandatory, ParameterSetName='Run')][switch] $Run
)
$ErrorActionPreference = 'Stop'

function Read-SelectedNode {
    try {
        $source = [IO.File]::ReadAllText($configPath) | ConvertFrom-Json -AsHashtable
    } catch { throw 'Cannot read the generated sing-box configuration.' }
    $nodes = @($source.outbounds | Where-Object tag -CEQ 'proxy')
    $node = $nodes[0]
    if ($nodes.Count -ne 1 -or $node.type -cne 'anytls' -or $node.detour -or
        $node.tls.enabled -isnot [bool] -or !$node.tls.enabled -or
        $node.server -isnot [string] -or ![ipaddress]::TryParse($node.server, [ref]$null) -or
        $node.server_port -isnot [long] -or $node.server_port -lt 1 -or $node.server_port -gt 65535 -or
        $node.password -isnot [string] -or !$node.password -or
        $node.tls.server_name -isnot [string] -or !$node.tls.server_name) {
        throw 'Expected one standalone AnyTLS proxy with an IP endpoint, TLS and SNI.'
    }
    return $node
}

function Get-EndpointHash($node) {
    $endpoint = '{0}|{1}|{2}' -f $node.server,$node.server_port,$node.tls.server_name
    [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($endpoint)))
}

function New-ListenerConfig($node, $bindingData) {
    if ((Get-EndpointHash $node) -cne $bindingData.endpointHash) { throw 'Selected endpoint changed.' }
    $tls = @{enabled=$true; server_name=$node.tls.server_name}
    if ($bindingData.publicKey) {
        if ($bindingData.publicKey -isnot [string] -or $bindingData.publicKey -cnotmatch '^[A-Za-z0-9+/]{43}=$') {
            throw 'Invalid public key digest.'
        }
        $tls.certificate_public_key_sha256 = @($bindingData.publicKey)
    } elseif ($node.tls.insecure -or $node.tls.certificate_public_key_sha256) {
        throw 'This node requires a separately verified public key digest.'
    }
    # 构造白名单字段，避免继承共享端口的直连、分流、管理接口或日志设置。
    $outbound = @{
        tag='proxy'; type='anytls'; server=$node.server; server_port=$node.server_port
        password=$node.password; tls=$tls
    }
    @{
        inbounds=@(@{type='http'; listen='127.0.0.1'; listen_port=17896})
        outbounds=@($outbound)
        route=@{final='proxy'; auto_detect_interface=$true}
        log=@{disabled=$true}
    } | ConvertTo-Json -Depth 8 -Compress
}

function Get-MainCore {
    $gui = Get-Process -Name v2rayN -ErrorAction SilentlyContinue | Where-Object Path -EQ $guiPath
    if (!$gui) { return }
    Get-Process -Name sing-box -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -eq $binary -and $_.Parent.Id -in $gui.Id
    } | Select-Object -First 1
}

function Start-Listener($json, $main, $stamp) {
    $start = [Diagnostics.ProcessStartInfo]::new($binary, 'run -c stdin --disable-color')
    $start.UseShellExecute = $false
    $start.RedirectStandardInput = $true
    $start.StandardInputEncoding = [Text.UTF8Encoding]::new($false)
    $child = [Diagnostics.Process]::Start($start)
    try {
        # 仅通过标准输入提交配置，不把凭据放进命令行或临时文件。
        $child.StandardInput.Write($json)
        $child.StandardInput.Close()
        while (!$child.WaitForExit(1000)) {
            if ($main.HasExited -or [IO.File]::GetLastWriteTimeUtc($configPath) -ne $stamp) {
                throw 'v2rayN stopped or reloaded. Check the selected endpoint before restarting.'
            }
        }
        throw 'The dedicated listener stopped.'
    } finally {
        if (!$child.HasExited) { $child.Kill(); $child.WaitForExit() }
        $child.Dispose()
    }
}

$Root = (Resolve-Path -LiteralPath $Root).ProviderPath
$Binding = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Binding)
$configPath = Join-Path $Root 'binConfigs/config.json'
$binary = Join-Path $Root 'bin/sing_box/sing-box.exe'
$guiPath = Join-Path $Root 'v2rayN.exe'
if ($Run) {
    $main = Get-MainCore
    if (!$main) { throw 'Start v2rayN with its sing-box core first.' }
}
$stamp = [IO.File]::GetLastWriteTimeUtc($configPath)
$node = Read-SelectedNode
$coreHash = (Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash
if ($Bind) {
    if (Test-Path -LiteralPath $Binding) { throw 'Binding already exists.' }
    $pin = if ($PublicKeyFile) { (Get-Content -LiteralPath $PublicKeyFile -Raw).Trim() }
    if ($PublicKeyFile -and !$pin) { throw 'Invalid public key digest.' }
    $data = @{endpointHash=(Get-EndpointHash $node); coreHash=$coreHash; publicKey=$pin}
} else {
    try { $data = [IO.File]::ReadAllText($Binding) | ConvertFrom-Json -AsHashtable }
    catch { throw 'Cannot read the local binding.' }
    if ($coreHash -cne $data.coreHash) { throw 'The sing-box binary changed.' }
}
$config = New-ListenerConfig $node $data
$config | & $binary check -c stdin --disable-color *> $null
if ($LASTEXITCODE) { throw 'sing-box rejected the dedicated configuration.' }
if ($Bind) {
    # 禁止静默覆盖已有绑定。更换节点必须显式选择新文件。
    $file = [IO.File]::Open($Binding, 'CreateNew', 'Write', 'None')
    try { $file.Write([Text.Encoding]::UTF8.GetBytes(($data | ConvertTo-Json))) }
    finally { $file.Dispose() }
    'Created a local binding.'
} elseif ($Check) {
    'Configuration and binding match. Connectivity was not tested.'
} else {
    if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains 17896) {
        throw 'The dedicated port is already in use.'
    }
    Start-Listener $config $main $stamp
}
