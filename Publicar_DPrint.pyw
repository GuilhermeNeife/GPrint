"""Painel de publicação para a máquina de desenvolvimento."""
import locale
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk

PASTA = Path(__file__).resolve().parent
FORMATO = r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'


def versao_atual():
    try:
        return (PASTA / 'VERSAO_DPRINT.txt').read_text(encoding='utf-8-sig').strip()
    except OSError:
        return ''


def main():
    janela = tk.Tk()
    janela.title('DPrint | Publicar versão')
    janela.geometry('760x480')
    janela.minsize(600, 420)
    painel = ttk.Frame(janela, padding=20)
    painel.pack(fill='both', expand=True)
    ttk.Label(painel, text='Publicar DPrint', font=('Segoe UI', 19, 'bold')).pack(anchor='w')
    atual = tk.StringVar(value=versao_atual())
    ttk.Label(painel, textvariable=atual, font=('Segoe UI', 11)).pack(anchor='w', pady=(4, 12))
    destino = tk.StringVar()
    ttk.Label(painel, textvariable=destino, wraplength=600).pack(anchor='w')
    ttk.Label(painel, text='Versão para publicar').pack(anchor='w', pady=(12, 4))
    nova = tk.StringVar(value=atual.get())
    controles = ttk.Frame(painel)
    controles.pack(fill='x')
    entrada = ttk.Entry(controles, textvariable=nova, width=14)
    entrada.pack(side='left', padx=(0, 8))

    def sugerir(indice):
        valor = re.fullmatch(FORMATO, atual.get())
        if not valor:
            return
        partes = list(map(int, valor.groups()))
        partes[indice] += 1
        partes[indice + 1:] = [0] * (2 - indice)
        nova.set('.'.join(map(str, partes)))

    botoes = [entrada]
    for indice, rotulo in ((2, 'Correção'), (1, 'Funcionalidade'), (0, 'Principal')):
        botao = ttk.Button(controles, text=rotulo, command=lambda i=indice: sugerir(i))
        botao.pack(side='left', padx=3)
        botoes.append(botao)

    log = tk.Text(painel, height=10, wrap='word', state='disabled')
    log.pack(fill='both', expand=True, pady=12)
    eventos = queue.SimpleQueue()
    ocupado = False

    def executar(versao):
        ambiente = dict(os.environ, DPRINT_VERSAO_INTERFACE=versao)
        try:
            with subprocess.Popen(
                ['cmd.exe', '/d', '/c', 'Publicar_DPrint_GitHub.bat'],
                cwd=PASTA, env=ambiente, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True,
                encoding=locale.getpreferredencoding(False), errors='replace',
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as processo:
                for linha in processo.stdout:
                    eventos.put(('log', linha))
                eventos.put(('fim', processo.wait()))
        except OSError as erro:
            eventos.put(('log', f'{erro}\n'))
            eventos.put(('fim', 1))

    def publicar():
        nonlocal ocupado
        versao = nova.get().strip()
        if not re.fullmatch(FORMATO, versao):
            messagebox.showerror('Versão inválida', 'Use três números, como 0.16.0.', parent=janela)
            return
        ocupado = True
        for widget in botoes:
            widget.configure(state='disabled')
        estado.set('Publicação em andamento…')
        threading.Thread(target=executar, args=(versao,), daemon=True).start()

    rodape = ttk.Frame(painel)
    rodape.pack(fill='x')
    estado = tk.StringVar(value='Pronto')
    ttk.Label(rodape, textvariable=estado).pack(side='left')
    publicar_botao = ttk.Button(rodape, text='Gerar e publicar', command=publicar)
    publicar_botao.pack(side='right')
    botoes.append(publicar_botao)

    def atualizar():
        nonlocal ocupado
        while not eventos.empty():
            tipo, valor = eventos.get()
            if tipo == 'log':
                log.configure(state='normal')
                log.insert('end', valor)
                log.see('end')
                log.configure(state='disabled')
            elif tipo == 'destino':
                destino.set(valor)
            else:
                ocupado = False
                atual.set(versao_atual())
                estado.set('Publicado' if valor == 0 else 'Falha na publicação. Confira o log.')
                for widget in botoes:
                    widget.configure(state='normal')
        janela.after(100, atualizar)

    def consultar_destino():
        try:
            resultado = subprocess.check_output(
                ['git', 'remote', 'get-url', '--push', 'origin'], cwd=PASTA,
                text=True, stderr=subprocess.DEVNULL, timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            resultado = 'Consulte o destino Git no log da publicação'
        eventos.put(('destino', resultado))

    def fechar():
        if ocupado:
            estado.set('Aguarde a publicação terminar para fechar.')
        else:
            janela.destroy()

    janela.protocol('WM_DELETE_WINDOW', fechar)
    threading.Thread(target=consultar_destino, daemon=True).start()
    atualizar()
    janela.mainloop()


if __name__ == '__main__':
    main()
