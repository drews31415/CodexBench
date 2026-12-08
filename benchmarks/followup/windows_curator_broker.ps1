param([string]$CuratorSid)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:ProgramData 'AAH-Curator'
$work = Join-Path $root 'protected/DEV-03'
$inbox = Join-Path $root 'unattended-v1-inbox'
$status = Join-Path $root 'status/unattended-v1'
$state = Join-Path $work 'vm-state/unattended-v1'
$who = [Security.Principal.WindowsIdentity]::GetCurrent()
if ($who.User.Value -ne $CuratorSid -or [Security.Principal.WindowsPrincipal]::new($who).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Unexpected curator account.' }

function Get-Digest([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Write-Once([string]$Path, [byte[]]$Bytes) {
    $temporary = Join-Path ([IO.Path]::GetDirectoryName($Path)) ([IO.Path]::GetRandomFileName())
    $file = [IO.FileStream]::new($temporary, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        try { $file.Write($Bytes, 0, $Bytes.Length); $file.Flush() } finally { $file.Dispose() }
        [IO.File]::Move($temporary, $Path)
    } finally {
        if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
    }
}

function Write-Receipt([string]$Path, [string]$Id, [string]$Operation, [string]$Hash, [string]$Result, $Details) {
    $receipt = [ordered]@{ schema_version = '1.0'; request_id = $Id; operation = $Operation; request_sha256 = $Hash;
        status = $Result; detail = $Details; curator_elevated = $false; model_calls = 0; time_utc = [DateTime]::UtcNow.ToString('o') }
    Write-Once $Path ([Text.Encoding]::UTF8.GetBytes(($receipt | ConvertTo-Json -Depth 8 -Compress)))
}

function Read-PublicDiagnostic([string]$TaskId, [string]$LogName, [string]$Key) {
    $file = Join-Path $work "vm-state/$LogName/console.log"
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { return }
    $stream = [IO.File]::OpenRead($file)
    try {
        $length = [int][Math]::Min($stream.Length, 262144)
        $null = $stream.Seek(-$length, [IO.SeekOrigin]::End)
        $buffer = [byte[]]::new($length)
        $read = $stream.Read($buffer, 0, $length)
        $data = [Text.Encoding]::UTF8.GetString($buffer, 0, $read)
    } finally { $stream.Dispose() }
    $marker = $TaskId.Replace('-', '')
    $readiness = [regex]::Match($data, 'PUBLIC_CHECK_FAILED:(ARTIFACT|REPLAY|DOCKER):([A-Za-z0-9_]{1,40})')
    $problem = [regex]::Match($data, "$($marker)_FROZEN_JUDGE_DIAG=(INIT|JOB_INPUT|REQUEST|CURATOR_HOME|MANIFEST|PATCH_EVALUATION|VERDICT):[A-Za-z0-9_]{1,40}:([A-Z0-9_]{1,60})")
    $exitMarker = [regex]::Match($data, "$($marker)_FROZEN_GUEST_EXIT=([0-9]{1,3})")
    [ordered]@{ task_id = $TaskId; attempt = $Key; public_readiness_passed = $data.Contains("$($marker)_PUBLIC_CHECK_PASSED");
        readiness_failure_phase = $(if ($readiness.Success) { $readiness.Groups[1].Value } else { $null });
        readiness_error = $(if ($readiness.Success) { $readiness.Groups[2].Value } else { $null });
        judge_failure_phase = $(if ($problem.Success) { $problem.Groups[1].Value } else { $null });
        judge_error = $(if ($problem.Success) { $problem.Groups[2].Value } else { $null });
        guest_exit_code = $(if ($exitMarker.Success) { [int]$exitMarker.Groups[1].Value } else { $null });
        vault_locked = $data.Contains("$($marker)_FROZEN_VAULT_LOCKED"); clean_shutdown = $data.Contains('reboot: Power down') }
}

if ((Get-Item -LiteralPath $inbox -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Invalid inbox.' }
$profiles = Get-Content -Raw -LiteralPath (Join-Path $work 'unattended-v1-profiles.json') | ConvertFrom-Json
$slots = @('source-2-DEV-04', 'source-2-DEV-05')
$requests = @('probe', 'diagnose') + $slots
foreach ($name in $requests) {
    $path = Join-Path $inbox "$name.json"
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { continue }
    if (!('AahUnattendedInbox' -as [type])) {
        Add-Type -Path (Join-Path $work 'unattended-v1-inbox-reader.cs')
    }
    $id = $null
    try {
        $raw = [AahUnattendedInbox]::Read($path)
        $requestHash = Get-Digest $raw
        $body = [Text.Encoding]::UTF8.GetString($raw) | ConvertFrom-Json
        if ($body.request_id -isnot [string] -or $body.request_id -cnotmatch '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$') { continue }
        $id = $body.request_id
        $receipt = Join-Path $status "$id.json"
        if (Test-Path -LiteralPath $receipt) { continue }
        if ($body.schema_version -cne '1.0') { throw 'REQUEST_SCHEMA' }
        if ($name -in @('probe', 'diagnose')) {
            if ($body.operation -cne $name -or @($body.PSObject.Properties).Count -ne 3) { throw 'REQUEST_FIELDS' }
            if ($name -eq 'probe') {
                Write-Receipt $receipt $id $name $requestHash 'READY' @{ permitted_slots = $slots; diagnostics = $true }
            } else {
                if (Get-Process -Name 'qemu-system-x86_64' -ErrorAction SilentlyContinue) { continue }
                $items = @(foreach ($dev in @('dev04', 'dev05')) {
                    $task = 'DEV-' + $dev.Substring(3)
                    Read-PublicDiagnostic $task "$dev-judge-source-v2" 'first_judge'
                    Read-PublicDiagnostic $task "$dev-judge-source-v3" 'recheck'
                    Read-PublicDiagnostic $task "$dev-unattended-judge-source-v1" 'second_source_judge'
                })
                Write-Receipt $receipt $id $name $requestHash 'DIAGNOSTIC_READY' @{ host_vm_quiescent = $true; judges = $items }
            }
            return
        }

        if ($body.operation -cne 'judge' -or $body.slot_id -cne $name -or @($body.PSObject.Properties).Count -ne 6) { throw 'REQUEST_SLOT' }
        $profile = $profiles.$name
        $jobRaw = [Convert]::FromBase64String($body.job_b64)
        $approvalRaw = [Convert]::FromBase64String($body.approval_b64)
        if ($jobRaw.Length -lt 1 -or $jobRaw.Length -gt 131072 -or $approvalRaw.Length -lt 1 -or $approvalRaw.Length -gt 8192) { throw 'REQUEST_SIZE' }
        $jobHash = Get-Digest $jobRaw
        $approval = [Text.Encoding]::UTF8.GetString($approvalRaw) | ConvertFrom-Json
        $job = [Text.Encoding]::UTF8.GetString($jobRaw) | ConvertFrom-Json
        $req = $job.request
        $patch = $req.patch
        if ($job.schema_version -cne '1.0' -or @($job.PSObject.Properties).Count -ne 6 -or $job.kind -cne $profile.kind -or
            $job.mode -cne 'AUTHORIZED_SOURCE' -or $req.task_id -cne $profile.task_id -or $req.manifest_hash -cne $profile.manifest_sha256 -or
            $req.base_commit -cne $profile.base_commit -or $patch.base_commit -cne $req.base_commit -or $patch.run_id -cne $req.run_id -or
            $req.run_id -cnotmatch '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' -or $patch.applicable -ne $true -or
            $patch.patch_hash -cnotmatch '^[0-9a-f]{64}$' -or $patch.snapshot_id -cnotmatch '^[0-9a-f]{64}$' -or
            $patch.patch_ref -cne "patches/$($patch.patch_hash).json" -or
            (@($patch.changed_paths) -join ',') -cnotin @('', 'module.py')) { throw 'FROZEN_JOB_IDENTITY' }
        if ($approval.schema_version -cne '1.0' -or $approval.kind -cne 'AAH_APPROVED_FROZEN_SLOT' -or $approval.status -cne 'AUTHORIZED' -or
            $approval.slot_id -cne $name -or $approval.task_id -cne $profile.task_id -or $approval.condition -cne 'B' -or
            $approval.manifest_sha256 -cne $req.manifest_hash -or $approval.patch_sha256 -cne $patch.patch_hash -or
            $approval.run_id -cne $req.run_id -or $approval.source_report_sha256 -cnotmatch '^[0-9a-f]{64}$' -or
            [string]::IsNullOrWhiteSpace($approval.authorization_evidence) -or
            $job.source_authorization_sha256 -cne (Get-Digest $approvalRaw)) { throw 'FROZEN_JOB_APPROVAL' }
        $artifact = [Convert]::FromBase64String($job.artifact)
        if ((Get-Digest $artifact) -cne $patch.patch_hash) { throw 'FROZEN_JOB_PAYLOAD' }
        if (Get-Process -Name 'qemu-system-x86_64' -ErrorAction SilentlyContinue) { continue }
        $sealed = Join-Path (Join-Path $state $name) 'source.json'
        $worker = Join-Path $work "$($profile.appliance)-unattended-judge-v1.ps1"
        if (Test-Path -LiteralPath $sealed) {
            if ((Get-Digest ([IO.File]::ReadAllBytes($sealed))) -cne $jobHash) { throw 'SLOT_ALREADY_SEALED' }
            Write-Receipt $receipt $id 'judge' $requestHash 'ALREADY_ADMITTED' @{ slot_id = $name; job_sha256 = $jobHash }
            $previousRun = Join-Path $work "vm-state/$($profile.appliance)-unattended-judge-source-v1"
            $previousReceipt = Join-Path $root "status/$($profile.appliance)-unattended-source-2-judge.json"
            if (!(Test-Path -LiteralPath $previousRun) -and !(Test-Path -LiteralPath $previousReceipt)) {
                & ([ScriptBlock]::Create([IO.File]::ReadAllText($worker)))
            }
            return
        }
        Write-Once $sealed $jobRaw
        Write-Receipt $receipt $id 'judge' $requestHash 'ADMITTED' @{ slot_id = $name; job_sha256 = $jobHash }
        & ([ScriptBlock]::Create([IO.File]::ReadAllText($worker)))
        return
    } catch {
        if ($id -and !(Test-Path -LiteralPath $receipt)) {
            $reason = $_.Exception.Message
            if ($reason -notin @('REQUEST_SCHEMA', 'REQUEST_FIELDS', 'REQUEST_SLOT', 'REQUEST_SIZE', 'FROZEN_JOB_IDENTITY',
                'FROZEN_JOB_APPROVAL', 'FROZEN_JOB_PAYLOAD', 'SLOT_ALREADY_SEALED')) { $reason = 'REQUEST_INVALID' }
            Write-Receipt $receipt $id $name $requestHash 'REJECTED' @{ reason = $reason }
            return
        }
    }
}

$legacy = Join-Path $work 'auto-unlock-probe.pre-unattended-v1.ps1'
& ([ScriptBlock]::Create([IO.File]::ReadAllText($legacy)))
