@echo off
setlocal
set "PROJETO=%~dp0"
set "PUBLICACAO=Q:\___LISTA DE PRIORIDADES\GUILHERME\DPrint"
set "PYTHON=C:\Users\gneife\AppData\Local\Microsoft\WindowsApps\python3.12.exe"
pushd "%PROJETO%" || goto erro_pasta

for %%F in ("DPrint.py" "DPrint.ico" "Abrir_DPrint.py" "VERSAO_DPRINT.txt" "tkinterdnd2\.") do (
    if not exist "%%~F" (
        echo Arquivo ou pasta nao encontrado: %%~F
        goto erro
    )
)

set "LOGO_ARG="
if exist "DPrint.png" set LOGO_ARG=--add-data "DPrint.png;."

set "VERSAO="
for /f %%V in ('powershell.exe -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss_fff"') do set "VERSAO=%%V"
if not defined VERSAO goto erro
set "NOME=DPrint_%VERSAO%"
echo Gerando %NOME%.exe...

"%PYTHON%" -m PyInstaller --onefile --windowed ^
    --name "%NOME%" ^
    --icon="DPrint.ico" ^
    --add-data "DPrint.ico;." ^
    --add-data "VERSAO_DPRINT.txt;." ^
    %LOGO_ARG% ^
    --exclude-module tensorflow ^
    --exclude-module keras ^
    --exclude-module tensorboard ^
    --exclude-module tensorflow_intel ^
    --hidden-import=tkinterdnd2 ^
    --add-data "tkinterdnd2;tkinterdnd2" ^
    "DPrint.py"
if errorlevel 1 goto erro
if not exist "dist\%NOME%.exe" goto erro

set "CRIAR_LANCADOR=0"
if not exist "dist\Abrir_DPrint.exe" set "CRIAR_LANCADOR=1"
if "%CRIAR_LANCADOR%"=="1" (
    echo Gerando o lancador local Abrir_DPrint.exe...
    "%PYTHON%" -m PyInstaller --onefile --windowed ^
        --name "Abrir_DPrint" ^
        --icon="DPrint.ico" ^
        --add-data "DPrint.ico;." ^
        %LOGO_ARG% ^
        "Abrir_DPrint.py"
    if errorlevel 1 goto erro
    if not exist "dist\Abrir_DPrint.exe" goto erro
)

set "DPRINT_SCRIPT=%~f0"
echo Publicando %NOME%.exe na rede...
powershell.exe -NoProfile -Command "& ([scriptblock]::Create(([IO.File]::ReadAllText($env:DPRINT_SCRIPT) -split '(?m)^# POWERSHELL\r?$', 2)[1]))"
if errorlevel 1 goto erro
popd
if /i "%~1"=="/nopause" exit /b 0
pause
exit /b 0

:erro
echo.
echo A compilacao ou a publicacao falhou. Confira a mensagem acima.
popd
if /i "%~1"=="/nopause" exit /b 1
pause
exit /b 1

:erro_pasta
echo Pasta do projeto nao encontrada: "%PROJETO%"
pause
exit /b 1

# POWERSHELL
$ErrorActionPreference = 'Stop'
$arquivo = $env:NOME + '.exe'
$origem = Join-Path (Join-Path $env:PROJETO 'dist') $arquivo
$temporario = $null
$manifestoTmp = $null
try {
    [void][IO.Directory]::CreateDirectory($env:PUBLICACAO)
    $destino = Join-Path $env:PUBLICACAO $arquivo
    $temporario = $destino + '.' + [Guid]::NewGuid().ToString('N') + '.part'
    [IO.File]::Copy($origem, $temporario)
    [IO.File]::Move($temporario, $destino)
    $manifesto = Join-Path $env:PUBLICACAO 'DPrint_atual.txt'
    $manifestoTmp = $manifesto + '.' + [Guid]::NewGuid().ToString('N') + '.part'
    [IO.File]::WriteAllText($manifestoTmp, $arquivo, [Text.Encoding]::ASCII)
    if ([IO.File]::Exists($manifesto)) {
        [IO.File]::Replace($manifestoTmp, $manifesto, [System.Management.Automation.Language.NullString]::Value)
    } else {
        [IO.File]::Move($manifestoTmp, $manifesto)
    }
    Get-ChildItem -LiteralPath $env:PUBLICACAO -File -Filter 'DPrint_*.exe' |
        Where-Object { $_.Name -ne $arquivo } | ForEach-Object {
            try { [IO.File]::Delete($_.FullName) }
            catch { Write-Warning "Versao antiga na rede mantida: $($_.Name)" }
        }
    Write-Host "Versao publicada: $destino"
    Write-Host "EXE mantido em dist para compilar o instalador: $origem"
    Get-ChildItem -LiteralPath (Join-Path $env:PROJETO 'dist') -File -Filter 'DPrint_*.exe' |
        Where-Object { $_.Name -ne $arquivo } | ForEach-Object {
            try { [IO.File]::Delete($_.FullName) }
            catch { Write-Warning "Versao antiga local mantida: $($_.FullName)" }
        }
} catch {
    Write-Host $_.Exception.Message
    Write-Host "Se compilado, o EXE permanece em $origem"
    exit 1
} finally {
    if ($temporario -and [IO.File]::Exists($temporario)) {
        try { [IO.File]::Delete($temporario) } catch {}
    }
    if ($manifestoTmp -and [IO.File]::Exists($manifestoTmp)) {
        try { [IO.File]::Delete($manifestoTmp) } catch {}
    }
}
