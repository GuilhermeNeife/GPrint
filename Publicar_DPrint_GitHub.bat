@echo off
setlocal EnableExtensions
set "PROJETO=%~dp0"
set "VERSAO_ANTERIOR="
set "VERSAO_NOVA="
set "BRANCH="
set "REMOTE="
pushd "%PROJETO%" || goto erro_pasta

git rev-parse --is-inside-work-tree >nul
if errorlevel 1 goto erro_repo
for /f "delims=" %%B in ('git branch --show-current') do set "BRANCH=%%B"
if not defined BRANCH goto erro_branch

git remote get-url origin >nul 2>&1
if not errorlevel 1 set "REMOTE=origin"
if not defined REMOTE for /f "delims=" %%R in ('git remote') do if not defined REMOTE set "REMOTE=%%R"
if not defined REMOTE goto erro_remoto
git diff --cached --quiet
if errorlevel 1 goto erro_stage

echo Destino Git: %REMOTE% / %BRANCH%

if not exist "VERSAO_DPRINT.txt" goto erro_versao
for /f "usebackq delims=" %%V in ("VERSAO_DPRINT.txt") do if not defined VERSAO_ANTERIOR set "VERSAO_ANTERIOR=%%V"
if not defined VERSAO_ANTERIOR goto erro_versao

echo.
if defined DPRINT_VERSAO_INTERFACE goto aplicar_incremento
echo Versao atual: %VERSAO_ANTERIOR%
echo 1 - Manter a versao atual (ideal para publicar a base 0.16.0)
echo 2 - Correcao: aumenta PATCH (ex.: 0.16.0 para 0.16.1)
echo 3 - Funcionalidade: aumenta MINOR e zera PATCH (ex.: 0.16.0 para 0.17.0)
echo 4 - Nova versao principal: aumenta MAJOR e zera os demais (ex.: 0.16.0 para 1.0.0)
choice /c 1234 /n /m "Escolha o tipo de versao: "
if errorlevel 4 goto escolher_major
if errorlevel 3 goto escolher_minor
if errorlevel 2 goto escolher_patch
if errorlevel 1 goto manter_versao
goto erro_versao

:escolher_major
set "DPRINT_BUMP=major"
goto aplicar_incremento

:escolher_minor
set "DPRINT_BUMP=minor"
goto aplicar_incremento

:escolher_patch
set "DPRINT_BUMP=patch"
goto aplicar_incremento

:manter_versao
set "DPRINT_BUMP=keep"

:aplicar_incremento
powershell.exe -NoProfile -Command "$p=Join-Path $env:PROJETO 'VERSAO_DPRINT.txt'; $v=(Get-Content -Raw $p).Trim(); if($v -notmatch '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$'){exit 2}; $a=[int]$Matches[1]; $b=[int]$Matches[2]; $c=[int]$Matches[3]; if($env:DPRINT_VERSAO_INTERFACE){$n=$env:DPRINT_VERSAO_INTERFACE; if($n -notmatch '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'){exit 2}; [IO.File]::WriteAllText($p,$n+[Environment]::NewLine,[Text.Encoding]::ASCII); exit 0}; if($env:DPRINT_BUMP -eq 'patch'){$c++} elseif($env:DPRINT_BUMP -eq 'minor'){$b++;$c=0} elseif($env:DPRINT_BUMP -eq 'major'){$a++;$b=0;$c=0} elseif($env:DPRINT_BUMP -ne 'keep'){exit 3}; $n=('{0}.{1}.{2}' -f $a,$b,$c); [IO.File]::WriteAllText($p,$n+[Environment]::NewLine,[Text.Encoding]::ASCII)"
if errorlevel 1 goto erro_versao
set /p "VERSAO_NOVA="<"VERSAO_DPRINT.txt"
if not defined VERSAO_NOVA goto erro_versao

echo Publicando DPrint %VERSAO_NOVA%...
call "Gerar_DPrint.bat" /nopause
if errorlevel 1 goto restaurar_versao

git rev-parse --is-inside-work-tree >nul
if errorlevel 1 goto erro_repo
for /f "delims=" %%B in ('git branch --show-current') do set "BRANCH=%%B"
if not defined BRANCH goto erro_branch

git add -A -- . ":(exclude)dist/**" ":(exclude)build/**" ":(exclude)ghostscript/**" ":(exclude)GPrint backup/**" ":(exclude)**/*.exe" ":(exclude)**/*.db" ":(exclude)**/*.sqlite" ":(exclude)**/*.sqlite3" ":(exclude)**/*.pyc" ":(exclude)**/__pycache__/**" ":(exclude)**/*.spec" ":(exclude)**/*.pdf" ":(exclude)**/*.log" ":(exclude)**/.env*" ":(exclude)DPrint_Instalador_Pacote.zip"
if errorlevel 1 goto erro_repo

git commit -m "DPrint %VERSAO_NOVA%"
if errorlevel 1 goto erro_commit

git push -u "%REMOTE%" "%BRANCH%"
if errorlevel 1 goto erro_push

echo.
echo DPrint %VERSAO_NOVA% foi gerado, publicado na rede e enviado ao GitHub.
popd
if not defined DPRINT_VERSAO_INTERFACE pause
exit /b 0

:restaurar_versao
powershell.exe -NoProfile -Command "[IO.File]::WriteAllText((Join-Path $env:PROJETO 'VERSAO_DPRINT.txt'), '%VERSAO_ANTERIOR%' + [Environment]::NewLine, [Text.Encoding]::ASCII)"
goto erro

:erro_versao
echo Nao consegui ler ou atualizar VERSAO_DPRINT.txt. Use o formato MAJOR.MINOR.PATCH, por exemplo 0.16.0.
goto erro

:erro_repo
echo O Git nao reconheceu esta pasta como repositorio. Confirme que o Git esta instalado e abra o BAT dentro do clone.
goto erro

:erro_remoto
echo A pasta .git existe, mas nao ha nenhum remote configurado para enviar o codigo.
echo No CMD, na pasta do projeto, rode: git remote -v
echo Se nao aparecer nenhum remote, configure o endereco do repositorio GitHub como remote origin.
goto erro

:erro_branch
echo Nao consegui identificar a branch atual do Git.
goto erro

:erro_stage
echo Ha arquivos ja preparados no Git. Faca o commit deles manualmente antes de publicar o DPrint.
goto erro

:erro_commit
echo O EXE ja foi publicado na rede, mas o commit falhou. Confira git status e tente novamente.
goto erro

:erro_push
echo O EXE ja foi publicado na rede, mas o push ao GitHub falhou.
echo Confira sua conexao, autenticacao Git e o remote origin; depois faca o push manualmente.
goto erro

:erro_pasta
echo Pasta do projeto nao encontrada: "%PROJETO%"
if not defined DPRINT_VERSAO_INTERFACE pause
exit /b 1

:erro
echo.
echo Publicacao interrompida.
popd
if not defined DPRINT_VERSAO_INTERFACE pause
exit /b 1
