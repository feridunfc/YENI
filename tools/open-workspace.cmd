@echo off
setlocal
rem Open the running YENI workbench in its own browser application window.
powershell.exe -NoLogo -NoProfile -Command ^
  "$ErrorActionPreference = 'Stop';" ^
  "$ports = if ($env:YENI_WORKSPACE_PORT) { @([int]$env:YENI_WORKSPACE_PORT) } else { @(8773, 8765) };" ^
  "$url = $null; foreach ($port in $ports) { $base = 'http://127.0.0.1:' + $port; try { $history = Invoke-RestMethod ($base + '/api/quick-history?view=summary') -TimeoutSec 5; if ($history.PSObject.Properties['runs']) { $url = $base + '/?check=3.1'; break } } catch { continue } };" ^
  "if (-not $url) { throw 'No running YENI workbench was found. Set YENI_WORKSPACE_PORT if the server uses another port.' };" ^
  "$locations = @($env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA) | Where-Object { $_ };" ^
  "$browser = foreach ($name in @('Google\Chrome\Application\chrome.exe', 'Microsoft\Edge\Application\msedge.exe')) { foreach ($folder in $locations) { $p = Join-Path $folder $name; if (Test-Path -LiteralPath $p -PathType Leaf) { $p } } };" ^
  "if (-not $browser) { throw 'Install Chrome or Edge to open the application window.' };" ^
  "Start-Process -FilePath (@($browser)[0]) -ArgumentList ('--app=' + $url) -WindowStyle Normal"
if errorlevel 1 (
  pause
  exit /b 1
)
