param([string]$Package, [ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedExtension)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:ProgramData 'AAH-Curator'
$work = Join-Path $root 'protected/DEV-03'
$status = Join-Path $root 'status'

function Get-Digest([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Write-New([string]$Path, [byte[]]$Bytes) {
    $file = [IO.FileStream]::new($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $file.Write($Bytes, 0, $Bytes.Length); $file.Flush() } finally { $file.Dispose() }
}

try {
    $scheduler = New-Object -ComObject 'Schedule.Service'
    $scheduler.Connect()
    $task = $scheduler.GetFolder('\').GetTask('AAH Curator DEV-03 Auto Unlock Probe')
    $account = "$env:COMPUTERNAME\AAHCurator"
    $curatorSid = [Security.Principal.NTAccount]::new($account).Translate([Security.Principal.SecurityIdentifier]).Value
    $principal = $task.Definition.Principal
    if ($task.State -ne 3 -or $principal.RunLevel -ne 0 -or $principal.LogonType -ne 1 -or
        $principal.UserId -notin @($account, 'AAHCurator', $curatorSid) -or
        $task.Definition.Settings.MultipleInstances -ne 2 -or $task.Definition.Settings.ExecutionTimeLimit -ne 'PT3M' -or
        (Get-Process -Name 'qemu-system-x86_64' -ErrorAction SilentlyContinue)) { throw 'Existing curator task is occupied or changed.' }

    $raw = [IO.File]::ReadAllBytes((Join-Path $Package 'extension.json'))
    if ((Get-Digest $raw) -cne $ExpectedExtension) { throw 'DEV-03 extension digest mismatch.' }
    $extension = [Text.Encoding]::UTF8.GetString($raw) | ConvertFrom-Json
    $installed = Get-Content -Raw -LiteralPath (Join-Path $status 'unattended-v1-install.json') | ConvertFrom-Json
    if ($extension.schema_version -cne '1.0' -or $extension.slot_id -cne 'source-2-DEV-03' -or $extension.model_calls -ne 0 -or
        $extension.base_install_sha256 -cne $installed.manifest_sha256 -or $installed.status -cne 'UNATTENDED_CURATOR_INSTALLED') {
        throw 'This extension does not bind the verified broker.'
    }
    $assets = @{}
    foreach ($name in @('unattended-v1-broker-dev03.ps1', 'unattended-v1-profiles-dev03.json', 'dev03-unattended-judge-v1.ps1')) {
        $bytes = [IO.File]::ReadAllBytes((Join-Path $Package $name))
        if ((Get-Digest $bytes) -cne $extension.assets.$name -or (Test-Path -LiteralPath (Join-Path $work $name))) {
            throw 'Extension asset digest or destination mismatch.'
        }
        if ($name -eq 'dev03-unattended-judge-v1.ps1') {
            $template = [Text.Encoding]::ASCII.GetString($bytes)
            if ([regex]::Matches($template, '__SID__').Count -ne 1) { throw 'Unexpected worker identity binding.' }
            $template = $template.Replace('__SID__', $curatorSid)
            $null = [ScriptBlock]::Create($template)
            $bytes = [Text.Encoding]::ASCII.GetBytes($template)
        }
        $assets[$name] = $bytes
    }
    $profiles = [Text.Encoding]::UTF8.GetString($assets['unattended-v1-profiles-dev03.json']) | ConvertFrom-Json
    $profile = $profiles.'source-2-DEV-03'
    $proofRaw = [IO.File]::ReadAllBytes((Join-Path $status 'dev03-frozen-judge-proof-v2.json'))
    $proof = [Text.Encoding]::UTF8.GetString($proofRaw) | ConvertFrom-Json
    if ((Get-Digest $proofRaw) -cne $extension.host_public_proof_sha256 -or $proof.status -cne 'VERIFIED' -or
        $proof.detail.verdict.mode -cne 'PUBLIC_PROOF' -or $proof.detail.verdict.status -cne 'PASS' -or
        $profile.task_id -cne 'DEV-03' -or $profile.appliance -cne 'dev03' -or
        $profile.manifest_sha256 -cne $proof.detail.verdict.manifest_sha256 -or $profile.proof_job_sha256 -cne $proof.detail.job_sha256 -or
        (Get-Digest ([IO.File]::ReadAllBytes((Join-Path $work 'frozen-judge-v2.iso')))) -cne $profile.seed_sha256) {
        throw 'DEV-03 evaluator differs from its verified public proof.'
    }

    $active = Join-Path $work 'auto-unlock-probe.ps1'
    $backup = Join-Path $work 'auto-unlock-probe.pre-unattended-dev03-v1.ps1'
    $pending = Join-Path $work 'auto-unlock-probe.unattended-dev03-v1.ps1'
    $receipt = Join-Path $status 'unattended-v1-dev03-extension.json'
    $sealed = Join-Path $work 'vm-state/unattended-v1/source-2-DEV-03'
    foreach ($path in @($backup, $pending, $receipt, $sealed)) {
        if (Test-Path -LiteralPath $path) { throw 'Existing extension requires reconciliation.' }
    }
    $old = [IO.File]::ReadAllText($active)
    if ([regex]::Matches($old, 'unattended-v1-broker\.ps1').Count -ne 1 -or !$old.Contains($curatorSid)) {
        throw 'The active standard-account dispatcher changed.'
    }
    $dispatch = $old.Replace('unattended-v1-broker.ps1', 'unattended-v1-broker-dev03.ps1')
    $null = [ScriptBlock]::Create($dispatch)
    New-Item -ItemType Directory -Path $sealed | Out-Null
    foreach ($name in $assets.Keys) { Write-New (Join-Path $work $name) $assets[$name] }
    Write-New $pending ([Text.Encoding]::UTF8.GetBytes($dispatch))
    [IO.File]::Replace($pending, $active, $backup)
    $result = [ordered]@{ schema_version = '1.0'; status = 'DEV03_UNATTENDED_EXTENSION_INSTALLED'; slot_id = 'source-2-DEV-03';
        extension_sha256 = $ExpectedExtension; base_install_sha256 = $installed.manifest_sha256; model_calls = 0; standard_curator = $true }
    Write-New $receipt ([Text.Encoding]::UTF8.GetBytes(($result | ConvertTo-Json -Compress)))
    exit 0
} catch {
    $errorRecord = [ordered]@{ status = 'DEV03_UNATTENDED_EXTENSION_BLOCKED'; reason = $_.Exception.Message; line = $_.InvocationInfo.ScriptLineNumber }
    $errorRecord | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $status 'unattended-v1-dev03-extension-error.json') -Encoding ASCII
    exit 1
}
