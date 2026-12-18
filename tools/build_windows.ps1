$ErrorActionPreference = "Stop"
$installed = $false
$root = (Resolve-Path -LiteralPath "$PSScriptRoot\..").Path
$work = Join-Path $root (".build-" + [guid]::NewGuid().ToString('N'))
$dest = Join-Path $root 'dist'
$previous = Join-Path $work 'previous'
$live = Join-Path $dest 'CatalogueStudio'
$originalPath = $env:PYTHONPATH
$originalBytecode = $env:PYTHONDONTWRITEBYTECODE
New-Item -ItemType Directory -Path $work | Out-Null
Push-Location -LiteralPath $root
try {
    $env:PYTHONPATH = Join-Path $root '.build-tools'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $options = @('--noconfirm','--onedir','--name','CatalogueStudio','--paths','.','--paths','.phase0_lib',
        '--workpath',"$work\obj",'--specpath',$work,'--distpath',"$work\dist",
        '--add-data',"$root/auto_upload/ui/assets:auto_upload/ui/assets",
        '--add-data',"$root/auto_upload/content/SEO_PROMPT.md:auto_upload/content")
    foreach ($module in 'torch','pandas','scipy','matplotlib','IPython','jedi','pytest','onnxruntime','pymupdf.layout','pymupdf4llm') {
        $options += @('--exclude-module',$module)
    }
    python -B -m PyInstaller @options tools/windows_entry.py
    if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
    $candidate = Join-Path $work 'dist\CatalogueStudio'
    if (Test-Path -LiteralPath '.phase0_lib\numpy.libs') {
        $numpyTarget = Join-Path $candidate '_internal\numpy.libs'
        New-Item -ItemType Directory -Path $numpyTarget -Force | Out-Null
        Copy-Item -Path '.phase0_lib\numpy.libs\*.dll' -Destination $numpyTarget -Force
    }
    & "$PSScriptRoot\trim_bundle.ps1" -Bundle $candidate
    if (!(Test-Path -LiteralPath $dest)) { New-Item -ItemType Directory -Path $dest | Out-Null }
    if ((Get-Item -LiteralPath $dest).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked dist' }
    $pending = Join-Path $dest 'CatalogueStudio.next'
    if ((Test-Path -LiteralPath $pending) -and
        ((Get-Item -LiteralPath $pending).Attributes -band [IO.FileAttributes]'ReparsePoint,Directory')) { throw 'Invalid pending update' }
    # Keep a running Studio session intact. Only stage a code-only update
    # when the installed dependencies have identical contents.
    if (Get-Process CatalogueStudio -ErrorAction SilentlyContinue | Where-Object Path -eq "$live\CatalogueStudio.exe") {
        foreach ($file in Get-ChildItem -LiteralPath "$candidate\_internal" -File -Recurse) {
            $existing = Join-Path $live $file.FullName.Substring($candidate.Length+1)
            if ($file.Name -eq 'base_library.zip') {
                # PyInstaller may reorder ZIP entries between builds.
                python -B -c 'import sys,zipfile; a,b=map(zipfile.ZipFile,sys.argv[1:]); sys.exit(0 if sorted(a.namelist())==sorted(b.namelist()) and all(a.read(n)==b.read(n) for n in a.namelist()) else 1)' $file.FullName $existing
                if ($LASTEXITCODE -ne 0) { throw 'Python runtime changed. Close Catalogue Studio and rebuild.' }
                continue
            }
            if (!(Test-Path -LiteralPath $existing -PathType Leaf) -or
                (Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $existing).Hash) {
                throw "Dependencies changed. Close Catalogue Studio and rebuild: $existing"
            }
        }
        Move-Item -LiteralPath "$candidate\CatalogueStudio.exe" -Destination $pending -Force
        Write-Host 'Update staged for next launcher start'
        return
    }
    if (Test-Path -LiteralPath $live) {
        if ((Resolve-Path -LiteralPath $live).Path -ne $live -or
            ((Get-Item -LiteralPath $live).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            (Get-ChildItem -LiteralPath $live -Force | Where-Object Name -notin 'CatalogueStudio.exe','_internal') -or
            (Get-ChildItem -LiteralPath $live -Recurse -Force -Attributes ReparsePoint)) {
            throw 'Unexpected contents in dist. Keep user files outside the generated bundle.'
        }
        Move-Item -LiteralPath $live -Destination $previous
    }
    try {
        Move-Item -LiteralPath $candidate -Destination $live
    } catch {
        if (Test-Path -LiteralPath $previous) { Move-Item -LiteralPath $previous -Destination $live }
        throw
    }
    $installed = $true
    if (Test-Path -LiteralPath $pending -PathType Leaf) { Remove-Item -LiteralPath $pending }
    Write-Host 'Catalogue Studio ready'
} finally {
    $env:PYTHONPATH = $originalPath
    $env:PYTHONDONTWRITEBYTECODE = $originalBytecode
    Pop-Location
    if (($installed -or !(Test-Path -LiteralPath $previous)) -and
        (Resolve-Path -LiteralPath $work).Path -eq $work -and
        !((Get-Item -LiteralPath $work).Attributes -band [IO.FileAttributes]::ReparsePoint) -and
        !(Get-ChildItem -LiteralPath $work -Force -Recurse -Attributes ReparsePoint)) {
        Remove-Item -LiteralPath $work -Recurse -Force
    } else {
        Write-Warning "Check retained build directory: $work"
    }
}
