param([string]$Package, [ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedManifest)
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

function Add-Rule($Acl, [string]$Sid, [Security.AccessControl.FileSystemRights]$Rights,
    [Security.AccessControl.InheritanceFlags]$Inherit, [Security.AccessControl.PropagationFlags]$Propagate = 'None') {
    $account = [Security.Principal.SecurityIdentifier]::new($Sid)
    $rule = [Security.AccessControl.FileSystemAccessRule]::new($account, $Rights, $Inherit, $Propagate, 'Allow')
    $Acl.AddAccessRule($rule)
}

function New-PrivateDirectory([string]$Path, [string]$Role) {
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $inherit = 'ContainerInherit, ObjectInherit'
    Add-Rule $acl 'S-1-5-32-544' 'FullControl' $inherit
    Add-Rule $acl 'S-1-5-18' 'FullControl' $inherit
    if ($Role -eq 'inbox') {
        Add-Rule $acl $curatorSid 'ReadAndExecute' $inherit
        Add-Rule $acl $operatorSid 'ReadAndExecute, CreateFiles' 'None'
        Add-Rule $acl $operatorSid 'Modify' 'ObjectInherit' 'InheritOnly'
    } else {
        Add-Rule $acl $curatorSid 'Modify' $inherit
        if ($Role -eq 'receipts') { Add-Rule $acl $operatorSid 'ReadAndExecute' $inherit }
    }
    New-Item -ItemType Directory -Path $Path | Out-Null
    Set-Acl -LiteralPath $Path -AclObject $acl
}

try {
    $scheduler = New-Object -ComObject 'Schedule.Service'
    $scheduler.Connect()
    $task = $scheduler.GetFolder('\').GetTask('AAH Curator DEV-03 Auto Unlock Probe')
    $principal = $task.Definition.Principal
    $account = "$env:COMPUTERNAME\AAHCurator"
    $curatorSid = [Security.Principal.NTAccount]::new($account).Translate([Security.Principal.SecurityIdentifier]).Value
    if ($task.State -ne 3 -or $principal.RunLevel -ne 0 -or $principal.LogonType -ne 1 -or
        $principal.UserId -notin @($account, 'AAHCurator', $curatorSid) -or
        $task.Definition.Settings.MultipleInstances -ne 2 -or $task.Definition.Settings.ExecutionTimeLimit -ne 'PT3M' -or
        (Get-Process -Name 'qemu-system-x86_64' -ErrorAction SilentlyContinue)) { throw 'Existing curator task is occupied or changed.' }

    $manifestRaw = [IO.File]::ReadAllBytes((Join-Path $Package 'manifest.json'))
    if ((Get-Digest $manifestRaw) -cne $ExpectedManifest) { throw 'Installation manifest digest mismatch.' }
    $manifest = [Text.Encoding]::UTF8.GetString($manifestRaw) | ConvertFrom-Json
    $operatorSid = $manifest.operator_sid
    $existingOperators = @((Get-Acl -LiteralPath (Join-Path $root 'dev03-inbox')).Access | ForEach-Object {
        $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
    })
    if ($manifest.schema_version -cne '1.0' -or $operatorSid -cnotmatch '^S-1-5-21(-[0-9]+){4}$' -or
        $operatorSid -eq $curatorSid -or $operatorSid -notin $existingOperators) { throw 'Existing operator identity did not match.' }
    $assets = @{}
    foreach ($name in @('unattended-v1-broker.ps1', 'unattended-v1-inbox-reader.cs', 'unattended-v1-profiles.json',
        'dev04-unattended-judge-v1.ps1', 'dev05-unattended-judge-v1.ps1')) {
        $bytes = [IO.File]::ReadAllBytes((Join-Path $Package $name))
        if ((Get-Digest $bytes) -cne $manifest.assets.$name -or (Test-Path -LiteralPath (Join-Path $work $name))) {
            throw 'Protected asset digest or destination mismatch.'
        }
        if ($name -like '*-judge-v1.ps1') {
            $template = [Text.Encoding]::ASCII.GetString($bytes)
            if ([regex]::Matches($template, '__SID__').Count -ne 1) { throw 'Unexpected worker identity binding.' }
            $template = $template.Replace('__SID__', $curatorSid)
            $null = [ScriptBlock]::Create($template)
            $bytes = [Text.Encoding]::ASCII.GetBytes($template)
        }
        $assets[$name] = $bytes
    }
    $profiles = [Text.Encoding]::UTF8.GetString($assets['unattended-v1-profiles.json']) | ConvertFrom-Json
    foreach ($dev in @('dev04', 'dev05')) {
        $taskId = 'DEV-' + $dev.Substring(3)
        $slot = 'source-2-' + $taskId
        $profile = $profiles.$slot
        $proof = Get-Content -Raw -LiteralPath (Join-Path $status "$dev-frozen-judge-proof-v2.json") | ConvertFrom-Json
        $install = Get-Content -Raw -LiteralPath (Join-Path $status "remaining-dev-proof-install-$dev-v2.json") | ConvertFrom-Json
        if ($profile.appliance -cne $dev -or $profile.task_id -cne $taskId -or $profile.manifest_sha256 -cne $proof.detail.verdict.manifest_sha256 -or
            $proof.status -cne 'VERIFIED' -or $proof.detail.verdict.status -cne 'PASS' -or $install.bundle_sha256 -cne $profile.proof_bundle_sha256 -or
            (Get-Digest ([IO.File]::ReadAllBytes((Join-Path $work "$dev-frozen-judge-v2.iso")))) -cne $profile.seed_sha256) {
            throw 'The installed evaluation profile differs from its public proof.'
        }
    }
    $inbox = Join-Path $root 'unattended-v1-inbox'
    $receipts = Join-Path $status 'unattended-v1'
    $state = Join-Path $work 'vm-state/unattended-v1'
    $active = Join-Path $work 'auto-unlock-probe.ps1'
    $backup = Join-Path $work 'auto-unlock-probe.pre-unattended-v1.ps1'
    $pending = Join-Path $work 'auto-unlock-probe.unattended-v1.ps1'
    $receipt = Join-Path $status 'unattended-v1-install.json'
    foreach ($path in @($inbox, $receipts, $state, $backup, $pending, $receipt)) {
        if (Test-Path -LiteralPath $path) { throw 'Existing installation requires reconciliation.' }
    }
    if (![IO.File]::ReadAllText($active).Contains('-frozen-judge-retry-v3.ps1')) { throw 'Existing dispatcher changed.' }
    $dispatch = @'
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:ProgramData 'AAH-Curator'
$runner = Join-Path $root 'protected/DEV-03/unattended-v1-broker.ps1'
& ([ScriptBlock]::Create([IO.File]::ReadAllText($runner))) -CuratorSid '__CURATOR_SID__'
'@
    New-PrivateDirectory $inbox 'inbox'
    New-PrivateDirectory $receipts 'receipts'
    New-PrivateDirectory $state 'sealed'
    foreach ($slot in @('source-2-DEV-04', 'source-2-DEV-05')) {
        New-PrivateDirectory (Join-Path $state $slot) 'sealed'
    }
    foreach ($name in $assets.Keys) { Write-New (Join-Path $work $name) $assets[$name] }
    Write-New $pending ([Text.Encoding]::ASCII.GetBytes($dispatch.Replace('__CURATOR_SID__', $curatorSid)))
    [IO.File]::Replace($pending, $active, $backup)
    $record = [ordered]@{ schema_version = '1.0'; status = 'UNATTENDED_CURATOR_INSTALLED'; manifest_sha256 = $ExpectedManifest;
        standard_curator = $true; task_permissions_changed = $false; model_calls = 0;
        operations = @('probe', 'diagnose', 'judge'); permitted_slots = @('source-2-DEV-04', 'source-2-DEV-05');
        previous_dispatcher_sha256 = (Get-Digest ([IO.File]::ReadAllBytes($backup))) }
    Write-New $receipt ([Text.Encoding]::UTF8.GetBytes(($record | ConvertTo-Json -Depth 5 -Compress)))
    exit 0
} catch {
    $report = [ordered]@{ status = 'UNATTENDED_INSTALL_BLOCKED'; reason = $_.Exception.Message; line = $_.InvocationInfo.ScriptLineNumber }
    $report | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $status 'unattended-v1-install-error.json') -Encoding ASCII
    exit 1
}
