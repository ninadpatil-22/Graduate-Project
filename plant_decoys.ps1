param(
  [string]$CollectorUrl = "http://192.168.1.162:8088/",
  [string]$HostName = $env:COMPUTERNAME
)

# --- Safe: create decoy registry key & file ---
$regPath = "HKLM:\SOFTWARE\BlueCanary\Secrets"
New-Item -Path $regPath -Force | Out-Null
New-ItemProperty -Path $regPath -Name "AdminPass" -Value "DO_NOT_TOUCH" -Force | Out-Null

$dllPath = "C:\Windows\System32\drivers\sshd.dll"
$dir = Split-Path $dllPath
if (!(Test-Path $dir)) { New-Item -Path $dir -ItemType Directory -Force | Out-Null }
if (!(Test-Path $dllPath)) {
    # placeholder, harmless text file with DLL name
    Set-Content -Path $dllPath -Value "BLUECANARY_PLACEHOLDER"
}

# --- Build decoy manifest JSON ---
$manifest = @{
    project = "BlueCanaryTest"
    host = $HostName
    decoys = @(
        @{ type = "registry"; path = "HKLM\\SOFTWARE\\BlueCanary\\Secrets\\AdminPass"; signature = "bc_reg_001" },
        @{ type = "file"; path = $dllPath; signature = "bc_dll_001" }
    )
}
$manifest | ConvertTo-Json -Depth 4 | Out-File -FilePath ".\decoy_manifest.json" -Encoding UTF8

Write-Host "Decoys planted. Manifest written to decoy_manifest.json"

# --- Simulate detection & build alert JSON ---
$timestamp = (Get-Date).ToUniversalTime().ToString("o")
# Simulate registry access (read)
$regValue = (Get-ItemProperty -Path $regPath -Name "AdminPass").AdminPass

# Simulate file access (read)
(Get-Content -Path $dllPath -ErrorAction SilentlyContinue) | Out-Null

# Build alert for registry touch
$alert1 = @{
    alert_id = "bc-test-"+[guid]::NewGuid().ToString()
    timestamp = $timestamp
    host = $HostName
    decoy = @{ type = "registry"; path = "HKLM\\SOFTWARE\\BlueCanary\\Secrets\\AdminPass"; signature = "bc_reg_001" }
    process = @{ pid = $PID; ppid = 0; cmdline = "powershell.exe -File plant-decoys.ps1 (simulated touch)"; hashes = @{ sha256 = "" } }
    user = @{ sid = (whoami /user) -join " " ; name = (whoami) }
    confidence = 0.75
    response = "log_only"
    forensics_path = (Resolve-Path .\decoy_manifest.json).Path
}
$alertJson1 = $alert1 | ConvertTo-Json -Depth 6

# Forward to collector (simple POST)
try {
    Invoke-RestMethod -Uri $CollectorUrl -Method Post -Body $alertJson1 -ContentType "application/json" -ErrorAction Stop
    Write-Host "Alert forwarded to $CollectorUrl"
} catch {
    Write-Warning "Failed to forward alert: $_"
    # save locally
    $alertJson1 | Out-File -FilePath ".\last_alert.json" -Encoding UTF8
    Write-Host "Alert saved to last_alert.json"
}

Write-Host "Done. Check the receiver console for incoming alert JSON."
