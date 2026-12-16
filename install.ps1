# filing.io installer for Windows. It installs the latest version published on GitHub (Releases); after that the app
# updates itself (updater.py). Run it again to repair or update now: your analyses and settings stay.
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/acquantlab/filing-io/main/install.ps1 | iex"
#
# Everything goes in %USERPROFILE%\.filing-io: uv, Python 3.12, the app and its packages, your settings and analyses.
# Nothing is installed system-wide and no administrator rights are asked. Then filing.io gets an icon in the Start menu
# and on the desktop, and opens in the browser.
# To remove it: set FILINGIO_UNINSTALL=1 in the same window ($env:FILINGIO_UNINSTALL = 1), then run the line above.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'          # Invoke-WebRequest is far slower with its progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Repo = 'acquantlab/filing-io'
$Ref = $env:FILINGIO_REF
$Dir = if ($env:FILINGIO_HOME) { $env:FILINGIO_HOME } else { Join-Path $HOME '.filing-io' }
$UvVersion = '0.13.15'

function Say($m) { Write-Host "filing.io: $m" }

function Download($url, $out) {
    # four tries, 2, 4 and 6 seconds apart (install.sh: curl --retry 3): GitHub sometimes answers with a passing error (504)
    for ($i = 1; ; $i++) {
        try { Invoke-WebRequest $url -OutFile $out -UseBasicParsing; return }
        catch { if ($i -ge 4) { throw }; Start-Sleep -Seconds (2 * $i) }
    }
}

function Latest-Release {
    # the tag of the latest release, from where github.com/.../releases/latest redirects; main if there is none yet
    try {
        $req = [System.Net.WebRequest]::Create("https://github.com/$Repo/releases/latest")
        $req.Method = 'HEAD'
        $req.AllowAutoRedirect = $false
        $req.Timeout = 15000
        $resp = $req.GetResponse()
        try { $where = [string]$resp.Headers['Location'] } finally { $resp.Close() }
        if ($where -match '/releases/tag/(v\d+(\.\d+){1,3})$') { return $Matches[1] }
    } catch { }
    return 'main'
}

