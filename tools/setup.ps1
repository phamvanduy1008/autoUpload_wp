$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$python = '.\.venv\Scripts\python.exe'
$check = 'import sys; sys.exit(sys.version_info[:2] != (3,11) or sys.maxsize <= 2**32)'
try {
    Write-Host '[1/3] Kiem tra Python 3.11 (64-bit)...'
    if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
        $launcher = $null
        if (Get-Command py.exe -ErrorAction SilentlyContinue) {
            & py.exe -3.11 -c $check
            if ($LASTEXITCODE -eq 0) { $launcher = 'py.exe' }
        }
        if (!$launcher -and (Get-Command python.exe -ErrorAction SilentlyContinue)) {
            & python.exe -c $check
            if ($LASTEXITCODE -eq 0) { $launcher = 'python.exe' }
        }
        if (!$launcher) { throw 'Hay cai Python 3.11 x64 tu https://www.python.org/downloads/windows/ roi chay lai.' }
        if ($launcher -eq 'py.exe') { & py.exe -3.11 -m venv .venv }
        else { & python.exe -m venv .venv }
        if ($LASTEXITCODE -ne 0) { throw 'Khong tao duoc .venv.' }
    }
    & $python -c $check
    if ($LASTEXITCODE -ne 0) { throw 'Hay doi ten thu muc .venv cu va chay lai voi Python 3.11 x64.' }
    Write-Host '[2/3] Cai va kiem tra thu vien...'
    & $python -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Khong cai duoc thu vien. Kiem tra ket noi Internet va thong bao pip.' }
    & $python -B -c 'import auto_upload.ui.catalogue_app'
    if ($LASTEXITCODE -ne 0) { throw 'Khong nap duoc Catalogue Studio.' }
    Write-Host '[3/3] Kiem tra cau hinh...'
    if (!(Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
    Write-Host 'Cai dat thanh cong. Lan sau mo Mo_tool.cmd.'
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
