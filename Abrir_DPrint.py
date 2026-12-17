"""Lançador do DPrint para Windows. Publique o EXE ao lado das versões do DPrint."""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk


PADRAO = re.compile(r"DPrint_(\d{8})_(\d{6})_(\d{3})\.exe", re.IGNORECASE)
PASTA_LOCAL = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
PASTA_REDE = Path(r"Q:\___LISTA DE PRIORIDADES\GUILHERME\DPrint")
ESTADO = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DPrint" / "versao_notificada.txt"
MANIFESTO = "DPrint_atual.txt"


def listar_versoes(pasta):
    versoes = [p for p in pasta.glob("DPrint_*.exe") if PADRAO.fullmatch(p.name) and p.is_file()]
    return sorted(versoes, key=lambda p: PADRAO.fullmatch(p.name).groups(), reverse=True)


def versao_remota_atual(pasta):
    """Lê o manifesto rápido; lista EXEs antigos como compatibilidade."""
    try:
        nome = (pasta / MANIFESTO).read_text(encoding="utf-8-sig").strip()
        if Path(nome).name == nome and PADRAO.fullmatch(nome):
            executavel = pasta / nome
            if executavel.is_file():
                return executavel
    except OSError:
        pass
    versoes = listar_versoes(pasta)
    return versoes[0] if versoes else None


def copiar_versao(origem, pasta_destino):
    """Copia a versão da rede para o computador e publica o arquivo localmente."""
    pasta_destino.mkdir(parents=True, exist_ok=True)
    destino = pasta_destino / origem.name
    tamanho_origem = origem.stat().st_size
    if destino.is_file() and destino.stat().st_size == tamanho_origem:
        return destino
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(dir=pasta_destino, prefix=origem.name + ".",
                                         suffix=".part", delete=False) as arquivo:
            temporario = Path(arquivo.name)
        shutil.copyfile(origem, temporario)
        if temporario.stat().st_size != tamanho_origem:
            raise OSError("A cópia da atualização ficou incompleta. Tente novamente.")
        os.replace(temporario, destino)
        return destino
    finally:
        if temporario is not None:
            temporario.unlink(missing_ok=True)


def proteger_executavel(arquivo):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    abrir = kernel.CreateFileW
    abrir.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                      wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    abrir.restype = wintypes.HANDLE
    fechar = kernel.CloseHandle
    fechar.argtypes = (wintypes.HANDLE,)
    fechar.restype = wintypes.BOOL
    # Acesso somente para leitura, compartilhando leitura e sem compartilhar exclusão.
    handle = abrir(str(arquivo), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle, fechar


def limpar_antigas(versoes):
    ocupadas, indisponiveis = [], []
    for antiga in versoes:
        try:
            antiga.unlink(missing_ok=True)
        except OSError as erro:
            if getattr(erro, "winerror", None) in (32, 33, 1224):
                ocupadas.append(antiga.name)
            else:
                indisponiveis.append(antiga.name)
    return ocupadas, indisponiveis


def memorizar_versao(versao):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=ESTADO.parent,
                                         delete=False) as arquivo:
            temporario = Path(arquivo.name)
            arquivo.write(versao)
        temporario.replace(ESTADO)
    finally:
        if temporario:
            temporario.unlink(missing_ok=True)


def janelas_dprint():
    """Identifica janelas principais já visíveis no desktop desta estação."""
    user32 = ctypes.WinDLL("user32")
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback, wintypes.LPARAM)
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    encontradas = set()

    @callback
    def visitar(handle, _dados):
        if user32.IsWindowVisible(handle):
            titulo = ctypes.create_unicode_buffer(32)
            user32.GetWindowTextW(handle, titulo, len(titulo))
            if titulo.value == "DPrint" or titulo.value.startswith("DPrint V"):
                encontradas.add(handle)
        return True

    user32.EnumWindows(visitar, 0)
    return encontradas


