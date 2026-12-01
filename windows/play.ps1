<#
Run ON WINDOWS: play with Ryujinx on Windows, in one go (docs/WINDOWS.md, docs/WSL.md).

The bridge runs either on a Linux computer next to the Switch, such as a Steam Deck, reached over SSH (-Bridge deck),
or in WSL on this PC with the USB adapter attached to WSL (-Bridge wsl, the default). This starts the bridge, then
windows\ldn_tunnel.py, then Ryujinx, and stops them when Ryujinx closes. It asks for Administrator rights each time,
because the LDN Bridge network adapter needs them.

-Bridge running: the Linux computer has already started the bridge, as deck/stream.sh does before it streams this PC
with Moonlight. This only starts the helper and Ryujinx, and leaves the bridge to the Linux computer. -Mode isn't used.
Run it from the streaming host's app with "Run as administrator" on, so no UAC prompt interrupts the stream.

-Mode picks who hosts: host (Ryujinx hosts and the Switch joins), join (the Switch hosts and Ryujinx joins) or ask
(the default: a window asks each time).

    powershell -ExecutionPolicy Bypass -File play.ps1 -Ryujinx "E:\path\to\Ryujinx.exe" [-Game "E:\path\to\game.nsp"]
        [-Mode ask|host|join] [-Bridge wsl|deck|running] [-DeckHost deck] [-Fullscreen]
#>
param(
    [string]$Ryujinx = "",
    [string]$Game = "",
    [ValidateSet("ask", "host", "join")][string]$Mode = "ask",
    [ValidateSet("wsl", "deck", "running")][string]$Bridge = "wsl",
    [string]$DeckHost = "deck",
    [switch]$Fullscreen,
    [string]$Distro = "Ubuntu",
    [string]$HardwareId = "0e8d:7612"
)

$here = Split-Path -Parent $MyInvocation.MyCommand.Path

$identity = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $argList = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$($MyInvocation.MyCommand.Path)`"",
                 "-Ryujinx", "`"$Ryujinx`"", "-Game", "`"$Game`"", "-Mode", $Mode, "-Bridge", $Bridge,
                 "-DeckHost", $DeckHost, "-Distro", $Distro, "-HardwareId", $HardwareId)
    if ($Fullscreen) { $argList += "-Fullscreen" }
    Start-Process powershell -Verb RunAs -ArgumentList $argList
    exit
}

$Host.UI.RawUI.WindowTitle = "LDN Bridge + Ryujinx"

function Stop-WithMessage([string]$message) {
    Write-Host $message -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

function Step([string]$message) { Write-Host "-> $message" -ForegroundColor Cyan }

# Ryujinx exits with "Ryujinx is not intended to be run as administrator", and this script runs as administrator for
# the network adapter. A one-off scheduled task starts it with the user's normal rights, on their desktop.
function Start-Unelevated([string]$exe, [string]$arguments) {
    $exe = (Resolve-Path $exe).Path
    $task = "LDN Bridge - start Ryujinx"
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    if ($arguments) {
        $action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory (Split-Path $exe)
    } else {
        $action = New-ScheduledTaskAction -Execute $exe -WorkingDirectory (Split-Path $exe)
    }
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit 0
    Register-ScheduledTask -TaskName $task -Action $action -Principal $principal -Settings $settings -Force | Out-Null
    $before = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe } | ForEach-Object { $_.Id })
    Start-ScheduledTask -TaskName $task
    $started = $null
    for ($i = 0; $i -lt 40 -and -not $started; $i++) {
        Start-Sleep -Milliseconds 250
        $started = Get-Process -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -eq $exe -and $before -notcontains $_.Id } | Select-Object -First 1
    }
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    return $started
}

