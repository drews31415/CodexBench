# Track B B4 (DL-044): one condition A Dev slot on each of the eight tasks, in order.
# Each plan hash below has a MODEL_FREE_VERIFIED preflight; a code change makes them stale
# (execute then refuses, and the preflights must be rerun). Live model calls: run only by the user.
$ErrorActionPreference = "Continue"
$env:PYTHONPATH = "src;."
$codex = "C:\Users\dldls\aah-trackb-tools\codex"
$plans = [ordered]@{
    "SWELIVE-P01" = "7a6713d08736a918afc7ca5a9a205855764a3a73c7b575409ea7ae9fa944ae39"
    "SWELIVE-P03" = "3ca3c68a099be7754de8c1479be7b5be331da29637b91cac19b53ceb7e4368b9"
    "SWELIVE-P04" = "50f89281dbab30bb88734d63c144dc42d80c1b11f700b26be2593e6f72f8461b"
    "SWELIVE-P05" = "489ba5e9fbb14ddff6f8943915d43cb8ee2f02719305b89044e18c95a6d232dc"
    "SWELIVE-P06" = "5d4e5fc12140d8ad3280115b876c924854bac7512c44319c1828d30fc2088450"
    "SWELIVE-P07" = "6b0331fd642ad93ac301b55110a34a88f5e8c1c3216ed4e5d4d69bd11a1b84ce"
    "SWELIVE-P08" = "de805aa1e4ec0e471cd6542671adfabbd0e10a6b18663a8f6bc9dd0a98c23a18"
    "SWELIVE-P09" = "c5d1cfc5a3da83784cae0603795738c86d58dbd06fe89a3435ea94e6a4b8126a"
}
foreach ($task in $plans.Keys) {
    python -X utf8 -m benchmarks.track_b.dev_live execute --codex-linux $codex --condition A --task $task --plan $plans[$task]
    Write-Output "TRACK_B_B4_EXIT $task $LASTEXITCODE"
}
