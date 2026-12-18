@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "CATALOGUE_WORKSPACE=%CD%"
set "PYTHONDONTWRITEBYTECODE=1"
if not exist "dist\CatalogueStudio.next" goto launch
move /Y "dist\CatalogueStudio.next" "dist\CatalogueStudio\CatalogueStudio.exe" >nul
if errorlevel 1 (
    echo Hay dong Catalogue Studio roi mo lai de cap nhat.
    pause
    exit /b 1
)

:launch
if not exist "dist\CatalogueStudio\CatalogueStudio.exe" goto source
"dist\CatalogueStudio\CatalogueStudio.exe" %*
goto finish

:source
if not exist ".venv\Scripts\python.exe" goto system_python
".venv\Scripts\python.exe" -B -m auto_upload.ui.catalogue_app %*
goto finish

:system_python
python -B -m auto_upload.ui.catalogue_app %*

:finish
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