function Ask-Mode {
    Add-Type -AssemblyName System.Windows.Forms
    $form = New-Object System.Windows.Forms.Form
    $form.Text = "LDN Bridge"
    $form.Width = 460; $form.Height = 210
    $form.StartPosition = "CenterScreen"; $form.TopMost = $true
    $form.FormBorderStyle = "FixedDialog"; $form.MaximizeBox = $false; $form.MinimizeBox = $false
    $label = New-Object System.Windows.Forms.Label
    $label.Text = "Who hosts the local session?`n`nThis PC: host in the game on Ryujinx, and join from the Switch.`n" +
                  "Switch: host on the Switch, and join from the game on Ryujinx."
    $label.SetBounds(15, 12, 420, 75)
    $form.Controls.Add($label)
    $hostButton = New-Object System.Windows.Forms.Button
    $hostButton.Text = "This PC hosts"; $hostButton.SetBounds(60, 105, 150, 38)
    $hostButton.DialogResult = [System.Windows.Forms.DialogResult]::Yes
    $joinButton = New-Object System.Windows.Forms.Button
    $joinButton.Text = "Switch hosts"; $joinButton.SetBounds(235, 105, 150, 38)
    $joinButton.DialogResult = [System.Windows.Forms.DialogResult]::No
    $form.Controls.Add($hostButton); $form.Controls.Add($joinButton)
    $form.AcceptButton = $hostButton
    switch ($form.ShowDialog()) {
        "Yes" { return "host" }
        "No" { return "join" }
        default { exit 0 }
    }
}

if (-not (Test-Path $Ryujinx)) { Stop-WithMessage "Ryujinx not found at '$Ryujinx'. Pass -Ryujinx with the path to Ryujinx.exe." }
$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { Stop-WithMessage "Python for Windows wasn't found. Install it, then try again." }

if ($Bridge -eq "running") {
    # The Linux computer started the bridge and picked the mode. Its address is where the SSH alias points.
    $bridgeAddress = ((ssh -G $DeckHost 2>$null) | Select-String -Pattern "^hostname " | Select-Object -First 1).Line -replace "^hostname ", ""
    if (-not $bridgeAddress) { $bridgeAddress = $DeckHost }
    $stopBridge = { }
    $Mode = "either"
} elseif ($Mode -eq "ask") { $Mode = Ask-Mode }
Write-Host "Mode: $Mode" -ForegroundColor Cyan

if ($Bridge -eq "running") {
    Step "Using the bridge already running at $bridgeAddress"
} elseif ($Bridge -eq "deck") {
    $ssh = (Get-Command ssh -ErrorAction SilentlyContinue).Source
    if (-not $ssh) { Stop-WithMessage "ssh wasn't found. Install Windows' OpenSSH Client, then try again." }

    Step "Checking the connection to '$DeckHost'"
    & $ssh -o BatchMode=yes -o ConnectTimeout=8 $DeckHost true
    if ($LASTEXITCODE -ne 0) {
        Stop-WithMessage ("Couldn't reach '$DeckHost' over SSH. Check it's on and on the same network, and that " +
                          "'ssh $DeckHost' works from this PC without a password (docs/SETUP.md). A VPN on this PC " +
                          "can block it.")
    }
    # The address the SSH alias points at. The helper connects there.
    $bridgeAddress = (& $ssh -G $DeckHost | Select-String -Pattern "^hostname " | Select-Object -First 1).Line -replace "^hostname ", ""
    if (-not $bridgeAddress) { Stop-WithMessage "Couldn't find the address of '$DeckHost'." }

    Step "Starting the bridge on '$DeckHost' ($Mode mode)"
    & $ssh $DeckHost "cd ~/ldn-bridge && LDN_MODE=$Mode LDN_WINDOWS=1 bash deck/bridge.sh start"
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage "The bridge didn't start on '$DeckHost'." }
    $stopBridge = { & $ssh $DeckHost "cd ~/ldn-bridge && bash deck/bridge.sh stop" | Out-Null }
} else {
    $usbipd = "C:\Program Files\usbipd-win\usbipd.exe"
    if (-not (Test-Path $usbipd)) { $usbipd = "usbipd" }

    # Keep WSL running while the adapter is attached and the driver loads. The bridge window keeps it running after that.
    $keepAlive = Start-Process wsl -ArgumentList "-d $Distro --exec sleep 180" -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 2
    $wslHome = (wsl -d $Distro --exec printenv HOME | Out-String).Trim()
    $project = "$wslHome/ldn-bridge"
    $stopBridge = {
        wsl -d $Distro --exec pkill -INT -f "wsl/bridge_windows.sh" | Out-Null
        wsl -d $Distro --exec pkill -INT -f "ldn_bridge bridge " | Out-Null
    }

    Step "Stopping any bridge that's still running"
    & $stopBridge
    Start-Sleep -Seconds 2

    Step "Attaching the adapter to WSL"
    $line = (& $usbipd list | Select-String -SimpleMatch $HardwareId | Select-Object -First 1)
    if (-not $line) { Stop-WithMessage "The adapter ($HardwareId) isn't plugged in. Plug it in and try again." }
    if ($line -match "Not shared") {
        & $usbipd bind --force --hardware-id $HardwareId
        Stop-WithMessage "The adapter wasn't set up for WSL yet, and now is. Unplug it, plug it back in, then run this again."
    }
    if ($line -notmatch "Attached") {
        & $usbipd attach --wsl --hardware-id $HardwareId
        if ($LASTEXITCODE -ne 0) { Stop-WithMessage "Couldn't attach the adapter to WSL." }
        Start-Sleep -Seconds 3
    }

    wsl -d $Distro --exec bash "$project/wsl/adapter_ready.sh" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Step "Loading the adapter's driver (about 10 seconds)"
        wsl -d $Distro -u root --exec bash "$project/wsl/load_mt76.sh" | Select-String -Pattern "gave firmware|loaded mt76x2u|phy"
        wsl -d $Distro --exec bash "$project/wsl/adapter_ready.sh"
        if ($LASTEXITCODE -ne 0) {
            Stop-WithMessage "The driver didn't start. Unplug the adapter, plug it back in, then run this again."
        }
    }

    Step "Starting the bridge in WSL ($Mode mode, minimized window)"
    Start-Process wsl -ArgumentList "-d $Distro --cd $project --exec bash wsl/bridge_windows.sh $Mode" -WindowStyle Minimized
    $bridgeAddress = "127.0.0.1"
}

