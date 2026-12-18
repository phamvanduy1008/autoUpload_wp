param([Parameter(Mandatory=$true)][string]$Bundle)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath "$PSScriptRoot\..").Path
$app = (Resolve-Path -LiteralPath $Bundle).Path
if (!$app.StartsWith($root + '\',[StringComparison]::OrdinalIgnoreCase) -or
    (Split-Path $app -Leaf) -ne 'CatalogueStudio' -or
    !(Test-Path -LiteralPath "$app\CatalogueStudio.exe" -PathType Leaf)) { throw 'Unexpected bundle' }
for ($p=$app; $p -ne $root; $p=Split-Path $p -Parent) {
    if ((Get-Item -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked bundle path' }
}
$lib = Join-Path $app '_internal'
if (((Get-Item -LiteralPath $lib).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    (Get-ChildItem -LiteralPath $lib -Recurse -Force -Attributes ReparsePoint)) { throw 'Linked dependency' }
$skip = @('pymupdf\layout','pymupdf\mupdf-devel')
$dup = 'pymupdf\mupdfcpp64.dll'
if ((Test-Path -LiteralPath "$lib\$dup") -and (Test-Path -LiteralPath "$lib\mupdfcpp64.dll") -and
    (Get-FileHash -LiteralPath "$lib\$dup").Hash -eq (Get-FileHash -LiteralPath "$lib\mupdfcpp64.dll").Hash) {
    $skip += $dup
}
# Only image processing is used, never OpenCV video capture.
foreach ($file in Get-ChildItem -LiteralPath "$lib\cv2" -File -Filter 'opencv_videoio_ffmpeg*.dll') {
    $skip += 'cv2\' + $file.Name
}
# A global NumPy and a local installation may ship two different BLAS libraries.
$blas = @(Get-ChildItem -LiteralPath "$lib\numpy.libs" -File -Filter '*openblas*.dll')
if ($blas.Count -gt 1) {
    $used = @{}
    foreach ($module in Get-ChildItem -LiteralPath "$lib\numpy" -Recurse -File -Filter '*.pyd') {
        $bytes = [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($module.FullName))
        foreach ($dll in $blas) {
            if ($bytes.IndexOf($dll.Name,[StringComparison]::OrdinalIgnoreCase) -ge 0) { $used[$dll.Name]=$true }
        }
    }
    if ($used.Count) {
        foreach ($dll in $blas) {
            if (!$used.ContainsKey($dll.Name)) { $skip += 'numpy.libs\' + $dll.Name }
        }
    }
}
$scratch = Join-Path $root ('.trim-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null
$moved = @{}
try {
    foreach ($name in $skip) {
        $source = Join-Path $lib $name
        if (!(Test-Path -LiteralPath $source)) { continue }
        if (!(Resolve-Path -LiteralPath $source).Path.StartsWith($lib+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid path' }
        $target = Join-Path $scratch ([string]$moved.Count)
        Move-Item -LiteralPath $source -Destination $target
        $moved[$target]=$source
    }
    $exe = Join-Path $app 'CatalogueStudio.exe'
    & $exe --self-check
    if ($LASTEXITCODE -ne 0) { throw 'EXE startup failed' }
    $sample = Join-Path $scratch 'demo.pdf'
    Copy-Item -LiteralPath "$root\docs\examples\den-led.pdf" -Destination $sample
    & $exe --pdf-worker $sample --workers 1
    if ($LASTEXITCODE -ne 0) { throw 'PDF worker failed' }
    $rows = @(Get-ChildItem -LiteralPath "$scratch\output" -Recurse -Filter 'metadata.json' | ForEach-Object {
        Get-Content -LiteralPath $_.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    } | ForEach-Object { $_ } | Where-Object { $_.status -eq 'done' -and $_.json_status -eq 'done' })
    if (!$rows.Count) { throw 'No exported products' }
} catch {
    foreach ($path in $moved.Keys) { Move-Item -LiteralPath $path -Destination $moved[$path] }
    throw
}
if ((Resolve-Path -LiteralPath $scratch).Path -ne $scratch -or
    (Get-ChildItem -LiteralPath $scratch -Recurse -Force -Attributes ReparsePoint)) { throw 'Invalid work folder' }
Remove-Item -LiteralPath $scratch -Force -Recurse