function Stop-Running {
    # a running filing.io is asked to quit first: Windows keeps the files of a running program locked
    $portFile = Join-Path $Dir 'port'
    if (-not (Test-Path $portFile)) { return }
    $port = (Get-Content $portFile -Raw).Trim()
    if ($port -notmatch '^\d+$') { return }
    $tokenFile = Join-Path $Dir 'token'
    if (-not (Test-Path $tokenFile)) { return }
    $token = (Get-Content $tokenFile -Raw).Trim()
    try {
        Invoke-WebRequest "http://127.0.0.1:$port/api/quit" -Method Post -ContentType 'application/json' -Body '{}' `
            -Headers @{ Origin = "http://127.0.0.1:$port"; 'X-Filing-Token' = $token } -UseBasicParsing -TimeoutSec 3 | Out-Null
        Start-Sleep -Seconds 3
    } catch { }
}

if ($Dir -eq $HOME -or $Dir.Length -lt 4) { throw 'FILINGIO_HOME must be a folder of its own' }
$Py = Join-Path $Dir 'venv\Scripts\python.exe'
$Pyw = Join-Path $Dir 'venv\Scripts\pythonw.exe'
$App = Join-Path $Dir 'app'

if ($env:FILINGIO_UNINSTALL) {
    Stop-Running
    if ((Test-Path $Py) -and (Test-Path (Join-Path $App 'packaging\shortcuts.py'))) {
        & $Py (Join-Path $App 'packaging\shortcuts.py') --remove | Out-Null
    }
    if ((Test-Path $Dir) -and -not (Test-Path (Join-Path $App 'launch.py'))) { throw "$Dir does not look like filing.io: not removed" }
    if (Test-Path $Dir) { Remove-Item -LiteralPath $Dir -Recurse -Force }
    Say 'removed'
    return
}

# Smart App Control (Windows 11) blocks programs that carry no publisher's signature, and the Python filing.io runs on
# carries none; it cannot let one program through (https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-fa88-4d56-882e-6698afdb7003)
$sac = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -ErrorAction SilentlyContinue).VerifiedAndReputablePolicyState
if ($sac -eq 1) {
    Say 'note: Smart App Control is on. It may block the Python that filing.io runs on, which has no publisher signature.'
    Say 'If filing.io does not open, that is the reason (Windows Security > App & browser control > Smart App Control).'
}

# uv (https://github.com/astral-sh/uv) brings Python and the packages; the download is checked against its SHA-256
$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
switch ($arch) {
    'AMD64' { $T = 'x86_64-pc-windows-msvc';  $Sum = 'acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c' }
    'ARM64' { $T = 'aarch64-pc-windows-msvc'; $Sum = '3992b7145b046670430ef0b7797c6df30072f934c944cc3cd0ef67630eef2055' }
    default { throw "this computer ($arch) is not supported" }
}

New-Item -ItemType Directory -Force $Dir | Out-Null
$Tmp = Join-Path $Dir ('tmp-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory $Tmp | Out-Null
try {
    $Uv = Join-Path $Dir 'uv\uv.exe'
    $have = ''
    if (Test-Path $Uv) { $have = ((& $Uv --version) -split ' ')[1] }
    if ($have -ne $UvVersion) {
        Say "downloading uv $UvVersion"
        $zip = Join-Path $Tmp 'uv.zip'
        Download "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-$T.zip" $zip
        if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $Sum) { throw 'the uv download does not match its checksum: not installed' }
        Expand-Archive $zip -DestinationPath (Join-Path $Tmp 'uv') -Force
        New-Item -ItemType Directory -Force (Join-Path $Dir 'uv') | Out-Null
        Copy-Item (Join-Path $Tmp 'uv\uv.exe') $Uv -Force
    }

    if ($env:FILINGIO_SOURCE) { $Ref = 'dev' } elseif (-not $Ref) { $Ref = Latest-Release }
    if ($Ref -notmatch '^[A-Za-z0-9._-]+$') { throw "not a version: $Ref" }
    Say "downloading filing.io ($Ref)"
    $New = Join-Path $Tmp 'app'
    if ($env:FILINGIO_SOURCE) {                   # a local copy instead of GitHub (tests)
        New-Item -ItemType Directory $New | Out-Null
        Get-ChildItem -LiteralPath $env:FILINGIO_SOURCE -Force | Where-Object { $_.Name -notin '.git', 'bench', '.venv' } |
            Copy-Item -Destination $New -Recurse -Force
    } else {
        $zip = Join-Path $Tmp 'app.zip'
        Download "https://github.com/$Repo/archive/$Ref.zip" $zip
        Expand-Archive $zip -DestinationPath (Join-Path $Tmp 'src') -Force
        $top = Get-ChildItem (Join-Path $Tmp 'src') -Directory | Select-Object -First 1
        Move-Item $top.FullName $New
    }
    if (-not (Test-Path (Join-Path $New 'launch.py'))) { throw 'the download is not filing.io' }
    Set-Content -LiteralPath (Join-Path $New 'VERSION') -Value $Ref -Encoding Ascii    # what the updater compares with the latest release

    Stop-Running
    if (Test-Path $App) { Remove-Item -LiteralPath $App -Recurse -Force }
    Remove-Item -LiteralPath (Join-Path $Dir 'update') -Recurse -Force -ErrorAction SilentlyContinue
    Move-Item $New $App

    Say 'installing Python 3.12 and the packages (a few minutes the first time)'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Dir 'python'
    $env:UV_CACHE_DIR = Join-Path $Dir 'cache'
    $env:UV_PYTHON_PREFERENCE = 'only-managed'
    $env:UV_NO_CONFIG = '1'
    Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
    $ok = $false
    if (Test-Path $Py) {
        try { & $Py -c 'import sys; assert sys.version_info[:2] == (3, 12)' 2>$null; $ok = ($LASTEXITCODE -eq 0) } catch { $ok = $false }
    }
    if (-not $ok) {
        if (Test-Path (Join-Path $Dir 'venv')) { Remove-Item -LiteralPath (Join-Path $Dir 'venv') -Recurse -Force }
        & $Uv venv --quiet --python 3.12 (Join-Path $Dir 'venv')
        if ($LASTEXITCODE -ne 0) { throw 'could not install Python' }
    }
    & $Uv pip install --quiet --python $Py -r (Join-Path $App 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw 'could not install the packages' }

    & $Py (Join-Path $App 'packaging\shortcuts.py') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'could not make the shortcuts' }
    Say 'installed. Open it any time from the Start menu or the desktop (filing.io).'

    if (-not $env:FILINGIO_NO_START) {
        Start-Process -FilePath $Pyw -ArgumentList ('"' + (Join-Path $App 'launch.py') + '"') -WorkingDirectory $Dir
        Say 'opening in your browser'
    }
} finally {
    Remove-Item -LiteralPath $Tmp -Recurse -Force -ErrorAction SilentlyContinue
}
