#Requires -Version 7.4
# Isolated configuration tests. No live proxy, account, firewall changes or network required.
param([Parameter(Mandatory)][string] $Core)
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'Tunnel.ps1'
$root = [IO.Directory]::CreateTempSubdirectory('gargantua-test-').FullName
$configFile = Join-Path $root 'binConfigs/config.json'
$binding = Join-Path $root 'binding.json'
$pinFile = Join-Path $root 'pin.txt'
$coreCopy = Join-Path $root 'bin/sing_box/sing-box.exe'
$marker = [guid]::NewGuid().ToString('N')
$node = @{
    tag='proxy'; type='anytls'; server='192.0.2.1'; server_port=443; password=$marker
    tls=@{enabled=$true; server_name='example.invalid'}
}
$source = @{outbounds=@($node,@{tag='direct'; type='direct'}); route=@{final='direct'}}

function Save-Fixture {
    $source | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $configFile -Encoding utf8NoBOM
}
function Expect-Rejection([scriptblock] $case, [string] $message) {
    try { $null = & $case }
    catch {
        if ($_.Exception.Message -like $message -and !$_.Exception.Message.Contains($marker)) { return }
        throw 'Unexpected error category or unredacted input.'
    }
    throw "Expected rejection: $message"
}
try {
    $null = New-Item -ItemType Directory -Path (Split-Path $coreCopy),(Split-Path $configFile) -Force
    Copy-Item -LiteralPath $Core -Destination $coreCopy
    Save-Fixture
    # Read the generated config inside the fixture scope. Never print the JSON.
    $config = & { . $script -Root $root -Binding $binding -Bind | Out-Null; $config }
    $record = Get-Content -LiteralPath $binding -Raw
    foreach ($sensitive in $marker,$node.server,$node.tls.server_name) {
        if ($record.Contains($sensitive)) { throw 'Unexpected raw node data in binding.' }
    }
    & $script -Root $root -Binding $binding -Check
    $json = $config | ConvertFrom-Json -AsHashtable
    if ($json.inbounds.Count -ne 1 -or $json.inbounds[0].listen -ne '127.0.0.1' -or
        $json.inbounds[0].listen_port -ne 17896 -or $json.inbounds[0].type -ne 'http' -or
        $json.outbounds.Count -ne 1 -or $json.outbounds[0].type -ne 'anytls' -or
        $json.outbounds[0].tls.insecure -or $json.route.final -ne 'proxy' -or $json.route.rules) {
        throw 'The dedicated configuration inherited unexpected routing or TLS settings.'
    }
    Expect-Rejection { & $script -Root $root -Binding $binding -Bind } 'Binding already exists.'
    foreach ($field in 'server','server_port','server_name') {
        $obj = if ($field -eq 'server_name') { $node.tls } else { $node }
        $previous = $obj[$field]
        $obj[$field] = switch ($field) {
            'server' { '192.0.2.2' }
            'server_port' { 8443 }
            'server_name' { 'other.invalid' }
        }
        Save-Fixture
        Expect-Rejection { & $script -Root $root -Binding $binding -Check } 'Selected endpoint changed.'
        $obj[$field] = $previous
    }
    $node.detour = 'direct'
    Save-Fixture
    Expect-Rejection { & $script -Root $root -Binding $binding -Check } 'Expected one standalone*'
    $node.Remove('detour')
    $node.tls.insecure = $true
    Save-Fixture
    Expect-Rejection { & $script -Root $root -Binding $binding -Check } '*verified public key*'
    $pinnedBinding = Join-Path $root 'pinned.json'
    $marker | Set-Content -LiteralPath $pinFile
    Expect-Rejection { & $script -Root $root -Binding $pinnedBinding -Bind -PublicKeyFile $pinFile } 'Invalid public key digest.'
    [Convert]::ToBase64String([byte[]]::new(32)) | Set-Content -LiteralPath $pinFile
    & $script -Root $root -Binding $pinnedBinding -Bind -PublicKeyFile $pinFile
    & $script -Root $root -Binding $pinnedBinding -Check
    $changed = $record | ConvertFrom-Json -AsHashtable
    $changed.coreHash = 'mismatch'
    $changed | ConvertTo-Json | Set-Content -LiteralPath $binding
    Expect-Rejection { & $script -Root $root -Binding $binding -Check } 'The sing-box binary changed.'
    $record | Set-Content -LiteralPath $binding
    $source.outbounds += @($node)
    Save-Fixture
    Expect-Rejection { & $script -Root $root -Binding $binding -Check } 'Expected one standalone*'
    ('{' + $marker) | Set-Content -LiteralPath $configFile
    Expect-Rejection { & $script -Root $root -Binding $binding -Check } 'Cannot read the generated*'
    'Windows example tests passed.'
} finally {
    $owned = Get-Item -LiteralPath $root
    if ($owned.Parent.FullName -ne [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') -or
        !$owned.Name.StartsWith('gargantua-test-') -or $owned.LinkType) { throw 'Unexpected test directory.' }
    Remove-Item -LiteralPath $owned.FullName -Recurse -Force
}