def main():
    janela = tk.Tk()
    janela.withdraw()
    janela.title("Iniciando DPrint")
    janela.resizable(False, False)
    janela.configure(bg="#111a2c")
    quadro = tk.Frame(janela, bg="#111a2c", padx=32, pady=26)
    quadro.pack(fill="both", expand=True)
    recursos = Path(getattr(sys, "_MEIPASS", PASTA_LOCAL))
    for pasta in dict.fromkeys((recursos, PASTA_LOCAL)):
        try:
            janela.iconbitmap(default=str(pasta / "DPrint.ico"))
            break
        except tk.TclError:
            continue
    logo = None
    for pasta in dict.fromkeys((recursos, PASTA_LOCAL)):
        try:
            imagem = tk.PhotoImage(file=str(pasta / "DPrint.png"))
            escala = max(1, (max(imagem.width(), imagem.height()) + 159) // 160)
            logo = imagem.subsample(escala, escala)
            break
        except tk.TclError:
            continue
    if logo:
        tk.Label(quadro, image=logo, bg="#111a2c").pack(pady=(0, 12))
    tk.Label(quadro, text="DPrint", bg="#111a2c", fg="#f5f7fb",
             font=("Segoe UI", 24, "bold")).pack()
    destaque = tk.StringVar(value="Verificando versões")
    status = tk.StringVar(value="Consultando a pasta de versões na rede…")
    aviso = tk.StringVar()
    tk.Label(quadro, textvariable=destaque, bg="#111a2c", fg="#8ec5ff",
             font=("Segoe UI", 13, "bold")).pack(pady=(10, 0))
    tk.Label(quadro, textvariable=status, bg="#111a2c", fg="#e1e8f4",
             font=("Segoe UI", 10), wraplength=405, justify="center").pack(pady=8)
    barra = ttk.Progressbar(quadro, mode="indeterminate", length=390)
    barra.pack(pady=(5, 12))
    tk.Label(quadro, textvariable=aviso, bg="#111a2c", fg="#ffc879",
             font=("Segoe UI", 9), wraplength=405, justify="center").pack()

    janela.update_idletasks()
    largura, altura = 500, max(340, janela.winfo_reqheight() + 48)
    x = max(0, (janela.winfo_screenwidth() - largura) // 2)
    y = max(0, (janela.winfo_screenheight() - altura) // 2)
    janela.geometry(f"{largura}x{altura}+{x}+{y}")
    janela.attributes("-topmost", True)
    janela.deiconify()
    barra.start(12)
    eventos = queue.SimpleQueue()

    def abrir():
        protecao = None
        processo = None
        try:
            if sys.platform != "win32":
                raise OSError("Execute o lançador no Windows.")
            atual = None
            for tentativa in range(3):
                versoes_locais = listar_versoes(PASTA_LOCAL)
                local_atual = versoes_locais[0] if versoes_locais else None
                consulta = queue.Queue(maxsize=1)

                def consultar(resultado):
                    try:
                        resultado.put(versao_remota_atual(PASTA_REDE))
                    except (OSError, UnicodeError):
                        resultado.put(None)

                threading.Thread(target=consultar, args=(consulta,), daemon=True).start()
                try:
                    remota_atual = consulta.get(timeout=1 if local_atual else 15)
                except queue.Empty:
                    remota_atual = None

                if remota_atual and (local_atual is None or
                        PADRAO.fullmatch(remota_atual.name).groups() > PADRAO.fullmatch(local_atual.name).groups()):
                    eventos.put(("copiando", remota_atual.name))
                    try:
                        atual = copiar_versao(remota_atual, PASTA_LOCAL)
                    except OSError:
                        if local_atual is None:
                            raise
                        atual = local_atual
                        eventos.put(("aviso", "A atualização não pôde ser copiada. Abrindo a versão instalada."))
                elif local_atual:
                    atual = local_atual
                else:
                    raise OSError(
                        f"Não foi encontrada uma versão do DPrint na rede ({PASTA_REDE}) "
                        f"nem no computador ({PASTA_LOCAL})."
                    )

                try:
                    protecao = proteger_executavel(atual)
                    break
                except OSError as erro:
                    if tentativa == 2 or getattr(erro, "winerror", None) not in (2, 3, 32):
                        raise

            try:
                anterior = ESTADO.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                anterior = ""
            nova = anterior != atual.name
            eventos.put(("versao", atual.name, nova))

            versoes_locais = listar_versoes(PASTA_LOCAL)
            antigas = [arquivo for arquivo in versoes_locais if arquivo != atual]
            ocupadas, indisponiveis = limpar_antigas(antigas)
            if ocupadas:
                eventos.put(("aviso", "Uma versão anterior ainda está em uso por outro processo deste computador."))
            elif indisponiveis:
                eventos.put(("aviso", "Algumas versões antigas não puderam ser removidas."))

            anteriores = janelas_dprint()
            ambiente = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
            processo = subprocess.Popen([str(atual)], cwd=PASTA_LOCAL, env=ambiente)
            inicio = time.monotonic()
            janela_visivel = False
            while processo.poll() is None:
                decorrido = time.monotonic() - inicio
                janela_visivel = janela_visivel or bool(janelas_dprint() - anteriores)
                if janela_visivel or decorrido >= 40:
                    break
                time.sleep(0.2)

            if processo.poll() is not None and not janela_visivel:
                raise OSError(f"O DPrint encerrou durante a abertura (código {processo.returncode}).")
            if nova and janela_visivel:
                try:
                    memorizar_versao(atual.name)
                except OSError:
                    pass
            eventos.put(("ocultar",))
            processo.wait()
        except OSError as erro:
            eventos.put(("erro", str(erro)))
        finally:
            if processo is not None and processo.poll() is None:
                processo.wait()
            if protecao:
                handle, fechar = protecao
                fechar(handle)
            eventos.put(("fim",))

    def atualizar():
        try:
            while True:
                evento, *dados = eventos.get_nowait()
                if evento == "copiando":
                    destaque.set("Preparando atualização")
                    status.set(f"Copiando {dados[0]} para este computador…")
                elif evento == "versao":
                    nome, nova = dados
                    destaque.set("Nova versão instalada" if nova else "Versão pronta")
                    status.set(f"{nome}\nIniciando o DPrint…")
                elif evento == "aviso":
                    aviso.set(dados[0])
                elif evento == "ocultar":
                    barra.stop()
                    janela.withdraw()
                elif evento == "erro":
                    barra.stop()
                    janela.deiconify()
                    messagebox.showerror("DPrint · Falha ao abrir", dados[0], parent=janela)
                elif evento == "fim":
                    janela.destroy()
                    return
        except queue.Empty:
            janela.after(100, atualizar)

    # O lançador protege o EXE local enquanto ele roda, inclusive após ocultar a tela.
    janela.protocol("WM_DELETE_WINDOW", janela.withdraw)
    janela.after(100, atualizar)
    threading.Thread(target=abrir, daemon=False).start()
    janela.mainloop()


if __name__ == "__main__":
    main()
