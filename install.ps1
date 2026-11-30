# local-rag installer for Windows (PowerShell 5.1 or later).
#
#   irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1 | iex
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/ParkYoungWoong/local-rag/main/install.ps1))) --recommended --yes
#   powershell -ExecutionPolicy Bypass -File install.ps1 [options]    (inside a downloaded or cloned copy)
#
# It finds a 64-bit (x64) Python 3.10+ that can load SQLite extensions. When there is none, it downloads a
# portable Python (python-build-standalone) into the install folder; nothing needs administrator rights. Then it
# runs `local-rag install` with the same options. Without options it asks questions in a console window, and only
# prints the install plan when it runs inside an AI tool; add --yes to install.
# This file is ASCII only on purpose: Windows PowerShell 5.1 reads files without a BOM in the local code page.

function Test-LocalRagPython([string]$Path, [string]$Check) {
    # Native commands that write to stderr must not stop the script, so errors are not turned into exceptions here.
    $Previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $Out = & $Path -c $Check 2>$null
        return ($LASTEXITCODE -eq 0 -and "$Out".Trim() -eq 'ok')
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $Previous
    }
}

function Get-LocalRagSetup {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

    $Repo = if ($env:LOCAL_RAG_REPO) { $env:LOCAL_RAG_REPO } else { 'ParkYoungWoong/local-rag' }
    $Branch = if ($env:LOCAL_RAG_BRANCH) { $env:LOCAL_RAG_BRANCH } else { 'main' }
    $InstallHome = if ($env:LOCAL_RAG_HOME) { $env:LOCAL_RAG_HOME } else { Join-Path $env:USERPROFILE '.local-rag' }
    $PbsTag = if ($env:LOCAL_RAG_PYTHON_TAG) { $env:LOCAL_RAG_PYTHON_TAG } else { '20261124' }
    $PbsVersion = if ($env:LOCAL_RAG_PYTHON_VERSION) { $env:LOCAL_RAG_PYTHON_VERSION } else { '3.13.18' }

    # 1. Source folder: this script's folder when it sits in a copy of local-rag, otherwise a fresh download.
    $Source = $null
    $Work = $null
    if ($PSCommandPath -and (Test-Path (Join-Path (Split-Path -Parent $PSCommandPath) 'local_rag\cli.py'))) {
        $Source = Split-Path -Parent $PSCommandPath
    } elseif ((Test-Path '.\local_rag\cli.py') -and (Test-Path '.\install.ps1')) {
        $Source = (Get-Location).Path
    }
    try {
        if (-not $Source) {
            $Work = Join-Path ([IO.Path]::GetTempPath()) ('local-rag-' + [Guid]::NewGuid().ToString('N'))
            New-Item -ItemType Directory -Path $Work | Out-Null
            $Zip = Join-Path $Work 'local-rag.zip'
            Write-Host "[local-rag] Downloading local-rag ($Repo@$Branch)"
            try {
                Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/$Repo/archive/refs/heads/$Branch.zip" -OutFile $Zip
            } catch {
                throw "could not download https://github.com/$Repo ($($_.Exception.Message)). Check the network or proxy settings."
            }
            Expand-Archive -Path $Zip -DestinationPath $Work -Force
            $Source = (Get-ChildItem -Path $Work -Directory | Select-Object -First 1).FullName
            if (-not (Test-Path (Join-Path $Source 'local_rag\cli.py'))) { throw 'the download does not look like local-rag' }
        }

        # 2. Python: 64-bit x64 (sqlite-vec ships x64 Windows files only; x64 Python also runs on ARM PCs).
        # Only single quotes inside: Windows PowerShell 5.1 drops embedded double quotes from native arguments.
        $Check = 'import sys, sqlite3, sysconfig; assert sys.version_info >= (3, 10); assert sysconfig.get_platform().endswith(''amd64''); c = sqlite3.connect('':memory:''); c.enable_load_extension(True); print(''ok'')'
        $Candidates = @(Join-Path $InstallHome 'python\python.exe')
        $Candidates += @(Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "$env:LOCALAPPDATA\Python\pythoncore-3*\python.exe", "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
        $OnPath = Get-Command python -ErrorAction SilentlyContinue
        if ($OnPath) { $Candidates += $OnPath.Source }
        # LOCAL_RAG_PORTABLE_PYTHON=1 skips the Python already on this PC (used by tests).
        if ($env:LOCAL_RAG_PORTABLE_PYTHON -eq '1') { $Candidates = @(Join-Path $InstallHome 'python\python.exe') }
        $Python = $null
        foreach ($Candidate in $Candidates) {
            if (-not $Candidate -or -not (Test-Path $Candidate) -or $Candidate -like '*\WindowsApps\*') { continue }
            if (Test-LocalRagPython $Candidate $Check) { $Python = $Candidate; break }
        }
        if (-not $Python) {
            $Asset = "cpython-$PbsVersion+$PbsTag-x86_64-pc-windows-msvc-install_only.tar.gz"
            New-Item -ItemType Directory -Force -Path $InstallHome | Out-Null
            $Carried = Join-Path $Source "offline\python\$Asset"
            if (Test-Path $Carried) {
                Write-Host '[local-rag] Using the portable Python from the offline bundle'
                $Archive = $Carried
            } else {
                Write-Host "[local-rag] No suitable Python found. Downloading a portable Python $PbsVersion into $InstallHome\python (about 50MB)"
                $Archive = Join-Path $InstallHome 'python-download.tar.gz'
                try {
                    Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/astral-sh/python-build-standalone/releases/download/$PbsTag/$Asset" -OutFile $Archive
                } catch {
                    throw "could not download Python ($($_.Exception.Message)). Install 64-bit Python 3.10+ from python.org and run again."
                }
            }
            $Target = Join-Path $InstallHome 'python'
            if (Test-Path $Target) { Remove-Item -Recurse -Force $Target }
            & tar.exe -xzf $Archive -C $InstallHome
            if ($LASTEXITCODE -ne 0) { throw 'could not unpack the portable Python (tar.exe failed)' }
            if ($Archive -ne $Carried) { Remove-Item -Force $Archive }
            $Python = Join-Path $Target 'python.exe'
            if (-not (Test-LocalRagPython $Python $Check)) { throw 'the portable Python cannot load SQLite extensions on this PC' }
        }

        return [pscustomobject]@{ Python = $Python; Source = $Source; Work = $Work; Home = $InstallHome; Repo = $Repo; Branch = $Branch }
    } catch {
        if ($Work) { Remove-Item -Recurse -Force $Work -ErrorAction SilentlyContinue }
        throw
    }
}

# 3. Run the installer with the same options. The Python process writes straight to this console, so questions work.
$LocalRagExit = 1
try {
    $Setup = Get-LocalRagSetup
    $env:LOCAL_RAG_HOME = $Setup.Home
    $env:PYTHONUTF8 = '1'
    # How to run this again (the plan prints it as the next command).
    if ($Setup.Work) {
        $env:LOCAL_RAG_RERUN = "& ([scriptblock]::Create((irm https://raw.githubusercontent.com/$($Setup.Repo)/$($Setup.Branch)/install.ps1)))"
    } else {
        $env:LOCAL_RAG_RERUN = "powershell -ExecutionPolicy Bypass -File `"$(Join-Path $Setup.Source 'install.ps1')`""
    }
    $LocalRagArguments = @((Join-Path $Setup.Source 'local_rag\cli.py'), 'install') + @($args)
    & $Setup.Python @LocalRagArguments
    $LocalRagExit = $LASTEXITCODE
    if ($Setup.Work) { Remove-Item -Recurse -Force $Setup.Work -ErrorAction SilentlyContinue }
} catch {
    [Console]::Error.WriteLine("[local-rag] error: $($_.Exception.Message)")
}
if ($PSCommandPath) { exit $LocalRagExit }
# Run through `irm ... | iex`: keep the user's window open and only report the result.
$global:LASTEXITCODE = $LocalRagExit