Step "Starting the Windows helper"
Start-Process $python -ArgumentList "`"$here\ldn_tunnel.py`" --exit-with $PID --bridge $bridgeAddress"

# Wait until the helper has made the adapter and pointed Ryujinx at it, before Ryujinx reads its settings.
$config = Join-Path $env:APPDATA "Ryujinx\Config.json"
$ready = $false
for ($i = 0; $i -lt 40; $i++) {
    $adapter = Get-NetAdapter -Name "LDN Bridge" -ErrorAction SilentlyContinue
    if ($adapter -and (Test-Path $config)) {
        $id = (Get-Content $config -Raw | ConvertFrom-Json).multiplayer_lan_interface_id
        if ($id -eq $adapter.InterfaceGuid) { $ready = $true; break }
    }
    Start-Sleep -Milliseconds 500
}
if (-not $ready) {
    & $stopBridge
    Stop-WithMessage "The LDN Bridge adapter didn't come up. Check the helper window for errors."
}
if ($keepAlive) { Stop-Process -Id $keepAlive.Id -ErrorAction SilentlyContinue }

Step "Starting Ryujinx"
Write-Host ""
Write-Host "Before you open local multiplayer in the game, wait until the helper window says:" -ForegroundColor Yellow
Write-Host "  Adapter 'LDN Bridge' set to 169.254.x.x" -ForegroundColor Yellow
if ($Mode -eq "host") {
    Write-Host "Then host in the game on Ryujinx, and join from the Switch, near the adapter." -ForegroundColor Yellow
} elseif ($Mode -eq "either") {
    Write-Host "Then play in the mode you picked on the Linux computer. If the Switch hosts, host on it first." -ForegroundColor Yellow
} else {
    Write-Host "Host on the Switch first, near the adapter. The helper gets its address once the bridge has joined." -ForegroundColor Yellow
    Write-Host "Then join from the game on Ryujinx." -ForegroundColor Yellow
}
Write-Host "Close Ryujinx to stop everything. Keep this window open until then." -ForegroundColor Yellow
$emulatorArgs = @()
if ($Fullscreen) { $emulatorArgs += "--fullscreen" }
if ($Game) { $emulatorArgs += "`"$Game`"" }
$emulator = Start-Unelevated $Ryujinx ($emulatorArgs -join " ")
if (-not $emulator) {
    & $stopBridge
    Stop-WithMessage "Ryujinx didn't start. Try starting it on its own to see why."
}
$emulator.WaitForExit()

Step "Ryujinx closed. Stopping the bridge"
& $stopBridge
# The helper notices this window closing and removes the adapter.
