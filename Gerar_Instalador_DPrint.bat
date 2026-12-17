@echo off
setlocal
set "PROJETO=%~dp0"
set "PYTHON=C:\Users\gneife\AppData\Local\Microsoft\WindowsApps\python3.12.exe"
set "ISCC="
set "VERSAO="
pushd "%PROJETO%" || goto erro_pasta

for %%F in ("DPrint.iss" "DPrint.ico" "Abrir_DPrint.py" "VERSAO_DPRINT.txt" "ghostscript\.") do (
    if not exist "%%~F" (
        echo Arquivo ou pasta nao encontrado: %%~F
        goto erro
    )
)
set "LOGO_ARG="
if exist "DPrint.png" set LOGO_ARG=--add-data "DPrint.png;."
echo Gerando o lancador atualizado para o instalador...
"%PYTHON%" -m PyInstaller --onefile --windowed ^
    --name "Abrir_DPrint" ^
    --icon="DPrint.ico" ^
    --add-data "DPrint.ico;." ^
    %LOGO_ARG% ^
    "Abrir_DPrint.py"
if errorlevel 1 goto erro
if not exist "dist\Abrir_DPrint.exe" goto erro
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC for /d %%D in ("%LOCALAPPDATA%\Programs\Inno Setup*") do if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
if not defined ISCC for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%I"
if not defined ISCC goto erro_inno


powershell.exe -NoProfile -Command "$f=@(Get-ChildItem -LiteralPath 'dist' -File -Filter 'DPrint_*.exe' | Sort-Object Name -Descending); if($f.Count -eq 0){Write-Error 'Nenhum DPrint_*.exe encontrado em dist.'; exit 2}; $f | Select-Object -Skip 1 | Remove-Item -Force"
if errorlevel 1 goto erro

for /f "usebackq delims=" %%V in ("VERSAO_DPRINT.txt") do if not defined VERSAO set "VERSAO=%%V"
if not defined VERSAO goto erro
"%ISCC%" "/DProjectRoot=%PROJETO%" "/DProductVersion=%VERSAO%" "DPrint.iss"
if errorlevel 1 goto erro
if not exist "dist\Instalador_DPrint.exe" goto erro

echo.
echo Instalador criado em:
echo %PROJETO%\dist\Instalador_DPrint.exe
popd
pause
exit /b 0

:erro_inno
echo Inno Setup 6 nao encontrado. Instale o Inno Setup 6 ou adicione ISCC.exe ao PATH.
goto erro

:erro
echo.
echo Nao foi possivel gerar o instalador. Confira os arquivos e mensagens acima.
popd
pause
exit /b 1

:erro_pasta
echo Pasta do projeto nao encontrada: "%PROJETO%"
pause
exit /b 1
