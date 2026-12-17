# Instalação do DPrint

O instalador deixa o aplicativo e o Ghostscript no computador de cada operador. O EXE do DPrint já contém o Python, suas bibliotecas e o `tkinterdnd2`, então os computadores da produção não precisam instalar Python.

## Preparar no computador de desenvolvimento

Salve os arquivos BAT, `VERSAO_DPRINT.txt` e o script `.iss` na raiz do repositório Git. Os BATs usam a própria pasta deles como raiz do projeto.

A pasta `ghostscript` precisa manter a estrutura completa do Ghostscript, incluindo `bin`, `lib` e `Resource` quando existirem. A pasta do projeto deve conter `DPrint.py`, `Abrir_DPrint.py`, `DPrint.ico`, `DPrint.png`, `DPrint.iss`, essa pasta `ghostscript` e a pasta `tkinterdnd2`. O computador de desenvolvimento precisa ter PyInstaller e Inno Setup 6.

1. Para uma atualização com versão incrementada e envio do código ao GitHub, execute `Publicar_DPrint_GitHub.bat`. Ele permite manter a versão atual na publicação inicial ou escolher correção (patch), funcionalidade (minor) ou nova versão principal (major), atualiza `VERSAO_DPRINT.txt`, gera o EXE, publica na pasta de rede e envia os arquivos do DPrint ao branch atual do remote `origin`. O commit inclui as alterações do repositório e ignora artefatos de build, Ghostscript, executáveis e arquivos de dados locais. O EXE gerado não é enviado ao GitHub.
2. Para criar ou atualizar o instalador de distribuição, execute `Gerar_Instalador_DPrint.bat`. O nome gerado é sempre `Instalador_DPrint.exe`; o número da versão fica nos metadados do instalador.
3. Entregue o instalador aos operadores e execute-o em cada computador. O programa fica em `%LOCALAPPDATA%\Programs\DPrint`.

## Atualizações

Os atalhos do menu Iniciar e, se selecionado, da Área de Trabalho apontam para `Abrir_DPrint.exe` instalado localmente. O lançador confere `Q:\___LISTA DE PRIORIDADES\GUILHERME\DPrint`, copia a versão mais nova para o computador e inicia o DPrint local. Enquanto o DPrint estiver aberto, ele confere atualizações periodicamente e reinicia na nova versão quando os trabalhos ativos terminarem.

Para publicar uma atualização, use `Publicar_DPrint_GitHub.bat` no clone local do repositório, com GitHub configurado como `origin` e autenticação ativa. Cada EXE continua com nome próprio baseado em data/hora; a versão SemVer (por exemplo, `0.16.0`) é controlada em `VERSAO_DPRINT.txt`. O EXE vai para a rede, não ao repositório GitHub.

## Dependências incluídas

- O EXE `--onefile` incorpora o runtime Python e as bibliotecas Python usadas pelo aplicativo. O build também inclui os arquivos do `tkinterdnd2` e os recursos visuais.
- O Inno Setup instala a pasta completa `ghostscript` junto ao aplicativo. O DPrint procura o Ghostscript nessa instalação.
- O banco central e os recursos da produção continuam nas pastas compartilhadas já configuradas no código.

O conteúdo de `ghostscript` é redistribuído dentro do instalador. Confirme que a licença aplicável permite essa distribuição no ambiente da empresa e mantenha os avisos/licenças que acompanham a pasta.
