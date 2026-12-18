from builtins import super
import os
import ntpath
from pathlib import Path
import sys
import multiprocessing

from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeout
import shutil
import glob
import time
import math
import json
import queue
import tempfile
import subprocess
import threading
import logging
import io
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, END, colorchooser
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from ttkbootstrap.style import Style
from tkinterdnd2 import DND_FILES, TkinterDnD
from datetime import datetime, timedelta, date
from typing import List
import pymupdf as fitz
from pikepdf import Pdf, Rectangle
from reportlab.lib.pagesizes import A3, A4
from reportlab.pdfgen import canvas
from PIL import Image
import re
import sqlite3
import openpyxl
from openpyxl import Workbook, load_workbook
import uuid
from openpyxl.utils import get_column_letter
import random
import ctypes
import ipaddress
import hmac
import hashlib
import unicodedata
from dataclasses import dataclass, replace
from functools import wraps
from contextlib import closing, suppress
from tkinter import simpledialog

# ============================================================================
# DPRINT - CONFIGURACAO CENTRAL DA PRODUCAO
# Ajuste este diretório para localizar todos os bancos centrais da instalação.
# Nao crie a pasta da rede automaticamente se o servidor estiver offline.
# ============================================================================
DPRINT_PUBLICACAO = r"Q:\___LISTA DE PRIORIDADES\GUILHERME\DPrint"
DPRINT_DIRETORIO_DADOS = r"\\192.168.200.253\producao\____REPOSITORIO GERAL POD\UICLAP\LOGS"
DPRINT_BANCO_HISTORICO = os.path.join(DPRINT_DIRETORIO_DADOS, "impressoes.db")
DPRINT_BANCO_EQUIPAMENTOS = os.path.join(DPRINT_DIRETORIO_DADOS, "equipamentos.db")
DPRINT_BANCO_ACESSOS = os.path.join(DPRINT_DIRETORIO_DADOS, "ACESSOS", "acessos.db")


def dprint_localizar_ghostscript():
    """Procura o Ghostscript instalado junto ao DPrint ou no Windows."""
    for nome in ("gswin64c", "gswin32c", "gs"):
        encontrado = shutil.which(nome)
        if encontrado:
            return encontrado

    raizes = []
    if getattr(sys, "frozen", False):
        raizes.append(Path(sys.executable).resolve().parent)
    else:
        raizes.append(Path(__file__).resolve().parent)
    pasta_meipass = getattr(sys, "_MEIPASS", None)
    if pasta_meipass:
        raizes.append(Path(pasta_meipass))

    candidatos = [Path(r"C:\Ghostscript\gswin64c.exe"), Path(r"C:\Ghostscript\bin\gswin64c.exe")]
    for raiz in dict.fromkeys(raizes):
        pasta_gs = raiz / "ghostscript"
        candidatos.extend((pasta_gs / "bin" / "gswin64c.exe", pasta_gs / "bin" / "gswin32c.exe",
                           pasta_gs / "gswin64c.exe", pasta_gs / "gswin32c.exe"))
        for padrao in ("gswin64c.exe", "gswin32c.exe"):
            candidatos.extend(Path(c) for c in glob.glob(str(pasta_gs / "**" / padrao), recursive=True))
    for pasta in (Path(r"C:\Program Files\gs"), Path(r"C:\Program Files (x86)\gs")):
        candidatos.extend(Path(c) for padrao in ("gswin64c.exe", "gswin32c.exe")
                           for c in glob.glob(str(pasta / "gs*" / "bin" / padrao)))
    return next((str(c) for c in candidatos if c.is_file()), None)


def dprint_configurar_ghostscript():
    caminho = dprint_localizar_ghostscript()
    if not caminho:
        return None
    binario = Path(caminho).resolve()
    raiz = binario.parent.parent if binario.parent.name.lower() == "bin" else binario.parent
    diretorios = [raiz / "lib", raiz / "Resource", raiz / "Resource" / "Init",
                  raiz / "Resource" / "Font", raiz / "Resource" / "CMap"]
    caminhos = [str(p) for p in diretorios if p.is_dir()]
    caminhos.extend(p for p in os.environ.get("GS_LIB", "").split(os.pathsep)
                    if p and p not in caminhos)
    if caminhos:
        os.environ["GS_LIB"] = os.pathsep.join(caminhos)
    return caminho


DPRINT_GHOSTSCRIPT = dprint_configurar_ghostscript()
# ============================================================================
# DPRINT - BASE DO REFAZER (perdas e resultados), SEM ALTERAR MONTAGEM OU LPR
# Banco local por estacao para durabilidade + sincronizacao em lote para rede.
# ============================================================================
DPRINT_BANCO_REFAZER = os.path.join(DPRINT_DIRETORIO_DADOS, 'refazer.db')
DPRINT_REFAZER_LOCAL = os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
    'GPrint', 'refazer_pendente.db'
)

DPRINT_REFAZER_CAMPOS = (
    'id', 'sessao_id', 'criado_em', 'atualizado_em', 'cliente', 'lote',
    'arquivo_original', 'codigo', 'tipo', 'quantidade', 'setor', 'operador',
    'maquina', 'fila_lpr', 'pdf_resultado', 'montagem_status',
    'envio_status', 'erro', 'estacao'
)


def gprint_criar_schema_refazer(conexao, local=False):
    """Schema aditivo: nao modifica equipamentos, filas ou historico de impressao."""
    conexao.execute('''CREATE TABLE IF NOT EXISTS refazer_registros (
        id TEXT PRIMARY KEY,
        sessao_id TEXT NOT NULL,
        criado_em TEXT NOT NULL,
        atualizado_em TEXT NOT NULL,
        cliente TEXT NOT NULL,
        lote TEXT NOT NULL,
        arquivo_original TEXT NOT NULL,
        codigo TEXT,
        tipo TEXT NOT NULL CHECK(tipo IN ('CAPA','MIOLO')),
        quantidade INTEGER NOT NULL DEFAULT 1 CHECK(quantidade >= 0),
        setor TEXT,
        operador TEXT,
        maquina TEXT,
        fila_lpr TEXT,
        pdf_resultado TEXT,
        montagem_status TEXT NOT NULL DEFAULT 'PENDENTE',
        envio_status TEXT NOT NULL DEFAULT 'PENDENTE',
        erro TEXT NOT NULL DEFAULT '',
        estacao TEXT NOT NULL DEFAULT ''
    )''')
    conexao.execute('''CREATE INDEX IF NOT EXISTS idx_refazer_data
        ON refazer_registros(criado_em)''')
    conexao.execute('''CREATE INDEX IF NOT EXISTS idx_refazer_lote
        ON refazer_registros(lote, tipo)''')
    conexao.execute('''CREATE INDEX IF NOT EXISTS idx_refazer_setor
        ON refazer_registros(setor, operador)''')
    if local:
        conexao.execute('''CREATE TABLE IF NOT EXISTS refazer_sincronizacao (
            registro_id TEXT PRIMARY KEY REFERENCES refazer_registros(id) ON DELETE CASCADE,
            pendente INTEGER NOT NULL DEFAULT 1
        )''')
        conexao.execute('''CREATE INDEX IF NOT EXISTS idx_refazer_pendente
            ON refazer_sincronizacao(pendente)''')


class DPrintRefazerRepositorio:
    """Grava primeiro no computador; envia em lote ao servidor, sem repetir LPR."""
    def __init__(self, central=DPRINT_BANCO_REFAZER, local=DPRINT_REFAZER_LOCAL):
        self.central = central
        self.local = local
        self._mutex = threading.RLock()
        self._preparado = False

    def _conectar_local(self):
        os.makedirs(os.path.dirname(self.local), exist_ok=True)
        con = sqlite3.connect(self.local, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA busy_timeout=15000')
        con.execute('PRAGMA foreign_keys=ON')
        return con

    def preparar_local(self):
        with self._mutex:
            if not self._preparado:
                with self._conectar_local() as con:
                    gprint_criar_schema_refazer(con, local=True)
                self._preparado = True

    def registrar(self, **dados):
        """INSERT/UPDATE duravel; nao acessa a rede durante a montagem."""
        self.preparar_local()
        dados.setdefault('id', str(uuid.uuid4()))
        agora = datetime.now().isoformat(timespec='microseconds')
        colunas = DPRINT_REFAZER_CAMPOS
        placeholders = ', '.join('?' for _ in colunas)
        updates = ', '.join(f'{col}=excluded.{col}' for col in colunas if col != 'id')
        sql = (f"INSERT INTO refazer_registros ({', '.join(colunas)}) "
               f"VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}")
        with self._mutex:
            with self._conectar_local() as con:
                antigo = con.execute('SELECT * FROM refazer_registros WHERE id=?',
                                     (dados['id'],)).fetchone()
                if antigo is not None:
                    completo = dict(antigo)
                else:
                    completo = {
                        'sessao_id': str(uuid.uuid4()), 'criado_em': agora,
                        'cliente': '', 'lote': '', 'arquivo_original': '',
                        'tipo': 'MIOLO', 'quantidade': 1,
                        'montagem_status': 'PENDENTE', 'envio_status': 'PENDENTE',
                        'erro': '', 'estacao': socket.gethostname()
                    }
                completo.update(dados)
                completo['atualizado_em'] = agora
                con.execute(sql, tuple(completo.get(col) for col in colunas))
                con.execute('''INSERT INTO refazer_sincronizacao(registro_id, pendente)
                    VALUES(?, 1) ON CONFLICT(registro_id) DO UPDATE SET pendente=1''',
                    (dados['id'],))
        return dados['id']

    def sincronizar(self, tamanho_lote=200):
        """Idempotente por UUID; DB central nunca recebe dois registros iguais."""
        self.preparar_local()
        with self._mutex:
            if not os.path.isdir(os.path.dirname(self.central)):
                return 0, 'Pasta de produção indisponível'
            total = 0
            try:
                with self._conectar_local() as local:
                    while True:
                        registros = local.execute('''SELECT r.* FROM refazer_registros r
                            JOIN refazer_sincronizacao s ON s.registro_id=r.id
                            WHERE s.pendente=1 ORDER BY r.criado_em LIMIT ?''',
                            (tamanho_lote,)).fetchall()
                        if not registros:
                            return total, ''
                        colunas = DPRINT_REFAZER_CAMPOS
                        placeholders = ', '.join('?' for _ in colunas)
                        updates = ', '.join(
                            f'{c}=excluded.{c}' for c in colunas if c != 'id')
                        sql = (f"INSERT INTO refazer_registros ({', '.join(colunas)}) "
                               f"VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET "
                               f"{updates} WHERE excluded.atualizado_em >= refazer_registros.atualizado_em")
                        with closing(sqlite3.connect(self.central, timeout=20)) as remoto:
                            remoto.execute('PRAGMA busy_timeout=20000')
                            # Usar rollback journal; nao ativar WAL em arquivo compartilhado.
                            gprint_criar_schema_refazer(remoto, local=False)
                            with remoto:
                                remoto.executemany(sql, [tuple(r[col] for col in colunas)
                                                        for r in registros])
                        # Marcacao separada: reenvio posterior e seguro se o processo cair aqui.
                        with local:
                            local.executemany('''UPDATE refazer_sincronizacao
                                SET pendente=0 WHERE registro_id=?''',
                                [(r['id'],) for r in registros])
                        total += len(registros)
            except (OSError, sqlite3.Error) as exc:
                logging.warning('Refazer: banco central indisponivel para sincronizacao: %s', exc)
                return total, 'Não foi possível atualizar o banco central; registros preservados localmente.'

    def pendentes(self):
        self.preparar_local()
        with self._conectar_local() as con:
            return con.execute('SELECT COUNT(*) FROM refazer_sincronizacao WHERE pendente=1').fetchone()[0]

    def resumo_periodo(self, dias=30):
        """Soma perdas por setor, sem carregar todos os registros na tela."""
        if not os.path.isfile(self.central):
            raise FileNotFoundError('Banco central de retrabalhos indisponivel.')
        inicio = (datetime.now() - timedelta(days=dias)).isoformat()
        with sqlite3.connect(self.central, timeout=10) as con:
            return con.execute('''SELECT setor, COUNT(*), SUM(quantidade),
                SUM(CASE WHEN envio_status='ENVIADO' THEN 1 ELSE 0 END),
                SUM(CASE WHEN envio_status='FALHOU' THEN 1 ELSE 0 END)
                FROM refazer_registros WHERE criado_em >= ?
                GROUP BY setor ORDER BY SUM(quantidade) DESC''', (inicio,)).fetchall()


    def opcoes_historicas_perdas(self):
        if not os.path.isfile(self.central):
            return [], []
        with closing(sqlite3.connect(self.central, timeout=10)) as conexao:
            if not conexao.execute(
                "SELECT 1 FROM sqlite_schema WHERE name='refazer_registros' AND type='table'"
            ).fetchone():
                return [], []
            return tuple(
                [r[0] for r in conexao.execute(
                    f"SELECT DISTINCT {coluna} FROM refazer_registros WHERE TRIM({coluna}) <> ''")]
                for coluna in ('setor', 'operador')
            )

    def resumo_entre_datas(self, data_inicio, data_fim, setor='', operador='', tipo='Todos'):
        """Resumo central por periodo inclusivo, consultado APENAS ao clicar em Buscar.

        Recebe objetos date. Limites sao timestamp ISO em intervalos [inicio, fim+1 dia).
        Mantem os registros antigos e o banco atual sem migrações.
        """
        if not isinstance(data_inicio, date) or not isinstance(data_fim, date):
            raise ValueError('Informe datas validas.')
        if data_inicio > data_fim:
            raise ValueError('A data inicial deve ser anterior ou igual a data final.')
        if not os.path.isfile(self.central):
            raise FileNotFoundError('Banco central de retrabalhos indisponivel.')
        inicio = data_inicio.isoformat() + 'T00:00:00'
        fim_exclusivo = (data_fim + timedelta(days=1)).isoformat() + 'T00:00:00'
        filtros = ['criado_em >= ?', 'criado_em < ?']
        parametros = [inicio, fim_exclusivo]
        if setor.strip():
            filtros.append('TRIM(setor) = ? COLLATE NOCASE')
            parametros.append(setor.strip())
        if operador.strip():
            filtros.append('TRIM(operador) = ? COLLATE NOCASE')
            parametros.append(operador.strip())
        if tipo in ('CAPA', 'MIOLO'):
            filtros.append('tipo = ?')
            parametros.append(tipo)
        where = ' AND '.join(filtros)
        consulta = f"""SELECT setor, COUNT(*) AS arquivos,
            COALESCE(SUM(quantidade), 0) AS unidades,
            COALESCE(SUM(CASE WHEN envio_status='ENVIADO' THEN 1 ELSE 0 END), 0) AS enviados,
            COALESCE(SUM(CASE WHEN envio_status='FALHOU' THEN 1 ELSE 0 END), 0) AS falhas,
            COALESCE(SUM(CASE WHEN montagem_status IN ('MONTADO', 'PREPARADO') THEN 1 ELSE 0 END), 0) AS montados
            FROM refazer_registros WHERE {where}
            GROUP BY setor ORDER BY unidades DESC, setor COLLATE NOCASE"""
        with sqlite3.connect(self.central, timeout=10) as conexao:
            return conexao.execute(consulta, parametros).fetchall()


# ============================================================================
# DPRINT - HISTORICO EM LOTES / FILA LOCAL DURAVEL
# Nao modifica imposicao de PDFs, montagem ou comandos LPR.
# Cada evento e salvo PRIMEIRO no computador e transmitido em lotes ao final.
# ============================================================================
import socket
from contextlib import contextmanager

# O arquivo .lock continua compativel com as estacoes que usam versoes antigas.
# A nova versao tenta uma gravacao CENTRAL por lote, nao por copia/PDF.
DPRINT_ESPERA_TRAVA_SEGUNDOS = 20
DPRINT_TAMANHO_LOTE_BANCO = 250
DPRINT_AVISO_INTERVALO_SEGUNDOS = 120
DPRINT_FILA_LOCAL = os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
    'GPrint', 'historico_pendente.db'
)
_DPRINT_ULTIMOS_AVISOS = {}
_DPRINT_AVISOS_MUTEX = threading.Lock()
_DPRINT_SINCRONIZACAO_MUTEX = threading.Lock()


class DPrintBancoIndisponivel(Exception):
    """Diretorio da rede ou arquivo do banco central indisponivel."""


class DPrintBancoOcupado(Exception):
    """Outra estacao manteve a trava alem da espera."""


def gprint_checar_banco_central(caminho):
    """Nao cria o banco central se a rede estiver fora do ar."""
    if not os.path.isdir(os.path.dirname(caminho)) or not os.path.isfile(caminho):
        raise DPrintBancoIndisponivel('Banco central ou pasta de producao inacessivel')


def gprint_avisar_operador(root, tipo, detalhe=''):
    """Avisos de operacao sem nomes de arquivos, caminhos ou termos tecnicos."""
    # 'trava' e lentidao temporaria nao devem gerar uma mensagem para producao.
    if tipo not in ('rede', 'local'):
        return
    agora = time.monotonic()
    with _DPRINT_AVISOS_MUTEX:
        ultimo = _DPRINT_ULTIMOS_AVISOS.get(tipo, -1e10)
        if agora - ultimo < DPRINT_AVISO_INTERVALO_SEGUNDOS:
            return
        _DPRINT_ULTIMOS_AVISOS[tipo] = agora

    if tipo == 'rede':
        titulo = 'DPrint - HISTORICO INDISPONIVEL'
        mensagem = (
            'Não foi possível acessar o banco de dados da produção.\n\n'
            'Verifique se a pasta "produção" está online e acessível.\n'
            'Se o problema continuar, INFORME O GUILHERME.\n\n'
            'Os registros desta estação permanecerão guardados localmente '
            'e serão reenviados na próxima sincronização com a rede disponível.'
        )
    else:
        titulo = 'DPrint - FALHA AO GUARDAR HISTORICO'
        mensagem = (
            'Não foi possível guardar o histórico neste computador.\n'
            'INFORME O GUILHERME imediatamente.\n\n'
            'O processamento pode ter ocorrido sem registro completo.'
        )

    def mostrar():
        try:
            messagebox.showwarning(titulo, mensagem, parent=root)
        except Exception:
            logging.exception('Falha ao apresentar mensagem do banco')

    try:
        if root is not None:
            root.after(0, mostrar)
        else:
            logging.warning('%s: %s', titulo, mensagem)
    except Exception:
        logging.exception('Falha ao agendar aviso de banco')


@contextmanager
def gprint_lock_banco(caminho_lock, timeout=DPRINT_ESPERA_TRAVA_SEGUNDOS):
    """Trava compativel entre estacoes, liberada somente por quem a criou."""
    identidade = f'{socket.gethostname()}|{os.getpid()}|{uuid.uuid4().hex}'
    inicio = time.monotonic()
    while True:
        try:
            fd = os.open(caminho_lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as arquivo:
                    arquivo.write(identidade)
                    arquivo.flush()
            except Exception:
                try:
                    os.remove(caminho_lock)
                except OSError:
                    pass
                raise
            break
        except FileExistsError:
            if time.monotonic() - inicio >= timeout:
                raise DPrintBancoOcupado('Banco ocupado por outra estacao')
            time.sleep(random.uniform(0.15, 0.35))
    try:
        yield
    finally:
        try:
            with open(caminho_lock, 'r', encoding='utf-8') as arquivo:
                atual = arquivo.read()
            if atual == identidade:
                os.remove(caminho_lock)
            else:
                logging.error('Trava do banco pertence a outra estacao; nao removida')
        except FileNotFoundError:
            logging.warning('Trava do banco nao estava presente ao liberar')
        except OSError:
            logging.exception('Nao foi possivel liberar trava do banco')


_DPRINT_CRIAR_LOGS = """
    CREATE TABLE IF NOT EXISTS logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        data_hora TEXT, lote TEXT, pilha TEXT, arquivo TEXT,
        maquina TEXT, ip TEXT, formato TEXT, modo TEXT,
        quantidade INTEGER, status TEXT, erro TEXT, copia TEXT,
        usuario TEXT, montagem_ok INTEGER DEFAULT 0,
        envio_ok INTEGER DEFAULT 0, cliente TEXT DEFAULT ''
    )
"""
_DPRINT_INSERIR_LOG = """
    INSERT INTO logs
    (data_hora, lote, pilha, arquivo, maquina, ip, formato, modo,
     quantidade, status, erro, copia, usuario, montagem_ok, envio_ok, cliente)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def gprint_guardar_evento_local(dados, caminho_local=DPRINT_FILA_LOCAL):
    """Commit local antes de retornar; sobrevive ao encerramento do DPrint."""
    pasta = os.path.dirname(caminho_local)
    os.makedirs(pasta, exist_ok=True)
    identificador = uuid.uuid4().hex
    instante = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with sqlite3.connect(caminho_local, timeout=20) as conexao:
        # Local apenas: WAL nao e ativado no banco central em rede.
        conexao.execute('PRAGMA busy_timeout=20000')
        conexao.execute("""
            CREATE TABLE IF NOT EXISTS fila_eventos (
                evento_id TEXT PRIMARY KEY,
                data_hora TEXT NOT NULL,
                dados_json TEXT NOT NULL
            )
        """)
        conexao.execute("""
            INSERT INTO fila_eventos (evento_id, data_hora, dados_json)
            VALUES (?, ?, ?)
        """, (identificador, instante, json.dumps(dados, ensure_ascii=False)))
    return identificador


def gprint_contar_pendentes(caminho_local=DPRINT_FILA_LOCAL):
    if not os.path.isfile(caminho_local):
        return 0
    with sqlite3.connect(caminho_local, timeout=10) as conexao:
        try:
            return conexao.execute('SELECT COUNT(*) FROM fila_eventos').fetchone()[0]
        except sqlite3.OperationalError as e:
            if 'no such table' in str(e).lower():
                return 0
            raise


def gprint_ler_pendentes(limite=DPRINT_TAMANHO_LOTE_BANCO,
                        caminho_local=DPRINT_FILA_LOCAL):
    if not os.path.isfile(caminho_local):
        return []
    with sqlite3.connect(caminho_local, timeout=10) as conexao:
        try:
            return conexao.execute("""
                SELECT evento_id, data_hora, dados_json FROM fila_eventos
                ORDER BY rowid LIMIT ?
            """, (limite,)).fetchall()
        except sqlite3.OperationalError as e:
            if 'no such table' in str(e).lower():
                return []
            raise


def gprint_criar_schema_impressoes(conexao):
    conexao.execute(_DPRINT_CRIAR_LOGS)
    if not any(coluna[1] == 'cliente' for coluna in conexao.execute('PRAGMA table_info(logs)')):
        conexao.execute("ALTER TABLE logs ADD COLUMN cliente TEXT DEFAULT ''")
    conexao.execute("""
        CREATE TABLE IF NOT EXISTS gprint_ids_recebidos (
            evento_id TEXT PRIMARY KEY,
            data_hora TEXT NOT NULL
        )
    """)


def gprint_gravar_lote_central(caminho_central, eventos):
    """Uma trava / uma transacao por lote, compatível com a tabela existente.

    gprint_ids_recebidos impede duplicacoes se a rede falhar DEPOIS do commit
    mas ANTES de apagar a fila local.
    """
    if not eventos:
        return 0
    gprint_checar_banco_central(caminho_central)
    with gprint_lock_banco(caminho_central + '.lock'):
        conexao = sqlite3.connect(caminho_central, timeout=15)
        try:
            conexao.execute('PRAGMA busy_timeout=15000')
            conexao.execute('BEGIN IMMEDIATE')
            gprint_criar_schema_impressoes(conexao)
            novos = 0
            for evento_id, instante, dados_json in eventos:
                dados = json.loads(dados_json)
                cursor = conexao.execute("""
                    INSERT OR IGNORE INTO gprint_ids_recebidos
                    (evento_id, data_hora) VALUES (?, ?)
                """, (evento_id, instante))
                if cursor.rowcount != 1:
                    continue
                valores = (
                    instante, dados.get('lote', ''), dados.get('pilha', ''),
                    dados.get('arquivo', ''), dados.get('maquina', ''),
                    dados.get('ip', ''), dados.get('formato', ''),
                    dados.get('modo', ''), dados.get('quantidade', 0),
                    dados.get('status', ''), dados.get('erro', ''),
                    dados.get('copia', ''), dados.get('usuario', ''),
                    dados.get('montagem_ok', 0), dados.get('envio_ok', 0), dados.get('cliente', '')
                )
                conexao.execute(_DPRINT_INSERIR_LOG, valores)
                novos += 1
            conexao.commit()
            return novos
        except Exception:
            conexao.rollback()
            raise
        finally:
            conexao.close()


def gprint_remover_enviados_local(ids, caminho_local=DPRINT_FILA_LOCAL):
    if not ids:
        return
    with sqlite3.connect(caminho_local, timeout=20) as conexao:
        conexao.executemany('DELETE FROM fila_eventos WHERE evento_id=?', [(i,) for i in ids])


def gprint_sincronizar_pendentes(central, root=None, emitir_log=None,
                                caminho_local=DPRINT_FILA_LOCAL):
    """Tenta sincronizar a fila; nunca reenvia PDFs ou comandos LPR."""
    if emitir_log is None:
        emitir_log = lambda mensagem: logging.info('%s', mensagem)
    if not _DPRINT_SINCRONIZACAO_MUTEX.acquire(blocking=False):
        return 0  # Outra sincronizacao desta instancia esta em andamento.
    enviados = 0
    try:
        while True:
            eventos = gprint_ler_pendentes(caminho_local=caminho_local)
            if not eventos:
                if enviados:
                    emitir_log(f'Historico sincronizado: {enviados} registro(s).')
                return enviados
            try:
                gprint_gravar_lote_central(central, eventos)
            except DPrintBancoOcupado:
                # Nao incomoda operadores com arquivos .lock ou detalhes de banco.
                emitir_log('Historico aguardando disponibilidade do banco central. Registros protegidos neste computador.')
                return enviados
            except (DPrintBancoIndisponivel, OSError) as e:
                logging.warning('Historico: falha de rede ao sincronizar: %s', e)
                gprint_avisar_operador(root, 'rede')
                emitir_log('Historico aguardando rede de producao. Registros protegidos neste computador.')
                return enviados
            except sqlite3.OperationalError as e:
                # SQLite ocupado NAO equivale a rede offline.
                logging.warning('Historico: banco central temporariamente ocupado/erro: %s', e)
                emitir_log('Historico ainda nao sincronizado. Registros protegidos neste computador.')
                return enviados
            except Exception as e:
                logging.exception('Erro inesperado ao sincronizar historico: %s', e)
                emitir_log('Historico aguardando verificacao. Registros protegidos neste computador.')
                return enviados
            # Somente depois de o commit central confirmar e que removemos da fila.
            # Se a limpeza falhar, a mesma ID sera ignorada na proxima tentativa.
            ids = [evento[0] for evento in eventos]
            try:
                gprint_remover_enviados_local(ids, caminho_local=caminho_local)
            except Exception:
                logging.exception('Central confirmou registros, mas fila nao foi limpa')
                return enviados
            enviados += len(ids)
    except Exception as e:
        logging.exception('Nao foi possivel consultar fila local de historico: %s', e)
        gprint_avisar_operador(root, 'local')
        return enviados
    finally:
        _DPRINT_SINCRONIZACAO_MUTEX.release()


def gprint_registrar_log_seguro(dados, central, local, root, emitir_log):
    """Compativel com chamadas anteriores, mas SEM acessar a rede por evento."""
    try:
        gprint_guardar_evento_local(dados)
        return True
    except Exception:
        logging.exception('ERRO: falha ao registrar evento na fila local')
        emitir_log('ATENCAO: registro do historico nao foi guardado. Informar Guilherme.')
        gprint_avisar_operador(root, 'local')
        return False


def gprint_verificar_banco_no_inicio(caminho, root):
    """Verificacao e recuperacao de eventos anteriores, sem travar a interface."""
    try:
        gprint_checar_banco_central(caminho)
    except (OSError, DPrintBancoIndisponivel):
        gprint_avisar_operador(root, 'rede')
        return
    if gprint_contar_pendentes():
        gprint_sincronizar_pendentes(caminho, root=root)

# ============================================================================

# ============================================================================

# LIMITE DE ARQUIVOS TXT NA ABA MIOLO:
# 0 = sem limite (quantos arquivos TXT desejar)
# 1, 2, 3... = quantidade maxima de TXT por processamento
MAX_ARQUIVOS_TXT_MIOLO = 4
MAX_MONTAGENS_SIMULTANEAS_MIOLO = 61  # Limite do ProcessPoolExecutor no Windows.

TIMEOUT_LPR_MIOLO_SEGUNDOS = 300

DATA_LIMITE = "29/07/2027"
PASTA_TRABALHO = os.path.join(os.environ.get('TEMP', os.path.expanduser("~")), "UICLAP_TEMP")
CONFIG_FILE = os.path.expanduser("~/uiclap_config.json")
MM = 2.83465 # Fator de conversão mm para pontos
# Configurar logging para console
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
# Garantir que a pasta de trabalho exista
if not os.path.exists(PASTA_TRABALHO):
    os.makedirs(PASTA_TRABALHO, exist_ok=True)
# Temas claros
TEMAS_CLAROS = [
    "cosmo",
    "flatly",
    "journal",
    "litera",
    "lumen",
    "minty",
    "pulse",
    "sandstone",
    "united",
    "yeti",
    "morph"
]
# Temas escuros
TEMAS_ESCUROS = [
    "darkly",
    "superhero",
    "solar",
    "cyborg",
    "vapor"
]
DEFAULT_CONFIG = {
    'cor_fosco': (0, 0, 1),
    'cor_brilho': (1, 0.7, 0.1),
    'fonte': 'helv',
    'tamanho_fonte': 11,
    'deslocamento_padrao': -30,
    'deslocamento_capa_28x56': 92,
    'deslocamento_x': 70 * 2.83465,
    'tema': 'darkly',
        # NOVO
    "sangria_padrao_miolo": 3,
    "envios_lpr_simultaneos": 0,
}
DPRINT_CONFIG_ESTACAO = ('montagens_simultaneas_miolo', 'envios_lpr_simultaneos')


def obter_sangria_padrao_miolo():
    """Retorna o ajuste atual de sangria, em milímetros, para uma execução de miolo.

    O valor é capturado uma vez no começo do lote. Os algoritmos de imposição
    permanecem inalterados, inclusive com o valor original de 3 mm por padrão.
    """
    valor = CONFIG.get("sangria_padrao_miolo", DEFAULT_CONFIG["sangria_padrao_miolo"])
    try:
        valor = float(str(valor).replace(",", "."))
        if not math.isfinite(valor) or not (0 <= valor <= 20):
            raise ValueError("Sangria fora da faixa de 0 a 20 mm")
        return valor
    except (ValueError, TypeError):
        logging.warning("Sangria inválida nas configurações (%r). Usando 3 mm.", valor)
        return float(DEFAULT_CONFIG["sangria_padrao_miolo"])


# ============================================================================
# DPRINT - MONITOR VISUAL LEVE (CAPA E MIOLO)
# Apenas interface: nao interfere na montagem, nos PDFs nem no envio LPR.
# A leitura de RAM usa API nativa do Windows, sem dependencia adicional.
# ============================================================================
DPRINT_RAM_INTERVALO_MS = 2000   # Consultar a cada 2 segundos (baixo custo)
DPRINT_RAM_AMARELO_ACIMA = 70.0 # Amarelo acima de 70% ate 85%
DPRINT_RAM_VERMELHO_ACIMA = 85.0 # Vermelho SOMENTE acima de 85%


class _DPrintMemoryStatusEx(ctypes.Structure):
    """Estrutura WinAPI para obter o percentual de uso da RAM fisica total."""
    _fields_ = [
        ('dwLength', ctypes.c_ulong),
        ('dwMemoryLoad', ctypes.c_ulong),
        ('ullTotalPhys', ctypes.c_ulonglong),
        ('ullAvailPhys', ctypes.c_ulonglong),
        ('ullTotalPageFile', ctypes.c_ulonglong),
        ('ullAvailPageFile', ctypes.c_ulonglong),
        ('ullTotalVirtual', ctypes.c_ulonglong),
        ('ullAvailVirtual', ctypes.c_ulonglong),
        ('ullAvailExtendedVirtual', ctypes.c_ulonglong),
    ]


def gprint_percentual_ram_pc():
    """Uso percentual de RAM total no Windows; None se indisponivel.

    Nao inclui leituras por processo; e somente a RAM fisica do computador.
    No Windows, evita instalar psutil no executavel PyInstaller.
    """
    try:
        if os.name == 'nt':
            status = _DPrintMemoryStatusEx()
            status.dwLength = ctypes.sizeof(_DPrintMemoryStatusEx)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            # Usar totais fisicos para permitir precisao decimal.
            if status.ullTotalPhys <= 0:
                return None
            em_uso = status.ullTotalPhys - status.ullAvailPhys
            return max(0.0, min(100.0, em_uso * 100.0 / status.ullTotalPhys))
        # Compatibilidade opcional de testes fora do Windows.
        import psutil
        return float(psutil.virtual_memory().percent)
    except (OSError, ImportError, AttributeError, ValueError):
        return None


def gprint_prioridade_trabalhador():
    if os.name == 'nt':
        try:
            kernel = ctypes.windll.kernel32
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            kernel.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
            kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x00004000)
        except (AttributeError, OSError):
            logging.debug('Não foi possível ajustar a prioridade do processo de montagem.')


_DPRINT_PDF_LOCAL = threading.RLock()
_DPRINT_LPR_ATIVOS = set()
_DPRINT_LPR_CONDICAO = threading.Condition()


def gprint_pdf_local(funcao):
    @wraps(funcao)
    def executar(*args, **kwargs):
        with _DPRINT_PDF_LOCAL:
            return funcao(*args, **kwargs)
    return executar


def gprint_executar_lpr(ip, comando, **opcoes):
    def disponivel():
        limite = CONFIG['envios_lpr_simultaneos']
        return ip not in _DPRINT_LPR_ATIVOS and (not limite or len(_DPRINT_LPR_ATIVOS) < limite)

    with _DPRINT_LPR_CONDICAO:
        _DPRINT_LPR_CONDICAO.wait_for(disponivel)
        _DPRINT_LPR_ATIVOS.add(ip)
    try:
        return subprocess.run(comando, **opcoes)
    finally:
        with _DPRINT_LPR_CONDICAO:
            _DPRINT_LPR_ATIVOS.remove(ip)
            _DPRINT_LPR_CONDICAO.notify_all()


def gprint_exibir_lote_log(fila, widget):
    linhas = []
    for _ in range(100):
        try:
            linhas.append(fila.get_nowait())
        except queue.Empty:
            break
    if not linhas:
        return
    widget.configure(state='normal')
    try:
        widget.insert(tk.END, '\n'.join(linhas) + '\n')
        ultimo = int(widget.index('end-1c').split('.')[0])
        if ultimo > 4001:
            widget.delete('1.0', f'{ultimo - 4000}.0')
        widget.see(tk.END)
    finally:
        widget.configure(state='disabled')


def gprint_cor_ram(percentual):
    """Semaforo: verde ate 70%, amarelo acima de 70%, vermelho acima de 85%."""
    if percentual is None:
        return 'secondary'
    if percentual > DPRINT_RAM_VERMELHO_ACIMA:
        return 'danger'
    if percentual > DPRINT_RAM_AMARELO_ACIMA:
        return 'warning'
    return 'success'


def gprint_tempo_minutos(segundos):
    """Tempo decorrido em minutos e segundos, inclusive para mais de uma hora."""
    total = max(0, int(segundos))
    minutos, segundos_restantes = divmod(total, 60)
    return f'{minutos:02d}min {segundos_restantes:02d}s'


class DPrintIndicadoresAndamento:
    """Indicadores comuns nas abas Capa/Miolo, com timers do Tkinter.

    Nao cria threads, nao consulta a rede e nao altera a rotina de processamento.
    A RAM continua visivel em repouso; o cronometro roda apenas durante o trabalho.
    """
    def __init__(self, quadro, linha_ram=1, mostrar_ram=True):
        self.quadro = quadro
        self.inicio = None
        self._ram_after = None
        self._tempo_after = None
        self._cor_atual = None

        if mostrar_ram:
            ttk.Label(quadro, text='RAM do computador:').grid(
                row=linha_ram, column=0, padx=5, pady=4, sticky='w')
            self.barra_ram = ttk.Progressbar(
                quadro, mode='determinate', maximum=100, bootstyle='success')
            self.barra_ram.grid(
                row=linha_ram, column=1, sticky='ew', padx=5, pady=4)
            self.valor_ram = ttk.Label(quadro, text='--%  |  aguardando leitura', anchor='e')
            self.valor_ram.grid(row=linha_ram, column=2, padx=5, pady=4, sticky='e')

        ttk.Label(quadro, text='Tempo decorrido:').grid(
            row=linha_ram + 1, column=0, padx=5, pady=4, sticky='w')
        self.valor_tempo = ttk.Label(quadro, text='00min 00s', anchor='e')
        self.valor_tempo.grid(
            row=linha_ram + 1, column=2, padx=5, pady=4, sticky='e')

        quadro.bind('<Destroy>', self._ao_destruir, add='+')
        # Nao bloquear a abertura consultando RAM durante a construcao da tela.
        if mostrar_ram:
            self._ram_after = quadro.after(600, self._atualizar_ram)

    def _atualizar_ram(self):
        self._ram_after = None
        if not self.quadro.winfo_exists():
            return
        percentual = gprint_percentual_ram_pc()
        cor = gprint_cor_ram(percentual)
        if percentual is None:
            self.barra_ram.configure(value=0)
            self.valor_ram.configure(text='RAM indisponivel')
        else:
            self.barra_ram.configure(value=percentual)
            estado = ('ALTA' if cor == 'danger' else
                      'ATENCAO' if cor == 'warning' else 'NORMAL')
            self.valor_ram.configure(text=f'{percentual:.1f}%  |  {estado}')
        # Aplicar cor apenas ao mudar de faixa: evita reconfiguracoes desnecessarias.
        if cor != self._cor_atual:
            self.barra_ram.configure(bootstyle=cor)
            self.valor_ram.configure(bootstyle=cor)
            self._cor_atual = cor
        self._ram_after = self.quadro.after(DPRINT_RAM_INTERVALO_MS, self._atualizar_ram)

    def iniciar(self):
        self.inicio = time.monotonic()
        if self._tempo_after is not None:
            self.quadro.after_cancel(self._tempo_after)
            self._tempo_after = None
        self._atualizar_tempo()

    def _atualizar_tempo(self):
        self._tempo_after = None
        if self.inicio is None or not self.quadro.winfo_exists():
            return
        self.valor_tempo.configure(
            text=gprint_tempo_minutos(time.monotonic() - self.inicio))
        self._tempo_after = self.quadro.after(1000, self._atualizar_tempo)

    def finalizar(self):
        if self.inicio is not None:
            self.valor_tempo.configure(
                text=gprint_tempo_minutos(time.monotonic() - self.inicio))
        self.inicio = None
        if self._tempo_after is not None:
            self.quadro.after_cancel(self._tempo_after)
            self._tempo_after = None

    def _ao_destruir(self, evento):
        if evento.widget is not self.quadro:
            return
        for nome in ('_ram_after', '_tempo_after'):
            identificador = getattr(self, nome)
            if identificador is not None:
                try:
                    self.quadro.after_cancel(identificador)
                except tk.TclError:
                    pass
                setattr(self, nome, None)



# ============================================================================
# CADASTRO CENTRAL DE EQUIPAMENTOS E FILAS (SQLite independente do historico)
# ============================================================================
DPRINT_MODOS_PASTAS_REFAZER = {
    'clientes': 'Clientes com planilhas',
    'clientes_pdf': 'Clientes com PDFs',
    'planilha': 'Lotes com planilha',
    'pdf': 'Lotes com PDFs',
    'uiclap_legado': 'Planilha UICLAP antiga',
}
DPRINT_PASTAS_REFAZER_INICIAIS = (
    (0, 'POD', r"\\192.168.200.253\producao\____REPOSITORIO GERAL POD\_CAPAS DE POD AGRUPADAS", 'clientes'),
    (1, 'uiclap', r"\\Sp-dek-srvap-07\api_docuprint", 'pdf'),
    (2, 'uiclap antigo', r"\\192.168.200.253\producao\____REPOSITORIO GERAL POD\UICLAP\LOTES", 'uiclap_legado'),
    (3, '', '', 'clientes'),
    (4, '', '', 'clientes'),
    (5, '', '', 'clientes'),
)


DPRINT_TRATAMENTOS_SETORES = {
    'padrao': 'Padrão',
    'comprimir_miolo': 'Comprimir miolo',
    'curvas': 'Converter em curvas',
}
DPRINT_SETORES_REFAZER_INICIAIS = (
    ('PRE-IMPRESSÃO', 'comprimir_miolo'),
    ('PROBLEMA DE FONTE', 'curvas'),
    ('IMPRESSÃO', 'padrao'),
    ('REFILE INICIAL MIOLO', 'padrao'),
    ('REFILE INICIAL CAPA', 'padrao'),
    ('SEPARAÇÃO', 'padrao'),
    ('ENCADERNAÇÃO', 'padrao'),
    ('LAMINAÇÃO', 'padrao'),
    ('REFILE ORELHA', 'padrao'),
    ('REFILE FINAL', 'padrao'),
    ('SHIRINK', 'padrao'),
    ('EXPEDIÇÃO', 'padrao'),
)


class DPrintCadastroErro(Exception):
    pass


class DPrintEquipamentosRepository:
    '''Cadastro central compartilhado pelas estacoes. Sem acesso a impressoras.'''
    def __init__(self, db_path=DPRINT_BANCO_EQUIPAMENTOS):
        self.db_path = db_path

    @contextmanager
    def _conectar(self):
        pasta = os.path.dirname(self.db_path)
        if not os.path.isdir(pasta):
            raise DPrintCadastroErro('A pasta producao esta indisponivel na rede.')
        conexao = None
        try:
            conexao = sqlite3.connect(self.db_path, timeout=15)
            conexao.row_factory = sqlite3.Row
            conexao.execute('PRAGMA foreign_keys = ON')
            conexao.execute('PRAGMA busy_timeout = 15000')
            yield conexao
        except (sqlite3.Error, OSError) as exc:
            raise DPrintCadastroErro('Nao foi possivel acessar equipamentos.db: ' + str(exc)) from exc
        finally:
            if conexao is not None:
                conexao.close()

    def preparar_banco(self, pastas_iniciais=True):
        '''Cria apenas equipamentos.db se a pasta central ja estiver online.'''
        with self._conectar() as conn:
            with conn:
                conn.execute('BEGIN IMMEDIATE')
                conn.execute('''CREATE TABLE IF NOT EXISTS equipamentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    ip TEXT NOT NULL,
                    tipo TEXT NOT NULL CHECK(tipo IN ('CAPA', 'MIOLO', 'AMBOS')),
                    ativo INTEGER NOT NULL DEFAULT 1,
                    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )''')
                conn.execute('''CREATE TABLE IF NOT EXISTS filas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    equipamento_id INTEGER NOT NULL REFERENCES equipamentos(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    descricao TEXT NOT NULL DEFAULT '',
                    ignorar_folha_obra INTEGER NOT NULL DEFAULT 0,
                    ativo INTEGER NOT NULL DEFAULT 1,
                    UNIQUE(equipamento_id, nome)
                )''')
                conn.execute('CREATE INDEX IF NOT EXISTS idx_filas_equipamento ON filas(equipamento_id, ativo)')
                conn.execute('''CREATE TABLE IF NOT EXISTS operadores (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    ativo INTEGER NOT NULL DEFAULT 1,
                    criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )''')

                schema_pastas = conn.execute(
                    "SELECT sql FROM sqlite_schema WHERE type='table' AND name='pastas_clientes_refazer'"
                ).fetchone()
                migrar_pastas = schema_pastas is not None and "'clientes_pdf'" not in schema_pastas['sql']
                if migrar_pastas:
                    conn.execute('ALTER TABLE pastas_clientes_refazer RENAME TO pastas_clientes_refazer_anterior')
                conn.execute("""CREATE TABLE IF NOT EXISTS pastas_clientes_refazer (
                    slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 0 AND 5),
                    nome TEXT NOT NULL,
                    caminho TEXT NOT NULL,
                    modo TEXT NOT NULL CHECK(modo IN ('clientes', 'clientes_pdf', 'planilha', 'pdf', 'uiclap_legado'))
                )""")
                if migrar_pastas:
                    conn.execute("""INSERT INTO pastas_clientes_refazer(slot, nome, caminho, modo)
                                    SELECT slot, nome, caminho, modo FROM pastas_clientes_refazer_anterior""")
                    conn.execute('DROP TABLE pastas_clientes_refazer_anterior')
                conn.executemany(
                    'INSERT OR IGNORE INTO pastas_clientes_refazer(slot, nome, caminho, modo) VALUES (?, ?, ?, ?)',
                    DPRINT_PASTAS_REFAZER_INICIAIS if pastas_iniciais
                    else [(slot, '', '', 'clientes') for slot in range(6)])

                setor_novo = conn.execute(
                    "SELECT 1 FROM sqlite_schema WHERE name='setores_refazer'").fetchone() is None
                conn.execute("""CREATE TABLE IF NOT EXISTS setores_refazer (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    tratamento TEXT NOT NULL DEFAULT 'padrao'
                        CHECK(tratamento IN ('padrao', 'comprimir_miolo', 'curvas')),
                    ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0, 1))
                )""")
                if setor_novo and pastas_iniciais:
                    conn.executemany('INSERT INTO setores_refazer(nome, tratamento) VALUES (?, ?)',
                                     DPRINT_SETORES_REFAZER_INICIAIS)

    def listar_setores(self, incluir_inativos=False):
        sql = 'SELECT id, nome, tratamento, ativo FROM setores_refazer'
        if not incluir_inativos:
            sql += ' WHERE ativo=1'
        with self._conectar() as conn:
            return [dict(r) for r in conn.execute(sql + ' ORDER BY id')]

    def salvar_setor(self, nome, tratamento, ativo, setor_id=None):
        nome = nome.strip().upper()
        if not nome or len(nome) > 80:
            raise ValueError('Informe um nome de setor com até 80 caracteres.')
        if tratamento not in DPRINT_TRATAMENTOS_SETORES:
            raise ValueError('Selecione um tratamento de PDF válido.')
        campos = nome, tratamento, int(bool(ativo))
        with self._conectar() as conn, conn:
            if setor_id is None:
                return conn.execute(
                    'INSERT INTO setores_refazer(nome, tratamento, ativo) VALUES (?, ?, ?)',
                    campos).lastrowid
            atualizado = conn.execute(
                'UPDATE setores_refazer SET nome=?, tratamento=?, ativo=? WHERE id=?',
                (*campos, setor_id))
            if not atualizado.rowcount:
                raise ValueError('O setor não está mais no cadastro.')
            return setor_id

    def listar_pastas_refazer(self):
        with self._conectar() as conn:
            return [dict(linha) for linha in conn.execute(
                'SELECT slot, nome, caminho, modo FROM pastas_clientes_refazer ORDER BY slot')]

    def salvar_pastas_refazer(self, pastas, versao_anterior):
        """Salva os seis espaços como um conjunto, sem sobrescrever edição de outra estação."""
        if [p['slot'] for p in pastas] != list(range(6)):
            raise ValueError('Informe a pasta principal e os cinco espaços adicionais.')
        caminhos = set()
        nomes = set()
        valores = []
        for pasta in pastas:
            slot, nome, caminho, modo = (pasta[k] for k in ('slot', 'nome', 'caminho', 'modo'))
            nome, caminho = nome.strip(), caminho.strip()
            if not caminho:
                if slot == 0:
                    raise ValueError('Informe o caminho da pasta principal.')
                valores.append(('', '', 'clientes', slot))
                continue
            caminho = ntpath.normpath(caminho)
            if not ntpath.splitdrive(caminho)[0] or not ntpath.isabs(caminho):
                raise ValueError(f'{nome or "Pasta adicional"}: informe um caminho completo de rede ou disco.')
            if modo not in DPRINT_MODOS_PASTAS_REFAZER or (slot == 0 and modo not in ('clientes', 'clientes_pdf')):
                raise ValueError('Selecione uma estrutura válida para a pasta.')
            if not nome:
                raise ValueError(f'Informe o nome da pasta no espaço {slot}.')
            chave = ntpath.normcase(caminho)
            if chave in caminhos or nome.casefold() in nomes:
                raise ValueError('Cada pasta deve ter um nome e um caminho diferentes.')
            caminhos.add(chave)
            nomes.add(nome.casefold())
            valores.append((nome, caminho, modo, slot))
        with self._conectar() as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            atual = [dict(linha) for linha in conn.execute(
                'SELECT slot, nome, caminho, modo FROM pastas_clientes_refazer ORDER BY slot')]
            if atual != versao_anterior:
                raise ValueError('Outra estação alterou o cadastro. Recarregue antes de salvar.')
            conn.executemany('UPDATE pastas_clientes_refazer SET nome=?, caminho=?, modo=? WHERE slot=?',
                             valores)


    def listar_equipamentos(self, tipo=None, incluir_inativos=False):
        sql = 'SELECT id,nome,ip,tipo,ativo FROM equipamentos WHERE 1=1'
        args = []
        if not incluir_inativos:
            sql += ' AND ativo=1'
        if tipo:
            sql += ' AND tipo IN (?,\'AMBOS\')'
            args.append(tipo)
        sql += ' ORDER BY nome COLLATE NOCASE'
        with self._conectar() as conn:
            return [dict(r) for r in conn.execute(sql, args)]

    def listar_filas(self, equipamento_id, incluir_inativas=False):
        sql = '''SELECT id,equipamento_id,nome,descricao,ignorar_folha_obra,ativo
                 FROM filas WHERE equipamento_id=?'''
        if not incluir_inativas:
            sql += ' AND ativo=1'
        sql += ' ORDER BY nome COLLATE NOCASE'
        with self._conectar() as conn:
            return [dict(r) for r in conn.execute(sql, (equipamento_id,))]

    def salvar_equipamento(self, nome, ip, tipo, equipamento_id=None):
        nome, ip, tipo = nome.strip(), ip.strip(), tipo.strip().upper()
        if not nome or tipo not in ('CAPA', 'MIOLO', 'AMBOS'):
            raise ValueError('Informe nome e tipo (CAPA, MIOLO ou AMBOS).')
        if any(ch in nome for ch in '<>:"/\\|?*') or nome.endswith('.'):
            raise ValueError('O nome do equipamento contem caracteres invalidos para o Windows.')
        try:
            ipaddress.IPv4Address(ip)
        except ValueError as exc:
            raise ValueError('Informe um endereco IP valido para o equipamento.') from exc
        try:
            with self._conectar() as conn:
                with conn:
                    if equipamento_id:
                        conn.execute('UPDATE equipamentos SET nome=?,ip=?,tipo=? WHERE id=?',
                                     (nome,ip,tipo,equipamento_id))
                        return equipamento_id
                    cur = conn.execute('INSERT INTO equipamentos(nome,ip,tipo) VALUES(?,?,?)',
                                       (nome,ip,tipo))
                    return cur.lastrowid
        except DPrintCadastroErro:
            raise

    def alterar_ativo_equipamento(self, equipamento_id, ativo):
        with self._conectar() as conn:
            with conn:
                conn.execute('UPDATE equipamentos SET ativo=? WHERE id=?', (int(bool(ativo)),equipamento_id))

    def salvar_fila(self, equipamento_id, nome, descricao='', ignorar_folha_obra=False, fila_id=None):
        nome = nome.strip()
        if not nome:
            raise ValueError('Informe o nome EXATO da fila de impressao.')
        # A flag e armazenada como metadado; NAO acrescenta comandos LPR.
        try:
            with self._conectar() as conn:
                with conn:
                    if fila_id:
                        conn.execute('''UPDATE filas SET nome=?, descricao=?, ignorar_folha_obra=?
                                        WHERE id=? AND equipamento_id=?''',
                                     (nome,descricao.strip(),int(bool(ignorar_folha_obra)),fila_id,equipamento_id))
                        return fila_id
                    cur = conn.execute('''INSERT INTO filas(equipamento_id,nome,descricao,ignorar_folha_obra)
                                          VALUES(?,?,?,?)''',
                                       (equipamento_id,nome,descricao.strip(),int(bool(ignorar_folha_obra))))
                    return cur.lastrowid
        except DPrintCadastroErro:
            raise

    def alterar_ativo_fila(self, fila_id, ativo):
        with self._conectar() as conn:
            with conn:
                conn.execute('UPDATE filas SET ativo=? WHERE id=?', (int(bool(ativo)),fila_id))

    def cadastrar_filas_em_lote(self, equipamento_id, nomes):
        """Cadastra filas novas numa unica transacao. Nao altera filas preexistentes."""
        unicos = list(dict.fromkeys(nome.strip() for nome in nomes if nome.strip()))
        if not unicos:
            raise ValueError('Cole ao menos um nome de fila.')
        if len(unicos) > 500:
            raise ValueError('Cadastre no maximo 500 filas por operacao.')
        with self._conectar() as conn:
            with conn:
                existe = conn.execute('SELECT 1 FROM equipamentos WHERE id=?',
                                      (equipamento_id,)).fetchone()
                if not existe:
                    raise ValueError('Equipamento nao encontrado no banco.')
                inseridos = 0
                for nome in unicos:
                    resultado = conn.execute("INSERT OR IGNORE INTO filas (equipamento_id, nome, descricao, ignorar_folha_obra) VALUES (?, ?, '', 0)", (equipamento_id, nome))
                    inseridos += max(resultado.rowcount, 0)
                return inseridos, len(unicos) - inseridos

    def excluir_fila(self, equipamento_id, fila_id):
        """Remove apenas uma fila do equipamento selecionado, nunca historico."""
        with self._conectar() as conn:
            with conn:
                return conn.execute('DELETE FROM filas WHERE id=? AND equipamento_id=?',
                                    (fila_id, equipamento_id)).rowcount

    def validar_filas(self, equipamento_id, filas):
        '''TXT determina nome da fila; cadastro apenas valida, nunca renomeia.'''
        disponiveis = {r['nome'] for r in self.listar_filas(equipamento_id)}
        return sorted({x for x in filas if x and x not in disponiveis})


    def listar_operadores(self, incluir_inativos=False):
        sql = 'SELECT id, nome, ativo FROM operadores'
        if not incluir_inativos:
            sql += ' WHERE ativo=1'
        sql += ' ORDER BY nome COLLATE NOCASE'
        with self._conectar() as conn:
            return [dict(r) for r in conn.execute(sql)]

    def salvar_operador(self, nome, operador_id=None):
        nome = str(nome).strip().upper()
        if not nome or len(nome) > 80:
            raise ValueError('Informe nome de operador com ate 80 caracteres.')
        with self._conectar() as conn:
            with conn:
                if operador_id:
                    conn.execute('UPDATE operadores SET nome=? WHERE id=?', (nome, operador_id))
                    return operador_id
                cur = conn.execute('INSERT INTO operadores(nome) VALUES(?)', (nome,))
                return cur.lastrowid

    def alterar_ativo_operador(self, operador_id, ativo):
        with self._conectar() as conn:
            with conn:
                conn.execute('UPDATE operadores SET ativo=? WHERE id=?',
                             (int(bool(ativo)), operador_id))


    def excluir_operador(self, operador_id):
        """Exclui cadastro; nao apaga nomes gravados no banco de perdas."""
        with self._conectar() as conn:
            with conn:
                return conn.execute('DELETE FROM operadores WHERE id=?', (operador_id,)).rowcount


def gprint_nome_maquina(equipamento):
    return f"{equipamento['nome']} - {equipamento['ip']}"


def gprint_centralizar_janela(janela, parent=None, largura=None, altura=None):
    """Centraliza um Toplevel em relacao a janela principal, respeitando a tela.

    Nao altera dialogos nativos do Windows nem os tooltips.
    """
    janela.update_idletasks()
    tela_largura = janela.winfo_screenwidth()
    tela_altura = janela.winfo_screenheight()
    largura = min(int(largura or max(janela.winfo_width(), janela.winfo_reqwidth())), tela_largura)
    altura = min(int(altura or max(janela.winfo_height(), janela.winfo_reqheight())), tela_altura)
    if parent is not None and parent.winfo_exists():
        referencia = parent.winfo_toplevel()
        x = referencia.winfo_rootx() + (referencia.winfo_width() - largura) // 2
        y = referencia.winfo_rooty() + (referencia.winfo_height() - altura) // 2
    else:
        x = (tela_largura - largura) // 2
        y = (tela_altura - altura) // 2
    x = max(0, min(x, tela_largura - largura))
    y = max(0, min(y, tela_altura - altura))
    janela.geometry(f'{largura}x{altura}+{x}+{y}')
    janela.deiconify()


class DPrintGerenciadorFilas(tk.Toplevel):
    """Janela de filas de UMA maquina, visivel somente apos senha administrativa."""
    def __init__(self, cadastro, equipamento):
        super().__init__(cadastro)
        self.cadastro = cadastro
        self.repo = cadastro.app.repositorio_equipamentos
        self.equipamento = equipamento.copy()
        self.filas = {}
        self.fila_id = None
        self.title('DPrint - Filas de ' + equipamento['nome'])
        self.geometry('980x650')
        self.minsize(730, 470)
        self.transient(cadastro.winfo_toplevel())
        self.protocol('WM_DELETE_WINDOW', self.fechar)
        self.withdraw()
        self._montar()
        self.atualizar()
        gprint_centralizar_janela(self, cadastro, 980, 650)
        self.grab_set()
        self.focus_set()

    def _montar(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        ttk.Label(self, text='Filas de impressao — ' + self.equipamento['nome'],
                  font=('Segoe UI', 15, 'bold')).grid(row=0, column=0,
                  sticky='w', padx=15, pady=(12, 3))
        ttk.Label(self,
                  text='Cadastro para uso futuro. Nao altera montagens, TXT, regras LPR ou a aba Refazer.',
                  bootstyle=SECONDARY).grid(row=1, column=0, sticky='w', padx=15, pady=(0, 8))

        abas = ttk.Notebook(self)
        abas.grid(row=2, column=0, sticky='nsew', padx=12, pady=5)
        tab_unica = ttk.Frame(abas, padding=10)
        tab_lote = ttk.Frame(abas, padding=10)
        abas.add(tab_unica, text='Consultar / Cadastrar / Editar')
        abas.add(tab_lote, text='Cadastrar varias filas')
        self._aba_unica(tab_unica)
        self._aba_lote(tab_lote)

        rodape=ttk.Frame(self, padding=(12, 5))
        rodape.grid(row=3, column=0, sticky='ew')
        self.contador=ttk.Label(rodape, text='', bootstyle=SECONDARY)
        self.contador.pack(side=tk.LEFT)
        ttk.Button(rodape, text='Fechar', command=self.fechar).pack(side=tk.RIGHT)

    def _aba_unica(self, parent):
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(4, weight=1)
        self.nome_var=tk.StringVar()
        self.descricao_var=tk.StringVar()
        self.ignorar_var=tk.BooleanVar(value=False)
        ttk.Label(parent, text='Nome EXATO da fila LPR:').grid(row=0,column=0,sticky='w',padx=4,pady=5)
        ttk.Entry(parent,textvariable=self.nome_var).grid(row=0,column=1,columnspan=3,
                                                         sticky='ew',padx=4,pady=5)
        ttk.Label(parent,text='Descricao:').grid(row=1,column=0,sticky='w',padx=4,pady=5)
        ttk.Entry(parent,textvariable=self.descricao_var).grid(row=1,column=1,columnspan=3,
                                                              sticky='ew',padx=4,pady=5)
        ttk.Checkbutton(parent,text='Ignorar folha-de-obra (somente informativo)',
                        variable=self.ignorar_var).grid(row=2,column=0,columnspan=4,
                                                       sticky='w',pady=6)
        acoes=ttk.Frame(parent)
        acoes.grid(row=3,column=0,columnspan=4,sticky='ew',pady=(4,10))
        ttk.Button(acoes,text='Nova fila',command=self.nova).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Salvar fila',command=self.salvar,bootstyle=SUCCESS).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Ativar / Desativar',command=self.alternar).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Excluir fila',command=self.excluir,bootstyle=DANGER).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Atualizar lista',command=self.atualizar).pack(side=tk.RIGHT,padx=3)

        lista=ttk.Frame(parent)
        lista.grid(row=4,column=0,columnspan=4,sticky='nsew')
        lista.rowconfigure(0,weight=1)
        lista.columnconfigure(0,weight=1)
        self.tabela=ttk.Treeview(lista,columns=('nome','descricao','ignorar','ativo'),
                                 show='headings',selectmode='browse')
        for col,titulo,largura in [
                ('nome','Nome da fila',270),('descricao','Descricao',260),
                ('ignorar','Ignorar folha',110),('ativo','Situacao',90)]:
            self.tabela.heading(col,text=titulo)
            self.tabela.column(col,width=largura,anchor='w')
        self.tabela.grid(row=0,column=0,sticky='nsew')
        rolagem=ttk.Scrollbar(lista,orient=tk.VERTICAL,command=self.tabela.yview)
        rolagem.grid(row=0,column=1,sticky='ns')
        self.tabela.configure(yscrollcommand=rolagem.set)
        self.tabela.bind('<<TreeviewSelect>>',self.selecionar)

    def _aba_lote(self, parent):
        parent.columnconfigure(0,weight=1)
        parent.rowconfigure(1,weight=1)
        ttk.Label(parent,text='Cole um nome de fila por linha. Filas que ja existem serao ignoradas.').grid(
            row=0,column=0,sticky='w',pady=(4,10))
        self.texto_lote=tk.Text(parent,wrap='none',height=14,font=('Consolas',10))
        self.texto_lote.grid(row=1,column=0,sticky='nsew')
        ttk.Button(parent,text='Cadastrar filas da lista',bootstyle=SUCCESS,
                   command=self.importar).grid(row=2,column=0,sticky='e',pady=12)

    def atualizar(self):
        try:
            resultados=self.repo.listar_filas(self.equipamento['id'],incluir_inativas=True)
            self.filas={str(r['id']):r for r in resultados}
            anterior=str(self.fila_id) if self.fila_id else None
            antigos=self.tabela.get_children()
            if antigos:self.tabela.delete(*antigos)
            for r in resultados:
                self.tabela.insert('','end',iid=str(r['id']),values=(
                    r['nome'],r['descricao'],
                    'Sim' if r['ignorar_folha_obra'] else 'Nao',
                    'Ativa' if r['ativo'] else 'Inativa'))
            self.contador.config(text=f'{len(resultados)} filas cadastradas neste equipamento')
            if anterior in self.filas:
                self.tabela.selection_set(anterior)
                self.tabela.see(anterior)
                self.selecionar()
        except Exception as exc:
            messagebox.showerror('DPrint - Filas', f'Nao foi possivel consultar as filas.\n{exc}',parent=self)

    def nova(self):
        self.fila_id=None
        self.nome_var.set('')
        self.descricao_var.set('')
        self.ignorar_var.set(False)
        self.tabela.selection_remove(self.tabela.selection())

    def selecionar(self, _event=None):
        selecionados=self.tabela.selection()
        if not selecionados:return
        fila=self.filas.get(selecionados[0])
        if not fila:return
        self.fila_id=fila['id']
        self.nome_var.set(fila['nome'])
        self.descricao_var.set(fila['descricao'])
        self.ignorar_var.set(bool(fila['ignorar_folha_obra']))

    def salvar(self):
        try:
            self.fila_id=self.repo.salvar_fila(
                self.equipamento['id'],self.nome_var.get(),self.descricao_var.get(),
                self.ignorar_var.get(),self.fila_id)
            self.atualizar()
            messagebox.showinfo('DPrint - Filas','Fila salva com sucesso.',parent=self)
        except Exception as exc:
            messagebox.showerror('DPrint - Filas',str(exc),parent=self)

    def alternar(self):
        fila=self.filas.get(str(self.fila_id))
        if fila is None:
            messagebox.showwarning('DPrint - Filas','Selecione uma fila.',parent=self)
            return
        try:
            self.repo.alterar_ativo_fila(fila['id'],not bool(fila['ativo']))
            self.atualizar()
        except Exception as exc:
            messagebox.showerror('DPrint - Filas',str(exc),parent=self)

    def excluir(self):
        fila=self.filas.get(str(self.fila_id))
        if fila is None:
            messagebox.showwarning('DPrint - Filas','Selecione uma fila.',parent=self)
            return
        if not messagebox.askyesno('Confirmar exclusao',
                f"Excluir definitivamente a fila '{fila['nome']}' de {self.equipamento['nome']}?",
                parent=self):return
        try:
            self.repo.excluir_fila(self.equipamento['id'],fila['id'])
            self.nova()
            self.atualizar()
        except Exception as exc:
            messagebox.showerror('DPrint - Filas',str(exc),parent=self)

    def importar(self):
        nomes=self.texto_lote.get('1.0','end').splitlines()
        try:
            inseridos,ignorados=self.repo.cadastrar_filas_em_lote(self.equipamento['id'],nomes)
            self.atualizar()
            messagebox.showinfo('DPrint - Filas',
                f'{inseridos} fila(s) cadastrada(s).\n{ignorados} ja existente(s) ou duplicada(s).',parent=self)
        except Exception as exc:
            messagebox.showerror('DPrint - Filas',str(exc),parent=self)

    def fechar(self):
        try:self.grab_release()
        except tk.TclError:pass
        self.destroy()


class DPrintCadastroEquipamentosTab(ttk.Frame):
    """Equipamentos administrados dentro das Configuracoes protegidas por senha."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app=app
        self.equipamento_id=None
        self.equipamentos={}
        self._janela_filas=None
        self._montar_tela()

    def _montar_tela(self):
        self.columnconfigure(0,weight=1)
        self.rowconfigure(1,weight=1)
        formulario=ttk.LabelFrame(self,text='Cadastro central de equipamentos',padding=12)
        formulario.grid(row=0,column=0,sticky='ew',padx=10,pady=8)
        for coluna in (1,3,5):formulario.columnconfigure(coluna,weight=1)
        self.nome_var=tk.StringVar()
        self.ip_var=tk.StringVar()
        self.tipo_var=tk.StringVar(value='MIOLO')
        ttk.Label(formulario,text='Nome:').grid(row=0,column=0,sticky='w',padx=5)
        ttk.Entry(formulario,textvariable=self.nome_var).grid(row=0,column=1,sticky='ew',padx=5)
        ttk.Label(formulario,text='IP:').grid(row=0,column=2,sticky='w',padx=5)
        ttk.Entry(formulario,textvariable=self.ip_var).grid(row=0,column=3,sticky='ew',padx=5)
        ttk.Label(formulario,text='Uso:').grid(row=0,column=4,sticky='w',padx=5)
        ttk.Combobox(formulario,textvariable=self.tipo_var,
                     values=['MIOLO','CAPA','AMBOS'],state='readonly',width=12
                     ).grid(row=0,column=5,sticky='ew',padx=5)
        acoes=ttk.Frame(formulario)
        acoes.grid(row=1,column=0,columnspan=6,sticky='ew',pady=(12,0))
        ttk.Button(acoes,text='Novo equipamento',command=self.novo_equipamento).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Salvar equipamento',command=self.salvar_equipamento,
                   bootstyle=SUCCESS).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Ativar / Desativar',command=self.alternar_equipamento).pack(side=tk.LEFT,padx=3)
        ttk.Button(acoes,text='Gerenciar filas da maquina selecionada',
                   command=self.gerenciar_filas,bootstyle=PRIMARY).pack(side=tk.LEFT,padx=12)
        ttk.Button(acoes,text='Atualizar',command=self.atualizar).pack(side=tk.RIGHT,padx=3)

        painel=ttk.LabelFrame(self,text='Equipamentos cadastrados (duplo clique para ver as filas)',padding=8)
        painel.grid(row=1,column=0,sticky='nsew',padx=10,pady=5)
        painel.columnconfigure(0,weight=1)
        painel.rowconfigure(0,weight=1)
        self.lista_equip=ttk.Treeview(painel,columns=('nome','ip','tipo','ativo'),
                                      show='headings',selectmode='browse',height=15)
        for col,titulo,largura in [('nome','Equipamento',250),('ip','Endereco IP',155),
                                   ('tipo','Finalidade',130),('ativo','Situacao',100)]:
            self.lista_equip.heading(col,text=titulo)
            self.lista_equip.column(col,width=largura,anchor='w')
        self.lista_equip.grid(row=0,column=0,sticky='nsew')
        barra=ttk.Scrollbar(painel,orient=tk.VERTICAL,command=self.lista_equip.yview)
        barra.grid(row=0,column=1,sticky='ns')
        self.lista_equip.configure(yscrollcommand=barra.set)
        self.lista_equip.bind('<<TreeviewSelect>>',self.selecionar_equipamento)
        self.lista_equip.bind('<Double-1>',self._abrir_por_clique)
        ttk.Label(self,
                  text='As filas sao cadastradas separadamente por equipamento. '
                       'Nao interferem no processamento atual de Capa, Miolo ou Refazer.',
                  bootstyle=SECONDARY).grid(row=2,column=0,sticky='w',padx=15,pady=8)

    def _erro(self, exc):
        messagebox.showerror('DPrint - Equipamentos',
                             f'Nao foi possivel concluir a operacao.\n{exc}',parent=self)

    def atualizar(self):
        try:
            selecionado=str(self.equipamento_id) if self.equipamento_id else None
            itens=self.app.repositorio_equipamentos.listar_equipamentos(incluir_inativos=True)
            self.equipamentos={str(r['id']):r for r in itens}
            antigos=self.lista_equip.get_children()
            if antigos:self.lista_equip.delete(*antigos)
            for r in itens:
                self.lista_equip.insert('','end',iid=str(r['id']),values=(
                    r['nome'],r['ip'],r['tipo'],
                    'Ativo' if r['ativo'] else 'Inativo'))
            if selecionado in self.equipamentos:
                self.lista_equip.selection_set(selecionado)
                self.selecionar_equipamento()
            else:
                self.equipamento_id=None
            self.app.atualizar_listas_equipamentos()
        except Exception as exc:self._erro(exc)

    def novo_equipamento(self):
        self.equipamento_id=None
        self.nome_var.set('')
        self.ip_var.set('')
        self.tipo_var.set('MIOLO')
        selecionados=self.lista_equip.selection()
        if selecionados:self.lista_equip.selection_remove(*selecionados)

    def selecionar_equipamento(self,_event=None):
        selecao=self.lista_equip.selection()
        if not selecao:return
        row=self.equipamentos.get(selecao[0])
        if row is None:return
        self.equipamento_id=row['id']
        self.nome_var.set(row['nome'])
        self.ip_var.set(row['ip'])
        self.tipo_var.set(row['tipo'])

    def salvar_equipamento(self):
        try:
            self.equipamento_id=self.app.repositorio_equipamentos.salvar_equipamento(
                self.nome_var.get(),self.ip_var.get(),self.tipo_var.get(),self.equipamento_id)
            self.atualizar()
            messagebox.showinfo('DPrint','Equipamento salvo no cadastro central.',parent=self)
        except Exception as exc:self._erro(exc)

    def alternar_equipamento(self):
        row=self.equipamentos.get(str(self.equipamento_id))
        if not row:return
        ativo=not bool(row['ativo'])
        if not messagebox.askyesno('Confirmar',
                f"{'Ativar' if ativo else 'Desativar'} {row['nome']} em todas as estacoes?",
                parent=self):return
        try:
            self.app.repositorio_equipamentos.alterar_ativo_equipamento(row['id'],ativo)
            self.atualizar()
        except Exception as exc:self._erro(exc)

    def _abrir_por_clique(self,event):
        linha=self.lista_equip.identify_row(event.y)
        if linha:
            self.lista_equip.selection_set(linha)
            self.selecionar_equipamento()
            self.gerenciar_filas()

    def gerenciar_filas(self):
        row=self.equipamentos.get(str(self.equipamento_id))
        if row is None:
            messagebox.showwarning('DPrint - Filas',
                                   'Selecione um equipamento primeiro.',parent=self)
            return
        if self._janela_filas is not None and self._janela_filas.winfo_exists():
            self._janela_filas.lift()
            self._janela_filas.focus_set()
            return
        self._janela_filas=DPrintGerenciadorFilas(self,row)

class DPrintCadastroSetoresTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=14)
        self.app = app
        self.repo = app.repositorio_equipamentos
        self.dados = {}
        self.setor_id = None
        self.nome = tk.StringVar()
        self.tratamento = tk.StringVar(value=DPRINT_TRATAMENTOS_SETORES['padrao'])
        self.ativo = tk.BooleanVar(value=True)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(3, weight=1)
        ttk.Label(self, text='Nome do setor').grid(row=0, column=0, sticky='w', padx=(0, 8))
        entrada = ttk.Entry(self, textvariable=self.nome)
        entrada.grid(row=0, column=1, sticky='ew')
        ttk.Label(self, text='Tratamento do PDF').grid(row=1, column=0, sticky='w', pady=6)
        ttk.Combobox(self, textvariable=self.tratamento, state='readonly',
                     values=list(DPRINT_TRATAMENTOS_SETORES.values())).grid(row=1, column=1, sticky='ew')
        acoes = ttk.Frame(self)
        acoes.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(3, 10))
        ttk.Button(acoes, text='Novo setor', command=self._novo).pack(side='left')
        ttk.Button(acoes, text='Salvar setor', command=self._salvar, bootstyle=SUCCESS).pack(side='left', padx=8)
        ttk.Checkbutton(acoes, text='Ativo para novos retrabalhos', variable=self.ativo).pack(side='left', padx=6)
        host = ttk.Frame(self)
        host.grid(row=3, column=0, columnspan=2, sticky='nsew')
        host.columnconfigure(0, weight=1)
        host.rowconfigure(0, weight=1)
        self.lista = ttk.Treeview(host, columns=('nome', 'tratamento', 'estado'),
                                  show='headings', selectmode='browse')
        for coluna, titulo, largura in (
            ('nome', 'Setor', 200), ('tratamento', 'Tratamento do PDF', 230), ('estado', 'Situação', 90)
        ):
            self.lista.heading(coluna, text=titulo)
            self.lista.column(coluna, width=largura)
        self.lista.grid(row=0, column=0, sticky='nsew')
        rolagem = ttk.Scrollbar(host, command=self.lista.yview)
        rolagem.grid(row=0, column=1, sticky='ns')
        self.lista.configure(yscrollcommand=rolagem.set)
        self.lista.bind('<<TreeviewSelect>>', self._selecionar)

    def _novo(self):
        self.setor_id = None
        selecionados = self.lista.selection()
        if selecionados:
            self.lista.selection_remove(*selecionados)
        self.nome.set('')
        self.tratamento.set(DPRINT_TRATAMENTOS_SETORES['padrao'])
        self.ativo.set(True)

    def _selecionar(self, _event=None):
        selecao = self.lista.selection()
        if selecao:
            setor = self.dados[selecao[0]]
            self.setor_id = setor['id']
            self.nome.set(setor['nome'])
            self.tratamento.set(DPRINT_TRATAMENTOS_SETORES[setor['tratamento']])
            self.ativo.set(bool(setor['ativo']))

    def atualizar(self, setor_id=None):
        try:
            setores = self.repo.listar_setores(incluir_inativos=True)
        except DPrintCadastroErro as erro:
            messagebox.showerror('DPrint - Setores', str(erro), parent=self)
            return
        self._novo()
        self.lista.delete(*self.lista.get_children())
        self.dados = {str(r['id']): r for r in setores}
        for iid, setor in self.dados.items():
            self.lista.insert('', 'end', iid=iid, values=(
                setor['nome'], DPRINT_TRATAMENTOS_SETORES[setor['tratamento']],
                'Ativo' if setor['ativo'] else 'Inativo'))
        if str(setor_id) in self.dados:
            self.lista.selection_set(str(setor_id))
            self._selecionar()

    def _salvar(self):
        tratamento = next(codigo for codigo, rotulo in DPRINT_TRATAMENTOS_SETORES.items()
                          if rotulo == self.tratamento.get())
        try:
            setor_id = self.repo.salvar_setor(self.nome.get(), tratamento, self.ativo.get(), self.setor_id)
        except (DPrintCadastroErro, ValueError) as erro:
            messagebox.showerror('DPrint - Setores', str(erro), parent=self)
            return
        self.atualizar(setor_id)
        self.app.aba_refazer.atualizar_setores_refazer()


class DPrintCadastroPastasRefazerTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=14)
        self.app = app
        self.repo = app.repositorio_equipamentos
        self.versao = None
        self.campos = []
        self.columnconfigure(2, weight=1)
        ttk.Label(
            self, text='A pasta principal contém as pastas dos clientes. Cadastre até cinco pastas adicionais.',
            wraplength=680,
        ).grid(row=0, column=0, columnspan=5, sticky='w', pady=(0, 14))
        for coluna, texto in enumerate(('Pasta', 'Nome', 'Caminho', 'Estrutura')):
            ttk.Label(self, text=texto).grid(row=1, column=coluna, sticky='w', padx=(0, 8))
        for slot in range(6):
            linha = slot + 2
            nome, caminho, modo = tk.StringVar(), tk.StringVar(), tk.StringVar()
            self.campos.append((nome, caminho, modo))
            label = 'Principal' if slot == 0 else f'Adicional {slot}'
            ttk.Label(self, text=label).grid(row=linha, column=0, sticky='w', padx=(0, 8), pady=4)
            ttk.Entry(self, textvariable=nome, width=16).grid(row=linha, column=1, sticky='ew', padx=(0, 8))
            ttk.Entry(self, textvariable=caminho, width=22).grid(row=linha, column=2, sticky='ew', padx=(0, 8))
            tipos = DPRINT_MODOS_PASTAS_REFAZER
            estruturas = list(tipos.values()) if slot else [tipos['clientes'], tipos['clientes_pdf']]
            ttk.Combobox(self, textvariable=modo, values=estruturas, width=22,
                         state='readonly').grid(
                             row=linha, column=3, sticky='ew', padx=(0, 8))
            ttk.Button(self, text='Procurar…', command=lambda var=caminho: self._procurar(var)).grid(
                row=linha, column=4, sticky='w')
        acoes = ttk.Frame(self)
        acoes.grid(row=8, column=0, columnspan=5, sticky='ew', pady=(15, 0))
        self.salvar = ttk.Button(acoes, text='Salvar pastas', command=self._salvar, bootstyle=SUCCESS)
        self.salvar.pack(side='left', padx=(0, 8))
        ttk.Button(acoes, text='Recarregar', command=self.atualizar).pack(side='left')
        ttk.Label(self, text='Para remover uma pasta adicional, limpe o campo Caminho e salve.',
                  wraplength=680).grid(row=9, column=0, columnspan=5, sticky='w', pady=(8, 0))

    def _procurar(self, caminho):
        escolhido = filedialog.askdirectory(parent=self, title='Selecionar pasta de clientes ou lotes')
        if escolhido:
            caminho.set(escolhido)

    def atualizar(self):
        try:
            dados = self.repo.listar_pastas_refazer()
        except DPrintCadastroErro as erro:
            self.versao = None
            self.salvar.configure(state='disabled')
            messagebox.showerror('DPrint - Pastas de clientes', str(erro), parent=self)
            return
        self.versao = dados
        self.salvar.configure(state='normal')
        for pasta, (nome, caminho, modo) in zip(dados, self.campos):
            nome.set(pasta['nome'])
            caminho.set(pasta['caminho'])
            modo.set(DPRINT_MODOS_PASTAS_REFAZER[pasta['modo']])

    def _salvar(self):
        codigos = {rotulo: codigo for codigo, rotulo in DPRINT_MODOS_PASTAS_REFAZER.items()}
        pastas = [
            dict(slot=slot, nome=nome.get(), caminho=caminho.get(), modo=codigos.get(modo.get()))
            for slot, (nome, caminho, modo) in enumerate(self.campos)
        ]
        try:
            self.repo.salvar_pastas_refazer(pastas, self.versao)
        except (ValueError, DPrintCadastroErro) as erro:
            messagebox.showerror('DPrint - Pastas de clientes', str(erro), parent=self)
            return
        self.atualizar()
        self.app.aba_refazer.carregar_clientes(recarregar=True)
        messagebox.showinfo('DPrint - Pastas de clientes', 'Cadastro atualizado.', parent=self)


class DPrintBancosAdministrativos:
    """Backups externos e restauração dos bancos centrais do DPrint."""
    def __init__(self, equipamentos):
        self.equipamentos = equipamentos
        self.caminhos = {
            'equipamentos.db': Path(equipamentos.db_path),
            'impressoes.db': Path(DPRINT_BANCO_HISTORICO),
            'refazer.db': Path(DPRINT_BANCO_REFAZER),
        }

    @staticmethod
    def _uri_banco(caminho, modo='ro'):
        caminho = caminho.resolve()
        uri = caminho.as_uri()
        if caminho.drive.startswith('\\\\'):
            # SQLite espera um caminho UNC com autoridade vazia na URI.
            uri = 'file:////' + uri.removeprefix('file://')
        return f'{uri}?mode={modo}'

    def gerar_pacote(self, pasta_destino, vazio=False, *, acessos=None, admin=None):
        pasta_destino = Path(pasta_destino)
        tipo = 'DPrint_bancos_vazios' if vazio else 'DPrint_backup'
        destino = pasta_destino / f'{tipo}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}'
        with tempfile.TemporaryDirectory(prefix='gprint_', dir=pasta_destino) as temporario:
            pasta = Path(temporario) / 'bancos'
            pasta.mkdir()
            if vazio:
                self._preparar_bancos({nome: pasta / nome for nome in self.caminhos}, vazio=True)
            else:
                for nome, central in self.caminhos.items():
                    if not central.is_file():
                        raise ValueError(f'Não foi possível localizar {nome} na pasta central LOGS.')
                    with closing(sqlite3.connect(self._uri_banco(central), uri=True, timeout=15)) as origem:
                        with closing(sqlite3.connect(pasta / nome)) as copia:
                            origem.backup(copia)
                if acessos is not None:
                    pasta_acessos = pasta / 'ACESSOS'
                    pasta_acessos.mkdir()
                    acessos.exportar_backup(admin, pasta_acessos / 'acessos.db')
            pasta.rename(destino)
        return destino

    @staticmethod
    def _preparar_bancos(caminhos, vazio=False):
        DPrintEquipamentosRepository(caminhos['equipamentos.db']).preparar_banco(pastas_iniciais=not vazio)
        for nome, criar_schema in (
            ('impressoes.db', gprint_criar_schema_impressoes), ('refazer.db', gprint_criar_schema_refazer)
        ):
            with closing(sqlite3.connect(caminhos[nome], timeout=15)) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                criar_schema(conn)

    def importar_pacote(self, pasta_origem, *, acessos=None, admin=None):
        origem_acessos = Path(pasta_origem) / 'ACESSOS' / 'acessos.db'
        tem_acessos = origem_acessos.is_file()
        if tem_acessos:
            if acessos is None or admin is None:
                raise PermissionError('Entre como administrador para restaurar o banco de acessos.')
            if acessos.caminho.exists() and origem_acessos.samefile(acessos.caminho):
                raise ValueError('Selecione uma cópia do banco de acessos, fora da pasta central em uso.')
        fontes = {nome: Path(pasta_origem) / nome for nome in self.caminhos}
        for nome, caminho in fontes.items():
            if not caminho.is_file():
                raise ValueError(f'Arquivo obrigatório ausente na pasta selecionada: {nome}.')
            if any(central.exists() and caminho.samefile(central) for central in self.caminhos.values()):
                raise ValueError('Selecione uma pasta de backup diferente dos bancos centrais em uso.')

        estruturas = (
            ('main', 'equipamentos', ('id', 'nome', 'ip', 'tipo', 'ativo', 'criado_em')),
            ('main', 'filas', ('id', 'equipamento_id', 'nome', 'descricao', 'ignorar_folha_obra', 'ativo')),
            ('main', 'operadores', ('id', 'nome', 'ativo', 'criado_em')),
            ('main', 'setores_refazer', ('id', 'nome', 'tratamento', 'ativo')),
            ('main', 'pastas_clientes_refazer', ('slot', 'nome', 'caminho', 'modo')),
            ('impressoes', 'logs', (
                'id', 'data_hora', 'lote', 'pilha', 'arquivo', 'maquina', 'ip', 'formato',
                'modo', 'quantidade', 'status', 'erro', 'copia', 'usuario', 'montagem_ok', 'envio_ok')),
            ('impressoes', 'gprint_ids_recebidos', ('evento_id', 'data_hora')),
            ('refazer', 'refazer_registros', DPRINT_REFAZER_CAMPOS),
        )
        aliases = dict(zip(self.caminhos, ('main', 'impressoes', 'refazer')))
        self._preparar_bancos(self.caminhos)
        with closing(sqlite3.connect(self.caminhos['equipamentos.db'], uri=True, timeout=15)) as conn, conn:
            conn.execute('PRAGMA foreign_keys = ON')
            conn.execute('PRAGMA trusted_schema = OFF')
            for nome, alias in aliases.items():
                if alias != 'main':
                    conn.execute(f'ATTACH DATABASE ? AS {alias}', (str(self.caminhos[nome]),))
                conn.execute(f'ATTACH DATABASE ? AS origem_{alias}', (self._uri_banco(fontes[nome]),))
                modo = conn.execute(f'PRAGMA {alias}.journal_mode').fetchone()[0]
                if modo not in ('delete', 'truncate', 'persist'):
                    raise ValueError(f'{nome}: modo de journal {modo} incompatível com restauração conjunta.')
                conn.execute(f'PRAGMA {alias}.synchronous = FULL')
            if tem_acessos:
                conn.execute('ATTACH DATABASE ? AS acessos', (self._uri_banco(acessos.caminho, modo='rw'),))
                conn.execute('ATTACH DATABASE ? AS origem_acessos', (self._uri_banco(origem_acessos),))
                modo = conn.execute('PRAGMA acessos.journal_mode').fetchone()[0]
                if modo not in ('delete', 'truncate', 'persist'):
                    raise ValueError(f'acessos.db: modo de journal {modo} incompatível com restauração conjunta.')
                conn.execute('PRAGMA acessos.synchronous = FULL')
            conn.execute('BEGIN IMMEDIATE')
            operacoes = []
            for alias, tabela, colunas in estruturas:
                origem = f'origem_{alias}'
                objeto = conn.execute(
                    f'SELECT type FROM {origem}.sqlite_schema WHERE name=?', (tabela,)).fetchone()
                if objeto is None and tabela in ('pastas_clientes_refazer', 'setores_refazer'):
                    continue  # Preserva cadastros que ainda não existiam no backup.
                if objeto is None and tabela == 'gprint_ids_recebidos':
                    operacoes.append((alias, tabela, None))
                    continue
                disponiveis = {r[1] for r in conn.execute(f'PRAGMA {origem}.table_info({tabela})')}
                if objeto != ('table',) or not set(colunas) <= disponiveis:
                    raise ValueError(f'O backup não tem uma estrutura compatível para {tabela}.')
                if alias == 'impressoes' and tabela == 'logs' and 'cliente' in disponiveis:
                    colunas = (*colunas, 'cliente')
                if tabela == 'pastas_clientes_refazer':
                    slots = conn.execute(f'SELECT slot FROM {origem}.{tabela} ORDER BY slot').fetchall()
                    if slots != [(slot,) for slot in range(6)]:
                        raise ValueError('O backup de pastas precisa ter os seis espaços de cadastro.')
                operacoes.append((alias, tabela, ', '.join(colunas)))

            for alias, tabela, _ in reversed(operacoes):
                conn.execute(f'DELETE FROM {alias}.{tabela}')
            for alias, tabela, colunas in operacoes:
                if colunas:
                    conn.execute(f'INSERT INTO {alias}.{tabela} ({colunas}) '
                                 f'SELECT {colunas} FROM origem_{alias}.{tabela}')
            if tem_acessos:
                conn.row_factory = sqlite3.Row
                acessos.restaurar_backup(conn, admin)
        return tem_acessos


class DPrintBancoAdministrativoTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=18)
        self.app = app
        self.bancos = DPrintBancosAdministrativos(app.repositorio_equipamentos)
        self.columnconfigure(0, weight=1)
        ttk.Label(self, text='Bancos centrais da pasta LOGS', font=('Segoe UI', 12, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(self, text='equipamentos.db  |  impressoes.db  |  refazer.db  |  ACESSOS/acessos.db').grid(
            row=1, column=0, columnspan=2, sticky='w', pady=(5, 14))
        opcoes = (
            ('Exportar bancos', 'Salva cadastros, histórico, retrabalho, usuários e limites do Miolo.', self._exportar),
            ('Importar bancos', 'Restaura os dados operacionais e recupera usuários e limites presentes no backup.', self._importar),
            ('Gerar bancos vazios', 'Cria os bancos operacionais para iniciar uma instalação com um novo administrador.',
             self._gerar_vazios),
        )
        for linha, (titulo, descricao, acao) in enumerate(opcoes, 2):
            ttk.Label(self, text=descricao, wraplength=490).grid(
                row=linha, column=0, sticky='w', pady=7, padx=(0, 12))
            ttk.Button(self, text=titulo, command=acao).grid(row=linha, column=1, sticky='ew', pady=7)

    def _exportar(self):
        self._salvar_pacote('Exportar bancos', vazio=False)

    def _gerar_vazios(self):
        self._salvar_pacote('Gerar bancos vazios', vazio=True)

    def _salvar_pacote(self, titulo, vazio):
        destino = filedialog.askdirectory(parent=self, title=f'{titulo} — escolha a pasta de destino')
        if not destino:
            return
        try:
            if not self.app.permitir_trabalho():
                return
            pasta = self.bancos.gerar_pacote(destino, vazio=vazio,
                                            acessos=self.app.acessos, admin=self.app.conta)
        except (ValueError, DPrintCadastroErro, OSError, sqlite3.Error) as erro:
            messagebox.showerror(titulo, str(erro), parent=self)
        else:
            messagebox.showinfo(titulo, f'Arquivos salvos em:\n{pasta}', parent=self)

    def _importar(self):
        origem = filedialog.askdirectory(
            parent=self, title='Selecione a pasta do backup do DPrint')
        if not origem or not messagebox.askyesno(
            'DPrint - Confirmar restauração',
            'Substituir os cadastros, o histórico de impressões e os registros de retrabalho '
            'pelos dados da pasta selecionada? Se houver dados de acesso, contas de operadores '
            'com o mesmo login serão atualizadas. O administrador atual será preservado.\n\n'
            'A alteração vale para todas as estações que usam os bancos centrais.',
            parent=self,
        ):
            return
        try:
            if not self.app.permitir_trabalho():
                return
            restaurou_acessos = self.bancos.importar_pacote(
                origem, acessos=self.app.acessos, admin=self.app.conta)
            if restaurou_acessos:
                self.app.atualizar_horario_saida(self.app.acessos.verificar_sessao(self.app.conta))
        except (ValueError, DPrintCadastroErro, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Importar bancos', str(erro), parent=self)
            return
        self.app.aba_config.atualizar_cadastros_apos_importacao()
        mensagem = 'Os bancos operacionais foram restaurados.'
        if restaurou_acessos:
            mensagem += ('\nUsuários, política de sessão e limites do Miolo também foram recuperados. '
                         'Habilite novamente a troca de senha pelo perfil para os operadores que precisarem.')
        messagebox.showinfo('DPrint - Importar bancos', mensagem, parent=self)


# A base de acesso fica em uma pasta com permissões próprias.
DPRINT_PERFIS = {
    'impressao': 'Impressão',
    'preimpressao': 'Pré-impressão',
    'admin': 'Administrador',
}
DPRINT_VERSAO_EXE = re.compile(r'DPrint_(\d{8})_(\d{6})_(\d{3})\.exe', re.IGNORECASE)
DPRINT_INTERVALO_SESSAO = 3600


def dprint_ler_versao():
    """Lê a versão única do app, tanto no Python quanto no EXE empacotado."""
    raiz = Path(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))))
    arquivo = raiz / 'VERSAO_DPRINT.txt'
    try:
        versao = arquivo.read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeError):
        return '0.16.0'
    return versao if re.fullmatch(r'(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)', versao) else '0.16.0'


DPRINT_VERSAO = dprint_ler_versao()


@dataclass(frozen=True)
class DPrintConta:
    login: str
    perfil: str
    revisao: int
    nome: str = ''
    revisao_senha: str = ''

    @property
    def admin(self):
        return self.perfil == 'admin'

    @property
    def preimpressao(self):
        return self.perfil in ('admin', 'preimpressao')


class DPrintAcessos:
    def __init__(self, caminho=DPRINT_BANCO_ACESSOS):
        self.caminho = Path(caminho)

    @contextmanager
    def _conectar(self, escrita=False, criar=False, caminho=None):
        modo = 'rwc' if criar else 'rw' if escrita else 'ro'
        uri = (caminho or self.caminho).absolute().as_uri()
        if uri.startswith('file://') and not uri.startswith('file:///'):
            uri = 'file:////' + uri.removeprefix('file://')
        with closing(sqlite3.connect(f'{uri}?mode={modo}', uri=True, timeout=5)) as con, con:
            con.row_factory = sqlite3.Row
            con.execute('PRAGMA trusted_schema = OFF')
            if escrita or criar:
                con.execute('BEGIN IMMEDIATE')
            yield con

    @staticmethod
    def _login(login):
        login = login.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,31}', login):
            raise ValueError('Use de 3 a 32 caracteres no login: letras sem acento, números, ponto, hífen ou _.')
        return login

    @staticmethod
    def _hash(senha, sal):
        return hashlib.pbkdf2_hmac('sha256', senha.encode('utf-8'), sal, 600_000)

    @classmethod
    def _nova_credencial(cls, senha, perfil='impressao'):
        minimo = gprint_minimo_senha(perfil)
        if not minimo <= len(senha) <= 128 or not senha.strip():
            raise ValueError(f'A senha precisa ter de {minimo} a 128 caracteres.')
        sal = os.urandom(32)
        return sal, cls._hash(senha, sal)

    def criar_primeiro_admin(self, login, senha):
        login = self._login(login)
        sal, segredo = self._nova_credencial(senha, 'admin')
        self.caminho.parent.mkdir(exist_ok=True)
        with self._conectar(criar=True) as con:
            con.execute("""CREATE TABLE IF NOT EXISTS contas (
                login TEXT PRIMARY KEY COLLATE NOCASE,
                perfil TEXT NOT NULL CHECK(perfil IN ('admin','impressao','preimpressao')),
                sal BLOB NOT NULL, segredo BLOB NOT NULL,
                ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0,1)),
                revisao INTEGER NOT NULL DEFAULT 1,
                nome TEXT NOT NULL DEFAULT '',
                troca_pessoal INTEGER NOT NULL DEFAULT 0,
                excluido INTEGER NOT NULL DEFAULT 0
            )""")
            con.execute("""CREATE TABLE IF NOT EXISTS politica (
                id INTEGER PRIMARY KEY CHECK(id=1), hora_saida TEXT NOT NULL DEFAULT ''
            )""")
            if con.execute('SELECT 1 FROM contas LIMIT 1').fetchone():
                raise ValueError('O cadastro inicial do administrador já foi concluído.')
            con.execute('INSERT INTO contas(login,perfil,sal,segredo) VALUES (?,?,?,?)',
                        (login, 'admin', sal, segredo))
            con.execute('INSERT INTO politica(id) VALUES (1)')
            self._criar_limites_miolo(con)

    @staticmethod
    def _conta(linha, revisao_senha=''):
        nome = linha['nome'] if 'nome' in linha.keys() else ''
        return DPrintConta(linha['login'], linha['perfil'], linha['revisao'], nome, revisao_senha)

    @staticmethod
    def _troca_pessoal(linha):
        return (linha['perfil'] != 'admin' and 'troca_pessoal' in linha.keys()
                and bool(linha['troca_pessoal']))

    def _caminho_senha(self, login):
        # O cadastro central continua restrito. A estação recebe escrita apenas na pasta da conta.
        return self.caminho.parent / 'SENHAS' / self._login(login) / 'senha.db'

    @staticmethod
    def _credencial_base(linha):
        return linha['sal'], linha['segredo'], ''

    def _ler_senha_pessoal(self, con, linha):
        senha = con.execute('SELECT sal, segredo, revisao FROM senha WHERE id=1 AND referencia=?',
                            (linha['segredo'],)).fetchone()
        if senha is None:
            return self._credencial_base(linha)
        sal, segredo, revisao = senha
        if (not isinstance(sal, bytes) or len(sal) != 32 or not isinstance(segredo, bytes)
                or len(segredo) != 32 or not isinstance(revisao, str) or not revisao):
            raise sqlite3.DatabaseError('Credencial pessoal inválida.')
        return sal, segredo, revisao

    def _credencial_vigente(self, linha):
        if self._troca_pessoal(linha) and linha['segredo']:
            with self._conectar(caminho=self._caminho_senha(linha['login'])) as con:
                return self._ler_senha_pessoal(con, linha)
        return self._credencial_base(linha)

    def _nome_vigente(self, linha):
        nome_base = linha['nome'] if 'nome' in linha.keys() else ''
        if self._troca_pessoal(linha):
            try:
                with self._conectar(caminho=self._caminho_senha(linha['login'])) as con:
                    if con.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='perfil'").fetchone():
                        perfil = con.execute('SELECT nome FROM perfil WHERE id=1').fetchone()
                        if perfil and isinstance(perfil[0], str) and 1 <= len(perfil[0]) <= 80:
                            return perfil[0].upper()
            except (OSError, sqlite3.Error):
                logging.warning('Não foi possível consultar o nome de %s.', linha['login'])
        return nome_base

    @staticmethod
    def _salvar_preferencias_sql(con, login, valores, banco='main'):
        con.execute(f"""CREATE TABLE IF NOT EXISTS {banco}.preferencias_usuario (
            login TEXT PRIMARY KEY, valores TEXT NOT NULL
        )""")
        con.execute(f"""INSERT INTO {banco}.preferencias_usuario(login,valores) VALUES (?,?)
                     ON CONFLICT(login) DO UPDATE SET valores=excluded.valores""",
                    (login, json.dumps(valores, ensure_ascii=False, allow_nan=False)))

    @staticmethod
    def _ler_preferencias_sql(con, login, banco='main'):
        tabela = con.execute(f"""SELECT 1 FROM {banco}.sqlite_schema
                                 WHERE type='table' AND name='preferencias_usuario'""").fetchone()
        if not tabela:
            return {}
        linha = con.execute(f'SELECT valores FROM {banco}.preferencias_usuario WHERE login=?',
                            (login,)).fetchone()
        return gprint_validar_preferencias(json.loads(linha[0])) if linha else {}

    def ler_preferencias(self, conta):
        with self._conectar() as con:
            linha = self._validar_conta(con, conta)
            valores = self._ler_preferencias_sql(con, conta.login)
        if self._troca_pessoal(linha):
            with self._conectar(caminho=self._caminho_senha(conta.login)) as con:
                valores.update(self._ler_preferencias_sql(con, conta.login))
        return valores

    def salvar_preferencias(self, conta, alteracoes):
        alteracoes = gprint_validar_preferencias(alteracoes)
        if conta.admin:
            with self._conectar(escrita=True) as con:
                self._validar_conta(con, conta, admin=True)
                valores = self._ler_preferencias_sql(con, conta.login)
                self._salvar_preferencias_sql(con, conta.login, valores | alteracoes)
            return
        with self._conectar() as con:
            linha = self._validar_conta(con, conta)
            if not self._troca_pessoal(linha):
                raise PermissionError('Peça à Administração Central para habilitar a edição do seu perfil.')
        with self._conectar(escrita=True, caminho=self._caminho_senha(conta.login)) as con:
            if self._ler_senha_pessoal(con, linha)[2] != conta.revisao_senha:
                raise PermissionError('A senha foi alterada. Saia e entre novamente.')
            valores = self._ler_preferencias_sql(con, conta.login)
            self._salvar_preferencias_sql(con, conta.login, valores | alteracoes)

    def preparar_troca_senha(self, admin, login):
        """Provisiona somente o arquivo que poderá ser alterado pelo operador."""
        login = self._login(login)
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, admin, admin=True)
            linha = con.execute('SELECT * FROM contas WHERE login=?', (login,)).fetchone()
            if not linha or linha['perfil'] == 'admin' or self._excluida(linha):
                raise ValueError('Selecione uma conta de operador.')
            caminho = self._caminho_senha(login)
            caminho.parent.mkdir(parents=True, exist_ok=True)
            with self._conectar(criar=True, caminho=caminho) as senha:
                senha.execute("""CREATE TABLE IF NOT EXISTS senha (
                    id INTEGER PRIMARY KEY CHECK(id=1), referencia BLOB NOT NULL,
                    sal BLOB NOT NULL, segredo BLOB NOT NULL, revisao TEXT NOT NULL
                )""")
                if not self._troca_pessoal(linha):
                    senha.execute('DELETE FROM senha WHERE id=1')
                    senha.execute('DROP TABLE IF EXISTS perfil')
                    senha.execute('DROP TABLE IF EXISTS preferencias_usuario')
            if not self._tem_coluna_contas(con, 'troca_pessoal'):
                con.execute('ALTER TABLE contas ADD COLUMN troca_pessoal INTEGER NOT NULL DEFAULT 0')
            con.execute('UPDATE contas SET troca_pessoal=1 WHERE login=?', (login,))
        return caminho.parent

    @staticmethod
    def _hora_saida(con):
        linha = con.execute('SELECT hora_saida FROM politica WHERE id=1').fetchone()
        if linha is None:
            raise sqlite3.DatabaseError('Política de sessão não cadastrada.')
        return linha[0]

    def autenticar(self, login, senha):
        if len(login) > 128 or len(senha) > 128:
            raise ValueError('Usuário ou senha inválidos.')
        login = login.strip().lower()
        with self._conectar() as con:
            linha = con.execute('SELECT * FROM contas WHERE login=?', (login,)).fetchone()
            horario = self._hora_saida(con)
        sal, segredo, revisao = (self._credencial_vigente(linha) if linha and linha['ativo'] and not self._excluida(linha)
                                 else (bytes(32), b'', ''))
        calculado = self._hash(senha, sal or bytes(32))
        if not hmac.compare_digest(calculado, segredo):
            raise ValueError('Usuário ou senha inválidos.')
        return replace(self._conta(linha, revisao), nome=self._nome_vigente(linha)), horario

    def _validar_conta(self, con, conta, admin=False, banco='main'):
        linha = con.execute(f'SELECT * FROM {banco}.contas WHERE login=?', (conta.login,)).fetchone()
        if (linha is None or not linha['ativo'] or self._excluida(linha)
                or replace(self._conta(linha, conta.revisao_senha), nome=conta.nome) != conta):
            raise PermissionError('A sessão foi alterada. Saia e entre novamente.')
        if admin and not conta.admin:
            raise PermissionError('Operação disponível apenas ao administrador.')
        if self._credencial_vigente(linha)[2] != conta.revisao_senha:
            raise PermissionError('A senha foi alterada. Saia e entre novamente.')
        return linha

    def verificar_sessao(self, conta):
        with self._conectar() as con:
            self._validar_conta(con, conta)
            return self._hora_saida(con)

    def listar(self, admin):
        with self._conectar() as con:
            self._validar_conta(con, admin, admin=True)
            nome = 'nome' if self._tem_coluna_contas(con, 'nome') else "'' AS nome"
            troca = 'troca_pessoal' if self._tem_coluna_contas(con, 'troca_pessoal') else '0 AS troca_pessoal'
            contas = con.execute(f"""SELECT login, perfil, ativo, {nome},
                                     {troca},
                                     length(segredo)>0 AS tem_senha
                                     FROM contas WHERE {self._contas_visiveis(con)} ORDER BY login""").fetchall()
            return [dict(linha, nome=self._nome_vigente(linha)) for linha in contas], self._hora_saida(con)

    def listar_perfis(self, conta):
        with self._conectar() as con:
            self._validar_conta(con, conta)
            return [replace(self._conta(linha), nome=self._nome_vigente(linha)) for linha in con.execute(f"""
                SELECT * FROM contas
                WHERE ativo=1 AND length(segredo)>0 AND {self._contas_visiveis(con)} ORDER BY login
            """)]

    def listar_logins(self):
        with self._conectar() as con:
            linhas = con.execute(f"""SELECT * FROM contas
                WHERE ativo=1 AND length(segredo)>0 AND {self._contas_visiveis(con)}""").fetchall()
        return sorted(((self._nome_vigente(linha) or linha['login'], linha['login']) for linha in linhas),
                      key=lambda item: (gprint_chave_nome_login(item[0]), item[1]))

    @staticmethod
    def _tem_coluna_contas(con, nome):
        return any(coluna['name'] == nome for coluna in con.execute('PRAGMA table_info(contas)'))

    @staticmethod
    def _excluida(linha):
        return 'excluido' in linha.keys() and bool(linha['excluido'])

    def _contas_visiveis(self, con):
        return 'excluido=0' if self._tem_coluna_contas(con, 'excluido') else '1'

    def excluir(self, admin, login):
        """Revoga o acesso e reserva o login que identifica o histórico já gravado."""
        login = self._login(login)
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, admin, admin=True)
            linha = con.execute('SELECT * FROM contas WHERE login=?', (login,)).fetchone()
            if not linha or linha['perfil'] == 'admin' or self._excluida(linha):
                raise ValueError('Selecione uma conta de operador que esteja cadastrada.')
            if not self._tem_coluna_contas(con, 'excluido'):
                con.execute('ALTER TABLE contas ADD COLUMN excluido INTEGER NOT NULL DEFAULT 0')
            if self._tem_coluna_contas(con, 'nome'):
                con.execute("UPDATE contas SET nome='' WHERE login=?", (login,))
            con.execute("""UPDATE contas SET excluido=1, ativo=0, sal=?, segredo=?, revisao=revisao+1
                           WHERE login=?""", (b'', b'', login))

    def salvar(self, admin, login, perfil, ativo=True, senha=None, criar=False, nome=""):
        login = self._login(login)
        if perfil not in DPRINT_PERFIS or (perfil == 'admin' and not criar):
            raise ValueError('Para alterar um perfil existente, escolha Impressão ou Pré-impressão.')
        credencial = self._nova_credencial(senha, perfil) if senha is not None else None
        if criar and credencial is None:
            raise ValueError('Informe a senha inicial.')
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, admin, admin=True)
            if criar:
                if perfil == 'admin':
                    con.execute('DROP INDEX IF EXISTS idx_admin_unico')
                if not self._tem_coluna_contas(con, 'nome'):
                    con.execute("ALTER TABLE contas ADD COLUMN nome TEXT NOT NULL DEFAULT ''")
                try:
                    con.execute('INSERT INTO contas(login,perfil,ativo,sal,segredo,nome) VALUES (?,?,?,?,?,?)',
                                (login, perfil, int(ativo), *credencial, nome))
                except sqlite3.IntegrityError as erro:
                    raise ValueError('Já existe uma conta com esse login.') from erro
            else:
                existente = con.execute('SELECT * FROM contas WHERE login=?', (login,)).fetchone()
                if existente is None or existente['perfil'] == 'admin' or self._excluida(existente):
                    raise ValueError('Selecione uma conta de Impressão ou Pré-impressão.')
                if credencial:
                    con.execute('UPDATE contas SET sal=?, segredo=?, revisao=revisao+1 WHERE login=?',
                                (*credencial, login))
                else:
                    con.execute("""UPDATE contas SET perfil=?, ativo=?, revisao=revisao+1
                                   WHERE login=? AND (perfil<>? OR ativo<>?)""",
                                (perfil, int(ativo), login, perfil, int(ativo)))

    def alterar_senha(self, conta, atual, nova):
        if len(atual) > 128:
            raise ValueError('Senha atual incorreta.')
        with self._conectar() as con:
            linha = self._validar_conta(con, conta)
        if not conta.admin and not self._troca_pessoal(linha):
            raise PermissionError('Solicite à Administração Central que habilite a troca de senha para esta conta.')
        sal_atual, segredo_atual, revisao_atual = self._credencial_vigente(linha)
        if revisao_atual != conta.revisao_senha:
            raise PermissionError('A senha foi alterada. Saia e entre novamente.')
        if not hmac.compare_digest(self._hash(atual, sal_atual), segredo_atual):
            raise ValueError('Senha atual incorreta.')
        sal, segredo = self._nova_credencial(nova, conta.perfil)
        if not conta.admin:
            caminho = self._caminho_senha(conta.login)
            revisao = uuid.uuid4().hex
            with self._conectar(escrita=True, caminho=caminho) as con:
                if self._ler_senha_pessoal(con, linha)[2] != conta.revisao_senha:
                    raise PermissionError('A senha foi alterada. Saia e entre novamente.')
                con.execute("""INSERT INTO senha(id,referencia,sal,segredo,revisao) VALUES (1,?,?,?,?)
                           ON CONFLICT(id) DO UPDATE SET referencia=excluded.referencia, sal=excluded.sal,
                                                        segredo=excluded.segredo, revisao=excluded.revisao""",
                            (linha['segredo'], sal, segredo, revisao))
            atualizada = replace(conta, revisao_senha=revisao)
            self.verificar_sessao(atualizada)
            return atualizada
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, conta, admin=True)
            con.execute('UPDATE contas SET sal=?, segredo=?, revisao=revisao+1 WHERE login=?',
                        (sal, segredo, conta.login))
        return replace(conta, revisao=conta.revisao + 1)

    def alterar_nome(self, conta, senha, nome):
        nome = ' '.join(nome.split()).upper()
        if not 1 <= len(nome) <= 80:
            raise ValueError('Informe um nome com até 80 caracteres.')
        if len(senha) > 128:
            raise ValueError('Senha atual incorreta.')
        with self._conectar() as con:
            linha = self._validar_conta(con, conta)
            sal, segredo, _ = self._credencial_vigente(linha)
        if not hmac.compare_digest(self._hash(senha, sal), segredo):
            raise ValueError('Senha atual incorreta.')
        if nome == conta.nome:
            return conta
        if not conta.admin:
            if not self._troca_pessoal(linha):
                raise PermissionError('Solicite à Administração Central que habilite a edição do seu perfil.')
            caminho = self._caminho_senha(conta.login)
            with self._conectar(escrita=True, caminho=caminho) as con:
                if self._ler_senha_pessoal(con, linha)[2] != conta.revisao_senha:
                    raise PermissionError('A senha foi alterada. Saia e entre novamente.')
                con.execute("""CREATE TABLE IF NOT EXISTS perfil (
                    id INTEGER PRIMARY KEY CHECK(id=1), nome TEXT NOT NULL
                )""")
                con.execute("""INSERT INTO perfil(id,nome) VALUES (1,?)
                               ON CONFLICT(id) DO UPDATE SET nome=excluded.nome""", (nome,))
            atualizada = replace(conta, nome=nome)
            self.verificar_sessao(atualizada)
            return atualizada
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, conta, admin=True)
            if not self._tem_coluna_contas(con, 'nome'):
                con.execute("ALTER TABLE contas ADD COLUMN nome TEXT NOT NULL DEFAULT ''")
            con.execute('UPDATE contas SET nome=?, revisao=revisao+1 WHERE login=?', (nome, conta.login))
        return replace(conta, nome=nome, revisao=conta.revisao + 1)

    @staticmethod
    def _criar_limites_miolo(con, banco='main'):
        con.execute(f"""CREATE TABLE IF NOT EXISTS {banco}.limites_miolo (
            login TEXT PRIMARY KEY COLLATE NOCASE REFERENCES contas(login),
            max_txt INTEGER NOT NULL CHECK(max_txt >= 0),
            montagens INTEGER NOT NULL CHECK(montagens BETWEEN 1 AND {MAX_MONTAGENS_SIMULTANEAS_MIOLO})
        )""")

    @staticmethod
    def _tem_limites_miolo(con, banco='main'):
        return con.execute(
            f"SELECT 1 FROM {banco}.sqlite_schema WHERE type='table' AND name='limites_miolo'"
        ).fetchone() is not None

    @staticmethod
    def _limites_miolo_validos(max_txt, montagens):
        if (not isinstance(max_txt, int) or not 0 <= max_txt <= 2**63 - 1
                or not isinstance(montagens, int) or not 1 <= montagens <= MAX_MONTAGENS_SIMULTANEAS_MIOLO):
            raise ValueError(f'Informe um limite de TXTs a partir de 0 e de 1 a '
                             f'{MAX_MONTAGENS_SIMULTANEAS_MIOLO} montagens simultâneas.')
        return max_txt, montagens

    def ler_limites_miolo(self, conta, login=None):
        with self._conectar() as con:
            self._validar_conta(con, conta, admin=login is not None)
            if self._tem_limites_miolo(con):
                linha = con.execute('SELECT max_txt, montagens FROM limites_miolo WHERE login=?',
                                    (login if login is not None else conta.login,)).fetchone()
                if linha is not None:
                    return self._limites_miolo_validos(*linha)
        return MAX_ARQUIVOS_TXT_MIOLO, 1

    def salvar_limites_miolo(self, admin, login, max_txt, montagens):
        login = self._login(login)
        limites = self._limites_miolo_validos(max_txt, montagens)
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, admin, admin=True)
            linha = con.execute('SELECT * FROM contas WHERE login=?', (login,)).fetchone()
            if linha is None or self._excluida(linha):
                raise ValueError('Selecione um usuário cadastrado.')
            self._criar_limites_miolo(con)
            con.execute("""INSERT INTO limites_miolo(login,max_txt,montagens) VALUES (?,?,?)
                          ON CONFLICT(login) DO UPDATE SET max_txt=excluded.max_txt, montagens=excluded.montagens""",
                        (login, *limites))

    def exportar_backup(self, admin, destino):
        with self._conectar() as origem, closing(sqlite3.connect(destino)) as copia, copia:
            origem.execute('BEGIN')
            self._validar_conta(origem, admin, admin=True)
            origem.backup(copia)
            if self._tem_coluna_contas(origem, 'troca_pessoal'):
                if not self._tem_coluna_contas(origem, 'nome'):
                    copia.execute("ALTER TABLE contas ADD COLUMN nome TEXT NOT NULL DEFAULT ''")
                for linha in origem.execute('SELECT * FROM contas WHERE troca_pessoal=1'):
                    sal, segredo, _ = self._credencial_vigente(linha)
                    copia.execute('UPDATE contas SET sal=?, segredo=?, nome=?, troca_pessoal=0 WHERE login=?',
                                  (sal, segredo, self._nome_vigente(linha), linha['login']))
                    login = linha['login']
                    with self._conectar(caminho=self._caminho_senha(login)) as pessoal:
                        valores = self._ler_preferencias_sql(origem, login)
                        valores.update(self._ler_preferencias_sql(pessoal, login))
                        if valores:
                            self._salvar_preferencias_sql(copia, login, valores)

    def restaurar_backup(self, con, admin):
        """Restaura os acessos na mesma transação dos demais bancos."""
        self._validar_conta(con, admin, admin=True, banco='acessos')
        contas = con.execute('SELECT * FROM origem_acessos.contas').fetchall()
        administradores = [linha['login'] for linha in contas if linha['perfil'] == 'admin']
        if not administradores:
            raise ValueError('O backup de acessos precisa conter um administrador.')
        politica = con.execute('SELECT hora_saida FROM origem_acessos.politica WHERE id=1').fetchone()
        if politica is None or (politica[0] and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', politica[0])):
            raise ValueError('O backup de acessos tem uma política de sessão inválida.')
        colunas = {linha['name'] for linha in con.execute('PRAGMA acessos.table_info(contas)')}
        for campo, definicao in (
            ('nome', "TEXT NOT NULL DEFAULT ''"),
            ('excluido', 'INTEGER NOT NULL DEFAULT 0'),
            ('troca_pessoal', 'INTEGER NOT NULL DEFAULT 0'),
        ):
            if campo not in colunas:
                con.execute(f'ALTER TABLE acessos.contas ADD COLUMN {campo} {definicao}')

        locais = {linha['login'] for linha in con.execute(
            "SELECT login FROM acessos.contas WHERE perfil='admin'")}
        logins = {login: login for login in administradores if login in locais}
        if len(administradores) == 1 and not logins:
            logins[administradores[0]] = admin.login
        for linha in contas:
            perfil = linha['perfil']
            if perfil == 'admin':
                continue
            login = self._login(linha['login'])
            sal, segredo, _ = self._credencial_base(linha)
            excluida = self._excluida(linha)
            ativo = linha['ativo']
            if login in locais:
                raise ValueError(f'O login de operador {login} no backup coincide com uma conta administrativa.')
            if (perfil not in ('impressao', 'preimpressao') or ativo not in (0, 1)
                    or self._troca_pessoal(linha)
                    or not isinstance(sal, bytes) or not isinstance(segredo, bytes)
                    or (len(sal), len(segredo)) not in ((0, 0), (32, 32))):
                raise ValueError(f'Credencial inválida no backup para {login}. Use um backup exportado pelo DPrint.')
            con.execute("""INSERT INTO acessos.contas (login,perfil,ativo,sal,segredo,nome,excluido,troca_pessoal)
                        VALUES (?,?,?,?,?,?,?,0) ON CONFLICT(login) DO UPDATE SET
                        perfil=excluded.perfil, ativo=excluded.ativo, sal=excluded.sal, segredo=excluded.segredo,
                        nome=excluded.nome, excluido=excluded.excluido, troca_pessoal=0, revisao=contas.revisao+1""",
                        (login, perfil, ativo, sal, segredo, self._conta(linha).nome, int(excluida)))
            logins[linha['login']] = login

        if self._tem_limites_miolo(con, 'origem_acessos'):
            self._criar_limites_miolo(con, 'acessos')
            con.executemany('DELETE FROM acessos.limites_miolo WHERE login=?',
                            ((login,) for login in logins.values()))
            for login, max_txt, montagens in con.execute('SELECT login,max_txt,montagens FROM origem_acessos.limites_miolo'):
                if login in logins:
                    con.execute('INSERT INTO acessos.limites_miolo(login,max_txt,montagens) VALUES (?,?,?)',
                                (logins[login], *self._limites_miolo_validos(max_txt, montagens)))
        for login_origem, login_destino in logins.items():
            valores = self._ler_preferencias_sql(con, login_origem, 'origem_acessos')
            if valores:
                self._salvar_preferencias_sql(con, login_destino, valores, 'acessos')
        con.execute('UPDATE acessos.politica SET hora_saida=? WHERE id=1', (politica[0],))

    def salvar_horario(self, admin, hora):
        hora = hora.strip()
        if hora and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', hora):
            raise ValueError('Informe o horário no formato HH:MM, de 00:00 a 23:59.')
        with self._conectar(escrita=True) as con:
            self._validar_conta(con, admin, admin=True)
            con.execute('UPDATE politica SET hora_saida=? WHERE id=1', (hora,))


def gprint_proxima_saida(inicio, horario):
    if not horario:
        return None
    hora, minuto = map(int, horario.split(':'))
    limite = inicio.replace(hour=hora, minute=minuto, second=0, microsecond=0)
    return limite if limite > inicio else limite + timedelta(days=1)


def gprint_buscar_atualizacao(executavel):
    """Compara a versão local pelo manifesto; usa listagem como fallback legado."""
    executavel = Path(executavel)
    versao_atual = DPRINT_VERSAO_EXE.fullmatch(executavel.name)
    if versao_atual is None:
        return None
    pasta_publicacao = Path(DPRINT_PUBLICACAO)
    try:
        nome_publicado = (pasta_publicacao / 'DPrint_atual.txt').read_text(encoding='utf-8-sig').strip()
    except OSError:
        nome_publicado = ''
    if Path(nome_publicado).name == nome_publicado:
        arquivo_novo = pasta_publicacao / nome_publicado
        candidato = DPRINT_VERSAO_EXE.fullmatch(arquivo_novo.name)
        try:
            if candidato and arquivo_novo.is_file():
                return arquivo_novo if candidato.groups() > versao_atual.groups() else None
        except OSError:
            return None
    try:
        versoes_remotas = []
        for arquivo in pasta_publicacao.glob('DPrint_*.exe'):
            candidato = DPRINT_VERSAO_EXE.fullmatch(arquivo.name)
            if candidato and arquivo.is_file():
                versoes_remotas.append((candidato.groups(), arquivo))
    except OSError:
        return None
    if not versoes_remotas:
        return None
    versao_nova, arquivo_novo = max(versoes_remotas, key=lambda item: item[0])
    return arquivo_novo if versao_nova > versao_atual.groups() else None


def gprint_minimo_senha(perfil):
    return 7


def gprint_solicitar_nova_senha(parent, titulo, perfil='impressao'):
    minimo = gprint_minimo_senha(perfil)
    senha = simpledialog.askstring(titulo, f'Nova senha ({minimo} a 128 caracteres)', show='*', parent=parent)
    if senha is None:
        return None
    confirmacao = simpledialog.askstring(titulo, 'Confirme a nova senha', show='*', parent=parent)
    if confirmacao is None:
        return None
    if senha != confirmacao:
        raise ValueError('As senhas digitadas não coincidem.')
    return senha


class DPrintCadastroContasTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=14)
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.tabela = ttk.Treeview(self, columns=('nome', 'login', 'perfil', 'ativo', 'troca'),
                                   show='headings', selectmode='browse', height=8)
        for coluna, texto, largura in (('nome', 'Nome do operador', 175), ('login', 'Login', 135),
                                      ('perfil', 'Perfil', 125), ('ativo', 'Situação', 115),
                                      ('troca', 'Edição do perfil', 120)):
            self.tabela.heading(coluna, text=texto)
            self.tabela.column(coluna, width=largura, minwidth=75)
        self.tabela.grid(row=0, column=0, sticky='nsew')
        barra = ttk.Scrollbar(self, command=self.tabela.yview)
        barra.grid(row=0, column=1, sticky='ns')
        self.tabela.configure(yscrollcommand=barra.set)
        self.tabela.bind('<<TreeviewSelect>>', self._selecionar)

        formulario = ttk.Frame(self)
        formulario.grid(row=1, column=0, sticky='ew', pady=(12, 6))
        self.login = tk.StringVar()
        self.perfil = tk.StringVar(value=DPRINT_PERFIS['impressao'])
        self.ativo = tk.BooleanVar(value=True)
        ttk.Label(formulario, text='Login ou nome').pack(side='left')
        ttk.Entry(formulario, textvariable=self.login, width=19).pack(side='left', padx=(6, 12))
        ttk.Combobox(formulario, textvariable=self.perfil, state='readonly', width=19,
                     values=list(DPRINT_PERFIS.values())).pack(side='left')
        ttk.Checkbutton(formulario, text='Ativo', variable=self.ativo).pack(side='left', padx=12)
        ttk.Button(formulario, text='Excluir conta', command=self._excluir, bootstyle='danger-outline'
                   ).pack(side='right')

        acoes = ttk.Frame(self)
        acoes.grid(row=2, column=0, sticky='w')
        for texto, acao in (
            ('Criar usuário', lambda: self._salvar(criar=True)),
            ('Salvar perfil e situação', self._salvar),
            ('Redefinir senha', lambda: self._salvar(redefinir=True)),
            ('Habilitar edição do perfil', self._habilitar_troca),
        ):
            ttk.Button(acoes, text=texto, command=acao).pack(side='left', padx=(0, 8))

        politica = ttk.LabelFrame(self, text='Sessão', padding=10)
        politica.grid(row=3, column=0, sticky='ew', pady=(14, 0))
        self.horario = tk.StringVar()
        ttk.Label(politica, text='Saída diária (HH:MM)').pack(side='left')
        ttk.Entry(politica, textvariable=self.horario, width=8).pack(side='left', padx=8)
        ttk.Button(politica, text='Salvar horário', command=self._salvar_horario).pack(side='left')
        ttk.Label(politica, text='Em branco desativa').pack(side='left', padx=8)

    def atualizar(self):
        try:
            contas, horario = self.app.acessos.listar(self.app.conta)
        except (OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Acessos', str(erro), parent=self)
            return
        self.contas = {linha['login']: linha for linha in contas}
        self.tabela.delete(*self.tabela.get_children())
        for linha in contas:
            situacao = ('Inativo' if not linha['ativo'] else
                        'Ativo' if linha['tem_senha'] else 'Senha pendente')
            self.tabela.insert('', 'end', iid=linha['login'],
                               values=(linha['nome'] or linha['login'], linha['login'],
                                       DPRINT_PERFIS[linha['perfil']], situacao,
                                       'Disponível' if linha['perfil'] == 'admin' else
                                       'Pasta criada' if linha['troca_pessoal'] else 'A habilitar'))
        self.horario.set(horario)

    def _selecionar(self, _event=None):
        selecao = self.tabela.selection()
        if selecao:
            linha = self.contas[selecao[0]]
            self.login.set(linha['login'])
            self.perfil.set(DPRINT_PERFIS[linha['perfil']])
            self.ativo.set(bool(linha['ativo']))

    def _excluir(self):
        if not self.app.permitir_trabalho():
            return
        selecao = self.tabela.selection()
        if not selecao or selecao[0] == self.app.conta.login:
            messagebox.showinfo('DPrint - Excluir conta', 'Selecione uma conta de operador.', parent=self)
            return
        login = selecao[0]
        nome = self.contas[login]['nome'] or login
        if not messagebox.askyesno('DPrint - Excluir conta',
                f'Excluir a conta de {nome} (@{login})?\n\n'
                'O acesso será revogado e o login continuará associado ao histórico de produção.',
                parent=self, default='no'):
            return
        if not self.app.permitir_trabalho():
            return
        try:
            self.app.acessos.excluir(self.app.conta, login)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Excluir conta', str(erro), parent=self)
            return
        self.login.set('')
        self.perfil.set(DPRINT_PERFIS['impressao'])
        self.ativo.set(True)
        self.atualizar()

    def _habilitar_troca(self):
        if not self.app.permitir_trabalho():
            return
        selecao = self.tabela.selection()
        if not selecao or selecao[0] == self.app.conta.login:
            messagebox.showinfo('DPrint - Troca de senha', 'Selecione um operador na lista.', parent=self)
            return
        try:
            pasta = self.app.acessos.preparar_troca_senha(self.app.conta, selecao[0])
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Troca de senha', str(erro), parent=self)
            return
        self.atualizar()
        messagebox.showinfo('DPrint - Troca de senha',
            'Dê permissão de modificação nesta pasta somente à conta Windows do operador e ao administrador:\n\n'
            f'{pasta}', parent=self)

    def _salvar(self, criar=False, redefinir=False):
        if not self.app.permitir_trabalho():
            return
        try:
            nome = ''
            if criar:
                login, ativo = self.login.get().strip(), self.ativo.get()
                if len(login.split()) > 1:
                    nome = ' '.join(login.split()).upper()
                    if len(nome) > 80:
                        raise ValueError('Informe um nome com até 80 caracteres.')
                    sem_acento = unicodedata.normalize('NFKD', login).encode('ascii', 'ignore').decode()
                    login = re.sub(r'[^a-z0-9]+', '.', sem_acento.lower()).strip('.')[:32].rstrip('.')
                login = self.app.acessos._login(login)
                perfil = next((k for k, v in DPRINT_PERFIS.items() if v == self.perfil.get()), '')
            else:
                selecao = self.tabela.selection()
                if not selecao or selecao[0] == self.app.conta.login:
                    raise ValueError('Selecione uma conta de operador na tabela.')
                login = selecao[0]
                if redefinir:
                    perfil, ativo = self.contas[login]['perfil'], self.contas[login]['ativo']
                else:
                    perfil = next((k for k, v in DPRINT_PERFIS.items() if v == self.perfil.get()), '')
                    ativo = self.ativo.get()
            senha = None
            if criar or redefinir:
                senha = gprint_solicitar_nova_senha(self, f'DPrint - Senha de {login}', perfil=perfil)
                if senha is None or not self.app.permitir_trabalho():
                    return
            self.app.acessos.salvar(self.app.conta, login, perfil, ativo, senha, criar=criar, nome=nome)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Acessos', str(erro), parent=self)
            return
        self.atualizar()

        if redefinir:
            messagebox.showinfo('DPrint - Acessos', f'Senha de {login} redefinida.', parent=self)

    def _salvar_horario(self):
        if not self.app.permitir_trabalho():
            return
        try:
            hora = self.horario.get().strip()
            self.app.acessos.salvar_horario(self.app.conta, hora)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Sessão', str(erro), parent=self)
            return
        self.app.atualizar_horario_saida(hora)
        messagebox.showinfo('DPrint - Sessão', 'Horário salvo para as estações.', parent=self)


def gprint_configurar_admin(root, acessos):
    login = simpledialog.askstring('DPrint - Administrador inicial', 'Seu login', parent=root)
    if not login:
        return
    try:
        senha = gprint_solicitar_nova_senha(root, 'DPrint - Administrador inicial', perfil='admin')
        if senha is None:
            return
        acessos.criar_primeiro_admin(login, senha)
    except (ValueError, OSError, sqlite3.Error) as erro:
        messagebox.showerror('DPrint - Administrador inicial', str(erro), parent=root)
        return
    messagebox.showinfo('DPrint - Administrador inicial',
                        'Conta criada. Abra o DPrint normalmente para entrar.', parent=root)


def gprint_chave_nome_login(nome):
    texto = unicodedata.normalize('NFKD', nome).casefold()
    return ''.join(letra for letra in texto if not unicodedata.combining(letra)).strip()


def gprint_opcoes_login(registros):
    contagem = {}
    for nome, _ in registros:
        chave = gprint_chave_nome_login(nome)
        contagem[chave] = contagem.get(chave, 0) + 1
    return {
        nome if contagem[gprint_chave_nome_login(nome)] == 1 else f'{nome} · @{login}': login
        for nome, login in registros
    }


def gprint_buscar_login(usuarios, prefixo):
    inicio = gprint_chave_nome_login(prefixo)
    if not inicio:
        return None
    return next((rotulo for rotulo, usuario in usuarios.items()
                 if gprint_chave_nome_login(rotulo).startswith(inicio) or usuario.startswith(inicio)), None)


def gprint_mostrar_login(root, acessos, estilo):
    root.title('DPrint')
    largura, altura = 440, 300
    x = max(0, (root.winfo_screenwidth() - largura) // 2)
    y = max(0, (root.winfo_screenheight() - altura) // 2)
    root.geometry(f'{largura}x{altura}+{x}+{y}')
    root.resizable(False, False)
    painel = ttk.Frame(root, padding=22)
    painel.pack(fill='both', expand=True)
    painel.columnconfigure(0, weight=1)
    login, senha, estado = tk.StringVar(), tk.StringVar(), tk.StringVar()
    ttk.Label(painel, text='Entrar no DPrint', font=('Segoe UI', 17, 'bold')).grid(sticky='w')
    ttk.Label(painel, text='Usuário').grid(sticky='w', pady=(12, 0))
    linha_usuario = ttk.Frame(painel)
    linha_usuario.grid(sticky='ew')
    linha_usuario.columnconfigure(0, weight=1)
    campo = ttk.Combobox(linha_usuario, textvariable=login, state='disabled')
    campo.grid(row=0, column=0, sticky='ew', padx=(0, 7))
    ttk.Label(painel, text='Senha').grid(sticky='w', pady=(8, 0))
    campo_senha = ttk.Entry(painel, textvariable=senha, show='*')
    campo_senha.grid(sticky='ew')
    respostas = queue.SimpleQueue()
    usuarios = {}
    nomes_usuarios = {}
    prefixo = ''
    ultima_tecla = 0
    aguardando = False

    def verificar():
        nonlocal aguardando, usuarios, nomes_usuarios
        try:
            tipo, dados, erro = respostas.get_nowait()
        except queue.Empty:
            root.after(100, verificar)
            return
        aguardando = False
        atualizar.configure(state='normal')
        if tipo == 'usuarios':
            anterior = login.get()
            usuarios = gprint_opcoes_login(dados or [])
            nomes_usuarios = {usuario: nome for nome, usuario in dados or []}
            campo.configure(values=list(usuarios), state='readonly' if usuarios else 'disabled')
            login.set(anterior if anterior in usuarios else next(iter(usuarios)) if len(usuarios) == 1 else '')
            if usuarios:
                estado.set('')
                (campo_senha if login.get() else campo).focus_set()
            else:
                estado.set(erro or 'Nenhuma conta ativa com senha cadastrada.')
            botao.configure(state='normal' if usuarios else 'disabled')
            return
        if erro:
            estado.set(erro)
            campo.configure(state='readonly')
            botao.configure(state='normal')
            campo_senha.focus_set()
            return
        # O ttkbootstrap ainda pode atualizar o Combobox em trocas de tema.
        # Mantém o widget fora da tela até o encerramento da janela.
        usuarios.clear()
        login.set('')
        campo.configure(values=())
        painel.pack_forget()
        root.resizable(True, True)
        conta, horario, preferencias = dados
        CONFIG.update({chave: valor for chave, valor in DEFAULT_CONFIG.items()
                       if chave not in DPRINT_CONFIG_ESTACAO})
        CONFIG.update(preferencias)
        estilo.theme_use(CONFIG['tema'])
        Application(root, conta, acessos, horario, estilo, nomes_usuarios)

    def autenticar_com_preferencias(usuario, segredo):
        conta, horario = acessos.autenticar(usuario, segredo)
        try:
            preferencias = acessos.ler_preferencias(conta)
        except (ValueError, OSError, sqlite3.Error):
            logging.exception('Não foi possível carregar as preferências de %s.', conta.login)
            preferencias = {}
        return conta, horario, preferencias

    def executar(tipo, operacao, mensagem):
        nonlocal aguardando
        if aguardando:
            return
        aguardando = True
        botao.configure(state='disabled')
        campo.configure(state='disabled')
        atualizar.configure(state='disabled')
        estado.set(mensagem)

        def tarefa():
            try:
                respostas.put((tipo, operacao(), None))
            except ValueError as erro:
                time.sleep(1)
                respostas.put((tipo, None, str(erro)))
            except (OSError, sqlite3.Error):
                logging.exception('Não foi possível consultar a base de acessos.')
                respostas.put((tipo, None, 'Cadastro de acessos indisponível. Verifique a rede.'))

        threading.Thread(target=tarefa, daemon=True).start()
        root.after(100, verificar)

    def carregar_usuarios():
        executar('usuarios', acessos.listar_logins, 'Carregando usuários…')

    def buscar_por_letras(evento):
        nonlocal prefixo, ultima_tecla
        letra = evento.char
        if aguardando or evento.state & 0x000C or not letra or not letra.isprintable():
            return
        agora = time.monotonic()
        prefixo = prefixo + letra if agora - ultima_tecla < 0.9 else letra
        ultima_tecla = agora
        rotulo = gprint_buscar_login(usuarios, prefixo)
        if rotulo is None and prefixo != letra:
            prefixo = letra
            rotulo = gprint_buscar_login(usuarios, letra)
        if rotulo is not None:
            login.set(rotulo)
        return 'break'

    def entrar(_evento=None):
        if aguardando:
            return
        usuario, credencial = usuarios.get(login.get()), senha.get()
        senha.set('')
        if not usuario or not credencial:
            estado.set('Selecione o usuário e informe a senha.')
            return
        executar('login', lambda: autenticar_com_preferencias(usuario, credencial), 'Validando acesso…')

    atualizar = ttk.Button(linha_usuario, text='Atualizar lista', command=carregar_usuarios,
                            bootstyle='secondary-outline')
    atualizar.grid(row=0, column=1, sticky='e')
    botao = ttk.Button(painel, text='Entrar', bootstyle=PRIMARY, command=entrar)
    botao.grid(sticky='ew', pady=(14, 6))
    ttk.Label(painel, textvariable=estado, wraplength=385).grid(sticky='w')
    campo.bind('<KeyPress>', buscar_por_letras)
    campo.bind('<Return>', lambda _evento: campo_senha.focus_set())
    campo_senha.bind('<Return>', entrar)
    root.deiconify()
    carregar_usuarios()


class ConfigTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self._admin_liberado = False
        self._cadastro_widget = None
        self._widgets_cadastros = []
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

    def abrir(self):
        if not self.app.conta.admin or not self.app.permitir_trabalho() or self._admin_liberado:
            return
        self._admin_liberado = True
        if self._cadastro_widget is not None:
            self._cadastro_widget.grid()
            return
        painel = self._cadastro_widget = ttk.Frame(self, padding=10)
        painel.grid(row=0, column=0, sticky='nsew')
        painel.columnconfigure(0, weight=1)
        painel.rowconfigure(0, weight=1)
        abas = ttk.Notebook(painel)
        abas.grid(row=0, column=0, sticky='nsew')
        secoes = {}
        for titulo, classe in (
            ('Equipamentos e filas', DPrintCadastroEquipamentosTab),
            ('Usuários e sessão', DPrintCadastroContasTab),
            ('Limites do Miolo', DPrintMontagensTab),
            ('Setores do Refazer', DPrintCadastroSetoresTab),
            ('Pastas de clientes', DPrintCadastroPastasRefazerTab),
            ('Banco de dados', DPrintBancoAdministrativoTab),
        ):
            aba = ttk.Frame(abas)
            abas.add(aba, text=titulo)
            secoes[str(aba)] = (aba, classe)

        def abrir_secao(evento=None):
            secao = secoes.get(abas.select())
            if not secao:
                return
            aba, classe = secao
            if not aba.winfo_children():
                widget = classe(aba, self.app)
                widget.pack(fill='both', expand=True)
                if not isinstance(widget, DPrintBancoAdministrativoTab):
                    self._widgets_cadastros.append(widget)
                    widget.atualizar()

        abas.bind('<<NotebookTabChanged>>', abrir_secao)
        abrir_secao()

    def atualizar_cadastros_apos_importacao(self):
        for widget in self._widgets_cadastros:
            widget.atualizar()
        self.app.atualizar_listas_equipamentos()
        self.app.aba_refazer.atualizar_destinos_refazer()
        self.app.aba_refazer.atualizar_setores_refazer()
        self.app.aba_refazer.carregar_clientes(recarregar=True)

    def bloquear_cadastro(self):
        self._admin_liberado = False
        if self._cadastro_widget is not None:
            # Mantém os seletores válidos para as futuras trocas de tema.
            self._cadastro_widget.grid_remove()

class DPrintPreferenciasTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.cores_edicao = {}
        self.setup_ui()

    def setup_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(self, padding=12)
        main_frame.grid(row=0, column=0, sticky="nsew")
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=1)

        # Canvas + Scrollbar (mantido para suportar muitas opções)
        canvas = tk.Canvas(main_frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(main_frame, orient=tk.VERTICAL, command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)

        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        area = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        # Configura o grid interno do scrollable_frame
        scrollable_frame.columnconfigure(0, weight=1)
        scrollable_frame.columnconfigure(1, weight=0)

        # ================= SEÇÃO: Configurações de Miolo =================
        miolo_frame = ttk.LabelFrame(
            scrollable_frame,
            text="Miolo",
            padding=10,
            bootstyle=PRIMARY
        )
        miolo_frame.columnconfigure(1, weight=1)

        ttk.Label(miolo_frame, text="Sangria padrão (mm)").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.sangria_padrao_var = tk.DoubleVar(value=3.0)
        self.sangria_padrao_spin = ttk.Spinbox(
            miolo_frame,
            from_=0, to=20, increment=0.5,
            width=10,
            textvariable=self.sangria_padrao_var,
            bootstyle=PRIMARY
        )
        self.sangria_padrao_spin.grid(row=0, column=1, padx=5, pady=5, sticky="w")

        # ================= SEÇÃO: Configurações de Cores =================
        colors_frame = ttk.LabelFrame(
            scrollable_frame,
            text="Cores da capa",
            padding=10,
            bootstyle=PRIMARY
        )
        colors_frame.columnconfigure(1, weight=1)

        # Cor Fosco
        ttk.Label(colors_frame, text="Fosco").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.cor_fosco_btn = ttk.Button(
            colors_frame, text="Selecionar",
            command=lambda: self.selecionar_cor('cor_fosco'),
            bootstyle=INFO
        )
        self.cor_fosco_btn.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.cor_fosco_preview = tk.Frame(colors_frame, width=50, height=25, relief=tk.SOLID, bg="#0000FF")
        self.cor_fosco_preview.grid(row=0, column=2, padx=5, pady=5)

        # Cor Brilho
        ttk.Label(colors_frame, text="Brilho").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.cor_brilho_btn = ttk.Button(
            colors_frame, text="Selecionar",
            command=lambda: self.selecionar_cor('cor_brilho'),
            bootstyle=INFO
        )
        self.cor_brilho_btn.grid(row=1, column=1, padx=5, pady=5, sticky="w")
        self.cor_brilho_preview = tk.Frame(colors_frame, width=50, height=25, relief=tk.SOLID, bg="#FFB300")
        self.cor_brilho_preview.grid(row=1, column=2, padx=5, pady=5)

        # ================= SEÇÃO: Configurações de Fonte =================
        font_frame = ttk.LabelFrame(
            scrollable_frame,
            text="Fonte da identificação",
            padding=10,
            bootstyle=PRIMARY
        )
        font_frame.columnconfigure(1, weight=1)

        ttk.Label(font_frame, text="Nome da fonte").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.fonte_entry = ttk.Entry(font_frame, width=12, bootstyle=PRIMARY)
        self.fonte_entry.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        ttk.Label(font_frame, text="Tamanho da fonte").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.tamanho_fonte_spin = ttk.Spinbox(
            font_frame, from_=6, to=24, increment=1,
            bootstyle=PRIMARY
        )
        self.tamanho_fonte_spin.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        # ================= SEÇÃO: Configurações de Deslocamento =================
        offset_frame = ttk.LabelFrame(
            scrollable_frame,
            text="Posição da identificação",
            padding=10,
            bootstyle=PRIMARY
        )
        offset_frame.columnconfigure(1, weight=1)

        ttk.Label(offset_frame, text="Padrão (Y)").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.deslocamento_padrao_spin = ttk.Spinbox(
            offset_frame, from_=-100, to=100, increment=1,
            bootstyle=PRIMARY
        )
        self.deslocamento_padrao_spin.grid(row=0, column=1, padx=5, pady=5, sticky="w")

        ttk.Label(offset_frame, text="Formato 28 × 56 (Y)").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.deslocamento_capa_spin = ttk.Spinbox(
            offset_frame, from_=-100, to=100, increment=1,
            bootstyle=PRIMARY
        )
        self.deslocamento_capa_spin.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        ttk.Label(offset_frame, text="Horizontal (X)").grid(row=2, column=0, padx=5, pady=5, sticky="w")
        self.deslocamento_x_spin = ttk.Spinbox(
            offset_frame, from_=0, to=500, increment=1,
            bootstyle=PRIMARY
        )
        self.deslocamento_x_spin.grid(row=2, column=1, padx=5, pady=5, sticky="w")

        cartoes = (miolo_frame, colors_frame, font_frame, offset_frame)
        lado_a_lado = None

        def ajustar_largura(evento):
            nonlocal lado_a_lado
            canvas.itemconfigure(area, width=evento.width)
            duas_colunas = evento.width >= 710
            if duas_colunas == lado_a_lado:
                return
            lado_a_lado = duas_colunas
            scrollable_frame.columnconfigure(1, weight=int(duas_colunas))
            for indice, cartao in enumerate(cartoes):
                linha, coluna = divmod(indice, 2) if duas_colunas else (indice, 0)
                cartao.grid(row=linha, column=coluna, sticky='nsew', pady=(0, 8),
                            padx=(0, 8) if duas_colunas and coluna == 0 else 0)

        for indice, cartao in enumerate(cartoes):
            cartao.grid(row=indice, column=0, sticky='ew', pady=(0, 8))
        canvas.bind('<Configure>', ajustar_largura)

        botoes = ttk.Frame(main_frame)
        botoes.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(10, 0))
        ttk.Button(botoes, text='Salvar preferências', command=self.salvar_configuracoes,
                   bootstyle=SUCCESS).pack(side='right')
        ttk.Button(botoes, text='Restaurar padrões', command=self.restaurar_padroes,
                   bootstyle='secondary-outline').pack(side='right', padx=(0, 8))

        # Carrega as configurações salvas
        self.carregar_configuracoes()
    def atualizar_previews(self):
        for chave, valor in self.cores_edicao.items():
            self.atualizar_preview_cor(chave, valor)

    def carregar_configuracoes(self):
        global CONFIG
        
        # Cores
        self.cores_edicao = {chave: CONFIG[chave] for chave in ('cor_fosco', 'cor_brilho')}
        self.atualizar_previews()
        
        # Fonte
        self.fonte_entry.delete(0, END)
        self.fonte_entry.insert(0, CONFIG['fonte'])
        
        self.tamanho_fonte_spin.delete(0, END)
        self.tamanho_fonte_spin.insert(0, str(CONFIG['tamanho_fonte']))
        
        # Deslocamentos
        self.deslocamento_padrao_spin.delete(0, END)
        self.deslocamento_padrao_spin.insert(0, str(CONFIG['deslocamento_padrao']))
        
        self.deslocamento_capa_spin.delete(0, END)
        self.deslocamento_capa_spin.insert(0, str(CONFIG['deslocamento_capa_28x56']))
        
        self.deslocamento_x_spin.delete(0, END)
        self.deslocamento_x_spin.insert(0, str(CONFIG['deslocamento_x']))   
        self.sangria_padrao_spin.delete(0, "end")
        self.sangria_padrao_spin.insert(
            0,
            CONFIG.get("sangria_padrao_miolo", 3)
)
    def selecionar_cor(self, tipo_cor):
        cor_atual = self.cores_edicao[tipo_cor]
        cor_rgb = "#%02x%02x%02x" % (
            int(cor_atual[0] * 255),
            int(cor_atual[1] * 255),
            int(cor_atual[2] * 255)
        )
        
        cor = colorchooser.askcolor(
            initialcolor=cor_rgb,
            title=f"Selecione a cor {tipo_cor}"
        )
        
        if cor[0]:
            r, g, b = cor[0]
            nova_cor = (r/255, g/255, b/255)
            self.cores_edicao[tipo_cor] = nova_cor
            self.atualizar_preview_cor(tipo_cor, nova_cor)   
    def atualizar_preview_cor(self, tipo_cor, cor_rgb):
        cor_hex = "#%02x%02x%02x" % (
            int(cor_rgb[0] * 255),
            int(cor_rgb[1] * 255),
            int(cor_rgb[2] * 255)
        )
        
        if tipo_cor == 'cor_fosco':
            self.cor_fosco_preview.config(bg=cor_hex)
        else:
            self.cor_brilho_preview.config(bg=cor_hex)   
    def salvar_configuracoes(self):
        if not self.app.permitir_trabalho():
            return
        try:
            valores = {
                **self.cores_edicao,
                'fonte': self.fonte_entry.get().strip(),
                'tamanho_fonte': int(self.tamanho_fonte_spin.get()),
                'deslocamento_padrao': int(self.deslocamento_padrao_spin.get()),
                'deslocamento_capa_28x56': int(self.deslocamento_capa_spin.get()),
                'deslocamento_x': float(self.deslocamento_x_spin.get()),
                'sangria_padrao_miolo': float(self.sangria_padrao_spin.get().strip().replace(',', '.')),
            }
            self.app.acessos.salvar_preferencias(self.app.conta, valores)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Preferências', str(erro), parent=self)
            return
        CONFIG.update(valores)
        messagebox.showinfo('DPrint - Preferências', 'Preferências salvas no seu perfil.', parent=self)

    def restaurar_padroes(self):
        if not self.app.permitir_trabalho() or not messagebox.askyesno(
            'DPrint - Preferências', 'Restaurar os padrões do seu perfil?', parent=self
        ):
            return
        valores = {chave: valor for chave, valor in DEFAULT_CONFIG.items()
                   if chave not in DPRINT_CONFIG_ESTACAO}
        try:
            self.app.acessos.salvar_preferencias(self.app.conta, valores)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Preferências', str(erro), parent=self)
            return
        CONFIG.update(valores)
        self.app.tema_atual.set(CONFIG['tema'])
        self.app.style.theme_use(CONFIG['tema'])
        self.carregar_configuracoes()


class DPrintMontagensTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=18)
        self.app = app
        self.logins = {}
        self.usuario = tk.StringVar()
        self.max_txt = tk.StringVar()
        self.montagens = tk.StringVar()
        ttk.Label(self, text='Limites do Miolo por usuário', font=('Segoe UI', 14, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 12))
        ttk.Label(self, text='Usuário').grid(row=1, column=0, sticky='w')
        self.seletor = ttk.Combobox(self, textvariable=self.usuario, state='readonly', width=30,
                                     postcommand=self.atualizar)
        self.seletor.grid(row=1, column=1, sticky='ew', padx=(12, 0), pady=4)
        self.seletor.bind('<<ComboboxSelected>>', self._carregar)
        for linha, texto, variavel in (
            (2, 'Arquivos TXT por lote', self.max_txt),
            (3, 'Montagens simultâneas', self.montagens),
        ):
            ttk.Label(self, text=texto).grid(row=linha, column=0, sticky='w')
            ttk.Entry(self, textvariable=variavel, width=12).grid(
                row=linha, column=1, sticky='w', padx=(12, 0), pady=4)
        ttk.Label(self, text=f'Use 0 para liberar qualquer quantidade de TXTs. '
                             f'As montagens vão de 1 a {MAX_MONTAGENS_SIMULTANEAS_MIOLO}. '
                             'Cada usuário começa com 1. O valor salvo vale a partir do próximo lote.',
                  wraplength=420).grid(row=4, column=0, columnspan=2, sticky='w', pady=(8, 12))
        ttk.Button(self, text='Salvar limites', command=self._salvar).grid(row=5, column=0, sticky='w')

        envios = ttk.LabelFrame(self, text='Envios às impressoras nesta estação', padding=12)
        envios.grid(row=6, column=0, columnspan=2, sticky='ew', pady=(16, 0))
        self.envios_simultaneos = tk.StringVar(value=str(CONFIG['envios_lpr_simultaneos']))
        ttk.Label(envios, text='Máximo de envios simultâneos').grid(row=0, column=0, sticky='w')
        ttk.Entry(envios, width=8, textvariable=self.envios_simultaneos).grid(row=0, column=1, padx=8)
        ttk.Button(envios, text='Salvar envios', command=self._salvar_envios).grid(row=0, column=2)
        ttk.Label(envios, text='Use 0 para liberar o limite geral. Cada impressora recebe um envio por vez.',
                  wraplength=420).grid(row=1, column=0, columnspan=3, sticky='w', pady=(6, 0))

    def _salvar_envios(self):
        if not self.app.conta.admin or not self.app.permitir_trabalho():
            return
        try:
            quantidade = int(self.envios_simultaneos.get())
            if quantidade < 0:
                raise ValueError
        except ValueError:
            messagebox.showerror('DPrint - Envios', 'Informe um número inteiro a partir de 0.', parent=self)
            return
        try:
            gprint_salvar_limite_envios(quantidade)
        except (OSError, ValueError) as erro:
            messagebox.showerror('DPrint - Envios', str(erro), parent=self)
            return
        messagebox.showinfo('DPrint - Envios', 'Limite de envios salvo para esta estação.', parent=self)

    def atualizar(self):
        try:
            contas, _ = self.app.acessos.listar(self.app.conta)
        except (OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Limites do Miolo', str(erro), parent=self)
            return
        self.logins = {f"{linha['nome']} ({linha['login']})" if linha['nome'] else linha['login']: linha['login']
                       for linha in contas}
        self.seletor.configure(values=sorted(self.logins, key=gprint_chave_nome_login))
        if self.usuario.get() not in self.logins:
            self.usuario.set(next((nome for nome, login in self.logins.items() if login == self.app.conta.login), ''))
        self._carregar()

    def _carregar(self, evento=None):
        login = self.logins.get(self.usuario.get())
        if login is None:
            return
        try:
            max_txt, montagens = self.app.acessos.ler_limites_miolo(self.app.conta, login)
        except (ValueError, OSError, sqlite3.Error) as erro:
            self.max_txt.set('')
            self.montagens.set('')
            messagebox.showerror('DPrint - Limites do Miolo', str(erro), parent=self)
            return
        self.max_txt.set(str(max_txt))
        self.montagens.set(str(montagens))

    def _salvar(self):
        login = self.logins.get(self.usuario.get())
        if login is None or not self.app.permitir_trabalho():
            return
        try:
            try:
                limites = int(self.max_txt.get()), int(self.montagens.get())
            except ValueError as erro:
                raise ValueError('Preencha os dois limites com números inteiros.') from erro
            self.app.acessos.salvar_limites_miolo(self.app.conta, login, *limites)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Limites do Miolo', str(erro), parent=self)
            return
        messagebox.showinfo('DPrint - Limites do Miolo', f'Limites salvos para {login}.', parent=self)


def gprint_enviar_pdf_lpr(log, caminho_arquivo, ip, formato, job_name, copia_numero=1, total_copias=1, *, direto=False):
    arquivo_temp = None
    try:
        tamanho_mib = os.path.getsize(caminho_arquivo) / (1024 ** 2)
        log(
            f"Enviando cópia {copia_numero}/{total_copias} | {tamanho_mib:.1f} MiB | "
            f"IP: {ip} | Fila: {formato} | Job: {job_name}", "ENVIO"
        )
        opcoes_lpr = {}
        if direto:
            arquivo_lpr = os.path.basename(caminho_arquivo)
            opcoes_lpr['cwd'] = os.path.dirname(os.path.abspath(caminho_arquivo))
        else:
            arquivo_temp = os.path.join(tempfile.gettempdir(), f"{uuid.uuid4()}.pdf")
            shutil.copy2(caminho_arquivo, arquivo_temp)
            time.sleep(1)
            arquivo_lpr = arquivo_temp
        resultado = gprint_executar_lpr(
            ip, ["lpr", "-S", ip, "-P", formato, "-J", job_name, arquivo_lpr],
            **opcoes_lpr,
            capture_output=True, text=True, timeout=TIMEOUT_LPR_MIOLO_SEGUNDOS,
            errors="replace",
        )
        if resultado.returncode == 0:
            log(f"Cópia {copia_numero} aceita pelo LPR", "SUCESSO")
            return True, "", False
        detalhe = (resultado.stderr or resultado.stdout or "").strip()
        erro = f"LPR retornou código {resultado.returncode}"
        if detalhe:
            erro += f": {detalhe}"
    except subprocess.TimeoutExpired:
        erro = f"Timeout LPR de {TIMEOUT_LPR_MIOLO_SEGUNDOS}s; aceite pela fila não confirmado"
        log(erro, "ERRO")
        return False, erro, True
    except Exception as exc:
        erro = str(exc)
    finally:
        if arquivo_temp:
            try:
                os.remove(arquivo_temp)
            except FileNotFoundError:
                pass
            except OSError as exc:
                logging.warning("Não foi possível remover temporário LPR: %s", exc)
    log(erro, "ERRO")
    return False, erro, False

def gprint_registrar_pendencias_lpr(emitir_log, caminho, etapa, itens):
    try:
        with open(caminho, 'a', encoding='utf-8-sig') as arquivo:
            arquivo.write(f"\n{etapa} | {datetime.now():%d/%m/%Y %H:%M:%S}\n")
            for item in itens:
                log = item['log']
                arquivo.write(
                    f"\nSituação: {item['situacao']} | Envio {item['copia']}/{item['total_envios']}\n"
                    f"PDF montado: {item['pdf']}\n"
                    f"Origem: {item['processo']['TXT_ORIGEM']} | Linha {item['processo']['LINHA']}\n"
                    f"Impressora: {log['maquina']} | IP: {log['ip']} | Fila: {log['formato']}\n"
                    f"Job: {item['job']}\n"
                    f"Resultado: {log['erro'] or log['status']}\n"
                )
                if 'linhas' in item:
                    arquivo.write(f"Total de capas no PDF: {log['quantidade']}\n")
                    for linha in item['linhas']:
                        arquivo.write(f"  Linha {linha['LINHA']} | {linha['ARQUIVO']} | QTD {linha['QTD']}\n")
    except OSError as erro:
        emitir_log(f"Falha ao gravar o relatório de LPR em {caminho}: {erro}", "ERRO")
        return False
    emitir_log(f"Relatório de envio LPR: {caminho}")
    return True

def gprint_exportar_txt_pendentes(itens, subpasta, sessao, titulo, parent, emitir_log, *, notificar=True):
    por_txt = {}
    for processo, quantidade in itens:
        linha = processo['LINHA_ORIGINAL']
        if quantidade != processo['QTD']:
            campos = linha.split('|')
            campos[2] = str(quantidade)
            linha = '|'.join(campos)
        por_txt.setdefault(processo['TXT_ORIGEM'], []).append(linha)
    salvos, falhas = [], []
    for origem, linhas in por_txt.items():
        pasta = os.path.join(os.path.dirname(origem), subpasta, sessao)
        destino = os.path.join(pasta, os.path.basename(origem))
        temporario = None
        try:
            os.makedirs(pasta, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode='w', dir=pasta, delete=False, encoding='utf-8-sig', newline=''
            ) as arquivo:
                temporario = arquivo.name
                arquivo.writelines(linhas)
            os.replace(temporario, destino)
        except OSError as erro:
            falhas.append(f"{origem}: {erro}")
            if temporario:
                try:
                    os.remove(temporario)
                except OSError:
                    logging.warning("Não foi possível remover o TXT temporário: %s", temporario)
        else:
            salvos.append(destino)
            emitir_log(f"TXT de miolo exportado: {destino}")
    if salvos and notificar:
        messagebox.showinfo(titulo, "\n".join(salvos), parent=parent)
    if falhas:
        emitir_log("Falha na exportação: " + "\n".join(falhas))
        if notificar:
            messagebox.showerror("DPrint - Falha na exportação", "\n".join(falhas), parent=parent)

def gprint_montar_item_miolo(processo, pasta_temporaria, sangria_mm, comprimir):
    """Monta um PDF em pasta exclusiva, sem acessar Tkinter ou a impressora."""
    p = processo
    pasta_item = os.path.join(pasta_temporaria, f"TXT{p['TXT_NUMERO']:02d}_L{p['LINHA']}")
    os.mkdir(pasta_item)
    origem = os.path.normpath(os.path.join(p["CAMINHO"], p["ARQUIVO"]))
    local = os.path.join(pasta_item, f"TXT{p['TXT_NUMERO']:02d}_L{p['LINHA']}_{os.path.basename(p['ARQUIVO'])}")
    shutil.copy2(origem, local)
    saida = os.path.join(pasta_item, "montado.pdf")
    w_pt, h_pt = p["LARGURA_MM"] * MM, p["ALTURA_MM"] * MM
    modo = p["MODO"]

    if modo == "dois_na_folha":
        dois_na_folha(local, saida, w_pt, h_pt, espacamento_mm=p["ESPACAMENTO"], sangria_mm=sangria_mm)
    elif modo == "grampo":
        grampo(local, saida, w_pt, h_pt, sangria_mm=sangria_mm)
    elif modo == "Corta_empilha":
        Corta_empilha(local, saida, w_pt, h_pt, sangria_mm=sangria_mm, comprimir_entrada=comprimir)
    elif modo == "corta_empilha_rotacionado":
        corta_empilha_rotacionado(local, saida, w_pt, h_pt, sangria_mm=sangria_mm, comprimir_entrada=comprimir)
    elif modo == "dois_na_folha_rotacionado":
        dois_na_folha_rotacionado(local, saida, w_pt, h_pt, espacamento_mm=p["ESPACAMENTO"], sangria_mm=sangria_mm)
    elif modo == "um_na_folha_atexco":
        um_na_folha_atexco(local, saida, w_pt, h_pt, sangria_mm=sangria_mm, comprimir_entrada=comprimir)
    else:
        um_na_folha(local, saida, w_pt, h_pt, sangria_mm=sangria_mm)

    if not os.path.isfile(saida) or os.path.getsize(saida) == 0:
        raise RuntimeError("A montagem não gerou um PDF válido.")
    return saida


def gprint_criar_seletor_impressao(painel, impressora_var, envio_automatico_var, *, mostrar_envio=True):
    """Exibe na mesma linha a máquina (nome e IP) e o envio automático."""
    painel.columnconfigure(1, weight=1)
    ttk.Label(painel, text="Impressora:").grid(row=0, column=0, padx=5, pady=5, sticky="w")
    seletor = ttk.Combobox(painel, textvariable=impressora_var, values=[], state="readonly")
    seletor.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
    if mostrar_envio:
        ttk.Checkbutton(
            painel, text="Enviar para impressora automaticamente",
            variable=envio_automatico_var, bootstyle="success-round-toggle",
        ).grid(row=0, column=2, padx=5, pady=5, sticky="w")
    return seletor


class BarraRecursoPC(tk.Canvas):
    CORES = {'success': '#62C993', 'warning': '#FFD04D', 'danger': '#F58B89'}

    def __init__(self, parent, nome):
        super().__init__(parent, width=140, height=24, highlightthickness=0,
                         borderwidth=0, background='#EDF1F5')
        self.nome = nome
        self.percentual = None
        self.preenchimento = self.create_rectangle(0, 0, 0, 0, width=0)
        self.sombras = [
            self.create_text(0, 0, font=('Segoe UI', 9, 'bold'))
            for _ in range(4)
        ]
        self.rotulo = self.create_text(0, 0, fill='#17232D', font=('Segoe UI', 9, 'bold'))
        self.bind('<<ThemeChanged>>', lambda event: self._desenhar(), add='+')
        self.bind('<Configure>', lambda event: self._desenhar())

    def atualizar(self, percentual):
        self.percentual = percentual
        self._desenhar()

    def _desenhar(self):
        largura, altura = self.winfo_width(), self.winfo_height()
        if largura < 3 or altura < 3:
            return
        percentual = self.percentual
        proporcao = max(0, min(100, percentual or 0)) / 100
        self.coords(self.preenchimento, 0, 0, largura * proporcao, altura)
        self.itemconfigure(self.preenchimento, fill=self.CORES.get(gprint_cor_ram(percentual), ''))
        self.coords(self.rotulo, largura / 2, altura / 2)
        valor = '—' if percentual is None else f'{percentual:.0f}%'
        estilo = ttk.Style()
        fundo = estilo.lookup('TFrame', 'background') or '#EDF1F5'
        canais = [canal / 65535 for canal in self.winfo_rgb(fundo)]
        linear = [canal / 12.92 if canal <= 0.04045 else
                  ((canal + 0.055) / 1.055) ** 2.4 for canal in canais]
        luminancia = sum(canal * peso for canal, peso in zip(linear, (0.2126, 0.7152, 0.0722)))
        texto = '#000000' if luminancia >= 0.179 else '#FFFFFF'
        self.configure(background=fundo)
        rotulo = f'{self.nome}  {valor}'
        sombra = '#FFFFFF' if texto == '#000000' else '#17232D'
        for item, (dx, dy) in zip(self.sombras, ((-1, 0), (1, 0), (0, -1), (0, 1))):
            self.coords(item, largura / 2 + dx, altura / 2 + dy)
            self.itemconfigure(item, text=rotulo, fill=sombra)
        self.itemconfigure(self.rotulo, text=rotulo, fill=texto)


class DPrintRecursosPC(ttk.Frame):
    def __init__(self, parent, caminho_disco, ao_atualizar=None):
        super().__init__(parent)
        self.caminho_disco = caminho_disco
        self.ao_atualizar = ao_atualizar
        self._amostra_cpu = None
        self.barras = []
        for coluna, nome in enumerate(('RAM', 'Processador', 'Armazenamento')):
            self.columnconfigure(coluna, weight=1, uniform='recursos')
            barra = BarraRecursoPC(self, nome)
            barra.grid(row=0, column=coluna, sticky='ew', padx=(0, 6))
            self.barras.append(barra)
        self._timer = self.after(600, self._atualizar)
        self.bind('<Destroy>', self._destruir, add='+')

    def _destruir(self, evento):
        if evento.widget is self and self._timer is not None:
            self.after_cancel(self._timer)

    def _percentual_cpu(self):
        if os.name != 'nt':
            return None
        ocioso, kernel, usuario = (ctypes.c_uint64() for _ in range(3))
        if not ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(ocioso), ctypes.byref(kernel), ctypes.byref(usuario)):
            return None
        total = kernel.value + usuario.value
        anterior, self._amostra_cpu = self._amostra_cpu, (ocioso.value, total)
        if anterior is None or total <= anterior[1]:
            return None
        return max(0, min(100, 100 * (1 - (ocioso.value - anterior[0]) / (total - anterior[1]))))

    def _atualizar(self):
        self._timer = None
        try:
            uso = shutil.disk_usage(self.caminho_disco)
            armazenamento = 100 * uso.used / uso.total if uso.total else None
        except OSError:
            armazenamento = None
        valores = (gprint_percentual_ram_pc(), self._percentual_cpu(), armazenamento)
        for barra, percentual in zip(self.barras, valores):
            barra.atualizar(percentual)
        if self.ao_atualizar:
            self.ao_atualizar()
        self._timer = self.after(DPRINT_RAM_INTERVALO_MS, self._atualizar)


DPRINT_PASTA_PDFS_MIOLO = Path.home() / "Desktop" / "PDFs_PROCESSADOS"
DPRINT_PASTA_LOTE_MIOLO = re.compile(r"MIOLO_[0-9]{8}_[0-9]{6}_[0-9a-f]{6}")


def gprint_nome_saida_miolo(valor, padrao, limite):
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(valor or '')).strip(' .')
    nome = nome[:limite].rstrip(' .') or padrao
    if re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]', nome.split('.')[0], re.I):
        nome = '_' + nome
    return nome


def gprint_pasta_saida_txt_miolo(raiz, processo, id_execucao):
    from pathlib import PureWindowsPath

    origem = PureWindowsPath(processo['TXT_ORIGEM'])
    partes = origem.parent.parts
    grupo = ()
    for indice in range(len(partes) - 1, 3, -1):
        if (re.fullmatch(r'PILHA(?:[ _-].+)?', partes[indice], re.I)
                and partes[indice - 2].casefold() == 'miolo'):
            grupo = partes[indice - 4:indice + 1]
            break
    if not grupo:
        grupo = (processo['IDENTIFIC'] or origem.stem,)
    nome_grupo = gprint_nome_saida_miolo('_'.join(grupo), 'LOTE', 200)
    pasta = Path(raiz) / nome_grupo
    nome_txt = gprint_nome_saida_miolo(origem.stem, 'TXT', 80)
    fila = gprint_nome_saida_miolo(processo['FORMATO'], 'SEM_FILA', 48)
    return pasta / f'{nome_txt}_{id_execucao}' / fila


class MioloTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.processos = []
        self.arquivos_txt = []  # arquivos selecionados para a proxima execucao
        self.processando = False
        self.finalizando = False
        self.thread = None
        self.cancelamento = threading.Event()
        self.log_queue = queue.Queue()
        self.limpando_pdfs = False
        self._resultado_limpeza = queue.SimpleQueue()
        self._progresso_miolo = None
        self._progresso_exibido = None
        self.impressora_var = tk.StringVar()
        self.status_var = tk.StringVar(value="✅ Pronto para processar")
        
        # Caminho do banco SQLite
        self.log_db_path = DPRINT_BANCO_HISTORICO
        self.log_db_local_path = os.path.join(os.path.expanduser("~"), "Desktop", "impressoes_fallback.db")
        
        self.setup_ui()
        self.atualizar_log_queue()
        logging.info("Sistema iniciado")

    # ------------------------------------------------------------
    # Mecanismo de trava para escrita concorrente no SQLite
    # ------------------------------------------------------------
    def _adquirir_trava(self, caminho_trava, timeout=5):
        inicio = time.time()
        while True:
            try:
                fd = os.open(caminho_trava, os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.close(fd)
                return True
            except FileExistsError:
                if time.time() - inicio > timeout:
                    return False
                time.sleep(random.uniform(0.1, 0.4))
            except Exception:
                return False

    def _liberar_trava(self, caminho_trava):
        try:
            os.remove(caminho_trava)
        except:
            pass

    # ------------------------------------------------------------
    # REGISTRO DE LOG NO BANCO SQLite (sem total_paginas)
    # ------------------------------------------------------------
    def registrar_log_sqlite(self, dados):
        return gprint_registrar_log_seguro(
            dados, self.log_db_path, self.log_db_local_path,
            self.app.root, lambda msg: self.log(msg, "ERRO" if "CRITICO" in msg else "INFO")
        )

    # ------------------------------------------------------------
    # Interface gráfica (setup_ui) - layout ajustado
    # ------------------------------------------------------------
    def setup_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(self, padding=10)
        main_frame.grid(row=0, column=0, sticky="nsew")

        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)
        main_frame.rowconfigure(3, weight=2)

        # ================= CONFIG =================
        config_frame = ttk.LabelFrame(main_frame, text="⚙️ Configurações de Impressão", bootstyle=(PRIMARY))
        config_frame.grid(row=0, column=0, sticky="ew", pady=5)

        self.impressao_auto_var = tk.BooleanVar(value=True)
        self.combo_impressora = gprint_criar_seletor_impressao(
            config_frame, self.impressora_var, self.impressao_auto_var, mostrar_envio=False)
        modo_saida = ttk.Frame(config_frame)
        modo_saida.grid(row=0, column=2, padx=5, sticky='w')
        for texto, enviar in (("Enviar para impressora", True), ("Salvar PDFs processados", False)):
            ttk.Radiobutton(modo_saida, text=texto, variable=self.impressao_auto_var,
                            value=enviar).pack(side='left', padx=5)

        opcoes_miolo = ttk.Frame(config_frame)
        opcoes_miolo.grid(row=1, column=0, columnspan=3, sticky="w")

        self.comprimir_pdf_var = tk.BooleanVar(value=False)
        self.checkbox_comprimir = ttk.Checkbutton(
            opcoes_miolo,
            text="Comprimir PDF antes do envio",
            variable=self.comprimir_pdf_var,
            bootstyle="info-square-toggle"
        )
        self.checkbox_comprimir.pack(side="left", padx=(5, 16), pady=5)

        self.enviar_uma_copia_var = tk.BooleanVar(value=False)
        self.chk_enviar_uma = ttk.Checkbutton(
            opcoes_miolo,
            text="Enviar apenas uma cópia",
            variable=self.enviar_uma_copia_var,
            bootstyle="info-square-toggle"
        )
        self.chk_enviar_uma.pack(side="left", padx=(0, 5), pady=5)
        self.identificar_envio_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            opcoes_miolo, text="Inserir identificação TXT_L1 no envio",
            variable=self.identificar_envio_var, bootstyle="info-square-toggle"
        ).pack(side="left", padx=5, pady=5)

        # ================= ARQUIVO =================
        file_frame = ttk.LabelFrame(
            main_frame,
            text="📂 Arquivo de Lote (TXT)",
            bootstyle=(PRIMARY)
        )

        file_frame.grid(
            row=1,
            column=0,
            sticky="ew",
            pady=5
        )

        file_frame.columnconfigure(1, weight=1)

        self.btn_select = ttk.Button(
            file_frame,
            text="Selecionar TXT(s)",
            command=self.selecionar_txt,
            bootstyle=(PRIMARY)
        )

        self.btn_select.grid(
            row=0,
            column=0,
            padx=5,
            pady=5,
            sticky="w"
        )

        self.file_label = ttk.Label(
            file_frame,
            text="Nenhum arquivo selecionado",
            anchor="w",
            padding=10,
            bootstyle="secondary"
        )

        self.file_label.grid(
            row=0,
            column=1,
            padx=5,
            pady=5,
            sticky="ew"
        )

        # ================= TABELA =================
        preview_frame = ttk.LabelFrame(main_frame, text="📋 Processos", bootstyle=(PRIMARY))
        preview_frame.grid(row=2, column=0, sticky="nsew", pady=5)

        preview_frame.columnconfigure(0, weight=1)
        preview_frame.rowconfigure(0, weight=1)

        columns = ('TXT', 'Linha', 'Arquivo', 'Formato', 'Acabamento', 'Modo', 'QTD', 'Total')

        self.tree = ttk.Treeview(preview_frame, columns=columns, show='headings')

        for col in columns:
            self.tree.heading(col, text=col)

        self.tree.column('TXT', width=50, anchor="center")
        self.tree.column('Linha', width=50, anchor="center")
        self.tree.column('Arquivo', width=250)
        self.tree.column('Formato', width=80, anchor="center")
        self.tree.column('Acabamento', width=100, anchor="center")
        self.tree.column('Modo', width=140)
        self.tree.column('QTD', width=70, anchor="center")
        self.tree.column('Total', width=80, anchor="center")

        scrollbar = ttk.Scrollbar(preview_frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        # ================= LOG =================
        log_frame = ttk.LabelFrame(main_frame, text="📝 Log de Processamento", bootstyle=(PRIMARY))
        log_frame.grid(row=3, column=0, sticky="nsew", pady=5)

        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame,
            wrap='word',
            state='disabled',
            font=('Consolas', 9),
            bg='#1e1e1e',
            fg='#dcdcdc',
            insertbackground='white',
            padx=10,
            pady=10
        )

        log_scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)

        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll.grid(row=0, column=1, sticky="ns")

        # ================= ANDAMENTO =================
        progress_frame = ttk.LabelFrame(main_frame, text="⏳ Andamento", bootstyle=(SUCCESS))
        progress_frame.grid(row=4, column=0, sticky="ew", pady=5)
        progress_frame.columnconfigure(0, weight=0)
        progress_frame.columnconfigure(1, weight=1)
        progress_frame.columnconfigure(2, weight=0)

        ttk.Label(progress_frame, text="Andamento:").grid(
            row=0, column=0, padx=5, pady=5, sticky='w')
        self.progress = ttk.Progressbar(
            progress_frame,
            mode='determinate',
            bootstyle=SUCCESS
        )
        self.progress.grid(row=0, column=1, sticky="ew", padx=5, pady=5)

        self.progress_label = ttk.Label(progress_frame, text="0/0")
        self.progress_label.grid(row=0, column=2, padx=5, pady=5, sticky='e')
        self.indicadores_miolo = DPrintIndicadoresAndamento(progress_frame, mostrar_ram=False)
        recursos = DPrintRecursosPC(
            progress_frame, DPRINT_PASTA_PDFS_MIOLO.anchor, self._atualizar_botao_limpeza)
        recursos.grid(row=1, column=0, columnspan=3, sticky='ew', padx=5, pady=4)
        self.btn_limpar_pdfs = ttk.Button(
            recursos, text='Limpar PDFs processados', command=self._limpar_pdfs_miolo,
            bootstyle='danger-outline', state='disabled')
        self.btn_limpar_pdfs.grid(row=0, column=3, sticky='e')

        # ================= STATUS =================
        status_frame = ttk.Frame(main_frame)
        status_frame.grid(row=5, column=0, sticky="ew", pady=5)

        status_frame.columnconfigure(0, weight=1)

        self.status_label = ttk.Label(
            status_frame,
            textvariable=self.status_var,
            font=("Segoe UI", 10, "bold"),
            bootstyle="success"
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.btn_processar = ttk.Button(
            status_frame,
            text="▶ Processar e Enviar",
            command=self.iniciar_processamento,
            bootstyle="success",
            width=22
        )
        self.btn_processar.grid(row=0, column=1, sticky="e")
        self.btn_cancelar = ttk.Button(
            status_frame, text="Cancelar", command=self.cancelar_processamento,
            bootstyle="danger-outline", state="disabled"
        )
        self.btn_cancelar.grid(row=0, column=2, padx=(8, 0), sticky="e")

    def _atualizar_botao_limpeza(self):
        self.btn_limpar_pdfs.configure(
            state='disabled' if self.app._trabalho_ativo() else 'normal')

    def _limpar_pdfs_miolo(self):
        if self.app._trabalho_ativo() or not self.app.permitir_trabalho():
            return
        if not messagebox.askyesno(
                'Limpar PDFs processados',
                f'Excluir permanentemente as pastas de lotes de Miolo em:\n'
                f'{DPRINT_PASTA_PDFS_MIOLO}\n\n'
                'Os PDFs desses lotes não estarão mais disponíveis para reenvio.',
                default=messagebox.NO, parent=self):
            return
        if self.app._trabalho_ativo() or not self.app.permitir_trabalho():
            return
        self.limpando_pdfs = True
        self._atualizar_botao_limpeza()

        def limpar():
            removidos, falhas = 0, []
            raiz = DPRINT_PASTA_PDFS_MIOLO
            try:
                if raiz.is_symlink() or raiz.is_junction():
                    raise OSError('A pasta de PDFs aponta para outro local.')
                for pasta in raiz.iterdir() if raiz.exists() else ():
                    if not DPRINT_PASTA_LOTE_MIOLO.fullmatch(pasta.name):
                        continue
                    try:
                        if pasta.is_dir() and not pasta.is_symlink() and not pasta.is_junction():
                            shutil.rmtree(pasta)
                            removidos += 1
                    except OSError as erro:
                        falhas.append(str(erro))
            except OSError as erro:
                falhas.append(str(erro))
            self._resultado_limpeza.put((removidos, falhas))

        threading.Thread(target=limpar, daemon=True).start()

    def _concluir_limpeza_pdfs(self):
        try:
            removidos, falhas = self._resultado_limpeza.get_nowait()
        except queue.Empty:
            return
        self.limpando_pdfs = False
        self._atualizar_botao_limpeza()
        resumo = f'Pastas de lotes removidas: {removidos}.'
        if falhas:
            for falha in falhas:
                self.log(falha, 'ERRO')
            messagebox.showwarning(
                'Limpar PDFs processados', resumo + '\nConfira as falhas no log.', parent=self)
        else:
            messagebox.showinfo('Limpar PDFs processados', resumo, parent=self)

    def atualizar_equipamentos(self, equipamentos):
        anterior = self.impressora_var.get()
        self.equipamentos_disponiveis = {gprint_nome_maquina(x): x for x in equipamentos}
        nomes = list(self.equipamentos_disponiveis)
        self.combo_impressora.configure(values=nomes)
        if anterior in self.equipamentos_disponiveis:
            self.impressora_var.set(anterior)
        elif len(nomes) == 1:
            self.impressora_var.set(nomes[0])
        else:
            self.impressora_var.set('')

    def atualizar_log_queue(self):
        self._concluir_limpeza_pdfs()
        progresso = self._progresso_miolo
        if progresso is not None and progresso != self._progresso_exibido:
            self._atualizar_progresso_miolo(*progresso)
            self._progresso_exibido = progresso
        gprint_exibir_lote_log(self.log_queue, self.log_text)
        self.after(100, self.atualizar_log_queue)

    def log(self, mensagem, tipo="INFO"):
        timestamp = datetime.now().strftime("%H:%M:%S")
        cores = {"INFO": "", "SUCESSO": "✅ ", "ERRO": "❌ ", "ENVIO": "🚀 "}
        prefixo = cores.get(tipo, "")
        msg_formatada = f"[{timestamp}] {prefixo}{mensagem}"
        self.log_queue.put(msg_formatada)
        
        if tipo == "ERRO":
            logging.error(mensagem)
        elif tipo == "SUCESSO":
            logging.info(f"✅ {mensagem}")
        elif tipo == "ENVIO":
            logging.info(f"📤 {mensagem}")
        else:
            logging.info(mensagem)

    def iniciar_processamento(self):
        if self.limpando_pdfs or self.finalizando or not self.app.permitir_trabalho():
            return
        equipamento = getattr(self, 'equipamentos_disponiveis', {}).get(self.impressora_var.get())
        automatico = self.impressao_auto_var.get()
        if automatico and not equipamento:
            messagebox.showwarning('DPrint - Miolo', 'Selecione um equipamento de Miolo cadastrado em Configuracoes > Equipamentos.')
            return
        if not self.processos:
            messagebox.showwarning("Aviso", "Carregue um arquivo TXT primeiro.")
            return
        if self.processando:
            return

        # Captura os valores de Tkinter antes de iniciar o trabalho em segundo plano.
        self.equipamento_execucao = (equipamento or {}).copy()
        opcoes = {
            'sangria': obter_sangria_padrao_miolo(),
            'comprimir': self.comprimir_pdf_var.get(),
            'automatico': automatico,
            'uma_copia': self.enviar_uma_copia_var.get(),
            'identificar_envio': self.identificar_envio_var.get(),
            'impressora': self.impressora_var.get(),
            'ip': self.equipamento_execucao.get('ip', ''),
        }
        self.cancelamento.clear()
        self._progresso_miolo = None
        self._progresso_exibido = None
        self.processando = True
        self._atualizar_botao_limpeza()
        self.btn_processar.config(state='disabled', text='⏳ Processando...')
        self.btn_select.config(state='disabled')
        self.btn_cancelar.config(state='normal')
        self.status_var.set("Consultando limites de montagem…")
        self.progress['value'] = 0
        self.progress['maximum'] = len(self.processos)
        self.progress_label.config(text=f"0/{len(self.processos)}")
        self.indicadores_miolo.iniciar()

        self.thread = threading.Thread(target=self._executar, args=(opcoes,), daemon=True)
        self.thread.start()

    def cancelar_processamento(self):
        if self.processando and not self.cancelamento.is_set():
            self.cancelamento.set()
            self.btn_cancelar.config(state='disabled')
            self.status_var.set("Cancelando… aguardando as operações em andamento")
            self.log("Cancelamento solicitado. Aguardando as operações em andamento.")

    def enviar_por_lpr(self, caminho_arquivo, ip, formato, job_name, copia_numero, total_copias, *, direto=False):
        return gprint_enviar_pdf_lpr(
            self.log, caminho_arquivo, ip, formato, job_name, copia_numero, total_copias, direto=direto)

    @staticmethod
    def _gerar_resumo_final_miolo(dados):
        """O log e a janela final mostram os mesmos totais desta execução."""
        d = dados
        situacao = ('Cancelado' if d['cancelado'] else
                    'Concluído com falhas' if d['falhas'] else 'Concluído')
        horas, resto = divmod(d['duracao'], 3600)
        minutos, segundos = divmod(resto, 60)
        nao_iniciados = max(0, d['total'] - d['iniciados'])
        tentativas = d['envios'] + d['erros_envio']
        linhas = [
            '=' * 56,
            f"RESUMO FINAL DO MIOLO — {situacao.upper()}",
            '=' * 56,
            f"Início: {d['inicio']:%d/%m/%Y %H:%M:%S}",
            f"Término: {d['fim']:%d/%m/%Y %H:%M:%S}",
            f"Tempo total: {horas:02d}:{minutos:02d}:{segundos:02d}",
            f"Usuário DPrint: {d['usuario']}",
            f"Equipamento: {d['maquina']} | IP: {d['ip']}",
            f"Modo: {'Envio automático' if d['automatico'] else 'Salvar cópias, sem envio'}",
            f"Apenas uma cópia: {'Sim' if d['uma_copia'] else 'Não'} | Sangria: {d['sangria']:g} mm",
            '-' * 56,
            'ARQUIVOS E MONTAGENS',
            f"TXT utilizados: {d['txt']}",
            f"Arquivos na lista: {d['total']} | Iniciados: {d['iniciados']}",
            f"Arquivos não iniciados: {nao_iniciados}",
            f"PDFs montados com sucesso: {d['montados']}",
            f"Arquivos que chegaram ao fim do fluxo: {d['concluidos']}",
            f"Arquivos com erro no processamento: {d['erros']}",
            'Montagens dos arquivos iniciados: ' + (', '.join(
                f'{modo}: {qtd}' for modo, qtd in sorted(d['modos'].items())) or 'Nenhuma'),
            'Filas dos arquivos iniciados: ' + (', '.join(d['filas']) or 'Nenhuma'),
            '-' * 56,
            'ENVIO E SALVAMENTO',
            f"Tentativas de envio LPR: {tentativas}",
            f"Envios aceitos pelo LPR: {d['envios']} | Falhas de envio: {d['erros_envio']}",
            f"Cópias salvas: {d['salvos']} | Falhas ao salvar: {d['erros_salvar']}",
            'Aceite pelo LPR não confirma a impressão física.',
            '-' * 56,
            f"Pasta de pendências LPR: {d['pasta'] if d['pendencias_lpr'] else 'Sem pendências'}",
        ]
        if d['pastas_salvas']:
            linhas.append('Pastas das cópias salvas:')
            linhas.extend(f'  {pasta}' for pasta in d['pastas_salvas'])
        if d['pendencias_lpr']:
            reenvios = sum(item['situacao'] == 'reenviar' for item in d['pendencias_lpr'])
            linhas.append(
                f"Envios para reenvio: {reenvios} | "
                f"Envios para conferência: {len(d['pendencias_lpr']) - reenvios}"
            )
        if d['cancelado']:
            linhas.append(f"Linhas restantes para retomar: {d['pendentes']}")
        if d['falhas']:
            linhas.extend(['-' * 56, f"FALHAS REGISTRADAS: {len(d['falhas'])}"])
            linhas.extend(f'  {falha}' for falha in d['falhas'][:10])
            if len(d['falhas']) > 10:
                linhas.append(f"  Mais {len(d['falhas']) - 10} falha(s); consulte o log detalhado acima.")
        linhas.append('=' * 56)
        return '\n'.join(linhas), situacao

    def _executar(self, opcoes):
        try:
            max_txt, montagens = self.app.acessos.ler_limites_miolo(self.app.conta)
            self._validar_total_txt_miolo(len(self.arquivos_txt), max_txt)
        except (ValueError, OSError, sqlite3.Error) as erro:
            self.after(0, self._finalizar_miolo, None, [], str(erro))
            return
        opcoes['paralelo'] = min(montagens, len(self.processos))

        def mostrar_limite():
            if not self.cancelamento.is_set():
                self.status_var.set(f"Processando miolo | até {opcoes['paralelo']} montagem(ns) simultânea(s)")

        self.after(0, mostrar_limite)
        try:
            dados, pendentes = self._executar_lote_miolo(opcoes)
        except Exception as erro:
            logging.exception("Falha na execução de miolo")
            self.after(0, self._finalizar_miolo, None, [], str(erro))
        else:
            self.after(0, self._finalizar_miolo, dados, pendentes)

    def _executar_lote_miolo(self, opcoes):
        inicio_execucao = datetime.now()
        inicio_cronometro = time.monotonic()
        output_dir = DPRINT_PASTA_PDFS_MIOLO
        # Cada execução fica em uma pasta independente (evita sobrescrever
        # PDFs de outra pilha/execução e mantém a raiz organizada).
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        id_execucao = uuid.uuid4().hex[:6]
        pasta_lote = os.path.join(output_dir, f"MIOLO_{timestamp}_{id_execucao}")
        # Congela o parâmetro no começo do lote: mudar a configuração durante
        # a execução não produz PDFs com sangrias diferentes na mesma pilha.
        sangria_mm = opcoes['sangria']
        paralelo = min(opcoes['paralelo'], len(self.processos))
        self.log(f"Sangria: {sangria_mm:g} mm | Montagens simultâneas: {paralelo}")

        success_count = 0
        error_count = 0
        envio_count = 0
        envio_erro_count = 0
        salvos_count = 0
        salvos_erro_count = 0
        montados_count = 0
        iniciados_count = 0
        falhas_resumo = []
        pastas_salvas = set()
        txt_processados = set()
        filas_processadas = set()
        modos_processados = {}
        envio_automatico = opcoes['automatico']
        guardar_pdf = not envio_automatico
        preservar_temporarios = False
        somente_uma_copia = opcoes['uma_copia']
        impressora_selecionada = opcoes['impressora']
        ip_extraido = opcoes['ip']

        # ===== EXTRAÇÃO DE LOTE (CAMINHO COMPLETO) E PILHA (NOME DO TXT) =====
        if hasattr(self, 'arquivo_txt') and self.arquivo_txt:
            lote = os.path.dirname(self.arquivo_txt)
            pilha = os.path.splitext(os.path.basename(self.arquivo_txt))[0]
        else:
            lote = "desconhecido"
            pilha = "desconhecido"

        usuario = self.app.conta.login

        self.log(f"\n{'='*50}", "INFO")
        self.log(f"🚀 INICIANDO PROCESSAMENTO", "INFO")
        self.log(f"👤 Usuário: {usuario}", "INFO")
        self.log(f"📁 Lote (pasta): {lote}", "INFO")
        self.log(f"📄 Pilha (arquivo TXT): {pilha}", "INFO")
        self.log(f"📠 Impressora: {impressora_selecionada}", "INFO")
        self.log(f"📠 IP: {ip_extraido}", "INFO")
        self.log(f"📁 Pasta de saída: {output_dir}" if guardar_pdf else
                 "Envio direto do temporário. Apenas pendências serão guardadas.", "INFO")
        self.log(f"{'='*50}", "INFO")

        varios_txt = len(self.arquivos_txt) > 1
        retomada = 0
        pendencias_lpr = []
        sessao_temp = tempfile.mkdtemp(prefix="sessao_miolo_", dir=PASTA_TRABALHO)
        executor = None
        futuros = {}
        proximo = 0
        try:
            if not self.cancelamento.is_set():
                executor = ProcessPoolExecutor(
                    max_workers=paralelo, mp_context=multiprocessing.get_context("spawn"),
                    initializer=gprint_prioridade_trabalhador)
            for i, p in enumerate(self.processos):
                if self.cancelamento.is_set():
                    break

                iniciados_count += 1
                etapa_atual = 'Preparação'
                try:
                    origem_txt = p.get("TXT_ORIGEM", getattr(self, "arquivo_txt", ""))
                    lote = os.path.dirname(origem_txt) if origem_txt else "desconhecido"
                    pilha = os.path.splitext(os.path.basename(origem_txt))[0] if origem_txt else "desconhecido"
                    numero_txt = p.get("TXT_NUMERO", 1)
                    txt_processados.add(origem_txt or 'TXT não informado')
                    filas_processadas.add(p['FORMATO'])
                    modos_processados[p['MODO']] = modos_processados.get(p['MODO'], 0) + 1
                    self._progresso_miolo = (i, len(self.processos))
                
                    self.log(f"\n--- TXT {numero_txt}: {os.path.basename(origem_txt)} | L{p['LINHA']}: {p['ARQUIVO']} ---", "INFO")
                    self.log(f"📄 Formato: {p['FORMATO']}", "INFO")
                    self.log(f"🔧 Modo: {p['MODO']}", "INFO")
                    self.log(f"📊 QTD para envio: {p['QTD']}, QTD Total: {p['QTD_total']}", "INFO")
                
                    etapa_atual = 'Montagem'
                    # Limita também os PDFs prontos aguardando sua vez no envio.
                    while (proximo < len(self.processos)
                           and len(futuros) < paralelo
                           and not self.cancelamento.is_set()):
                        futuros[proximo] = executor.submit(
                            gprint_montar_item_miolo, self.processos[proximo],
                            sessao_temp, sangria_mm, opcoes['comprimir'])
                        proximo += 1
                    if self.cancelamento.is_set():
                        break
                    futuro = futuros.pop(i)
                    while not self.cancelamento.is_set():
                        try:
                            montado = futuro.result(timeout=0.1)
                            break
                        except FutureTimeout:
                            if futuro.done():
                                montado = futuro.result()
                                break

                    if self.cancelamento.is_set():
                        break
                    retomada = i + 1
                    # Isola as saídas de TXT diferentes, mesmo com NOMEFIC iguais.
                    pasta_saida_txt = os.path.join(pasta_lote, f"TXT_{numero_txt:02d}") if varios_txt else pasta_lote
                    nome_pdf = f"{p['NOMEFIC']}.pdf"
                    destino_pdf = os.path.join(pasta_saida_txt, nome_pdf)
                    if os.path.exists(destino_pdf):
                        pasta_saida_txt = os.path.join(pasta_saida_txt, f"L{p['LINHA']}_{uuid.uuid4().hex[:6]}")
                        destino_pdf = os.path.join(pasta_saida_txt, nome_pdf)

                    output_path = montado
                    pdf_guardado = None
                    montados_count += 1
                    etapa_atual = 'Finalização/envio'
                    self.log(f"✅ PDF gerado: {nome_pdf}", "SUCESSO")
                
                    # Quantidade de envios conforme o modo de montagem
                    job_unico_por_montagem = (
                        p["MODO"] == "dois_na_folha"
                        or (p["MODO"] == "um_na_folha_atexco" and p["QTD"] >= 10)
                    )
                    qtd_envios = 1 if job_unico_por_montagem or somente_uma_copia else p["QTD"]
                    acao = 'envio(s)' if envio_automatico else 'PDF(s) para salvar'
                    self.log(f"🔢 Modo {p['MODO']}: {p['QTD']} exemplares → {qtd_envios} {acao}", "INFO")

                    formato_base = p["FORMATO"]
               

                    if "RICOH" in impressora_selecionada:
                        job_name = f"{p['IDENTIFIC']}_{p['NOMEFIC']}"
                    elif "BALTORO" in impressora_selecionada:
                        job_name = f"{p['NOMEFIC']}_{p['IDENTIFIC']}"
                    else:
                        job_name = p["NOMEFIC"]
                    if opcoes['identificar_envio']:
                        job_name = f"TXT{p['TXT_NUMERO']:02d}_L{p['LINHA']}_{job_name}"
                

                    cliente_envio = gprint_identificar_cliente(p['IDENTIFIC'], p['CAMINHO'], lote)
                    # ===== REGISTRO DE MONTAGEM COM SUCESSO =====
                    dados_montagem = {
                        'lote': lote,
                        'cliente': cliente_envio,
                        'pilha': pilha,
                        'arquivo': nome_pdf,
                        'maquina': impressora_selecionada,
                        'ip': ip_extraido,
                        'formato': p['FORMATO'],
                        'modo': p['MODO'],
                        # Um PDF final preparado. As copias enviadas sao
                        # registradas individualmente na etapa de envio.
                        'quantidade': 1,
                        'status': 'Montagem OK',
                        'erro': '',
                        'copia': '0/0',
                        'usuario': usuario,
                        'montagem_ok': 1,
                        'envio_ok': 0
                    }
                    self.registrar_log_sqlite(dados_montagem)
                    if guardar_pdf:
                        pasta = gprint_pasta_saida_txt_miolo(output_dir, p, id_execucao)
                        pasta_io = Path('\\\\?\\' + str(pasta.absolute())) if os.name == 'nt' else pasta
                        base = gprint_nome_saida_miolo(p['NOMEFIC'], f"L{p['LINHA']}", 130)
                        for numero in range(1, qtd_envios + 1):
                            sufixo = f"_c{numero}" if qtd_envios > 1 else ""
                            destino = pasta / f"{base}{sufixo}.pdf"
                            try:
                                pasta_io.mkdir(parents=True, exist_ok=True)
                                while True:
                                    try:
                                        arquivo = (pasta_io / destino.name).open('xb')
                                        break
                                    except FileExistsError:
                                        destino = pasta / f"{base}{sufixo}_{uuid.uuid4().hex[:6]}.pdf"
                                try:
                                    with arquivo, open(montado, 'rb') as origem:
                                        shutil.copyfileobj(origem, arquivo, length=1024 * 1024)
                                except OSError:
                                    (pasta_io / destino.name).unlink(missing_ok=True)
                                    raise
                            except OSError as erro:
                                salvos_erro_count += 1
                                falhas_resumo.append(f"{destino.name} | salvar PDF: {erro}")
                                self.log(f"Erro ao salvar {destino}: {erro}", "ERRO")
                                continue
                            salvos_count += 1
                            pastas_salvas.add(str(pasta))
                            self.log(f"PDF salvo: {destino}", "SUCESSO")
                            self.registrar_log_sqlite(dict(
                                dados_montagem, arquivo=destino.name, status="Salvo",
                                copia=f"{numero}/{qtd_envios}", montagem_ok=0,
                            ))
                        shutil.rmtree(os.path.dirname(montado), ignore_errors=True)
                        success_count += 1
                        continue

                    copias_a_conferir = 0
                    # Loop de envios (ou salvamentos)

                    for envio_idx in range(qtd_envios):
                        copia_num = envio_idx + 1

                        # Aguarda arquivo liberar
                        timeout_arquivo = 10
                        inicio = time.time()
                        while True:
                            try:
                                with open(output_path, "rb") as f:
                                    f.read(1)
                                break
                            except Exception:
                                if time.time() - inicio > timeout_arquivo:
                                    raise Exception("Arquivo não liberou para leitura")
                                time.sleep(0.5)

                        if envio_automatico:
                            self.log("🖨️ Impressão automática ativada", "INFO")
                            sucesso, erro, timeout_lpr = self.enviar_por_lpr(
                                output_path,
                                ip_extraido,
                                formato_base,
                                job_name,
                                copia_num,
                                qtd_envios, direto=True
                            )
                            if sucesso:
                                envio_count += 1
                                status = "Enviado"
                                erro = ""
                                envio_ok_val = 1
                            else:
                                envio_erro_count += 1
                                status = "Timeout no envio" if timeout_lpr else "Falha no envio"
                                if timeout_lpr:
                                    # Inclui a cópia de aceite incerto e as que ficaram sem tentativa.
                                    copias_a_conferir = qtd_envios - envio_idx
                                falhas_resumo.append(
                                    f"TXT {numero_txt} | {p['ARQUIVO']} | envio {copia_num}/{qtd_envios}: {erro}")
                                envio_ok_val = 0
                        # ===== REGISTRO DE ENVIO/SALVAMENTO =====
                        dados_log = {
                            'lote': lote,
                            'pilha': pilha,
                            'cliente': cliente_envio,
                            'arquivo': nome_pdf,
                            'maquina': impressora_selecionada,
                            'ip': ip_extraido,
                            'formato': p['FORMATO'],
                            'modo': p['MODO'],
                            # Cada linha representa UM envio LPR (ou uma
                            # copia salva manualmente), nunca o total do grupo.
                            # Quando um unico job encapsula varios exemplares,
                            # o total fisico deve ser apurado separadamente.
                            'quantidade': 1,
                            'status': status,
                            'erro': erro,
                            'copia': f"{copia_num}/{qtd_envios}",
                            'usuario': usuario,
                            'montagem_ok': 0,
                            'envio_ok': envio_ok_val
                        }
                        self.registrar_log_sqlite(dados_log)
                        if not sucesso:
                            if pdf_guardado is None:
                                try:
                                    os.makedirs(pasta_saida_txt, exist_ok=True)
                                    shutil.copy2(output_path, destino_pdf)
                                    pdf_guardado = destino_pdf
                                except OSError as erro:
                                    preservar_temporarios = True
                                    self.log(f"PDF de pendência mantido no temporário: {output_path} ({erro})", "ERRO")
                            pendencias_lpr.append({
                                'processo': p, 'pdf': pdf_guardado or output_path, 'job': job_name,
                                'copia': copia_num, 'total_envios': qtd_envios,
                                'job_unico': job_unico_por_montagem, 'log': dados_log,
                                'situacao': 'conferir' if timeout_lpr else 'reenviar',
                            })
                            if timeout_lpr:
                                for numero in range(copia_num + 1, qtd_envios + 1):
                                    pendencias_lpr.append(dict(
                                        pendencias_lpr[-1], copia=numero, situacao='aguardando',
                                        log=dict(dados_log, copia=f"{numero}/{qtd_envios}",
                                                 erro="Envio não iniciado após timeout da cópia anterior.")
                                    ))


                        if copias_a_conferir:
                            self.log(
                                f"{copias_a_conferir - 1} cópia(s) restante(s) sem tentativa. "
                                "Confira a cópia com timeout na fila antes de reenviar.", "ERRO"
                            )
                            break
                        # Mantém a pausa entre envios mesmo ao terminar uma linha cancelada.
                        if envio_automatico:
                            if copia_num < qtd_envios:
                                time.sleep(1.5)

                    if not any(item['pdf'] == montado for item in pendencias_lpr):
                        shutil.rmtree(os.path.dirname(montado), ignore_errors=True)
                    success_count += 1
               
                except Exception as e:
                    if self.cancelamento.is_set() and retomada <= i:
                        break
                    retomada = i + 1
                    self.log(f"❌ Erro: {str(e)}", "ERRO")
                    error_count += 1
                    falhas_resumo.append(
                        f"TXT {p.get('TXT_NUMERO', 1)} | {p.get('ARQUIVO', '?')} | {etapa_atual}: {e}")
                    logging.error(f"Erro detalhado: {e}", exc_info=True)
                
                    # ===== REGISTRO DE FALHA NA MONTAGEM =====
                    dados_erro_montagem = {
                        'lote': lote,
                        'pilha': pilha,
                        'arquivo': p.get('NOMEFIC', 'desconhecido'),
                        'maquina': impressora_selecionada,
                        'ip': ip_extraido,
                        'formato': p.get('FORMATO', ''),
                        'modo': p.get('MODO', ''),
                        'quantidade': 0,
                        'status': 'Montagem Erro',
                        'erro': str(e),
                        'copia': '0/0',
                        'usuario': usuario,
                        'montagem_ok': 0,
                        'envio_ok': 0
                    }
                    self.registrar_log_sqlite(dados_erro_montagem)

        finally:
            if executor is not None:
                executor.shutdown(wait=True, cancel_futures=True)
            # Só remove os insumos temporários desta execução; preserva os PDFs gerados.
            try:
                if not preservar_temporarios:
                    shutil.rmtree(sessao_temp)
                    self.log("🧹 Temporários do miolo removidos", "INFO")
            except OSError as erro_limpeza:
                self.log(f"⚠️ Não foi possível remover temporários: {erro_limpeza}", "INFO")

        
        # Registros foram guardados localmente durante o processamento.
        # Uma unica sincronizacao de lotes, sem entrar no banco por PDF/copia.
        gprint_sincronizar_pendentes(
            self.log_db_path, root=self.app.root,
            emitir_log=lambda msg: self.log(msg, "INFO")
        )

        pendentes = self.processos[retomada:] if self.cancelamento.is_set() else []
        cancelado = bool(pendentes)
        fim_execucao = datetime.now()
        duracao = max(0, int(time.monotonic() - inicio_cronometro))
        resumo_dados = {
            'cancelado': cancelado, 'inicio': inicio_execucao, 'fim': fim_execucao,
            'duracao': duracao, 'total': len(self.processos), 'iniciados': iniciados_count,
            'montados': montados_count, 'concluidos': success_count, 'erros': error_count,
            'envios': envio_count, 'erros_envio': envio_erro_count,
            'salvos': salvos_count, 'erros_salvar': salvos_erro_count,
            'txt': len(txt_processados), 'filas': sorted(filas_processadas),
            'modos': modos_processados, 'maquina': impressora_selecionada,
            'ip': ip_extraido, 'usuario': usuario, 'sangria': sangria_mm,
            'automatico': envio_automatico, 'uma_copia': somente_uma_copia,
            'pasta': pasta_lote, 'pastas_salvas': sorted(pastas_salvas),
            'falhas': falhas_resumo, 'pendentes': len(pendentes),
            'pendencias_lpr': pendencias_lpr,
        }
        return resumo_dados, pendentes

    def _atualizar_progresso_miolo(self, feitos, total):
        self.progress['value'] = feitos
        self.progress_label.config(text=f"{feitos}/{total}")

    def _finalizar_miolo(self, dados, pendentes, erro=None):
        self.finalizando = True
        try:
            self._mostrar_resultado_miolo(dados, pendentes, erro)
        finally:
            self.finalizando = False

    def _mostrar_resultado_miolo(self, dados, pendentes, erro):
        self._progresso_miolo = None
        self.indicadores_miolo.finalizar()
        self.btn_processar.config(state='normal', text='▶ Processar e Enviar')
        self.btn_select.config(state='normal')
        self.btn_cancelar.config(state='disabled')
        self.processando = False
        if erro is not None:
            self.status_var.set("Falha no processamento do miolo")
            if self.app.permitir_trabalho():
                messagebox.showerror("DPrint - Miolo", erro, parent=self)
            return

        resumo, situacao = self._gerar_resumo_final_miolo(dados)
        for linha in resumo.splitlines():
            self.log(linha, 'ERRO' if dados['falhas'] else 'INFO')
        self._atualizar_progresso_miolo(dados['total'] - len(pendentes), dados['total'])
        self.status_var.set(
            f"{situacao}: {dados['montados']}/{dados['total']} montados | "
            f"LPR: {dados['envios']} OK / {dados['erros_envio']} falhas | Salvos: {dados['salvos']}"
        )
        sessao = os.path.basename(dados['pasta'])
        if pendentes:
            # O botão Processar também retoma apenas as linhas restantes nesta sessão.
            self.processos = pendentes
            self._atualizar_lista_miolo()
            if not self.app.permitir_trabalho() or messagebox.askyesno(
                "DPrint - Miolo cancelado",
                f"Restam {len(pendentes)} linha(s) na fila. Deseja exportar os TXTs para a pasta cancelados?",
                parent=self,
            ):
                self._exportar_miolo_cancelado(pendentes, sessao)

        exibir = messagebox.showwarning if dados['cancelado'] or dados['falhas'] else messagebox.showinfo
        if self.app.permitir_trabalho():
            exibir(f'DPrint - Miolo: {situacao}', resumo, parent=self)

        itens_lpr = dados['pendencias_lpr']
        if itens_lpr:
            relatorio = os.path.join(dados['pasta'], 'erros_envio_lpr.txt')
            gravado = gprint_registrar_pendencias_lpr(self.log, relatorio, "Envio original", itens_lpr)
            reenviaveis = sum(item['situacao'] == 'reenviar' for item in itens_lpr)
            mensagem = (
                f"{reenviaveis} envio(s) com erro podem ser repetidos usando os PDFs já montados.\n"
                f"{len(itens_lpr) - reenviaveis} envio(s) precisam de conferência por causa de timeout.\n\n"
                + (f"Detalhes: {relatorio}" if gravado else "Falha ao salvar os detalhes. Consulte o log.")
            )
            if reenviaveis and self.app.permitir_trabalho() and messagebox.askyesno(
                "DPrint - Reenviar miolos?", mensagem + "\n\nDeseja reenviar agora os envios com erro?",
                parent=self,
            ) and self.app.permitir_trabalho():
                self.cancelamento.clear()
                self.processando = True
                self.btn_processar.config(state='disabled')
                self.btn_select.config(state='disabled')
                self.btn_cancelar.config(state='normal')
                self.status_var.set("Reenviando PDFs de miolo já montados…")
                self.thread = threading.Thread(
                    target=self._reenviar_miolo_lpr, args=(itens_lpr, relatorio, sessao), daemon=True)
                self.thread.start()
            else:
                self._exportar_pendencias_lpr(itens_lpr, sessao)

    def _reenviar_miolo_lpr(self, itens, relatorio, sessao):
        bloqueados = set()
        aceitos = 0
        try:
            for item in itens:
                if self.cancelamento.is_set():
                    break
                if item['situacao'] != 'reenviar':
                    continue
                log = item['log']
                if item['pdf'] in bloqueados:
                    item['situacao'] = 'aguardando'
                    item['log'] = dict(log, erro="Reenvio adiado após timeout de outra cópia deste PDF.")
                    gprint_registrar_pendencias_lpr(self.log, relatorio, "Reenvio adiado", [item])
                    continue
                sucesso, erro, timeout = self.enviar_por_lpr(
                    item['pdf'], log['ip'], log['formato'], item['job'], item['copia'], item['total_envios']
                )
                item['situacao'] = 'aceito' if sucesso else 'conferir' if timeout else 'reenviar'
                status = 'Enviado' if sucesso else 'Timeout no reenvio' if timeout else 'Falha no reenvio'
                item['log'] = dict(log, status=status, erro=erro, envio_ok=int(sucesso))
                gprint_registrar_pendencias_lpr(self.log, relatorio, "Tentativa de reenvio", [item])
                self.registrar_log_sqlite(item['log'])
                aceitos += int(sucesso)
                if timeout:
                    bloqueados.add(item['pdf'])
                self.cancelamento.wait(1.5)
        except Exception:
            logging.exception("Falha ao finalizar o reenvio de miolo")
        finally:
            gprint_sincronizar_pendentes(
                self.log_db_path, root=self.app.root, emitir_log=self.log)
            self.after(0, self._finalizar_reenvio_miolo, itens, sessao, aceitos)

    def _finalizar_reenvio_miolo(self, itens, sessao, aceitos):
        self.finalizando = True
        try:
            self._mostrar_resultado_reenvio_miolo(itens, sessao, aceitos)
        finally:
            self.finalizando = False

    def _mostrar_resultado_reenvio_miolo(self, itens, sessao, aceitos):
        self.processando = False
        self.btn_processar.config(state='normal')
        self.btn_select.config(state='normal')
        self.btn_cancelar.config(state='disabled')
        restantes = sum(item['situacao'] != 'aceito' for item in itens)
        self.status_var.set(f"Reenvio LPR: {aceitos} aceito(s) | {restantes} pendente(s)")
        self._exportar_pendencias_lpr(itens, sessao)
        if self.app.permitir_trabalho():
            messagebox.showinfo("DPrint - Reenvio concluído", self.status_var.get(), parent=self)

    def _exportar_pendencias_lpr(self, itens, sessao):
        por_destino = {'reenvio_lpr': {}, 'conferir_lpr': {}}
        for item in itens:
            if item['situacao'] == 'aceito':
                continue
            subpasta = 'reenvio_lpr' if item['situacao'] == 'reenviar' else 'conferir_lpr'
            p = item['processo']
            chave = (p['TXT_ORIGEM'], p['LINHA'])
            contagens = por_destino[subpasta]
            quantidade = p['QTD'] if item['job_unico'] else contagens.get(chave, (p, 0))[1] + 1
            contagens[chave] = (p, quantidade)
        titulos = {
            'reenvio_lpr': "TXTs com cópias que ainda precisam de reenvio",
            'conferir_lpr': "Confira as cópias com timeout na fila antes de usar estes TXTs",
        }
        for subpasta, contagens in por_destino.items():
            if contagens:
                self._exportar_miolo_txt(contagens.values(), subpasta, sessao, titulos[subpasta])

    def _exportar_miolo_cancelado(self, pendentes, sessao):
        self._exportar_miolo_txt(
            [(p, p['QTD']) for p in pendentes], 'cancelados', sessao, "TXTs pendentes exportados"
        )

    def _exportar_miolo_txt(self, itens, subpasta, sessao, titulo):
        gprint_exportar_txt_pendentes(itens, subpasta, sessao, titulo, self, self.log,
                                     notificar=self.app.permitir_trabalho())

    def selecionar_txt(self):
        if self.processando:
            messagebox.showwarning("Miolo em processamento", "Aguarde o processamento atual terminar.")
            return
        selecionados = filedialog.askopenfilenames(
            title="Selecionar arquivos TXT de miolo",
            filetypes=[("Arquivos TXT", "*.txt")]
        )
        if not selecionados:
            return  # Cancelar nao altera a selecao anterior
        self.ler_arquivo_txt_miolo(selecionados)

    @staticmethod
    def _validar_total_txt_miolo(quantidade, limite):
        if limite > 0 and quantidade > limite:
            raise ValueError(f'Seu limite é de {limite} arquivo(s) TXT por lote. '
                             f'Foram selecionados {quantidade}.')

    def ler_arquivo_txt_miolo(self, arquivos=None):
        """Carrega todos os TXT mantendo cada linha vinculada ao seu TXT de origem."""
        try:
            if self.processando:
                raise RuntimeError("Aguarde o processamento atual terminar.")
            if arquivos is None:
                arquivos = getattr(self, "arquivos_txt", []) or (
                    [self.arquivo_txt] if getattr(self, "arquivo_txt", None) else []
                )
            arquivos = list(dict.fromkeys(os.path.normpath(p) for p in arquivos))
            if not arquivos:
                return False
            max_txt, _ = self.app.acessos.ler_limites_miolo(self.app.conta)
            self._validar_total_txt_miolo(len(arquivos), max_txt)

            novos_processos = []
            # Somente substitui a fila atual quando TODOS os arquivos forem lidos.
            for numero_txt, caminho_txt in enumerate(arquivos, start=1):
                lines = None
                encodings = ['utf-8-sig', 'utf-8', 'cp1252', 'latin-1']
                for enc in encodings:
                    try:
                        with open(caminho_txt, 'r', encoding=enc, newline='') as f:
                            lines = f.readlines()
                        self.log(f"TXT {numero_txt}: {os.path.basename(caminho_txt)} (encoding: {enc})", "INFO")
                        break
                    except UnicodeDecodeError:
                        continue
                if lines is None:
                    raise ValueError(f"Nao foi possivel identificar a codificacao do TXT: {caminho_txt}")

                for idx, linha_original in enumerate(lines):
                    linha = linha_original.strip()
                    if not linha or linha.startswith('#'):
                        continue

                    campos = linha.split('|')
                    if len(campos) < 13:
                        continue

                    cod_acab = campos[9].strip()
                    mapa_acab = {
                        "1": "Corta e Empilha / 2 na folha",
                        "2": "Grampo",
                        "3": "1 na folha",
                        "4": "Corta e Empilha Rotacionado"
                    }
                    desc_acab = mapa_acab.get(cod_acab, "Desconhecido")

                    qtd = int(campos[2].strip()) if campos[2].strip().isdigit() else 1
                    qtd_total_str = campos[10].strip() if len(campos) > 10 else "0"
                    try:
                        qtd_total = int(qtd_total_str)
                    except:
                        qtd_total = 0

                    processo = {
                        "LINHA": idx + 1,
                        "CAMINHO": os.path.normpath(campos[0].strip().replace('\ufeff', '').replace('/', '\\')),
                        "ARQUIVO": campos[1].strip(),
                        "QTD": qtd,
                        "CODIGOACAB": cod_acab,
                        "QTD_total": qtd_total,
                        "NOMEFIC": campos[11].strip(),
                        "FORMATO": campos[12].strip(),
                        "IDENTIFIC": campos[13].strip() if len(campos) > 13 else ""
                    }

                    if cod_acab == "1":
                        modo = "corta_empilha_rotacionado" if qtd < 10 else "dois_na_folha"
                    elif cod_acab == "2":
                        modo = "grampo"
                    elif cod_acab == "3":
                        modo = "um_na_folha"
                    elif cod_acab == "4":
                        modo = "corta_empilha_rotacionado" if qtd < 10 else "dois_na_folha"
                    elif cod_acab == "5":
                        modo = "um_na_folha_atexco"
                    elif cod_acab == "6":
                        modo = "dois_na_folha_rotacionado"
                    else:
                        modo = "Corta_empilha"

                    partes = processo["FORMATO"].split('_')
                    if len(partes) >= 2:
                        formato_str = partes[1]
                    else:
                        formato_str = partes[0]

                    formato_limpo = formato_str.lower().replace(',', '.')
                    try:
                        if 'x' in formato_limpo:
                            dim_parts = formato_limpo.split('x')
                        elif 'X' in formato_limpo:
                            dim_parts = formato_limpo.lower().split('x')
                        else:
                            raise ValueError("Formato não contém 'x'")

                        dim1 = float(dim_parts[0])
                        dim2 = float(dim_parts[1])

                        if cod_acab == "3":
                            largura_mm = min(dim1, dim2) * 10
                            altura_mm = max(dim1, dim2) * 10
                            espacamento = 0
                        else:
                            largura_mm = max(dim1, dim2) * 10
                            altura_mm = min(dim1, dim2) * 10
                            if (int(round(dim1)) == 22 and int(round(dim2)) == 32) or \
                               (int(round(dim1)) == 32 and int(round(dim2)) == 22):
                                espacamento = 3
                            else:
                                espacamento = 0

                        processo.update({
                            "LARGURA_MM": largura_mm,
                            "ALTURA_MM": altura_mm,
                            "ESPACAMENTO": espacamento,
                            "MODO": modo,
                            "DESC_ACAB": desc_acab
                        })

                    except Exception as e:
                        self.log(f"Erro ao converter formato da linha {idx+1}: {e} - usando valores padrão", "AVISO")
                        processo.update({
                            "LARGURA_MM": 480,
                            "ALTURA_MM": 320,
                            "ESPACAMENTO": 0,
                            "MODO": modo,
                            "DESC_ACAB": desc_acab
                        })

                    processo["TXT_ORIGEM"] = caminho_txt
                    processo["TXT_NUMERO"] = numero_txt
                    processo["LINHA_ORIGINAL"] = linha_original
                    novos_processos.append(processo)


            # Confirmacao atomica da nova fila de trabalhos: nao deixa selecao parcial.
            self.processos = novos_processos
            self.arquivos_txt = arquivos
            self.arquivo_txt = arquivos[0]  # compatibilidade com fluxo de TXT unico
            self.nome_base_txt = os.path.splitext(os.path.basename(arquivos[0]))[0]

            self._atualizar_lista_miolo()
            quantidade = len(arquivos)
            self.status_var.set(f"✅ {len(self.processos)} processos de {quantidade} TXT carregados")
            self.log(f"✅ {quantidade} TXT carregado(s), total {len(self.processos)} processos", "SUCESSO")
            for numero, caminho in enumerate(arquivos, start=1):
                self.log(f"   TXT {numero}: {caminho}", "INFO")
            return True
        except Exception as e:
            messagebox.showerror("Erro ao carregar TXT", f"Nao foi possivel carregar todos os TXT:\n{e}")
            self.log(f"ERRO ao carregar TXT: {e}", "ERRO")
            return False

    def _atualizar_lista_miolo(self):
        self.tree.delete(*self.tree.get_children())
        for processo in self.processos:
            partes = processo['FORMATO'].split('_')
            self.tree.insert('', 'end', values=(
                processo['TXT_NUMERO'],
                f"L{processo['LINHA']}",
                os.path.basename(processo['ARQUIVO']),
                partes[min(1, len(partes) - 1)].upper(),
                processo['CODIGOACAB'],
                processo['MODO'],
                processo['QTD'],
                processo['QTD_total'],
            ))
        arquivos = list(dict.fromkeys(p['TXT_ORIGEM'] for p in self.processos))
        self.file_label.config(text=(
            os.path.basename(arquivos[0]) if len(arquivos) == 1
            else f"{len(arquivos)} TXT selecionados | {len(self.processos)} processos"
        ))

def inserir_recorte_pdf_espelhado(origem, saida, recorte, destino, rotate=0,
                                  flip_horizontal=False, flip_vertical=False):
    """Copia conteúdo PDF vetorial e reflete a matriz, sem rasterizar as cores."""
    existentes = {
        item[0] for item in saida.get_xobjects()
        if len(item) >= 3 and item[2] == 0
    }
    saida.show_pdf_page(
        destino,
        origem.parent,
        origem.number,
        clip=recorte,
        rotate=rotate % 360,
        overlay=True,
    )

    novos = [
        item for item in saida.get_xobjects()
        if len(item) >= 4 and item[2] == 0 and item[0] not in existentes
    ]
    if not novos:
        raise RuntimeError("Não foi possível localizar o recorte vetorial da sangria.")

    xref = novos[-1][0]
    tipo, matriz_txt = saida.parent.xref_get_key(xref, "Matrix")
    numeros = [float(n) for n in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", matriz_txt)]
    if tipo != "array" or len(numeros) != 6:
        raise RuntimeError("A matriz do recorte vetorial está em formato inesperado.")

    a, b, c, d, e, f = numeros
    if flip_horizontal:
        # Reflexão no eixo vertical central do retângulo de destino.
        a, c, e = -a, -c, destino.x0 + destino.x1 - e
    if flip_vertical:
        # Reflexão no eixo horizontal central; converte Y da página para PDF.
        b, d, f = -b, -d, 2 * saida.rect.height - destino.y0 - destino.y1 - f

    matriz = "[{} {} {} {} {} {}]".format(*(f"{v:.10g}" for v in (a, b, c, d, e, f)))
    saida.parent.xref_set_key(xref, "Matrix", matriz)



def aplicar_sangria_espelhada_externa(page, nova, trim_original, destino, sangria_pt, bordas, rotate=0):
    """
    Cria a sangria espelhada copiando os vetores e imagens originais do PDF.
    Assim, não renderiza os recortes em RGB/CMYK nem recalcula suas separações.
    """
    mapa_bordas = {
        0:   {'top': 'top', 'bottom': 'bottom', 'left': 'left', 'right': 'right'},
        90:  {'top': 'left', 'bottom': 'right', 'left': 'bottom', 'right': 'top'},
        180: {'top': 'bottom', 'bottom': 'top', 'left': 'right', 'right': 'left'},
        270: {'top': 'right', 'bottom': 'left', 'left': 'top', 'right': 'bottom'}
    }
    mapa = mapa_bordas.get(rotate % 360, mapa_bordas[0])

    for borda_dest in bordas:
        borda_orig = mapa[borda_dest]
        if borda_orig == 'top':
            rect = fitz.Rect(trim_original.x0, trim_original.y0,
                             trim_original.x1, trim_original.y0 + sangria_pt)
        elif borda_orig == 'bottom':
            rect = fitz.Rect(trim_original.x0, trim_original.y1 - sangria_pt,
                             trim_original.x1, trim_original.y1)
        elif borda_orig == 'left':
            rect = fitz.Rect(trim_original.x0, trim_original.y0,
                             trim_original.x0 + sangria_pt, trim_original.y1)
        elif borda_orig == 'right':
            rect = fitz.Rect(trim_original.x1 - sangria_pt, trim_original.y0,
                             trim_original.x1, trim_original.y1)
        else:
            continue

        if borda_dest == 'top':
            dest_rect = fitz.Rect(destino.x0, destino.y0 - sangria_pt, destino.x1, destino.y0)
            flip_h, flip_v = False, True
        elif borda_dest == 'bottom':
            dest_rect = fitz.Rect(destino.x0, destino.y1, destino.x1, destino.y1 + sangria_pt)
            flip_h, flip_v = False, True
        elif borda_dest == 'left':
            dest_rect = fitz.Rect(destino.x0 - sangria_pt, destino.y0, destino.x0, destino.y1)
            flip_h, flip_v = True, False
        elif borda_dest == 'right':
            dest_rect = fitz.Rect(destino.x1, destino.y0, destino.x1 + sangria_pt, destino.y1)
            flip_h, flip_v = True, False
        else:
            continue

        inserir_recorte_pdf_espelhado(
            page, nova, rect, dest_rect, rotate=rotate,
            flip_horizontal=flip_h, flip_vertical=flip_v,
        )

    cantos = [
        ('top', 'left'),
        ('top', 'right'),
        ('bottom', 'left'),
        ('bottom', 'right')
    ]
    for b1, b2 in cantos:
        if b1 in bordas and b2 in bordas:
            borda_orig1 = mapa[b1]
            borda_orig2 = mapa[b2]
            lados_originais = {borda_orig1, borda_orig2}
            x0 = trim_original.x0 if 'left' in lados_originais else trim_original.x1 - sangria_pt
            x1 = x0 + sangria_pt
            y0 = trim_original.y0 if 'top' in lados_originais else trim_original.y1 - sangria_pt
            y1 = y0 + sangria_pt
            rect = fitz.Rect(x0, y0, x1, y1)

            if b1 == 'top' and b2 == 'left':
                dest_rect = fitz.Rect(destino.x0 - sangria_pt, destino.y0 - sangria_pt, destino.x0, destino.y0)
            elif b1 == 'top' and b2 == 'right':
                dest_rect = fitz.Rect(destino.x1, destino.y0 - sangria_pt, destino.x1 + sangria_pt, destino.y0)
            elif b1 == 'bottom' and b2 == 'left':
                dest_rect = fitz.Rect(destino.x0 - sangria_pt, destino.y1, destino.x0, destino.y1 + sangria_pt)
            elif b1 == 'bottom' and b2 == 'right':
                dest_rect = fitz.Rect(destino.x1, destino.y1, destino.x1 + sangria_pt, destino.y1 + sangria_pt)
            else:
                continue

            inserir_recorte_pdf_espelhado(
                page, nova, rect, dest_rect, rotate=rotate,
                flip_horizontal=True, flip_vertical=True,
            )


def desenhar_marcas(page, trim, tam, gap=2*MM, lado=None):
    """Desenha marcas de corte vetoriais ao redor do retângulo de corte."""
    x0, y0, x1, y1 = trim
    shape = page.new_shape()
    if lado in (None, 'esquerda'):
        shape.draw_line((x0, y0 - tam), (x0, y0 - gap))
        shape.draw_line((x0 - tam, y0), (x0 - gap, y0))
        shape.draw_line((x0, y1 + tam), (x0, y1 + gap))
        shape.draw_line((x0 - tam, y1), (x0 - gap, y1))
    if lado in (None, 'direita'):
        shape.draw_line((x1, y0 - tam), (x1, y0 - gap))
        shape.draw_line((x1 + tam, y0), (x1 + gap, y0))
        shape.draw_line((x1, y1 + tam), (x1, y1 + gap))
        shape.draw_line((x1 + tam, y1), (x1 + gap, y1))
    shape.finish(width=0.5)
    shape.commit()


def desenhar_marca_central_vertical(page, x, y0, y1, tam=5*MM, gap=2*MM):
    """Desenha as marcas de dobra no centro, acima e abaixo da página."""
    shape = page.new_shape()
    shape.draw_line((x, y0 - tam), (x, y0 - gap))
    shape.draw_line((x, y1 + tam), (x, y1 + gap))
    shape.finish(width=0.5)
    shape.commit()


def pagina_tem_conteudo(page):
    if page.get_contents(): return True
    if page.get_text("text").strip(): return True
    if page.get_images(): return True
    return False
def obter_area_corte_segura(page, w_ref, h_ref):
    if page.trimbox and page.trimbox.width > 0 and page.trimbox.height > 0: return page.trimbox
    rect = page.rect
    if rect.width > 0 and rect.height > 0: return rect
    return fitz.Rect(0, 0, w_ref, h_ref)
def calcular_y_com_sangria(altura_pt, h, sangria_pt):
    if h + 2 * sangria_pt > altura_pt:
        return (altura_pt - h) / 2, False
    else:
        y_center = (altura_pt - h) / 2
        y = max(sangria_pt, min(y_center, altura_pt - h - sangria_pt))
        return y, True
def ajustar_para_media_box(rect, largura, altura):
    x0 = max(0, min(rect.x0, largura - 1))
    y0 = max(0, min(rect.y0, altura - 1))
    x1 = max(x0 + 1, min(rect.x1, largura))
    y1 = max(y0 + 1, min(rect.y1, altura))
    return fitz.Rect(x0, y0, x1, y1)


def inserir_identificacao_miolo(pagina, caixa, texto, rotacao=0):
    """Usa 5 pt sempre que a identificação couber na caixa original."""
    if not texto or caixa.is_empty:
        return

    estilo = dict(fontname="helv", align=fitz.TEXT_ALIGN_CENTER, rotate=rotacao)
    if pagina.insert_textbox(caixa, texto, fontsize=5, **estilo) >= 0:
        return

    largura_texto = fitz.Font("helv").text_length(texto, fontsize=1)
    # Folga para o arredondamento do cálculo de largura no PyMuPDF.
    if largura_texto > 0:
        tamanho_fonte = min(5, (caixa.width * 0.999) / largura_texto)
        if pagina.insert_textbox(caixa, texto, fontsize=tamanho_fonte, **estilo) >= 0:
            return
    raise ValueError(f"A identificação do miolo não cabe na página {pagina.number + 1}.")


def corta_empilha_rotacionado(input_path, output_path, output_width, output_height,sangria_mm=3, add_marcas=True,texto_offset_normal_mm=0.5, texto_offset_180_mm=0.5,comprimir_entrada=False):

    # Se solicitado, comprime o PDF de entrada num arquivo temporário
    if comprimir_entrada:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp_input = tmp.name
        comprimir_pdf(input_path, tmp_input)
        doc = fitz.open(tmp_input)
    else:
        doc = fitz.open(input_path)

    if len(doc) == 0:
        print("Erro: O documento PDF está vazio.")
        doc.close()
        return False

    nome_arquivo = os.path.basename(input_path)

    # ------------------------------------------------------------
    # 1. Determinar tamanho padronizado para páginas em branco
    # ------------------------------------------------------------
    def _tamanho_padronizado(doc):
        larguras = []
        alturas = []
        for i in range(len(doc)):
            page = doc[i]
            # Tenta obter trim box já definida, ou media box
            trim = page.trimbox
            if trim.is_infinite or trim.is_empty:
                trim = page.mediabox
            larguras.append(trim.width)
            alturas.append(trim.height)
        if not larguras:
            return 210 * MM, 297 * MM  # fallback A4
        # Usa mediana para evitar outliers
        largura_pad = sorted(larguras)[len(larguras)//2]
        altura_pad = sorted(alturas)[len(alturas)//2]
        return largura_pad, altura_pad

    largura_padrao, altura_padrao = _tamanho_padronizado(doc)

    # ------------------------------------------------------------
    # 2. Ajustar total de páginas para múltiplo de 4
    # ------------------------------------------------------------
    total_original = len(doc)
    if total_original % 2 != 0:
        doc.new_page(width=largura_padrao, height=altura_padrao)
        # Define trimbox igual à mediabox
        doc[-1].set_trimbox(doc[-1].mediabox)
        print(f"Total ímpar ({total_original}). Adicionada 1 página em branco (tamanho padronizado).")

    if len(doc) % 4 != 0:
        for _ in range(2):
            doc.new_page(width=largura_padrao, height=altura_padrao)
            doc[-1].set_trimbox(doc[-1].mediabox)
        print(f"Total não múltiplo de 4. Adicionadas 2 páginas em branco (tamanho padronizado).")

    out = fitz.open()
    sangria_pt = sangria_mm * MM
    offset_normal_pt = texto_offset_normal_mm * MM
    offset_180_pt = texto_offset_180_mm * MM
    espaco_horizontal_pt = 0 * MM

    total = len(doc)

    ref_page = doc.load_page(0)
    if ref_page is None:
        ref_page = doc[0]
    if ref_page is None:
        print("Erro: não foi possível carregar a primeira página.")
        doc.close()
        out.close()
        return False

    trim_ref = obter_area_corte_segura(ref_page, 210 * MM, 297 * MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    # =========================================================================
    # Função de identificação (mantida)
    # =========================================================================
    def _adicionar_identificacao(nova_page, texto_esq, texto_dir, destino_esq, destino_dir, rot_esq, rot_dir):
        altura_texto = 4 * MM
        margem_min = 0.5 * MM

        if texto_esq:
            if rot_esq == 180:
                y0 = destino_esq.y1 + offset_180_pt
                y1 = y0 + altura_texto
                if y1 > nova_page.rect.height - margem_min:
                    y1 = nova_page.rect.height - margem_min
                    y0 = y1 - altura_texto
                rect = fitz.Rect(destino_esq.x0, y0, destino_esq.x1, y1)
                inserir_identificacao_miolo(nova_page, rect, texto_esq, rotacao=180)
            else:
                y1 = destino_esq.y0 - offset_normal_pt
                y0 = y1 - altura_texto
                if y0 < margem_min:
                    y0 = margem_min
                    y1 = y0 + altura_texto
                rect = fitz.Rect(destino_esq.x0, y0, destino_esq.x1, y1)
                inserir_identificacao_miolo(nova_page, rect, texto_esq)

        if texto_dir:
            if rot_dir == 180:
                y0 = destino_dir.y1 + offset_180_pt
                y1 = y0 + altura_texto
                if y1 > nova_page.rect.height - margem_min:
                    y1 = nova_page.rect.height - margem_min
                    y0 = y1 - altura_texto
                rect = fitz.Rect(destino_dir.x0, y0, destino_dir.x1, y1)
                inserir_identificacao_miolo(nova_page, rect, texto_dir, rotacao=180)
            else:
                y1 = destino_dir.y0 - offset_normal_pt
                y0 = y1 - altura_texto
                if y0 < margem_min:
                    y0 = margem_min
                    y1 = y0 + altura_texto
                rect = fitz.Rect(destino_dir.x0, y0, destino_dir.x1, y1)
                inserir_identificacao_miolo(nova_page, rect, texto_dir)

    # =========================================================================
    # Função que monta UMA face
    # =========================================================================
    def _montar_uma_face(idx_esq, idx_dir, rot_esq, rot_dir, esq_superior, lado):
        page_esq = doc[idx_esq]
        page_dir = doc[idx_dir]

        trim_esq = obter_area_corte_segura(page_esq, w_ref, h_ref)
        w_esq, h_esq = trim_esq.width, trim_esq.height
        trim_dir = obter_area_corte_segura(page_dir, w_ref, h_ref)
        w_dir, h_dir = trim_dir.width, trim_dir.height

        MARGEM_DESEJADA = 5 * MM
        MARGEM_MINIMA = 5 * MM
        ALTURA_TEXTO = 4 * MM

        if esq_superior:
            rot_sup = rot_esq
            rot_inf = rot_dir
            h_sup, h_inf = h_esq, h_dir
        else:
            rot_sup = rot_dir
            rot_inf = rot_esq
            h_sup, h_inf = h_dir, h_esq

        precisa_acima = (rot_sup == 0)
        precisa_abaixo = (rot_inf == 180)

        margem_superior_necessaria = MARGEM_DESEJADA
        margem_inferior_necessaria = MARGEM_DESEJADA

        if precisa_acima:
            margem_superior_necessaria = max(MARGEM_DESEJADA, offset_normal_pt + ALTURA_TEXTO)
        if precisa_abaixo:
            margem_inferior_necessaria = max(MARGEM_DESEJADA, offset_180_pt + ALTURA_TEXTO)

        altura_total_paginas = h_sup + h_inf
        espaco_disponivel = output_height - altura_total_paginas

        margem_superior = margem_superior_necessaria
        margem_inferior = margem_inferior_necessaria
        soma_margens = margem_superior + margem_inferior

        if soma_margens > espaco_disponivel:
            fator = espaco_disponivel / soma_margens if soma_margens > 0 else 1
            margem_superior = max(MARGEM_MINIMA, margem_superior * fator)
            margem_inferior = max(MARGEM_MINIMA, margem_inferior * fator)
            if margem_superior + margem_inferior > espaco_disponivel:
                margem_superior = MARGEM_MINIMA
                margem_inferior = max(MARGEM_MINIMA, espaco_disponivel - margem_superior)
            if espaco_disponivel < 0:
                print(f"Aviso: páginas maiores que a folha. Sobreposição inevitável.")

        y_sup = margem_superior
        y_inf = output_height - margem_inferior - h_inf

        if esq_superior:
            y_esq, y_dir = y_sup, y_inf
        else:
            y_esq, y_dir = y_inf, y_sup

        # CENTRALIZAÇÃO HORIZONTAL (CORRIGIDA)
        largura_total = w_esq + w_dir + espaco_horizontal_pt + 2 * sangria_pt
        x_inicio = (output_width - largura_total) / 2
        x1 = x_inicio + sangria_pt

        if largura_total > output_width:
            print(f"Aviso: largura total ({largura_total/MM:.2f} mm) excede a folha ({output_width/MM:.2f} mm). Centralizado, mas haverá corte nas laterais.")

        destino_esq = fitz.Rect(x1, y_esq, x1 + w_esq, y_esq + h_esq)
        destino_dir = fitz.Rect(x1 + w_esq + espaco_horizontal_pt, y_dir,
                                x1 + w_esq + espaco_horizontal_pt + w_dir, y_dir + h_dir)

        mediabox = fitz.Rect(0, 0, output_width, output_height)
        destino_esq = destino_esq.intersect(mediabox)
        destino_dir = destino_dir.intersect(mediabox)

        nova = out.new_page(width=output_width, height=output_height)

        # 1. Conteúdo das páginas
        if pagina_tem_conteudo(page_esq):
            nova.show_pdf_page(destino_esq, doc, idx_esq, clip=trim_esq, rotate=rot_esq)
        if pagina_tem_conteudo(page_dir):
            nova.show_pdf_page(destino_dir, doc, idx_dir, clip=trim_dir, rotate=rot_dir)

        # 2. Sangria (com definição correta de cabe_esq/cabe_dir)
        if sangria_pt > 0:
            cabe_esq = (destino_esq.x0 >= sangria_pt and destino_esq.x1 <= output_width - sangria_pt)
            cabe_dir = (destino_dir.x0 >= sangria_pt and destino_dir.x1 <= output_width - sangria_pt)

            if cabe_esq and pagina_tem_conteudo(page_esq):
                aplicar_sangria_espelhada_externa(page_esq, nova, trim_esq, destino_esq, sangria_pt,
                                                bordas=['top', 'bottom', 'left'], rotate=rot_esq)
            if cabe_dir and pagina_tem_conteudo(page_dir):
                aplicar_sangria_espelhada_externa(page_dir, nova, trim_dir, destino_dir, sangria_pt,
                                                bordas=['top', 'bottom', 'right'], rotate=rot_dir)

            bleed_total = fitz.Rect(
                destino_esq.x0 - sangria_pt,
                min(destino_esq.y0, destino_dir.y0) - sangria_pt,
                destino_dir.x1 + sangria_pt,
                max(destino_esq.y1, destino_dir.y1) + sangria_pt
            ).intersect(mediabox)
            if not bleed_total.is_empty and bleed_total.get_area() > 0:
                nova.set_bleedbox(bleed_total)

        # 3. Marcas de corte e dobra
        if add_marcas:
            desenhar_marcas(nova, destino_esq, tam=5*MM, gap=2*MM, lado='esquerda')
            desenhar_marcas(nova, destino_dir, tam=5*MM, gap=2*MM, lado='direita')
            x_centro = destino_esq.x1
            desenhar_marca_central_vertical(nova, x_centro, destino_esq.y0, destino_esq.y1,
                                            tam=5*MM, gap=2*MM)

        # 4. Trimbox
        trim_union = fitz.Rect(
            destino_esq.x0, min(destino_esq.y0, destino_dir.y0),
            destino_dir.x1, max(destino_esq.y1, destino_dir.y1)
        ).intersect(mediabox)
        if trim_union.is_empty or trim_union.get_area() == 0:
            trim_union = mediabox
        nova.set_trimbox(trim_union)

        # 5. Textos de identificação
        texto_esq = f"{idx_esq + 1}/{total} {nome_arquivo}"
        texto_dir = f"{idx_dir + 1}/{total} {nome_arquivo}"
        _adicionar_identificacao(nova, texto_esq, texto_dir, destino_esq, destino_dir, rot_esq, rot_dir)

    # =========================================================================
    # MONTAGEM DO CADERNO ÚNICO
    # =========================================================================
    metade = total // 2
    num_folhas = total // 4

    for i_folha in range(num_folhas):
        p_esq_frente = metade + 2 * i_folha + 1
        p_dir_frente = 2 * i_folha + 1
        p_esq_verso  = 2 * i_folha + 2
        p_dir_verso  = metade + 2 * i_folha + 2

        _montar_uma_face(p_esq_frente - 1, p_dir_frente - 1,
                         rot_esq=180, rot_dir=0, esq_superior=True, lado="FRENTE")
        _montar_uma_face(p_esq_verso - 1, p_dir_verso - 1,
                         rot_esq=0, rot_dir=180, esq_superior=False, lado="VERSO")

    out.save(output_path)
    doc.close()
    out.close()

    # Remove o arquivo temporário da compressão, se existir
    if comprimir_entrada:
        try:
            os.unlink(tmp_input)
        except:
            pass
        print("PDF comprimido usado como entrada e depois removido.")

    print(f"Montagem concluída: {num_folhas} folhas geradas (caderno único).")
    return True
def dois_na_folha_rotacionado(input_path, output_path, output_width, output_height, espacamento_mm=0, sangria_mm=3, add_marcas=True):
    """
    Montagem 2 na folha com a segunda página rotacionada 180 graus.
    """
    doc = fitz.open(input_path)
    out = fitz.open()
    sangria_pt = sangria_mm * MM
    espaco_pt = espacamento_mm * MM
    ref_page = doc[0]
    trim_ref = obter_area_corte_segura(ref_page, 210*MM, 297*MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    for page in doc:
        trim_original = obter_area_corte_segura(page, w_ref, h_ref)
        w, h = trim_original.width, trim_original.height

        nova = out.new_page(width=output_width, height=output_height)

        largura_total = 2 * w + espaco_pt + 2 * sangria_pt
        x_inicio = (output_width - largura_total) / 2

        if sangria_pt > 0:
            y, cabe = calcular_y_com_sangria(output_height, h, sangria_pt)
            sangria_aplicar = cabe
        else:
            y = (output_height - h) / 2
            sangria_aplicar = False

        x1 = x_inicio + sangria_pt
        destino1 = fitz.Rect(x1, y, x1 + w, y + h)
        destino1 = ajustar_para_media_box(destino1, output_width, output_height)

        x2 = x1 + w + espaco_pt
        destino2 = fitz.Rect(x2, y, x2 + w, y + h)
        destino2 = ajustar_para_media_box(destino2, output_width, output_height)

        if pagina_tem_conteudo(page):
            # Página esquerda normal, direita rotacionada 180°
            nova.show_pdf_page(destino1, doc, page.number, clip=trim_original, rotate=0)
            nova.show_pdf_page(destino2, doc, page.number, clip=trim_original, rotate=180)

        nova.set_trimbox(destino1)

        if sangria_pt > 0 and sangria_aplicar and pagina_tem_conteudo(page):
            aplicar_sangria_espelhada_externa(page, nova, trim_original, destino1, sangria_pt,
                                              bordas=['top', 'bottom', 'left'])
            aplicar_sangria_espelhada_externa(page, nova, trim_original, destino2, sangria_pt,
                                              bordas=['top', 'bottom', 'right'])

            bleed_total = fitz.Rect(
                destino1.x0 - sangria_pt,
                destino1.y0 - sangria_pt,
                destino2.x1 + sangria_pt,
                destino1.y1 + sangria_pt
            )
            bleed_total = ajustar_para_media_box(bleed_total, output_width, output_height)
            if bleed_total.width > 0 and bleed_total.height > 0:
                nova.set_bleedbox(bleed_total)

        if add_marcas:
            if espaco_pt > 0:
                desenhar_marcas(nova, destino1, tam=5*MM, gap=2*MM, lado='esquerda')
                desenhar_marca_central_vertical(nova, destino1.x1, destino1.y0, destino1.y1, tam=5*MM, gap=2*MM)
                desenhar_marcas(nova, destino2, tam=5*MM, gap=2*MM, lado='direita')
                desenhar_marca_central_vertical(nova, destino2.x0, destino2.y0, destino2.y1, tam=5*MM, gap=2*MM)
            else:
                desenhar_marcas(nova, destino1, tam=5*MM, gap=2*MM, lado='esquerda')
                desenhar_marcas(nova, destino2, tam=5*MM, gap=2*MM, lado='direita')
                x_centro = destino1.x1
                desenhar_marca_central_vertical(nova, x_centro, destino1.y0, destino1.y1, tam=5*MM, gap=2*MM)

    out.save(output_path)
    doc.close()
    out.close()
    return True
def um_na_folha(input_path, output_path, output_width, output_height,
                sangria_mm=3, add_marcas=True,
                add_identificacao=True,
                texto_offset_mm=0.5,
                comprimir_entrada=False):

    # Compressão opcional
    tmp_input = None
    if comprimir_entrada:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp_input = tmp.name
        comprimir_pdf(input_path, tmp_input)
        doc = fitz.open(tmp_input)
    else:
        doc = fitz.open(input_path)

    if len(doc) == 0:
        print("Erro: O documento PDF está vazio.")
        doc.close()
        return False

    out = fitz.open()
    sangria_pt = sangria_mm * MM
    offset_pt = texto_offset_mm * MM
    total = len(doc)
    nome_arquivo = os.path.basename(input_path)

    ref_page = doc[0]
    trim_ref = obter_area_corte_segura(ref_page, 210*MM, 297*MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    # ---------- Identificação local (só rot=0) ----------
    def _identificar(nova_page, texto, destino):
        if not texto:
            return
        altura_texto = 4 * MM
        margem_min = 0.5 * MM

        y1 = destino.y0 - offset_pt
        y0 = y1 - altura_texto
        if y0 < margem_min:
            y0 = margem_min
            y1 = y0 + altura_texto

        rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
        inserir_identificacao_miolo(nova_page, rect, texto)
    # ---------------------------------------------------

    for page in doc:
        trim_original = obter_area_corte_segura(page, w_ref, h_ref)
        w, h = trim_original.width, trim_original.height

        nova = out.new_page(width=output_width, height=output_height)

        x = (output_width - w) / 2
        if sangria_pt > 0:
            y, cabe = calcular_y_com_sangria(output_height, h, sangria_pt)
            sangria_aplicar = cabe
        else:
            y = (output_height - h) / 2
            sangria_aplicar = False

        destino = fitz.Rect(x, y, x + w, y + h)
        destino = ajustar_para_media_box(destino, output_width, output_height)

        tem_conteudo = pagina_tem_conteudo(page)

        if tem_conteudo:
            nova.show_pdf_page(destino, doc, page.number, clip=trim_original)

        nova.set_trimbox(destino)

        if sangria_pt > 0 and sangria_aplicar and tem_conteudo:
            bleed = fitz.Rect(
                destino.x0 - sangria_pt,
                destino.y0 - sangria_pt,
                destino.x1 + sangria_pt,
                destino.y1 + sangria_pt
            )
            bleed = ajustar_para_media_box(bleed, output_width, output_height)
            if bleed.width > 0 and bleed.height > 0:
                nova.set_bleedbox(bleed)
            aplicar_sangria_espelhada_externa(page, nova, trim_original, destino,
                                              sangria_pt,
                                              bordas=['top', 'bottom', 'left', 'right'])

        if add_marcas:
            desenhar_marcas(nova, destino, tam=5*MM, gap=2*MM)

        if add_identificacao and tem_conteudo:
            texto = f"{page.number + 1}/{total} {nome_arquivo}"
            _identificar(nova, texto, destino)
            
            


    out.save(output_path)
    doc.close()
    out.close()

    if comprimir_entrada and tmp_input:
        try:
            os.unlink(tmp_input)
        except Exception:
            pass

    return True
def um_na_folha_atexco(input_path, output_path, output_width, output_height,
                       sangria_mm=3, add_marcas=True,
                       add_identificacao=True,
                       texto_offset_mm=0.5,
                       comprimir_entrada=False):

    # ===== PASSO 1: forçar montagem em PÉ (portrait) =====
    if output_width > output_height:
        output_width, output_height = output_height, output_width
    # =====================================================

    # Compressão opcional
    tmp_input = None
    if comprimir_entrada:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp_input = tmp.name
        comprimir_pdf(input_path, tmp_input)
        doc = fitz.open(tmp_input)
    else:
        doc = fitz.open(input_path)

    if len(doc) == 0:
        print("Erro: O documento PDF está vazio.")
        doc.close()
        return False

    out = fitz.open()
    sangria_pt = sangria_mm * MM
    offset_pt = texto_offset_mm * MM
    total = len(doc)
    nome_arquivo = os.path.basename(input_path)

    ref_page = doc[0]
    trim_ref = obter_area_corte_segura(ref_page, 210*MM, 297*MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    def _identificar(nova_page, texto, destino):
        if not texto:
            return
        altura_texto = 4 * MM
        margem_min = 0.5 * MM

        y1 = destino.y0 - offset_pt
        y0 = y1 - altura_texto
        if y0 < margem_min:
            y0 = margem_min
            y1 = y0 + altura_texto

        rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
        inserir_identificacao_miolo(nova_page, rect, texto)

    for page in doc:
        trim_original = obter_area_corte_segura(page, w_ref, h_ref)
        w, h = trim_original.width, trim_original.height

        nova = out.new_page(width=output_width, height=output_height)

        x = (output_width - w) / 2
        if sangria_pt > 0:
            y, cabe = calcular_y_com_sangria(output_height, h, sangria_pt)
            sangria_aplicar = cabe
        else:
            y = (output_height - h) / 2
            sangria_aplicar = False

        destino = fitz.Rect(x, y, x + w, y + h)
        destino = ajustar_para_media_box(destino, output_width, output_height)

        tem_conteudo = pagina_tem_conteudo(page)

        if tem_conteudo:
            nova.show_pdf_page(destino, doc, page.number, clip=trim_original)

        nova.set_trimbox(destino)

        if sangria_pt > 0 and sangria_aplicar and tem_conteudo:
            bleed = fitz.Rect(
                destino.x0 - sangria_pt,
                destino.y0 - sangria_pt,
                destino.x1 + sangria_pt,
                destino.y1 + sangria_pt
            )
            bleed = ajustar_para_media_box(bleed, output_width, output_height)
            if bleed.width > 0 and bleed.height > 0:
                nova.set_bleedbox(bleed)
            aplicar_sangria_espelhada_externa(page, nova, trim_original, destino,
                                              sangria_pt,
                                              bordas=['top', 'bottom', 'left', 'right'])

        if add_marcas:
            desenhar_marcas(nova, destino, tam=5*MM, gap=2*MM)

        if add_identificacao and tem_conteudo:
            texto = f"{page.number + 1}/{total} {nome_arquivo}"
            _identificar(nova, texto, destino)

    # ===== PASSO 2 + 3: frentes 90°, versos 270° =====
    for i, p in enumerate(out):
        if i % 2 == 0:      # páginas 1, 3, 5... → 90°
            p.set_rotation(90)
        else:               # páginas 2, 4, 6... → 270° (180° a mais)
            p.set_rotation(270)
    # ==================================================

    out.save(output_path)
    doc.close()
    out.close()

    if comprimir_entrada and tmp_input:
        try:
            os.unlink(tmp_input)
        except Exception:
            pass

    return True
def dois_na_folha(input_path, output_path, output_width, output_height,
                  espacamento_mm=0, sangria_mm=3, add_marcas=True,
                  add_identificacao=True, texto_offset_mm=0.5):
    doc = fitz.open(input_path)
    out = fitz.open()
    sangria_pt = sangria_mm * MM
    espaco_pt = espacamento_mm * MM
    offset_pt = texto_offset_mm * MM
    total = len(doc)
    nome_arquivo = os.path.basename(input_path)

    ref_page = doc[0]
    trim_ref = obter_area_corte_segura(ref_page, 210*MM, 297*MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    # ---------- Identificação local ----------
    def _identificar(nova_page, texto, destino):
        if not texto:
            return
        altura_texto = 4 * MM
        margem_min = 0.5 * MM

        y1 = destino.y0 - offset_pt
        y0 = y1 - altura_texto
        if y0 < margem_min:
            y0 = margem_min
            y1 = y0 + altura_texto

        rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
        inserir_identificacao_miolo(nova_page, rect, texto)
    # ------------------------------------------

    for page in doc:
        trim_original = obter_area_corte_segura(page, w_ref, h_ref)
        w, h = trim_original.width, trim_original.height

        nova = out.new_page(width=output_width, height=output_height)

        largura_total = 2 * w + espaco_pt + 2 * sangria_pt
        x_inicio = (output_width - largura_total) / 2

        if sangria_pt > 0:
            y, cabe = calcular_y_com_sangria(output_height, h, sangria_pt)
            sangria_aplicar = cabe
        else:
            y = (output_height - h) / 2
            sangria_aplicar = False

        x1 = x_inicio + sangria_pt
        destino1 = fitz.Rect(x1, y, x1 + w, y + h)
        destino1 = ajustar_para_media_box(destino1, output_width, output_height)

        x2 = x1 + w + espaco_pt
        destino2 = fitz.Rect(x2, y, x2 + w, y + h)
        destino2 = ajustar_para_media_box(destino2, output_width, output_height)

        tem_conteudo = pagina_tem_conteudo(page)

        if tem_conteudo:
            nova.show_pdf_page(destino1, doc, page.number, clip=trim_original)
            nova.show_pdf_page(destino2, doc, page.number, clip=trim_original)

        nova.set_trimbox(destino1)

        if sangria_pt > 0 and sangria_aplicar and tem_conteudo:
            aplicar_sangria_espelhada_externa(page, nova, trim_original, destino1, sangria_pt,
                                              bordas=['top', 'bottom', 'left'])
            aplicar_sangria_espelhada_externa(page, nova, trim_original, destino2, sangria_pt,
                                              bordas=['top', 'bottom', 'right'])

            bleed_total = fitz.Rect(
                destino1.x0 - sangria_pt,
                destino1.y0 - sangria_pt,
                destino2.x1 + sangria_pt,
                destino1.y1 + sangria_pt
            )
            bleed_total = ajustar_para_media_box(bleed_total, output_width, output_height)
            if bleed_total.width > 0 and bleed_total.height > 0:
                nova.set_bleedbox(bleed_total)

        if add_marcas:
            if espaco_pt > 0:
                desenhar_marcas(nova, destino1, tam=5*MM, gap=2*MM, lado='esquerda')
                desenhar_marca_central_vertical(nova, destino1.x1, destino1.y0, destino1.y1, tam=5*MM, gap=2*MM)
                desenhar_marcas(nova, destino2, tam=5*MM, gap=2*MM, lado='direita')
                desenhar_marca_central_vertical(nova, destino2.x0, destino2.y0, destino2.y1, tam=5*MM, gap=2*MM)
            else:
                desenhar_marcas(nova, destino1, tam=5*MM, gap=2*MM, lado='esquerda')
                desenhar_marcas(nova, destino2, tam=5*MM, gap=2*MM, lado='direita')
                x_centro = destino1.x1
                desenhar_marca_central_vertical(nova, x_centro, destino1.y0, destino1.y1, tam=5*MM, gap=2*MM)

        if add_identificacao and tem_conteudo:
            texto = f"{page.number + 1}/{total} {nome_arquivo}"
            _identificar(nova, texto, destino1)
            _identificar(nova, texto, destino2)

    out.save(output_path)
    doc.close()
    out.close()
    return True
# Caminho do Ghostscript
GS_PATH = DPRINT_GHOSTSCRIPT or r"C:\Ghostscript\gswin64c.exe"
def comprimir_pdf(entrada, saida):
    """Comprime um PDF usando Ghostscript."""
    if not os.path.exists(GS_PATH):
        raise FileNotFoundError(f"Ghostscript não encontrado em: {GS_PATH}")
    comando = [
        GS_PATH,
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        "-dPDFSETTINGS=/ebook",
        "-dDownsampleColorImages=true",
        "-dDownsampleGrayImages=true",
        "-dDownsampleMonoImages=true",
        "-dColorImageResolution=150",
        "-dGrayImageResolution=150",
        "-dMonoImageResolution=150",
        "-dNOPAUSE",
        "-dQUIET",
        "-dBATCH",
        f"-sOutputFile={saida}",
        entrada
    ]
    try:
        subprocess.run(comando, check=True)
    except subprocess.CalledProcessError as e:
        print(f"Erro ao comprimir: {e}")
        # Fallback: copia o original
        import shutil
        shutil.copy(entrada, saida)
def Corta_empilha(input_path, output_path, output_width, output_height,
                  sangria_mm=3, add_marcas=True,
                  add_identificacao=True,
                  texto_offset_normal_mm=0.5,
                  texto_offset_180_mm=0.5,
                  comprimir_entrada=True):
    """
    Montagem corta-empilha com caderno único.
    Se comprimir_entrada=True, o PDF original é comprimido antes da imposição.
    """

    # Se solicitado, comprime o PDF de entrada num arquivo temporário
    tmp_input = None
    if comprimir_entrada:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp_input = tmp.name
        comprimir_pdf(input_path, tmp_input)
        doc = fitz.open(tmp_input)
    else:
        doc = fitz.open(input_path)

    nome_arquivo = os.path.basename(input_path)

    # ---------- AJUSTE PARA MÚLTIPLO DE 4 ----------
    total_original = len(doc)
    try:
        ref = doc.load_page(0) or doc[0]
        w_ref, h_ref = ref.rect.width, ref.rect.height
    except:
        w_ref, h_ref = 210 * MM, 297 * MM

    if total_original % 2 != 0:
        doc.new_page(width=w_ref, height=h_ref)
    while len(doc) % 4 != 0:
        doc.new_page(width=w_ref, height=h_ref)

    total = len(doc)
    metade = total // 2
    num_folhas = total // 4
    # ------------------------------------------------

    out = fitz.open()
    sangria_pt = sangria_mm * MM
    offset_normal_pt = texto_offset_normal_mm * MM
    offset_180_pt = texto_offset_180_mm * MM

    ref_page = doc[0]
    trim_ref = obter_area_corte_segura(ref_page, 210 * MM, 297 * MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    # ---------- IDENTIFICAÇÃO LOCAL ----------
    def _identificar(nova_page, texto, destino, rot):
        if not texto:
            return
        altura_texto = 4 * MM
        margem_min = 0.5 * MM

        if rot == 180:
            y0 = destino.y1 + offset_180_pt
            y1 = y0 + altura_texto
            if y1 > nova_page.rect.height - margem_min:
                y1 = nova_page.rect.height - margem_min
                y0 = y1 - altura_texto
            rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
            inserir_identificacao_miolo(nova_page, rect, texto, rotacao=180)
        else:
            y1 = destino.y0 - offset_normal_pt
            y0 = y1 - altura_texto
            if y0 < margem_min:
                y0 = margem_min
                y1 = y0 + altura_texto
            rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
            inserir_identificacao_miolo(nova_page, rect, texto)
    # ----------------------------------------

    # ---------- FUNÇÃO AUXILIAR (uma face da folha) ----------
    def _criar_pagina(idx_esq, idx_dir, rot_esq, rot_dir, esq_superior):
        page_esq = doc[idx_esq] if idx_esq is not None else None
        page_dir = doc[idx_dir] if idx_dir is not None else None

        # Dimensões
        if page_esq:
            trim_esq = obter_area_corte_segura(page_esq, w_ref, h_ref)
            w_esq, h_esq = trim_esq.width, trim_esq.height
        else:
            trim_esq = None
            w_esq, h_esq = w_ref, h_ref
        if page_dir:
            trim_dir = obter_area_corte_segura(page_dir, w_ref, h_ref)
            w_dir, h_dir = trim_dir.width, trim_dir.height
        else:
            trim_dir = None
            w_dir, h_dir = w_ref, h_ref

        # Quem fica em cima?
        if esq_superior:
            h_sup, h_inf = h_esq, h_dir
        else:
            h_sup, h_inf = h_dir, h_esq

        nova = out.new_page(width=output_width, height=output_height)

        # Posições Y (com sangria)
        if sangria_pt > 0:
            y_sup, cabe_sup = calcular_y_com_sangria(output_height, h_sup, sangria_pt)
            y_inf, cabe_inf = calcular_y_com_sangria(output_height, h_inf, sangria_pt)
            sangria_aplicar_sup = cabe_sup
            sangria_aplicar_inf = cabe_inf
        else:
            y_sup = (output_height - h_sup) / 2
            y_inf = (output_height - h_inf) / 2
            sangria_aplicar_sup = sangria_aplicar_inf = False

        if esq_superior:
            y_esq, y_dir = y_sup, y_inf
            sangria_aplicar_esq = sangria_aplicar_sup and (page_esq is not None)
            sangria_aplicar_dir = sangria_aplicar_inf and (page_dir is not None)
        else:
            y_esq, y_dir = y_inf, y_sup
            sangria_aplicar_esq = sangria_aplicar_inf and (page_esq is not None)
            sangria_aplicar_dir = sangria_aplicar_sup and (page_dir is not None)

        # Posições X
        largura_total = w_esq + w_dir + 2 * sangria_pt
        x_inicio = (output_width - largura_total) / 2
        x1 = x_inicio + sangria_pt
        destino1 = fitz.Rect(x1, y_esq, x1 + w_esq, y_esq + h_esq)
        destino1 = ajustar_para_media_box(destino1, output_width, output_height)
        x2 = x1 + w_esq
        destino2 = fitz.Rect(x2, y_dir, x2 + w_dir, y_dir + h_dir)
        destino2 = ajustar_para_media_box(destino2, output_width, output_height)

        tem_esq = page_esq is not None and pagina_tem_conteudo(page_esq)
        tem_dir = page_dir is not None and pagina_tem_conteudo(page_dir)

        # Inserir páginas com rotação
        if tem_esq:
            nova.show_pdf_page(destino1, doc, idx_esq, clip=trim_esq, rotate=rot_esq)
        if tem_dir:
            nova.show_pdf_page(destino2, doc, idx_dir, clip=trim_dir, rotate=rot_dir)

        # Trimbox
        trim_union = fitz.Rect(destino1.x0, min(destino1.y0, destino2.y0),
                               destino2.x1, max(destino1.y1, destino2.y1))
        trim_union = ajustar_para_media_box(trim_union, output_width, output_height)
        nova.set_trimbox(trim_union)

        # Sangria
        if sangria_pt > 0:
            if tem_esq and sangria_aplicar_esq:
                aplicar_sangria_espelhada_externa(page_esq, nova, trim_esq, destino1,
                                                  sangria_pt,
                                                  bordas=['top', 'bottom', 'left'],
                                                  rotate=rot_esq)
            if tem_dir and sangria_aplicar_dir:
                aplicar_sangria_espelhada_externa(page_dir, nova, trim_dir, destino2,
                                                  sangria_pt,
                                                  bordas=['top', 'bottom', 'right'],
                                                  rotate=rot_dir)

            bleed_total = fitz.Rect(
                destino1.x0 - sangria_pt,
                min(destino1.y0, destino2.y0) - sangria_pt,
                destino2.x1 + sangria_pt,
                max(destino1.y1, destino2.y1) + sangria_pt
            )
            media_box = fitz.Rect(0, 0, output_width, output_height)
            bleed_total = bleed_total.intersect(media_box)

            if not bleed_total.is_empty and bleed_total.get_area() > 0:
                nova.set_bleedbox(bleed_total)

        # Marcas
        if add_marcas:
            desenhar_marcas(nova, destino1, tam=5 * MM, gap=2 * MM, lado='esquerda')
            desenhar_marcas(nova, destino2, tam=5 * MM, gap=2 * MM, lado='direita')
            x_centro = destino1.x1
            desenhar_marca_central_vertical(nova, x_centro,
                                            destino1.y0, destino1.y1,
                                            tam=5 * MM, gap=2 * MM)

        # Identificação (só onde há conteúdo)
        if add_identificacao:
            if tem_esq:
                _identificar(nova, f"{idx_esq + 1}/{total} {nome_arquivo}",
                             destino1, rot_esq)
            if tem_dir:
                _identificar(nova, f"{idx_dir + 1}/{total} {nome_arquivo}",
                             destino2, rot_dir)
    # ------------------------------------------------------------

    # MONTAGEM DAS FOLHAS
    for i_folha in range(num_folhas):
        p_esq_frente = metade + 2 * i_folha + 1
        p_dir_frente = 2 * i_folha + 1
        p_esq_verso  = 2 * i_folha + 2
        p_dir_verso  = metade + 2 * i_folha + 2

        # FRENTE
        _criar_pagina(p_esq_frente - 1, p_dir_frente - 1,
                      rot_esq=180, rot_dir=0, esq_superior=True)
        # VERSO
        _criar_pagina(p_esq_verso - 1, p_dir_verso - 1,
                      rot_esq=0, rot_dir=180, esq_superior=False)

    out.save(output_path)
    doc.close()
    out.close()

    # Remove o temporário da compressão, se criado
    if comprimir_entrada and tmp_input:
        try:
            os.unlink(tmp_input)
        except:
            pass
        print("PDF comprimido usado como entrada e depois removido.")

    print("Montagem concluída.")
    return True
def grampo(input_path, output_path, output_width, output_height,
           sangria_mm=3, add_marcas=True,
           add_identificacao=True,
           texto_offset_mm=0.5,
           comprimir_entrada=False):

    # Compressão opcional
    tmp_input = None
    if comprimir_entrada:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp_input = tmp.name
        comprimir_pdf(input_path, tmp_input)
        doc = fitz.open(tmp_input)
    else:
        doc = fitz.open(input_path)

    if len(doc) == 0:
        print("Erro: O documento PDF está vazio.")
        doc.close()
        return False

    out = fitz.open()
    sangria_pt = sangria_mm * MM
    offset_pt = texto_offset_mm * MM
    total = len(doc)
    num_folhas = (total + 1) // 2
    nome_arquivo = os.path.basename(input_path)

    ref_page = doc[0]
    trim_ref = obter_area_corte_segura(ref_page, 210*MM, 297*MM)
    w_ref, h_ref = trim_ref.width, trim_ref.height

    # ---------- Identificação local (só rot=0, acima do trim) ----------
    def _identificar(nova_page, texto, destino):
        if not texto:
            return
        altura_texto = 4 * MM
        margem_min = 0.5 * MM

        y1 = destino.y0 - offset_pt
        y0 = y1 - altura_texto
        if y0 < margem_min:
            y0 = margem_min
            y1 = y0 + altura_texto

        rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
        inserir_identificacao_miolo(nova_page, rect, texto)
    # -------------------------------------------------------------------

    for i in range(num_folhas):
        if i % 2 == 0:
            idx_esq_base1 = total - i
            idx_dir_base1 = i + 1
        else:
            idx_esq_base1 = i + 1
            idx_dir_base1 = total - i

        idx_esq = idx_esq_base1 - 1 if 1 <= idx_esq_base1 <= total else None
        idx_dir = idx_dir_base1 - 1 if 1 <= idx_dir_base1 <= total else None

        page_esq = doc[idx_esq] if idx_esq is not None else None
        page_dir = doc[idx_dir] if idx_dir is not None else None

        if page_esq:
            trim_esq = obter_area_corte_segura(page_esq, w_ref, h_ref)
            w_esq, h_esq = trim_esq.width, trim_esq.height
        else:
            trim_esq = None
            w_esq, h_esq = w_ref, h_ref

        if page_dir:
            trim_dir = obter_area_corte_segura(page_dir, w_ref, h_ref)
            w_dir, h_dir = trim_dir.width, trim_dir.height
        else:
            trim_dir = None
            w_dir, h_dir = w_ref, h_ref

        nova = out.new_page(width=output_width, height=output_height)

        if sangria_pt > 0:
            y_esq, cabe_esq = calcular_y_com_sangria(output_height, h_esq, sangria_pt)
            y_dir, cabe_dir = calcular_y_com_sangria(output_height, h_dir, sangria_pt)
            sangria_aplicar_esq = cabe_esq and (page_esq is not None)
            sangria_aplicar_dir = cabe_dir and (page_dir is not None)
        else:
            y_esq = (output_height - h_esq) / 2
            y_dir = (output_height - h_dir) / 2
            sangria_aplicar_esq = sangria_aplicar_dir = False

        largura_total = w_esq + w_dir + 2 * sangria_pt
        x_inicio = (output_width - largura_total) / 2

        x1 = x_inicio + sangria_pt
        destino1 = fitz.Rect(x1, y_esq, x1 + w_esq, y_esq + h_esq)
        destino1 = ajustar_para_media_box(destino1, output_width, output_height)

        x2 = x1 + w_esq
        destino2 = fitz.Rect(x2, y_dir, x2 + w_dir, y_dir + h_dir)
        destino2 = ajustar_para_media_box(destino2, output_width, output_height)

        tem_esq = page_esq is not None and pagina_tem_conteudo(page_esq)
        tem_dir = page_dir is not None and pagina_tem_conteudo(page_dir)

        if tem_esq:
            nova.show_pdf_page(destino1, doc, idx_esq, clip=trim_esq)
        if tem_dir:
            nova.show_pdf_page(destino2, doc, idx_dir, clip=trim_dir)

        nova.set_trimbox(destino1)

        if sangria_pt > 0:
            if tem_esq and sangria_aplicar_esq:
                aplicar_sangria_espelhada_externa(page_esq, nova, trim_esq, destino1,
                                                  sangria_pt,
                                                  bordas=['top', 'bottom', 'left'])
            if tem_dir and sangria_aplicar_dir:
                aplicar_sangria_espelhada_externa(page_dir, nova, trim_dir, destino2,
                                                  sangria_pt,
                                                  bordas=['top', 'bottom', 'right'])

            bleed_total = fitz.Rect(
                destino1.x0 - sangria_pt,
                min(destino1.y0, destino2.y0) - sangria_pt,
                destino2.x1 + sangria_pt,
                max(destino1.y1, destino2.y1) + sangria_pt
            )
            bleed_total = ajustar_para_media_box(bleed_total, output_width, output_height)
            if bleed_total.width > 0 and bleed_total.height > 0:
                nova.set_bleedbox(bleed_total)

        if add_marcas:
            desenhar_marcas(nova, destino1, tam=5*MM, gap=2*MM, lado='esquerda')
            desenhar_marcas(nova, destino2, tam=5*MM, gap=2*MM, lado='direita')
            x_centro = destino1.x1
            desenhar_marca_central_vertical(nova, x_centro,
                                            destino1.y0, destino1.y1,
                                            tam=5*MM, gap=2*MM)

        # Identificação — só onde há conteúdo
        if add_identificacao:
            if tem_esq:
                _identificar(nova, f"{idx_esq + 1}/{total} {nome_arquivo}", destino1)
            if tem_dir:
                _identificar(nova, f"{idx_dir + 1}/{total} {nome_arquivo}", destino2)

    out.save(output_path)
    doc.close()
    out.close()

    if comprimir_entrada and tmp_input:
        try:
            os.unlink(tmp_input)
        except Exception:
            pass

    return True
@gprint_pdf_local
def gprint_mesclar_capas(itens, destino):
    """Repete cada documento inteiro para preservar a sequência frente/verso."""
    with fitz.open() as agrupado:
        for arquivo, quantidade in itens:
            with fitz.open(arquivo) as capa:
                for copia in range(quantidade):
                    agrupado.insert_pdf(capa, final=copia == quantidade - 1)
        agrupado.save(destino)


def gprint_reservar_destino_capa(pasta_destino, identific, fila, quantidade):
    """Reserva um nome para o PDF final sem sobrescrever arquivos existentes.

    Usa IDENTIFIC_CAPAS_QUANTIDADE_FILA.pdf e acrescenta _1, _2... em caso de colisão.
    A reserva O_EXCL evita que duas estacoes escolham o mesmo destino.
    """
    nome_base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(identific)).strip(' .') or 'sem_nome'
    nome_fila = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', fila).strip(' .')

    # Guarda margem para extensao e sufixo, considerando caminhos do Windows.
    limite = min(190, max(32, 240 - len(os.path.abspath(pasta_destino))))
    sufixo_capas = f'_CAPAS_{quantidade}'
    limite_fila = max(0, limite - len(sufixo_capas) - 8)
    sufixo_fila = f'_{nome_fila[:limite_fila]}' if nome_fila and limite_fila else ''
    total_lote = re.search(
        r'(?<![A-Za-z0-9])TOTAL[ _-]+[0-9]+(?![A-Za-z0-9])',
        nome_base, re.IGNORECASE)

    for numero in range(0, 10001):
        sufixo = sufixo_capas + sufixo_fila
        if numero:
            sufixo += f'_{numero}'
        espaco = limite - len(sufixo)
        identificacao = nome_base[:espaco]
        if total_lote and total_lote.end() > espaco and len(total_lote[0]) <= espaco:
            prefixo = nome_base[:min(total_lote.start(), espaco - len(total_lote[0]) - 1)].rstrip('_ .-')
            identificacao = f'{prefixo}_{total_lote[0]}' if prefixo else total_lote[0]
        nome = f"{identificacao}{sufixo}.pdf"
        caminho = os.path.join(pasta_destino, nome)
        try:
            descritor = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        except FileExistsError:
            continue
        else:
            os.close(descritor)
            return caminho
    raise RuntimeError('Nao foi possivel reservar um nome livre para a capa mesclada')


def gprint_aplicar_icone(root):
    pasta_recursos = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    caminhos = (
        os.path.join(pasta_recursos, 'DPrint.ico'),
        r"Q:\___LISTA DE PRIORIDADES\GUILHERME\DPrint.ico",
    )
    for caminho in caminhos:
        try:
            if os.path.isfile(caminho):
                root.iconbitmap(default=caminho)
                return
        except (OSError, tk.TclError) as erro:
            logging.warning("Falha ao carregar o ícone do DPrint: %s", erro)
    logging.warning("DPrint.ico indisponível para a janela do DPrint.")


class Application:
    def __init__(self, root, conta, acessos, horario, estilo, nomes_usuarios=None):
        self.root = root
        self.conta = conta
        self.nomes_usuarios = dict(nomes_usuarios or {})
        self.acessos = acessos
        self.inicio_sessao = datetime.now()
        self.atualizar_horario_saida(horario)
        self.mensagem_sessao = tk.StringVar()
        self.saida_pendente = None
        self.versao_pendente = None
        self._consulta_sessao = False
        self._respostas_sessao = queue.SimpleQueue()
        self.proxima_consulta_sessao = time.monotonic()
        self.proxima_tentativa_saida = 0
        self.arquivos_selecionados = []
        self.imprimir_automaticamente = tk.BooleanVar(value=True)
        self.tema_atual = tk.StringVar(value=CONFIG.get('tema', 'darkly'))
        self.style = estilo
        self.repositorio_equipamentos = DPrintEquipamentosRepository()
        self.equipamentos_cache = []
        self._consulta_equipamentos = False
        self._consulta_equipamentos_em = time.monotonic()
        self._recarregar_equipamentos = False
        self._resultado_equipamentos = queue.SimpleQueue()
        self.logo_path = r"Q:\___LISTA DE PRIORIDADES\GUILHERME\DPrint.png"
        
        # Controle de progresso
        self.processamento_em_andamento = False
        self.cancelamento_capa = threading.Event()
        self.tempo_inicio = 0
        self._progresso_capa = None
        self._progresso_capa_exibido = None
        self.log_queue = queue.Queue()
        
        # Caminhos do banco SQLite (mesmo usado pelo Miolo)
        self.log_db_path = DPRINT_BANCO_HISTORICO
        self.log_db_local_path = os.path.join(os.path.expanduser("~"), "Desktop", "impressoes_fallback.db")

        self.setup_ui()
        self.root.after(600, self.iniciar_cadastro_equipamentos)
        self.setup_drag_and_drop()
        self.atualizar_log_queue()
        self.root.protocol('WM_DELETE_WINDOW', lambda: self.solicitar_saida('fechar'))
        self.root.after(1000, self._monitorar_sessao)
        self._thread_historico = None
        self.root.after(45_000, self._sincronizar_historico_periodicamente)

        # Alertar ao abrir, sem travar a interface quando a rede estiver lenta.
        self.root.after(900, lambda: threading.Thread(
            target=gprint_verificar_banco_no_inicio,
            args=(self.log_db_path, self.root), daemon=True
        ).start())

    def _sincronizar_historico_periodicamente(self):
        def sincronizar():
            try:
                if gprint_contar_pendentes():
                    gprint_sincronizar_pendentes(self.log_db_path, root=self.root)
            except (OSError, sqlite3.Error):
                logging.exception('Não foi possível consultar a fila local de histórico.')

        if self._thread_historico is None or not self._thread_historico.is_alive():
            self._thread_historico = threading.Thread(target=sincronizar, daemon=True)
            self._thread_historico.start()
        self.root.after(45_000, self._sincronizar_historico_periodicamente)

    def atualizar_horario_saida(self, horario):
        self.limite_sessao = gprint_proxima_saida(self.inicio_sessao, horario)
        if hasattr(self, 'aba_perfil'):
            self.aba_perfil.atualizar_sessao()

    def permitir_trabalho(self):
        if self.limite_sessao is not None and datetime.now() >= self.limite_sessao:
            self.solicitar_saida('login', 'Horário de saída atingido.')
        return self.saida_pendente is None

    def confirmar_saida(self):
        if self.saida_pendente:
            return
        mensagem = 'Deseja realmente sair da sua conta?'
        if self._trabalho_ativo():
            mensagem += '\n\nO DPrint vai aguardar a conclusão dos trabalhos em andamento.'
        if messagebox.askyesno('DPrint - Sair', mensagem, default=messagebox.NO, parent=self.root):
            self.solicitar_saida()

    def solicitar_saida(self, acao='login', motivo='Saída solicitada.'):
        if self.saida_pendente and acao == 'login':
            return
        self.saida_pendente = acao
        self.mensagem_sessao.set(f'{motivo} Aguardando a conclusão dos trabalhos.')
        self.aviso_saida.pack(side='bottom', fill='x', padx=10, pady=(0, 5), before=self.notebook)
        self.proxima_tentativa_saida = 0

    def _trabalho_ativo(self):
        return any((
            self.processamento_em_andamento,
            self.aba_miolo.processando, self.aba_miolo.finalizando, self.aba_miolo.limpando_pdfs,
            self.aba_hotfolder.sending,
            self.aba_refazer._refazer_em_execucao,
        ))

    def _verificar_sessao_e_versao(self):
        conta = self.conta
        self._consulta_sessao = True

        def consultar():
            horario = versao = None
            invalidada = False
            try:
                horario = self.acessos.verificar_sessao(conta)
            except PermissionError:
                invalidada = True
            except (OSError, sqlite3.Error):
                logging.warning('Não foi possível revisar a sessão no cadastro central.', exc_info=True)
            if getattr(sys, 'frozen', False):
                try:
                    versao = gprint_buscar_atualizacao(sys.executable)
                except OSError:
                    logging.warning('Não foi possível verificar versões publicadas.', exc_info=True)
            self._respostas_sessao.put((conta, horario, invalidada, versao))

        threading.Thread(target=consultar, daemon=True).start()

    def _monitorar_sessao(self):
        try:
            conta, horario, invalidada, versao = self._respostas_sessao.get_nowait()
        except queue.Empty:
            pass
        else:
            self._consulta_sessao = False
            if conta == self.conta:
                if invalidada:
                    self.solicitar_saida('login', 'Seu acesso foi alterado.')
                elif horario is not None:
                    self.atualizar_horario_saida(horario)
            if versao is not None and self.saida_pendente != 'fechar':
                self.versao_pendente = Path(versao)
                self.solicitar_saida(
                    'fechar',
                    'Nova versão disponível. O DPrint abrirá a atualização após concluir os trabalhos.'
                )
                # Deixa o aviso visível mesmo quando a estação já está ociosa.
                self.proxima_tentativa_saida = time.monotonic() + 5

        agora = time.monotonic()
        self.permitir_trabalho()
        if self.saida_pendente:
            if not self._trabalho_ativo() and agora >= self.proxima_tentativa_saida:
                if self._encerrar_sessao():
                    return
        elif agora >= self.proxima_consulta_sessao and not self._consulta_sessao:
            self.proxima_consulta_sessao = agora + DPRINT_INTERVALO_SESSAO
            self._verificar_sessao_e_versao()
        self.root.after(1000, self._monitorar_sessao)

    def _encerrar_sessao(self):
        caminho = None
        if self.saida_pendente == 'login':
            caminho = Path(sys.executable) if getattr(sys, 'frozen', False) else Path(__file__).absolute()
        elif self.saida_pendente == 'fechar' and self.versao_pendente is not None:
            pasta_instalacao = Path(sys.executable).resolve().parent
            lancador = pasta_instalacao / 'Abrir_DPrint.exe'
            caminho = lancador if lancador.is_file() else self.versao_pendente
            if not caminho.is_file():
                self.versao_pendente = gprint_buscar_atualizacao(sys.executable)
                caminho = lancador if lancador.is_file() else self.versao_pendente
            if caminho is None or not caminho.is_file():
                self.mensagem_sessao.set('A atualização não está acessível. Tentarei novamente em 30 segundos.')
                self.proxima_tentativa_saida = time.monotonic() + 30
                return False

        if caminho is not None:
            comando = [str(caminho)] if getattr(sys, 'frozen', False) else [sys.executable, str(caminho)]
            try:
                subprocess.Popen(comando, cwd=caminho.parent,
                                 env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1'))
            except OSError as erro:
                logging.warning('Não foi possível abrir novamente o DPrint: %s', erro)
                self.mensagem_sessao.set('Não foi possível abrir o DPrint. Nova tentativa em 30 segundos.')
                self.proxima_tentativa_saida = time.monotonic() + 30
                return False
        self.root.destroy()
        return True

    def alterar_minha_senha(self):
        if not self.permitir_trabalho():
            return
        atual = simpledialog.askstring('DPrint - Alterar senha', 'Senha atual', show='*', parent=self.root)
        if atual is None:
            return
        try:
            nova = gprint_solicitar_nova_senha(self.root, 'DPrint - Alterar senha', perfil=self.conta.perfil)
            if nova is None or not self.permitir_trabalho():
                return
            self.conta = self.acessos.alterar_senha(self.conta, atual, nova)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Alterar senha', str(erro), parent=self.root)
            return
        messagebox.showinfo('DPrint - Alterar senha', 'Senha alterada.', parent=self.root)

    def alterar_meu_nome(self):
        if not self.permitir_trabalho():
            return
        nome = simpledialog.askstring('DPrint - Alterar nome', 'Nome de exibição',
                                     initialvalue=self.conta.nome or self.conta.login, parent=self.root)
        if nome is None:
            return
        senha = simpledialog.askstring('DPrint - Alterar nome', 'Confirme sua senha atual',
                                      show='*', parent=self.root)
        if senha is None or not self.permitir_trabalho():
            return
        try:
            self.conta = self.acessos.alterar_nome(self.conta, senha, nome)
        except (ValueError, OSError, sqlite3.Error) as erro:
            messagebox.showerror('DPrint - Alterar nome', str(erro), parent=self.root)
            return
        self.menu_superior.entryconfigure(self.indice_perfil_menu, label=self.texto_perfil_menu())
        self.aba_perfil.atualizar_conta_propria()
        self.aba_refazer.operador_texto.set(self.conta.nome)
        self.nomes_usuarios[self.conta.login] = self.conta.nome
        self.aba_historico.atualizar_usuarios()
        messagebox.showinfo('DPrint - Alterar nome', 'Nome atualizado.', parent=self.root)

    # ==================== MÉTODOS DE LOG NO SQLITE ====================
    def _adquirir_trava(self, lock_file, timeout):
        inicio = time.time()
        while time.time() - inicio < timeout:
            try:
                with open(lock_file, 'x') as f:
                    f.write(str(os.getpid()))
                return True
            except FileExistsError:
                time.sleep(0.1)
        return False

    def _liberar_trava(self, lock_file):
        try:
            os.remove(lock_file)
        except:
            pass

    def registrar_log_sqlite(self, dados):
        return gprint_registrar_log_seguro(
            dados, self.log_db_path, self.log_db_local_path,
            self.root, self.adicionar_log
        )

    # ==================== INTERFACE GRÁFICA ====================
    def setup_ui(self):
        self.root.title(f"DPrint V{DPRINT_VERSAO}")
        self.root.geometry("900x700")
        self.root.minsize(800, 600)
        self.root.state('zoomed')
        self.center_window()
        
        self.criar_menu_superior()
        self.aviso_saida = ttk.Label(self.root, textvariable=self.mensagem_sessao,
                                     bootstyle=WARNING, wraplength=740)
        
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=BOTH, expand=True, padx=5, pady=5)
        
        # Aba Principal (Capa)
        self.aba_principal = ttk.Frame(self.notebook)
        self.notebook.add(self.aba_principal, text="Capa")
        self.criar_interface_principal(self.aba_principal)
        
        # Aba Miolo
        self.aba_miolo = MioloTab(self.notebook, self)
        self.notebook.add(self.aba_miolo, text="Miolo")

        # Aba Histórico
        self.aba_historico = HistoricoTab(self.notebook, self)
        self.notebook.add(self.aba_historico, text="Histórico")
        
        # Aba ENVIO
        self.aba_hotfolder = HotfolderTab(self.notebook, self)
        self.notebook.add(self.aba_hotfolder, text="Hotfolder")

        # Aba Refazer
        self.aba_refazer = RefazerTab(self.notebook, self)
        self.notebook.add(self.aba_refazer, text="Refazer")

        self.aba_preimpressao = None
        if self.conta.preimpressao:
            self.aba_preimpressao = ttk.Frame(self.notebook)
            self.notebook.add(self.aba_preimpressao, text="Pré-Impressão")

            def abrir_montador(evento):
                if evento.widget is self.aba_preimpressao:
                    self.aba_preimpressao.unbind('<Map>', vinculo_montador)
                    gprint_montagem_individual(self.aba_preimpressao, self)

            vinculo_montador = self.aba_preimpressao.bind('<Map>', abrir_montador, add='+')

        if self.conta.admin:
            self.notebook.add(DPrintMetricasTab(self.notebook, self), text="Métricas")
        self.aba_perfil = DPrintPerfilTab(self.notebook, self)
        self.notebook.add(self.aba_perfil, text="Perfil")
        self.aba_config = None
        if self.conta.admin:
            self.aba_config = ConfigTab(self.notebook, self)
            self.notebook.add(self.aba_config, text="Administração central")
        self.notebook.bind('<<NotebookTabChanged>>', self._ao_mudar_aba_configuracoes, add='+')
 
    def iniciar_cadastro_equipamentos(self):
        self.atualizar_listas_equipamentos(inicial=True)

    def _cadastro_carregado(self, equipamentos):
        """Cadastro inicial pede acesso restrito; uso normal nao pede senha."""
        self._aplicar_equipamentos(equipamentos)
        self.aba_refazer.atualizar_setores_refazer()
        if not equipamentos and self.conta.admin:
            self.notebook.select(self.aba_config)
            messagebox.showinfo('Configuracao inicial do DPrint',
                'Nenhum equipamento ativo foi encontrado.\n\n'
                'Cadastre as impressoras e suas filas na aba Administração central.\n'
                'O cadastro sera compartilhado pelas estacoes.', parent=self.root)
            self.aba_config.abrir()

    def _ao_mudar_aba_configuracoes(self, _event=None):
        aba_atual = self.notebook.select()
        if self.aba_config:
            if aba_atual == str(self.aba_config):
                self.aba_config.abrir()
            else:
                self.aba_config.bloquear_cadastro()
        if aba_atual == str(self.aba_refazer):
            self.aba_refazer.atualizar_destinos_refazer()
            self.aba_refazer.atualizar_setores_refazer()
            self.aba_refazer.carregar_clientes()
        if aba_atual in (str(self.aba_principal), str(self.aba_miolo), str(self.aba_hotfolder)):
            self.atualizar_listas_equipamentos(forcar=False)
            if aba_atual == str(self.aba_hotfolder):
                self.aba_hotfolder.on_machine_change(preservar=True)

    def atualizar_listas_equipamentos(self, *, forcar=True, inicial=False):
        if self._consulta_equipamentos:
            self._recarregar_equipamentos |= forcar and not inicial
            return
        if not forcar and time.monotonic() - self._consulta_equipamentos_em < 15:
            return
        self._consulta_equipamentos = True

        def consultar():
            equipamentos = None
            try:
                if inicial:
                    self.repositorio_equipamentos.preparar_banco()
                equipamentos = self.repositorio_equipamentos.listar_equipamentos()
            except Exception:
                logging.exception('Cadastro de equipamentos indisponível.')
            self._resultado_equipamentos.put((equipamentos, inicial))

        threading.Thread(target=consultar, daemon=True).start()
        self.root.after(100, self._verificar_equipamentos)

    def _verificar_equipamentos(self):
        try:
            equipamentos, inicial = self._resultado_equipamentos.get_nowait()
        except queue.Empty:
            self.root.after(100, self._verificar_equipamentos)
            return
        self._consulta_equipamentos = False
        self._consulta_equipamentos_em = time.monotonic()
        try:
            if equipamentos is None:
                if inicial:
                    messagebox.showwarning('DPrint - Equipamentos', 'Cadastro central indisponível.', parent=self.root)
            elif inicial:
                self._cadastro_carregado(equipamentos)
            elif equipamentos != self.equipamentos_cache or not hasattr(self, 'equipamentos_capa'):
                self._aplicar_equipamentos(equipamentos)
        finally:
            if self._recarregar_equipamentos:
                self._recarregar_equipamentos = False
                self.atualizar_listas_equipamentos()

    def _aplicar_equipamentos(self, todos):
        self.equipamentos_cache = todos
        capas = [x for x in todos if x['tipo'] in ('CAPA','AMBOS')]
        miolos = [x for x in todos if x['tipo'] in ('MIOLO','AMBOS')]
        self.equipamentos_capa = {gprint_nome_maquina(x):x for x in capas}
        anterior = self.equipamento_capa_var.get()
        nomes = list(self.equipamentos_capa)
        self.combo_equipamento_capa.configure(values=nomes)
        if anterior in nomes:
            self.equipamento_capa_var.set(anterior)
        elif len(nomes) == 1:
            self.equipamento_capa_var.set(nomes[0])
        else:
            self.equipamento_capa_var.set('')
        self.aba_miolo.atualizar_equipamentos(miolos)
        self.aba_hotfolder.atualizar_equipamentos(todos)
        if self.notebook.select() == str(self.aba_hotfolder) and self.aba_hotfolder.machine_var.get():
            self.aba_hotfolder.on_machine_change(preservar=True)
        if hasattr(self, 'aba_historico'):
            anterior_maquina = self.aba_historico.maquina_combo.get()
            maquinas_historico = ['Todas'] + [gprint_nome_maquina(x) for x in todos]
            self.aba_historico.maquina_combo.configure(values=maquinas_historico)
            self.aba_historico.maquina_combo.set(
                anterior_maquina if anterior_maquina in maquinas_historico else 'Todas')

    def criar_interface_principal(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        
        main_frame = ttk.Frame(parent, padding=10)
        main_frame.grid(row=0, column=0, sticky="nsew")
        
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(0, weight=0)
        main_frame.rowconfigure(1, weight=0)
        main_frame.rowconfigure(2, weight=3)
        main_frame.rowconfigure(3, weight=1)
        main_frame.rowconfigure(4, weight=0)
        main_frame.rowconfigure(5, weight=0)
        
        # ================= CONFIGURAÇÕES =================
        config_frame = ttk.LabelFrame(main_frame, text="⚙️ Configurações de Impressão", bootstyle=PRIMARY)
        config_frame.grid(row=0, column=0, sticky="ew", pady=5)
        self.equipamento_capa_var = tk.StringVar()
        self.equipamentos_capa = {}
        self.combo_equipamento_capa = gprint_criar_seletor_impressao(
            config_frame, self.equipamento_capa_var, self.imprimir_automaticamente)

        # ================= SELEÇÃO DE ARQUIVOS =================
        file_frame = ttk.LabelFrame(main_frame, text="📂 Arquivos TXT (Capa)", bootstyle=PRIMARY)
        file_frame.grid(row=1, column=0, sticky="ew", pady=5)
        file_frame.columnconfigure(1, weight=1)
        
        self.btn_select = ttk.Button(file_frame, text="Selecionar TXTs", command=self.selecionar_arquivos_manual, bootstyle=PRIMARY)
        self.btn_select.grid(row=0, column=0, padx=5, pady=5, sticky="w")
        
        self.file_label = ttk.Label(file_frame, text="Nenhum arquivo selecionado", anchor="w", padding=10, bootstyle="secondary")
        self.file_label.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
        
        # ================= LISTA DE ARQUIVOS =================
        lista_frame = ttk.LabelFrame(main_frame, text="📋 Arquivos Carregados", bootstyle=PRIMARY)
        lista_frame.grid(row=2, column=0, sticky="nsew", pady=5)
        lista_frame.columnconfigure(0, weight=1)
        lista_frame.rowconfigure(0, weight=1)
        
        self.tree_arquivos = ttk.Treeview(lista_frame, columns=('Arquivo',), show='headings', height=12)
        self.tree_arquivos.heading('Arquivo', text='Arquivos Selecionados')
        self.tree_arquivos.column('Arquivo', width=400)
        
        scrollbar = ttk.Scrollbar(lista_frame, command=self.tree_arquivos.yview)
        self.tree_arquivos.configure(yscrollcommand=scrollbar.set)
        self.tree_arquivos.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        
        # ================= LOG =================
        log_frame = ttk.LabelFrame(main_frame, text="📝 Log de Processamento", bootstyle=PRIMARY)
        log_frame.grid(row=3, column=0, sticky="nsew", pady=5)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        
        self.log_text = tk.Text(log_frame, wrap='word', state='disabled', font=('Consolas', 9),
                                bg='#1e1e1e', fg='#dcdcdc', insertbackground='white',
                                padx=10, pady=10, height=6)
        log_scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll.grid(row=0, column=1, sticky="ns")
        
        # ================= PROGRESSO =================
        progress_frame = ttk.LabelFrame(main_frame, text="⏳ Andamento", bootstyle=SUCCESS)
        progress_frame.grid(row=4, column=0, sticky="ew", pady=5)
        progress_frame.columnconfigure(0, weight=0)
        progress_frame.columnconfigure(1, weight=1)
        progress_frame.columnconfigure(2, weight=0)

        ttk.Label(progress_frame, text="Andamento:").grid(
            row=0, column=0, padx=5, pady=5, sticky='w')
        self.progress_bar = ttk.Progressbar(
            progress_frame, mode='determinate', bootstyle="success-striped")
        self.progress_bar.grid(row=0, column=1, sticky="ew", padx=5, pady=5)

        self.progress_percent_label = ttk.Label(
            progress_frame, text="0%", font=('Helvetica', 9, 'bold'))
        self.progress_percent_label.grid(row=0, column=2, padx=5, pady=5, sticky='e')
        self.indicadores_capa = DPrintIndicadoresAndamento(progress_frame, mostrar_ram=False)
        recursos = DPrintRecursosPC(progress_frame, tempfile.gettempdir())
        recursos.grid(row=1, column=0, columnspan=3, sticky='ew', padx=5, pady=4)
        
        # ================= STATUS E AÇÃO =================
        status_frame = ttk.Frame(main_frame)
        status_frame.grid(row=5, column=0, sticky="ew", pady=5)
        status_frame.columnconfigure(0, weight=1)
        
        self.status_label = ttk.Label(status_frame, text="✅ Pronto para processar", font=("Segoe UI", 10, "bold"), bootstyle="success")
        self.status_label.grid(row=0, column=0, sticky="w")
        
        self.btn_processar = ttk.Button(status_frame, text="▶ Processar e Enviar", command=self.iniciar_processamento, bootstyle="success", width=22)
        self.btn_processar.grid(row=0, column=1, sticky="e")
        self.btn_cancelar_capa = ttk.Button(
            status_frame, text="Cancelar", command=self.cancelar_capa,
            bootstyle="danger-outline", state=DISABLED)
        self.btn_cancelar_capa.grid(row=0, column=2, padx=(8, 0))

    # ==================== MÉTODOS DE LOG NA INTERFACE ====================
    def atualizar_log_queue(self):
        progresso = self._progresso_capa
        if progresso is not None and progresso != self._progresso_capa_exibido:
            self.atualizar_progresso_ui(*progresso)
            self._progresso_capa_exibido = progresso
        gprint_exibir_lote_log(self.log_queue, self.log_text)
        self.root.after(100, self.atualizar_log_queue)

    def adicionar_log(self, mensagem):
        self.log_queue.put(mensagem)
    
    # ==================== SELEÇÃO DE ARQUIVOS ====================
    def selecionar_arquivos_manual(self):
        files = filedialog.askopenfilenames(
            title="Selecione os arquivos TXT",
            filetypes=[("Arquivos de texto", "*.txt"), ("Todos os arquivos", "*.*")]
        )
        if files:
            self.processar_arquivos_selecionados(files)
    
    def processar_arquivos_selecionados(self, file_paths: List[str]):
        if self.processamento_em_andamento:
            return
        txt_files = list(dict.fromkeys(
            os.path.abspath(f) for f in file_paths if f.lower().endswith('.txt')))
        if not txt_files:
            messagebox.showwarning("Aviso", "Nenhum arquivo .txt válido foi selecionado!")
            return
        
        self.arquivos_selecionados = txt_files
        self.file_label.config(text=f"{len(txt_files)} arquivo(s) selecionado(s)")
        self.status_label.config(text=f"📁 {len(txt_files)} arquivo(s) carregado(s)")
        
        for item in self.tree_arquivos.get_children():
            self.tree_arquivos.delete(item)
        
        for arquivo in txt_files:
            self.tree_arquivos.insert('', tk.END, values=(os.path.basename(arquivo),))
    
    # ==================== PROCESSAMENTO ====================
    def iniciar_processamento(self):
        if self.processamento_em_andamento or not self.permitir_trabalho() or not verificar_data_limite():
            return
        if not self.arquivos_selecionados:
            messagebox.showwarning("Aviso", "Selecione pelo menos um arquivo para processar!")
            return
        equipamento = self.equipamentos_capa.get(self.equipamento_capa_var.get())
        if not equipamento:
            messagebox.showwarning('DPrint - Capa', 'Selecione um equipamento de Capa cadastrado em Configuracoes > Equipamentos.')
            return
        self.maquina_capa_execucao = gprint_nome_maquina(equipamento)
        self.ip_capa_execucao = equipamento['ip']
        # O cadastro de filas nao valida nem altera os envios de Capa.
        # A FILACOLOR do TXT continua sendo usada sem alteracao.
        self.log_text.configure(state='normal')
        self.log_text.delete(1.0, tk.END)
        self.log_text.configure(state='disabled')
        
        self.progress_bar['value'] = 0
        self.progress_percent_label.config(text="0%")
        self.status_label.config(text="⏳ Processando...", bootstyle="warning")
        self.btn_processar.config(state=DISABLED)
        self.btn_select.config(state=DISABLED)
        
        self.processamento_em_andamento = True
        self.indicadores_capa.iniciar()
        
        self.cancelamento_capa.clear()
        self.btn_cancelar_capa.config(state=NORMAL)
        arquivos = tuple(self.arquivos_selecionados)
        automatico = bool(self.imprimir_automaticamente.get())
        thread = threading.Thread(target=self.processar_arquivos, args=(arquivos, automatico), daemon=True)
        thread.start()
    
    def atualizar_timer_ui(self):
        """Compatibilidade: o cronometro e atualizado por indicadores_capa."""
        if self.processamento_em_andamento:
            self.indicadores_capa._atualizar_tempo()
    
    def atualizar_progresso_ui(self, percentual, texto):
        self.progress_bar['value'] = percentual
        self.progress_percent_label.config(text=f"{int(percentual)}%")
        self.adicionar_log(texto)
    
    def cancelar_capa(self):
        if self.processamento_em_andamento:
            self.cancelamento_capa.set()
            self.btn_cancelar_capa.config(state=DISABLED)
            self.status_label.config(text="Cancelando… aguardando a etapa em andamento")

    def finalizar_processamento(self, sucesso=True, cancelado=False):
        self._progresso_capa = None
        self._progresso_capa_exibido = None
        self.processamento_em_andamento = False
        self.indicadores_capa.finalizar()
        self.btn_processar.config(state=NORMAL)
        self.btn_select.config(state=NORMAL)
        self.btn_cancelar_capa.config(state=DISABLED)
        texto = "Processamento cancelado" if cancelado else "Concluído" if sucesso else "Concluído com falhas"
        self.status_label.config(text=texto, bootstyle="success" if sucesso and not cancelado else "warning")
        if sucesso and not cancelado:
            self.progress_bar['value'] = 100
            self.progress_percent_label.config(text="100%")

    def _log_lpr_capa(self, mensagem, nivel="INFO"):
        self.adicionar_log(mensagem)
        (logging.error if nivel == "ERRO" else logging.info)("Capa: %s", mensagem)

    def processar_arquivos(self, arquivos, automatico):
        sessao = f"CAPA_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"
        restantes = {}
        falhas_preparo = []
        falhas_txt = []
        falhas_envio = []
        montados = 0
        enviados = 0
        try:
            for txt in arquivos:
                try:
                    for linha in ler_arquivo_txt(txt, propagar_erro=True):
                        restantes[(txt, linha['LINHA'])] = linha
                except (OSError, UnicodeError) as erro:
                    falhas_txt.append(f"{txt}: {erro}")

            with tempfile.TemporaryDirectory(prefix="capa_", dir=PASTA_TRABALHO) as pasta:
                grupos = {}
                total = len(restantes)
                usuario = self.conta.login
                for indice, (chave, linha) in enumerate(restantes.copy().items(), 1):
                    if self.cancelamento_capa.is_set():
                        break
                    try:
                        origem = os.path.join(linha['CAMINHO'], linha['ARQUIVO'])
                        if not origem.lower().endswith('.pdf') or linha['QTD'] < 1:
                            raise ValueError("A linha precisa indicar um PDF e pelo menos uma capa.")
                        with _DPRINT_PDF_LOCAL, fitz.open(origem) as pdf:
                            frente_verso = pdf.page_count > 1
                        fila = linha['FILACOLOR']
                        formato = fila[:-3] if fila.upper().endswith('_FV') else fila
                        if frente_verso:
                            fila = f"{formato}_FV"
                        pasta_item = tempfile.mkdtemp(prefix="item_", dir=pasta)
                        entrada = os.path.join(pasta_item, f"{linha['NOMEFIC']}_temp.pdf")
                        shutil.copy2(origem, entrada)
                        marcado = adicionar_marca_dagua(
                            entrada, linha['LAMINAÇÃO'], linha['CODIGOACAB'], linha['IDENTIFIC'],
                            formato, propagar_erro=True)
                        if not marcado:
                            raise RuntimeError("A marca d’água não gerou um PDF.")
                        grupo = grupos.setdefault((chave[0], linha['IDENTIFIC'], fila), [])
                        grupo.append((chave, linha, marcado))
                        self.registrar_log_sqlite(self._dados_capa(
                            chave[0], linha['ARQUIVO'], fila, linha['QTD'], usuario,
                            'capa_marcacao', 'Montagem OK', montagem_ok=1,
                            identific=linha['IDENTIFIC']))
                    except Exception as erro:
                        falhas_preparo.append((restantes.pop(chave), str(erro)))
                        self.registrar_log_sqlite(self._dados_capa(
                            chave[0], linha['ARQUIVO'], linha['FILACOLOR'], linha['QTD'], usuario,
                            'capa_marcacao', 'Montagem Erro', erro=str(erro), identific=linha['IDENTIFIC']))
                    self._progresso_capa = (80 * indice / total, f"Preparando capas: {indice}/{total}")

                for indice, ((txt, identific, fila), itens) in enumerate(grupos.items(), 1):
                    if self.cancelamento_capa.is_set():
                        break
                    quantidade = sum(linha['QTD'] for _, linha, _ in itens)
                    try:
                        agrupado = os.path.join(pasta, f"mescla_{indice}.pdf")
                        gprint_mesclar_capas(((pdf, linha['QTD']) for _, linha, pdf in itens), agrupado)
                        destino = gprint_reservar_destino_capa(os.path.dirname(txt), identific, fila, quantidade)
                        try:
                            shutil.move(agrupado, destino)
                        except Exception:
                            with suppress(OSError):
                                os.remove(destino)
                            raise
                    except Exception as erro:
                        falhas_preparo.extend((linha, str(erro)) for _, linha, _ in itens)
                        self.registrar_log_sqlite(self._dados_capa(
                            txt, identific, fila, quantidade, usuario, 'mesclagem', 'Mesclagem Erro',
                            erro=str(erro), identific=identific))
                        for chave, _, _ in itens:
                            restantes.pop(chave)
                        continue

                    for chave, _, _ in itens:
                        restantes.pop(chave)
                    montados += 1
                    self.adicionar_log(f"PDF gerado: {destino} | Fila: {fila} | Capas: {quantidade}")
                    self.registrar_log_sqlite(self._dados_capa(
                        txt, os.path.basename(destino), fila, quantidade, usuario, 'mesclagem', 'Mesclagem OK',
                        identific=identific))
                    titulo = f'{identific}_CAPAS_{quantidade}' if identific else f'CAPAS_{quantidade}'
                    if fila.upper().endswith('_FV'):
                        titulo += '_FV'
                    job = f'{titulo}.pdf'
                    dados = self._dados_capa(txt, os.path.basename(destino), fila, quantidade, usuario,
                                             'envio', 'Não enviado (manual)', copia='1/1', identific=identific,
                                             cliente=gprint_identificar_cliente(identific, itens[0][1]['CAMINHO'],
                                                                               os.path.dirname(txt)))
                    item = {'pdf': destino, 'job': job, 'log': dados, 'copia': 1, 'total_envios': 1,
                            'processo': itens[0][1], 'linhas': [linha for _, linha, _ in itens]}
                    if automatico:
                        if self.cancelamento_capa.is_set():
                            item['situacao'] = 'reenviar'
                            dados.update(status='Envio cancelado', erro='Envio não iniciado após cancelamento.')
                            self.registrar_log_sqlite(dados)
                        else:
                            enviados += self._enviar_capa_pendente(item)
                        if item['situacao'] != 'aceito':
                            falhas_envio.append(item)
                        self.cancelamento_capa.wait(1)
                    else:
                        self.registrar_log_sqlite(dados)
                    self._progresso_capa = (80 + 20 * indice / len(grupos), f"Mesclando capas: {indice}/{len(grupos)}")
        except Exception as erro:
            logging.exception("Falha no processamento de capas")
            falhas_txt.append(str(erro))
        finally:
            gprint_sincronizar_pendentes(self.log_db_path, root=self.root, emitir_log=self.adicionar_log)
            self.root.after(0, self._finalizar_lote_capa, sessao, montados, enviados,
                            list(restantes.values()), falhas_preparo, falhas_txt, falhas_envio)

    def _dados_capa(self, txt, arquivo, fila, quantidade, usuario, modo, status, *, identific='', **campos):
        pilha = os.path.splitext(os.path.basename(txt))[0]
        original = gprint_pilha_capa(identific)
        if original and original != gprint_pilha_capa(pilha):
            pilha = f'{pilha} | PILHA {original}'
        return dict({
            'lote': os.path.dirname(txt), 'pilha': pilha,
            'arquivo': arquivo, 'formato': fila, 'quantidade': quantidade, 'usuario': usuario,
            'maquina': self.maquina_capa_execucao, 'ip': self.ip_capa_execucao,
            'modo': modo, 'status': status, 'montagem_ok': 0, 'envio_ok': 0, 'erro': '', 'copia': '',
        }, **campos)

    def _enviar_capa_pendente(self, item):
        dados = item['log']
        aceito, erro, timeout = gprint_enviar_pdf_lpr(
            self._log_lpr_capa, item['pdf'], dados['ip'], dados['formato'], item['job'])
        item['situacao'] = 'aceito' if aceito else 'conferir' if timeout else 'reenviar'
        dados.update(status='Enviado' if aceito else 'Timeout no envio' if timeout else 'Falha no envio',
                     erro=erro, envio_ok=int(aceito))
        self.registrar_log_sqlite(dados)
        return int(aceito)

    def _finalizar_lote_capa(self, sessao, montados, enviados, restantes, falhas_preparo, falhas_txt, falhas_envio):
        cancelado = self.cancelamento_capa.is_set()
        if restantes and (not cancelado or not self.permitir_trabalho() or messagebox.askyesno(
            "DPrint - Capa cancelada",
            f"Restam {len(restantes)} linha(s) sem PDF final. Exportar os TXTs em cancelados?",
            parent=self.root,
        )):
            self._exportar_capa_txt(restantes, 'cancelados', sessao)

        # Evita reabrir todo o lote pelo botão Processar após um cancelamento parcial.
        if cancelado:
            self.arquivos_selecionados = []
            self.tree_arquivos.delete(*self.tree_arquivos.get_children())
            self.file_label.config(text="Selecione os TXTs para continuar")

        if falhas_preparo:
            for linha, erro in falhas_preparo:
                self._log_lpr_capa(f"{linha['TXT_ORIGEM']} | linha {linha['LINHA']}: {erro}", "ERRO")
            self._exportar_capa_txt(
                [linha for linha, _ in falhas_preparo], 'erros_preparo_capa', sessao, falhas_preparo)
        if falhas_txt:
            for erro in falhas_txt:
                self._log_lpr_capa(erro, "ERRO")
            if self.permitir_trabalho():
                messagebox.showwarning("DPrint - Capa", "\n".join(falhas_txt), parent=self.root)

        self._relatorio_envio_capa(falhas_envio, sessao, "Envio original")
        reenviaveis = sum(item['situacao'] == 'reenviar' for item in falhas_envio)
        if reenviaveis and not cancelado and self.permitir_trabalho() and messagebox.askyesno(
            "DPrint - Reenviar capas?",
            f"Reenviar agora {reenviaveis} PDF(s) agrupado(s) já montado(s), na fila original?",
            parent=self.root,
        ) and self.permitir_trabalho():
            self.status_label.config(text="Reenviando PDFs de capa…")
            threading.Thread(
                target=self._reenviar_capas,
                args=(falhas_envio, sessao, montados, enviados, bool(falhas_preparo or falhas_txt or restantes)),
                daemon=True).start()
            return
        self._encerrar_capas(sessao, montados, enviados, falhas_envio, cancelado,
                             bool(falhas_preparo or falhas_txt or restantes))

    def _reenviar_capas(self, itens, sessao, montados, enviados, falha_preparo):
        try:
            for item in itens:
                if self.cancelamento_capa.is_set():
                    break
                if item['situacao'] == 'reenviar':
                    enviados += self._enviar_capa_pendente(item)
                    self._relatorio_envio_capa([item], sessao, "Tentativa de reenvio")
                    self.cancelamento_capa.wait(1)
        except Exception:
            falha_preparo = True
            logging.exception("Falha ao finalizar o reenvio de capas")
        finally:
            gprint_sincronizar_pendentes(self.log_db_path, root=self.root, emitir_log=self.adicionar_log)
            self.root.after(0, self._encerrar_capas, sessao, montados, enviados, itens,
                            self.cancelamento_capa.is_set(), falha_preparo)

    def _relatorio_envio_capa(self, itens, sessao, etapa):
        por_pasta = {}
        for item in itens:
            por_pasta.setdefault(os.path.dirname(item['pdf']), []).append(item)
        for pasta, registros in por_pasta.items():
            relatorio = os.path.join(pasta, f'{sessao}_erros_envio_lpr.txt')
            gprint_registrar_pendencias_lpr(self._log_lpr_capa, relatorio, etapa, registros)

    def _encerrar_capas(self, sessao, montados, enviados, itens, cancelado, falha_preparo):
        reenvio = [linha for item in itens if item['situacao'] == 'reenviar' for linha in item['linhas']]
        conferir = [linha for item in itens if item['situacao'] == 'conferir' for linha in item['linhas']]
        for linhas, pasta in ((reenvio, 'reenvio_lpr'), (conferir, 'conferir_lpr')):
            if linhas:
                self._exportar_capa_txt(linhas, pasta, sessao)
        tem_falhas = bool(falha_preparo or reenvio or conferir)
        aviso = f"PDFs agrupados: {montados} | Envios aceitos pelo LPR: {enviados}."
        if conferir:
            aviso += "\nConfira os envios com timeout na impressora antes de reenviar."
        if reenvio:
            aviso += "\nOs PDFs agrupados continuam disponíveis para envio manual. Consulte o relatório no log."
        exibir = messagebox.showwarning if tem_falhas or cancelado else messagebox.showinfo
        try:
            if self.permitir_trabalho():
                exibir("DPrint - Capa", aviso, parent=self.root)
            else:
                self._log_lpr_capa(aviso, "ERRO" if tem_falhas else "INFO")
        finally:
            self.finalizar_processamento(not tem_falhas, cancelado)

    def _exportar_capa_txt(self, linhas, subpasta, sessao, falhas=()):
        itens = [(linha, linha['QTD']) for linha in sorted(linhas, key=lambda p: (p['TXT_ORIGEM'], p['LINHA']))]
        if falhas:
            for origem in dict.fromkeys(linha['TXT_ORIGEM'] for linha, _ in falhas):
                pasta = os.path.join(os.path.dirname(origem), subpasta, sessao)
                nome = os.path.basename(origem) + '.erros.txt'
                try:
                    os.makedirs(pasta, exist_ok=True)
                    with open(os.path.join(pasta, nome), 'w', encoding='utf-8-sig') as arquivo:
                        arquivo.writelines(f"Linha {linha['LINHA']} | {linha['ARQUIVO']}: {erro}\n"
                                          for linha, erro in falhas if linha['TXT_ORIGEM'] == origem)
                except OSError as erro:
                    self._log_lpr_capa(f"Falha ao registrar erros de preparo: {erro}", "ERRO")
        gprint_exportar_txt_pendentes(itens, subpasta, sessao, f"DPrint - {subpasta}", self.root,
                                     self.adicionar_log, notificar=self.permitir_trabalho())

    def setup_drag_and_drop(self):
        self.root.drop_target_register(DND_FILES)
        self.root.dnd_bind('<<Drop>>', self.on_files_dropped)
    
    def on_files_dropped(self, event):
        files = self.root.tk.splitlist(event.data)
        txt_files = [f for f in files if f.lower().endswith('.txt')]
        if not txt_files:
            messagebox.showwarning("Aviso", "Nenhum arquivo .txt válido foi encontrado!")
            return
        self.processar_arquivos_selecionados(txt_files)
    
    def center_window(self):
        self.root.update_idletasks()
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2
        self.root.geometry(f'+{x}+{y}')
    
    def texto_perfil_menu(self):
        nome = self.conta.nome or self.conta.login
        if len(nome) > 32:
            nome = nome[:31].rstrip() + '…'
        return f'{nome} · {DPRINT_PERFIS[self.conta.perfil]}'

    def criar_menu_superior(self):
        self.menu_superior = menubar = tk.Menu(self.root)

        # =========================
        # MENU TEMAS
        # =========================
        menu_tema = tk.Menu(menubar, tearoff=0)

        # Submenu claros
        menu_claro = tk.Menu(menu_tema, tearoff=0)

        for tema in TEMAS_CLAROS:
            menu_claro.add_radiobutton(
                label=tema.capitalize(),
                variable=self.tema_atual,
                value=tema,
                command=self.mudar_tema
            )

        # Submenu escuros
        menu_escuro = tk.Menu(menu_tema, tearoff=0)

        for tema in TEMAS_ESCUROS:
            menu_escuro.add_radiobutton(
                label=tema.capitalize(),
                variable=self.tema_atual,
                value=tema,
                command=self.mudar_tema
            )

        # Adiciona submenus
        menu_tema.add_cascade(label="☀ Temas Claros", menu=menu_claro)
        menu_tema.add_separator()
        menu_tema.add_cascade(label="🌙 Temas Escuros", menu=menu_escuro)

        menubar.add_cascade(label="Temas", menu=menu_tema)

        # =========================
        # MENU AJUDA
        # =========================
        menu_ajuda = tk.Menu(menubar, tearoff=0)
        menu_ajuda.add_command(label="Sobre", command=self.mostrar_sobre)

        menubar.add_cascade(label="Ajuda", menu=menu_ajuda)
        menubar.add_command(label=self.texto_perfil_menu(),
                            command=lambda: self.notebook.select(self.aba_perfil))
        self.indice_perfil_menu = menubar.index('end')
        menubar.add_command(label='Sair', command=self.confirmar_saida)

        self.root.config(menu=menubar)
    
    def mudar_tema(self):
        tema = self.tema_atual.get()
        try:
            if not self.permitir_trabalho():
                self.tema_atual.set(CONFIG['tema'])
                return
            self.acessos.salvar_preferencias(self.conta, {'tema': tema})
        except (ValueError, OSError, sqlite3.Error) as erro:
            self.tema_atual.set(CONFIG['tema'])
            messagebox.showerror('DPrint - Tema', str(erro), parent=self.root)
            return
        self.style.theme_use(tema)
        CONFIG['tema'] = tema
        self.aplicar_cores_tema()
        messagebox.showinfo("Tema Alterado", f"Tema mudado para: {self.tema_atual.get().capitalize()}")
    
    def aplicar_cores_tema(self):
        if hasattr(self, 'aba_perfil'):
            self.aba_perfil.preferencias.atualizar_previews()
    
    def mostrar_sobre(self):
        import tkinter as tk
        from PIL import Image, ImageTk

        about_window = tk.Toplevel(self.root)
        about_window.title("Sobre o DPrint")
        largura, altura = 460, 540
        about_window.geometry(f"{largura}x{altura}")
        about_window.resizable(False, False)
        about_window.configure(bg="#101a2d")
        about_window.transient(self.root)
        gprint_aplicar_icone(about_window)

        # Mostra a janela centralizada na tela, independentemente da posicao principal.
        gprint_centralizar_janela(about_window, None, largura, altura)

        main = tk.Frame(about_window, bg="#101a2d", padx=34, pady=24)
        main.pack(fill="both", expand=True)

        tk.Frame(main, bg="#e11d2e", height=4).pack(fill="x", pady=(0, 18))

        # Tenta o logo configurado no DPrint e depois os recursos locais do EXE/script.
        pasta_recursos = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        caminhos_logo = (
            getattr(self, "logo_path", ""),
            os.path.join(pasta_recursos, "DPrint.png"),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "DPrint.png"),
        )
        logo = None
        for caminho in caminhos_logo:
            if not caminho or not os.path.isfile(caminho):
                continue
            try:
                with Image.open(caminho) as imagem:
                    imagem = imagem.convert("RGBA")
                    imagem.thumbnail((180, 180), Image.Resampling.LANCZOS)
                    logo = ImageTk.PhotoImage(imagem.copy())
                break
            except (OSError, tk.TclError) as erro:
                logging.warning("Não foi possível carregar o logo do Sobre: %s", erro)

        if logo:
            logo_label = tk.Label(main, image=logo, bg="#101a2d", borderwidth=0)
            logo_label.image = logo
            logo_label.pack(pady=(2, 8))
        else:
            marca = tk.Label(main, text="G", font=("Segoe UI", 48, "bold"),
                             bg="#101a2d", fg="#f8fafc", width=3, height=2)
            marca.pack(pady=(0, 8))

        tk.Label(main, text="DPrint", font=("Segoe UI", 25, "bold"),
                 bg="#101a2d", fg="#f8fafc").pack(pady=(0, 2))
        tk.Label(main, text="Montagem e fluxo de produção gráfica",
                 font=("Segoe UI", 10), bg="#101a2d", fg="#8ebcff").pack()

        versao_badge = tk.Label(main, text=f"VERSÃO {DPRINT_VERSAO}", font=("Segoe UI", 9, "bold"),
                                bg="#1d4ed8", fg="#ffffff", padx=13, pady=6)
        versao_badge.pack(pady=(14, 18))

        cartao = tk.Frame(main, bg="#17243a", padx=18, pady=15,
                          highlightthickness=1, highlightbackground="#263954")
        cartao.pack(fill="x", pady=(0, 15))
        tk.Label(cartao,
                 text="Automação de montagem, identificação e envio\nde arquivos para produção POD.",
                 font=("Segoe UI", 10), bg="#17243a", fg="#d7e1ef",
                 justify="center", wraplength=340).pack()

        tk.Label(main, text="Desenvolvido por", font=("Segoe UI", 9),
                 bg="#101a2d", fg="#91a0b5").pack(pady=(2, 1))
        tk.Label(main, text="Guilherme Neife", font=("Segoe UI", 13, "bold"),
                 bg="#101a2d", fg="#f5c451").pack()

        tk.Label(main, text="© 2026  •  Todos os direitos reservados",
                 font=("Segoe UI", 8), bg="#101a2d", fg="#64748b").pack(
                     side="bottom", pady=(10, 0))

        btn_fechar = tk.Button(main, text="Fechar", font=("Segoe UI", 10, "bold"),
                               bg="#243550", fg="#f8fafc", activebackground="#344967",
                               activeforeground="white", relief="flat", bd=0,
                               padx=28, pady=9, cursor="hand2",
                               command=about_window.destroy)
        btn_fechar.pack(pady=(15, 2))

        def on_enter(_event):
            btn_fechar.config(bg="#344967")

        def on_leave(_event):
            btn_fechar.config(bg="#243550")

        btn_fechar.bind("<Enter>", on_enter)
        btn_fechar.bind("<Leave>", on_leave)
        about_window.bind("<Escape>", lambda _event: about_window.destroy())
        about_window.grab_set()
        about_window.focus_set()
def gprint_validar_preferencias(valores):
    if not isinstance(valores, dict):
        raise ValueError('Preferências inválidas.')
    resultado = {}
    for chave, valor in valores.items():
        if chave not in DEFAULT_CONFIG or chave in DPRINT_CONFIG_ESTACAO:
            continue
        if chave in ('cor_fosco', 'cor_brilho'):
            valido = (isinstance(valor, (list, tuple)) and len(valor) == 3
                      and all(type(canal) in (int, float) and 0 <= canal <= 1 for canal in valor))
        elif chave == 'tema':
            valido = valor in (*TEMAS_CLAROS, *TEMAS_ESCUROS)
        elif chave == 'fonte':
            valido = isinstance(valor, str) and 0 < len(valor.strip()) <= 100
        else:
            valido = type(valor) in (int, float) and math.isfinite(valor) and abs(valor) <= 10_000
            if chave == 'sangria_padrao_miolo':
                valido = valido and 0 <= valor <= 20
            elif chave == 'tamanho_fonte':
                valido = valido and type(valor) is int and valor > 0
        if not valido:
            raise ValueError(f'Preferência inválida: {chave}.')
        resultado[chave] = valor
    return resultado


def carregar_configuracoes():
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r') as f:
                dados = json.load(f)
                envios = dados.get('envios_lpr_simultaneos', 0)
                if type(envios) is not int or envios < 0:
                    envios = 0
                return dict(DEFAULT_CONFIG, envios_lpr_simultaneos=envios)
    except (ValueError, OSError, AttributeError) as erro:
        logging.warning('Não foi possível carregar a configuração da estação: %s', erro)
    return DEFAULT_CONFIG.copy()


def gprint_salvar_limite_envios(quantidade):
    destino = Path(CONFIG_FILE)
    dados = json.loads(destino.read_text(encoding='utf-8')) if destino.exists() else {}
    if not isinstance(dados, dict):
        raise ValueError('A configuração desta estação precisa ser um objeto JSON.')
    dados['envios_lpr_simultaneos'] = quantidade
    temporario = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=destino.parent,
                                         suffix='.tmp', delete=False) as arquivo:
            temporario = arquivo.name
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
        os.replace(temporario, destino)
    finally:
        if temporario is not None:
            with suppress(FileNotFoundError):
                os.unlink(temporario)
    with _DPRINT_LPR_CONDICAO:
        CONFIG['envios_lpr_simultaneos'] = quantidade
        _DPRINT_LPR_CONDICAO.notify_all()


def verificar_data_limite():
    try:
        data_limite = datetime.strptime(DATA_LIMITE, "%d/%m/%Y")
        data_atual = datetime.now()
        if data_atual > data_limite:
            messagebox.showerror("Licença Expirada", "O limite de uso deste programa foi excedido.")
            return False
        return True
    except Exception as e:
        logging.error(f"Erro ao verificar data limite: {e}")
        return True
def ler_arquivo_txt(caminho_txt, propagar_erro=False):
    dados = []
    try:
        # utf-8-sig remove BOM automaticamente
        with open(caminho_txt, "r", encoding="utf-8-sig", newline="") as arquivo:
            for idx, linha in enumerate(arquivo, 1):
                campos = linha.strip().split("|")
                if len(campos) >= 14:
                    try:
                        # --- Normalização do CAMINHO ---
                        caminho_bruto = campos[0].strip()
                        # Remove qualquer BOM residual
                        caminho_bruto = caminho_bruto.replace('\ufeff', '').strip()
                        # Substitui todas as barras normais por invertidas (padrão Windows)
                        caminho_bruto = caminho_bruto.replace('/', '\\')
                        # Normaliza (remove duplicidades, resolve .. etc)
                        caminho = os.path.normpath(caminho_bruto)
                        # --- Fim da normalização ---

                        dados.append({
                            "TXT_ORIGEM": caminho_txt,
                            "LINHA_ORIGINAL": linha,
                            "LINHA": idx,
                            "CAMINHO": caminho,          # agora normalizado
                            "ARQUIVO": campos[1].strip(),
                            "QTD": int(campos[2].strip()) if campos[2].strip().isdigit() else 1,
                            "LAMINAÇÃO": campos[4].strip(),
                            "FORMATO CAPA": campos[12].strip(),
                            "CODIGOACAB": campos[9].strip(),
                            "IDENTIFIC": campos[13].strip(),
                            "FILACOLOR": campos[12].strip(),
                            "NOMEFIC": campos[11].strip()
                        })
                    except (ValueError, IndexError) as e:
                        logging.warning(f"Linha {idx} mal formatada no arquivo {caminho_txt}: {linha}")
        return dados
    except Exception as e:
        logging.error(f"Erro ao ler arquivo {caminho_txt}: {e}")
        if propagar_erro:
            raise
        messagebox.showerror("Erro", f"Não foi possível ler o arquivo {os.path.basename(caminho_txt)}")
        return []
def referencia_capa(pagina):
    """Obtém a apara, a área de arte ou os limites dos elementos impressos."""
    area = pagina.rect
    origem = pagina.cropbox_position
    para_area_visivel = fitz.Matrix(1, 0, 0, 1, -origem.x, -origem.y)
    for chave, caixa in (("TrimBox", pagina.trimbox), ("ArtBox", pagina.artbox)):
        if pagina.parent.xref_get_key(pagina.xref, chave)[0] != "null":
            referencia = caixa * para_area_visivel
            if not referencia.is_empty and area.contains(referencia):
                return referencia

    conteudo = fitz.Rect()
    for tipo, coordenadas in pagina.get_bboxlog():
        if tipo != "ignore-text":
            elemento = fitz.Rect(coordenadas) & area
            if not elemento.is_empty:
                conteudo |= elemento
    return area if conteudo.is_empty else conteudo


@gprint_pdf_local
def adicionar_marca_dagua(
    pdf_path, laminacao, codigoacab, identific, filacolor, *,
    propagar_erro=False, texto_refazer=None, caminho_saida=None,
):
    doc = novo_doc = None
    try:
        doc = fitz.open(pdf_path)
        nome_arquivo = os.path.splitext(os.path.basename(pdf_path))[0]

        texto_marca = f"{nome_arquivo} - {identific}"

        cor_marca = CONFIG['cor_fosco'] if laminacao.upper() == "FOSCO" else CONFIG['cor_brilho']

        # ===== RECUOS PADRÃO POR FORMATO (em cm) =====
        recuos_cm = {
            "Capas_28X56": 0.5,   # 5 mm
            "Capas_32X60": 0.4,   # 4 mm
            "Capas_32X66": 0.4,   # 4 mm
            "Capas_32X48": 0.4    # 4 mm
        }

        # Obtém o recuo para o formato desejado (fallback 0.4 se não mapeado)
        recuo_topo_cm = recuos_cm.get(filacolor, 0.4)
        recuo_topo_pt = recuo_topo_cm * 28.3465

        # Altura estimada da caixa de texto da marca
        altura_caixa_texto = 40

        # ===== MAPEAMENTO DOS FORMATOS (largura_cm, altura_cm) =====
        formatos_cm = {
            "Capas_28X56": (56, 28),
            "Capas_32X60": (60, 32),
            "Capas_32X66": (66, 32),
            "Capas_32X48": (48, 32)
        }

        if texto_refazer is not None:
            fila_base = filacolor.strip().upper().removesuffix("_FV")
            filacolor = next(
                (formato for formato in formatos_cm if formato.upper() == fila_base),
                "Capas_32X60",
            )
            texto_marca = texto_refazer
            cor_marca = (1, 0, 0)

        mm = 72 / 25.4
        estilo_marca = dict(
            fontsize=CONFIG['tamanho_fonte'], color=cor_marca,
            fontname=CONFIG['fonte'], align=1,
        )
        altura_marca = None
        novo_doc = fitz.open()

        for pagina in doc:
            largura_pt = pagina.rect.width
            altura_pt = pagina.rect.height
            # O fluxo de capa pronta é o original de 32 × 60, incluindo
            # o recorte de 20 mm por lado e 40 mm no topo para a fila 28 × 56.
            capa_pronta = (
                texto_refazer is None
                and filacolor in ("Capas_32X60", "Capas_28X56")
                and abs(largura_pt / mm - 600) <= 5
                and abs(altura_pt / mm - 320) <= 5
            )
            if capa_pronta:
                nova_pagina = novo_doc.new_page(width=largura_pt, height=altura_pt)
                if filacolor == "Capas_28X56":
                    nova_pagina.set_cropbox(fitz.Rect(
                        20 * mm, 40 * mm, largura_pt - 20 * mm, altura_pt
                    ))
            else:
                largura_dest_cm, altura_dest_cm = formatos_cm.get(filacolor, (60, 32))
                nova_pagina = novo_doc.new_page(
                    width=largura_dest_cm * 10 * mm, height=altura_dest_cm * 10 * mm
                )

            visivel = nova_pagina.rect
            rotacao = pagina.rotation
            para_visual = pagina.rotation_matrix
            # show_pdf_page recebe o recorte sem /Rotate. Repõe a orientação na montagem.
            pagina.set_rotation(0)
            area_original = pagina.rect * para_visual
            x_original = (visivel.width - area_original.width) / 2
            y_original = visivel.y1 - area_original.y1
            x, y = x_original, y_original

            if not capa_pronta:
                referencia = referencia_capa(pagina) * para_visual
                if texto_refazer is not None and referencia.width - visivel.width > 0.01 * mm:
                    raise ValueError(
                        f"Página {pagina.number + 1}: a área da capa tem "
                        f"{referencia.width / mm:.2f} mm de largura e excede "
                        f"os {visivel.width / mm:.2f} mm da folha."
                    )
                x = (visivel.width - referencia.x0 - referencia.x1) / 2
                y_maximo = visivel.y1 - referencia.y1
                y = y_maximo - 10 * mm
                y_minimo = visivel.y0 - referencia.y0
                if y < y_minimo - 0.01 * mm:
                    if y_minimo - y_maximo > 0.01 * mm:
                        raise ValueError(
                            f"Página {pagina.number + 1}: a área da capa tem "
                            f"{referencia.height / mm:.2f} mm de altura e excede "
                            f"os {visivel.height / mm:.2f} mm da folha."
                        )
                    y = min(max(y_original, y_minimo), y_maximo)
                    logging.info(
                        "Capa %s, página %d: recuo inferior de %.2f mm para manter a área da capa inteira.",
                        nome_arquivo, pagina.number + 1, (y_maximo - y) / mm
                    )

            deslocamento = fitz.Matrix(1, 0, 0, 1, x, y)
            destino = (area_original * deslocamento) & visivel
            if not destino.is_empty and pagina.get_contents():
                origem = destino * ~deslocamento * ~para_visual
                nova_pagina.show_pdf_page(
                    destino, doc, pagina.number, clip=origem, rotate=-rotacao
                )

            x_marca = visivel.x0 + 50 + CONFIG.get('deslocamento_x', 0)
            largura_marca = visivel.width - 100
            y0_marca = visivel.y0 + recuo_topo_pt
            posicao_marca = fitz.Rect(
                x_marca, y0_marca, x_marca + largura_marca, y0_marca + altura_caixa_texto
            )
            if texto_refazer is not None:
                # Mede o fim da última linha com a fonte e a quebra reais do PDF.
                if altura_marca is None:
                    with fitz.open() as medicao:
                        amostra = medicao.new_page(width=visivel.width, height=visivel.height)
                        sobra = amostra.insert_textbox(posicao_marca, texto_marca, **estilo_marca)
                        if sobra < 0:
                            raise ValueError("A identificação não cabe na caixa de texto.")
                        altura_marca = max(
                            limites[3] for tipo, limites in amostra.get_bboxlog() if tipo == "fill-text"
                        ) - posicao_marca.y0

                topo_arte = (referencia * deslocamento).y0
                topo_marca = topo_arte - 4 * mm - altura_marca
                if topo_marca < visivel.y0:
                    topo_marca = visivel.y0
                    logging.info(
                        "Capa %s, página %d: espaço acima da arte insuficiente para o recuo de 4 mm da identificação.",
                        nome_arquivo, pagina.number + 1,
                    )
                ajuste_y = topo_marca - y0_marca
                posicao_marca += (0, ajuste_y, 0, ajuste_y)

            restante = nova_pagina.insert_textbox(posicao_marca, texto_marca, **estilo_marca)
            if texto_refazer is not None and restante < 0:
                raise ValueError(f"Página {pagina.number + 1}: a identificação não cabe na folha.")

        # Salva o documento final
        novo_caminho = caminho_saida if caminho_saida is not None else (
            os.path.splitext(pdf_path)[0] + "_marcado.pdf"
        )
        novo_doc.save(novo_caminho)
        return novo_caminho

    except Exception as e:
        logging.error(f"Erro ao adicionar marca d'água em {pdf_path}: {e}")
        if propagar_erro:
            raise
        messagebox.showerror("Erro", f"Falha ao montar {os.path.basename(pdf_path)}\n\n{e}")
        return None
    finally:
        if novo_doc is not None:
            novo_doc.close()
        if doc is not None:
            doc.close()
# --- INICIALIZAÇÃO ---
CONFIG = carregar_configuracoes()
# Equipamentos e filas são administrados exclusivamente em equipamentos.db.
class HotfolderTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.temp_dir = tempfile.mkdtemp(prefix="hotfolders_")
        self.file_paths = []
        self.sending = False
        self.cancel_send = False

        self.setup_ui()
        self.bind('<Destroy>', self._on_destroy)

    def setup_ui(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(self, padding=10)
        main_frame.grid(row=0, column=0, sticky="nsew")

        main_frame.columnconfigure(0, weight=1)
        # Apenas o log expande verticalmente (agora na linha 4)
        main_frame.rowconfigure(4, weight=1)

        # ================= MÁQUINA =================
        machine_line = ttk.Frame(main_frame)
        machine_line.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        machine_line.columnconfigure(2, weight=1)

        ttk.Label(machine_line, text="Máquina:", width=10).grid(row=0, column=0, padx=5, pady=5, sticky="w")

        self.machine_var = tk.StringVar()
        self.machine_combo = ttk.Combobox(
            machine_line,
            textvariable=self.machine_var,
            values=[],
            state="readonly",
            width=18,
            bootstyle=(PRIMARY)
        )
        self.machine_combo.grid(row=0, column=1, padx=5, pady=5, sticky="w")
        self.machine_combo.bind("<<ComboboxSelected>>", self.on_machine_change)

        self.ip_label = ttk.Label(
            machine_line,
            text="IP: ---",
            font=("Consolas", 10, "bold"),
            bootstyle=(PRIMARY)
        )
        self.ip_label.grid(row=0, column=2, padx=15, pady=5, sticky="w")

        # ================= ARQUIVOS PDF =================
        files_frame = ttk.LabelFrame(main_frame, text="📄 Arquivos PDF", bootstyle=(PRIMARY))
        files_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        files_frame.columnconfigure(0, weight=1)

        self.drop_area = tk.Label(
            files_frame,
            text="Arraste arquivos PDF para cá",
            bg="#e8e8e8",
            height=3,
            relief=tk.FLAT,
            font=("Arial", 10)
        )
        self.drop_area.grid(row=0, column=0, sticky="ew", pady=5)
        self.drop_area.drop_target_register(DND_FILES)
        self.drop_area.dnd_bind('<<Drop>>', self.on_drop)

        list_frame = ttk.Frame(files_frame)
        list_frame.grid(row=1, column=0, sticky="nsew", pady=5)
        files_frame.rowconfigure(1, weight=1)
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.listbox = tk.Listbox(list_frame, height=6, selectmode=tk.EXTENDED)
        scroll_list = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll_list.set)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        scroll_list.grid(row=0, column=1, sticky="ns")
        self.listbox.bind("<Double-1>", self.add_files_manually)

        btn_frame = ttk.Frame(files_frame)
        btn_frame.grid(row=2, column=0, sticky="ew", pady=5)
        btn_frame.columnconfigure(0, weight=1)
        btn_frame.columnconfigure(1, weight=1)
        btn_frame.columnconfigure(2, weight=1)
        btn_frame.columnconfigure(3, weight=1)

        ttk.Button(
            btn_frame,
            text="❌ Remover selecionados",
            command=self.delete_selected,
            bootstyle=(DANGER)
        ).grid(row=0, column=0, padx=2, sticky="ew")

        ttk.Button(
            btn_frame,
            text="🧹 Limpar todos",
            command=self.clear_all,
            bootstyle=(WARNING)
        ).grid(row=0, column=1, padx=2, sticky="ew")

        self.send_btn = ttk.Button(
            btn_frame,
            text="📤 Enviar",
            command=self.start_send,
            bootstyle=(SUCCESS)
        )
        self.send_btn.grid(row=0, column=2, padx=2, sticky="ew")

        self.cancel_btn = ttk.Button(
            btn_frame,
            text="❌ Cancelar",
            command=self.cancel,
            state=tk.DISABLED,
            bootstyle=(INFO)
        )
        self.cancel_btn.grid(row=0, column=3, padx=2, sticky="ew")

        self.counter_label = ttk.Label(files_frame, text="0 arquivo(s)")
        self.counter_label.grid(row=3, column=0, sticky="w", pady=2)

        # ================= CONFIGURAÇÃO DE IMPRESSÃO =================
        print_frame = ttk.LabelFrame(
            main_frame,
            text="⚙️ Configuração de impressão e identificação",
            bootstyle=(PRIMARY)
        )
        print_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        print_frame.columnconfigure(1, weight=1)
        print_frame.columnconfigure(3, weight=1)

        ttk.Label(print_frame, text="Fila de impressão:", width=18).grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.format_cb = ttk.Combobox(print_frame, state="readonly", width=36, bootstyle=(PRIMARY))
        self.format_cb.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        ttk.Label(print_frame, text="Identificação (opcional):", width=22).grid(row=0, column=2, padx=5, pady=5, sticky="w")
        self.id_entry = ttk.Entry(print_frame, width=36, bootstyle=(PRIMARY))
        self.id_entry.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
        self._setup_placeholder()

        # ================= LOG DE EVENTOS =================
        log_frame = ttk.LabelFrame(main_frame, text="📋 Log de eventos", bootstyle=(PRIMARY))
        log_frame.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame,
            height=8,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("Consolas", 9),
            bg='#1e1e1e',
            fg='#dcdcdc',
            insertbackground='white',
            padx=10,
            pady=10
        )
        scroll_log = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll_log.set)

        self.log_text.grid(row=0, column=0, sticky="nsew")
        scroll_log.grid(row=0, column=1, sticky="ns")

        # ================= ANDAMENTO =================
        progress_frame = ttk.LabelFrame(main_frame, text="⏳ Andamento", bootstyle=(SUCCESS))
        progress_frame.grid(row=4, column=0, sticky="ew", pady=(0, 5))
        progress_frame.columnconfigure(0, weight=1)

        self.current_file_label = ttk.Label(progress_frame, text="")
        self.current_file_label.grid(row=0, column=0, sticky="w", padx=5, pady=(5, 0))

        bar_frame = ttk.Frame(progress_frame)
        bar_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=(0, 5))
        bar_frame.columnconfigure(0, weight=1)

        self.progress = ttk.Progressbar(
            bar_frame,
            mode='determinate',
            bootstyle="success-striped"
        )
        self.progress.grid(row=0, column=0, sticky="ew", padx=(0, 10))

        self.percent_label = ttk.Label(bar_frame, text="0%")
        self.percent_label.grid(row=0, column=1)

        # Inicializa
        # Aguarda o cadastro central; nao utiliza lista interna de IPs.
        self.reset_progress()
    
    def _add_tooltip(self, widget, text):
        def enter(e):
            self.tooltip = tk.Toplevel(widget)
            self.tooltip.wm_overrideredirect(True)
            self.tooltip.wm_geometry(f"+{widget.winfo_rootx()+10}+{widget.winfo_rooty()+20}")
            label = tk.Label(self.tooltip, text=text, background="#ffffe0", relief=tk.SOLID, borderwidth=1)
            label.pack()
        def leave(e):
            if hasattr(self, 'tooltip'):
                self.tooltip.destroy()
        widget.bind("<Enter>", enter)
        widget.bind("<Leave>", leave)

    def _setup_placeholder(self):
        self.placeholder = "ex: cliente_lote"
        self.id_entry.insert(0, self.placeholder)
        self.id_entry.configure(foreground="gray")
        self.id_entry.bind("<FocusIn>", self._on_focus_in)
        self.id_entry.bind("<FocusOut>", self._on_focus_out)

    def _on_focus_in(self, event):
        if self.id_entry.get() == self.placeholder:
            self.id_entry.delete(0, tk.END)
            self.id_entry.configure(foreground="black")

    def _on_focus_out(self, event):
        if not self.id_entry.get():
            self.id_entry.insert(0, self.placeholder)
            self.id_entry.configure(foreground="gray")

    def _get_optional(self):
        text = self.id_entry.get().strip()
        if text == self.placeholder or not text:
            return ""
        return text

    def log(self, msg):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{timestamp}] {msg}\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def update_counter(self):
        count = len(self.file_paths)
        self.counter_label.config(text=f"{count} arquivo(s)" if count != 1 else "1 arquivo")
        if count == 0:
            self.reset_progress()

    def reset_progress(self):
        self.progress['value'] = 0
        self.progress['maximum'] = 1
        self.percent_label.config(text="0%")
        self.current_file_label.config(text="Nenhum envio em andamento")

    def atualizar_equipamentos(self, equipamentos):
        anterior=self.machine_var.get()
        self.equipamentos_disponiveis={r['nome']:r for r in equipamentos}
        nomes=list(self.equipamentos_disponiveis)
        self.machine_combo.configure(values=nomes)
        self.machine_var.set(anterior if anterior in nomes else (nomes[0] if len(nomes)==1 else ''))
        # A consulta das filas fica sob demanda, para evitar rede na abertura.
        maquina=self.equipamentos_disponiveis.get(self.machine_var.get())
        self.ip_label.configure(text=f"IP: {maquina['ip']}" if maquina else 'IP: ---')
        self._id_filas_carregadas = self._id_filas_pendente = None
        self.filas_disponiveis = {}
        self.format_cb.configure(values=[])
        self.format_cb.set('')

    def on_machine_change(self, event=None, *, preservar=False):
        maquina = getattr(self, 'equipamentos_disponiveis', {}).get(self.machine_var.get())
        if not maquina:
            self._id_filas_pendente = None
            self.ip_label.configure(text='IP: ---')
            self.filas_disponiveis = {}
            self.format_cb.configure(values=[])
            self.format_cb.set('')
            return
        maquina_id = maquina['id']
        if preservar and (getattr(self, '_id_filas_pendente', None) == maquina_id
                         or (getattr(self, '_id_filas_carregadas', None) == maquina_id
                             and time.monotonic() - self._filas_carregadas_em < 15)):
            return
        token = self._consulta_filas_token = object()
        self._id_filas_pendente = maquina_id
        self.ip_label.configure(text=f"IP: {maquina['ip']}")
        fila_anterior = self.format_cb.get() if preservar else ''
        self.filas_disponiveis = {}
        self.format_cb.configure(values=[])
        self.format_cb.set('')
        resposta = queue.SimpleQueue()

        def buscar():
            try:
                resposta.put((self.app.repositorio_equipamentos.listar_filas(maquina_id), None))
            except Exception as erro:
                resposta.put(([], str(erro)))

        def aplicar():
            if token is not self._consulta_filas_token or self._id_filas_pendente != maquina_id:
                return
            try:
                filas, erro = resposta.get_nowait()
            except queue.Empty:
                self.after(100, aplicar)
                return
            self._id_filas_pendente = None
            self._id_filas_carregadas = maquina_id if erro is None else None
            self._filas_carregadas_em = time.monotonic()
            if erro:
                self.log(f'Cadastro de filas indisponível: {erro}')
            self.filas_disponiveis = {r['nome']: r for r in filas}
            self.format_cb.configure(values=list(self.filas_disponiveis))
            self.format_cb.set(fila_anterior if fila_anterior in self.filas_disponiveis else '')

        threading.Thread(target=buscar, daemon=True).start()
        self.after(100, aplicar)

    def on_drop(self, event):
        files = re.findall(r'\{.*?\}|\S+', event.data)
        added = 0
        for f in files:
            f = f.strip('{}')
            f = os.path.normpath(f)
            if f.lower().endswith(".pdf") and os.path.exists(f) and f not in self.file_paths:
                self.file_paths.append(f)
                self.listbox.insert(tk.END, os.path.basename(f))
                added += 1
        if added:
            self.update_counter()
            self.log(f"+{added} arquivo(s) via drag & drop")

    def add_files_manually(self, event=None):
        files = filedialog.askopenfilenames(filetypes=[("PDF", "*.pdf")])
        added = 0
        for f in files:
            f = os.path.normpath(f)
            if f not in self.file_paths:
                self.file_paths.append(f)
                self.listbox.insert(tk.END, os.path.basename(f))
                added += 1
        if added:
            self.update_counter()
            self.log(f"+{added} arquivo(s) adicionado(s) manualmente")

    def delete_selected(self):
        selected = self.listbox.curselection()
        for idx in reversed(selected):
            self.listbox.delete(idx)
            del self.file_paths[idx]
        self.update_counter()
        self.log(f"{len(selected)} arquivo(s) removido(s)")

    def clear_all(self):
        self.listbox.delete(0, tk.END)
        self.file_paths.clear()
        self.update_counter()
        self.log("Lista limpa")

    def start_send(self):
        if not self.app.permitir_trabalho():
            return
        machine=self.machine_var.get()
        maquina=getattr(self,'equipamentos_disponiveis',{}).get(machine)
        if not maquina:
            messagebox.showwarning('DPrint','Selecione um equipamento cadastrado.')
            return
        fila=self.format_cb.get()
        if fila not in getattr(self,'filas_disponiveis',{}):
            messagebox.showwarning('DPrint','Selecione uma fila cadastrada para este equipamento.')
            return
        if not self.file_paths:
            messagebox.showwarning('Aviso','Nenhum arquivo para enviar.')
            return
        if self.sending:
            messagebox.showinfo('Aguarde','Envio ja em andamento.')
            return
        total=len(self.file_paths)
        self.progress['maximum']=total
        self.progress['value']=0
        self.percent_label.config(text='0%')
        self.current_file_label.config(text='Preparando envio...')
        self.sending=True
        self.cancel_send=False
        self.send_btn.config(state=tk.DISABLED)
        self.cancel_btn.config(state=tk.NORMAL)
        # O envio usa o nome EXATO de fila cadastrado, sem alterar os argumentos LPR.
        self.equipamento_envio_atual=maquina.copy()
        thread=threading.Thread(target=self._executar_envio, args=(machine, fila), daemon=True)
        thread.start()

    def cancel(self):
        self.cancel_send = True
        self.log("Cancelamento solicitado...")

    def _executar_envio(self, maquina, fila):
        try:
            self._send_thread(maquina, fila, None)
        except Exception:
            logging.exception('Falha no envio pelo Hotfolder.')
            self.after(0, self.send_btn.config, {'state': tk.NORMAL})
            self.after(0, self.cancel_btn.config, {'state': tk.DISABLED})
        finally:
            self.sending = False

    def _send_thread(self, machine, formato, papel):
        config = self.equipamento_envio_atual
        ip = config["ip"]
        optional = self._get_optional()
        current_date = datetime.now().strftime("%d-%m-%Y")
        total = len(self.file_paths)
        success = 0

        queue_name = formato  # Nome exato cadastrado na tabela filas.
        self.log(f"Fila selecionada: {queue_name}")

        for idx, orig_path in enumerate(self.file_paths, 1):
            if self.cancel_send:
                break

            file_basename = os.path.basename(orig_path)
            self.after(0, lambda v=idx-1: self.progress.configure(value=v))
            percent_antes = int((idx-1) / total * 100)
            self.after(0, lambda p=percent_antes: self.percent_label.config(text=f"{p}%"))
            self.after(0, lambda i=idx, t=total, nome=file_basename:
                       self.current_file_label.config(text=f"Enviando ({i}/{t}): {nome}"))

            base_name = file_basename[:40]
            fictitious = f"{base_name}-{current_date}-{optional}".strip("-")
            temp_path = os.path.join(self.temp_dir, f"{machine}_{idx}_{os.getpid()}.pdf")
            try:
                shutil.copy2(orig_path, temp_path)
            except Exception as e:
                self.log(f"ERRO cópia: {e}")
                continue

            cmd = f'lpr -S {ip} -P "{queue_name}" -J "{fictitious}" "{temp_path}"'
            self.log(f"Enviando: {fictitious} para {ip} (fila: {queue_name})")
            try:
                result = gprint_executar_lpr(ip, cmd, shell=True, capture_output=True, text=True, timeout=90)
                if result.returncode == 0:
                    success += 1
                    self.log(f"✓ OK: {fictitious}")
                else:
                    self.log(f"✗ FALHA: {fictitious} - {result.stderr.strip()}")
            except subprocess.TimeoutExpired:
                self.log(f"⏱ TIMEOUT: {fictitious}")
            except Exception as e:
                self.log(f"⚠ ERRO: {fictitious} - {e}")
            finally:
                try:
                    os.remove(temp_path)
                except:
                    pass

            self.after(0, lambda v=idx: self.progress.configure(value=v))
            percent_depois = int(idx / total * 100)
            self.after(0, lambda p=percent_depois: self.percent_label.config(text=f"{p}%"))

        self.after(0, lambda: self.current_file_label.config(text="Envio finalizado" if success == total else "Envio com falhas"))
        self.after(0, self.cancel_btn.config, {'state': tk.DISABLED})
        self.after(0, self.send_btn.config, {'state': tk.NORMAL})

        if not self.cancel_send:
            if success == total:
                self.log(f"✅ Todos os {total} arquivos enviados com sucesso!")
                self.after(0, lambda: messagebox.showinfo("Sucesso", f"{total} arquivo(s) enviado(s)"))
                self.after(0, self.clear_all)
                self.after(0, self.reset_progress)
            else:
                self.log(f"⚠ Enviados {success} de {total} (com falhas).")
                self.after(0, lambda: messagebox.showerror("Erro parcial", f"{success}/{total} enviados. Veja o log."))
        else:
            self.log("Envio cancelado pelo usuário.")
            self.after(0, self.reset_progress)

    def _on_destroy(self, event=None):
        try:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        except:
            pass
import os
import io
import shutil
import subprocess
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk
from datetime import datetime

from PIL import Image, ImageOps
import openpyxl
def gprint_validar_destino_refazer(equipamentos, filas_por_equipamento, nome_maquina, nome_fila, tipo):
    """Valida o destino de um retrabalho sem alterar o nome da fila LPR.

    Retorna um cadastro (nome, IP, tipo) ou gera ValueError.
    Equipamentos e filas vêm do cadastro central; só ativos são aceitos.
    """
    maquina = equipamentos.get(str(nome_maquina).strip())
    if not maquina:
        raise ValueError('Selecione uma máquina cadastrada e ativa.')
    if maquina['tipo'] not in (str(tipo).upper(), 'AMBOS'):
        raise ValueError(f"A máquina {maquina['nome']} não está habilitada para {tipo}.")
    if not str(nome_fila).strip():
        raise ValueError(f"Escolha uma fila para a máquina {maquina['nome']}.")
    filas = filas_por_equipamento.get(maquina['id'], {})
    if str(nome_fila).strip() not in filas:
        raise ValueError(f"A fila escolhida não está ativa em {maquina['nome']}.")
    return {'maquina': maquina.copy(), 'fila': str(nome_fila).strip()}


class DPrintJanelaResumoPerdas(tk.Toplevel):
    """Resumo restrito. Apenas SQL agregado; nada e carregado ao abrir."""
    PERIODOS = ('Ultimos 30 dias', 'Mes anterior', 'Ultimos 3 meses (90 dias)',
                'Mes atual', 'Personalizado')

    def __init__(self, parent, repositorio, cadastro):
        super().__init__(parent)
        self.withdraw()
        self.repositorio = repositorio
        self.cadastro = cadastro
        self.title('DPrint - Relatorio de perdas (acesso restrito)')
        self.geometry('940x590')
        self.minsize(760, 500)
        self.transient(parent.winfo_toplevel())
        self.periodo = tk.StringVar(value='Ultimos 30 dias')
        self.inicio = tk.StringVar()
        self.fim = tk.StringVar()
        self.setor = tk.StringVar()
        self.operador = tk.StringVar()
        self.tipo = tk.StringVar(value='Todos')
        self.status = tk.StringVar(value='Selecione o periodo e clique em Buscar.')
        self.total = tk.StringVar(value='Nenhuma consulta realizada.')
        self._buscando = False
        self._montar()
        self._carregar_filtros()
        self._atualizar_periodo()
        gprint_centralizar_janela(self, parent, 940, 590)
        self.grab_set()
        self.focus_set()

    @staticmethod
    def intervalo_periodo(nome, hoje=None):
        """Periodos prontos; datas inclusivas com inicio/fim do calendario."""
        hoje = hoje or date.today()
        if nome == 'Ultimos 30 dias':
            return hoje - timedelta(days=29), hoje
        if nome == 'Mes anterior':
            primeiro_atual = hoje.replace(day=1)
            ultimo_anterior = primeiro_atual - timedelta(days=1)
            return ultimo_anterior.replace(day=1), ultimo_anterior
        if nome == 'Ultimos 3 meses (90 dias)':
            return hoje - timedelta(days=89), hoje
        if nome == 'Mes atual':
            return hoje.replace(day=1), hoje
        raise ValueError('Selecione um periodo valido.')

    def _montar(self):
        base = ttk.Frame(self, padding=14)
        base.pack(fill='both', expand=True)
        ttk.Label(base, text='Resumo de perdas e retrabalhos',
                  font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0, 8))
        ttk.Label(base, text='Dados do refazer.db central. Somente consulta; nenhum registro e alterado.',
                  bootstyle=SECONDARY).pack(anchor='w', pady=(0, 10))
        filtros = ttk.LabelFrame(base, text='Filtros', padding=10)
        filtros.pack(fill='x')
        for col in range(6):
            filtros.columnconfigure(col, weight=1)
        ttk.Label(filtros, text='Periodo').grid(row=0, column=0, sticky='w')
        self.combo_periodo = ttk.Combobox(filtros, state='readonly',
                                          values=self.PERIODOS, textvariable=self.periodo)
        self.combo_periodo.grid(row=1, column=0, columnspan=2, sticky='ew', padx=(0, 10))
        self.combo_periodo.bind('<<ComboboxSelected>>', lambda _event: self._atualizar_periodo())
        ttk.Label(filtros, text='Inicio (DD/MM/AAAA)').grid(row=0, column=2, sticky='w')
        self.entrada_inicio = ttk.Entry(filtros, textvariable=self.inicio)
        self.entrada_inicio.grid(row=1, column=2, sticky='ew', padx=(0, 10))
        ttk.Label(filtros, text='Fim (DD/MM/AAAA)').grid(row=0, column=3, sticky='w')
        self.entrada_fim = ttk.Entry(filtros, textvariable=self.fim)
        self.entrada_fim.grid(row=1, column=3, sticky='ew', padx=(0, 10))
        ttk.Button(filtros, text='Buscar', command=self.buscar,
                   bootstyle=PRIMARY).grid(row=1, column=4, columnspan=2, sticky='ew')
        ttk.Label(filtros, text='Tipo').grid(row=2, column=0, sticky='w', pady=(9, 0))
        ttk.Combobox(filtros, state='readonly', textvariable=self.tipo,
                     values=('Todos', 'CAPA', 'MIOLO')).grid(row=3, column=0, columnspan=2,
                                                             sticky='ew', padx=(0, 10))
        ttk.Label(filtros, text='Setor (opcional)').grid(row=2, column=2, sticky='w', pady=(9, 0))
        self.combo_setor = ttk.Combobox(filtros, textvariable=self.setor, values=('',), state='readonly')
        self.combo_setor.grid(row=3, column=2, columnspan=2, sticky='ew', padx=(0, 10))
        ttk.Label(filtros, text='Operador (opcional)').grid(row=2, column=4, sticky='w', pady=(9, 0))
        self.combo_operador = ttk.Combobox(filtros, textvariable=self.operador, values=('',), state='readonly')
        self.combo_operador.grid(row=3, column=4, columnspan=2, sticky='ew')
        ttk.Label(base, textvariable=self.total, font=('Segoe UI', 11, 'bold')).pack(
            anchor='w', pady=(14, 6))
        painel = ttk.Frame(base)
        painel.pack(fill='both', expand=True)
        painel.rowconfigure(0, weight=1)
        painel.columnconfigure(0, weight=1)
        cols = ('setor', 'arquivos', 'unidades', 'montados', 'enviados', 'falhas')
        self.tabela = ttk.Treeview(painel, columns=cols, show='headings', selectmode='none')
        for col, label, width in [
            ('setor','Setor',210),('arquivos','Arquivos',100),
            ('unidades','Unidades',100),('montados','Preparados',100),
            ('enviados','Envios LPR',110),('falhas','Falhas LPR',110)]:
            self.tabela.heading(col, text=label)
            self.tabela.column(col, width=width, anchor='w' if col=='setor' else 'center',
                               stretch=True)
        self.tabela.grid(row=0, column=0, sticky='nsew')
        rolagem = ttk.Scrollbar(painel, orient='vertical', command=self.tabela.yview)
        rolagem.grid(row=0, column=1, sticky='ns')
        self.tabela.configure(yscrollcommand=rolagem.set)
        rodape = ttk.Frame(base)
        rodape.pack(fill='x', pady=(9, 0))
        ttk.Label(rodape, textvariable=self.status, bootstyle=SECONDARY).pack(side='left')
        ttk.Button(rodape, text='Fechar', command=self.destroy).pack(side='right')

    def _carregar_filtros(self):
        def consultar():
            setores, operadores = [], []
            try:
                setores, operadores = self.repositorio.opcoes_historicas_perdas()
            except (OSError, sqlite3.Error) as exc:
                logging.warning('Refazer: opções do histórico indisponíveis: %s', exc)
            for buscar, nomes in (
                (self.cadastro.listar_setores, setores), (self.cadastro.listar_operadores, operadores)
            ):
                try:
                    nomes.extend(r['nome'] for r in buscar(incluir_inativos=True))
                except DPrintCadastroErro as exc:
                    logging.warning('Refazer: opções do cadastro indisponíveis: %s', exc)
            try:
                self.after(0, self._aplicar_filtros, setores, operadores)
            except (RuntimeError, tk.TclError):
                pass
        threading.Thread(target=consultar, daemon=True).start()

    def _aplicar_filtros(self, setores, operadores):
        if self.winfo_exists():
            for combo, nomes in ((self.combo_setor, setores), (self.combo_operador, operadores)):
                opcoes = {nome.strip().casefold(): nome.strip() for nome in nomes if nome.strip()}
                combo.configure(values=('', *sorted(opcoes.values(), key=str.casefold)))

    def _atualizar_periodo(self):
        personalizado = self.periodo.get() == 'Personalizado'
        if not personalizado:
            inicio, fim = self.intervalo_periodo(self.periodo.get())
            self.inicio.set(inicio.strftime('%d/%m/%Y'))
            self.fim.set(fim.strftime('%d/%m/%Y'))
        self.entrada_inicio.configure(state='normal' if personalizado else 'readonly')
        self.entrada_fim.configure(state='normal' if personalizado else 'readonly')

    def buscar(self):
        if self._buscando:
            return
        try:
            inicio = datetime.strptime(self.inicio.get().strip(), '%d/%m/%Y').date()
            fim = datetime.strptime(self.fim.get().strip(), '%d/%m/%Y').date()
            if inicio > fim:
                raise ValueError('A data inicial deve ser anterior ou igual a data final.')
            if fim > date.today():
                raise ValueError('O fim do periodo nao pode estar no futuro.')
        except ValueError as exc:
            messagebox.showwarning('DPrint - Periodo invalido',
                'Informe datas validas em DD/MM/AAAA.\n' + str(exc), parent=self)
            return
        self._buscando = True
        self.status.set('Consultando o banco central...')
        periodo_texto = f'{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}'
        setor, operador, tipo = self.setor.get(), self.operador.get(), self.tipo.get()

        def tarefa():
            try:
                linhas = self.repositorio.resumo_entre_datas(inicio, fim, setor, operador, tipo)
                erro = None
            except Exception as exc:
                linhas, erro = [], exc
            try:
                self.after(0, lambda: self._concluir_busca(linhas, erro, periodo_texto))
            except (tk.TclError, RuntimeError):
                pass
        threading.Thread(target=tarefa, daemon=True).start()

    def _concluir_busca(self, linhas, erro, periodo):
        if not self.winfo_exists():
            return
        self._buscando = False
        if erro is not None:
            self.status.set('Consulta nao concluida.')
            messagebox.showwarning('DPrint - Relatorio de perdas',
                'Nao foi possivel consultar o banco de retrabalhos. '
                'Verifique a pasta producao e, se necessario, informe o Guilherme.',
                parent=self)
            logging.warning('Refazer: falha na consulta de perdas: %s', erro)
            return
        antigos = self.tabela.get_children()
        if antigos:
            self.tabela.delete(*antigos)
        for setor, arquivos, unidades, enviados, falhas, montados in linhas:
            self.tabela.insert('', 'end', values=(setor or 'Nao informado',
                arquivos, unidades, montados, enviados, falhas))
        arquivos = sum(int(r[1] or 0) for r in linhas)
        unidades = sum(int(r[2] or 0) for r in linhas)
        montados = sum(int(r[5] or 0) for r in linhas)
        enviados = sum(int(r[3] or 0) for r in linhas)
        falhas = sum(int(r[4] or 0) for r in linhas)
        self.total.set(f'{periodo}  |  {arquivos} arquivos  |  {unidades} unidades de retrabalho')
        self.status.set(f'PDFs preparados: {montados}   |   Envios LPR aceitos: {enviados}   |   Falhas: {falhas}')


def gprint_clientes_das_pastas(pastas):
    candidatos = []
    avisos = []
    for pasta in pastas:
        caminho = pasta['caminho']
        if not caminho:
            continue
        modo = pasta['modo']
        try:
            if modo in ('clientes', 'clientes_pdf'):
                modo_lotes = 'pdf' if modo == 'clientes_pdf' else 'planilha'
                with os.scandir(caminho) as entradas:
                    clientes = sorted(
                        ((e.name, e.path) for e in entradas if e.is_dir()),
                        key=lambda item: item[0].casefold())
                candidatos.extend((nome, local, modo_lotes, pasta, False) for nome, local in clientes)
            else:
                # Verifica o acesso sem carregar todos os lotes antecipadamente.
                with os.scandir(caminho):
                    pass
                candidatos.append((pasta['nome'], caminho, modo, pasta, True))
        except OSError as erro:
            avisos.append(f"{pasta['nome']} ({caminho}): {erro}")

    diretos = {nome.casefold() for nome, _, _, _, direto in candidatos if direto}
    destinos = {}
    rotulos = set()
    for nome, caminho, modo, pasta, direto in candidatos:
        rotulo = nome
        if rotulo.casefold() in rotulos or (not direto and rotulo.casefold() in diretos):
            rotulo = f"{nome} — {pasta['nome']}"
        while rotulo.casefold() in rotulos or (not direto and rotulo.casefold() in diretos):
            rotulo += f" [{pasta['slot'] + 1}]"
        rotulos.add(rotulo.casefold())
        destinos[rotulo] = (caminho, modo)
    return destinos, avisos


def gprint_montagem_individual(aba_montagem, app):
    root = app.root
    import sys
    import time
    from contextlib import ExitStack, contextmanager
    from dataclasses import asdict
    from datetime import date
    import pymupdf as fitz
    import os
    import glob
    import math
    import shutil
    import subprocess
    import tempfile
    import re
    import json
    import unicodedata
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox, colorchooser
    from dataclasses import dataclass, replace
    from contextlib import nullcontext

    try:
        from tkinterdnd2 import DND_FILES, TkinterDnD
    except ImportError:
        DND_FILES = None
        TkinterDnD = None
    MM = 2.8355
    PT_POR_MM = 72 / 25.4
    LIMITES_CORTE = {"traco_var": (1, 3, 1), "recuo_var": (0, 3, 0.5), "espessura_var": (0.25, 1, 0.25)}
    MARGEM_BRANCA_AUTO_PADRAO_MM = 5.0
    FORMATOS_CAPA_GRANDES = {"32x60": (600, 320), "32x66": (660, 320)}
    PAPER_SIZES = {
        "A4": (210, 297),
        "A3": (297, 420),
        "A5": (148, 210),
        "22x32": (320, 220),
        "24x32": (320, 240),
        "24x33": (330, 240),
        "25x36": (360, 250),
        "32x45": (450, 320),
        **FORMATOS_CAPA_GRANDES,
    }

    FORMATO_AMOSTRA_PADRAO = "14×21"
    FORMATOS_AMOSTRA = {
        "11×16": (110, 160),
        "14×21": (140, 210),
        "16×23": (160, 230),
        "14×24": (140, 240),
        **{nome: PAPER_SIZES[nome] for nome in ("A4", "A5", "A3")},
        "Cartão 90×50": (90, 50),
    }

    EXTENSOES_FOTO = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp")
    EXTENSOES_ENTRADA = (".pdf", *EXTENSOES_FOTO)
    FILTROS_ENTRADA = [
        ("PDF e imagens", tuple("*" + ext for ext in EXTENSOES_ENTRADA)),
        ("Imagens", tuple("*" + ext for ext in EXTENSOES_FOTO)),
        ("PDF", "*.pdf"),
    ]


    def abrir_documento_entrada(caminho):
        if os.path.splitext(caminho)[1].lower() not in EXTENSOES_FOTO:
            return fitz.open(caminho)
        with fitz.open(caminho) as imagem:
            return fitz.open("pdf", imagem.convert_to_pdf())


    def inserir_recorte_pdf_espelhado(origem, saida, recorte, destino, rotate=0,
                                      flip_horizontal=False, flip_vertical=False):
        """Copia conteúdo PDF vetorial e reflete a matriz, sem rasterizar as cores."""
        primeiro_novo = saida.parent.xref_length()
        saida.show_pdf_page(
            destino,
            origem.parent,
            origem.number,
            clip=recorte,
            rotate=rotate % 360,
            overlay=True,
        )

        novos = [
            item for item in saida.get_xobjects()
            if len(item) >= 4 and item[2] == 0 and item[0] >= primeiro_novo
        ]
        if not novos:
            raise RuntimeError("Não foi possível localizar o recorte vetorial da sangria.")

        xref = novos[-1][0]
        tipo, matriz_txt = saida.parent.xref_get_key(xref, "Matrix")
        numeros = [float(n) for n in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", matriz_txt)]
        if tipo != "array" or len(numeros) != 6:
            raise RuntimeError("A matriz do recorte vetorial está em formato inesperado.")

        a, b, c, d, e, f = numeros
        if flip_horizontal:
            # Reflexão no eixo vertical central do retângulo de destino.
            a, c, e = -a, -c, destino.x0 + destino.x1 - e
        if flip_vertical:
            # Reflexão no eixo horizontal central; converte Y da página para PDF.
            b, d, f = -b, -d, 2 * saida.rect.height - destino.y0 - destino.y1 - f

        matriz = "[{} {} {} {} {} {}]".format(*(f"{v:.10g}" for v in (a, b, c, d, e, f)))
        saida.parent.xref_set_key(xref, "Matrix", matriz)



    def sufixo_montagem(montagem):
        """Gera um sufixo simples e seguro a partir do nome da montagem."""
        texto = unicodedata.normalize("NFKD", montagem).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-zA-Z0-9]+", "_", texto).strip("_").lower()


    def adicionar_identificacao_gprint(pendentes, page, destino, texto, rotacao=0):
        """Agenda a identificação para ser desenhada acima da sangria."""
        if not texto:
            return

        pendentes.append(
            (page.number, (destino.x0, destino.y0, destino.x1, destino.y1), texto, rotacao)
        )


    def desenhar_identificacao_gprint(page, destino, texto, rotacao=0):
        """Desenha a identificação pequena junto à arte, no topo da pilha."""

        altura_texto = 4 * MM
        offset_pt = 0.5 * MM
        margem_min = 0.5 * MM

        if rotacao == 180:
            y0 = destino.y1 + offset_pt
            y1 = y0 + altura_texto
            if y1 > page.rect.height - margem_min:
                y1 = page.rect.height - margem_min
                y0 = y1 - altura_texto
        else:
            y1 = destino.y0 - offset_pt
            y0 = y1 - altura_texto
            if y0 < margem_min:
                y0 = margem_min
                y1 = y0 + altura_texto

        rect = fitz.Rect(destino.x0, y0, destino.x1, y1)
        page.insert_textbox(
            rect,
            texto,
            fontsize=5,
            fontname="helv",
            align=fitz.TEXT_ALIGN_CENTER,
            rotate=rotacao,
            overlay=True,
        )


    @dataclass(frozen=True)
    class MarcaDagua:
        texto: str
        tamanho: float
        horizontal: str
        vertical: str
        cor: tuple = (0, 0, 0)


    def desenhar_marca_personalizada(page, destino, marca, rotacao, recuo=PT_POR_MM):
        arte = destino & page.rect
        horizontal = ("Esquerda", "Centro", "Direita").index(marca.horizontal)
        vertical = ("Topo", "Meio", "Base").index(marca.vertical)
        if rotacao == 180:
            horizontal, vertical = 2 - horizontal, 2 - vertical

        fonte = fitz.Font("helv")
        medidor = fitz.TextWriter(page.rect)
        limites, fim_texto = medidor.append(fitz.Point(0, 0), marca.texto, font=fonte, fontsize=marca.tamanho)
        girar = fitz.Matrix(rotacao)
        limites = fitz.Rect(min(0, limites.x0), limites.y0, fim_texto.x, limites.y1) * girar
        altura_disponivel = arte.height - 2 * recuo
        largura_disponivel = arte.width - 2 * recuo
        if limites.height > altura_disponivel or limites.width > largura_disponivel:
            raise ValueError("A marca d’água personalizada não cabe na arte. Reduza o texto ou o tamanho da fonte.")

        x = arte.x0 + recuo + (largura_disponivel - limites.width) * horizontal / 2
        y = arte.y0 + recuo + (altura_disponivel - limites.height) * vertical / 2
        origem = fitz.Point(x - limites.x0, y - limites.y0)
        texto_pdf = fitz.TextWriter(page.rect)
        texto_pdf.append(origem, marca.texto, font=fonte, fontsize=marca.tamanho)
        texto_pdf.write_text(page, morph=(origem, girar), color=marca.cor, overlay=True)


    def aplicar_identificacoes_gprint(doc_saida, pendentes, personalizada=None):
        """Desenha as identificações após sangrias e marcas de corte."""
        for numero_pagina, coordenadas, texto, rotacao in pendentes:
            if 0 <= numero_pagina < len(doc_saida):
                pagina = doc_saida[numero_pagina]
                destino = fitz.Rect(coordenadas)
                if personalizada is None:
                    desenhar_identificacao_gprint(pagina, destino, texto, rotacao=rotacao)
                else:
                    desenhar_marca_personalizada(pagina, destino, personalizada, rotacao)


    def localizar_ghostscript():
        """Localiza o Ghostscript instalado junto ao DPrint ou no Windows."""
        return dprint_localizar_ghostscript()


    def comprimir_pdf(entrada, saida, resolucao=300):
        """Comprime uma cópia de trabalho do PDF com Ghostscript."""
        gs_path = localizar_ghostscript()
        if not gs_path:
            gs_path = filedialog.askopenfilename(
                title="Selecione o executável do Ghostscript",
                filetypes=[("Ghostscript", "*.exe"), ("Todos os arquivos", "*.*")],
            )
        if not gs_path:
            raise FileNotFoundError("Ghostscript não foi localizado ou selecionado.")

        preset = "/ebook" if resolucao <= 150 else "/prepress"
        comando = [
            gs_path,
            "-sDEVICE=pdfwrite",
            "-dCompatibilityLevel=1.4",
            f"-dPDFSETTINGS={preset}",
            "-dDownsampleColorImages=true",
            "-dDownsampleGrayImages=true",
            "-dDownsampleMonoImages=true",
            f"-dColorImageResolution={resolucao}",
            f"-dGrayImageResolution={resolucao}",
            f"-dMonoImageResolution={resolucao}",
            "-dNOPAUSE",
            "-dQUIET",
            "-dBATCH",
            f"-sOutputFile={saida}",
            entrada,
        ]
        subprocess.run(comando, check=True, capture_output=True, text=True)


    def desenhar_marcas(page, trim, marcas, lado=None):
        """
        Desenha marcas de corte com vão.
        - lado: se 'esquerda', desenha apenas marcas na esquerda; se 'direita', apenas na direita;
                se None, desenha todas.
        """
        tam, gap = marcas.alcance, marcas.recuo
        x0, y0, x1, y1 = trim
        s = page.new_shape()
    
        if lado in (None, 'esquerda'):
            # Canto superior esquerdo
            s.draw_line((x0, y0 - tam), (x0, y0 - gap))
            s.draw_line((x0 - tam, y0), (x0 - gap, y0))
            # Canto inferior esquerdo
            s.draw_line((x0, y1 + tam), (x0, y1 + gap))
            s.draw_line((x0 - tam, y1), (x0 - gap, y1))
    
        if lado in (None, 'direita'):
            # Canto superior direito
            s.draw_line((x1, y0 - tam), (x1, y0 - gap))
            s.draw_line((x1 + tam, y0), (x1 + gap, y0))
            # Canto inferior direito
            s.draw_line((x1, y1 + tam), (x1, y1 + gap))
            s.draw_line((x1 + tam, y1), (x1 + gap, y1))
    
        finalizar_marcas(s, page, marcas)

    def desenhar_marca_central_vertical(page, x, y0, y1, marcas):
        """Desenha uma marca de corte vertical central (superior e inferior)"""
        tam, gap = marcas.alcance, marcas.recuo
        s = page.new_shape()
        # Marca superior (acima)
        s.draw_line((x, y0 - tam), (x, y0 - gap))
        # Marca inferior (abaixo)
        s.draw_line((x, y1 + tam), (x, y1 + gap))
        finalizar_marcas(s, page, marcas)

    def finalizar_marcas(shape, page, marcas):
        if marcas.cortadas is not None:
            caixa = shape.rect
            tolerancia_pt = 0.02
            if (caixa.x0 < -tolerancia_pt or caixa.y0 < -tolerancia_pt
                    or caixa.x1 > page.rect.width + tolerancia_pt
                    or caixa.y1 > page.rect.height + tolerancia_pt):
                marcas.cortadas.add(page.number)
        shape.finish(width=marcas.espessura)
        shape.commit()


    def aplicar_sangria_espelhada_externa(page, nova, trim_original, destino, sangria_pt, bordas, rotate=0, *, larguras_bordas=None):
        """
        Cria a sangria espelhada copiando os vetores e imagens originais do PDF.
        Assim, não renderiza os recortes em RGB/CMYK nem recalcula suas separações.
        """
        mapa_bordas = {
            0:   {'top': 'top', 'bottom': 'bottom', 'left': 'left', 'right': 'right'},
            90:  {'top': 'right', 'bottom': 'left', 'left': 'top', 'right': 'bottom'},
            180: {'top': 'bottom', 'bottom': 'top', 'left': 'right', 'right': 'left'},
            270: {'top': 'left', 'bottom': 'right', 'left': 'bottom', 'right': 'top'}
        }
        mapa = mapa_bordas.get(rotate % 360, mapa_bordas[0])

        larguras = dict.fromkeys(bordas, sangria_pt)
        if larguras_bordas:
            larguras.update(larguras_bordas)

        for borda_dest in bordas:
            medida = larguras[borda_dest]
            borda_orig = mapa[borda_dest]
            if borda_orig == 'top':
                rect = fitz.Rect(trim_original.x0, trim_original.y0,
                                 trim_original.x1, trim_original.y0 + medida)
            elif borda_orig == 'bottom':
                rect = fitz.Rect(trim_original.x0, trim_original.y1 - medida,
                                 trim_original.x1, trim_original.y1)
            elif borda_orig == 'left':
                rect = fitz.Rect(trim_original.x0, trim_original.y0,
                                 trim_original.x0 + medida, trim_original.y1)
            elif borda_orig == 'right':
                rect = fitz.Rect(trim_original.x1 - medida, trim_original.y0,
                                 trim_original.x1, trim_original.y1)
            else:
                continue

            if borda_dest == 'top':
                dest_rect = fitz.Rect(destino.x0, destino.y0 - medida, destino.x1, destino.y0)
                flip_h, flip_v = False, True
            elif borda_dest == 'bottom':
                dest_rect = fitz.Rect(destino.x0, destino.y1, destino.x1, destino.y1 + medida)
                flip_h, flip_v = False, True
            elif borda_dest == 'left':
                dest_rect = fitz.Rect(destino.x0 - medida, destino.y0, destino.x0, destino.y1)
                flip_h, flip_v = True, False
            elif borda_dest == 'right':
                dest_rect = fitz.Rect(destino.x1, destino.y0, destino.x1 + medida, destino.y1)
                flip_h, flip_v = True, False
            else:
                continue

            inserir_recorte_pdf_espelhado(
                page, nova, rect, dest_rect, rotate=rotate,
                flip_horizontal=flip_h, flip_vertical=flip_v,
            )

        cantos = [
            ('top', 'left'),
            ('top', 'right'),
            ('bottom', 'left'),
            ('bottom', 'right')
        ]
        for b1, b2 in cantos:
            if b1 in bordas and b2 in bordas:
                altura, largura = larguras[b1], larguras[b2]
                por_borda_original = {mapa[b1]: altura, mapa[b2]: largura}
                largura_orig = por_borda_original.get('left', por_borda_original.get('right'))
                altura_orig = por_borda_original.get('top', por_borda_original.get('bottom'))
                x0 = trim_original.x0 if 'left' in por_borda_original else trim_original.x1 - largura_orig
                y0 = trim_original.y0 if 'top' in por_borda_original else trim_original.y1 - altura_orig
                rect = fitz.Rect(x0, y0, x0 + largura_orig, y0 + altura_orig)

                x = destino.x0 - largura if b2 == 'left' else destino.x1
                y = destino.y0 - altura if b1 == 'top' else destino.y1
                x1 = destino.x0 if b2 == 'left' else destino.x1 + largura
                y1 = destino.y0 if b1 == 'top' else destino.y1 + altura
                dest_rect = fitz.Rect(x, y, x1, y1)

                inserir_recorte_pdf_espelhado(
                    page, nova, rect, dest_rect, rotate=rotate,
                    flip_horizontal=True, flip_vertical=True,
                )


    def pagina_tem_conteudo(page):
        """Verifica se a página possui algum conteúdo (texto, imagens, vetores)"""
        if page.get_contents():
            return True
        if page.get_text("text").strip():
            return True
        if page.get_images():
            return True
        return False

    BASES_IMPOSICAO = ("Apara ou arte total (MediaBox)", "Apara ou área visível (CropBox)")


    @contextmanager
    def preparar_base_imposicao(doc, base):
        # CropBox limita show_pdf_page mesmo quando o clip solicitado é maior.
        # A alteração é em memória, com restauração inclusive em caso de erro.
        with ExitStack() as restaurar:
            if base == BASES_IMPOSICAO[0]:
                for pagina in doc:
                    if doc.xref_get_key(pagina.xref, "TrimBox")[0] != "null":
                        continue
                    media = pagina.mediabox
                    crop = pagina.cropbox
                    if (crop.x0 == media.x0 and crop.y0 == 0 and
                            crop.width == media.width and crop.height == media.height):
                        continue
                    _, anterior = doc.xref_get_key(pagina.xref, "CropBox")
                    restaurar.callback(doc.xref_set_key, pagina.xref, "CropBox", anterior)
                    doc.xref_set_key(pagina.xref, "CropBox", "["+" ".join(map(str, media))+"]")
            yield


    def obter_area_corte_segura(page, w_ref, h_ref):
        caixa = page.cropbox
        corte = page.trimbox - (caixa.x0, caixa.y0, caixa.x0, caixa.y0)
        if not corte.is_empty:
            return corte
        return fitz.Rect(0, 0, caixa.width or w_ref, caixa.height or h_ref)


    def calcular_y_com_sangria(altura_pt, h, sangria_pt):
        """
        Calcula a posição y de uma página de altura h dentro de uma página de altura altura_pt,
        garantindo que a página fique dentro dos limites com sangria.
        Retorna y (coordenada superior) e um booleano indicando se foi possível aplicar sangria.
        """
        if h + 2 * sangria_pt > altura_pt:
            y_center = (altura_pt - h) / 2
            return y_center, False
        else:
            y_center = (altura_pt - h) / 2
            y_min = sangria_pt
            y_max = altura_pt - h - sangria_pt
            y = max(y_min, min(y_center, y_max))
            return y, True

    @dataclass
    class MarcasCorte:
        alcance: float
        recuo: float
        espessura: float
        cortadas: set | None = None


    PAPEIS_RICOH = {
        "Avena 80": 0.112,
        "Offset 63": 0.078,
        "Offset 75": 0.089,
        "Offset 90": 0.108,
        "Offset 120": 0.143,
        "Couchê 90": 0.081,
        "Couchê Fosco 115": 0.118,
        "Couchê Fosco 150": 0.153,
        "Pólen Natural 80": 0.108,
    }
    ESPESSURAS_PAPEIS = {
        "Océ": {
            **PAPEIS_RICOH,
            "Offset 63": 0.096,
            "Offset 56": 0.074,
            "Couchê Fosco 115": 0.104,
        },
        "Atexco": {"Avena 80": 0.116, "Offset 63": 0.085, "Offset 75": 0.094},
        "Ricoh": PAPEIS_RICOH,
        "Baltoro": PAPEIS_RICOH,
    }
    CAPA_DURA_OFFSET75 = "Capa dura Offset 75 / Océ"
    PONTOS_CAPA_DURA_OFFSET75 = ((158, 11.0), (280, 17.0), (328, 18.0), (672, 35.0))
    PAPEIS_LOMBADA = {
        f"{papel} / {impressora}": espessura
        for impressora, papeis in ESPESSURAS_PAPEIS.items()
        for papel, espessura in papeis.items()
    }
    LOMBADA_MINIMA_MM = 3.0
    ACRESCIMO_LOMBADA_MM = 1.0


    def calcular_lombada_mm(paginas, papel):
        if paginas <= 0:
            raise ValueError("Informe uma quantidade inteira e positiva de páginas do miolo.")
        if papel == CAPA_DURA_OFFSET75:
            pontos = PONTOS_CAPA_DURA_OFFSET75
            anterior = (0, 0.0)
            for seguinte in pontos:
                if paginas <= seguinte[0]:
                    break
                anterior = seguinte
            else:
                anterior, seguinte = pontos[-2:]
            p1, l1 = anterior
            p2, l2 = seguinte
            base = l1 + (paginas - p1) * (l2 - l1) / (p2 - p1)
        else:
            base = paginas / 2 * PAPEIS_LOMBADA[papel]
        return max(base + ACRESCIMO_LOMBADA_MM, LOMBADA_MINIMA_MM)


    @dataclass
    class Capa:
        lombada: float
        orelha_esquerda: float
        orelha_direita: float
        marcas_de_dobra: bool
        formato_livro: tuple[float, float] | None = None
        ajustes_apara: dict[int, tuple[float, float]] | None = None

        @property
        def formato_aberto(self):
            if self.formato_livro is None:
                return None
            largura, altura = self.formato_livro
            return 2 * largura + self.lombada + self.orelha_esquerda + self.orelha_direita, altura

        def vincos(self, apara):
            painel = (apara.width - self.lombada - self.orelha_esquerda - self.orelha_direita) / 2
            if self.formato_livro:
                painel = self.formato_livro[0]
            if painel <= 0:
                raise ValueError("A lombada e as orelhas precisam caber na largura da apara, com espaço para a capa e a contracapa.")
            limite_esquerdo = apara.x0 + self.orelha_esquerda
            limite_direito = apara.x1 - self.orelha_direita
            vincos = []
            if self.orelha_esquerda:
                vincos.append(("orelha", limite_esquerdo))
            inicio_lombada = limite_esquerdo + painel
            vincos.extend((("lombada", inicio_lombada), ("lombada", inicio_lombada + self.lombada)))
            if self.orelha_direita:
                vincos.append(("orelha", limite_direito))
            return vincos


    def obter_area_capa(pagina):
        """Retorna a apara em coordenadas da página sem rotação."""
        caixa = pagina.cropbox
        recuo = (caixa.x0, caixa.y0, caixa.x0, caixa.y0)
        corte = pagina.trimbox - recuo
        area_visivel = fitz.Rect(0, 0, caixa.width, caixa.height)
        if corte.is_empty or not area_visivel.contains(corte):
            raise ValueError(f"Página {pagina.number + 1}: a apara da capa precisa estar dentro da área visível do PDF.")
        return corte


    def apara_visual_capa(pagina, capa, origem=None):
        """Encaixa o formato aberto no PDF em coordenadas da arte exibida."""
        if capa.formato_livro is None:
            return obter_area_capa(pagina) * pagina.rotation_matrix

        largura, altura = capa.formato_aberto
        visivel = pagina.rect
        if largura > visivel.width + 0.02 or altura > visivel.height + 0.02:
            formato = f"{largura / PT_POR_MM:.2f} × {altura / PT_POR_MM:.2f} mm".replace(".", ",")
            raise ValueError(f"Página {pagina.number + 1}: a apara de {formato} não cabe na área visível da arte. "
                             "Confira as medidas do livro, da lombada e das orelhas.")

        if origem is None:
            try:
                referencia = obter_area_capa(pagina) * pagina.rotation_matrix
            except ValueError:
                referencia = visivel
            origem = ((referencia.x0 + referencia.x1 - largura) / 2,
                      (referencia.y0 + referencia.y1 - altura) / 2)

        x = max(visivel.x0, min(origem[0], visivel.x1 - largura))
        y = max(visivel.y0, min(origem[1], visivel.y1 - altura))
        return fitz.Rect(x, y, min(x + largura, visivel.x1), min(y + altura, visivel.y1))


    @dataclass
    class OpcoesMontagem:
        montagem: str
        largura: float | None
        altura: float | None
        margem_auto: float
        espaco: float
        sangria: float
        marcas: MarcasCorte | None
        identificacao: bool
        alinhamento_x: str = "Original"
        alinhamento_y: str = "Original"
        deslocamento_x: float = 0
        deslocamento_y: float = 0
        capa: Capa | None = None
        marcas_externas: bool = True
        marca_personalizada: MarcaDagua | None = None
        orientacao: str = "Do PDF"
        girar_cartao: bool = False
        base_imposicao: str = BASES_IMPOSICAO[0]
        giro: float = 0
        manter_tamanho_original: bool = True


    MONTAGEM_CAPA = "Capa"
    MONTAGENS_SIMPLES = ("1 na folha", "2 na folha", "2 na folha (↑/↓)")
    MONTAGEM_SEQUENCIAL = "2 na folha (Step and Repeat)"
    GRADES = ("4 na folha", "Cartão")
    ORIENTACOES = ("Do PDF", "Retrato", "Paisagem")
    MONTAGENS_COM_ESPACO = (*GRADES, *MONTAGENS_SIMPLES[1:], MONTAGEM_SEQUENCIAL)
    MONTAGEM_DESLOCADA = "Corta-empilha deslocado (↑/↓)"
    MARGEM_DESLOCADA_PT = 7 * MM
    MONTAGENS_DUPLEX = ("Corta-empilha (↑/↓)", MONTAGEM_DESLOCADA, MONTAGEM_SEQUENCIAL)
    ORDEM_MONTAGENS = (
        *MONTAGENS_SIMPLES, MONTAGEM_SEQUENCIAL, GRADES[0],
        "Corta-empilha (↑/↑)", MONTAGENS_DUPLEX[0], MONTAGEM_DESLOCADA,
        "Grampo", MONTAGEM_CAPA, GRADES[1],
    )
    MONTAGENS_ANTIGAS = {
        "2 na folha (sequencial frente e verso)": MONTAGEM_SEQUENCIAL,
        "corta-empilha (↑/↑)": "Corta-empilha (↑/↑)",
        "corta-empilha (↑/↓)": MONTAGENS_DUPLEX[0],
        "corta-empilha deslocado (↑/↓)": MONTAGEM_DESLOCADA,
        "grampo": "Grampo",
        "2 na folha (cima/baixo)": MONTAGENS_SIMPLES[2],
        "corta-empilha (cima)": "Corta-empilha (↑/↑)",
        "corta-empilha (cima/baixo)": MONTAGENS_DUPLEX[0],
        "corta-empilha deslocado (cima/baixo)": MONTAGEM_DESLOCADA,
    }


    def contar_faces(montagem, total):
        if montagem in (*MONTAGENS_SIMPLES, *GRADES) or montagem == MONTAGEM_CAPA:
            return total
        if montagem in MONTAGENS_DUPLEX:
            return 2 * ((total + 3) // 4)
        return (total + 1) // 2


    def calcular_sangria_no_vao(esquerda, direita, sangria):
        """Limita cada faixa à metade do espaço entre as aparas."""
        return min(sangria, max(0, direita.x0 - esquerda.x1) / 2)


    def ajustar_eixo(inicio, fim, limite, alinhamento, sangria, marcas):
        if alinhamento == "Original":
            ajuste = 0
        else:
            margem_marcas = max(sangria, marcas)
            margem = margem_marcas if fim - inicio + 2 * margem_marcas <= limite else sangria
            if alinhamento in ("Esquerda", "Topo"):
                ajuste = margem - inicio
            elif alinhamento in ("Direita", "Base"):
                ajuste = limite - margem - fim
            else:
                ajuste = (limite - inicio - fim) / 2
        return ajuste


    def resumo_deslocamento(opcoes, aplicado, areas, folha):
        texto = ""
        if aplicado is not None and (opcoes.deslocamento_x or opcoes.deslocamento_y):
            x, y = aplicado
            texto = f"\nDeslocamento aplicado: X {x / MM:+.2f} / Y {y / MM:+.2f} mm".replace(".", ",")
        if any(r.x0 < -0.02 or r.y0 < -0.02 or r.x1 > folha.x1 + 0.02
               or r.y1 > folha.y1 + 0.02 for r in areas):
            texto += "\nA arte que ultrapassa a folha será recortada."
        return texto


    def definir_caixa_folha(pagina, area, sangria=False):
        # A MediaBox gravada pelo PDF pode diferir da dimensão calculada por milésimos de ponto.
        caixa = fitz.Rect(area) & pagina.mediabox
        if caixa.is_empty:
            return
        gravar = pagina.set_bleedbox if sangria else pagina.set_trimbox
        try:
            gravar(caixa)
        except ValueError:
            epsilon = 0.002
            limite = pagina.mediabox + (epsilon, epsilon, -epsilon, -epsilon)
            gravar(caixa & limite)


    def orientar_folha(largura, altura, orientacao):
        if orientacao == "Retrato":
            return min(largura, altura), max(largura, altura)
        if orientacao == "Paisagem":
            return max(largura, altura), min(largura, altura)
        return largura, altura


    def resumo_cartoes(areas):
        colunas = len({round(area.x0, 3) for area in areas})
        linhas = len(areas) // colunas
        quantidade = len(areas)
        pecas = "cartão" if quantidade == 1 else "cartões"
        return f"{quantidade} {pecas} por folha (grade {colunas} × {linhas})"


    def capacidade_grade(util_x, util_y, largura, altura, vao):
        return (max(0, math.floor((util_x + vao + 0.01)/(largura + vao))),
                max(0, math.floor((util_y + vao + 0.01)/(altura + vao))))


    def montar_grade(doc, out, op, face, progresso, aparas, posicoes):
        vao, sangria = op.espaco, op.sangria
        margem = max(sangria, op.marcas.alcance if op.marcas else 0)
        for idx in range(len(doc)) if face is None else (face,):
            pagina = doc[idx]
            origem = obter_area_corte_segura(pagina, pagina.rect.width, pagina.rect.height)
            w, h = origem.width, origem.height
            largura, altura = op.largura, op.altura
            if largura is None:
                if op.montagem == GRADES[0]:
                    borda = max(margem, op.margem_auto + sangria)
                    largura, altura = 2*w + vao + 2*borda, 2*h + vao + 2*borda
                else:
                    largura, altura = (v * MM for v in PAPER_SIZES["32x45"])
            largura, altura = orientar_folha(largura, altura, op.orientacao)
            util_x, util_y = largura - 2*margem, altura - 2*margem
            cols, linhas = capacidade_grade(util_x, util_y, w, h, vao)
            c2, l2 = capacidade_grade(util_x, util_y, h, w, vao)
            girar = (op.girar_cartao and c2*l2 > cols*linhas if op.montagem == GRADES[1]
                     else min(cols, linhas) < 2 and min(c2, l2) >= 2)
            if girar:
                w, h = h, w
                cols, linhas = c2, l2
            if op.montagem == GRADES[0]:
                if min(cols, linhas) < 2:
                    raise ValueError("Quatro peças em tamanho real não cabem. Aumente a folha ou reduza o vão.")
                cols = linhas = 2
            if not cols or not linhas:
                raise ValueError("0 cartões por folha. Escolha outra orientação ou uma folha maior.")
            bw, bh = cols*w + (cols-1)*vao, linhas*h + (linhas-1)*vao
            x, y = (largura-bw)/2, (altura-bh)/2
            dx = ajustar_eixo(x, x+bw, largura, op.alinhamento_x, sangria, margem) + op.deslocamento_x
            dy = ajustar_eixo(y, y+bh, altura, op.alinhamento_y, sangria, margem) + op.deslocamento_y
            folha = out.new_page(width=largura,height=altura)
            areas = []
            caixa_sangria = fitz.Rect()
            # Monte a peça com sangria uma vez. Cada repetição referencia o mesmo objeto PDF.
            with fitz.open() as normal, fitz.open() as modelo:
                base = normal.new_page(width=w,height=h)
                existe = pagina_tem_conteudo(pagina)
                if existe:
                    base.show_pdf_page(base.rect,doc,idx,clip=origem,rotate=90 if girar else 0)
                tile = modelo.new_page(width=w+2*sangria,height=h+2*sangria)
                centro = fitz.Rect(sangria,sangria,sangria+w,sangria+h)
                if existe:
                    tile.show_pdf_page(centro,normal,0)
                    if sangria:
                        aplicar_sangria_espelhada_externa(base,tile,base.rect,centro,sangria,["left","right","top","bottom"])
                for linha in range(linhas):
                    for col in range(cols):
                        px, py = x+dx+col*(w+vao), y+dy+linha*(h+vao)
                        area = fitz.Rect(px,py,px+w,py+h)
                        areas.append(area)
                        interno = min(vao/2,sangria)
                        bordas = (-(interno if col else sangria), -(interno if linha else sangria),
                                  interno if col+1<cols else sangria, interno if linha+1<linhas else sangria)
                        if existe:
                            destino = area + bordas
                            folha.show_pdf_page(destino, modelo, 0, clip=centro+bordas)
                            caixa_sangria |= destino & folha.rect
            if op.marcas:
                shape = folha.new_shape()
                for xx in sorted({v for r in areas for v in (r.x0,r.x1)}):
                    for yy, sinal in ((areas[0].y0,-1),(areas[-1].y1,1)):
                        shape.draw_line((xx, yy+sinal*op.marcas.recuo),(xx, yy+sinal*op.marcas.alcance))
                for yy in sorted({v for r in areas for v in (r.y0,r.y1)}):
                    for xx, sinal in ((areas[0].x0,-1),(areas[-1].x1,1)):
                        shape.draw_line((xx+sinal*op.marcas.recuo, yy),(xx+sinal*op.marcas.alcance, yy))
                shape.finish(width=op.marcas.espessura)
                shape.commit()
            definir_caixa_folha(folha, areas[0])
            if sangria and not caixa_sangria.is_empty:
                definir_caixa_folha(folha, caixa_sangria, sangria=True)
            if aparas is not None:
                aparas[folha.number] = areas
            if posicoes is not None:
                posicoes[folha.number] = (op.deslocamento_x, op.deslocamento_y)
            if progresso:
                progresso(idx+1)


    def montar_documento(doc, out, nome, opcoes, face=None, progresso=None, aparas=None, posicoes=None):
        with preparar_base_imposicao(doc, opcoes.base_imposicao):
            return montar_com_base_preparada(doc,out,nome,opcoes,face,progresso,aparas,posicoes)


    def escala_para_folha(doc, opcoes):
        largura, altura = orientar_folha(opcoes.largura, opcoes.altura, opcoes.orientacao)
        montagem = opcoes.montagem
        colunas = 1 if montagem in ("1 na folha", MONTAGEM_CAPA, GRADES[1]) else 2
        linhas = 2 if montagem == GRADES[0] else 1
        vao = opcoes.espaco
        margem = max(opcoes.sangria, opcoes.marcas.alcance if opcoes.marcas else 0)
        util_x = (largura - 2*margem - (colunas-1)*vao)/colunas
        util_y = (altura - 2*margem - (linhas-1)*vao)/linhas
        if montagem == MONTAGEM_DESLOCADA:
            util_y -= 2*MARGEM_DESLOCADA_PT
        if min(util_x, util_y) <= 0:
            raise ValueError("A folha precisa ter espaço para a arte, a sangria, as marcas e o vão.")
        escala = math.inf
        for pagina in doc:
            if opcoes.capa:
                origem = apara_visual_capa(pagina, opcoes.capa,
                                           (opcoes.capa.ajustes_apara or {}).get(pagina.number))
            else:
                origem = obter_area_corte_segura(pagina, pagina.cropbox.width, pagina.cropbox.height)
                if montagem == "1 na folha":
                    origem *= pagina.rotation_matrix
            fator = min(util_x/origem.width, util_y/origem.height)
            if montagem == GRADES[1]:
                dimensoes = [(origem.width, origem.height)]
                if opcoes.girar_cartao:
                    dimensoes.append((origem.height, origem.width))
                candidatas = []
                for w, h in dimensoes:
                    colunas_cartao, linhas_cartao = capacidade_grade(util_x, util_y, w, h, vao)
                    quantidade = colunas_cartao * linhas_cartao
                    c, l = (colunas_cartao, linhas_cartao) if quantidade else (1, 1)
                    limite = min((util_x - (c-1)*vao)/(c*w), (util_y - (l-1)*vao)/(l*h))
                    candidatas.append((quantidade, limite))
                _, fator = max(candidatas)
            elif montagem == GRADES[0]:
                fator = max(fator, min(util_x/origem.height, util_y/origem.width))
            escala = min(escala, fator)
        return escala*(1 - 1e-7) if math.isfinite(escala) else 1.0


    def copiar_arte_redimensionada(doc, destino, escala):
        matriz = fitz.Matrix(escala, escala)
        for pagina in doc:
            rotacao = pagina.rotation
            corte = obter_area_corte_segura(pagina, pagina.cropbox.width, pagina.cropbox.height)
            nova = destino.new_page(width=pagina.cropbox.width*escala, height=pagina.cropbox.height*escala)
            if pagina_tem_conteudo(pagina):
                if rotacao:
                    pagina.set_rotation(0)
                try:
                    nova.show_pdf_page(nova.rect, doc, pagina.number)
                finally:
                    if rotacao:
                        pagina.set_rotation(rotacao)
            definir_caixa_folha(nova, corte * matriz)
            nova.set_rotation(rotacao)


    def capa_redimensionada(capa, escala):
        if capa is None:
            return None
        formato = tuple(v*escala for v in capa.formato_livro) if capa.formato_livro else None
        ajustes = {i: (x*escala, y*escala) for i, (x, y) in (capa.ajustes_apara or {}).items()}
        return replace(capa, lombada=capa.lombada*escala, orelha_esquerda=capa.orelha_esquerda*escala,
                       orelha_direita=capa.orelha_direita*escala, formato_livro=formato, ajustes_apara=ajustes)


    def montar_com_base_preparada(doc, out, nome, opcoes, face, progresso, aparas, posicoes):
        """Monta todas as faces ou apenas a iteração necessária para a prévia."""
        if opcoes.giro % 90:
            with fitz.open() as tmp:
                base = replace(opcoes, giro=0, deslocamento_x=0, deslocamento_y=0)
                montar_com_base_preparada(doc,tmp,nome,base,face,progresso,aparas,posicoes)
                for i, original in enumerate(tmp):
                    rotacao = fitz.Matrix(opcoes.giro)
                    caixa = original.rect * rotacao
                    automatica = opcoes.largura is None
                    w,h = (caixa.width,caixa.height) if automatica else (original.rect.width,original.rect.height)
                    tx,ty = (w-caixa.width)/2-caixa.x0,(h-caixa.height)/2-caixa.y0
                    tx += opcoes.deslocamento_x
                    ty += opcoes.deslocamento_y
                    matriz = rotacao * fitz.Matrix(1,0,0,1,tx,ty)
                    if posicoes is not None:
                        posicoes[i] = (opcoes.deslocamento_x, opcoes.deslocamento_y)
                    pagina = out.new_page(width=w,height=h)
                    if original.get_contents():
                        pagina.show_pdf_page(original.rect*matriz,tmp,i,rotate=-opcoes.giro)
                    definir_caixa_folha(pagina,original.trimbox*matriz)
                    if original.parent.xref_get_key(original.xref, "BleedBox")[0] != "null":
                        definir_caixa_folha(pagina,original.bleedbox*matriz,sangria=True)
                    if aparas is not None:
                        areas, anterior = aparas.get((i, "geometria"), (aparas[i], fitz.Matrix(1, 1)))
                        aparas[i, "geometria"] = (areas, anterior * matriz)
                        aparas[i] = tuple(r * matriz for r in areas)
            return
        if opcoes.giro:
            # Monta no sistema de coordenadas anterior ao giro. Assim o formato
            # fixo da folha, a escala e os deslocamentos finais são preservados.
            giro = opcoes.giro
            larg, alt = opcoes.largura, opcoes.altura
            orientacao = opcoes.orientacao
            if larg is not None:
                larg, alt = orientar_folha(larg, alt, orientacao)
                if giro % 180:
                    larg, alt = alt, larg
                orientacao = "Do PDF"
            elif giro % 180:
                orientacao = {"Paisagem": "Retrato", "Retrato": "Paisagem"}.get(orientacao, orientacao)
            dx, dy = opcoes.deslocamento_x, opcoes.deslocamento_y
            ax, ay = opcoes.alinhamento_x, opcoes.alinhamento_y
            for _ in range(int(giro//90)):
                dx, dy = dy, -dx
                ax, ay = ({"Topo":"Esquerda","Base":"Direita"}.get(ay,ay),
                          {"Esquerda":"Base","Direita":"Topo"}.get(ax,ax))
            base = replace(opcoes, giro=0, largura=larg, altura=alt, orientacao=orientacao,
                           alinhamento_x=ax, alinhamento_y=ay, deslocamento_x=dx, deslocamento_y=dy)
            with fitz.open() as tmp:
                montar_com_base_preparada(doc,tmp,nome,base,face,progresso,aparas,posicoes)
                for i, original in enumerate(tmp):
                    original.set_rotation(giro)
                    matriz = original.rotation_matrix
                    rect = original.rect
                    trim = original.trimbox * matriz
                    bleed = original.bleedbox * matriz
                    original.set_rotation(0)
                    pagina = out.new_page(width=rect.width,height=rect.height)
                    if original.get_contents():
                        pagina.show_pdf_page(rect,tmp,i,rotate=-giro)
                    definir_caixa_folha(pagina,trim)
                    if original.parent.xref_get_key(original.xref, "BleedBox")[0] != "null":
                        definir_caixa_folha(pagina,bleed,sangria=True)
                    if aparas is not None:
                        areas, anterior = aparas.get((i, "geometria"), (aparas[i], fitz.Matrix(1, 1)))
                        aparas[i, "geometria"] = (areas, anterior * matriz)
                        aparas[i] = tuple(r * matriz for r in areas)
                    if posicoes is not None and i in posicoes:
                        x,y = posicoes[i]
                        for _ in range(int(giro//90)):
                            x,y = -y,x
                        posicoes[i] = (x,y)
            return
        if opcoes.largura is not None and not opcoes.manter_tamanho_original:
            escala = escala_para_folha(doc, opcoes)
            if not math.isclose(escala, 1, rel_tol=1e-6):
                capa = capa_redimensionada(opcoes.capa, escala)
                if aparas is not None:
                    aparas["escala"] = escala
                    aparas["capa_ajustada"] = capa
                base = replace(opcoes, capa=capa, manter_tamanho_original=True)
                with fitz.open() as ajustado:
                    copiar_arte_redimensionada(doc, ajustado, escala)
                    return montar_com_base_preparada(ajustado, out, nome, base, face,
                                                     progresso, aparas, posicoes)
        montagem = opcoes.montagem
        if montagem in GRADES:
            return montar_grade(doc, out, opcoes, face, progresso, aparas, posicoes)
        largura_pt, altura_pt = opcoes.largura, opcoes.altura
        espaco_pt, sangria_pt = opcoes.espaco, opcoes.sangria
        marcas = opcoes.marcas
        pendentes = []
        paginas_vazias = []
        faces_por_iteracao = 2 if montagem == MONTAGEM_DESLOCADA else 1
        total_iteracoes = contar_faces(montagem, len(doc)) // faces_por_iteracao
        iteracoes = range(total_iteracoes) if face is None else (face // faces_por_iteracao,)

        def posicionar(pagina, *retangulos):
            eixos = (
                (min(r.x0 for r in retangulos), max(r.x1 for r in retangulos),
                 largura_pt, opcoes.alinhamento_x, opcoes.deslocamento_x),
                (min(r.y0 for r in retangulos), max(r.y1 for r in retangulos),
                 altura_pt, opcoes.alinhamento_y, opcoes.deslocamento_y),
            )
            alcance = marcas.alcance if marcas else 0
            dx, dy = (ajustar_eixo(*eixo[:-1], sangria_pt, alcance) + eixo[-1] for eixo in eixos)
            if posicoes is not None:
                posicoes[pagina.number] = (opcoes.deslocamento_x, opcoes.deslocamento_y)
            # A MediaBox recorta no tamanho da folha. O destino mantém a escala da arte.
            destinos = tuple(r + (dx, dy, dx, dy) for r in retangulos)
            if aparas is not None:
                aparas[pagina.number] = destinos
            return destinos

        # Tamanho de referência (usado quando uma página não existe ou tem dimensões inválidas)
        if len(doc) > 0:
            ref_page = doc[0]
            if ref_page.trimbox and ref_page.trimbox.width > 0 and ref_page.trimbox.height > 0:
                w_ref = ref_page.trimbox.width
                h_ref = ref_page.trimbox.height
            else:
                w_ref = ref_page.rect.width
                h_ref = ref_page.rect.height
            if w_ref <= 0 or h_ref <= 0:
                w_ref, h_ref = 210*MM, 297*MM  # fallback A4
        else:
            w_ref, h_ref = 210*MM, 297*MM

        if largura_pt is None:
            if opcoes.capa and opcoes.capa.formato_livro:
                maior_largura, maior_altura = opcoes.capa.formato_aberto
            else:
                maior_largura = maior_altura = 0
                for pagina in doc:
                    corte = (apara_visual_capa(pagina, opcoes.capa) if opcoes.capa
                             else obter_area_corte_segura(pagina, w_ref, h_ref))
                    if montagem == "1 na folha":
                        corte = corte * pagina.rotation_matrix
                    maior_largura = max(maior_largura, corte.width)
                    maior_altura = max(maior_altura, corte.height)
            # A área branca é externa à sangria real.
            margem_auto_pt = opcoes.margem_auto + sangria_pt
            if opcoes.capa and marcas:
                margem_auto_pt = max(margem_auto_pt, marcas.alcance)

            if montagem in ("1 na folha", MONTAGEM_CAPA):
                largura_pt = maior_largura + 2 * margem_auto_pt
                altura_pt = maior_altura + 2 * margem_auto_pt
            else:
                # As demais imposições posicionam até duas artes lado a lado.
                largura_pt = 2 * maior_largura + espaco_pt + 2 * margem_auto_pt
                altura_pt = maior_altura + 2 * margem_auto_pt

            largura_orientada, altura_orientada = orientar_folha(largura_pt, altura_pt, opcoes.orientacao)
            if largura_orientada != largura_pt:
                # Vire a folha montada inteira para preservar a escala, a sangria e as marcas.
                opcoes_orientadas = replace(opcoes, largura=largura_orientada, altura=altura_orientada,
                                            orientacao="Do PDF", giro=90, manter_tamanho_original=True)
                return montar_com_base_preparada(doc, out, nome, opcoes_orientadas,
                                                 face, progresso, aparas, posicoes)

        largura_pt, altura_pt = orientar_folha(largura_pt, altura_pt, opcoes.orientacao)

        # Processamento
        if montagem == "1 na folha":
            for idx in iteracoes:
                page = doc[idx]
                trim_original = obter_area_corte_segura(page, w_ref, h_ref)
                visual = trim_original * page.rotation_matrix
                w, h = visual.width, visual.height
                if w > largura_pt + 0.02 or h > altura_pt + 0.02:
                    raise ValueError(f"Página {idx+1}: a arte mede {w/PT_POR_MM:.1f} × {h/PT_POR_MM:.1f} mm "
                                     "e não cabe nesta folha. Confira a orientação ou selecione Automático.")

                nova = out.new_page(width=largura_pt, height=altura_pt)

                x = (largura_pt - w) / 2
                if sangria_pt > 0:
                    y, cabe = calcular_y_com_sangria(altura_pt, h, sangria_pt)
                    sangria_aplicar = cabe
                else:
                    y = (altura_pt - h) / 2
                    sangria_aplicar = False

                destino = fitz.Rect(x, y, x + w, y + h)
                destino, = posicionar(nova, destino)

                definir_caixa_folha(nova, destino)
                if pagina_tem_conteudo(page):
                    rotacao = page.rotation
                    if rotacao:
                        page.set_rotation(0)
                    try:
                        nova.show_pdf_page(destino, doc, idx, clip=trim_original, rotate=-rotacao)
                        if sangria_pt > 0 and sangria_aplicar:
                            bleed = destino + (-sangria_pt,-sangria_pt,sangria_pt,sangria_pt)
                            definir_caixa_folha(nova,bleed,sangria=True)
                            aplicar_sangria_espelhada_externa(page,nova,trim_original,destino,sangria_pt,
                                                            bordas=["top","bottom","left","right"],rotate=(-rotacao)%360)
                    finally:
                        if rotacao:
                            page.set_rotation(rotacao)
                    if opcoes.identificacao:
                        adicionar_identificacao_gprint(pendentes,nova,destino,f"{idx+1}/{len(doc)} {nome}")
                else:
                    paginas_vazias.append(str(idx+1))

                if marcas is not None:
                    desenhar_marcas(nova, destino, marcas)

                if progresso is not None:
                    progresso(idx + 1)

        elif montagem == MONTAGEM_CAPA:
            for idx in iteracoes:
                pagina = doc[idx]
                apara_visual = apara_visual_capa(pagina, opcoes.capa, (opcoes.capa.ajustes_apara or {}).get(idx))
                corte = apara_visual * pagina.derotation_matrix
                rotacao_original = pagina.rotation
                rotacao = -rotacao_original % 360
                w, h = apara_visual.width, apara_visual.height
                if w + 2 * sangria_pt > largura_pt + 0.02 or h + 2 * sangria_pt > altura_pt + 0.02:
                    raise ValueError(f"Página {idx + 1}: a capa com a sangria não cabe na folha. "
                                     "Escolha um formato maior ou use Automático.")

                nova = out.new_page(width=largura_pt, height=altura_pt)
                x, y = (largura_pt - w) / 2, (altura_pt - h) / 2
                destino, = posicionar(nova, fitz.Rect(x, y, x + w, y + h))
                try:
                    vincos = opcoes.capa.vincos(destino)
                except ValueError as erro:
                    raise ValueError(f"Página {idx + 1}: {erro}") from None
                definir_caixa_folha(nova, destino)

                if pagina_tem_conteudo(pagina):
                    if rotacao_original:
                        pagina.set_rotation(0)
                    try:
                        nova.show_pdf_page(destino, doc, idx, clip=corte, rotate=rotacao)
                        if sangria_pt > 0:
                            bleed = destino + (-sangria_pt, -sangria_pt, sangria_pt, sangria_pt)
                            definir_caixa_folha(nova, bleed, sangria=True)
                            aplicar_sangria_espelhada_externa(
                                pagina, nova, corte, destino, sangria_pt,
                                bordas=["top", "bottom", "left", "right"], rotate=rotacao,
                            )
                    finally:
                        if rotacao_original:
                            pagina.set_rotation(rotacao_original)
                    if opcoes.identificacao:
                        adicionar_identificacao_gprint(pendentes, nova, destino, f"{idx + 1}/{len(doc)} {nome}")

                if marcas is not None:
                    if opcoes.marcas_externas:
                        desenhar_marcas(nova, destino, marcas)
                    if opcoes.capa.marcas_de_dobra:
                        for _, x_vinco in vincos:
                            desenhar_marca_central_vertical(nova, x_vinco, destino.y0, destino.y1, marcas)

                if progresso is not None:
                    progresso(idx + 1)

        elif montagem in MONTAGENS_COM_ESPACO:
            sequencial = montagem == MONTAGEM_SEQUENCIAL
            rotacao_esquerda = 180 if montagem == "2 na folha (↑/↓)" else 0
            total = len(doc)

            for idx in iteracoes:
                indices = (2 * idx, 2 * idx + 1) if sequencial else (idx, idx)
                paginas = tuple(doc[i] if i < total else None for i in indices)
                cortes = tuple(obter_area_corte_segura(p, w_ref, h_ref) if p is not None else None for p in paginas)
                corte_padrao = next((corte for corte in cortes if corte is not None), fitz.Rect(0, 0, w_ref, h_ref))
                corte1, corte2 = (corte if corte is not None else corte_padrao for corte in cortes)

                nova = out.new_page(width=largura_pt, height=altura_pt)
                x1 = (largura_pt - (corte1.width + corte2.width + espaco_pt + 2 * sangria_pt)) / 2 + sangria_pt
                x2 = x1 + corte1.width + espaco_pt
                y1, cabe1 = calcular_y_com_sangria(altura_pt, corte1.height, sangria_pt)
                y2, cabe2 = calcular_y_com_sangria(altura_pt, corte2.height, sangria_pt)
                destino1 = fitz.Rect(x1, y1, x1 + corte1.width, y1 + corte1.height)
                destino2 = fitz.Rect(x2, y2, x2 + corte2.width, y2 + corte2.height)
                destino1, destino2 = posicionar(nova, destino1, destino2)

                conteudos = tuple(p is not None and pagina_tem_conteudo(p) for p in paginas)
                rotacoes = (rotacao_esquerda, 0)
                destinos = (destino1, destino2)
                for pagina, tem_arte, corte, destino, rotacao in zip(
                    paginas, conteudos, (corte1, corte2), destinos, rotacoes
                ):
                    if not tem_arte:
                        continue
                    try:
                        nova.show_pdf_page(destino, doc, pagina.number, clip=corte, rotate=rotacao)
                        if opcoes.identificacao:
                            texto_id = f"{pagina.number + 1}/{total} {nome}"
                            adicionar_identificacao_gprint(pendentes, nova, destino, texto_id, rotacao=rotacao)
                    except Exception:
                        paginas_vazias.append(str(pagina.number + 1))

                sangria_interna = calcular_sangria_no_vao(destino1, destino2, sangria_pt)
                if sangria_pt > 0:
                    for lado, (externa, interna, cabe) in enumerate((("left", "right", cabe1), ("right", "left", cabe2))):
                        if not conteudos[lado] or (not cabe and sangria_interna == 0):
                            continue
                        bordas = ["top", "bottom", externa] if cabe else []
                        if sangria_interna > 0:
                            bordas.append(interna)
                        aplicar_sangria_espelhada_externa(
                            paginas[lado], nova, (corte1, corte2)[lado], destinos[lado], sangria_pt, bordas,
                            rotate=rotacoes[lado], larguras_bordas={interna: sangria_interna},
                        )

                if sangria_pt > 0 and ((conteudos[0] and cabe1) or (conteudos[1] and cabe2)):
                    bleed_total = fitz.Rect(
                        destino1.x0 - sangria_pt,
                        min(destino1.y0, destino2.y0) - sangria_pt,
                        destino2.x1 + sangria_pt,
                        max(destino1.y1, destino2.y1) + sangria_pt,
                    )
                    if bleed_total.width > 0 and bleed_total.height > 0:
                        definir_caixa_folha(nova, bleed_total, sangria=True)

                definir_caixa_folha(nova, destino1)
                if marcas is not None:
                    desenhar_marcas(nova, destino1, marcas, lado="esquerda")
                    if espaco_pt > 0:
                        desenhar_marca_central_vertical(nova, destino1.x1, destino1.y0, destino1.y1, marcas)
                    desenhar_marcas(nova, destino2, marcas, lado="direita")
                    if espaco_pt > 0:
                        desenhar_marca_central_vertical(nova, destino2.x0, destino2.y0, destino2.y1, marcas)
                    else:
                        desenhar_marca_central_vertical(nova, destino1.x1, destino1.y0, destino1.y1, marcas)

                if progresso is not None:
                    progresso(idx + 1)

        elif montagem == "Corta-empilha (↑/↑)":
            total = len(doc)
            metade1 = (total + 1) // 2
            espaco_pt = 0  # força zero

            for i in iteracoes:
                if i % 2 == 0:
                    idx_esq = i if i < metade1 else None
                    idx_dir = (metade1 + i) if (metade1 + i) < total else None
                else:
                    idx_esq = (metade1 + i) if (metade1 + i) < total else None
                    idx_dir = i if i < metade1 else None

                page_esq = doc[idx_esq] if idx_esq is not None else None
                page_dir = doc[idx_dir] if idx_dir is not None else None

                if page_esq:
                    trim_esq = obter_area_corte_segura(page_esq, w_ref, h_ref)
                    w_esq = trim_esq.width
                    h_esq = trim_esq.height
                else:
                    trim_esq = None
                    w_esq = w_ref
                    h_esq = h_ref

                if page_dir:
                    trim_dir = obter_area_corte_segura(page_dir, w_ref, h_ref)
                    w_dir = trim_dir.width
                    h_dir = trim_dir.height
                else:
                    trim_dir = None
                    w_dir = w_ref
                    h_dir = h_ref

                nova = out.new_page(width=largura_pt, height=altura_pt)

                if sangria_pt > 0:
                    y_esq, cabe_esq = calcular_y_com_sangria(altura_pt, h_esq, sangria_pt)
                    y_dir, cabe_dir = calcular_y_com_sangria(altura_pt, h_dir, sangria_pt)
                    sangria_aplicar_esq = cabe_esq and page_esq is not None
                    sangria_aplicar_dir = cabe_dir and page_dir is not None
                else:
                    y_esq = (altura_pt - h_esq) / 2
                    y_dir = (altura_pt - h_dir) / 2
                    sangria_aplicar_esq = sangria_aplicar_dir = False

                largura_total = w_esq + w_dir + espaco_pt + 2 * sangria_pt
                x_inicio = (largura_pt - largura_total) / 2

                x1 = x_inicio + sangria_pt
                destino1 = fitz.Rect(x1, y_esq, x1 + w_esq, y_esq + h_esq)

                x2 = x1 + w_esq + espaco_pt
                destino2 = fitz.Rect(x2, y_dir, x2 + w_dir, y_dir + h_dir)
                destino1, destino2 = posicionar(nova, destino1, destino2)

                if page_esq and pagina_tem_conteudo(page_esq):
                    try:
                        nova.show_pdf_page(destino1, doc, idx_esq, clip=trim_esq)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova, destino1, f"{idx_esq + 1}/{total} {nome}"
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_esq+1))
                elif page_esq is None:
                    pass
                else:
                    paginas_vazias.append(str(idx_esq+1))

                if page_dir and pagina_tem_conteudo(page_dir):
                    try:
                        nova.show_pdf_page(destino2, doc, idx_dir, clip=trim_dir)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova, destino2, f"{idx_dir + 1}/{total} {nome}"
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_dir+1))
                elif page_dir is None:
                    pass
                else:
                    paginas_vazias.append(str(idx_dir+1))

                if sangria_pt > 0:
                    if page_esq and pagina_tem_conteudo(page_esq) and sangria_aplicar_esq:
                        aplicar_sangria_espelhada_externa(page_esq, nova, trim_esq, destino1, sangria_pt,
                                                          bordas=['top', 'bottom', 'left'])
                    if page_dir and pagina_tem_conteudo(page_dir) and sangria_aplicar_dir:
                        aplicar_sangria_espelhada_externa(page_dir, nova, trim_dir, destino2, sangria_pt,
                                                          bordas=['top', 'bottom', 'right'])

                    bleed_total = fitz.Rect(
                        destino1.x0 - sangria_pt,
                        min(destino1.y0, destino2.y0) - sangria_pt,
                        destino2.x1 + sangria_pt,
                        max(destino1.y1, destino2.y1) + sangria_pt
                    )
                    if bleed_total.width > 0 and bleed_total.height > 0:
                        definir_caixa_folha(nova, bleed_total, sangria=True)

                definir_caixa_folha(nova, destino1)

                if marcas is not None:
                    if espaco_pt > 0:
                        # nunca ocorre pois espaco_pt=0
                        pass
                    else:
                        desenhar_marcas(nova, destino1, marcas, lado='esquerda')
                        desenhar_marcas(nova, destino2, marcas, lado='direita')
                        x_centro = destino1.x1
                        desenhar_marca_central_vertical(nova, x_centro, destino1.y0, destino1.y1,
                                                        marcas)

                if progresso is not None:
                    progresso(i + 1)

        elif montagem == "Corta-empilha (↑/↓)":
            total_original = len(doc)
        
            # 1. Adicionar páginas em branco no final se o total não for múltiplo de 4
            if total_original % 4 != 0:
                faltam = 4 - (total_original % 4)
                for _ in range(faltam):
                    doc.new_page(width=w_ref, height=h_ref)
        
            total = len(doc)             # agora múltiplo de 4
            metade = total // 2          # as duas metades têm exatamente 'metade' páginas
            espaco_pt = 0

            for i in iteracoes:
                # Determinar os índices das páginas esquerda e direita conforme o exemplo:
                #   frente (i par): esq = metade inferior (pág 51, 53...), dir = metade superior (pág 1, 3...)
                #   verso (i ímpar): esq = metade superior (pág 2, 4...), dir = metade inferior (pág 52, 54...)
                if i % 2 == 0:
                    idx_esq = metade + i
                    idx_dir = i
                else:
                    idx_esq = i
                    idx_dir = metade + i

                # Segurança (embora com total múltiplo de 4 nunca estoure)
                idx_esq = idx_esq if idx_esq < total else None
                idx_dir = idx_dir if idx_dir < total else None

                page_esq = doc[idx_esq] if idx_esq is not None else None
                page_dir = doc[idx_dir] if idx_dir is not None else None

                # Páginas da metade inferior (índices >= metade) precisam de rotação 180°
                rot_esq = (idx_esq is not None and idx_esq >= metade)
                rot_dir = (idx_dir is not None and idx_dir >= metade)

                # Preparar áreas de corte seguras e dimensões
                if page_esq:
                    trim_esq = obter_area_corte_segura(page_esq, w_ref, h_ref)
                    w_esq = trim_esq.width
                    h_esq = trim_esq.height
                else:
                    trim_esq = None
                    w_esq = w_ref
                    h_esq = h_ref

                if page_dir:
                    trim_dir = obter_area_corte_segura(page_dir, w_ref, h_ref)
                    w_dir = trim_dir.width
                    h_dir = trim_dir.height
                else:
                    trim_dir = None
                    w_dir = w_ref
                    h_dir = h_ref

                nova = out.new_page(width=largura_pt, height=altura_pt)

                # Calcular posições Y com sangria
                if sangria_pt > 0:
                    y_esq, cabe_esq = calcular_y_com_sangria(altura_pt, h_esq, sangria_pt)
                    y_dir, cabe_dir = calcular_y_com_sangria(altura_pt, h_dir, sangria_pt)
                    sangria_aplicar_esq = cabe_esq and page_esq is not None
                    sangria_aplicar_dir = cabe_dir and page_dir is not None
                else:
                    y_esq = (altura_pt - h_esq) / 2
                    y_dir = (altura_pt - h_dir) / 2
                    sangria_aplicar_esq = sangria_aplicar_dir = False

                # Calcular posicionamento horizontal
                largura_total = w_esq + w_dir + espaco_pt + 2 * sangria_pt
                x_inicio = (largura_pt - largura_total) / 2

                x1 = x_inicio + sangria_pt
                destino1 = fitz.Rect(x1, y_esq, x1 + w_esq, y_esq + h_esq)

                x2 = x1 + w_esq + espaco_pt
                destino2 = fitz.Rect(x2, y_dir, x2 + w_dir, y_dir + h_dir)
                destino1, destino2 = posicionar(nova, destino1, destino2)

                # Inserir páginas
                if page_esq and pagina_tem_conteudo(page_esq):
                    try:
                        nova.show_pdf_page(destino1, doc, idx_esq, clip=trim_esq, rotate=180 if rot_esq else 0)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova, destino1, f"{idx_esq + 1}/{total} {nome}",
                                rotacao=180 if rot_esq else 0
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_esq+1))
                elif page_esq is None:
                    pass
                else:
                    paginas_vazias.append(str(idx_esq+1))

                if page_dir and pagina_tem_conteudo(page_dir):
                    try:
                        nova.show_pdf_page(destino2, doc, idx_dir, clip=trim_dir, rotate=180 if rot_dir else 0)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova, destino2, f"{idx_dir + 1}/{total} {nome}",
                                rotacao=180 if rot_dir else 0
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_dir+1))
                elif page_dir is None:
                    pass
                else:
                    paginas_vazias.append(str(idx_dir+1))

                # Aplicar sangria externa
                if sangria_pt > 0:
                    if page_esq and pagina_tem_conteudo(page_esq) and sangria_aplicar_esq:
                        aplicar_sangria_espelhada_externa(page_esq, nova, trim_esq, destino1, sangria_pt,
                                                        bordas=['top', 'bottom', 'left'],
                                                        rotate=180 if rot_esq else 0)
                    if page_dir and pagina_tem_conteudo(page_dir) and sangria_aplicar_dir:
                        aplicar_sangria_espelhada_externa(page_dir, nova, trim_dir, destino2, sangria_pt,
                                                        bordas=['top', 'bottom', 'right'],
                                                        rotate=180 if rot_dir else 0)

                    bleed_total = fitz.Rect(
                        destino1.x0 - sangria_pt,
                        min(destino1.y0, destino2.y0) - sangria_pt,
                        destino2.x1 + sangria_pt,
                        max(destino1.y1, destino2.y1) + sangria_pt
                    )
                    if bleed_total.width > 0 and bleed_total.height > 0:
                        definir_caixa_folha(nova, bleed_total, sangria=True)

                definir_caixa_folha(nova, destino1)

                # Marcas de corte
                if marcas is not None:
                    if espaco_pt > 0:
                        pass
                    else:
                        desenhar_marcas(nova, destino1, marcas, lado='esquerda')
                        desenhar_marcas(nova, destino2, marcas, lado='direita')
                        x_centro = destino1.x1
                        desenhar_marca_central_vertical(nova, x_centro, destino1.y0, destino1.y1,
                                                        marcas)

                if progresso is not None:
                    progresso(i + 1)

        elif montagem == MONTAGEM_DESLOCADA:
            # Montagem brochura deslocada - versão INVERTIDA para teste
            total = len(doc)
            metade1 = (total + 1) // 2

            espaco_pt = 0

            margem_desloc_pt = MARGEM_DESLOCADA_PT

            for i in iteracoes:
                # --- Frente da folha ---
                idx_esq_frente = metade1 + 2 * i
                idx_dir_frente = 2 * i

                page_esq_f = doc[idx_esq_frente] if idx_esq_frente < total else None
                page_dir_f = doc[idx_dir_frente] if idx_dir_frente < metade1 else None

                rot_esq_f = (idx_esq_frente >= metade1) if page_esq_f else False
                rot_dir_f = (idx_dir_frente >= metade1) if page_dir_f else False

                # --- Verso da folha ---
                idx_esq_verso = 2 * i + 1
                idx_dir_verso = metade1 + 2 * i + 1

                page_esq_v = doc[idx_esq_verso] if idx_esq_verso < metade1 else None
                page_dir_v = doc[idx_dir_verso] if idx_dir_verso < total else None

                rot_esq_v = (idx_esq_verso >= metade1) if page_esq_v else False
                rot_dir_v = (idx_dir_verso >= metade1) if page_dir_v else False

                # Dimensões (mesma lógica)
                # Frente
                if page_esq_f:
                    trim_esq_f = obter_area_corte_segura(page_esq_f, w_ref, h_ref)
                    w_esq_f, h_esq_f = trim_esq_f.width, trim_esq_f.height
                else:
                    trim_esq_f, w_esq_f, h_esq_f = None, w_ref, h_ref

                if page_dir_f:
                    trim_dir_f = obter_area_corte_segura(page_dir_f, w_ref, h_ref)
                    w_dir_f, h_dir_f = trim_dir_f.width, trim_dir_f.height
                else:
                    trim_dir_f, w_dir_f, h_dir_f = None, w_ref, h_ref

                # Verso
                if page_esq_v:
                    trim_esq_v = obter_area_corte_segura(page_esq_v, w_ref, h_ref)
                    w_esq_v, h_esq_v = trim_esq_v.width, trim_esq_v.height
                else:
                    trim_esq_v, w_esq_v, h_esq_v = None, w_ref, h_ref

                if page_dir_v:
                    trim_dir_v = obter_area_corte_segura(page_dir_v, w_ref, h_ref)
                    w_dir_v, h_dir_v = trim_dir_v.width, trim_dir_v.height
                else:
                    trim_dir_v, w_dir_v, h_dir_v = None, w_ref, h_ref

                # ----- FRENTE (esquerda no TOPO, direita no FUNDO) -----
                nova_frente = out.new_page(width=largura_pt, height=altura_pt)

                # AJUSTE AQUI: frente esquerda = topo, direita = fundo
                y_esq_f = margem_desloc_pt + (sangria_pt if sangria_pt > 0 else 0)  # topo
                y_dir_f = altura_pt - h_dir_f - margem_desloc_pt - (sangria_pt if sangria_pt > 0 else 0)  # fundo

                if sangria_pt > 0:
                    y_esq_f = max(sangria_pt, min(y_esq_f, altura_pt - h_esq_f - sangria_pt))
                    y_dir_f = max(sangria_pt, min(y_dir_f, altura_pt - h_dir_f - sangria_pt))
                    sangria_aplicar_esq_f = (page_esq_f is not None)
                    sangria_aplicar_dir_f = (page_dir_f is not None)
                else:
                    sangria_aplicar_esq_f = sangria_aplicar_dir_f = False

                largura_total_f = w_esq_f + w_dir_f + espaco_pt + 2 * sangria_pt
                x_inicio_f = (largura_pt - largura_total_f) / 2

                x1_f = x_inicio_f + sangria_pt
                destino1_f = fitz.Rect(x1_f, y_esq_f, x1_f + w_esq_f, y_esq_f + h_esq_f)

                x2_f = x1_f + w_esq_f + espaco_pt
                destino2_f = fitz.Rect(x2_f, y_dir_f, x2_f + w_dir_f, y_dir_f + h_dir_f)
                destino1_f, destino2_f = posicionar(nova_frente, destino1_f, destino2_f)

                if page_esq_f and pagina_tem_conteudo(page_esq_f):
                    try:
                        nova_frente.show_pdf_page(destino1_f, doc, idx_esq_frente, clip=trim_esq_f, rotate=180 if rot_esq_f else 0)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova_frente, destino1_f,
                                f"{idx_esq_frente + 1}/{total} {nome}",
                                rotacao=180 if rot_esq_f else 0
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_esq_frente+1))
                if page_dir_f and pagina_tem_conteudo(page_dir_f):
                    try:
                        nova_frente.show_pdf_page(destino2_f, doc, idx_dir_frente, clip=trim_dir_f, rotate=180 if rot_dir_f else 0)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova_frente, destino2_f,
                                f"{idx_dir_frente + 1}/{total} {nome}",
                                rotacao=180 if rot_dir_f else 0
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_dir_frente+1))

                if sangria_pt > 0:
                    if page_esq_f and pagina_tem_conteudo(page_esq_f) and sangria_aplicar_esq_f:
                        aplicar_sangria_espelhada_externa(page_esq_f, nova_frente, trim_esq_f, destino1_f, sangria_pt,
                                                          bordas=['top', 'bottom', 'left'], rotate=180 if rot_esq_f else 0)
                    if page_dir_f and pagina_tem_conteudo(page_dir_f) and sangria_aplicar_dir_f:
                        aplicar_sangria_espelhada_externa(page_dir_f, nova_frente, trim_dir_f, destino2_f, sangria_pt,
                                                          bordas=['top', 'bottom', 'right'], rotate=180 if rot_dir_f else 0)
                    bleed_total_f = fitz.Rect(
                        destino1_f.x0 - sangria_pt,
                        min(destino1_f.y0, destino2_f.y0) - sangria_pt,
                        destino2_f.x1 + sangria_pt,
                        max(destino1_f.y1, destino2_f.y1) + sangria_pt
                    )
                    if bleed_total_f.width > 0 and bleed_total_f.height > 0:
                        definir_caixa_folha(nova_frente, bleed_total_f, sangria=True)

                definir_caixa_folha(nova_frente, destino1_f)
                if marcas is not None:
                    desenhar_marcas(nova_frente, destino1_f, marcas, lado='esquerda')
                    desenhar_marcas(nova_frente, destino2_f, marcas, lado='direita')
                    x_centro_f = destino1_f.x1
                    desenhar_marca_central_vertical(nova_frente, x_centro_f, destino1_f.y0, destino1_f.y1, marcas)

                # ----- VERSO (esquerda no FUNDO, direita no TOPO) -----
                nova_verso = out.new_page(width=largura_pt, height=altura_pt)

                # AJUSTE AQUI: verso esquerda = fundo, direita = topo
                y_esq_v = altura_pt - h_esq_v - margem_desloc_pt - (sangria_pt if sangria_pt > 0 else 0)  # fundo
                y_dir_v = margem_desloc_pt + (sangria_pt if sangria_pt > 0 else 0)  # topo

                if sangria_pt > 0:
                    y_esq_v = max(sangria_pt, min(y_esq_v, altura_pt - h_esq_v - sangria_pt))
                    y_dir_v = max(sangria_pt, min(y_dir_v, altura_pt - h_dir_v - sangria_pt))
                    sangria_aplicar_esq_v = (page_esq_v is not None)
                    sangria_aplicar_dir_v = (page_dir_v is not None)
                else:
                    sangria_aplicar_esq_v = sangria_aplicar_dir_v = False

                largura_total_v = w_esq_v + w_dir_v + espaco_pt + 2 * sangria_pt
                x_inicio_v = (largura_pt - largura_total_v) / 2

                x1_v = x_inicio_v + sangria_pt
                destino1_v = fitz.Rect(x1_v, y_esq_v, x1_v + w_esq_v, y_esq_v + h_esq_v)

                x2_v = x1_v + w_esq_v + espaco_pt
                destino2_v = fitz.Rect(x2_v, y_dir_v, x2_v + w_dir_v, y_dir_v + h_dir_v)
                destino1_v, destino2_v = posicionar(nova_verso, destino1_v, destino2_v)

                if page_esq_v and pagina_tem_conteudo(page_esq_v):
                    try:
                        nova_verso.show_pdf_page(destino1_v, doc, idx_esq_verso, clip=trim_esq_v, rotate=180 if rot_esq_v else 0)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova_verso, destino1_v,
                                f"{idx_esq_verso + 1}/{total} {nome}",
                                rotacao=180 if rot_esq_v else 0
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_esq_verso+1))
                if page_dir_v and pagina_tem_conteudo(page_dir_v):
                    try:
                        nova_verso.show_pdf_page(destino2_v, doc, idx_dir_verso, clip=trim_dir_v, rotate=180 if rot_dir_v else 0)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova_verso, destino2_v,
                                f"{idx_dir_verso + 1}/{total} {nome}",
                                rotacao=180 if rot_dir_v else 0
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_dir_verso+1))

                if sangria_pt > 0:
                    if page_esq_v and pagina_tem_conteudo(page_esq_v) and sangria_aplicar_esq_v:
                        aplicar_sangria_espelhada_externa(page_esq_v, nova_verso, trim_esq_v, destino1_v, sangria_pt,
                                                          bordas=['top', 'bottom', 'left'], rotate=180 if rot_esq_v else 0)
                    if page_dir_v and pagina_tem_conteudo(page_dir_v) and sangria_aplicar_dir_v:
                        aplicar_sangria_espelhada_externa(page_dir_v, nova_verso, trim_dir_v, destino2_v, sangria_pt,
                                                          bordas=['top', 'bottom', 'right'], rotate=180 if rot_dir_v else 0)
                    bleed_total_v = fitz.Rect(
                        destino1_v.x0 - sangria_pt,
                        min(destino1_v.y0, destino2_v.y0) - sangria_pt,
                        destino2_v.x1 + sangria_pt,
                        max(destino1_v.y1, destino2_v.y1) + sangria_pt
                    )
                    if bleed_total_v.width > 0 and bleed_total_v.height > 0:
                        definir_caixa_folha(nova_verso, bleed_total_v, sangria=True)

                definir_caixa_folha(nova_verso, destino1_v)
                if marcas is not None:
                    desenhar_marcas(nova_verso, destino1_v, marcas, lado='esquerda')
                    desenhar_marcas(nova_verso, destino2_v, marcas, lado='direita')
                    x_centro_v = destino1_v.x1
                    desenhar_marca_central_vertical(nova_verso, x_centro_v, destino1_v.y0, destino1_v.y1, marcas)


                if progresso is not None:
                    progresso(i + 1)

        elif montagem == "Grampo":
            total = len(doc)
            espaco_pt = 0

            for i in iteracoes:
                if i % 2 == 0:
                    idx_esq = total - i if total - i >= 1 else None
                    idx_dir = i + 1 if i + 1 <= total else None
                else:
                    idx_esq = i + 1 if i + 1 <= total else None
                    idx_dir = total - i if total - i >= 1 else None

                page_esq = doc[idx_esq - 1] if idx_esq is not None else None
                page_dir = doc[idx_dir - 1] if idx_dir is not None else None

                if page_esq:
                    trim_esq = obter_area_corte_segura(page_esq, w_ref, h_ref)
                    w_esq = trim_esq.width
                    h_esq = trim_esq.height
                else:
                    trim_esq = None
                    w_esq = w_ref
                    h_esq = h_ref

                if page_dir:
                    trim_dir = obter_area_corte_segura(page_dir, w_ref, h_ref)
                    w_dir = trim_dir.width
                    h_dir = trim_dir.height
                else:
                    trim_dir = None
                    w_dir = w_ref
                    h_dir = h_ref

                nova = out.new_page(width=largura_pt, height=altura_pt)

                if sangria_pt > 0:
                    y_esq, cabe_esq = calcular_y_com_sangria(altura_pt, h_esq, sangria_pt)
                    y_dir, cabe_dir = calcular_y_com_sangria(altura_pt, h_dir, sangria_pt)
                    sangria_aplicar_esq = cabe_esq and page_esq is not None
                    sangria_aplicar_dir = cabe_dir and page_dir is not None
                else:
                    y_esq = (altura_pt - h_esq) / 2
                    y_dir = (altura_pt - h_dir) / 2
                    sangria_aplicar_esq = sangria_aplicar_dir = False

                largura_total = w_esq + w_dir + espaco_pt + 2 * sangria_pt
                x_inicio = (largura_pt - largura_total) / 2

                x1 = x_inicio + sangria_pt
                destino1 = fitz.Rect(x1, y_esq, x1 + w_esq, y_esq + h_esq)

                x2 = x1 + w_esq + espaco_pt
                destino2 = fitz.Rect(x2, y_dir, x2 + w_dir, y_dir + h_dir)
                destino1, destino2 = posicionar(nova, destino1, destino2)

                if page_esq and pagina_tem_conteudo(page_esq):
                    try:
                        nova.show_pdf_page(destino1, doc, idx_esq - 1, clip=trim_esq)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova, destino1, f"{idx_esq}/{total} {nome}"
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_esq))
                elif page_esq is None:
                    pass
                else:
                    paginas_vazias.append(str(idx_esq))

                if page_dir and pagina_tem_conteudo(page_dir):
                    try:
                        nova.show_pdf_page(destino2, doc, idx_dir - 1, clip=trim_dir)
                        if opcoes.identificacao:
                            adicionar_identificacao_gprint(pendentes, nova, destino2, f"{idx_dir}/{total} {nome}"
                            )
                    except Exception:
                        paginas_vazias.append(str(idx_dir))
                elif page_dir is None:
                    pass
                else:
                    paginas_vazias.append(str(idx_dir))

                if sangria_pt > 0:
                    if page_esq and pagina_tem_conteudo(page_esq) and sangria_aplicar_esq:
                        aplicar_sangria_espelhada_externa(page_esq, nova, trim_esq, destino1, sangria_pt,
                                                          bordas=['top', 'bottom', 'left'])
                    if page_dir and pagina_tem_conteudo(page_dir) and sangria_aplicar_dir:
                        aplicar_sangria_espelhada_externa(page_dir, nova, trim_dir, destino2, sangria_pt,
                                                          bordas=['top', 'bottom', 'right'])

                    bleed_total = fitz.Rect(
                        destino1.x0 - sangria_pt,
                        min(destino1.y0, destino2.y0) - sangria_pt,
                        destino2.x1 + sangria_pt,
                        max(destino1.y1, destino2.y1) + sangria_pt
                    )
                    if bleed_total.width > 0 and bleed_total.height > 0:
                        definir_caixa_folha(nova, bleed_total, sangria=True)

                definir_caixa_folha(nova, destino1)

                if marcas is not None:
                    if espaco_pt > 0:
                        pass
                    else:
                        desenhar_marcas(nova, destino1, marcas, lado='esquerda')
                        desenhar_marcas(nova, destino2, marcas, lado='direita')
                        x_centro = destino1.x1
                        desenhar_marca_central_vertical(nova, x_centro, destino1.y0, destino1.y1,
                                                        marcas)

                if progresso is not None:
                    progresso(i + 1)

        aplicar_identificacoes_gprint(out, pendentes, opcoes.marca_personalizada)


    def ler_numero(campo, rotulo, minimo=None, maximo=None):
        try:
            valor = float(str(campo.get() if isinstance(campo, tk.Variable) else campo).strip().replace(",", "."))
        except ValueError:
            raise ValueError(f"Informe um número válido em {rotulo}.") from None
        if not math.isfinite(valor):
            raise ValueError(f"Informe um número válido em {rotulo}.")
        if minimo is not None and valor < minimo:
            raise ValueError(f"{rotulo} deve ser de pelo menos {minimo:g}.")
        if maximo is not None and valor > maximo:
            raise ValueError(f"{rotulo} deve ser de até {maximo:g}.")
        return valor


    def ler_lombada(campos=None):
        valor = campos.__getitem__ if campos is not None else lambda chave: variaveis[chave].get()
        if valor("lombada_manual_var"):
            return ler_numero(valor("lombada_valor_var"), "Lombada manual (mm)", 0.01)
        try:
            paginas = int(valor("lombada_paginas_var"))
            return calcular_lombada_mm(paginas, valor("lombada_papel_var"))
        except (ValueError, OverflowError):
            raise ValueError("Informe uma quantidade inteira e positiva de páginas do miolo.") from None


    def ler_capa(campos=None):
        valor = campos.__getitem__ if campos is not None else lambda chave: variaveis[chave].get()
        lombada = ler_lombada(campos)
        orelha = ler_numero(valor("capa_orelha_mm_var"), "Largura da orelha (mm)", 0.01) if valor("capa_orelha_var") else 0
        lados = valor("capa_orelha_lados_var")
        formato = None
        unidade = MM
        if valor("capa_usar_medida_var"):
            unidade = PT_POR_MM
            largura = ler_numero(valor("livro_largura_var"), "Largura do livro (mm)", 0.01)
            altura = ler_numero(valor("livro_altura_var"), "Altura do livro (mm)", 0.01)
            formato = (largura * unidade, altura * unidade)
        return Capa(
            lombada=lombada * unidade,
            orelha_esquerda=orelha * unidade if lados in ("Ambos", "Esquerdo") else 0,
            orelha_direita=orelha * unidade if lados in ("Ambos", "Direito") else 0,
            marcas_de_dobra=valor("capa_marcas_dobra_var"),
            formato_livro=formato,
            ajustes_apara=previa.ajustes_apara.copy() if formato and campos is None else None,
        )


    def ler_marca_personalizada(incluir=None):
        if incluir is None:
            incluir = marcas_dagua_var.get()
        if not incluir or marca_modo_var.get() != "Personalizar":
            return None
        texto = marca_texto_var.get().strip()
        if not texto:
            raise ValueError("Informe o texto da marca d’água personalizada.")
        return MarcaDagua(
            texto, ler_numero(marca_tamanho_var, "Tamanho da fonte (pt)", 1),
            marca_horizontal_var.get(), marca_vertical_var.get(),
        )


    def ler_opcoes(incluir_marca=None, campos=None):
        valor = campos.__getitem__ if campos is not None else lambda chave: variaveis[chave].get()
        montagem = valor("montagem_var")
        montagem = MONTAGENS_ANTIGAS.get(montagem, montagem)
        formato = valor("formato_var")
        margem = MARGEM_BRANCA_AUTO_PADRAO_MM
        largura = altura = None
        if formato == "Automático":
            margem = ler_numero(valor("margem_var"), "Área branca (mm)", MARGEM_BRANCA_AUTO_PADRAO_MM)
        elif formato == "Personalizado":
            largura = ler_numero(valor("largura_var"), "Largura (mm)", 1) * MM
            altura = ler_numero(valor("altura_var"), "Altura (mm)", 1) * MM
        else:
            unidade = PT_POR_MM if formato in FORMATOS_CAPA_GRANDES else MM
            largura, altura = (medida * unidade for medida in PAPER_SIZES[formato])

        espaco = ler_numero(valor("espaco_var"), "Espaço entre páginas (mm)", 0) if montagem in MONTAGENS_COM_ESPACO else 0
        sangria = ler_numero(valor("sangria_mm_var"), "Sangria (mm)", 1, 5) if valor("sangria_var") else 0
        capa = ler_capa(campos) if montagem == MONTAGEM_CAPA else None
        marcas_externas = valor("marcas_var")
        marcas = None
        if marcas_externas or (capa and capa.marcas_de_dobra):
            traco = ler_numero(valor("traco_var"), "Comprimento (mm)", 1, 3)
            recuo = ler_numero(valor("recuo_var"), "Recuo da apara (mm)", 0, 3)
            espessura = ler_numero(valor("espessura_var"), "Espessura (pt)", 0.25, 1)
            marcas = MarcasCorte((traco + recuo) * MM, recuo * MM, espessura)
        incluir_marca = bool(incluir_marca)
        return OpcoesMontagem(
            montagem=montagem,
            manter_tamanho_original=(campos.get("manter_tamanho_original_var", True)
                                     if campos is not None else manter_tamanho_original_var.get()),
            base_imposicao=campos.get("base_imposicao_var",BASES_IMPOSICAO[0]) if campos is not None else base_imposicao_var.get(),
            orientacao=ORIENTACOES[0] if valor("orientacao_var") == "Do formato" else valor("orientacao_var"),
            giro=ler_numero(campos.get("giro_var","0") if campos is not None else giro_var.get(),"Giro") % 360,
            girar_cartao=valor("girar_cartao_var"),
            largura=largura,
            altura=altura,
            margem_auto=margem * MM,
            espaco=espaco * MM,
            sangria=sangria * MM,
            marcas=marcas,
            identificacao=incluir_marca,
            alinhamento_x=valor("alinhamento_x_var"),
            alinhamento_y=valor("alinhamento_y_var"),
            deslocamento_x=ler_numero(valor("deslocamento_x_var"), "Deslocamento X (mm)") * MM,
            deslocamento_y=ler_numero(valor("deslocamento_y_var"), "Deslocamento Y (mm)") * MM,
            capa=capa,
            marcas_externas=marcas_externas,
            marca_personalizada=ler_marca_personalizada(incluir_marca) if campos is None else None,
        )


    def desenhar_pagina_canvas(canvas, pagina, zoom):
        largura, altura = canvas.winfo_width(), canvas.winfo_height()
        if min(largura, altura) <= 24:
            return None
        folha = pagina.rect
        encaixe = min((largura - 24) / folha.width, (altura - 24) / folha.height)
        escala = min(encaixe * zoom, 3200 / max(folha.width, folha.height))
        pix = pagina.get_pixmap(matrix=fitz.Matrix(escala, escala), colorspace=fitz.csRGB)
        imagem = tk.PhotoImage(master=canvas, data=pix.tobytes("ppm"), format="ppm")
        x = max(12, (largura - pix.width) // 2)
        y = max(12, (altura - pix.height) // 2)
        canvas.delete("all")
        canvas.create_image(x, y, image=imagem, anchor="nw")
        regiao = (0, 0, max(largura, pix.width + 24), max(altura, pix.height + 24))
        canvas.configure(scrollregion=regiao)
        if zoom <= 1:
            canvas.xview_moveto(0)
            canvas.yview_moveto(0)
        return imagem, escala, x, y


    def adicionar_barra_automatica(pai, visual, eixo, *, row, column):
        vertical = eixo == "y"
        barra = ttk.Scrollbar(pai, orient="vertical" if vertical else "horizontal",
                              command=visual.yview if vertical else visual.xview)
        barra.grid(row=row, column=column, sticky="ns" if vertical else "ew")
        barra.grid_remove()

        def atualizar(inicio, fim):
            barra.set(inicio, fim)
            precisa_rolar = float(inicio) > 0 or float(fim) < 1
            if precisa_rolar and not barra.winfo_manager():
                barra.grid()
            elif not precisa_rolar and barra.winfo_manager():
                barra.grid_remove()

        visual.configure(**{f"{eixo}scrollcommand": atualizar})


    def vincular_zoom_roda(canvas, alterar_zoom):
        def ao_rolar(evento):
            botao = getattr(evento, "num", None)
            if botao == 4 or evento.delta > 0:
                alterar_zoom(1)
            elif botao == 5 or evento.delta < 0:
                alterar_zoom(-1)
            return "break"

        for evento in ("<Control-MouseWheel>", "<Control-Button-4>", "<Control-Button-5>"):
            canvas.bind(evento, ao_rolar)


    COR_GUIA_APARA = "#2563EB"
    COR_GUIA_SANGRIA = "#D12B68"
    LEGENDA_GUIAS = "Azul · Apara     Rosa · Sangria"


    def desenhar_referencia_canvas(canvas, area, escala, x, y, cor):
        if not area.is_empty:
            canvas.create_rectangle(x + area.x0*escala, y + area.y0*escala,
                                    x + area.x1*escala, y + area.y1*escala,
                                    outline=cor, dash=(5, 3), width=2, tags="aparas")


    def desenhar_sangria_canvas(canvas, pagina, escala, x, y):
        tipo, _ = pagina.parent.xref_get_key(pagina.xref, "BleedBox")
        if tipo != "null":
            area = pagina.bleedbox & pagina.rect
            desenhar_referencia_canvas(canvas, area, escala, x, y, COR_GUIA_SANGRIA)


    def ponto_da_pagina(canvas, evento, escala, x, y):
        return fitz.Point((canvas.canvasx(evento.x) - x) / escala, (canvas.canvasy(evento.y) - y) / escala)


    class EditorAparaCapa:
        def __init__(self, janela, pagina, capa, origem, salvar):
            self.janela = janela
            self.pagina = pagina
            self.capa = capa
            self.salvar = salvar
            self.area = apara_visual_capa(pagina, capa, origem)
            self.escala = 0
            self.zoom = 1
            self.arraste = None
            self.x_mm = tk.StringVar()
            self.y_mm = tk.StringVar()
            self.mensagem = tk.StringVar()

            janela.title(f"Ajustar apara da capa — face {pagina.number + 1}")
            janela.transient(root)
            janela.geometry(f"{min(1000, janela.winfo_screenwidth() - 60)}x{min(680, janela.winfo_screenheight() - 100)}")
            janela.minsize(520, 340)
            janela.columnconfigure(0, weight=1)
            janela.rowconfigure(1, weight=1)
            ttk.Label(janela, text="Arraste a apara sobre a arte ou informe a posição X e Y.").grid(
                row=0, column=0, sticky="w", padx=12, pady=8)
            area = ttk.Frame(janela)
            area.grid(row=1, column=0, sticky="nsew", padx=12)
            area.columnconfigure(0, weight=1)
            area.rowconfigure(0, weight=1)
            self.canvas = tk.Canvas(area, background="#DEE6F0", highlightthickness=0, cursor="fleur")
            self.canvas.grid(row=0, column=0, sticky="nsew")
            adicionar_barra_automatica(area, self.canvas, "y", row=0, column=1)
            adicionar_barra_automatica(area, self.canvas, "x", row=1, column=0)
            self.canvas.bind("<Configure>", self.exibir_arte)
            vincular_zoom_roda(self.canvas, lambda direcao: self.alterar_zoom(1.5 ** direcao))
            self.canvas.bind("<ButtonPress-1>", self.iniciar_arraste)
            self.canvas.bind("<B1-Motion>", self.mover)
            self.canvas.bind("<ButtonRelease-1>", lambda _evento: setattr(self, "arraste", None))

            controles = ttk.Frame(janela, padding=(12, 8))
            controles.grid(row=2, column=0, sticky="ew")
            for coluna, (texto, variavel) in enumerate((("X (mm)", self.x_mm), ("Y (mm)", self.y_mm))):
                ttk.Label(controles, text=texto).grid(row=0, column=coluna * 2, padx=(0, 4))
                entrada = ttk.Entry(controles, textvariable=variavel, width=8)
                entrada.grid(row=0, column=coluna * 2 + 1, padx=(0, 12))
                entrada.bind("<Return>", self.aplicar_coordenadas)
            ttk.Button(controles, text="Mover", command=self.aplicar_coordenadas).grid(row=0, column=4)
            ttk.Button(controles, text="Restaurar posição inicial", command=self.restaurar).grid(row=0, column=5, padx=(6, 0))
            ferramentas = ttk.Frame(controles)
            ferramentas.grid(row=1, column=0, columnspan=6, sticky="w", pady=(6, 0))
            for simbolo, dx, dy in (("←", -1, 0), ("→", 1, 0), ("↑", 0, -1), ("↓", 0, 1)):
                ttk.Button(ferramentas, text=simbolo, width=3,
                           command=lambda x=dx, y=dy: self.mover_mm(x, y)).pack(side="left", padx=(0, 3))
            ttk.Label(ferramentas, text="1 mm").pack(side="left", padx=(2, 12))
            ttk.Button(ferramentas, text="-", width=3, command=lambda: self.alterar_zoom(1 / 1.5)).pack(side="left")
            ttk.Button(ferramentas, text="+", width=3, command=lambda: self.alterar_zoom(1.5)).pack(side="left", padx=3)
            ttk.Button(ferramentas, text="Ajustar à janela", command=lambda: self.definir_zoom(1)).pack(side="left")
            ttk.Label(controles, textvariable=self.mensagem, foreground="#B91C1C", wraplength=465).grid(
                row=2, column=0, columnspan=6, sticky="w", pady=(4, 0))

            botoes = ttk.Frame(janela, padding=(12, 0, 12, 10))
            botoes.grid(row=3, column=0, sticky="ew")
            ttk.Button(botoes, text="Aplicar apara", command=self.confirmar).pack(side="right")
            ttk.Button(botoes, text="Cancelar", command=janela.destroy).pack(side="right", padx=(0, 8))
            janela.bind("<Escape>", lambda _evento: janela.destroy())
            self.atualizar_coordenadas()

        def exibir_arte(self, _evento=None):
            resultado = desenhar_pagina_canvas(self.canvas, self.pagina, self.zoom)
            if resultado is not None:
                self.imagem, self.escala, self.tela_x, self.tela_y = resultado
                self.desenhar_apara()

        def alterar_zoom(self, fator):
            self.definir_zoom(self.zoom * fator)

        def definir_zoom(self, zoom):
            self.zoom = max(1, min(5, zoom))
            self.exibir_arte()

        def mover_mm(self, dx, dy):
            if self.aplicar_coordenadas():
                x = self.area.x0 + dx * PT_POR_MM
                y = self.area.y0 + dy * PT_POR_MM
                self.area = apara_visual_capa(self.pagina, self.capa, (x, y))
                self.atualizar_coordenadas()

        def desenhar_apara(self):
            if not self.escala:
                return
            self.canvas.delete("aparas")
            a = self.area
            x0, x1 = (self.tela_x + x * self.escala for x in (a.x0, a.x1))
            y0, y1 = (self.tela_y + y * self.escala for y in (a.y0, a.y1))
            self.canvas.create_rectangle(x0, y0, x1, y1, outline="#FFFFFF", width=3, tags="aparas")
            self.canvas.create_rectangle(x0, y0, x1, y1, outline="#2563EB", width=2, dash=(5, 3), tags="aparas")
            for tipo, vinco in self.capa.vincos(a):
                x = self.tela_x + vinco * self.escala
                cor = "#A21CAF" if tipo == "lombada" else "#BE5108"
                self.canvas.create_line(x, y0, x, y1, fill=cor, width=2, dash=(5, 3), tags="aparas")

        def atualizar_coordenadas(self):
            self.x_mm.set(f"{self.area.x0 / PT_POR_MM:.3f}".replace(".", ","))
            self.y_mm.set(f"{self.area.y0 / PT_POR_MM:.3f}".replace(".", ","))
            self.coordenadas_exibidas = (self.x_mm.get(), self.y_mm.get())
            self.mensagem.set("")
            self.desenhar_apara()

        def iniciar_arraste(self, evento):
            if not self.escala:
                return
            x, y = ponto_da_pagina(self.canvas, evento, self.escala, self.tela_x, self.tela_y)
            if self.area.contains(fitz.Point(x, y)):
                self.arraste = x - self.area.x0, y - self.area.y0

        def mover(self, evento):
            if self.arraste is not None:
                x, y = ponto_da_pagina(self.canvas, evento, self.escala, self.tela_x, self.tela_y)
                self.area = apara_visual_capa(self.pagina, self.capa, (x - self.arraste[0], y - self.arraste[1]))
                self.atualizar_coordenadas()

        def aplicar_coordenadas(self, _evento=None):
            if (self.x_mm.get(), self.y_mm.get()) == self.coordenadas_exibidas:
                return True
            try:
                x = ler_numero(self.x_mm, "X da apara", 0) * PT_POR_MM
                y = ler_numero(self.y_mm, "Y da apara", 0) * PT_POR_MM
                if x + self.area.width > self.pagina.rect.width + 0.02 or y + self.area.height > self.pagina.rect.height + 0.02:
                    raise ValueError("A posição informada deixa a apara fora da arte.")
            except ValueError as erro:
                self.mensagem.set(str(erro))
                return False
            self.area = apara_visual_capa(self.pagina, self.capa, (x, y))
            self.atualizar_coordenadas()
            return True

        def restaurar(self):
            self.area = apara_visual_capa(self.pagina, self.capa)
            self.atualizar_coordenadas()

        def confirmar(self):
            if self.aplicar_coordenadas():
                self.salvar((self.area.x0, self.area.y0))
                self.janela.destroy()


    def formatar_cotas_guias(aparas, capa=None, vincos=()):
        unidade = PT_POR_MM if capa and capa.formato_livro else MM

        def mm(valor):
            return f"{valor / unidade:.2f}".rstrip("0").rstrip(".").replace(".", ",")

        dimensoes = [f"{mm(area.width)} × {mm(area.height)} mm" for area in aparas]
        if capa:
            apara = aparas[0]
            limites = [apara.x0, *(x for _, x in vincos), apara.x1]
            nomes = ["Contracapa", "Lombada", "Capa"]
            if capa.orelha_esquerda:
                nomes.insert(0, "Orelha E")
            if capa.orelha_direita:
                nomes.append("Orelha D")
            trechos = [f"{nome} {mm(fim - inicio)}" for nome, inicio, fim in zip(nomes, limites, limites[1:])]
            return f"Apara aberta {dimensoes[0]}\n" + "  |  ".join(trechos) + " mm"

        if len(aparas) == 1:
            return f"Apara {dimensoes[0]}"
        if len(aparas) > 2:
            return f"{len(aparas)} peças na folha · Apara {dimensoes[0]}"
        esquerda, direita = aparas
        texto = f"Apara E {dimensoes[0]}  |  Apara D {dimensoes[1]}"
        vao = direita.x0 - esquerda.x1
        return f"{texto}  |  Vão {mm(vao)} mm" if vao > 0.02 else texto


    def criar_documento_amostra(quantidade, dimensoes, com_apara=False):
        largura, altura = dimensoes
        margem = min(largura, altura) * 0.09
        if margem < 10:
            raise ValueError("As dimensões da amostra são pequenas demais.")
        documento = fitz.open()
        for indice in range(quantidade):
            pagina = documento.new_page(width=largura, height=altura)
            moldura = pagina.rect + (margem, margem, -margem, -margem)
            pagina.draw_rect(moldura, color=(0.66, 0.74, 0.84))
            if com_apara:
                pagina.set_trimbox(moldura)
            pagina.insert_text((margem + 7, margem + 19), "PÁGINA DE AMOSTRA", fontsize=9, color=(0.27, 0.38, 0.52))
            centro = fitz.Rect(margem, altura * 0.39, largura - margem, altura * 0.67)
            pagina.insert_textbox(centro, str(indice + 1), fontsize=min(66, margem * 1.25),
                                  align=fitz.TEXT_ALIGN_CENTER, color=(0.16, 0.34, 0.57))
        return documento


    class PreviaMontagem:
        def __init__(self, painel):
            self.caminho = ""
            self.selecao = ()
            self.amostra_atual = None
            self.chave_amostra = None
            self.face = 0
            self.total = 0
            self.zoom = 1
            self.documento = None
            self.imagem = None
            self.agendamento = None
            self.agendamento_visual = None
            self.temporarios = None
            self.chave_compressao = None
            self.chave_foto = None
            self.guias = tk.BooleanVar(value=True)
            self.ajustes_apara = {}
            self.original_var = tk.BooleanVar(value=False)
            self.regua_var = tk.BooleanVar(value=False)
            self.tipo_medicao = tk.StringVar(value="Horizontal")
            self.exibindo_original = False
            self.pontos_regua = []

            painel.columnconfigure(0, weight=1)
            painel.rowconfigure(1, weight=1)
            painel.rowconfigure(2, weight=0)
            barra_arquivo = ttk.Frame(painel)
            barra_arquivo.grid(row=0, column=0, sticky="ew", pady=(0, 8))
            self.arquivo = ttk.Label(barra_arquivo, text="Prévia simulada")
            self.arquivo.pack(side="left", fill="x", expand=True)
            self.voltar_amostra = ttk.Button(barra_arquivo, text="Voltar à amostra", command=self.usar_amostra)
            self.voltar_amostra.pack(side="right")
            self.voltar_amostra.state(["disabled"])
            self.navegador = ttk.Frame(barra_arquivo)
            self.indice_arquivo = 0
            self.ant_pdf = ttk.Button(self.navegador, text="‹", width=3,
                command=lambda: self.ver_arquivo(self.indice_arquivo - 1))
            self.ant_pdf.pack(side="left")
            self.prox_pdf = ttk.Button(self.navegador, text="›", width=3,
                command=lambda: self.ver_arquivo(self.indice_arquivo + 1))
            self.prox_pdf.pack(side="right")
            self.lista_pdf = ttk.Combobox(self.navegador, state="readonly", width=20, height=12)
            self.lista_pdf.pack(side="left", fill="x", expand=True, padx=4)
            self.lista_pdf.bind("<<ComboboxSelected>>", lambda e: self.ver_arquivo(self.lista_pdf.current()))
            area = ttk.Frame(painel)
            area.grid(row=1, column=0, sticky="nsew")
            area.columnconfigure(0, weight=1)
            area.rowconfigure(0, weight=1)
            self.canvas = tk.Canvas(area, background="#DEE6F0", highlightthickness=0)
            self.canvas.grid(row=0, column=0, sticky="nsew")
            adicionar_barra_automatica(area, self.canvas, "y", row=0, column=1)
            adicionar_barra_automatica(area, self.canvas, "x", row=1, column=0)
            self.canvas.bind("<Configure>", self.agendar_desenho)
            vincular_zoom_roda(self.canvas, lambda direcao: self.alterar_zoom(1.5 ** direcao))
            self.canvas.bind("<Button-1>", self.marcar_medida)
            self.canvas.bind("<Motion>", self.prever_medida)
            self.canvas.bind("<Leave>", lambda _evento: self.desenhar_medicao())

            rodape = ttk.Frame(painel)
            rodape.grid(row=2, column=0, sticky="ew", pady=(8, 0))
            navegacao = ttk.Frame(rodape)
            navegacao.pack(fill="x")
            self.inicio = ttk.Button(navegacao, text="<<", width=3, command=lambda: self.ir_para(0))
            self.anterior = ttk.Button(navegacao, text="<", width=3, command=lambda: self.ir_para(self.face - 1))
            self.seguinte = ttk.Button(navegacao, text=">", width=3, command=lambda: self.ir_para(self.face + 1))
            self.ultima = ttk.Button(navegacao, text=">>", width=3, command=lambda: self.ir_para(self.total - 1))
            for controle in (self.inicio, self.anterior):
                controle.pack(side="left", padx=(0, 3))
            self.pagina_digitada = tk.StringVar()
            ttk.Label(navegacao, text="Face").pack(side="left", padx=(0, 4))
            self.campo_pagina = ttk.Entry(navegacao, textvariable=self.pagina_digitada, width=5, justify="right")
            self.campo_pagina.pack(side="left")
            self.campo_pagina.bind("<Return>", self.ir_para_pagina_digitada)
            self.contador = ttk.Label(navegacao, text="/ —")
            self.contador.pack(side="left", padx=(4, 6))
            self.ir_pagina = ttk.Button(navegacao, text="Ir", width=2, command=self.ir_para_pagina_digitada)
            for controle in (self.ir_pagina, self.seguinte, self.ultima):
                controle.pack(side="left", padx=(0, 3))
            self.acoes_original = ttk.Frame(rodape)
            self.ver_original = ttk.Checkbutton(self.acoes_original, text="Ver original", variable=self.original_var,
                                                command=self.alternar_original)
            self.ver_original.pack(side="left", padx=(0, 10))
            self.regua = ttk.Checkbutton(self.acoes_original, text="Medir", variable=self.regua_var,
                                         command=self.alternar_regua)
            self.ferramentas = ferramentas = ttk.Frame(rodape)
            ferramentas.pack(fill="x", pady=(6, 0))
            self.reduzir = ttk.Button(ferramentas, text="-", width=3, command=lambda: self.alterar_zoom(1 / 1.5))
            self.aumentar = ttk.Button(ferramentas, text="+", width=3, command=lambda: self.alterar_zoom(1.5))
            self.ajustar = ttk.Button(ferramentas, text="Ajustar à janela", command=self.ajustar_zoom)
            self.ver_guias = ttk.Checkbutton(ferramentas, text="Guias de apara e sangria", variable=self.guias,
                                              command=self.desenhar_guias)
            for controle in (self.reduzir, self.aumentar, self.ajustar, self.ver_guias):
                controle.pack(side="left", padx=(0, 5))
            self.controles_amostra = ttk.Frame(rodape)
            self.controles_amostra.pack(fill="x", pady=(6, 0))
            self.paginas_amostra = tk.StringVar(value="100")
            self.formato_amostra = tk.StringVar(value=FORMATO_AMOSTRA_PADRAO)
            ttk.Label(self.controles_amostra, text="Páginas da amostra").pack(side="left")
            ttk.Spinbox(self.controles_amostra, from_=1, to=5000, width=6,
                        textvariable=self.paginas_amostra).pack(side="left", padx=(5, 12))
            ttk.Label(self.controles_amostra, text="Formato de origem").pack(side="left")
            ttk.Combobox(self.controles_amostra, values=tuple(FORMATOS_AMOSTRA), width=13, state="readonly",
                         textvariable=self.formato_amostra).pack(side="left", padx=5)
            for variavel in (self.paginas_amostra, self.formato_amostra):
                variavel.trace_add("write", self.agendar)
            self.detalhes = ttk.Label(rodape, foreground="#536781", wraplength=400)
            self.detalhes.pack(fill="x", pady=(6, 0))
            self.cotas = ttk.Label(rodape, foreground="#17478E", wraplength=360)
            self.controles_medicao = ttk.Frame(rodape)
            ttk.Label(self.controles_medicao, text="Tipo").pack(side="left", padx=(0, 4))
            seletor = ttk.Combobox(self.controles_medicao, textvariable=self.tipo_medicao,
                                  values=("Horizontal", "Vertical", "Livre"), state="readonly", width=10)
            seletor.pack(side="left", padx=(0, 8))
            seletor.bind("<<ComboboxSelected>>", lambda _evento: self.desenhar_medicao())
            self.medicao = ttk.Label(self.controles_medicao, foreground="#17478E", wraplength=240)
            self.medicao.pack(side="left", fill="x", expand=True)
            self.atualizar_botoes()

        def escolher_pdf(self):
            caminhos = filedialog.askopenfilenames(parent=root, title="Escolher PDFs ou imagens", filetypes=FILTROS_ENTRADA)
            if not caminhos:
                return False
            caminho = caminhos[0]
            try:
                with fitz.open(self.origem_original(caminho)) as entrada:
                    validar_pdf(entrada)
            except Exception as erro:
                messagebox.showerror("Abrir arquivo", str(erro), parent=root)
                return False
            if caminho != self.caminho:
                self.ajustes_apara.clear()
            self.selecao = tuple(caminhos)
            self.voltar_amostra.state(["!disabled"])
            self.controles_amostra.pack_forget()
            self.arquivo.pack_forget()
            self.navegador.pack(side="left", fill="x", expand=True, padx=(0, 6))
            self.lista_pdf.configure(values=[
                f"{i}/{len(caminhos)} · {os.path.basename(arq)}"
                for i, arq in enumerate(caminhos, 1)])
            self.ver_arquivo(0)
            return True

        def reiniciar_visualizacao(self):
            for evento in (self.agendamento, self.agendamento_visual):
                if evento is not None:
                    root.after_cancel(evento)
            self.agendamento = self.agendamento_visual = None
            self.limpar_documento()
            self.zoom = 1
            self.face = self.indice_pdf = self.total = 0
            self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), self.canvas.winfo_height()))
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
            self.pontos_regua.clear()
            self.original_var.set(False)
            self.exibindo_original = False
            self.alternar_original()
            self.atualizar_botoes()
            self.detalhes.configure(text="Carregando prévia…")

        def ver_arquivo(self, indice):
            if not 0 <= indice < len(self.selecao):
                return
            self.indice_arquivo = indice
            self.caminho = self.selecao[indice]
            self.lista_pdf.current(indice)
            self.ant_pdf.state(["disabled" if indice == 0 else "!disabled"])
            self.prox_pdf.state(["disabled" if indice + 1 == len(self.selecao) else "!disabled"])
            self.reiniciar_visualizacao()
            status.configure(text=f"Prévia {indice + 1} de {len(self.selecao)} · {os.path.basename(self.caminho)}")

        def usar_amostra(self):
            self.navegador.pack_forget()
            self.arquivo.pack(side="left", fill="x", expand=True)
            self.lista_pdf.set("")
            self.lista_pdf.configure(values=())
            self.reiniciar_visualizacao()
            self.caminho = ""
            self.selecao = ()
            self.ajustes_apara.clear()
            self.original_var.set(False)
            self.alternar_original()
            self.face = 0
            self.zoom = 1
            self.arquivo.configure(text="Prévia simulada")
            self.voltar_amostra.state(["disabled"])
            self.controles_amostra.pack(fill="x", pady=(6, 0), before=self.detalhes)
            status.configure(text="Escolha um PDF ou imagem para montar e salvar.")
            self.agendar()

        def obter_amostra(self, opcoes):
            try:
                quantidade = int(self.paginas_amostra.get())
            except ValueError:
                quantidade = 0
            if not 1 <= quantidade <= 5000:
                raise ValueError("Informe de 1 a 5.000 páginas para a amostra.")
            medidas = FORMATOS_AMOSTRA[self.formato_amostra.get()]
            dimensoes = tuple(mm * PT_POR_MM for mm in medidas)
            if opcoes.capa:
                if opcoes.capa.formato_livro:
                    dimensoes = opcoes.capa.formato_aberto
                else:
                    largura, altura = dimensoes
                    dimensoes = (2 * largura + opcoes.capa.lombada +
                                 opcoes.capa.orelha_esquerda + opcoes.capa.orelha_direita, altura)
            chave = (quantidade, dimensoes)
            if self.chave_amostra != chave:
                nova = criar_documento_amostra(quantidade, dimensoes)
                if self.amostra_atual is not None:
                    self.amostra_atual.close()
                self.amostra_atual, self.chave_amostra = nova, chave
            return self.amostra_atual

        def ajustar_apara_capa(self):
            if not self.caminho and not self.escolher_pdf():
                return
            janela = None
            try:
                capa = ler_capa()
                with fitz.open(self.origem()) as entrada:
                    validar_pdf(entrada)
                    indice = min(self.face, len(entrada) - 1)
                    pagina = entrada[indice]
                    apara_visual_capa(pagina, capa, self.ajustes_apara.get(indice))
                    janela = centralizar_ao_abrir(tk.Toplevel(root))

                    def aplicar(origem):
                        self.ajustes_apara[indice] = origem
                        self.agendar()

                    EditorAparaCapa(janela, pagina, capa, self.ajustes_apara.get(indice), aplicar)
                    janela.grab_set()
                    root.wait_window(janela)
            except Exception as erro:
                if janela is not None and janela.winfo_exists():
                    janela.destroy()
                messagebox.showerror("Ajuste de apara", str(erro), parent=root)

        def origem_original(self, caminho):
            if os.path.splitext(caminho)[1].lower() not in EXTENSOES_FOTO:
                return caminho
            dados = os.stat(caminho)
            chave = (caminho, dados.st_size, dados.st_mtime_ns)
            if self.temporarios is None:
                self.temporarios = tempfile.TemporaryDirectory(prefix="montador_")
            destino = os.path.join(self.temporarios.name, "foto.pdf")
            if self.chave_foto != chave:
                with abrir_documento_entrada(caminho) as documento:
                    documento.save(destino + ".tmp")
                os.replace(destino + ".tmp", destino)
                self.chave_foto = chave
            return destino

        def origem(self, caminho=None):
            caminho = caminho or self.caminho
            if not comprimir_entrada_var.get():
                return self.origem_original(caminho)
            dados = os.stat(caminho)
            resolucao = int(compressao_dpi_var.get())
            chave = (caminho, dados.st_size, dados.st_mtime_ns, resolucao)
            if self.temporarios is None:
                self.temporarios = tempfile.TemporaryDirectory(prefix="montador_")
            destino = os.path.join(self.temporarios.name, "entrada.pdf")
            if self.chave_compressao != chave:
                self.chave_compressao = None
                self.detalhes.configure(text=f"Comprimindo PDF de entrada em {resolucao} DPI…")
                root.update_idletasks()
                comprimir_pdf(self.origem_original(caminho), destino, resolucao)
                self.chave_compressao = chave
            return destino

        def agendar(self, *_args):
            if self.agendamento is not None:
                root.after_cancel(self.agendamento)
            self.agendamento = root.after(220, self.atualizar)

        def ir_para_pagina_digitada(self, _evento=None):
            texto = self.pagina_digitada.get().strip()
            try:
                numero = int(texto)
            except ValueError:
                numero = 0
            if 1 <= numero <= self.total:
                self.ir_para(numero - 1)
            elif self.total:
                messagebox.showerror("Face inválida", f"Informe um número entre 1 e {self.total}.", parent=root)
                self.campo_pagina.focus_set()
                self.campo_pagina.selection_range(0, tk.END)

        def ir_para(self, face):
            self.face = max(0, min(face, self.total - 1))
            self.pontos_regua.clear()
            self.agendar()

        def controles_capa(self, modo_capa):
            if modo_capa:
                self.acoes_original.pack(fill="x", before=self.ferramentas, pady=(6, 0))
            else:
                self.acoes_original.pack_forget()
                self.original_var.set(False)
                self.alternar_original()

        def alternar_original(self):
            if self.original_var.get():
                self.regua.pack(side="left")
            else:
                self.regua.pack_forget()
                self.regua_var.set(False)
            self.alternar_regua()
            self.agendar()

        def alternar_regua(self):
            self.pontos_regua.clear()
            self.desenhar_medicao()

        def regua_ativa(self):
            return self.exibindo_original and self.imagem is not None and self.regua_var.get()

        def ponto_medicao(self, evento):
            if not self.regua_ativa():
                return None
            ponto = ponto_da_pagina(self.canvas, evento, self.escala, self.x_imagem, self.y_imagem)
            return ponto if self.documento[self.indice_pdf].rect.contains(ponto) else None

        def marcar_medida(self, evento):
            ponto = self.ponto_medicao(evento)
            if ponto is None:
                return
            if len(self.pontos_regua) == 2:
                self.pontos_regua.clear()
            self.pontos_regua.append(ponto)
            self.desenhar_medicao()

        def prever_medida(self, evento):
            if len(self.pontos_regua) == 1 and self.regua_ativa():
                self.desenhar_medicao(self.ponto_medicao(evento))

        def desenhar_medicao(self, candidato=None):
            self.canvas.delete("medicao")
            if not self.regua_ativa():
                self.controles_medicao.pack_forget()
                self.canvas.configure(cursor="")
                return
            if not self.controles_medicao.winfo_manager():
                self.canvas.configure(cursor="crosshair")
                self.controles_medicao.pack(fill="x", pady=(4, 0))
            pontos = self.pontos_regua.copy()
            if len(pontos) == 1 and candidato is not None:
                pontos.append(candidato)
            if len(pontos) == 2:
                a, b = pontos
                tipo = self.tipo_medicao.get()
                if tipo == "Horizontal":
                    pontos[1] = fitz.Point(b.x, a.y)
                elif tipo == "Vertical":
                    pontos[1] = fitz.Point(a.x, b.y)

            posicoes = [(self.x_imagem + p.x * self.escala, self.y_imagem + p.y * self.escala)
                        for p in pontos]
            texto = "Clique no primeiro ponto da medida."
            if len(pontos) == 1:
                texto = "Clique no segundo ponto da medida."
            elif len(pontos) == 2:
                a, b = pontos
                dx, dy = abs(b.x - a.x), abs(b.y - a.y)
                texto = (f"Distância {math.hypot(dx, dy) / PT_POR_MM:.2f} mm  |  "
                         f"X {dx / PT_POR_MM:.2f} mm  |  Y {dy / PT_POR_MM:.2f} mm").replace(".", ",")
                self.canvas.create_line(*posicoes[0], *posicoes[1], fill="#FFFFFF", width=4, tags="medicao")
                self.canvas.create_line(*posicoes[0], *posicoes[1], fill="#1261D3", width=2, tags="medicao")
            for x, y in posicoes:
                self.canvas.create_oval(x - 3, y - 3, x + 3, y + 3,
                                        outline="#FFFFFF", fill="#1261D3", tags="medicao")
            self.medicao.configure(text=texto)

        def atualizar(self):
            self.agendamento = None
            self.limpar_documento()
            self.total = 0
            self.exibindo_original = False
            temporario = None
            try:
                if self.caminho and montagem_var.get() == MONTAGEM_CAPA and self.original_var.get():
                    temporario = fitz.open(self.origem_original(self.caminho))
                    validar_pdf(temporario)
                    self.total = len(temporario)
                    self.face = min(self.face, self.total - 1)
                    self.indice_pdf = self.face
                    self.documento, temporario = temporario, None
                    self.exibindo_original = True
                    caixa = self.documento[self.indice_pdf].rect
                    dimensoes = f"{caixa.width / PT_POR_MM:.2f} × {caixa.height / PT_POR_MM:.2f} mm".replace(".", ",")
                    self.detalhes.configure(text=f"PDF original  |  {dimensoes}")
                    self.desenhar()
                    return
                opcoes = ler_opcoes()
                aviso_marcas = ""
                origem = fitz.open(self.origem()) if self.caminho else self.obter_amostra(opcoes)
                with (origem if self.caminho else nullcontext(origem)) as entrada:
                    validar_pdf(entrada)
                    self.total = contar_faces(opcoes.montagem, len(entrada))
                    self.face = min(self.face, self.total - 1)
                    aparas = {}
                    posicoes = {}
                    if opcoes.marcas:
                        opcoes.marcas.cortadas = set()
                    temporario = fitz.open()
                    nome = os.path.splitext(os.path.basename(self.caminho))[0] if self.caminho else "Livro_Exemplo"
                    montar_documento(entrada, temporario, nome, opcoes, face=self.face, aparas=aparas, posicoes=posicoes)
                    if marcas_individuais:
                        indice = self.face % len(temporario)
                        try:
                            desenhar_marcas_configuradas(temporario[indice], ler_marcas_individuais(marcas_individuais),
                                                         nome, self.face + 1, self.total)
                        except (ValueError, RuntimeError) as erro:
                            aviso_marcas = f"\nRevise as marcas d’água: {erro}"
                self.indice_pdf = self.face % len(temporario)
                self.documento = temporario
                temporario = None
                self.aparas = aparas[self.indice_pdf]
                folha_atual = self.documento[self.indice_pdf].rect
                matriz = fitz.Matrix(opcoes.giro)
                deslocada = folha_atual * ~matriz
                inversa = ~matriz * fitz.Matrix(1,0,0,1,-deslocada.x0,-deslocada.y0)
                naturais = [r * inversa for r in self.aparas]
                naturais,transformacao = aparas.get((self.indice_pdf,"geometria"),(naturais,~inversa))
                inversa = ~transformacao
                self.poligonos_apara = [[p*transformacao for p in (r.tl,r.tr,r.br,r.bl,r.tl)] for r in naturais]
                capa = aparas.get("capa_ajustada", opcoes.capa)
                self.vincos = capa.vincos(naturais[0]) if capa else []
                self.segmentos_vinco = [(tipo,fitz.Point(x,naturais[0].y0)*~inversa,
                                         fitz.Point(x,naturais[0].y1)*~inversa) for tipo,x in self.vincos]
                cotas = formatar_cotas_guias(naturais if capa else self.aparas, capa, self.vincos)
                self.cotas.configure(text=f"{LEGENDA_GUIAS}\n{cotas}")
                self.ver_guias.configure(text="Guias de capa e sangria" if capa else "Guias de apara e sangria")
                folha = self.documento[self.indice_pdf].rect
                unidade_folha = PT_POR_MM if formato_var.get() in FORMATOS_CAPA_GRANDES else MM
                medida = f"{folha.width / unidade_folha:.1f} × {folha.height / unidade_folha:.1f} mm".replace(".", ",")
                if capa:
                    apara = self.aparas[0]
                    unidade = PT_POR_MM if capa.formato_livro else MM
                    medida += (f"\nApara da capa {apara.width / unidade:.2f} × {apara.height / unidade:.2f} mm"
                               f"  |  Lombada {capa.lombada / unidade:.2f} mm").replace(".", ",")
                if "escala" in aparas:
                    medida += f"\nEscala da arte: {aparas['escala']:.1%}".replace(".", ",")
                if opcoes.montagem in MONTAGENS_DUPLEX:
                    lado = "Frente" if self.face % 2 == 0 else "Verso"
                    medida += f"  |  Folha {self.face // 2 + 1}  |  {lado}"
                if opcoes.montagem == GRADES[1]:
                    medida += "  |  " + resumo_cartoes(self.aparas)
                elif opcoes.montagem == GRADES[0]:
                    medida += f"  |  {len(self.aparas)} peças por folha"
                if len(self.aparas) == 2 and opcoes.montagem in MONTAGENS_COM_ESPACO and opcoes.espaco > 0 and opcoes.sangria > 0:
                    esquerda, direita = self.aparas
                    largura_sangria = calcular_sangria_no_vao(esquerda, direita, opcoes.sangria)
                    medida += f"\nSangria no vão até {largura_sangria / MM:.2f} mm por lado".replace(".", ",")
                if opcoes.marcas and self.indice_pdf in opcoes.marcas.cortadas:
                    medida += "\nParte das marcas fica fora da folha. Revise a área branca, o recuo ou o comprimento."
                medida += resumo_deslocamento(opcoes, posicoes.get(self.indice_pdf), self.aparas, folha)
                self.detalhes.configure(text=medida + aviso_marcas)
                self.desenhar()
            except Exception as erro:
                self.limpar_documento()
                self.detalhes.configure(text=f"Prévia indisponível. {erro}")
            finally:
                if temporario is not None:
                    temporario.close()
                self.atualizar_botoes()
                self.desenhar_medicao()

        def atualizar_botoes(self):
            self.pagina_digitada.set(str(self.face + 1) if self.total else "")
            self.contador.configure(text=f"/ {self.total}" if self.total else "/ —")
            for controle, ativo in (
                (self.campo_pagina, self.total > 0),
                (self.ir_pagina, self.total > 0),
                (self.inicio, self.total > 0 and self.face > 0),
                (self.anterior, self.total > 0 and self.face > 0),
                (self.seguinte, self.face + 1 < self.total),
                (self.ultima, self.face + 1 < self.total),
                (self.reduzir, self.documento is not None and self.zoom > 1),
                (self.aumentar, self.documento is not None and self.zoom < 5),
                (self.ajustar, self.documento is not None and self.zoom > 1),
                (self.ver_guias, self.documento is not None and not self.exibindo_original),
                (self.ver_original, bool(self.caminho)),
                (self.regua, self.exibindo_original and self.documento is not None),
            ):
                controle.state(["!disabled"] if ativo else ["disabled"])

        def alterar_zoom(self, fator):
            self.zoom = max(1, min(5, self.zoom * fator))
            self.desenhar()
            self.atualizar_botoes()

        def ajustar_zoom(self):
            self.zoom = 1
            self.desenhar()
            self.atualizar_botoes()

        def agendar_desenho(self, _event):
            if self.agendamento_visual is not None:
                root.after_cancel(self.agendamento_visual)
            self.agendamento_visual = root.after(80, self.desenhar)

        def desenhar(self):
            if self.agendamento_visual is not None:
                root.after_cancel(self.agendamento_visual)
                self.agendamento_visual = None
            if self.documento is None:
                return
            folha = self.documento[self.indice_pdf]
            resultado = desenhar_pagina_canvas(self.canvas, folha, self.zoom)
            if resultado is not None:
                self.imagem, self.escala, self.x_imagem, self.y_imagem = resultado
                self.desenhar_guias()
                self.desenhar_medicao()

        def desenhar_guias(self):
            self.canvas.delete("aparas")
            if self.imagem is None or self.exibindo_original or not self.guias.get():
                self.cotas.pack_forget()
                return
            if not self.cotas.winfo_manager():
                self.cotas.pack(fill="x", pady=(4, 0))
            pagina = self.documento[self.indice_pdf]
            desenhar_sangria_canvas(self.canvas, pagina, self.escala, self.x_imagem, self.y_imagem)
            for pontos in self.poligonos_apara:
                coords = [(self.x_imagem+p.x*self.escala,self.y_imagem+p.y*self.escala) for p in pontos]
                self.canvas.create_line(*coords,fill=COR_GUIA_APARA,dash=(5,3),tags="aparas")
            if self.vincos:
                for tipo, a, b in self.segmentos_vinco:
                    cor = "#A21CAF" if tipo == "lombada" else "#BE5108"
                    self.canvas.create_line(self.x_imagem+a.x*self.escala,self.y_imagem+a.y*self.escala,
                                            self.x_imagem+b.x*self.escala,self.y_imagem+b.y*self.escala,
                                            fill=cor,dash=(5,3),width=2,tags="aparas")

        def limpar_documento(self):
            self.cotas.pack_forget()
            self.canvas.delete("all")
            self.canvas.configure(scrollregion=())
            self.liberar_documento()

        def liberar_documento(self):
            self.imagem = None
            if self.documento is not None:
                self.documento.close()
                self.documento = None

        def fechar(self):
            # Os controles filhos já foram destruídos pelo Tk.
            for evento in (self.agendamento, self.agendamento_visual):
                if evento is not None:
                    try:
                        root.after_cancel(evento)
                    except (tk.TclError, ValueError):
                        pass
            self.agendamento = self.agendamento_visual = None
            self.liberar_documento()
            if self.amostra_atual is not None:
                self.amostra_atual.close()
                self.amostra_atual = None
            if self.temporarios is not None:
                self.temporarios.cleanup()
                self.temporarios = None

    def validar_pdf(doc):
        if not doc.is_pdf or len(doc) == 0:
            raise ValueError("Selecione um PDF com pelo menos uma página.")
        if doc.needs_pass:
            raise ValueError("O PDF está protegido por senha.")


    def atualizar_progresso(valor):
        progress_bar["value"] = valor
        root.update_idletasks()


    def montar_arquivo(caminho, saida, opcoes, marcas):
        pasta = os.path.dirname(caminho)
        nome = os.path.splitext(os.path.basename(caminho))[0]
        temporario = None
        try:
            atualizar_progresso(0)
            with fitz.open(previa.origem(caminho)) as doc, fitz.open() as out:
                validar_pdf(doc)
                total = contar_faces(opcoes.montagem, len(doc))
                progress_bar["maximum"] = total // (2 if opcoes.montagem == MONTAGEM_DESLOCADA else 1)
                montar_documento(doc, out, nome, opcoes, progresso=atualizar_progresso)
                for numero, pagina in enumerate(out, 1):
                    desenhar_marcas_configuradas(pagina, marcas, nome, numero, len(out))
                fd, temporario = tempfile.mkstemp(prefix=".montador_", suffix=".pdf", dir=pasta)
                os.close(fd)
                with ExitStack() as recursos:
                    acoes = [a for a,v in fechamento_individual.items() if v.get()]
                    final = executar_fechamento(out, recursos, acoes)
                    convertido = converter_saida(final,recursos,saida_individual["padrao"].get(),saida_individual["ps"].get(),saida_individual["icc"].get())
                    if convertido is final:
                        final.save(temporario, garbage=4, deflate=True, clean=True)
                    else:
                        shutil.copyfile(convertido.name,temporario)
            os.replace(temporario, saida)
        finally:
            if temporario and os.path.exists(temporario):
                os.unlink(temporario)

    def processar():
        if not app.permitir_trabalho():
            return
        if not previa.caminho and not previa.escolher_pdf():
            return
        caminhos = previa.selecao or (previa.caminho,)
        try:
            opcoes = ler_opcoes()
            editor_marcas_individual.guardar_marca()
            marcas = ler_marcas_individuais(marcas_individuais)
        except Exception as erro:
            messagebox.showerror("Configuração da montagem", str(erro), parent=root)
            return
        sufixo = sufixo_montagem(opcoes.montagem)
        pasta_grupo = None
        if agrupar_var.get():
            pasta_grupo = filedialog.askdirectory(parent=root, title="Salvar PDF agrupado em…",
                                                   initialdir=os.path.dirname(caminhos[0]))
            if not pasta_grupo:
                return
        reservados = {os.path.normcase(os.path.abspath(c)) for c in caminhos}

        def destino_livre(base):
            destino = base + ".pdf"
            numero = 2
            while os.path.normcase(os.path.abspath(destino)) in reservados or os.path.exists(destino):
                destino = f"{base}_{numero}.pdf"
                numero += 1
            return destino

        saidas = []
        falhas = []
        for indice, caminho in enumerate(caminhos, 1):
            status.configure(text=f"Montando {indice}/{len(caminhos)} · {os.path.basename(caminho)}")
            try:
                saida = destino_livre(os.path.splitext(caminho)[0] + "_montado_" + sufixo)
                montar_arquivo(caminho, saida, opcoes, marcas)
                saidas.append(saida)
            except Exception as erro:
                falhas.append(f"{os.path.basename(caminho)} — {erro}")
        resumo = f"{len(saidas)} de {len(caminhos)} montados na pasta de origem."
        if falhas:
            status.configure(text=resumo)
            aviso = "Agrupamento cancelado por falha na montagem." if pasta_grupo else ""
            messagebox.showerror("Falhas na montagem", "\n".join([resumo, aviso, *falhas]), parent=root)
            return
        if pasta_grupo:
            destino = destino_livre(os.path.join(pasta_grupo, "Agrupado_montado_" + sufixo))
            status.configure(text="Agrupando PDFs…")
            root.update_idletasks()
            try:
                with tempfile.TemporaryDirectory(dir=pasta_grupo) as pasta:
                    temporario = os.path.join(pasta, "agrupado.pdf")
                    with fitz.open() as grupo:
                        for saida in saidas:
                            with fitz.open(saida) as pdf:
                                grupo.insert_pdf(pdf)
                        grupo.save(temporario, garbage=3, deflate=True)
                    os.replace(temporario, destino)
                resumo += "\n" + destino
            except Exception as erro:
                messagebox.showerror("Falha ao agrupar", f"{resumo}\n{erro}", parent=root)
                return
        elif len(saidas) == 1:
            resumo = "Salvo na pasta do original\n" + os.path.basename(saidas[0])
        status.configure(text=resumo)
        if messagebox.askyesno(
            "Montagem concluída",
            f"{resumo}\n\nDeseja limpar a área de montagem?\n"
            "A seleção e a prévia serão limpas. Os arquivos salvos serão mantidos.",
            parent=root, default="no"
        ):
            previa.usar_amostra()
            previa.indice_arquivo = 0
            progress_bar["value"] = 0



    def atualizar_lombada(*_args):
        if lombada_manual_var.get():
            campos_lombada_automatica.grid_remove()
            campos_lombada_manual.grid()
        else:
            campos_lombada_manual.grid_remove()
            campos_lombada_automatica.grid()
        try:
            largura = ler_lombada()
        except ValueError as erro:
            lombada_resultado.configure(text=str(erro), foreground="#B91C1C")
        else:
            ajuste = "valor manual" if lombada_manual_var.get() else "+1 mm, mínimo 3 mm"
            texto = f"Lombada {largura:.2f} mm  |  {ajuste}".replace(".", ",")
            lombada_resultado.configure(text=texto, foreground="#17478E")


    def atualizar_capa(*_args):
        if capa_orelha_var.get():
            frame_orelhas.grid()
        else:
            frame_orelhas.grid_remove()


    def atualizar_medida_capa(*_args):
        if not capa_usar_medida_var.get():
            frame_medida_livro.grid_remove()
            resumo_capa.grid_remove()
            return
        frame_medida_livro.grid()
        resumo_capa.grid()
        try:
            largura, altura = ler_capa().formato_aberto
        except ValueError as erro:
            medida_aberta_label.configure(text=str(erro), foreground="#B91C1C")
            ajustar_apara_btn.state(["disabled"])
        else:
            ajustar_apara_btn.state(["!disabled"])
            medida = f"Apara aberta {largura / PT_POR_MM:.2f} × {altura / PT_POR_MM:.2f} mm".replace(".", ",")
            medida_aberta_label.configure(text=medida, foreground="#17478E")


    def on_montagem_change(*_args):
        montagem = montagem_var.get()
        if montagem in GRADES and not previa.caminho:
            previa.formato_amostra.set("Cartão 90×50")
        for controle in (label_espaco, entry_espaco):
            if montagem in MONTAGENS_COM_ESPACO:
                controle.grid()
            else:
                controle.grid_remove()
        if montagem == GRADES[1]:
            girar_cartao_check.grid()
        else:
            girar_cartao_check.grid_remove()
        modo_capa = montagem == MONTAGEM_CAPA
        for controle in (frame_capa, marcas_dobra_check):
            if modo_capa:
                controle.grid()
            else:
                controle.grid_remove()
        if not modo_capa and abas_individuais.select() == str(secao_capa):
            abas_individuais.select(secao_tipo)
        if modo_capa:
            abas_individuais.add(secao_capa)
        else:
            abas_individuais.hide(secao_capa)
        atualizar_campos_marcas()
        previa.controles_capa(modo_capa)


    def controle_medida(pai, variavel, minimo, maximo, passo, permitir_digitar=False):
        quadro = ttk.Frame(pai)

        def mudar(delta):
            try:
                valor = ler_numero(variavel, "Medida")
            except ValueError:
                valor = minimo if math.isfinite(minimo) else 0
            variavel.set(f"{min(maximo, max(minimo, valor + delta)):.2f}".rstrip("0").rstrip(".").replace(".", ","))

        ttk.Entry(quadro, width=7 if permitir_digitar else 5, justify="right", textvariable=variavel,
                  state="normal" if permitir_digitar else "readonly").pack(side="left")
        ttk.Button(quadro, text="−", width=2, command=lambda: mudar(-passo)).pack(side="left")
        ttk.Button(quadro, text="+", width=2, command=lambda: mudar(passo)).pack(side="left")
        return quadro


    @dataclass(frozen=True)
    class MarcaConfigurada:
        tipo: str
        texto: str
        horizontal: str
        vertical: str
        referencia: str
        recuo: float
        fonte: float
        cor: tuple
        largura: float
        altura: float

        aplicar_em: str = "Todas"
        intervalos: tuple = ()
        dx: float = 0
        dy: float = 0
        giro: float = 0

        def inclui_pagina(self, numero):
            if self.aplicar_em == "Pares":
                return numero % 2 == 0
            if self.aplicar_em == "Ímpares":
                return numero % 2 == 1
            if self.aplicar_em == "Específicas":
                return any(inicio <= numero <= fim for inicio, fim in self.intervalos)
            return True


    def intervalos_da_marca(expressao):
        intervalos = []
        for trecho in re.split(r"[,;]", expressao):
            partes = re.fullmatch(r"\s*([0-9]+)(?:\s*[-–]\s*([0-9]+))?\s*", trecho)
            if partes:
                inicio = int(partes[1])
                fim = int(partes[2] or inicio)
                if 0 < inicio <= fim:
                    intervalos.append((inicio, fim))
                    continue
            raise ValueError("Páginas inválidas. Use números a partir de 1, por exemplo 10 ou 3, 11-20.")
        return tuple(intervalos)


    def desenhar_marca_configurada(pagina, marca, texto, area):
        if marca.giro % 90:
            with fitz.open() as camada:
                folha = camada.new_page(width=area.width,height=area.height)
                local = replace(marca,giro=0,dx=0,dy=0,horizontal="Centro",vertical="Meio",recuo=0)
                desenhar_marca_configurada(folha,local,texto,folha.rect)
                clip = fitz.Rect()
                for _,bbox in folha.get_bboxlog():
                    clip |= fitz.Rect(bbox)
                clip &= folha.rect
                if clip.is_empty:
                    return
                caixa = clip * fitz.Matrix(marca.giro)
                fx = ("Esquerda","Centro","Direita").index(marca.horizontal)/2
                fy = ("Topo","Meio","Base").index(marca.vertical)/2
                x = area.x0 + marca.dx + marca.recuo + fx*(area.width-caixa.width-2*marca.recuo)
                y = area.y0 + marca.dy + marca.recuo + fy*(area.height-caixa.height-2*marca.recuo)
                destino = fitz.Rect(x,y,x+caixa.width,y+caixa.height)
                pagina.show_pdf_page(destino,camada,0,clip=clip,rotate=-marca.giro)
            return
        if marca.giro or marca.dx or marca.dy:
            # Desenha localmente na referência inversamente girada e posiciona
            # a camada vetorial no PDF com a mesma escala.
            w,h = area.width,area.height
            angulo = marca.giro % 360
            horizontal = ("Esquerda","Centro","Direita").index(marca.horizontal)
            vertical = ("Topo","Meio","Base").index(marca.vertical)
            for _ in range(int(angulo//90)):
                horizontal,vertical = vertical,2-horizontal
            if angulo % 180:
                w,h = h,w
            with fitz.open() as camada:
                folha = camada.new_page(width=w,height=h)
                local = replace(marca, giro=0, dx=0, dy=0,
                                horizontal=("Esquerda","Centro","Direita")[horizontal],
                                vertical=("Topo","Meio","Base")[vertical])
                desenhar_marca_configurada(folha,local,texto,folha.rect)
                destino = area + (marca.dx,marca.dy,marca.dx,marca.dy)
                pagina.show_pdf_page(destino,camada,0,rotate=-angulo)
            return
        if marca.tipo == "Texto":
            desenhar_marca_personalizada(pagina, area, MarcaDagua(
                texto, marca.fonte, marca.horizontal, marca.vertical, marca.cor), 0, recuo=marca.recuo)
            return
        try:
            from reportlab.graphics import renderPDF
            from reportlab.graphics.barcode import createBarcodeDrawing
        except ImportError:
            raise ValueError("Para gerar QR Code e código de barras, instale reportlab (pip install reportlab).") from None

        largura, altura, recuo = marca.largura, marca.altura, marca.recuo
        sobra_x = area.width - largura - 2 * recuo
        sobra_y = area.height - altura - 2 * recuo
        if min(sobra_x, sobra_y) < 0:
            raise ValueError(f"{marca.tipo} não cabe na área de referência. Reduza o tamanho ou o recuo.")
        x = area.x0 + recuo + sobra_x * ("Esquerda", "Centro", "Direita").index(marca.horizontal) / 2
        y = area.y0 + recuo + sobra_y * ("Topo", "Meio", "Base").index(marca.vertical) / 2
        destino = fitz.Rect(x, y, x + largura, y + altura)
        if marca.tipo == "QR Code":
            desenho = createBarcodeDrawing("QR", value=texto, barWidth=largura, barHeight=altura,
                                           barBorder=4, barLevel="M")
        else:
            if not texto.isascii() or not texto.isprintable():
                raise ValueError("Code 128 aceita caracteres ASCII imprimíveis. Revise o conteúdo do código de barras.")
            desenho = createBarcodeDrawing("Code128", value=texto, width=largura, height=altura, quiet=True)
        with fitz.open("pdf", renderPDF.drawToString(desenho)) as codigo:
            pagina.draw_rect(destino, color=None, fill=(1, 1, 1), overlay=True)
            pagina.show_pdf_page(destino, codigo, 0, overlay=True)


    def desenhar_marcas_configuradas(pagina, marcas, nome_arquivo, numero, total):
        marcas = [m for m in marcas or () if m.inclui_pagina(numero)]
        if not marcas:
            return
        valores = {"{nomepdf}": nome_arquivo, "{pagina}": str(numero), "{paginas}": str(numero),
                   "{total}": str(total), "{pagina/total}": f"{numero}/{total}",
                   "{total/paginas}": f"{numero}/{total}"}

        origem = pagina.cropbox_position
        apara = (pagina.trimbox - (origem.x, origem.y, origem.x, origem.y)) * pagina.rotation_matrix
        apara &= pagina.rect
        if apara.is_empty:
            apara = pagina.rect

        def desenhar(destino):
            for marca in marcas:
                texto = re.sub(r"\{[^{}]*\}", lambda token: valores.get(token[0], token[0]), marca.texto)
                area = apara if marca.referencia == "Apara (TrimBox)" else destino.rect
                desenhar_marca_configurada(destino, marca, texto, area)

        rotacao = pagina.rotation
        if rotacao == 0:
            desenhar(pagina)
            return
        with fitz.open() as camada:
            visual = camada.new_page(width=pagina.rect.width, height=pagina.rect.height)
            desenhar(visual)
            pagina.set_rotation(0)
            try:
                pagina.show_pdf_page(pagina.rect, camada, 0, rotate=rotacao, overlay=True)
            finally:
                pagina.set_rotation(rotacao)


    ACOES = ("Continuar", "Comprimir PDF", "Fontes em contornos", "Converter em grayscale")
    PADROES_PDF = ("PDF", "PDF/X-1a", "PDF/X-4")

    def converter_saida(doc, recursos, formato, ps, icc):
        if formato=="PDF" and not ps:
            return doc
        gs = localizar_ghostscript()
        if not gs:
            raise ValueError("Instale Ghostscript para executar o fechamento.")
        tmp = recursos.enter_context(tempfile.TemporaryDirectory(prefix="destilacao_"))
        entrada = os.path.join(tmp,"entrada.pdf")
        doc.save(entrada)
        flags = getattr(subprocess,"CREATE_NO_WINDOW",0)
        def rodar(args):
            proc = subprocess.run([gs,"-q","-dBATCH","-dNOPAUSE","-dSAFER","-dAutoRotatePages=/None",*args],
                                  cwd=tmp,capture_output=True,creationflags=flags)
            if proc.returncode:
                detalhe = (proc.stdout+proc.stderr).decode(errors="replace")
                raise ValueError("Ghostscript: "+detalhe[:1200])
        if ps:
            rodar(["-sDEVICE=ps2write","-sOutputFile=intermediario.ps","-f",entrada])
            entrada = "intermediario.ps"
        args = ["-sDEVICE=pdfwrite","-sOutputFile=final.pdf"]
        if formato != "PDF":
            versao = subprocess.check_output([gs,"--version"],creationflags=flags).decode().strip()
            if tuple(map(int,versao.split(".")[:2])) < (10,5):
                raise ValueError("PDF/X requer Ghostscript 10.05 ou superior.")
            with open(icc,"rb") as f:
                cab = f.read(128)
            if cab[16:20]!=b"CMYK" or cab[36:40]!=b"acsp" or cab[12:16]!=b"prtr":
                raise ValueError("Selecione o perfil ICC CMYK de saída da gráfica.")
            shutil.copyfile(icc,os.path.join(tmp,"saida.icc"))
            versao_x = "PDF/X-4" if formato=="PDF/X-4" else "PDF/X-1a:2001"
            identificador = os.path.splitext(os.path.basename(icc))[0].encode().hex()
            prefixo = f"""%!
    [ /Title (Fechamento) /Trapped /False /GTS_PDFXVersion ({versao_x}) /DOCINFO pdfmark
    [/_objdef {{perfil}} /type /stream /OBJ pdfmark
    [{{perfil}} << /N 4 >> /PUT pdfmark
    [{{perfil}} (saida.icc) (r) file /PUT pdfmark
    [/_objdef {{intencao}} /type /dict /OBJ pdfmark
    [{{intencao}} << /Type /OutputIntent /S /GTS_PDFX /OutputConditionIdentifier <{identificador}> /Info <{identificador}> /DestOutputProfile {{perfil}} >> /PUT pdfmark
    [{{Catalog}} << /OutputIntents [{{intencao}}] >> /PUT pdfmark
    """
            with open(os.path.join(tmp,"perfil.ps"),"w",encoding="ascii") as f:
                f.write(prefixo)
            args += ["-dPDFX="+("4" if formato=="PDF/X-4" else "1"),"-sColorConversionStrategy=CMYK",
                     "-sOutputICCProfile=saida.icc","--permit-file-read=saida.icc","-f","perfil.ps"]
        rodar(args+["-f",entrada])
        final = recursos.enter_context(fitz.open(os.path.join(tmp,"final.pdf")))
        if len(final)!=len(doc):
            raise ValueError("A destilação alterou a quantidade de páginas.")
        if formato!="PDF" and final.xref_get_key(final.pdf_catalog(),"OutputIntents")[0]=="null":
            raise ValueError("Falha ao gravar a intenção de saída do PDF/X.")
        return final


    def executar_fechamento(doc, recursos, acoes):
        if not acoes or acoes == ["Continuar"]:
            return doc
        tmp = recursos.enter_context(tempfile.TemporaryDirectory(prefix="fechamento_"))
        destino = os.path.join(tmp, "resultado.pdf")
        if any(a in acoes for a in ACOES[2:]):
            gs = next((p for nome in ("gswin64c", "gswin32c", "gs")
                       if (p := shutil.which(nome))), None)
            if not gs:
                candidatos = sorted(glob.glob(os.path.join(os.environ.get("ProgramFiles", ""), "gs", "gs*", "bin", "gswin64c.exe")))
                gs = candidatos[-1] if candidatos else None
            if not gs:
                raise ValueError("Instale o Ghostscript para converter cores ou fontes.")
            entrada = os.path.join(tmp, "entrada.pdf")
            doc.save(entrada)
            cmd = [gs, "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=pdfwrite",
                   "-dAutoRotatePages=/None", "-sOutputFile=" + destino]
            if ACOES[2] in acoes:
                cmd.append("-dNoOutputFonts")
            if ACOES[3] in acoes:
                cmd.extend(["-sColorConversionStrategy=Gray", "-dProcessColorModel=/DeviceGray"])
            subprocess.run(cmd + ["-f", entrada], check=True, stdout=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            doc = recursos.enter_context(fitz.open(destino))
        if ACOES[1] in acoes:
            compacto = os.path.join(tmp, "compacto.pdf")
            doc.save(compacto, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True)
            doc = recursos.enter_context(fitz.open(compacto))
        return doc


    def centralizar_ao_abrir(janela):
        def posicionar():
            if not janela.winfo_exists():
                return
            janela.update_idletasks()
            pai = janela.master
            if isinstance(janela, tk.Toplevel) and janela.transient():
                pai = janela.nametowidget(str(janela.transient()))
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes as wt
                class MonitorInfo(ctypes.Structure):
                    _fields_ = [("size",wt.DWORD),("monitor",wt.RECT),("work",wt.RECT),("flags",wt.DWORD)]
                api = ctypes.windll.user32
                api.GetAncestor.argtypes = [wt.HWND,wt.UINT]
                api.GetAncestor.restype = wt.HWND
                api.MonitorFromWindow.argtypes = [wt.HWND,wt.DWORD]
                api.MonitorFromWindow.restype = wt.HANDLE
                api.GetMonitorInfoW.argtypes = [wt.HANDLE,ctypes.POINTER(MonitorInfo)]
                api.GetWindowRect.argtypes = [wt.HWND,ctypes.POINTER(wt.RECT)]
                api.SetWindowPos.argtypes = [wt.HWND,wt.HWND,ctypes.c_int,ctypes.c_int,
                                             ctypes.c_int,ctypes.c_int,wt.UINT]
                hwnd = api.GetAncestor(janela.winfo_id(),2)
                dono = api.GetAncestor(pai.winfo_id(),2) if pai else hwnd
                info = MonitorInfo()
                info.size = ctypes.sizeof(info)
                caixa = wt.RECT()
                if api.GetMonitorInfoW(api.MonitorFromWindow(dono,2),ctypes.byref(info)) and api.GetWindowRect(hwnd,ctypes.byref(caixa)):
                    area = info.work
                    x = area.left + max(0,(area.right-area.left-(caixa.right-caixa.left))//2)
                    y = area.top + max(0,(area.bottom-area.top-(caixa.bottom-caixa.top))//2)
                    if api.SetWindowPos(hwnd,None,x,y,0,0,0x0015):
                        return
            w,h = janela.winfo_width(),janela.winfo_height()
            if pai and pai.winfo_viewable():
                x = pai.winfo_rootx()+(pai.winfo_width()-w)//2
                y = pai.winfo_rooty()+(pai.winfo_height()-h)//2
            else:
                x = (janela.winfo_screenwidth()-w)//2
                y = (janela.winfo_screenheight()-h)//2
            janela.geometry(f"+{max(0,x)}+{max(0,y)}")
        def ao_mapear(evento):
            if evento.widget is janela:
                janela.unbind("<Map>", vinculo)
                janela.after_idle(posicionar)
        if janela.winfo_ismapped():
            janela.after_idle(posicionar)
        else:
            vinculo = janela.bind("<Map>",ao_mapear,add="+")
        return janela

    aba_montagem.columnconfigure(0, weight=0, minsize=405)
    aba_montagem.columnconfigure(2, weight=1)
    aba_montagem.rowconfigure(0, weight=1)

    config_individual = ttk.Frame(aba_montagem, padding=(12, 8, 0, 0))
    config_individual.grid(row=0, column=0, sticky="nsew")
    config_individual.columnconfigure(0, weight=1)
    config_individual.rowconfigure(2, weight=1)
    ttk.Label(config_individual, text="DPrint").grid(row=0, column=0, sticky="w")
    ttk.Label(config_individual, text="Montagem individual").grid(
        row=1, column=0, sticky="w", pady=(2, 8))

    abas_individuais = ttk.Notebook(config_individual)
    abas_individuais.grid(row=2, column=0, sticky="nsew")
    paineis_rolaveis = {}


    def adicionar_secao_individual(nome, padding=0):
        secao = ttk.Frame(abas_individuais)
        abas_individuais.add(secao, text=nome)
        secao.columnconfigure(0, weight=1)
        secao.rowconfigure(0, weight=1)
        visual = tk.Canvas(secao, bg=app.style.colors.bg, highlightthickness=0, borderwidth=0, width=388, height=100)
        visual.grid(row=0, column=0, sticky="nsew")
        adicionar_barra_automatica(secao, visual, "y", row=0, column=1)
        corpo = ttk.Frame(visual, padding=padding)
        corpo.columnconfigure(0, weight=1)
        janela_corpo = visual.create_window(0, 0, window=corpo, anchor="nw")
        def ajustar_area(_evento):
            largura = visual.winfo_width()
            altura = visual.winfo_height()
            visual.itemconfigure(janela_corpo, width=largura)
            conteudo = corpo.winfo_reqheight()
            visual.configure(scrollregion=(0, 0, largura, max(altura, conteudo)))
            if conteudo <= altura:
                visual.yview_moveto(0)

        corpo.bind("<Configure>", ajustar_area)
        visual.bind("<Configure>", ajustar_area)
        paineis_rolaveis[secao] = visual
        return secao, corpo


    secao_tipo, aba_tipo = adicionar_secao_individual("Tipo e folha")
    _, aba_posicao = adicionar_secao_individual("Posição")
    _, aba_acabamento = adicionar_secao_individual("Sangria e corte")
    secao_capa, aba_capa = adicionar_secao_individual("Capa")
    secao_marcas, aba_marcas_individuais = adicionar_secao_individual("Marcas d’água", padding=10)


    def rolar(evento):
        if getattr(evento, "num", None) == 4:
            passos = -1
        elif getattr(evento, "num", None) == 5:
            passos = 1
        else:
            passos = -int(evento.delta / 120)
        widget = evento.widget
        while widget is not None:
            if isinstance(widget, (tk.Listbox, ttk.Combobox, ttk.Spinbox)):
                return
            if widget is previa.canvas:
                if previa.canvas.yview() != (0.0, 1.0):
                    previa.canvas.yview_scroll(passos, "units")
                return "break"
            if widget in paineis_rolaveis:
                painel = paineis_rolaveis[widget]
                if painel.yview() != (0.0, 1.0):
                    painel.yview_scroll(passos, "units")
                return "break"
            widget = getattr(widget, "master", None)


    for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.bind(evento, rolar, add="+")


    # Montagem e folha
    frame_montagem = ttk.LabelFrame(aba_tipo, text="Tipo de montagem", padding=9)
    frame_montagem.grid(row=1, column=0, padx=12, pady=4, sticky="ew")
    frame_montagem.columnconfigure(1, weight=1)
    montagem_var = tk.StringVar(value="1 na folha")
    montagem_combo = ttk.Combobox(
        frame_montagem, textvariable=montagem_var, state="readonly", width=25,
        values=ORDEM_MONTAGENS,
    )
    montagem_combo.grid(row=0, column=0, columnspan=2, sticky="ew")

    label_espaco = ttk.Label(frame_montagem, text="Vão entre páginas (mm)")
    label_espaco.grid(row=1, column=0, padx=(0, 8), pady=(7, 0), sticky="w")
    espaco_var = tk.StringVar(value="0")
    entry_espaco = ttk.Entry(frame_montagem, textvariable=espaco_var, width=8)
    entry_espaco.grid(row=1, column=1, pady=(7, 0), sticky="w")

    girar_cartao_var = tk.BooleanVar(value=False)
    girar_cartao_check = ttk.Checkbutton(frame_montagem, text="Permitir girar o cartão para caber mais",
                                        variable=girar_cartao_var)
    girar_cartao_check.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

    base_imposicao_var = tk.StringVar(value=BASES_IMPOSICAO[0])
    manter_tamanho_original_var = tk.BooleanVar(value=True)
    ttk.Label(frame_montagem,text="Base da imposição").grid(row=4,column=0,columnspan=2,sticky="w")
    ttk.Combobox(frame_montagem,textvariable=base_imposicao_var,values=BASES_IMPOSICAO,
                 state="readonly").grid(row=5,column=0,columnspan=2,sticky="ew")
    ttk.Checkbutton(frame_montagem, text="Manter tamanho original", variable=manter_tamanho_original_var,
                    ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))

    frame_folha = ttk.LabelFrame(aba_tipo, text="Formato da folha", padding=9)
    frame_folha.grid(row=2, column=0, padx=12, pady=4, sticky="ew")
    frame_folha.columnconfigure(0, weight=1)
    formato_var = tk.StringVar(value="Automático")
    formatos = ["Automático", *PAPER_SIZES, "Personalizado"]
    formato_combo = ttk.Combobox(frame_folha, textvariable=formato_var, values=formatos, state="readonly", width=15)
    formato_combo.grid(row=0, column=0, sticky="w", padx=(0, 8))
    dimensao_folha_label = ttk.Label(frame_folha, foreground="#17478E")
    dimensao_folha_label.grid(row=0, column=1, sticky="e")
    orientacao_var = tk.StringVar(value="Do PDF")
    ttk.Label(frame_folha, text="Orientação do papel").grid(row=2, column=0, sticky="w", pady=(6, 0))
    ttk.Combobox(frame_folha, textvariable=orientacao_var, values=ORIENTACOES, state="readonly",
                 width=12).grid(row=2, column=1, sticky="e", pady=(6, 0))

    frame_folha_auto = ttk.Frame(frame_folha)
    frame_folha_auto.grid(row=1, column=0, columnspan=2, sticky="w", pady=(7, 0))
    ttk.Label(frame_folha_auto, text="Margem branca extra por borda (mm)").pack(side="left", padx=(0, 8))
    margem_var = tk.StringVar(value="5")
    controle_medida(frame_folha_auto, margem_var, 5, math.inf, 1).pack(side="left")

    frame_pers = ttk.Frame(frame_folha)
    frame_pers.grid(row=1, column=0, columnspan=2, sticky="w", pady=(7, 0))
    largura_var = tk.StringVar(value="210")
    altura_var = tk.StringVar(value="297")
    for texto, variavel in (("Largura (mm)", largura_var), ("Altura (mm)", altura_var)):
        ttk.Label(frame_pers, text=texto).pack(side="left", padx=(0, 6))
        ttk.Entry(frame_pers, textvariable=variavel, width=7).pack(side="left", padx=(0, 12))

    # Medidas da capa
    frame_capa = ttk.LabelFrame(aba_capa, text="Medidas da capa", padding=9)
    frame_capa.grid(row=3, column=0, padx=12, pady=4, sticky="ew")
    frame_capa.columnconfigure(0, weight=1)
    capa_usar_medida_var = tk.BooleanVar(value=False)
    livro_largura_var = tk.StringVar(value="160")
    livro_altura_var = tk.StringVar(value="230")
    capa_orelha_var = tk.BooleanVar(value=True)
    capa_orelha_lados_var = tk.StringVar(value="Ambos")
    capa_orelha_mm_var = tk.StringVar(value="80")
    lombada_paginas_var = tk.StringVar(value="100")
    lombada_papel_var = tk.StringVar(value="Avena 80 / Océ")
    lombada_manual_var = tk.BooleanVar(value=False)
    lombada_valor_var = tk.StringVar(value="")
    capa_marcas_dobra_var = tk.BooleanVar(value=True)

    ttk.Checkbutton(frame_capa, text="Definir por formato do livro", variable=capa_usar_medida_var,
                    ).grid(row=0, column=0, sticky="w")
    frame_medida_livro = ttk.Frame(frame_capa)
    frame_medida_livro.grid(row=1, column=0, sticky="w", padx=(16, 0), pady=(3, 6))
    for texto, variavel in (("Largura (mm)", livro_largura_var), ("Altura (mm)", livro_altura_var)):
        ttk.Label(frame_medida_livro, text=texto).pack(side="left", padx=(0, 6))
        ttk.Entry(frame_medida_livro, textvariable=variavel, width=7).pack(side="left", padx=(0, 10))

    ttk.Checkbutton(frame_capa, text="Tem orelha", variable=capa_orelha_var,
                    ).grid(row=2, column=0, sticky="w", pady=(5, 0))
    frame_orelhas = ttk.Frame(frame_capa)
    frame_orelhas.grid(row=3, column=0, sticky="w", padx=(16, 0), pady=(3, 6))
    ttk.Label(frame_orelhas, text="Lado").grid(row=0, column=0, sticky="w", padx=(0, 6))
    ttk.Combobox(frame_orelhas, textvariable=capa_orelha_lados_var, state="readonly", width=10,
                 values=("Ambos", "Esquerdo", "Direito")).grid(row=0, column=1, sticky="w")
    ttk.Label(frame_orelhas, text="Largura (mm)").grid(row=0, column=2, sticky="w", padx=(10, 6))
    ttk.Entry(frame_orelhas, textvariable=capa_orelha_mm_var, width=7).grid(row=0, column=3, sticky="w")

    ttk.Separator(frame_capa).grid(row=4, column=0, sticky="ew", pady=(4, 6))
    linha_lombada = ttk.Frame(frame_capa)
    linha_lombada.grid(row=5, column=0, sticky="ew")
    ttk.Label(linha_lombada, text="Lombada").pack(side="left")
    ttk.Checkbutton(linha_lombada, text="Informar manualmente", variable=lombada_manual_var,
                    ).pack(side="right")
    campos_lombada_automatica = ttk.Frame(frame_capa)
    campos_lombada_automatica.grid(row=6, column=0, sticky="ew", pady=(4, 0))
    campos_lombada_automatica.columnconfigure(1, weight=1)
    ttk.Label(campos_lombada_automatica, text="Páginas do miolo").grid(row=0, column=0, sticky="w", padx=(0, 8))
    ttk.Entry(campos_lombada_automatica, textvariable=lombada_paginas_var, width=8).grid(row=0, column=1, sticky="w")
    ttk.Label(campos_lombada_automatica, text="Papel do miolo").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
    ttk.Combobox(campos_lombada_automatica, textvariable=lombada_papel_var, state="readonly", width=22,
                 values=(*PAPEIS_LOMBADA, CAPA_DURA_OFFSET75)).grid(row=1, column=1, sticky="ew", pady=4)

    campos_lombada_manual = ttk.Frame(frame_capa)
    campos_lombada_manual.grid(row=6, column=0, sticky="w", pady=(4, 0))
    ttk.Label(campos_lombada_manual, text="Largura (mm)").pack(side="left", padx=(0, 6))
    ttk.Entry(campos_lombada_manual, textvariable=lombada_valor_var, width=8).pack(side="left")
    lombada_resultado = ttk.Label(frame_capa, wraplength=310)
    lombada_resultado.grid(row=7, column=0, sticky="ew", pady=(3, 0))

    resumo_capa = ttk.Frame(frame_capa)
    resumo_capa.grid(row=8, column=0, sticky="ew", pady=(8, 0))
    resumo_capa.columnconfigure(0, weight=1)
    medida_aberta_label = ttk.Label(resumo_capa, wraplength=220)
    medida_aberta_label.grid(row=0, column=0, sticky="w")
    ajustar_apara_btn = ttk.Button(resumo_capa, text="Ajustar apara...", command=lambda: previa.ajustar_apara_capa())
    ajustar_apara_btn.grid(row=0, column=1, sticky="e", padx=(6, 0))

    # Sangria, corte e identificação
    frame_acabamento = ttk.LabelFrame(aba_acabamento, text="Sangria e marcas", padding=9)
    frame_acabamento.grid(row=5, column=0, padx=12, pady=4, sticky="ew")
    frame_acabamento.columnconfigure(1, weight=1)

    def on_sangria_toggle():
        for controle in (label_sangria, entry_sangria, sangria_opcoes):
            if sangria_var.get():
                controle.grid()
            else:
                controle.grid_remove()

    sangria_var = tk.BooleanVar(value=True)
    sangria_check = ttk.Checkbutton(
        frame_acabamento,
        text="Incluir sangria espelhada",
        variable=sangria_var,
        command=on_sangria_toggle,
        
    )
    sangria_check.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))

    label_sangria = ttk.Label(frame_acabamento, text="Sangria (mm):")
    label_sangria.grid(row=1, column=0, padx=(0, 12), pady=4, sticky="w")
    sangria_mm_var = tk.StringVar(value="3")
    entry_sangria = controle_medida(frame_acabamento, sangria_mm_var, 1, 5, 1)
    entry_sangria.grid(row=1, column=1, padx=2, pady=4, sticky="w")

    sangria_opcoes = ttk.Frame(frame_acabamento)
    sangria_opcoes.grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 5))
    ttk.Label(
        sangria_opcoes,
        text="Sangria vetorial",
        
        foreground="#66768A",
    ).grid(row=0, column=0, sticky="w")
    on_sangria_toggle()

    marcas_var = tk.BooleanVar(value=True)
    marcas_check = ttk.Checkbutton(
        frame_acabamento,
        text="Incluir marcas de corte",
        variable=marcas_var,
        
    )
    marcas_check.grid(row=3, column=0, columnspan=2, sticky="w", pady=4)

    traco_var = tk.StringVar(value="3")
    recuo_var = tk.StringVar(value="2")
    espessura_var = tk.StringVar(value="0,5")
    campos_marcas = ttk.Frame(frame_acabamento)
    campos_marcas.grid(row=5, column=0, columnspan=2, sticky="w", padx=(22, 0), pady=(0, 6))
    for coluna, (texto, variavel) in enumerate((
        ("Comprimento (mm)", traco_var),
        ("Recuo da apara (mm)", recuo_var),
        ("Espessura (pt)", espessura_var),
    )):
        ttk.Label(campos_marcas, text=texto).grid(row=0, column=coluna, sticky="w", padx=(0, 8))
        chave = ("traco_var", "recuo_var", "espessura_var")[coluna]
        controle_medida(campos_marcas, variavel, *LIMITES_CORTE[chave]).grid(row=1, column=coluna, sticky="w")


    def atualizar_campos_marcas(*_args):
        if marcas_var.get() or (montagem_var.get() == MONTAGEM_CAPA and capa_marcas_dobra_var.get()):
            campos_marcas.grid()
        else:
            campos_marcas.grid_remove()


    marcas_var.trace_add("write", atualizar_campos_marcas)

    marcas_dobra_check = ttk.Checkbutton(frame_acabamento, text="Incluir marcas de dobra",
                                        variable=capa_marcas_dobra_var)
    marcas_dobra_check.grid(row=4, column=0, columnspan=2, sticky="w", pady=(3, 4))

    marcas_dagua_var = tk.BooleanVar(value=False)
    marca_modo_var = tk.StringVar(value="Padrão")
    marca_texto_var = tk.StringVar(value="")
    marca_tamanho_var = tk.StringVar(value="8")
    marca_horizontal_var = tk.StringVar(value="Centro")
    marca_vertical_var = tk.StringVar(value="Base")

    frame_posicao = ttk.LabelFrame(aba_posicao, text="Posição na folha", padding=9)
    frame_posicao.grid(row=4, column=0, padx=12, pady=4, sticky="ew")
    alinhamento_x_var = tk.StringVar(value="Original")
    alinhamento_y_var = tk.StringVar(value="Original")
    deslocamento_x_var = tk.StringVar(value="0")
    deslocamento_y_var = tk.StringVar(value="0")
    for coluna, (eixo, alinhamento, deslocamento, valores, legenda) in enumerate((
        ("Horizontal", alinhamento_x_var, deslocamento_x_var, ("Original", "Esquerda", "Centro", "Direita"), "X (mm) →"),
        ("Vertical", alinhamento_y_var, deslocamento_y_var, ("Original", "Topo", "Centro", "Base"), "Y (mm) ↓"),
    )):
        quadro = ttk.Frame(frame_posicao)
        quadro.grid(row=coluna, column=0, sticky="w", pady=(0, 5))
        ttk.Label(quadro, text=f"Alinhamento {eixo.lower()}").grid(row=0, column=0, sticky="w", padx=(0, 12))
        ttk.Combobox(quadro, textvariable=alinhamento, values=valores, state="readonly", width=11).grid(
            row=1, column=0, sticky="w", pady=(2, 3))
        ttk.Label(quadro, text=f"Deslocamento {legenda[0]} (mm)").grid(row=0, column=1, sticky="w")
        controle_medida(quadro, deslocamento, -math.inf, math.inf, 1, True).grid(row=1, column=1, sticky="w")

    giro_var = tk.StringVar(value="0")
    ttk.Label(frame_posicao,text="Giro da montagem (°)").grid(row=2,column=0,sticky="w")
    controle_medida(frame_posicao,giro_var,-math.inf,math.inf,1,True).grid(row=3,column=0,sticky="w")

    # Compressão opcional
    frame_compressao = ttk.LabelFrame(aba_acabamento, text="Compressão do PDF", padding=9)

    frame_compressao.columnconfigure(1, weight=1)

    def on_compressao_toggle():
        if comprimir_entrada_var.get():
            compressao_opcoes.grid()
        else:
            compressao_opcoes.grid_remove()

    comprimir_entrada_var = tk.BooleanVar(value=False)
    comprimir_check = ttk.Checkbutton(
        frame_compressao,
        text="Comprimir o PDF antes de montar",
        variable=comprimir_entrada_var,
        command=on_compressao_toggle,
        
    )
    comprimir_check.grid(row=0, column=0, columnspan=2, sticky="w")

    compressao_opcoes = ttk.Frame(frame_compressao)
    compressao_opcoes.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    ttk.Label(compressao_opcoes, text="Resolução:").grid(row=0, column=0, padx=(0, 12), sticky="w")
    compressao_dpi_var = tk.StringVar(value="300")
    compressao_dpi_combo = ttk.Combobox(
        compressao_opcoes,
        textvariable=compressao_dpi_var,
        values=["300", "600"],
        state="readonly",
        width=8,
    )
    compressao_dpi_combo.grid(row=0, column=1, sticky="w")
    ttk.Label(
        compressao_opcoes,
        text="300 DPI gera arquivos menores. 600 DPI preserva mais detalhes.",
        wraplength=350,
        
        foreground="#66768A",
    ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
    compressao_opcoes.grid_remove()

    # Execução e andamento
    frame_execucao = ttk.Frame(aba_montagem, padding=(12, 5, 12, 8))
    frame_execucao.grid(row=1, column=0, sticky="ew")
    frame_execucao.columnconfigure((0, 1), weight=1)
    painel_previa = ttk.LabelFrame(aba_montagem, text="Prévia da montagem", padding=10)
    painel_previa.grid(row=0, column=2, rowspan=2, padx=(10, 12), pady=(12, 10), sticky="nsew")
    previa = PreviaMontagem(painel_previa)
    escolher_btn = ttk.Button(frame_execucao, text="Escolher PDFs ou imagens…", command=previa.escolher_pdf)
    escolher_btn.grid(row=0, column=0, sticky="ew", padx=(0, 5), pady=(0, 6))
    processar_btn = ttk.Button(frame_execucao, text="Montar e salvar", command=processar)
    processar_btn.grid(row=0, column=1, sticky="ew", pady=(0, 6))
    agrupar_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(frame_execucao, text="Agrupar em um único PDF", variable=agrupar_var).grid(
        row=1, column=0, columnspan=2, sticky="w")
    progress_bar = ttk.Progressbar(frame_execucao, orient="horizontal", mode="determinate")
    progress_bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=4)
    status = ttk.Label(frame_execucao, text="Pronto para montar.", wraplength=365, justify="center")
    status.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(6, 0))

    def controles_saida(painel,valores):
        padrao = tk.StringVar(value=valores.get("padrao","PDF"))
        ps = tk.BooleanVar(value=valores.get("ps",False))
        icc = tk.StringVar(value=valores.get("icc",""))
        ttk.Checkbutton(painel,text="Gerar PostScript e destilar em PDF",variable=ps).pack(anchor="w")
        ttk.Label(painel,text="Formato de saída").pack(anchor="w")
        ttk.Combobox(painel,textvariable=padrao,values=PADROES_PDF,state="readonly").pack(fill="x")
        ttk.Label(painel,text="Perfil ICC CMYK para PDF/X").pack(anchor="w")
        linha=ttk.Frame(painel)
        linha.pack(fill="x")
        ttk.Entry(linha,textvariable=icc).pack(side="left",fill="x",expand=True)
        def selecionar():
            caminho=filedialog.askopenfilename(parent=painel.winfo_toplevel(),filetypes=[("Perfil ICC","*.icc *.icm")])
            if caminho:
                icc.set(caminho)
        ttk.Button(linha,text="Procurar…",command=selecionar).pack(side="right")
        return dict(padrao=padrao,ps=ps,icc=icc)


    CAMPOS_MARCA = (
        ("aplicar_em", "Aplicar nas páginas", ("Todas", "Pares", "Ímpares", "Específicas")),
        ("selecao", "Páginas (ex.: 10, 11-20)", ()),
        ("tipo", "Elemento", ("Texto", "QR Code", "Código de barras")),
        ("modo", "Modelo", ("Padrão", "Personalizar")),
        ("texto", "Conteúdo", ()),
        ("tamanho", "Fonte (pt)", ()),
        ("largura", "Largura ou lado (mm)", ()),
        ("altura", "Altura (mm)", ()),
        ("horizontal", "Horizontal", ("Esquerda", "Centro", "Direita")),
        ("vertical", "Vertical", ("Topo", "Meio", "Base")),
        ("marca_x", "Deslocamento X (mm)", ()),
        ("marca_y", "Deslocamento Y (mm)", ()),
        ("marca_giro", "Giro da marca (°)", ()),
        ("referencia", "Referência", ("Folha", "Apara (TrimBox)")),
        ("margem", "Recuo da referência (mm)", ()),
        ("cor", "Cor do texto", ()),
    )
    PADRAO_MARCA = {"marca_x":"0","marca_y":"0","marca_giro":"0","aplicar_em":"Todas", "selecao":"", "tipo": "Texto", "modo": "Padrão", "texto": "{nomepdf}_MONTADO",
                    "tamanho": "8", "largura": "30", "altura": "14", "horizontal": "Centro",
                    "vertical": "Topo", "referencia": "Folha", "margem": "1", "cor": "#000000"}
    MARCADORES = ("{nomepdf}", "{pagina}", "{paginas}", "{total}", "{pagina/total}", "{total/paginas}")
    marcas_individuais = []
    def ler_marcas_individuais(itens, exigir=False):
        if exigir and not itens:
            raise ValueError("Adicione ao menos uma marca.")
        marcas = []
        for numero, campos in enumerate(itens, 1):
            try:
                tipo = campos["tipo"]
                texto = campos["texto"].strip()
                if tipo == "Texto" and campos["modo"] == "Padrão":
                    texto = "{pagina/total} {nomepdf}"
                if not texto or "\n" in texto or "\r" in texto:
                    raise ValueError("Informe um conteúdo de uma linha.")
                for token in re.findall(r"\{[^{}]*\}", texto):
                    if token not in MARCADORES:
                        raise ValueError(f"Variável desconhecida: {token}.")
                cor_hex = campos["cor"]
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", cor_hex):
                    raise ValueError("Escolha uma cor no formato #RRGGBB.")
                fonte = largura = altura = 0
                if tipo == "Texto":
                    fonte = ler_numero(campos["tamanho"], "Fonte (pt)", 1, 144)
                else:
                    largura = ler_numero(campos["largura"], "Largura (mm)", 5) * PT_POR_MM
                    altura = largura if tipo == "QR Code" else ler_numero(campos["altura"], "Altura (mm)", 5) * PT_POR_MM
                recuo = ler_numero(campos["margem"], "Recuo (mm)", 1) * PT_POR_MM
                cor = tuple(int(cor_hex[i:i + 2], 16) / 255 for i in (1, 3, 5))
                aplicar_em = campos.get("aplicar_em", "Todas")
                intervalos = intervalos_da_marca(campos.get("selecao", "")) if aplicar_em == "Específicas" else ()
                marcas.append(MarcaConfigurada(tipo, texto, campos["horizontal"], campos["vertical"],
                                                campos.get("referencia", "Folha"), recuo, fonte, cor, largura, altura, aplicar_em, intervalos,
                                                ler_numero(campos.get("marca_x","0"), "X") * PT_POR_MM,
                                                ler_numero(campos.get("marca_y","0"), "Y") * PT_POR_MM,
                                                ler_numero(campos.get("marca_giro","0"), "Giro da marca") % 360))
            except ValueError as erro:
                raise ValueError(f"Marca {numero}: {erro}") from None
        return marcas





    class CamposMarcas:
        def montar_painel_marcas(self, painel):
            self.criar_lista_marcas(painel)
            for chave, rotulo, escolhas in CAMPOS_MARCA:
                self.criar_campo(painel, chave, rotulo, escolhas)
            self.ajuda_marcas = ttk.Frame(painel)
            self.ajuda_marcas.grid(sticky="ew")
            botoes = ttk.Frame(self.ajuda_marcas)
            botoes.pack(anchor="w", pady=(4, 0))
            for i, token in enumerate(("{nomepdf}", "{pagina}", "{total}", "{total/paginas}")):
                ttk.Button(botoes, text=token, command=lambda t=token: self.inserir_token(t)).grid(
                    row=i // 2, column=i % 2, sticky="ew", padx=2, pady=1)
            ttk.Label(self.ajuda_marcas, text="A referência Apara usa o TrimBox da primeira arte da face.",
                      wraplength=265).pack(anchor="w", pady=6)
            self.atualizar_lista_marcas(0 if self.itens_marca else None)

        def atualizar_campos_marca(self):
            valores = self.valores()
            ativo = self.marca_ativa is not None
            tipo = valores["tipo"]
            texto = tipo == "Texto"
            visiveis = {chave: ativo for chave in self.linhas}
            visiveis.update({
                "selecao": ativo and valores["aplicar_em"] == "Específicas",
                "modo": ativo and texto,
                "texto": ativo and (not texto or valores["modo"] == "Personalizar"),
                "tamanho": ativo and texto, "cor": ativo and texto,
                "largura": ativo and not texto, "altura": ativo and tipo == "Código de barras",
            })
            for chave, visivel in visiveis.items():
                if visivel:
                    self.linhas[chave].grid()
                else:
                    self.linhas[chave].grid_remove()
            if ativo:
                self.ajuda_marcas.grid()
            else:
                self.ajuda_marcas.grid_remove()

        def criar_campo(self, painel, chave, rotulo, escolhas):
            valor = self.config[chave] if self.tipo == "Imposição" else PADRAO_MARCA[chave]
            classe = tk.BooleanVar if isinstance(valor, bool) else tk.StringVar
            variavel = self.campos[chave] = classe(master=self.janela, value=valor)
            linha = self.linhas[chave] = ttk.Frame(painel)
            linha.grid(sticky="ew", pady=2 if self.tipo != "Imposição" else 4)
            linha.columnconfigure(1, weight=1)
            if isinstance(valor, bool):
                ttk.Checkbutton(linha, variable=variavel, text=rotulo).grid(sticky="w")
            else:
                ttk.Label(linha, text=rotulo).grid(row=0, column=0, sticky="w", padx=(0, 6))
                if escolhas:
                    campo = ttk.Combobox(linha, values=escolhas, textvariable=variavel, state="readonly", width=18)
                elif chave in LIMITES_CORTE:
                    campo = controle_medida(linha, variavel, *LIMITES_CORTE[chave])
                elif chave == "sangria_mm_var":
                    campo = controle_medida(linha, variavel, 1, 5, 1)
                elif chave == "margem_var":
                    campo = controle_medida(linha, variavel, 5, math.inf, 1)
                elif chave in ("deslocamento_x_var", "deslocamento_y_var", "marca_x", "marca_y", "marca_giro", "giro_var"):
                    campo = controle_medida(linha, variavel, -math.inf, math.inf, 1, True)
                elif chave == "cor":
                    campo = ttk.Button(linha, textvariable=variavel, command=self.escolher_cor)
                else:
                    campo = ttk.Entry(linha, textvariable=variavel, width=16)
                campo.grid(row=0, column=1, sticky="ew")
                if chave == "texto":
                    self.entrada_marca = campo
            if chave == "montagem_var":
                variavel.trace_add("write", self.atualizar_montagem)
            if chave in ("formato_var", "orientacao_var"):
                variavel.trace_add("write", lambda *_: self.ajustar_formato_previa())
            variavel.trace_add("write", self.agendar)


        def criar_lista_marcas(self, painel):
            bloco = ttk.Frame(painel)
            bloco.grid(sticky="ew", pady=(0, 6))
            bloco.columnconfigure(0, weight=1)
            self.lista_marcas = tk.Listbox(bloco, height=3, exportselection=False)
            self.lista_marcas.grid(row=0, column=0, sticky="ew")
            barra = ttk.Scrollbar(bloco, orient="vertical", command=self.lista_marcas.yview)
            barra.grid(row=0, column=1, sticky="ns")
            self.lista_marcas.configure(yscrollcommand=barra.set)
            self.lista_marcas.bind("<<ListboxSelect>>", self.selecionar_marca)
            botoes = ttk.Frame(bloco)
            botoes.grid(row=1, column=0, sticky="w", pady=(4, 0))
            ttk.Button(botoes, text="+ Adicionar", command=self.adicionar_marca).pack(side="left")
            ttk.Button(botoes, text="Excluir", command=self.excluir_marca).pack(side="left", padx=5)


        def guardar_marca(self):
            if self.marca_ativa is not None:
                self.itens_marca[self.marca_ativa] = self.valores()
                indice = self.marca_ativa
                nome = f"{indice + 1}. {self.itens_marca[indice]['tipo']}"
                if self.lista_marcas.get(indice) != nome:
                    self.lista_marcas.delete(indice)
                    self.lista_marcas.insert(indice, nome)
                    self.lista_marcas.selection_set(indice)


        def atualizar_lista_marcas(self, indice):
            self.lista_marcas.delete(0, "end")
            for numero, item in enumerate(self.itens_marca, 1):
                self.lista_marcas.insert("end", f"{numero}. {item['tipo']}")
            self.carregar_marca(indice)


        def carregar_marca(self, indice):
            self.marca_ativa = indice
            if indice is not None:
                self.lista_marcas.selection_clear(0, "end")
                self.lista_marcas.selection_set(indice)
                self.lista_marcas.see(indice)
                for chave, valor in {**PADRAO_MARCA, **self.itens_marca[indice]}.items():
                    self.campos[chave].set(valor)
            self.agendar()


        def selecionar_marca(self, _evento):
            selecao = self.lista_marcas.curselection()
            if selecao and selecao[0] != self.marca_ativa:
                self.guardar_marca()
                self.carregar_marca(selecao[0])


        def adicionar_marca(self):
            self.guardar_marca()
            posicoes = [(h, v) for v in ("Topo", "Base", "Meio") for h in ("Centro", "Esquerda", "Direita")]
            ocupadas = {(m["horizontal"], m["vertical"]) for m in self.itens_marca}
            horizontal, vertical = next((p for p in posicoes if p not in ocupadas), ("Centro", "Base"))
            self.itens_marca.append(dict(PADRAO_MARCA, modo="Personalizar", horizontal=horizontal, vertical=vertical))
            self.atualizar_lista_marcas(len(self.itens_marca) - 1)


        def excluir_marca(self):
            if self.marca_ativa is not None:
                self.itens_marca.pop(self.marca_ativa)
                self.atualizar_lista_marcas(min(self.marca_ativa, len(self.itens_marca) - 1) if self.itens_marca else None)


        def escolher_cor(self):
            _, cor = colorchooser.askcolor(self.campos["cor"].get(), parent=self.janela, title="Cor do texto")
            if cor:
                self.campos["cor"].set(cor)


        def inserir_token(self, token):
            if self.marca_ativa is None:
                return
            self.campos["modo"].set("Personalizar")
            self.atualizar_campos_marca()
            self.entrada_marca.insert("insert", token)
            self.entrada_marca.focus_set()


        def valores(self):
            return {chave: var.get() for chave, var in self.campos.items()}


    class EditorMarcasIndividual(CamposMarcas):
        def __init__(self, painel):
            self.tipo = "Marcas d'água"
            self.janela = root
            self.campos = {}
            self.linhas = {}
            self.itens_marca = marcas_individuais
            self.marca_ativa = None
            self.pendente = None
            self.montar_painel_marcas(painel)

        def agendar(self, *_args):
            if self.pendente is None:
                self.pendente = self.janela.after_idle(self.atualizar)

        def atualizar(self):
            self.pendente = None
            self.guardar_marca()
            self.atualizar_campos_marca()
            previa.agendar()


    editor_marcas_individual = EditorMarcasIndividual(aba_marcas_individuais)

    _, painel_fechamento = adicionar_secao_individual("Fechamento", padding=10)
    fechamento_individual = {}
    for acao in ACOES[1:]:
        var = fechamento_individual[acao] = tk.BooleanVar(value=False)
        ttk.Checkbutton(painel_fechamento, text=acao, variable=var).pack(anchor="w", pady=4)

    saida_individual = controles_saida(painel_fechamento,{})


    def verificar_original():
        if not previa.caminho and not previa.escolher_pdf():
            return
        from PIL import Image, ImageChops
        try:
            documento = fitz.open(previa.origem_original(previa.caminho))
        except Exception as erro:
            messagebox.showerror("Verificar cores", str(erro), parent=root)
            return

        def concluir(texto, erro=False):
            documento.close()
            botao_cores.configure(state="normal", text="Verificar se há coloridos")
            mostrar = messagebox.showerror if erro else messagebox.showinfo
            mostrar("Verificar cores", texto, parent=root)

        def verificar_pagina(indice):
            try:
                if indice == 0:
                    validar_pdf(documento)
                pix = documento[indice].get_pixmap(dpi=144, colorspace=fitz.csRGB, alpha=False)
                r, g, b = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).split()
                if any(ImageChops.difference(x, y).getextrema()[1] > 2 for x, y in ((r, g), (g, b), (r, b))):
                    concluir("Há cor visível no arquivo.")
                elif indice + 1 == len(documento):
                    concluir("Nenhuma cor visível encontrada.")
                else:
                    aba_montagem.after(10, verificar_pagina, indice + 1)
            except Exception as erro:
                concluir(str(erro), erro=True)

        botao_cores.configure(state="disabled", text="Verificando…")
        aba_montagem.after(10, verificar_pagina, 0)

    botao_cores = ttk.Button(painel_fechamento, text="Verificar se há coloridos", command=verificar_original)
    botao_cores.pack(anchor="w", pady=8)
    def on_formato_change(*_args):
        formato = formato_var.get()
        previa.zoom = 1
        previa.canvas.xview_moveto(0)
        previa.canvas.yview_moveto(0)
        if formato == "Automático":
            frame_folha_auto.grid()
        else:
            frame_folha_auto.grid_remove()
        if formato == "Personalizado":
            frame_pers.grid()
        else:
            frame_pers.grid_remove()

        medidas = PAPER_SIZES.get(formato)
        if medidas:
            medidas = orientar_folha(*medidas, orientacao_var.get())
        dimensao_folha_label.configure(text=f"{medidas[0]} × {medidas[1]} mm" if medidas else "")


    variaveis = {nome: valor for nome, valor in locals().items() if nome.endswith("_var")}
    orientacao_var.trace_add("write", on_formato_change)
    formato_var.trace_add("write", on_formato_change)
    montagem_var.trace_add("write", on_montagem_change)
    capa_orelha_var.trace_add("write", atualizar_capa)
    capa_marcas_dobra_var.trace_add("write", atualizar_campos_marcas)
    for variavel in (lombada_paginas_var, lombada_papel_var, lombada_manual_var, lombada_valor_var):
        variavel.trace_add("write", atualizar_lombada)
    atualizar_lombada()
    on_formato_change()
    on_montagem_change()
    atualizar_capa()
    atualizar_medida_capa()
    for variavel in (
        capa_usar_medida_var, livro_largura_var, livro_altura_var, lombada_paginas_var,
        lombada_papel_var, lombada_manual_var, lombada_valor_var, capa_orelha_var, capa_orelha_lados_var, capa_orelha_mm_var,
    ):
        variavel.trace_add("write", atualizar_medida_capa)
    for variavel in (
        montagem_var, formato_var, orientacao_var, girar_cartao_var, espaco_var, largura_var, altura_var, margem_var, sangria_var,
        sangria_mm_var, marcas_var, traco_var, recuo_var, espessura_var, marcas_dagua_var,
        base_imposicao_var, manter_tamanho_original_var, alinhamento_x_var, alinhamento_y_var, deslocamento_x_var, deslocamento_y_var, giro_var,
        comprimir_entrada_var, compressao_dpi_var, lombada_paginas_var, lombada_papel_var,
        lombada_manual_var, lombada_valor_var, marca_modo_var, marca_texto_var, marca_tamanho_var,
        marca_horizontal_var, marca_vertical_var,
        capa_orelha_var, capa_orelha_lados_var, capa_orelha_mm_var, capa_marcas_dobra_var,
        capa_usar_medida_var, livro_largura_var, livro_altura_var,
    ):
        variavel.trace_add("write", previa.agendar)


    aba_montagem.bind("<Destroy>", lambda e: previa.fechar() if e.widget is aba_montagem else None, add="+")
    previa.agendar()


class RefazerTab(ttk.Frame):
    # ---------- CONFIGURAÇÕES (agora atributos da classe) ----------
    GS_PATH = DPRINT_GHOSTSCRIPT or r"C:\Ghostscript\gswin64c.exe"

    LARGURA_CM = 45
    ALTURA_CM = 32
    CM_TO_PT = 28.3465
    SANGRIA_CM = 0.3

    LARGURA_PT = LARGURA_CM * CM_TO_PT
    ALTURA_PT = ALTURA_CM * CM_TO_PT
    SANGRIA_PT = SANGRIA_CM * CM_TO_PT

    TAM_MARCA = 5 * CM_TO_PT / 10   # 5 mm
    GAP_MARCA = 2 * CM_TO_PT / 10   # 2 mm

    MAQUINAS_REF = ["RICOH", "OCÉ 1", "OCÉ 3", "BALTORO","ATEXCO"]
    OPERADORES = []  # Carregados do equipamentos.db, nao fixos no codigo.

    def __init__(self, parent, app=None):
        super().__init__(parent)
        self.parent = parent
        self.app = app  # pode ser usado para acessar recursos do app principal

        # Variáveis de estado
        self.lista_completa = []
        self.pasta_var = tk.StringVar()
        self.subpasta_var = tk.StringVar()
        self.busca_lote_var = tk.StringVar()
        self.lotes_disponiveis = []
        self.filtro_var = tk.StringVar()
        self.idx_capa = -1
        self.idx_miolo = -1
        self.idx_caminho = -1
        # O refazer antigo (preparar/salvar) permanece como modo padrão.
        # Envio marcado por padrao, mas operador pode desativar para apenas montar.
        self.enviar_refazer_var = tk.BooleanVar(value=True)
        self.enviar_uma_copia_var = tk.BooleanVar(value=False)
        self.repositorio_refazer = DPrintRefazerRepositorio()
        self._equipamentos_refazer = {}
        self._filas_refazer = {}
        self._fila_refazer = {}
        self._origem_lista = None
        self._setores_refazer = {}
        self._consulta_setores_refazer = False
        self._resumo_fila = tk.StringVar(value='Fila vazia')
        self._refazer_em_execucao = False

        self._criar_interface()
        self._clientes_por_pasta = {}
        self._carregando_clientes = False
        self._recarregar_clientes = False

    # ---------- FUNÇÕES AUXILIARES (métodos da classe) ----------
    @staticmethod
    def get_border_pixmap(page, rect, zoom=2.0):
        pix = page.get_pixmap(clip=rect, dpi=int(72 * zoom))
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        return img

    @staticmethod
    def espelhar_borda(img, flip_horizontal=False, flip_vertical=False):
        if flip_horizontal:
            img = ImageOps.mirror(img)
        if flip_vertical:
            img = ImageOps.flip(img)
        return img

    @staticmethod
    def inserir_imagem_na_pagina(page, img, rect, qualidade=95):
        with io.BytesIO() as output:
            img.save(output, format='PNG', quality=qualidade, optimize=True)
            data = output.getvalue()
        page.insert_image(rect, stream=data, keep_proportion=False)

    @staticmethod
    def desenhar_marca_central_vertical(page, x, y0, y1, tam=None, gap=None):
        if tam is None:
            tam = RefazerTab.TAM_MARCA
        if gap is None:
            gap = RefazerTab.GAP_MARCA
        s = page.new_shape()
        s.draw_line((x, y0 - tam), (x, y0 - gap))
        s.draw_line((x, y1 + tam), (x, y1 + gap))
        s.finish(width=0.5)
        s.commit()

    @staticmethod
    def aplicar_sangria_espelhada_externa(page, nova, trim_original, destino, sangria_pt, bordas, rotate=0):
        zoom = 2.0
        mapa_bordas = {
            0:   {'top': 'top', 'bottom': 'bottom', 'left': 'left', 'right': 'right'},
            90:  {'top': 'left', 'bottom': 'right', 'left': 'bottom', 'right': 'top'},
            180: {'top': 'bottom', 'bottom': 'top', 'left': 'right', 'right': 'left'},
            270: {'top': 'right', 'bottom': 'left', 'left': 'top', 'right': 'bottom'}
        }
        mapa = mapa_bordas.get(rotate % 360, mapa_bordas[0])

        for borda_dest in bordas:
            borda_orig = mapa[borda_dest]
            if borda_orig == 'top':
                rect = fitz.Rect(trim_original.x0, trim_original.y0,
                                 trim_original.x1, trim_original.y0 + sangria_pt)
                flip_h, flip_v = False, True
            elif borda_orig == 'bottom':
                rect = fitz.Rect(trim_original.x0, trim_original.y1 - sangria_pt,
                                 trim_original.x1, trim_original.y1)
                flip_h, flip_v = False, True
            elif borda_orig == 'left':
                rect = fitz.Rect(trim_original.x0, trim_original.y0,
                                 trim_original.x0 + sangria_pt, trim_original.y1)
                flip_h, flip_v = True, False
            elif borda_orig == 'right':
                rect = fitz.Rect(trim_original.x1 - sangria_pt, trim_original.y0,
                                 trim_original.x1, trim_original.y1)
                flip_h, flip_v = True, False
            else:
                continue

            img = RefazerTab.get_border_pixmap(page, rect, zoom)
            if rotate == 90:
                img = img.transpose(Image.ROTATE_90)
            elif rotate == 180:
                img = img.transpose(Image.ROTATE_180)
            elif rotate == 270:
                img = img.transpose(Image.ROTATE_270)

            img = RefazerTab.espelhar_borda(img, flip_horizontal=flip_h, flip_vertical=flip_v)
            if borda_dest in ('top', 'bottom'):
                img = img.resize((int(destino.width), int(sangria_pt)), Image.Resampling.LANCZOS)
            else:
                img = img.resize((int(sangria_pt), int(destino.height)), Image.Resampling.LANCZOS)

            if borda_dest == 'top':
                dest_rect = fitz.Rect(destino.x0, destino.y0 - sangria_pt, destino.x1, destino.y0)
            elif borda_dest == 'bottom':
                dest_rect = fitz.Rect(destino.x0, destino.y1, destino.x1, destino.y1 + sangria_pt)
            elif borda_dest == 'left':
                dest_rect = fitz.Rect(destino.x0 - sangria_pt, destino.y0, destino.x0, destino.y1)
            elif borda_dest == 'right':
                dest_rect = fitz.Rect(destino.x1, destino.y0, destino.x1 + sangria_pt, destino.y1)
            else:
                continue

            RefazerTab.inserir_imagem_na_pagina(nova, img, dest_rect)

        cantos = [('top','left'), ('top','right'), ('bottom','left'), ('bottom','right')]
        for b1, b2 in cantos:
            if b1 in bordas and b2 in bordas:
                borda_orig1 = mapa[b1]
                borda_orig2 = mapa[b2]
                if (borda_orig1 == 'top' and borda_orig2 == 'left') or (borda_orig1 == 'left' and borda_orig2 == 'top'):
                    rect = fitz.Rect(trim_original.x0, trim_original.y0,
                                     trim_original.x0 + sangria_pt, trim_original.y0 + sangria_pt)
                elif (borda_orig1 == 'top' and borda_orig2 == 'right') or (borda_orig1 == 'right' and borda_orig2 == 'top'):
                    rect = fitz.Rect(trim_original.x1 - sangria_pt, trim_original.y0,
                                     trim_original.x1, trim_original.y0 + sangria_pt)
                elif (borda_orig1 == 'bottom' and borda_orig2 == 'left') or (borda_orig1 == 'left' and borda_orig2 == 'bottom'):
                    rect = fitz.Rect(trim_original.x0, trim_original.y1 - sangria_pt,
                                     trim_original.x0 + sangria_pt, trim_original.y1)
                elif (borda_orig1 == 'bottom' and borda_orig2 == 'right') or (borda_orig1 == 'right' and borda_orig2 == 'bottom'):
                    rect = fitz.Rect(trim_original.x1 - sangria_pt, trim_original.y1 - sangria_pt,
                                     trim_original.x1, trim_original.y1)
                else:
                    continue

                img = RefazerTab.get_border_pixmap(page, rect, zoom)
                if rotate == 90:
                    img = img.transpose(Image.ROTATE_90)
                elif rotate == 180:
                    img = img.transpose(Image.ROTATE_180)
                elif rotate == 270:
                    img = img.transpose(Image.ROTATE_270)
                img = RefazerTab.espelhar_borda(img, flip_horizontal=True, flip_vertical=True)
                img = img.resize((int(sangria_pt), int(sangria_pt)), Image.Resampling.LANCZOS)

                if b1 == 'top' and b2 == 'left':
                    dest_rect = fitz.Rect(destino.x0 - sangria_pt, destino.y0 - sangria_pt, destino.x0, destino.y0)
                elif b1 == 'top' and b2 == 'right':
                    dest_rect = fitz.Rect(destino.x1, destino.y0 - sangria_pt, destino.x1 + sangria_pt, destino.y0)
                elif b1 == 'bottom' and b2 == 'left':
                    dest_rect = fitz.Rect(destino.x0 - sangria_pt, destino.y1, destino.x0, destino.y1 + sangria_pt)
                elif b1 == 'bottom' and b2 == 'right':
                    dest_rect = fitz.Rect(destino.x1, destino.y1, destino.x1 + sangria_pt, destino.y1 + sangria_pt)
                else:
                    continue
                RefazerTab.inserir_imagem_na_pagina(nova, img, dest_rect)

    @staticmethod
    def pagina_tem_conteudo(page):
        if page.get_contents():
            return True
        if page.get_text("text").strip():
            return True
        if page.get_images():
            return True
        return False

    @staticmethod
    def obter_area_corte_segura(page, w_ref, h_ref):
        if page.trimbox and page.trimbox.width > 0 and page.trimbox.height > 0:
            return page.trimbox
        rect = page.rect
        if rect.width > 0 and rect.height > 0:
            return rect
        return fitz.Rect(0, 0, w_ref, h_ref)

    @staticmethod
    def calcular_y_com_sangria(altura_pt, h, sangria_pt):
        if h + 2 * sangria_pt > altura_pt:
            y_center = (altura_pt - h) / 2
            return y_center, False
        else:
            y_center = (altura_pt - h) / 2
            y_min = sangria_pt
            y_max = altura_pt - h - sangria_pt
            y = max(y_min, min(y_center, y_max))
            return y, True

    @staticmethod
    def ajustar_para_media_box(rect, largura, altura):
        x0 = max(0, min(rect.x0, largura - 1))
        y0 = max(0, min(rect.y0, altura - 1))
        x1 = max(x0 + 1, min(rect.x1, largura))
        y1 = max(y0 + 1, min(rect.y1, altura))
        return fitz.Rect(x0, y0, x1, y1)

    @staticmethod
    def desenhar_marcas(pagina, destino, lado):
        s = pagina.new_shape()
        x0, y0, x1, y1 = destino.x0, destino.y0, destino.x1, destino.y1
        tam = RefazerTab.TAM_MARCA
        gap = RefazerTab.GAP_MARCA

        # MARCAS VERTICAIS
        s.draw_line((x0, y0 - tam), (x0, y0 - gap))
        s.draw_line((x1, y0 - tam), (x1, y0 - gap))
        s.draw_line((x0, y1 + tam), (x0, y1 + gap))
        s.draw_line((x1, y1 + tam), (x1, y1 + gap))

        # MARCAS HORIZONTAIS
        if lado == 'esquerda':
            s.draw_line((x0 - tam, y0), (x0 - gap, y0))
            s.draw_line((x0 - tam, y1), (x0 - gap, y1))
        elif lado == 'direita':
            s.draw_line((x1 + tam, y0), (x1 + gap, y0))
            s.draw_line((x1 + tam, y1), (x1 + gap, y1))

        s.finish(width=0.5, color=(0,0,0))
        s.commit()

    @staticmethod
    def _modo_miolo_refazer(tipo, quantidade):
        """A quantidade é a editada no Refazer, não a original da planilha."""
        if tipo == 'brochura':
            return 'dois_na_folha' if int(quantidade) > 10 else 'Corta_empilha'
        if tipo == 'grampo':
            return 'grampo'
        if tipo == '1up':
            return 'um_na_folha'
        if tipo == '2up':
            return 'dois_na_folha'
        raise ValueError(f'Tipo de montagem do Refazer desconhecido: {tipo}')

    @classmethod
    def _dimensoes_miolo_refazer(cls, fila, montagem):
        if not fila:
            return cls.LARGURA_PT, cls.ALTURA_PT
        dimensoes = re.search(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*[xX×]\s*(\d+(?:[.,]\d+)?)(?![\d.,])', fila)
        if not dimensoes:
            raise ValueError(f'A fila {fila} não informa o formato da folha (ex.: 24X33).')
        menor, maior = sorted(float(valor.replace(',', '.')) for valor in dimensoes.groups())
        if menor <= 0:
            raise ValueError(f'Formato de folha inválido na fila {fila}.')
        largura, altura = (menor, maior) if montagem == '1up' else (maior, menor)
        return largura * cls.CM_TO_PT, altura * cls.CM_TO_PT

    @gprint_pdf_local
    def montar_pdf(self, entrada, saida, tipo, quantidade=1, lote='', nome_original=None,
                   sangria_mm=None, fila_lpr=''):
        """Reutiliza montagem, marcas e identificação da aba Miolo.

        A cópia de entrada mantém a identificação original mesmo após redução.
        A quantidade escolhe o layout.
        """
        modo = self._modo_miolo_refazer(tipo, quantidade)
        largura, altura = self._dimensoes_miolo_refazer(fila_lpr, tipo)
        montadores = {
            'Corta_empilha': Corta_empilha,
            'dois_na_folha': dois_na_folha,
            'grampo': grampo,
            'um_na_folha': um_na_folha,
        }
        if sangria_mm is None:
            sangria_mm = obter_sangria_padrao_miolo()
        nome = os.path.splitext(os.path.basename(nome_original or entrada))[0]
        lote_curto = self._identificacao_lote(lote)
        identificacao = f'LOTE_{lote_curto}_{nome}' if lote_curto else nome
        identificacao = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', identificacao).strip(' .')
        # Limita somente a cópia temporária, preservando o lote no início.
        identificacao = identificacao[:160].rstrip(' .') or 'DPrint'
        with tempfile.TemporaryDirectory(prefix='gprint_ref_miolo_') as pasta_temp:
            entrada_identificada = os.path.join(pasta_temp, identificacao + '.pdf')
            shutil.copy2(entrada, entrada_identificada)
            # A redução, quando solicitada, já ocorreu antes da montagem.
            # Corta_empilha tem compressão ligada por padrão: desliga aqui
            # para respeitar o setor escolhido e evitar uma segunda redução.
            opcoes = {'comprimir_entrada': False} if modo == 'Corta_empilha' else {}
            resultado = montadores[modo](
                entrada_identificada, saida, largura, altura,
                sangria_mm=sangria_mm, add_marcas=True, **opcoes)
            if resultado is False or not os.path.isfile(saida) or os.path.getsize(saida) == 0:
                raise RuntimeError('A montagem do miolo não gerou um PDF válido.')
        return modo

    @gprint_pdf_local
    def adicionar_marca_dagua(self, caminho_pdf, texto, distancia_mm=3, caminho_saida=None):
        if not caminho_pdf.lower().endswith('.pdf'):
            return
        doc = fitz.open(caminho_pdf)

        margem_pt = distancia_mm * 2.83464567
        fonte_tamanho = 11
        cor = (1, 0, 0)
        for pagina in doc:
            w = pagina.rect.width
            x0 = 50
            x1 = w - 50
            y0 = margem_pt
            y1 = y0 + 40
            rect = fitz.Rect(x0, y0, x1, y1)
            pagina.insert_textbox(rect, texto, fontsize=fonte_tamanho, color=cor, fontname="helv", align=1)

        destino = caminho_saida if caminho_saida else caminho_pdf
        dir_destino = os.path.dirname(destino)
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=dir_destino, delete=False, suffix='.pdf') as tmp:
                tmp_path = tmp.name
            doc.save(tmp_path)
            doc.close()
            os.replace(tmp_path, destino)
        except Exception as e:
            print(f"Erro ao salvar PDF {destino}: {e}")
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)
            doc.close()
            raise

    def comprimir_pdf(self, entrada, saida):
        if not os.path.exists(self.GS_PATH):
            raise FileNotFoundError(f"Ghostscript não encontrado em: {self.GS_PATH}")
        comando = [
            self.GS_PATH,
            "-sDEVICE=pdfwrite",
            "-dCompatibilityLevel=1.4",
            "-dPDFSETTINGS=/ebook",
            "-dDownsampleColorImages=true",
            "-dDownsampleGrayImages=true",
            "-dDownsampleMonoImages=true",
            "-dColorImageResolution=150",
            "-dGrayImageResolution=150",
            "-dMonoImageResolution=150",
            "-dNOPAUSE",
            "-dQUIET",
            "-dBATCH",
            f"-sOutputFile={saida}",
            entrada
        ]
        try:
            subprocess.run(comando, check=True)
        except subprocess.CalledProcessError as e:
            print(f"Erro ao comprimir: {e}")
            shutil.copy(entrada, saida)

    def converter_em_contornos(self, entrada, saida):
        if not os.path.exists(self.GS_PATH):
            raise FileNotFoundError(f"Ghostscript não encontrado em: {self.GS_PATH}")
        comando = [
            self.GS_PATH,
            "-dNOPAUSE",
            "-dBATCH",
            "-dQUIET",
            "-sDEVICE=pdfwrite",
            "-dNoOutputFonts",
            f"-sOutputFile={saida}",
            entrada
        ]
        try:
            subprocess.run(comando, check=True)
        except subprocess.CalledProcessError as e:
            print(f"Erro ao converter em contornos: {e}")
            if entrada != saida:
                shutil.copy(entrada, saida)

    def listar_pastas(self, diretorio, reverse=False, *, propagar_erro=False):
        try:
            pastas = [p for p in os.listdir(diretorio) if os.path.isdir(os.path.join(diretorio, p))]
            pastas.sort(reverse=reverse)
            return pastas
        except Exception as e:
            if propagar_erro:
                raise
            messagebox.showerror("Erro", str(e), parent=self)
            return []

    @staticmethod
    def obter_indice_coluna(ws, nome_coluna):
        cabecalho = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
        if not cabecalho:
            return -1
        for i, valor in enumerate(cabecalho):
            if valor and str(valor).strip().lower() == nome_coluna.lower():
                return i
        return -1

    def _cliente_uiclap(self, cliente):
        return self._clientes_por_pasta.get(cliente, ('', ''))[1] in ('pdf', 'uiclap_legado')

    def _pasta_cliente_refazer(self, cliente):
        return self._clientes_por_pasta[cliente][0]

    def obter_lista_arquivos_da_pasta(self, pasta):
        """Lista as capas e os miolos em PDF na pasta do lote."""
        lista = []
        with os.scandir(pasta) as entradas:
            nomes = sorted((e.name for e in entradas
                            if e.is_file() and e.name.lower().endswith('.pdf')),
                           key=str.casefold)
        for nome in nomes:
            nome_base = os.path.splitext(nome)[0]
            tipo_match = re.search(r'(?:^|[\s_()\-])(capa|miolo)(?=$|[\s_()\-])',
                                   nome_base, re.IGNORECASE)
            if not tipo_match:
                continue
            tipo = tipo_match.group(1).upper()
            prefixo = nome_base[:tipo_match.start(1)].strip(' -_').casefold()
            restante = nome_base[tipo_match.end(1):].lstrip(' -_')
            codigo_match = re.match(r'(\d+)(?:v\d+)?(?=$|[\s_\-])', restante, re.IGNORECASE)
            codigo = codigo_match.group(1) if codigo_match else 'N/A'
            formato = re.search(r'(\d+(?:[.,]\d+)?)\s*[xX]\s*(\d+(?:[.,]\d+)?)', restante)
            # Sem Excel, brochura é o padrão do retrabalho. Grampo explícito
            # no nome mantém sua montagem própria.
            acabamento = 'Grampo' if re.search(r'\b(?:grampo|grampeado)\b', nome, re.IGNORECASE) else 'Brochura'
            lista.append({
                'nome': nome, 'tipo': tipo, 'linha': (), 'codigo': codigo,
                'origem_pdf': True,
                'caminho_fisico': os.path.join(pasta, nome),
                'acabamento': acabamento,
                'formato_miolo': formato.group(0) if formato else None,
                '_chave_par': (prefixo, codigo),
            })
        # Pareia somente quando há um único arquivo do outro tipo no lote.
        # A lista é completa antes de aplicar o filtro digitado pelo operador.
        pares = {}
        for item in lista:
            if item['codigo'] != 'N/A':
                pares.setdefault((item['_chave_par'], item['tipo']), []).append(item)
        for item in lista:
            outro_tipo = 'MIOLO' if item['tipo'] == 'CAPA' else 'CAPA'
            candidatos = pares.get((item['_chave_par'], outro_tipo), [])
            if len(candidatos) == 1:
                item['arquivo_relacionado'] = candidatos[0]['caminho_fisico']
            item.pop('_chave_par', None)
        return lista

    def obter_lista_arquivos_da_planilha(self, caminho_excel, cliente):
        wb = openpyxl.load_workbook(caminho_excel, data_only=True)
        ws = wb.active
        idx_capa = self.obter_indice_coluna(ws, "ARQUIVO CAPA")
        idx_miolo = self.obter_indice_coluna(ws, "ARQUIVO MIOLO")
        idx_caminho = self.obter_indice_coluna(ws, "CAMINHO DO ARQUIVO")

        if self._cliente_uiclap(cliente):
            idx_acabamento = self.obter_indice_coluna(ws, "Acabamento")
            idx_formato_miolo = self.obter_indice_coluna(ws, "FORMATO MIOLO")
        else:
            idx_acabamento = self.obter_indice_coluna(ws, "Encadernação")
            idx_formato_miolo = self.obter_indice_coluna(ws, "FORMATO MIOLO")

        lista = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if idx_capa != -1 and row[idx_capa]:
                nome = str(row[idx_capa]).strip()
                caminho_fisico = None
                if idx_caminho != -1 and row[idx_caminho]:
                    caminho_fisico = os.path.join(str(row[idx_caminho]).strip(), nome)
                acabamento = str(row[idx_acabamento]).strip() if idx_acabamento != -1 and row[idx_acabamento] else None
                formato_miolo = str(row[idx_formato_miolo]).strip() if idx_formato_miolo != -1 and row[idx_formato_miolo] else None
                lista.append({"nome": nome, "tipo": "CAPA", "linha": row, "caminho_fisico": caminho_fisico,
                              "acabamento": acabamento, "formato_miolo": formato_miolo})
            if idx_miolo != -1 and row[idx_miolo]:
                nome = str(row[idx_miolo]).strip()
                caminho_fisico = None
                if idx_caminho != -1 and row[idx_caminho]:
                    caminho_fisico = os.path.join(str(row[idx_caminho]).strip(), nome)
                acabamento = str(row[idx_acabamento]).strip() if idx_acabamento != -1 and row[idx_acabamento] else None
                formato_miolo = str(row[idx_formato_miolo]).strip() if idx_formato_miolo != -1 and row[idx_formato_miolo] else None
                lista.append({"nome": nome, "tipo": "MIOLO", "linha": row, "caminho_fisico": caminho_fisico,
                              "acabamento": acabamento, "formato_miolo": formato_miolo})
        wb.close()
        return lista

    def copiar_para_refazer(self, origem, pasta_lote, tipo, subpasta=None):
        if not os.path.exists(origem):
            return None
        destino_dir = os.path.join(pasta_lote, "REFAZER", tipo)
        if subpasta:
            destino_dir = os.path.join(destino_dir, subpasta)
        os.makedirs(destino_dir, exist_ok=True)
        destino = os.path.join(destino_dir, os.path.basename(origem))
        try:
            shutil.copy2(origem, destino)
            return destino
        except Exception as e:
            print(f"Erro ao copiar {origem}: {e}")
            return None

    # ---------- TOOLTIP (classe interna) ----------
    class ToolTip:
        def __init__(self, widget):
            self.widget = widget
            self.tipwindow = None
            self.id = None
            self.x = self.y = 0
            self.text = ''
            widget.bind('<Enter>', self.enter)
            widget.bind('<Leave>', self.leave)
            widget.bind('<Motion>', self.motion)

        def enter(self, event=None):
            self.schedule()

        def leave(self, event=None):
            self.unschedule()
            self.hidetip()

        def motion(self, event=None):
            self.x, self.y = event.x, event.y

        def schedule(self):
            self.unschedule()
            self.id = self.widget.after(500, self.showtip)

        def unschedule(self):
            id_ = self.id
            self.id = None
            if id_:
                self.widget.after_cancel(id_)

        def showtip(self, event=None):
            item = self.widget.identify_row(self.y)
            col = self.widget.identify_column(self.x)
            if not item or col != '#1':
                return
            nome = self.widget.item(item, 'values')[0]
            self.text = nome
            x, y, _, _ = self.widget.bbox(item, col)
            x += self.widget.winfo_rootx() + 25
            y += self.widget.winfo_rooty() + 25
            self.tipwindow = tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{x}+{y}")
            label = tk.Label(tw, text=self.text, justify='left', background="#ffffe0", relief='solid', borderwidth=1,
                             font=("Arial", 9))
            label.pack()

        def hidetip(self):
            tw = self.tipwindow
            self.tipwindow = None
            if tw:
                tw.destroy()

    # ---------- CONSTRUÇÃO DA INTERFACE ----------
    def _criar_interface(self):
        # Configurar grid do frame principal
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        main_frame = ttk.Frame(self)
        main_frame.grid(row=0, column=0, sticky="nsew")
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(1, weight=1)  # PanedWindow vai expandir

        # ================= TOPO - FILTROS =================
        top = ttk.LabelFrame(main_frame, text="Filtros", bootstyle=PRIMARY)
        top.grid(row=0, column=0, sticky="ew", padx=8, pady=5)
        top.grid_columnconfigure(1, weight=1)
        top.grid_columnconfigure(3, weight=2)

        ttk.Label(top, text="Cliente").grid(row=0, column=0, padx=5, pady=5, sticky="w")
        self.cb_cliente = ttk.Combobox(top, textvariable=self.pasta_var, state="readonly")
        self.cb_cliente.grid(row=0, column=1, padx=5, pady=5, sticky="ew")
        self.cb_cliente.bind("<<ComboboxSelected>>", self.on_cliente_change)
        ttk.Button(top, text="Atualizar clientes", command=self.carregar_clientes).grid(
            row=0, column=4, padx=(0, 5), pady=5)


        ttk.Label(top, text="Lote").grid(row=0, column=2, padx=5, pady=5, sticky="w")
        campo_lote = ttk.Frame(top)
        campo_lote.grid(row=0, column=3, padx=5, pady=5, sticky="ew")
        campo_lote.columnconfigure(2, weight=1)
        ttk.Label(campo_lote, text="Buscar nº").grid(row=0, column=0, padx=(0, 4))
        busca_lote = ttk.Entry(campo_lote, textvariable=self.busca_lote_var, width=10)
        busca_lote.grid(row=0, column=1, padx=(0, 6))
        busca_lote.bind("<Return>", self._confirmar_busca_lote)
        self.cb_lote = ttk.Combobox(campo_lote, textvariable=self.subpasta_var, state="readonly")
        self.cb_lote.grid(row=0, column=2, sticky="ew")
        self.cb_lote.bind("<<ComboboxSelected>>", self.on_lote_change)
        self.busca_lote_var.trace_add("write", self._filtrar_lotes)

        ttk.Label(top, text="Operador").grid(row=1, column=0, padx=5, pady=5, sticky="w")
        conta = self.app.conta
        self.operador_texto = tk.StringVar(value=conta.nome or conta.login)
        ttk.Label(top, textvariable=self.operador_texto).grid(row=1, column=1, padx=5, pady=5, sticky='w')

        ttk.Label(top, text="Filtro").grid(row=1, column=2, padx=5, pady=5, sticky="w")
        filtro_entry = ttk.Entry(top, textvariable=self.filtro_var)
        filtro_entry.grid(row=1, column=3, padx=5, pady=5, sticky="ew")
        filtro_entry.bind("<Return>", lambda e: self.buscar_arquivos())

        # Botões principais (sem progressbar aqui)
        botoes_top = ttk.Frame(top)
        botoes_top.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(8, 5))
        botoes_top.grid_columnconfigure(0, weight=1)
        botoes_top.grid_columnconfigure(1, weight=1)
        botoes_top.grid_columnconfigure(2, weight=1)

        self.btn_buscar = ttk.Button(botoes_top, text="Buscar", command=self.buscar_arquivos,
                                    bootstyle=PRIMARY)
        self.btn_buscar.grid(row=0, column=0, padx=5, sticky="ew")

        self.btn_preparar = ttk.Button(botoes_top, text="Adicionar à fila",
                                    command=self.preparar_processamento, bootstyle=INFO)
        self.btn_preparar.grid(row=0, column=1, padx=5, sticky="ew")

        self.btn_limpar = ttk.Button(botoes_top, text="Limpar filtros", command=self.limpar,
                                    bootstyle=DANGER)
        self.btn_limpar.grid(row=0, column=2, padx=5, sticky="ew")
        if self.app.conta.admin:
            ttk.Button(botoes_top, text='Resumo de perdas (restrito)',
                       command=self.mostrar_resumo_perdas, bootstyle=SECONDARY
                       ).grid(row=1, column=0, columnspan=3, sticky='ew', padx=5, pady=(6, 0))

        paned = tk.PanedWindow(main_frame, orient="vertical", sashrelief="raised", sashwidth=8, bg="#000000")
        paned.grid(row=1, column=0, sticky="nsew", pady=5,padx=10)

        # --- Lista de arquivos ---
        frame_lista = ttk.LabelFrame(paned, text="Arquivos", bootstyle=PRIMARY)
        paned.add(frame_lista, stretch="always", minsize=110)

        tree_container = ttk.Frame(frame_lista)
        tree_container.pack(fill="both", expand=True, padx=5, pady=5)
        tree_container.rowconfigure(0, weight=1)
        tree_container.columnconfigure(0, weight=1)

        self.tree_selecao = ttk.Treeview(tree_container, columns=("Nome",), show="headings", selectmode="extended")
        self.tree_selecao.heading("Nome", text="Nome")
        self.tree_selecao.column("Nome", width=120)
        vsb1 = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree_selecao.yview)
        hsb1 = ttk.Scrollbar(tree_container, orient="horizontal", command=self.tree_selecao.xview)
        self.tree_selecao.configure(yscrollcommand=vsb1.set, xscrollcommand=hsb1.set)
        self.tree_selecao.grid(row=0, column=0, sticky="nsew")
        vsb1.grid(row=0, column=1, sticky="ns")
        hsb1.grid(row=1, column=0, sticky="ew")
        self.ToolTip(self.tree_selecao)

        # --- Edição inteligente ---
        self.frame_edicao = ttk.LabelFrame(paned, text="Edição Inteligente · Fila de retrabalho", bootstyle=PRIMARY)
        paned.add(self.frame_edicao, stretch="always", minsize=195)

        self.update_idletasks()
        paned.sash_place(0, 0, 190)

        self.frame_edicao.grid_rowconfigure(1, weight=1)
        self.frame_edicao.grid_columnconfigure(0, weight=1)

        toolbar = ttk.Frame(self.frame_edicao)
        toolbar.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 0))
        ttk.Label(toolbar, textvariable=self._resumo_fila).pack(side='left', padx=5)
        ttk.Button(toolbar, text='Remover selecionados', command=self.remover_da_fila,
                   bootstyle='danger-outline').pack(side='right', padx=5)
        ttk.Button(toolbar, text='Limpar fila', command=self.limpar_fila,
                   bootstyle='secondary-outline').pack(side='right')

        edit_container = ttk.Frame(self.frame_edicao)
        edit_container.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        edit_container.rowconfigure(0, weight=1)
        edit_container.columnconfigure(0, weight=1)

        colunas = ('Nome', 'Código', 'Quantidade', 'Setor', 'Máquina', 'Fila LPR', 'Cliente', 'Lote', 'Tipo', 'Montagem')
        self.tree_edicao = ttk.Treeview(
            edit_container, columns=colunas, show='headings', selectmode='extended',
            displaycolumns=('Cliente', 'Lote', 'Tipo', 'Nome', 'Quantidade', 'Montagem', 'Setor', 'Máquina', 'Fila LPR', 'Código'))
        for coluna, titulo, largura, ancora in (
            ('Cliente', 'Cliente', 125, 'w'), ('Lote', 'Lote', 145, 'w'), ('Tipo', 'Tipo', 55, 'center'),
            ('Nome', 'Arquivo', 235, 'w'), ('Quantidade', 'Qtd.', 55, 'center'), ('Setor', 'Setor', 150, 'w'),
            ('Montagem', 'Montagem', 115, 'w'),
            ('Máquina', 'Máquina', 115, 'w'), ('Fila LPR', 'Fila LPR', 180, 'w'), ('Código', 'Código', 75, 'center'),
        ):
            self.tree_edicao.heading(coluna, text=titulo)
            self.tree_edicao.column(coluna, width=largura, minwidth=45, anchor=ancora, stretch=coluna == 'Nome')

        vsb2 = ttk.Scrollbar(edit_container, orient="vertical", command=self.tree_edicao.yview)
        hsb2 = ttk.Scrollbar(edit_container, orient="horizontal", command=self.tree_edicao.xview)
        self.tree_edicao.configure(yscrollcommand=vsb2.set, xscrollcommand=hsb2.set)
        self.tree_edicao.grid(row=0, column=0, sticky="nsew")
        vsb2.grid(row=0, column=1, sticky="ns")
        hsb2.grid(row=1, column=0, sticky="ew")

        # --- Painel inferior de edição (sem botão de processar) ---
        painel_inferior = ttk.Frame(self.frame_edicao)
        painel_inferior.grid(row=2, column=0, sticky="ew", padx=5, pady=(0, 5))

        controles = ttk.Frame(painel_inferior)
        controles.pack(side="left", fill="x", expand=True)

        ttk.Label(controles, text="Setor:").pack(side="left", padx=(0, 5))
        self.cb_setor = ttk.Combobox(controles, width=17, state="readonly")
        self.cb_setor.pack(side="left", padx=5)

        ttk.Label(controles, text="Máquina:").pack(side="left", padx=(10, 5))
        self.cb_maquina = ttk.Combobox(controles, values=self.MAQUINAS_REF, width=18, state='readonly')
        self.cb_maquina.pack(side="left", padx=5)
        self.cb_maquina.current(0)
        self.cb_maquina.bind('<<ComboboxSelected>>', self._alterar_maquina_refazer)

        ttk.Label(controles, text='Fila:').pack(side='left', padx=(7, 2))
        self.cb_fila_refazer = ttk.Combobox(controles, width=18, values=[], state='readonly')
        self.cb_fila_refazer.pack(side='left', padx=3)
        self._ajustar_altura_edicao()
        self.tree_edicao.bind('<<ThemeChanged>>', self._ajustar_altura_edicao, add='+')

        self.btn_aplicar_sel = ttk.Button(controles, text="Aplicar seleção",
                                        bootstyle=SECONDARY, command=self.aplicar_nos_selecionados)
        self.btn_aplicar_sel.pack(side="left", padx=10)

        self.btn_aplicar_todos = ttk.Button(controles, text="Aplicar à fila",
                                            bootstyle=PRIMARY, command=self.aplicar_em_todos)
        self.btn_aplicar_todos.pack(side="left", padx=5)

        # NOTA: O botão "PROCESSAR" que estava aqui foi removido e será criado no status_frame abaixo.

        self.tree_edicao.bind("<Button-1>", self.edicao_inline)
        self.tree_edicao.bind('<Delete>', self.remover_da_fila)
        # Ao selecionar um trabalho, mostrar no rodapé sua máquina e fila.
        self.tree_edicao.bind('<<TreeviewSelect>>', self._sincronizar_selecao_refazer)

        # Só manda para a impressora quando o operador marcar esta opção.
        opcoes_envio = ttk.Frame(main_frame)
        opcoes_envio.grid(row=4, column=0, sticky='ew', padx=12, pady=(0, 5))
        ttk.Checkbutton(opcoes_envio, text='Enviar os PDFs preparados às impressoras',
                        variable=self.enviar_refazer_var, bootstyle='info-square-toggle').pack(side='left')
        ttk.Checkbutton(opcoes_envio, text='Enviar apenas uma cópia (miolo)',
                        variable=self.enviar_uma_copia_var, bootstyle='info-square-toggle').pack(
                            side='left', padx=12)

        # ================= ANDAMENTO (PROGRESSBAR) =================
        progress_frame = ttk.LabelFrame(main_frame, text="⏳ Andamento", bootstyle=SUCCESS)
        progress_frame.grid(row=2, column=0, sticky="ew", pady=5, padx=10)
        progress_frame.columnconfigure(0, weight=1)

        self.progress = ttk.Progressbar(
            progress_frame,
            mode='determinate',
            bootstyle="primary-striped"
        )
        self.progress.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 5))

        self.progress_label = ttk.Label(progress_frame, text="0/0")
        self.progress_label.grid(row=0, column=1, padx=(0, 10), pady=5)

        # ================= STATUS E BOTÃO PROCESSAR =================
        # Cria a variável de status se não existir
        if not hasattr(self, 'status_var'):
            self.status_var = tk.StringVar(value="✅ Pronto para processar")

        status_frame = ttk.Frame(main_frame)
        status_frame.grid(row=3, column=0, sticky="ew", pady=5, padx=10)
        status_frame.columnconfigure(0, weight=1)

        self.status_label = ttk.Label(
            status_frame,
            textvariable=self.status_var,
            font=("Segoe UI", 10, "bold"),
            bootstyle="success"
        )
        self.status_label.grid(row=0, column=0, sticky="w")

        self.btn_processar = ttk.Button(
            status_frame,
            text="▶ PROCESSAR",
            command=self.executar,   # comando original do botão removido
            bootstyle=SUCCESS,        # pode trocar para SUCCESS se preferir
            width=22
        )
        self.btn_processar.grid(row=0, column=1, sticky="e")

    def atualizar_setores_refazer(self):
        if self._consulta_setores_refazer:
            return
        self._consulta_setores_refazer = True

        def consultar():
            try:
                setores = self.app.repositorio_equipamentos.listar_setores()
            except DPrintCadastroErro as exc:
                logging.warning('Refazer: cadastro de setores indisponível: %s', exc)
                setores = None
            try:
                self.after(0, self._aplicar_setores_refazer, setores)
            except (tk.TclError, RuntimeError):
                pass
        threading.Thread(target=consultar, daemon=True).start()

    def _aplicar_setores_refazer(self, setores):
        self._consulta_setores_refazer = False
        if setores is None or not self.winfo_exists():
            return
        self._setores_refazer = {r['nome']: r['tratamento'] for r in setores}
        nomes = tuple(self._setores_refazer)
        self.cb_setor.configure(values=nomes)
        if self.cb_setor.get() not in self._setores_refazer:
            self.cb_setor.set(next(iter(nomes), ''))

    def atualizar_destinos_refazer(self):
        """Lê cadastro em segundo plano ao entrar na aba; não bloqueia a abertura."""
        if getattr(self, '_consulta_refazer_em_andamento', False):
            return
        self._consulta_refazer_em_andamento = True
        def consultar():
            try:
                repo = self.app.repositorio_equipamentos
                equipamentos = repo.listar_equipamentos()
                filas = {e['id']: {f['nome']: f for f in repo.listar_filas(e['id'])}
                         for e in equipamentos}
                self.after(0, lambda: self._destinos_refazer_carregados(equipamentos, filas))
            except Exception as exc:
                logging.warning('Refazer: cadastro de equipamentos indisponível: %s', exc)
                self.after(0, lambda: setattr(self, '_consulta_refazer_em_andamento', False))
        threading.Thread(target=consultar, daemon=True).start()

    def _destinos_refazer_carregados(self, equipamentos, filas):
        self._consulta_refazer_em_andamento = False
        self._equipamentos_refazer = {e['nome']: e for e in equipamentos}
        self._filas_refazer = filas
        nomes = list(self._equipamentos_refazer)
        self.cb_maquina.configure(values=nomes)
        if self.cb_maquina.get() not in nomes:
            self.cb_maquina.set(nomes[0] if len(nomes) == 1 else '')
        self._alterar_maquina_refazer()

    def _filas_para_refazer(self, maquina, tipo=None):
        e = self._equipamentos_refazer.get(maquina)
        if not e or (tipo and e['tipo'] not in (tipo, 'AMBOS')):
            return []
        return list(self._filas_refazer.get(e['id'], {}))

    def _alterar_maquina_refazer(self, _event=None):
        # Usa exatamente as filas ATIVAS cadastradas para essa máquina.
        # Não acrescenta/remove prefixos; não modifica argumentos LPR.
        filas = self._filas_para_refazer(self.cb_maquina.get())
        self.cb_fila_refazer.configure(values=filas)
        if self.cb_fila_refazer.get() not in filas:
            self.cb_fila_refazer.set('')

    def _sincronizar_selecao_refazer(self, _event=None):
        """Mostra os dados da linha selecionada nos controles inferiores."""
        escolhidos = self.tree_edicao.selection()
        if len(escolhidos) != 1:
            return
        dados = self.tree_edicao.item(escolhidos[0], 'values')
        if len(dados) < 6:
            return
        self.cb_setor.set(dados[3])
        self.cb_maquina.set(dados[4])
        self._alterar_maquina_refazer()
        filas = self._filas_para_refazer(dados[4], self._tipo_linha_refazer(escolhidos[0]))
        self.cb_fila_refazer.set(dados[5] if dados[5] in filas else '')

    def _tipo_linha_refazer(self, iid):
        return self._fila_refazer.get(iid, {}).get('tipo', '')

    def _validar_destinos_refazer(self):
        """Valida os destinos dos itens que serão enviados."""
        if not self.enviar_refazer_var.get():
            return {}
        uma_copia = self.enviar_uma_copia_var.get()
        plano = {}
        for iid in self.tree_edicao.get_children():
            linha = self.tree_edicao.item(iid, 'values')
            quantidade = int(linha[2])
            if quantidade == 0:
                continue
            if not self._equipamentos_refazer:
                raise ValueError('O cadastro de equipamentos está indisponível. Abra a aba novamente.')
            tipo = self._tipo_linha_refazer(iid)
            if not tipo:
                raise ValueError(f'Não foi possível identificar Capa/Miolo de {linha[0]}.')
            try:
                plano[iid] = gprint_validar_destino_refazer(
                    self._equipamentos_refazer, self._filas_refazer,
                    linha[4], linha[5], tipo)
            except ValueError as exc:
                raise ValueError(f"{linha[0]}: {exc}") from exc
            plano[iid]['envios'] = (
                1 if tipo == 'CAPA' or uma_copia or quantidade > 10 else quantidade
            )
        return plano

    @staticmethod
    def _identificacao_lote(lote):
        texto = str(lote or '').strip()
        numero = re.match(r'^([0-9]+)(?=$|[\s_\-\[])', texto)
        return numero.group(1) if numero else texto

    @staticmethod
    def _nome_trabalho_refazer(nome_pdf, lote=''):
        """Identificação curta e ASCII para compatibilidade com o LPR do Windows.

        Não altera o nome do PDF final e não altera o nome da fila.
        """
        import hashlib
        import unicodedata
        base = os.path.splitext(os.path.basename(nome_pdf))[0]
        ascii_nome = unicodedata.normalize('NFKD', base).encode('ascii', 'ignore').decode('ascii')
        ascii_nome = re.sub(r'[^A-Za-z0-9_.-]+', '_', ascii_nome).strip('_.-')
        lote_curto = RefazerTab._identificacao_lote(lote)
        lote_ascii = unicodedata.normalize('NFKD', lote_curto).encode('ascii', 'ignore').decode('ascii')
        lote_ascii = re.sub(r'[^A-Za-z0-9_.-]+', '_', lote_ascii).strip('_.-')
        identidade = f'{lote}|{base}' if lote else base
        sufixo = hashlib.sha1(identidade.encode('utf-8')).hexdigest()[:6]
        prefixo = f'LOTE_{lote_ascii[:32]}_' if lote_ascii else ''
        return prefixo + (ascii_nome[:32].rstrip('_.-') or 'DPrint') + '_' + sufixo

    def _enviar_refazer_lpr(self, arquivo_pdf, destino):
        """Envio exclusivo do Refazer com copia TEMPORARIA de nome curto.

        A montagem e o PDF final NAO sao modificados. A fila/IP continuam exatos.
        As outras rotinas LPR do programa permanecem inalteradas.
        """
        maquina = destino['maquina']
        fila = destino['fila']
        nome_trabalho = self._nome_trabalho_refazer(arquivo_pdf, destino.get('lote', ''))
        if not os.path.isfile(arquivo_pdf):
            return False, 'PDF final não encontrado.'
        try:
            if os.path.getsize(arquivo_pdf) == 0:
                return False, 'PDF final está vazio.'
        except OSError as exc:
            return False, f'Não foi possível acessar o PDF final: {exc}'

        # Diferentemente da montagem, somente o arquivo TEMPORÁRIO recebe nome curto.
        # Em especial, evita caminhos enormes/com acentos que o lpr.exe não consegue ler.
        temp_dir = tempfile.mkdtemp(prefix='gpr_')
        try:
            nome_temp = 'job_' + uuid.uuid4().hex[:10] + '.pdf'
            pdf_temp = os.path.join(temp_dir, nome_temp)
            shutil.copy2(arquivo_pdf, pdf_temp)
            if not os.path.isfile(pdf_temp) or os.path.getsize(pdf_temp) == 0:
                return False, 'Não foi possível preparar o arquivo temporário para envio.'
            # Confirma que a cópia temporária pode ser lida antes de chamar o LPR.
            with open(pdf_temp, 'rb') as copia:
                if not copia.read(5).startswith(b'%PDF-'):
                    return False, 'Arquivo temporário não é um PDF válido.'
            comando = ['lpr', '-S', maquina['ip'], '-P', fila, '-J', nome_trabalho, pdf_temp]
            resultado = gprint_executar_lpr(maquina['ip'], comando, capture_output=True, text=True, timeout=120)
            if resultado.returncode != 0:
                return False, (resultado.stderr or resultado.stdout or
                               f'Código de saída {resultado.returncode}').strip()
            return True, ''
        except subprocess.TimeoutExpired:
            raise
        except Exception as exc:
            return False, str(exc)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _enviar_resultados_refazer(self, trabalhos, progresso):
        """Envia em sequência e registra o resultado de todas as cópias de cada PDF."""
        total = sum(destino['envios'] for _, destino, _ in trabalhos)
        progresso(0, max(1, total), f'Enviando: 0/{total}')
        enviados = 0
        posicao = 0
        falhas = []
        for arquivo, destino, registro_id in trabalhos:
            quantidade = destino['envios']
            maquina = destino['maquina']
            nome_pdf = os.path.basename(arquivo)
            aceitos = 0
            erros = []
            for copia in range(1, quantidade + 1):
                progresso(posicao + copia - 1, total, f'Enviando: {posicao + copia}/{total}')
                timeout = False
                try:
                    ok, detalhe = self._enviar_refazer_lpr(arquivo, destino)
                except subprocess.TimeoutExpired:
                    timeout = True
                    ok, detalhe = False, 'tempo esgotado, aceite incerto'
                self.app.registrar_log_sqlite({
                    'usuario': self.app.conta.login, 'lote': destino['pasta_lote'], 'pilha': 'Refazer',
                    'cliente': destino['cliente'],
                    'arquivo': nome_pdf, 'maquina': gprint_nome_maquina(maquina), 'ip': maquina['ip'],
                    'formato': destino['fila'], 'modo': f"refazer_{destino['tipo'].lower()}",
                    'quantidade': destino['quantidade'] if destino['tipo'] == 'CAPA' else 1,
                    'status': 'Enviado' if ok else 'Timeout no envio' if timeout else 'Falha no envio',
                    'erro': detalhe, 'copia': f'{copia}/{quantidade}', 'envio_ok': int(ok),
                })
                if timeout:
                    erros.append(f'cópia {copia}: {detalhe}')
                    if copia < quantidade:
                        erros.append(f'{quantidade - copia} cópia(s) restantes sem tentativa')
                    break
                if ok:
                    aceitos += 1
                    logging.info('Refazer: LPR aceitou cópia %d/%d (%s / %s / %s)',
                                 copia, quantidade, os.path.basename(arquivo),
                                 destino['maquina']['nome'], destino['fila'])
                else:
                    erros.append(f'cópia {copia}: {detalhe}')
                if posicao + copia < total:
                    time.sleep(1.5)
            enviados += aceitos
            erro = ''
            if erros:
                erro = f'{aceitos}/{quantidade} envios aceitos. ' + ' | '.join(erros)
                falha = (f"{os.path.basename(arquivo)} ({destino['maquina']['nome']} / "
                         f"{destino['fila']}): {erro}")
                falhas.append(falha)
                logging.error('Refazer - falha LPR: %s', falha)
            try:
                self.repositorio_refazer.registrar(
                    id=registro_id, envio_status='FALHOU' if erros else 'ENVIADO', erro=erro)
            except Exception:
                logging.exception('Refazer: erro ao registrar retorno do LPR localmente')
                falhas.append('Falha ao registrar o resultado no historico local.')
            posicao += quantidade
            progresso(posicao, total, f'Enviando: {posicao}/{total}')
        return enviados, falhas


    # ---------- HANDLERS E LÓGICA ----------
    def _limpar_lista_origem(self):
        self.tree_selecao.delete(*self.tree_selecao.get_children())
        self.lista_completa = []
        self._origem_lista = None

    def _atualizar_resumo_fila(self):
        lotes = {item['pasta_lote'] for item in self._fila_refazer.values()}
        clientes = {item['cliente'] for item in self._fila_refazer.values()}
        self._resumo_fila.set(
            f'{len(self._fila_refazer)} item(ns)  ·  {len(lotes)} lote(s)  ·  {len(clientes)} cliente(s)'
            if self._fila_refazer else 'Fila vazia'
        )

    def remover_da_fila(self, _event=None):
        if self._refazer_em_execucao:
            return
        self._finalizar_editor_refazer(cancelar=True)
        selecionados = self.tree_edicao.selection()
        for iid in selecionados:
            self._fila_refazer.pop(iid, None)
        self.tree_edicao.delete(*selecionados)
        self._atualizar_resumo_fila()

    def limpar_fila(self):
        if self._refazer_em_execucao or not self._fila_refazer:
            return
        if messagebox.askyesno('DPrint - Limpar fila', 'Remover todos os itens da fila de retrabalho?', parent=self):
            self._esvaziar_fila()

    def _esvaziar_fila(self):
        self._finalizar_editor_refazer(cancelar=True)
        self.tree_edicao.delete(*self.tree_edicao.get_children())
        self._fila_refazer.clear()
        self._atualizar_resumo_fila()

    def on_cliente_change(self, event=None):
        self._limpar_lista_origem()
        self.atualizar_subpastas()

    def on_lote_change(self, event=None):
        lote = self.subpasta_var.get()
        if not lote:
            return
        self._limpar_lista_origem()
        self.buscar_arquivos()

    def atualizar_subpastas(self, event=None):
        cliente = self.pasta_var.get()
        base = self._clientes_por_pasta.get(cliente)
        pedido = self._consulta_lotes_refazer = object()
        self.lotes_disponiveis = []
        self.busca_lote_var.set("")
        self.cb_lote.configure(values=())
        self.cb_lote.set("")
        if not base:
            return
        resposta = queue.SimpleQueue()

        def buscar():
            try:
                resposta.put(self.listar_pastas(base[0], reverse=True, propagar_erro=True))
            except Exception:
                logging.exception('Não foi possível listar os lotes do cliente %s.', cliente)
                resposta.put([])

        def aplicar():
            if self._consulta_lotes_refazer is not pedido:
                return
            try:
                self.lotes_disponiveis = resposta.get_nowait()
            except queue.Empty:
                self.after(100, aplicar)
                return
            self._filtrar_lotes()
            if self.lotes_disponiveis:
                self.cb_lote.current(0)

        threading.Thread(target=buscar, daemon=True).start()
        self.after(100, aplicar)

    def _filtrar_lotes(self, *_):
        termo = self.busca_lote_var.get().strip().casefold()
        if not termo:
            lotes = self.lotes_disponiveis
        elif termo.isdecimal():
            lotes = [lote for lote in self.lotes_disponiveis
                     if self._identificacao_lote(lote).startswith(termo)]
            lotes.sort(key=lambda lote: self._identificacao_lote(lote) != termo)
        else:
            lotes = [lote for lote in self.lotes_disponiveis if termo in lote.casefold()]
        self.cb_lote["values"] = lotes

    def _confirmar_busca_lote(self, event=None):
        termo = self.busca_lote_var.get().strip()
        lotes = self.cb_lote["values"]
        exatos = [lote for lote in lotes if self._identificacao_lote(lote) == termo]
        if len(exatos) == 1 or len(lotes) == 1:
            self.cb_lote.set(exatos[0] if len(exatos) == 1 else lotes[0])
            self.on_lote_change()
        elif lotes:
            self.cb_lote.focus_set()
            self.cb_lote.event_generate("<Down>")
        else:
            messagebox.showinfo('DPrint - Refazer', 'Nenhum lote corresponde à busca.', parent=self)
        return "break"

    def carregar_clientes(self, recarregar=False):
        if self._carregando_clientes:
            self._recarregar_clientes |= recarregar
            return
        if self._refazer_em_execucao:
            return
        self._carregando_clientes = True

        def carregar():
            repositorio = self.app.repositorio_equipamentos if self.app else DPrintEquipamentosRepository()
            try:
                # Também funciona se o operador abrir Refazer durante a inicialização.
                repositorio.preparar_banco()
                clientes, avisos = gprint_clientes_das_pastas(repositorio.listar_pastas_refazer())
            except DPrintCadastroErro as erro:
                clientes, avisos = None, [str(erro)]
            self.after(0, self._aplicar_clientes, clientes, avisos)

        threading.Thread(target=carregar, daemon=True).start()

    def _aplicar_clientes(self, clientes, avisos):
        self._carregando_clientes = False
        if self._recarregar_clientes:
            self._recarregar_clientes = False
            self.carregar_clientes()
            return
        if self._refazer_em_execucao:
            return
        if clientes is not None:
            escolhido = self.pasta_var.get()
            anterior = self._clientes_por_pasta.get(escolhido)
            self._clientes_por_pasta = clientes
            self.cb_cliente.configure(values=list(clientes))
            if escolhido not in clientes:
                self.pasta_var.set(next(iter(clientes), ''))
            if self.pasta_var.get() != escolhido or clientes.get(escolhido) != anterior:
                self.on_cliente_change()
        if avisos:
            self.status_var.set(f"{len(avisos)} pasta(s) ou cadastro indisponível. Use Atualizar clientes.")
            for aviso in avisos:
                logging.warning('Refazer: %s', aviso)
        else:
            self.status_var.set(f'{len(clientes)} cliente(s) disponíveis')

    def buscar_arquivos(self):
        self._limpar_lista_origem()
        cliente = self.pasta_var.get()
        lote = self.subpasta_var.get()
        if not cliente or not lote:
            return
        pasta = os.path.join(self._pasta_cliente_refazer(cliente), lote)
        if self._clientes_por_pasta[cliente][1] == 'pdf':
            # Não reutiliza índices de uma planilha carregada anteriormente.
            self.idx_capa = self.idx_miolo = self.idx_caminho = -1
            try:
                self.lista_completa = self.obter_lista_arquivos_da_pasta(pasta)
            except OSError as exc:
                self.lista_completa = []
                for iid in self.tree_selecao.get_children():
                    self.tree_selecao.delete(iid)
                messagebox.showerror('DPrint - Refazer',
                                     f'Não foi possível acessar a pasta do lote:\n{exc}', parent=self)
                return
        else:
            try:
                arquivos_excel = [f for f in os.listdir(pasta) if f.lower().endswith(".xlsx")]
            except OSError as erro:
                messagebox.showerror('DPrint - Refazer', str(erro), parent=self)
                return
            planilha = None
            for arq in arquivos_excel:
                caminho = os.path.join(pasta, arq)
                try:
                    wb = openpyxl.load_workbook(caminho, data_only=True)
                    ws = wb.active
                    if self.obter_indice_coluna(ws, "ARQUIVO CAPA") != -1 or self.obter_indice_coluna(ws, "ARQUIVO MIOLO") != -1:
                        planilha = caminho
                        wb.close()
                        break
                    wb.close()
                except:
                    pass
            if not planilha:
                messagebox.showerror("Erro", "Planilha não encontrada.", parent=self)
                return

            wb = openpyxl.load_workbook(planilha, data_only=True)
            ws = wb.active
            self.idx_capa = self.obter_indice_coluna(ws, "ARQUIVO CAPA")
            self.idx_miolo = self.obter_indice_coluna(ws, "ARQUIVO MIOLO")
            self.idx_caminho = self.obter_indice_coluna(ws, "CAMINHO DO ARQUIVO")
            wb.close()

            self.lista_completa = self.obter_lista_arquivos_da_planilha(planilha, cliente)
        filtro = self.filtro_var.get().strip().lower()
        if filtro:
            filtros = [x.strip() for x in filtro.split(",")]
            self.lista_completa = [item for item in self.lista_completa if any(f in item["nome"].lower() for f in filtros)]

        for i in self.tree_selecao.get_children():
            self.tree_selecao.delete(i)
        for indice, item in enumerate(self.lista_completa):
            self.tree_selecao.insert("", "end", iid=str(indice), values=(item["nome"],))
        self._origem_lista = (cliente, lote, pasta)
        self.tree_selecao.column("Nome", width=min(600, self.tree_selecao.winfo_width()))

    def preparar_processamento(self):
        if self._refazer_em_execucao:
            return
        selecionados = self.tree_selecao.selection()
        if not selecionados or not self._origem_lista:
            messagebox.showinfo("DPrint - Refazer", "Selecione arquivos para adicionar à fila.", parent=self)
            return
        self._finalizar_editor_refazer()
        cliente, lote, pasta_lote = self._origem_lista
        coluna_codigo = 8 if self._cliente_uiclap(cliente) else 3
        chaves = {p['chave'] for p in self._fila_refazer.values()}
        adicionados = 0
        for iid in selecionados:
            item = self.lista_completa[int(iid)]
            linha = item['linha']
            nome = item['nome']
            tipo = item['tipo']
            origem = item.get('caminho_fisico') or os.path.join(pasta_lote, nome)
            chave = (ntpath.normcase(pasta_lote), tipo, ntpath.normcase(origem))
            if chave in chaves:
                continue
            chaves.add(chave)
            codigo = linha[coluna_codigo] if coluna_codigo < len(linha) else item.get('codigo', 'N/A')
            relacionadas = item.get('arquivo_relacionado')
            indice_outro = self.idx_miolo if tipo == 'CAPA' else self.idx_capa
            if not relacionadas and 0 <= indice_outro < len(linha) and linha[indice_outro]:
                pasta = (str(linha[self.idx_caminho]).strip()
                         if 0 <= self.idx_caminho < len(linha) and linha[self.idx_caminho] else pasta_lote)
                relacionadas = os.path.join(pasta, str(linha[indice_outro]).strip())
            opcoes = [e['nome'] for e in self._equipamentos_refazer.values() if e['tipo'] in (tipo, 'AMBOS')]
            maquina = opcoes[0] if len(opcoes) == 1 else (
                '' if self.enviar_refazer_var.get() else self.MAQUINAS_REF[0])
            setor = next(iter(self._setores_refazer), '')
            linha_id = self.tree_edicao.insert('', 'end', values=(
                nome, codigo, '1', setor, maquina, '', cliente, lote, tipo,
                ('Grampo' if re.search(r'grampo|grampeado', str(item.get('acabamento') or ''), re.I)
                 else 'Brochura') if tipo == 'MIOLO' else '—'))
            self._fila_refazer[linha_id] = dict(
                item, chave=chave, cliente=cliente, lote=lote, pasta_lote=pasta_lote,
                arquivo_relacionado=relacionadas)
            adicionados += 1
        self._atualizar_resumo_fila()
        repetidos = len(selecionados) - adicionados
        texto = f'{adicionados} item(ns) adicionado(s) à fila.'
        if repetidos:
            texto += f' {repetidos} já estava(m) na fila.'
        self.status_var.set(texto)

    def limpar(self):
        self._limpar_lista_origem()
        self.filtro_var.set("")

    def _aplicar_edicao_em_linhas(self, iids):
        """Atualiza setor/máquina/fila sem misturar filas de equipamentos distintos."""
        if self._refazer_em_execucao:
            return
        self._finalizar_editor_refazer()
        if not iids:
            messagebox.showinfo('DPrint - Refazer', 'Selecione pelo menos uma linha.', parent=self)
            return
        setor = self.cb_setor.get()
        if setor not in self._setores_refazer:
            messagebox.showwarning('DPrint - Refazer', 'Selecione um setor ativo.', parent=self)
            return
        maquina = self.cb_maquina.get()
        fila = self.cb_fila_refazer.get()
        enviar = self.enviar_refazer_var.get()

        # Validação atômica: não aplica somente parte de um conjunto misto.
        if enviar:
            for item in iids:
                quantidade = str(self.tree_edicao.item(item, 'values')[2])
                if quantidade.isdecimal() and int(quantidade) == 0:
                    continue
                tipo = self._tipo_linha_refazer(item)
                try:
                    gprint_validar_destino_refazer(
                        self._equipamentos_refazer, self._filas_refazer,
                        maquina, fila, tipo)
                except ValueError as exc:
                    messagebox.showwarning(
                        'DPrint - Refazer: equipamento e fila',
                        f'{exc}\n\nConfira a máquina e a fila antes de aplicar.', parent=self)
                    return

        for item in iids:
            valores = list(self.tree_edicao.item(item, 'values'))
            valores[3] = setor
            valores[4] = maquina
            # Se o envio estiver desativado, mantém o relatório editável sem
            # exigir cadastro de fila. Não transporta fila de outra máquina.
            filas = self._filas_para_refazer(maquina, self._tipo_linha_refazer(item))
            valores[5] = fila if fila in filas else ''
            self.tree_edicao.item(item, values=valores)

    def aplicar_nos_selecionados(self):
        self._aplicar_edicao_em_linhas(list(self.tree_edicao.selection()))

    def aplicar_em_todos(self):
        self._aplicar_edicao_em_linhas(list(self.tree_edicao.get_children()))

    def _finalizar_editor_refazer(self, cancelar=False, editor_esperado=None):
        """Finaliza a edicao no Treeview com seguranca, inclusive apos trocar de lote.

        As alteracoes de linha acontecem na thread principal do Tkinter.
        Eventos de FocusOut atrasados nao devem recriar nem alterar linhas apagadas.
        """
        estado = getattr(self, '_editor_refazer_ativo', None)
        if not estado:
            return
        widget, iid, indice = estado
        if editor_esperado is not None and widget is not editor_esperado:
            return  # Evento atrasado de outro editor.

        # Desativa a edicao ANTES de destruir o widget (destroy pode gerar FocusOut).
        self._editor_refazer_ativo = None
        try:
            if not cancelar and self.tree_edicao.winfo_exists() and self.tree_edicao.exists(iid):
                # Captura somente a coluna editada. Nao escreve valores antigos de
                # outras colunas, que podem ter mudado com os controles inferiores.
                novo = widget.get()
                atual = list(self.tree_edicao.item(iid, 'values'))
                if len(atual) >= 6:
                    if indice == 2:
                        novo = novo.strip() or '1'
                    if indice == 4 and novo != atual[4]:
                        atual[5] = ''  # Fila da maquina anterior nao e reaproveitada.
                    atual[indice] = novo
                    self.tree_edicao.item(iid, values=atual)
        except tk.TclError:
            # A janela ou a linha pode ter sido removida durante a troca de lote.
            logging.debug('Refazer: editor antigo descartado; linha nao existe mais.')
        finally:
            try:
                if widget.winfo_exists():
                    widget.destroy()
            except tk.TclError:
                pass

        if not cancelar and indice in (4, 5):
            try:
                if self.tree_edicao.winfo_exists():
                    self.after_idle(self._sincronizar_selecao_refazer)
            except tk.TclError:
                pass

    def _ajustar_altura_edicao(self, _evento=None):
        altura = max(combo.winfo_reqheight()
                     for combo in (self.cb_setor, self.cb_maquina, self.cb_fila_refazer)) + 4
        estilo = 'RefazerEdicao.Treeview'
        # Alterar o estilo dispara ThemeChanged. Grave só se a altura mudou.
        atual = self.tk.call('ttk::style', 'configure', estilo, '-rowheight')
        if str(atual) != str(altura):
            self.tk.call('ttk::style', 'configure', estilo, '-rowheight', altura)
        if self.tree_edicao.cget('style') != estilo:
            self.tree_edicao.configure(style=estilo)

    def edicao_inline(self, event):
        if event.state & 0x0005:  # Shift ou Ctrl para selecionar várias linhas.
            return
        """Edicao inteligente com callbacks de salvamento de uso unico."""
        if self.tree_edicao.identify_region(event.x, event.y) != 'cell':
            return
        iid = self.tree_edicao.identify_row(event.y)
        coluna = self.tree_edicao.identify_column(event.x)
        if self._refazer_em_execucao or not iid or not self.tree_edicao.exists(iid):
            return
        try:
            posicao = int(coluna.lstrip('#')) - 1
            if posicao < 0:
                return
            coluna_id = self.tree_edicao['displaycolumns'][posicao]
            indice = self.tree_edicao['columns'].index(coluna_id)
        except (ValueError, IndexError):
            return
        if indice not in (2, 3, 4, 5, 9) or (indice == 9 and self._tipo_linha_refazer(iid) != 'MIOLO'):
            return

        # Ao abrir outro editor, consolida o anterior ANTES de criar o novo.
        self._finalizar_editor_refazer()
        if not self.tree_edicao.exists(iid):
            return
        valores = list(self.tree_edicao.item(iid, 'values'))
        if len(valores) < 6:
            return
        bbox = self.tree_edicao.bbox(iid, coluna)
        if not bbox:
            return
        x, y, largura, altura = bbox

        if indice == 2:
            widget = tk.Entry(self.tree_edicao, justify='center', font=('Arial', 10, 'bold'))
        else:
            if indice == 9:
                opcoes = ('Brochura', 'Grampo', '1 na folha', '2 na folha')
            elif indice == 3:
                opcoes = list(self._setores_refazer)
            elif indice == 4:
                tipo = self._tipo_linha_refazer(iid)
                opcoes = [e['nome'] for e in self._equipamentos_refazer.values()
                          if e['tipo'] in (tipo, 'AMBOS')]
                if not opcoes and not self.enviar_refazer_var.get():
                    opcoes = list(self.MAQUINAS_REF)
            else:
                opcoes = self._filas_para_refazer(valores[4], self._tipo_linha_refazer(iid))
                if not opcoes:
                    messagebox.showinfo('DPrint - Refazer',
                        'Selecione primeiro uma maquina compativel com filas cadastradas.', parent=self)
                    return
            widget = ttk.Combobox(self.tree_edicao, values=opcoes, state='readonly')

        widget.place(x=x, y=y+1, width=largura, height=altura-2)
        if indice == 2:
            widget.insert(0, valores[indice])
        else:
            widget.set(valores[indice])
        self._editor_refazer_ativo = (widget, iid, indice)
        widget.focus_set()

        # O editor pode emitir <<ComboboxSelected>> e FocusOut na mesma edicao.
        # Apenas o primeiro evento salva. Os demais sao ignorados pela identidade.
        finalizar = lambda _event=None, w=widget: self._finalizar_editor_refazer(editor_esperado=w)
        if indice == 2:
            widget.bind('<Return>', finalizar)
        else:
            widget.bind('<<ComboboxSelected>>', finalizar)
        widget.bind('<FocusOut>', finalizar)
        widget.bind('<Escape>', lambda _event=None, w=widget:
                    self._finalizar_editor_refazer(cancelar=True, editor_esperado=w))

    def executar(self):
        if self._refazer_em_execucao or not self.app.permitir_trabalho():
            return
        self._refazer_em_execucao = True
        self.btn_processar.configure(state='disabled')
        iniciado = False
        try:
            iniciado = self._executar_refazer_impl()
        except Exception as exc:
            self._erro_refazer(exc)
        finally:
            if not iniciado:
                self._liberar_refazer()

    def _erro_refazer(self, exc):
        logging.error('Falha no Refazer', exc_info=exc)
        messagebox.showerror('DPrint - Refazer',
                             'Não foi possível concluir o processamento.\n' + str(exc),
                             parent=self)

    def _liberar_refazer(self):
        self.progress['value'] = 0
        self.progress_label.configure(text='0/0')
        self._refazer_em_execucao = False
        self.btn_processar.configure(state='normal')

    def _aguardar_refazer(self, resposta):
        if self._progresso_refazer is not None:
            valor, total, texto = self._progresso_refazer
            self.progress.configure(maximum=max(1, total), value=valor)
            self.progress_label.configure(text=texto)
        try:
            resumo, alerta, erro = resposta.get_nowait()
        except queue.Empty:
            self.after(100, self._aguardar_refazer, resposta)
            return

        try:
            if self._refazer_fila_concluida:
                self._esvaziar_fila()
            if erro is not None:
                if self.app.permitir_trabalho():
                    self._erro_refazer(erro)
                return
            self.status_var.set('Pronto para o próximo Refazer')
            if self.app.permitir_trabalho():
                (messagebox.showwarning if alerta else messagebox.showinfo)(
                    'DPrint - Resultado do Refazer', resumo, parent=self)
            else:
                logging.info('Refazer: %s', resumo)
        finally:
            self._liberar_refazer()

    def mostrar_resumo_perdas(self):
        if not self.app.conta.admin or not self.app.permitir_trabalho():
            return
        DPrintJanelaResumoPerdas(self, self.repositorio_refazer, self.app.repositorio_equipamentos)

    def _executar_refazer_impl(self):
        self._finalizar_editor_refazer()
        iids = self.tree_edicao.get_children()
        if not iids:
            messagebox.showinfo('DPrint - Refazer', 'Adicione arquivos à fila antes de processar.', parent=self)
            return
        try:
            for iid in iids:
                valores = self.tree_edicao.item(iid, "values")
                minimo = 1 if self._tipo_linha_refazer(iid) == 'CAPA' else 0
                if not str(valores[2]).isdecimal() or int(valores[2]) < minimo:
                    raise ValueError(f"{valores[0]}: informe uma quantidade de pelo menos {minimo}.")
                if valores[3] not in self._setores_refazer:
                    raise ValueError(f"{valores[0]}: selecione um setor ativo.")
            plano_destinos = self._validar_destinos_refazer()
        except ValueError as exc:
            messagebox.showwarning('DPrint - Refazer: destino de impressão', str(exc), parent=self)
            return
        total_envios = sum(destino['envios'] for destino in plano_destinos.values())
        if total_envios:
            if not messagebox.askyesno('DPrint - Confirmar envio do Refazer',
                    f'Serão feitos {total_envios} envio(s) LPR para {len(plano_destinos)} PDF(s).\n\n'
                    'Confirme se máquina e fila estão corretas.\n'
                    'Cada PDF de capa terá a quantidade informada na sua linha.', parent=self):
                return
        operador = self.app.conta.login
        sangria_miolo = obter_sangria_padrao_miolo()

        enviar_automatico = self.enviar_refazer_var.get()
        itens = [(iid, self.tree_edicao.item(iid, 'values'), dict(self._fila_refazer[iid]))
                 for iid in iids]
        setores = dict(self._setores_refazer)
        resposta = queue.SimpleQueue()
        self._progresso_refazer = (0, len(itens), 'Preparando Refazer…')
        self._refazer_fila_concluida = False

        def executar_lote():
            try:
                resumo, alerta = self._processar_lote_refazer(
                    itens, setores, plano_destinos, total_envios, operador, sangria_miolo, enviar_automatico)
            except Exception as exc:
                logging.exception('Falha no processamento do Refazer.')
                resposta.put((None, False, exc))
            else:
                resposta.put((resumo, alerta, None))

        threading.Thread(target=executar_lote, daemon=True).start()
        self.after(100, self._aguardar_refazer, resposta)
        return True

    def _processar_lote_refazer(self, itens, setores, plano_destinos, total_envios,
                                operador, sangria_miolo, enviar_automatico):
        def progresso(valor, total, texto):
            self._progresso_refazer = (valor, total, texto)

        self.repositorio_refazer.preparar_local()
        sessao_id = str(uuid.uuid4())

        copias_capas = []
        miolos_info = []
        arquivos_para_envio = []
        processados = 0

        total_itens = len(itens)
        destinos_ocupados = set()
        relacionados = []
        progresso(0, total_itens, f"Copiando: 0/{total_itens}")

        for idx, (iid, valores, item_original) in enumerate(itens, start=1):
            nome = valores[0]
            qtd = valores[2]
            setor = valores[3]
            maquina = valores[4]

            cliente, lote, pasta_lote = (item_original[k] for k in ('cliente', 'lote', 'pasta_lote'))
            tipo_atual = item_original['tipo']
            destino_impressao = plano_destinos.get(iid)
            if destino_impressao:
                destino_impressao.update(lote=lote, pasta_lote=pasta_lote, tipo=tipo_atual,
                                         quantidade=int(qtd), cliente=cliente)
            tratamento = setores[setor]
            registro_id = self.repositorio_refazer.registrar(
                sessao_id=sessao_id, cliente=cliente, lote=lote,
                arquivo_original=nome, codigo=str(valores[1]), tipo=tipo_atual,
                quantidade=max(0, int(qtd)), setor=setor, operador=operador,
                maquina=maquina, fila_lpr=str(valores[5]),
                montagem_status='PENDENTE',
                envio_status='PENDENTE' if plano_destinos.get(iid) else 'DESATIVADO')
            caminho_fisico = item_original['caminho_fisico']
            if not caminho_fisico or not os.path.exists(caminho_fisico):
                caminho_fisico = os.path.join(pasta_lote, nome)
            chave_destino = (ntpath.normcase(pasta_lote), tipo_atual,
                             ntpath.normcase(os.path.basename(caminho_fisico)))
            subpasta = f'{sessao_id[:8]}_{idx:03d}' if chave_destino in destinos_ocupados else None
            destinos_ocupados.add(chave_destino)
            destino = self.copiar_para_refazer(caminho_fisico, pasta_lote, tipo_atual, subpasta)
            self.repositorio_refazer.registrar(
                id=registro_id, montagem_status='COPIADO' if destino else 'FALHOU',
                pdf_resultado=destino or '',
                erro='' if destino else 'Arquivo original nao localizado ou copia falhou')

            if tipo_atual == "CAPA" and destino and destino.lower().endswith('.pdf'):
                copias_capas.append((
                    destino, os.path.splitext(nome)[0], tratamento,
                    destino_impressao, registro_id, int(qtd), lote,
                    item_original.get('origem_pdf', False), str(valores[5]),
                ))
            elif tipo_atual == "MIOLO" and destino and destino.lower().endswith('.pdf'):
                miolos_info.append((
                    destino,
                    os.path.splitext(nome)[0],
                    valores[9],
                    str(valores[5]),
                    tratamento,
                    destino_impressao,
                    registro_id,
                    int(qtd),
                    lote
                ))

            tipo_outro = 'MIOLO' if tipo_atual == 'CAPA' else 'CAPA'
            relacionado = item_original.get('arquivo_relacionado')
            if relacionado:
                relacionados.append((relacionado, pasta_lote, tipo_outro))

            progresso(idx, total_itens, f"Copiando: {idx}/{total_itens}")

        for origem, pasta_lote, tipo in relacionados:
            chave_destino = (ntpath.normcase(pasta_lote), tipo, ntpath.normcase(os.path.basename(origem)))
            if chave_destino not in destinos_ocupados:
                self.copiar_para_refazer(origem, pasta_lote, tipo)
                destinos_ocupados.add(chave_destino)

        # Etapa 2: montagem e identificação das capas
        total_capas = len(copias_capas)
        if total_capas > 0:
            progresso(0, total_capas, f"Capas: 0/{total_capas}")
            for idx, (destino, nome_base, tratamento, destino_impressao, registro_id,
                      quantidade, lote, origem_pdf, fila) in enumerate(copias_capas, start=1):
                try:
                    texto_marca = f'LOTE {self._identificacao_lote(lote)} - {nome_base}'
                    if origem_pdf:
                        with tempfile.TemporaryDirectory(prefix="capas_", dir=os.path.dirname(destino)) as pasta:
                            montado = os.path.join(pasta, "capa.pdf")
                            adicionar_marca_dagua(
                                destino, "", "", "", fila, propagar_erro=True,
                                texto_refazer=texto_marca, caminho_saida=montado,
                            )
                            os.replace(montado, destino)
                    else:
                        self.adicionar_marca_dagua(destino, texto_marca)
                    if tratamento == "curvas":
                        temp_outlines = os.path.splitext(destino)[0] + '_TEMP_OUTLINES.pdf'
                        self.converter_em_contornos(destino, temp_outlines)
                        os.replace(temp_outlines, destino)
                    if quantidade > 1:
                        with tempfile.TemporaryDirectory(prefix="capas_", dir=os.path.dirname(destino)) as pasta:
                            agrupado = os.path.join(pasta, "capas.pdf")
                            gprint_mesclar_capas([(destino, quantidade)], agrupado)
                            os.replace(agrupado, destino)
                    self.repositorio_refazer.registrar(
                        id=registro_id, montagem_status='PREPARADO', pdf_resultado=destino)
                    processados += 1
                    if destino_impressao and os.path.isfile(destino):
                        arquivos_para_envio.append((destino, destino_impressao, registro_id))
                except Exception as e:
                    self.repositorio_refazer.registrar(
                        id=registro_id, montagem_status='FALHOU', erro=str(e))
                    print(f"Erro na marca d'água/contornos de {nome_base}: {e}")
                progresso(idx, total_capas, f"Capas: {idx}/{total_capas}")

        # Etapa 3: processar miolos
        total_miolos = len(miolos_info)
        if total_miolos > 0:
            progresso(0, total_miolos, f"Miolos: 0/{total_miolos}")

            for idx, (copia_dest, nome_base, montagem, fila_lpr, tratamento, destino_impressao, registro_id, quantidade, lote) in enumerate(miolos_info, start=1):
                progresso(idx - 1, total_miolos, f"Miolo {idx}/{total_miolos}: {nome_base}")
                try:
                    arquivo_final_refazer = copia_dest
                    tipo_montagem = {'Brochura': 'brochura', 'Grampo': 'grampo',
                                     '1 na folha': '1up', '2 na folha': '2up'}[montagem]

                    if tratamento == "comprimir_miolo":
                        nome_final = os.path.splitext(copia_dest)[0] + '_MONTADO_REDUZIDO.pdf'
                        reduzido_temp = os.path.splitext(copia_dest)[0] + '_TEMP_RED.pdf'
                        self.comprimir_pdf(copia_dest, reduzido_temp)
                        self.montar_pdf(reduzido_temp, nome_final, tipo_montagem,
                                        quantidade=quantidade, lote=lote, nome_original=nome_base + '.pdf',
                                        sangria_mm=sangria_miolo, fila_lpr=fila_lpr)
                        if os.path.exists(reduzido_temp): os.remove(reduzido_temp)
                    elif tratamento == "curvas":
                        nome_final = os.path.splitext(copia_dest)[0] + '_MONTADO_CURVAS.pdf'
                        montado_temp = os.path.splitext(copia_dest)[0] + '_TEMP_MONT.pdf'
                        self.montar_pdf(copia_dest, montado_temp, tipo_montagem,
                                        quantidade=quantidade, lote=lote, nome_original=nome_base + '.pdf',
                                        sangria_mm=sangria_miolo, fila_lpr=fila_lpr)
                        self.converter_em_contornos(montado_temp, nome_final)
                        if os.path.exists(montado_temp): os.remove(montado_temp)
                    else:
                        nome_final = os.path.splitext(copia_dest)[0] + '_MONTADO.pdf'
                        self.montar_pdf(copia_dest, nome_final, tipo_montagem,
                                        quantidade=quantidade, lote=lote, nome_original=nome_base + '.pdf',
                                        sangria_mm=sangria_miolo, fila_lpr=fila_lpr)

                    if os.path.exists(copia_dest):
                        os.remove(copia_dest)
                    arquivo_final_refazer = nome_final
                    self.repositorio_refazer.registrar(
                        id=registro_id, montagem_status='MONTADO',
                        pdf_resultado=arquivo_final_refazer)
                    processados += 1
                    if destino_impressao and os.path.isfile(arquivo_final_refazer):
                        arquivos_para_envio.append((arquivo_final_refazer, destino_impressao, registro_id))
                except Exception as e:
                    self.repositorio_refazer.registrar(
                        id=registro_id, montagem_status='FALHOU', erro=str(e))
                    print(f"Erro ao processar miolo {nome_base}: {e}")

                progresso(idx, total_miolos, f"Miolos: {idx}/{total_miolos}")

        self._refazer_fila_concluida = True
        enviados, falhas = (0, [])
        if plano_destinos:
            enviados, falhas = self._enviar_resultados_refazer(arquivos_para_envio, progresso)
            if len(arquivos_para_envio) < len(plano_destinos):
                falhas.append(f'{len(plano_destinos)-len(arquivos_para_envio)} arquivo(s) sem PDF pronto para envio.')
            gprint_sincronizar_pendentes(self.app.log_db_path, root=self.app.root)
        # Registros novos e pendentes de execucoes anteriores sao sincronizados.
        sincronizados, erro_sincronizacao = self.repositorio_refazer.sincronizar()
        pendentes = self.repositorio_refazer.pendentes()
        if plano_destinos:
            resumo = (f'{processados} arquivo(s) preparados.\n'
                      f'{enviados}/{total_envios} envio(s) aceitos pelo LPR.\n')
            if falhas:
                resumo += f'{len(falhas)} falha(s) no envio/registro.\n' + '\n'.join(falhas[:5])
        else:
            resumo = f'{processados} arquivo(s) preparados.\n'
            resumo += ('Nenhuma cópia solicitada para envio.' if enviar_automatico
                       else 'Envio às impressoras desativado.')
        if pendentes:
            resumo += (f'\n\nATENÇÃO: {pendentes} registro(s) permanecem no computador.'
                       '\nVerifique a rede da produção e informe o Guilherme.')
        else:
            resumo += f'\n\nHistórico de retrabalho sincronizado ({sincronizados} registro(s)).'
        return resumo, bool(falhas or pendentes)

import os
import csv
import sqlite3
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

DPRINT_MODOS_MIOLO_HISTORICO = (
    'refazer_miolo', 'corta_empilha_rotacionado', 'Corta_empilha', 'grampo', 'dois_na_folha',
    'dois_na_folha_rotacionado', 'um_na_folha_atexco', 'um_na_folha',
)


DPRINT_MODOS_CAPA_HISTORICO = ('capa_marcacao', 'mesclagem', 'envio', 'refazer_capa')


def gprint_material_historico(pilha, arquivo, modo):
    """Identifica a operação registrada, com fallback para registros sem modo."""
    modo = str(modo or '').strip().lower()
    if modo in DPRINT_MODOS_CAPA_HISTORICO:
        return 'Capa'
    if modo in (item.lower() for item in DPRINT_MODOS_MIOLO_HISTORICO):
        return 'Miolo'
    origem = str(pilha or '').upper()
    if 'UICLAP_MIOLO_' in origem:
        return 'Miolo'
    if 'UICLAP_CAPA_' in origem:
        return 'Capa'
    arquivo = str(arquivo or '').upper()
    if '-MIOLO-' in arquivo or '- MIOLO -' in arquivo or 'MIOLO_' in arquivo:
        return 'Miolo'
    if '-CAPA-' in arquivo or 'CAPA_' in arquivo:
        return 'Capa'
    return 'Outro'


def gprint_resumir_lote(caminho):
    """Exibe a pasta do lote, sem perder o caminho completo no banco."""
    componentes = str(caminho or '').replace('\\', '/').split('/')
    for parte in componentes:
        if re.match(r'^\d{3,}[-_]', parte):
            return parte
    return componentes[-1] if componentes else ''


def gprint_resumir_pilha(nome):
    texto = str(nome or '')
    texto = re.sub(r'^UICLAP_(?:CAPA|MIOLO)_', '', texto, flags=re.I)
    texto = re.sub(r'_\d+ ITENS?_\d+ TOTAL$', '', texto, flags=re.I)
    return texto


def gprint_nome_equipamento(maquina):
    return str(maquina or '').split(' - ')[0]


def gprint_descricao_modo(modo):
    nomes = {
        'capa_marcacao': 'Marcação de capa',
        'mesclagem': 'Mesclagem de capas',
        'envio': 'Envio do PDF mesclado',
        'refazer_capa': 'Refazer capa',
        'refazer_miolo': 'Refazer miolo',
        'corta_empilha_rotacionado': 'Corta/empilha rotacionado',
        'Corta_empilha': 'Corta e empilha',
        'grampo': 'Grampo',
        'dois_na_folha': 'Dois na folha',
        'dois_na_folha_rotacionado': 'Dois na folha rotacionado',
        'um_na_folha_atexco': 'Uma na folha ATEXCO',
        'um_na_folha': 'Uma na folha',
    }
    return nomes.get(modo, str(modo or ''))


def gprint_situacao_historico(status, material, maquina, copia):
    """Texto didatico de exibicao; nao muda o status salvo no SQLite."""
    destino = gprint_nome_equipamento(maquina)
    rotulos = {
        'Montagem OK': 'Capa preparada' if material == 'Capa' else 'PDF de miolo preparado',
        'Mesclagem OK': 'Capas mescladas em PDF final',
        'Enviado': f'Enviado à {destino}',
        'Falha no envio': f'Falha no envio à {destino}',
        'Montagem Erro': 'Erro na montagem',
        'Não enviado (manual)': 'PDF salvo, sem envio LPR',
        'Salvo': 'PDF salvo localmente',
        'Falha ao salvar': 'Falha ao salvar PDF',
    }
    return rotulos.get(str(status or ''), str(status or ''))


def gprint_pilha_capa(texto):
    grupo = re.search(r'(?<![a-z0-9])pilha[ _-]+([a-z]+[0-9]*)(?![a-z0-9])',
                      (texto or '').rsplit(' | ', 1)[-1], re.IGNORECASE)
    return grupo[1].upper() if grupo else ''


def gprint_numero_lote(texto, numero):
    return bool(re.search(rf'(?<![0-9]){re.escape(numero)}(?![0-9])', texto or ''))


def gprint_pdfs_finais_capa(eventos):
    """Recebe eventos do mais recente para o mais antigo."""
    grupos = {}
    for registro in eventos:
        _, lote, pilha, pdf, maquina, _, fila, modo, _, status, *_ = registro
        chave = (lote, pilha, pdf, maquina, fila)
        grupo = grupos.setdefault(chave, {'ultimo': registro, 'mesclagem': None, 'aceito': None})
        if modo == 'mesclagem' and status == 'Mesclagem OK' and grupo['mesclagem'] is None:
            grupo['mesclagem'] = registro
        if modo == 'envio' and status == 'Enviado' and grupo['aceito'] is None:
            grupo['aceito'] = registro
    return list(grupos.values())


def gprint_resumo_historico_agrupado(grupos):
    """Resumo de operações obtido por SQL agrupado, sem LIMIT da tabela visual.

    grupos: (tipo, status, modo, total_eventos, soma_quantidade).
    - Capa preparada: soma quantidades, pois registros antigos eram por copia
      (qtd=1) e os novos sao por arquivo com a quantidade total.
    - Capa mesclada/enviada: soma quantidades dos eventos correspondentes.
    - Miolo: conta eventos, porque um envio LPR pode conter mais de um livro.
    """
    r = {
        'registros': 0,
        'capa_preparadas': 0,
        'capa_mescladas': 0, 'capa_pdfs_mesclados': 0,
        'capa_pdfs_enviados': 0, 'capa_capas_enviadas': 0,
        'capa_falhas_lpr': 0, 'capa_arquivos_ok': 0, 'capa_arquivos_erro': 0,
        'capa_erros_mesclagem': 0,
        'miolo_pdfs_montados': 0, 'miolo_envios_lpr': 0,
        'miolo_falhas_lpr': 0, 'miolo_pdfs_salvos': 0,
        'outros': 0,
    }
    for material, status, modo, eventos, quantidade in grupos:
        eventos = int(eventos or 0)
        quantidade = int(quantidade or 0)
        status, modo = str(status or ''), str(modo or '')
        r['registros'] += eventos
        if material == 'Capa':
            if status == 'Montagem OK':
                r['capa_preparadas'] += quantidade
                r['capa_arquivos_ok'] += eventos
            elif status == 'Montagem Erro':
                r['capa_arquivos_erro'] += eventos
            elif status == 'Mesclagem Erro':
                r['capa_erros_mesclagem'] += eventos
            elif status == 'Mesclagem OK':
                r['capa_mescladas'] += quantidade
                r['capa_pdfs_mesclados'] += eventos
            elif status == 'Enviado':
                r['capa_pdfs_enviados'] += eventos
                if modo in ('envio', 'refazer_capa'):
                    r['capa_capas_enviadas'] += quantidade
            elif status in DPRINT_FALHAS_ENVIO:
                r['capa_falhas_lpr'] += eventos
        elif material == 'Miolo':
            if status == 'Montagem OK':
                r['miolo_pdfs_montados'] += eventos
            elif status == 'Enviado':
                r['miolo_envios_lpr'] += eventos
            elif status in DPRINT_FALHAS_ENVIO:
                r['miolo_falhas_lpr'] += eventos
            elif status == 'Salvo':
                r['miolo_pdfs_salvos'] += eventos
        else:
            r['outros'] += eventos
    return r


def gprint_tipo_historico_sql():
    """Classificacao no SQL, compativel com a exibicao de eventos antigos."""
    modos_capa = ','.join(f"'{modo}'" for modo in DPRINT_MODOS_CAPA_HISTORICO)
    modos_miolo = ','.join(f"'{modo.lower()}'" for modo in DPRINT_MODOS_MIOLO_HISTORICO)
    return ("CASE "
            f"WHEN lower(trim(modo)) IN ({modos_capa}) THEN 'Capa' "
            f"WHEN lower(trim(modo)) IN ({modos_miolo}) THEN 'Miolo' "
            "WHEN instr(upper(coalesce(pilha,'')), 'UICLAP_MIOLO_') > 0 THEN 'Miolo' "
            "WHEN instr(upper(coalesce(pilha,'')), 'UICLAP_CAPA_') > 0 THEN 'Capa' "
            "WHEN instr(upper(coalesce(arquivo,'')), '-MIOLO-') > 0 "
            "OR instr(upper(coalesce(arquivo,'')), '- MIOLO -') > 0 "
            "OR instr(upper(coalesce(arquivo,'')), 'MIOLO_') > 0 THEN 'Miolo' "
            "WHEN instr(upper(coalesce(arquivo,'')), '-CAPA-') > 0 "
            "OR instr(upper(coalesce(arquivo,'')), 'CAPA_') > 0 THEN 'Capa' "
            "ELSE 'Outro' END")


DPRINT_FALHAS_ENVIO = ('Falha no envio', 'Timeout no envio', 'Falha no reenvio', 'Timeout no reenvio')


DPRINT_PERIODOS = ('Semana atual', 'Semana passada', 'Mês atual', 'Últimos 3 meses')


def gprint_intervalo_periodo(periodo, hoje):
    """Retorna início inclusivo e fim exclusivo."""
    if periodo in ('Semana atual', 'Semana passada'):
        inicio = hoje - timedelta(days=hoje.weekday())
        if periodo == 'Semana passada':
            inicio -= timedelta(days=7)
        return inicio, inicio + timedelta(days=7)
    inicio = hoje.replace(day=1)
    if periodo == 'Últimos 3 meses':
        for _ in range(2):
            inicio = (inicio - timedelta(days=1)).replace(day=1)
    elif periodo != 'Mês atual':
        raise ValueError(periodo)
    return inicio, hoje + timedelta(days=1)


def gprint_identificar_cliente(*referencias):
    """Reconhece o cliente em identificações de produção ou caminhos de origem."""
    aliases = (
        (r'bookwire', 'BOOKWIRE'), (r'tray', 'TRAY'), (r'fft[ _-]+editora', 'FFT EDITORA'),
        (r'olejnik', 'OLEJNIK'), (r'(?:o[ _-]+)?ateneum', 'ATENEUM'),
        (r'uiclap[ _-]+antigo|api_docuprint|uiclap(?![_ -]+(?:capa|miolo)(?![a-z0-9]))', 'UICLAP'),
    )
    for referencia in referencias:
        texto = gprint_chave_nome_login(str(referencia or ''))
        for padrao, cliente in aliases:
            if re.search(rf'(?<![a-z0-9])(?:{padrao})(?![a-z0-9])', texto):
                return cliente
        pastas = re.split(r'[/\\]+', str(referencia or ''))
        for indice, pasta in enumerate(pastas[:-1]):
            if pasta.strip(' _').casefold() == 'capas de pod agrupadas':
                return pastas[indice + 1].strip()
    return ''


@dataclass
class DPrintProducaoSemanal:
    capas_mescladas: int = 0
    envios_miolo: int = 0
    miolo_pb: int = 0
    miolo_colorido: int = 0
    maquina: str = '—'
    cliente: str = '—'

    @property
    def total(self):
        return self.capas_mescladas + self.envios_miolo


def gprint_cor_miolo(formato, pilha='', arquivo=''):
    for origem in (formato, pilha, arquivo):
        texto = str(origem or '').upper()
        pb = re.search(r'(?<![A-Z0-9])(?:P[ _/&-]*B|PRETO[ _-]+E[ _-]+BRANCO|1\s*[X×/]\s*[01]|MONO)(?![A-Z0-9])', texto)
        cor = re.search(r'(?<![A-Z0-9])(?:CL|CORES?|COLOR(?:IDO)?|CMYK|4\s*[X×/]\s*[014])(?![A-Z0-9])', texto)
        if pb and cor:
            return 'Sem classificação'
        if pb or cor:
            return 'PB' if pb else 'Colorido'
    return 'Sem classificação'


def gprint_comparar_producao(caminho, logins, inicio, fim, *, categoria='Todos',
                            filtro_maquina='Todas', opcoes_maquinas=None, incluir_anteriores=False,
                            destaques=None):
    """Conta unidades nos PDFs finais de capa e envios aceitos de miolo."""
    gprint_checar_banco_central(caminho)
    totais = {login: DPrintProducaoSemanal() for login in logins}
    tipo = gprint_tipo_historico_sql()
    maquinas, clientes = {}, {}
    with closing(sqlite3.connect(DPrintBancosAdministrativos._uri_banco(Path(caminho)),
                                 uri=True, timeout=10)) as conexao:
        colunas = {c[1] for c in conexao.execute('PRAGMA table_info(logs)')}
        cliente_sql = 'cliente' if 'cliente' in colunas else "''"
        aceite_sql = ' OR envio_ok = 1' if 'envio_ok' in colunas else ''
        grupos = conexao.execute(f"""
            WITH producao AS (
                SELECT lower(trim(usuario)) AS login, maquina, {tipo} AS material,
                       lote, pilha, arquivo, formato, quantidade, {cliente_sql} AS cliente,
                       (lower(trim(modo)) = 'mesclagem' AND status = 'Mesclagem OK') AS mescla,
                       (lower(trim(status)) = 'enviado'{aceite_sql}) AS aceito
                FROM logs
                WHERE data_hora >= ? AND data_hora < ?
            )
            SELECT login, maquina, material, lote, pilha, arquivo, formato, mescla,
                   CASE WHEN mescla THEN '' ELSE cliente END, COUNT(*),
                   MAX(CASE WHEN quantidade > 0 THEN quantidade ELSE 0 END)
            FROM producao
            WHERE (material = 'Capa' AND mescla) OR (material IN ('Capa', 'Miolo') AND aceito)
            GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9
        """, (inicio.isoformat(), fim.isoformat()))
        for login, maquina, material, lote, pilha, arquivo, formato, mescla, registrado, eventos, unidades in grupos:
            rotulo = gprint_nome_equipamento(maquina).strip()
            if opcoes_maquinas is not None and rotulo:
                opcoes_maquinas.add(rotulo)
            if filtro_maquina != 'Todas' and filtro_maquina.casefold() != rotulo.casefold():
                continue
            if categoria not in ('Todos', material):
                continue
            login = login or '(sem usuário no registro)'
            if login not in totais:
                if not incluir_anteriores:
                    continue
                totais[login] = DPrintProducaoSemanal()
            producao = totais[login]
            if mescla and material == 'Capa':
                producao.capas_mescladas += unidades
                continue
            if material == 'Miolo':
                producao.envios_miolo += eventos
                cor = gprint_cor_miolo(formato, pilha, arquivo)
                if cor == 'PB':
                    producao.miolo_pb += eventos
                elif cor == 'Colorido':
                    producao.miolo_colorido += eventos
            cliente = (gprint_identificar_cliente(registrado) or str(registrado or '').strip()
                       or gprint_identificar_cliente(arquivo, lote, pilha))
            for nome, por_usuario in ((rotulo, maquinas), (cliente, clientes)):
                if nome:
                    contagem = por_usuario.setdefault(login, {})
                    chave = nome.casefold()
                    primeiro, total = contagem.get(chave, (nome, 0))
                    contagem[chave] = (primeiro, total + eventos)

    def mais_frequente(contagem):
        return min(contagem.values(), key=lambda item: (-item[1], item[0].casefold()), default=('—', 0))[0]

    for atributo, contagens in (('maquina', maquinas), ('cliente', clientes)):
        geral = {}
        for login, producao in totais.items():
            contagem = contagens.get(login, {})
            setattr(producao, atributo, mais_frequente(contagem))
            if destaques is not None:
                for chave, (nome, quantidade) in contagem.items():
                    nome_geral, anterior = geral.get(chave, (nome, 0))
                    geral[chave] = (nome_geral, anterior + quantidade)
        if destaques is not None:
            destaques[atributo] = mais_frequente(geral)
    return totais


def gprint_ranking_producao(dados, metrica='capas_mescladas'):
    ordenados = sorted(dados, key=lambda login: (-getattr(dados[login], metrica), login))
    ranking = []
    posicao, anterior = 0, None
    for indice, login in enumerate(ordenados, 1):
        total = getattr(dados[login], metrica)
        if total != anterior:
            posicao, anterior = indice, total
        ranking.append((login, posicao if total else None))
    return ranking


def gprint_metricas_diarias(caminho, inicio, fim):
    gprint_checar_banco_central(caminho)
    with closing(sqlite3.connect(DPrintBancosAdministrativos._uri_banco(Path(caminho)),
                                 uri=True, timeout=10)) as banco:
        colunas = {r[1] for r in banco.execute('PRAGMA table_info(logs)')}
        cliente = 'cliente' if 'cliente' in colunas else "''"
        aceite = ' OR envio_ok = 1' if 'envio_ok' in colunas else ''
        consulta = f"""
            WITH base AS (
                SELECT substr(data_hora,1,10) AS dia, lower(trim(usuario)) AS login,
                       {gprint_tipo_historico_sql()} AS material, maquina, lote, pilha,
                       arquivo, formato, {cliente} AS cliente, quantidade, modo, status
                       {', envio_ok' if aceite else ''}
                FROM logs WHERE data_hora >= ? AND data_hora < ?
            )
            SELECT MIN(dia), login, material, MAX(cliente), arquivo, lote, pilha,
                   MAX(CASE WHEN quantidade > 0 THEN quantidade ELSE 0 END)
            FROM base WHERE material='Capa' AND lower(trim(modo))='mesclagem'
                AND status='Mesclagem OK'
            GROUP BY login, material, maquina, lote, pilha, arquivo, formato
            UNION ALL
            SELECT dia, login, material, cliente, arquivo, lote, pilha, COUNT(*)
            FROM base WHERE material='Miolo' AND (lower(trim(status))='enviado'{aceite})
            GROUP BY dia, login, material, cliente, arquivo, lote, pilha
        """
        dados = {}
        for dia, login, material, nome, arquivo, lote, pilha, qtd in banco.execute(
                consulta, (inicio.isoformat(), fim.isoformat())):
            cliente_final = (gprint_identificar_cliente(nome) or str(nome or '').strip()
                             or gprint_identificar_cliente(arquivo, lote, pilha) or 'Não identificado')
            chave = (date.fromisoformat(dia), login or '(sem usuário)', cliente_final.upper(), material)
            dados[chave] = dados.get(chave, 0) + qtd
        return dados


class DPrintMetricasTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=16)
        self.caminho = app.log_db_path
        self.estilo = app.style
        self.dados = {}
        self.pronto = False
        self.resposta = queue.Queue()
        filtros = ttk.Frame(self)
        filtros.pack(side='left', anchor='n', padx=(0, 18))
        painel = ttk.Frame(self)
        painel.pack(side='left', fill='both', expand=True)
        def seletor(rotulo, valores, padrao, largura):
            bloco = ttk.Frame(filtros)
            bloco.pack(fill='x', pady=(0, 10))
            ttk.Label(bloco, text=rotulo).pack(anchor='w')
            linha = ttk.Frame(bloco)
            linha.pack(fill='x')
            combo = ttk.Combobox(linha, values=valores, state='readonly', width=largura)
            combo.set(padrao)
            def mover(passo):
                destino = max(0, min(len(combo['values']) - 1, combo.current() + passo))
                combo.current(destino)
                self.desenhar()

            ttk.Button(linha, text='‹', width=2, command=lambda: mover(-1)).pack(side='left')
            ttk.Button(linha, text='›', width=2, command=lambda: mover(1)).pack(side='right')
            combo.pack(side='left', fill='x', expand=True, padx=4)
            combo.bind('<<ComboboxSelected>>', self.desenhar)
            return combo
        self.usuario = seletor('Usuário', ('Todos',), 'Todos', 16)
        self.cliente = seletor('Cliente', ('Todos',), 'Todos', 16)
        self.tipo = seletor('Produção', ('Todos', 'Capa', 'Miolo'), 'Todos', 12)
        ttk.Label(filtros, text='Período').pack(anchor='w')
        nav = ttk.Frame(filtros)
        nav.pack(fill='x')
        self.retroceder = ttk.Button(nav, text='‹', width=2, command=lambda: self._mover_periodo(1))
        self.retroceder.pack(side='left')
        self.periodo = ttk.Combobox(nav, state='readonly', width=22, values=(
            'Semana atual', 'Semana passada', 'Semana retrasada', 'Mês atual',
            'Mês passado', 'Últimos 3 meses', 'Últimos 6 meses', 'Último ano', 'Personalizado'))
        self.periodo.current(0)
        self.periodo.pack(side='left', fill='x', expand=True, padx=4)
        self.avancar = ttk.Button(nav, text='›', width=2, command=lambda: self._mover_periodo(-1))
        self.avancar.pack(side='right')
        self.periodo.bind('<<ComboboxSelected>>', self._selecionar_periodo)
        self.personalizado = ttk.Button(filtros, text='Personalizado', command=self._editar_periodo)
        self.personalizado.pack(fill='x', pady=(8, 4))
        self.atualizar = ttk.Button(filtros, text='Atualizar', command=self.carregar)
        self.atualizar.pack(fill='x')
        self.periodo_aplicado = self.periodo.get()
        self.datas_personalizadas = None
        self.grafico = tk.Canvas(painel, highlightthickness=0, height=230)
        self.grafico.pack(fill='both', expand=True, pady=(12, 0))
        barra = ttk.Scrollbar(painel, orient='horizontal', command=self.grafico.xview)
        barra.pack(fill='x')
        self.grafico.configure(xscrollcommand=barra.set)
        self.grafico.bind('<Configure>', self.desenhar)
        self.grafico.bind('<<ThemeChanged>>', self.desenhar)
        modos = ttk.Frame(painel)
        modos.pack(pady=(8, 0))
        self.agrupamento = tk.StringVar(value='data')
        for rotulo, valor in (('Dia', 'data'), ('Semana', 'semana'), ('Mês', 'mes')):
            ttk.Radiobutton(modos, text=rotulo, value=valor, variable=self.agrupamento,
                            command=self._alternar_agrupamento).pack(side='left', padx=6)
        ttk.Label(filtros, text='TOTAL DO PERÍODO').pack(pady=(12, 0))
        self.resumo = ttk.Label(filtros, font=('Segoe UI', 29, 'bold'))
        self.resumo.pack()
        self.detalhe = ttk.Label(filtros)
        self.detalhe.pack()
        self.legenda = ttk.Frame(filtros)
        self.legenda.pack(pady=(8, 0))
        self.series = [('Capa', '#e76517'), ('Miolo', '#2989cb')]
        self.rotulos = []
        for nome, cor in self.series:
            ttk.Label(self.legenda, text='■', foreground=cor).pack(side='left')
            rotulo = ttk.Label(self.legenda, text=nome)
            rotulo.pack(side='left', padx=(3, 12))
            self.rotulos.append(rotulo)
        self.medias = ttk.Label(filtros, justify='center')
        self.medias.pack(pady=(8, 0))
        self.bind('<Map>', self._abrir)

    def _abrir(self, evento):
        if evento.widget is self and not self.pronto:
            self.carregar()

    def _mover_periodo(self, passo):
        indice = self.periodo.current()
        ultimo = len(self.periodo['values']) - 2
        if indice == 0 and passo == -1:
            self._editar_periodo()
            return
        # Ao sair de um período personalizado, retome a navegação pela semana atual.
        destino = 0 if indice > ultimo else min(ultimo, indice + passo)
        if destino != indice:
            self.periodo.current(destino)
            self.carregar()

    def _selecionar_periodo(self, evento):
        if self.periodo.get() == 'Personalizado':
            self.periodo.set(self.periodo_aplicado)
            self._editar_periodo()
        else:
            self.carregar()

    def _editar_periodo(self):
        janela = tk.Toplevel(self)
        janela.withdraw()
        janela.title('Período personalizado')
        janela.transient(self.winfo_toplevel())
        painel = ttk.Frame(janela, padding=16)
        painel.pack(fill='both', expand=True)
        campos = []
        datas = self.datas_personalizadas or (self.inicio, self.fim - timedelta(days=1))
        for titulo, dia in zip(('De (dd/mm/aaaa)', 'Até (dd/mm/aaaa)'), datas):
            ttk.Label(painel, text=titulo).pack(anchor='w')
            campo = ttk.Entry(painel)
            campo.insert(0, dia.strftime('%d/%m/%Y'))
            campo.pack(fill='x', pady=(0, 8))
            campos.append(campo)

        def aplicar():
            try:
                inicio, fim = (datetime.strptime(campo.get().strip(), '%d/%m/%Y').date() for campo in campos)
                if inicio > fim or fim > date.today():
                    raise ValueError
            except ValueError:
                messagebox.showwarning('Período personalizado',
                    'Informe datas válidas, em ordem e até hoje.', parent=janela)
                return
            self.datas_personalizadas = inicio, fim
            self.periodo.set('Personalizado')
            janela.destroy()
            self.carregar()
        ttk.Button(painel, text='Aplicar', command=aplicar).pack(anchor='e')
        janela.bind('<Return>', lambda evento: aplicar())
        janela.bind('<Escape>', lambda evento: janela.destroy())
        janela.update_idletasks()
        largura, altura = janela.winfo_reqwidth(), janela.winfo_reqheight()
        x = max(0, (janela.winfo_screenwidth() - largura) // 2)
        y = max(0, (janela.winfo_screenheight() - altura) // 2)
        janela.geometry(f'+{x}+{y}')
        janela.deiconify()
        janela.grab_set()
        campos[0].focus_set()

    def carregar(self):
        if self.atualizar.instate(['disabled']):
            return
        self.atualizar.configure(state='disabled')
        self.pronto = False
        self.grafico.delete('all')
        self.resumo.configure(text='Carregando métricas…')
        self.detalhe.configure(text='')
        self.medias.configure(text='')
        self.hoje = date.today()
        self.periodo.configure(state='disabled')
        self.personalizado.configure(state='disabled')
        self.retroceder.configure(state='disabled')
        self.avancar.configure(state='disabled')
        periodo = self.periodo_aplicado = self.periodo.get()
        segunda = self.hoje - timedelta(days=self.hoje.weekday())
        self.fim = self.hoje + timedelta(days=1)
        if periodo == 'Personalizado':
            self.inicio, ultimo = self.datas_personalizadas
            self.fim = ultimo + timedelta(days=1)
        elif periodo.startswith('Semana'):
            semanas = ('Semana atual', 'Semana passada', 'Semana retrasada').index(periodo)
            self.inicio = segunda - timedelta(weeks=semanas)
            self.fim = self.inicio + timedelta(days=7)
        else:
            meses = {'Mês atual': 0, 'Mês passado': 1, 'Últimos 3 meses': 2,
                     'Últimos 6 meses': 5, 'Último ano': 11}[periodo]
            mes_atual = self.hoje.replace(day=1)
            self.inicio = mes_atual
            for _ in range(meses):
                self.inicio = (self.inicio - timedelta(days=1)).replace(day=1)
            if periodo == 'Mês passado':
                self.fim = mes_atual
        inicio, fim = self.inicio, min(self.fim, self.hoje + timedelta(days=1))
        self.grafico.xview_moveto(0)

        def consultar():
            try:
                dados = gprint_metricas_diarias(self.caminho, inicio, fim)
            except Exception as erro:
                logging.exception('Falha na consulta de métricas')
                dados = erro
            self.resposta.put(dados)
        threading.Thread(target=consultar, daemon=True).start()
        self.after(100, self._receber)

    def _receber(self):
        try:
            dados = self.resposta.get_nowait()
        except queue.Empty:
            self.after(100, self._receber)
            return
        self.atualizar.configure(state='normal')
        self.periodo.configure(state='readonly')
        self.personalizado.configure(state='normal')
        self.retroceder.configure(state='disabled' if self.periodo.get() == 'Último ano' else 'normal')
        self.avancar.configure(state='normal')
        if isinstance(dados, Exception):
            self.resumo.configure(text='Falha ao carregar métricas')
            self.detalhe.configure(text=str(dados))
            return
        self.dados = dados
        for combo, indice in ((self.usuario, 1), (self.cliente, 2)):
            valores = ['Todos', *sorted({k[indice] for k in dados}, key=str.casefold)]
            combo.configure(values=valores)
            if combo.get() not in valores:
                combo.current(0)
        self.pronto = True
        self.desenhar()

    def _alternar_agrupamento(self):
        self.grafico.xview_moveto(0)
        self.desenhar()

    def desenhar(self, evento=None):
        if not self.pronto:
            return
        inicio, fim = self.inicio, self.fim
        modo = self.agrupamento.get()
        dias = [inicio + timedelta(days=i) for i in range((fim-inicio).days)]
        nomes = ('Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom')
        if modo == 'semana':
            rotulos = list(nomes)
            por_dia = {dia: dia.weekday() for dia in dias}
        elif modo == 'mes':
            meses = list(dict.fromkeys(dia.replace(day=1) for dia in dias))
            rotulos = [mes.strftime('%m/%Y') for mes in meses]
            indices = {mes: indice for indice, mes in enumerate(meses)}
            por_dia = {dia: indices[dia.replace(day=1)] for dia in dias}
        else:
            rotulos = [f'{nomes[dia.weekday()]}\n{dia:%d/%m}' for dia in dias]
            por_dia = {dia: indice for indice, dia in enumerate(dias)}
        valores = [[0, 0] for _ in rotulos]
        usuario, cliente, tipo = self.usuario.get(), self.cliente.get(), self.tipo.get()
        domingos_trabalhados = set()
        for (dia, operador, origem, material), qtd in self.dados.items():
            if (inicio <= dia < fim and usuario in ('Todos', operador)
                    and cliente in ('Todos', origem) and tipo in ('Todos', material)):
                if dia.weekday() == 6 and qtd > 0:
                    domingos_trabalhados.add(dia)
                valores[por_dia[dia]][int(material == 'Miolo')] += qtd
        def numero(n):
            return f'{n:,}'.replace(',', '.')
        self.resumo.configure(text=numero(sum(map(sum, valores))))
        self.detalhe.configure(text=f'{inicio:%d/%m/%Y} a {fim-timedelta(days=1):%d/%m/%Y}')
        for k, (nome, _) in enumerate(self.series):
            self.rotulos[k].configure(text=f'{nome}  {numero(sum(v[k] for v in valores))}')
        dias_decorridos = (min(fim, self.hoje + timedelta(days=1)) - inicio).days
        dias_media = sum(
            (inicio + timedelta(days=offset)).weekday() != 6
            for offset in range(dias_decorridos)
        ) + len(domingos_trabalhados)
        linhas = []
        for indice, (nome, _) in enumerate(self.series):
            if tipo in ('Todos', nome):
                total = sum(v[indice] for v in valores)
                media = f'{total / dias_media:,.1f}'.translate(str.maketrans(',.', '.,')) if dias_media else '—'
                linhas.append(f'Média diária · {nome}  {media}')
        self.medias.configure(text='\n'.join(linhas))
        c = self.grafico
        cores = self.estilo.colors
        c.configure(background=cores.bg)
        c.delete('all')
        largura, altura = c.winfo_width(), c.winfo_height()
        if largura < 100 or altura < 100:
            return
        base, topo = altura-48, 27
        direita = max(largura-56, 8 + len(valores)*54)
        c.configure(scrollregion=(0, 0, direita+56, altura))
        passo = (direita-8)/len(valores)
        escala = max(4, max(map(max, valores)))
        for n in range(5):
            y = base-(base-topo)*n/4
            c.create_line(8, y, direita, y, fill=cores.secondary, dash=(2, 5))
            c.create_text(direita+4, y, anchor='w', text=numero(round(escala*n/4)), fill=cores.fg)
        for i, (rotulo, partes) in enumerate(zip(rotulos, valores)):
            x = 8 + (i+.5)*passo
            raio = min(29, passo*.3)
            for indice, (qtd, (_, cor)) in enumerate(zip(partes, self.series)):
                esquerda = x + (indice-1)*raio
                acima = base - (base-topo)*qtd/escala
                if qtd:
                    c.create_rectangle(esquerda, acima, esquerda+raio, base, fill=cor, outline='')
                if (modo != 'data' or dias[i] <= self.hoje) and (qtd or tipo in ('Todos', self.series[indice][0])):
                    c.create_text(esquerda+raio/2, acima-9, text=numero(qtd),
                                  fill=cor, font=('Segoe UI', 8))
            c.create_text(x, base+21, text=rotulo, fill=cores.fg)


class DPrintPerfilTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=(8, 6))
        self.app = app
        self._resposta = queue.SimpleQueue()
        self._consultando = False
        self._ranking_carregado = None
        self._maquinas_registradas = set()

        abas = ttk.Notebook(self)
        abas.pack(fill='both', expand=True)
        visao = ttk.Frame(abas, padding=12)
        abas.add(visao, text='Visão geral')
        self.preferencias = DPrintPreferenciasTab(abas, app)
        abas.add(self.preferencias, text='Preferências pessoais')
        visao.columnconfigure(0, weight=1)
        visao.rowconfigure(3, weight=1)

        sessao = ttk.Frame(visao, padding=(16, 10), bootstyle='secondary')
        sessao.grid(row=0, column=0, sticky='ew')
        sessao.columnconfigure(0, weight=1)
        self.nome_texto = tk.StringVar()
        self.identidade_texto = tk.StringVar()
        self.sessao_texto = tk.StringVar()
        ttk.Label(sessao, textvariable=self.nome_texto, font=('Segoe UI', 18, 'bold'),
                  wraplength=400, bootstyle='inverse-secondary').grid(row=0, column=0, sticky='w')
        ttk.Label(sessao, textvariable=self.identidade_texto, bootstyle='inverse-secondary').grid(
            row=1, column=0, sticky='w')
        ttk.Label(sessao, textvariable=self.sessao_texto, justify='right',
                  bootstyle='inverse-secondary').grid(row=0, column=1, rowspan=2, sticky='e')
        acoes = ttk.Frame(sessao, bootstyle='secondary')
        acoes.grid(row=2, column=1, sticky='e', pady=(4, 0))
        ttk.Button(acoes, text='Sair', command=app.confirmar_saida,
                   bootstyle='danger-outline').pack(side='right', padx=(6, 0))
        ttk.Button(acoes, text='Alterar senha', command=app.alterar_minha_senha).pack(side='right')
        ttk.Button(acoes, text='Alterar nome', command=app.alterar_meu_nome).pack(side='right', padx=6)
        self.atualizar_conta_propria()

        controle = ttk.Frame(visao)
        controle.grid(row=1, column=0, sticky='ew', pady=(12, 8))
        self.filtro_periodo = ttk.Combobox(controle, state='readonly', width=16, values=DPRINT_PERIODOS)
        self.filtro_periodo.current(0)
        self.filtro_periodo.pack(side='left', padx=(0, 8))
        self.filtro_periodo.bind('<<ComboboxSelected>>', self.consultar)
        self.periodo = tk.StringVar()
        ttk.Label(controle, textvariable=self.periodo, font=('Segoe UI', 12, 'bold')).pack(side='left')
        self.carregar_btn = ttk.Button(controle, text='Carregar', command=self.consultar, bootstyle='primary')
        self.carregar_btn.pack(side='right')
        self.maquina_filtro = ttk.Combobox(controle, state='readonly', width=16, values=('Todas',),
                                           postcommand=self._atualizar_maquinas)
        self.maquina_filtro.set('Todas')
        self.maquina_filtro.pack(side='right', padx=(4, 10))
        ttk.Label(controle, text='Máquina').pack(side='right')
        self.categoria_filtro = ttk.Combobox(controle, state='readonly', width=18,
            values=('Todos', 'Capa', 'Miolo'))
        self.categoria_filtro.set('Todos')
        self.categoria_filtro.pack(side='right', padx=(4, 10))
        ttk.Label(controle, text='Produção').pack(side='right')
        self.maquina_filtro.bind('<<ComboboxSelected>>', self.consultar)
        self.categoria_filtro.bind('<<ComboboxSelected>>', self.consultar)
        self._mostrar_periodo(*gprint_intervalo_periodo(self.filtro_periodo.get(), date.today()))

        cartoes = ttk.Frame(visao)
        cartoes.grid(row=2, column=0, sticky='ew', pady=(0, 10))
        self.indicadores = []
        for indice, (titulo, estilo) in enumerate((
            ('Capas', 'primary'), ('Miolos', 'info'),
            ('Máquina mais usada', 'primary'), ('Cliente mais enviado', 'info'),
        )):
            cartoes.columnconfigure(indice, weight=1, uniform='indicadores')
            cartao = ttk.LabelFrame(cartoes, text=titulo, padding=(12, 8), bootstyle=estilo)
            cartao.grid(row=0, column=indice, sticky='nsew', padx=(0, 8) if indice < 3 else 0)
            valor = tk.StringVar(value='—')
            rotulo = ttk.Label(cartao, textvariable=valor, font=('Segoe UI', 21 if indice < 2 else 15, 'bold'))
            rotulo.pack(fill='x')
            if indice >= 2:
                rotulo.bind('<Configure>', lambda e: e.widget.configure(wraplength=e.width))
            self.indicadores.append(valor)

        painel = ttk.LabelFrame(visao, text='Ranking do período', padding=8)
        painel.grid(row=3, column=0, sticky='nsew')
        painel.columnconfigure(0, weight=1)
        painel.rowconfigure(0, weight=1)
        colunas = (
            ('posicao', 'Posição', 54), ('usuario', 'Operador', 142),
            ('total', 'Total', 68), ('capas_mescladas', 'Capas', 66), ('envios_miolo', 'Miolos', 66),
            ('maquina', 'Máquina mais usada', 136), ('cliente', 'Cliente mais enviado', 135),
        )
        self.tabela = ttk.Treeview(painel, columns=[c[0] for c in colunas], show='headings', height=8)
        for coluna, titulo, largura in colunas:
            alinhamento = 'w' if coluna in ('usuario', 'maquina', 'cliente') else 'center'
            self.tabela.heading(coluna, text=titulo, anchor=alinhamento)
            self.tabela.column(coluna, width=largura, minwidth=largura, stretch=coluna == 'usuario',
                               anchor=alinhamento)
        self.tabela.tag_configure('proprio', font=('Segoe UI', 9, 'bold'))
        self.tabela.grid(row=0, column=0, sticky='nsew')
        barra = ttk.Scrollbar(painel, command=self.tabela.yview)
        barra.grid(row=0, column=1, sticky='ns')
        self.tabela.configure(yscrollcommand=barra.set)

        self.estado = tk.StringVar(value='Clique em Carregar para consultar o período.')
        aviso = ttk.Label(visao, textvariable=self.estado, justify='left')
        aviso.grid(row=4, column=0, sticky='ew', pady=(8, 0))
        aviso.bind('<Configure>', lambda evento: aviso.configure(wraplength=evento.width))

    def atualizar_conta_propria(self):
        conta = self.app.conta
        self.nome_texto.set(conta.nome or conta.login)
        identidade = f'@{conta.login}  ·  ' if conta.nome else ''
        self.identidade_texto.set(identidade + DPRINT_PERFIS[conta.perfil])
        self.atualizar_sessao()

    def atualizar_sessao(self):
        inicio = self.app.inicio_sessao.strftime('%d/%m às %H:%M')
        limite = self.app.limite_sessao
        saida = limite.strftime('%d/%m às %H:%M') if limite else 'Sem horário definido'
        self.sessao_texto.set(f'Sessão iniciada em {inicio}\nSaída programada · {saida}')

    def _mostrar_periodo(self, inicio, fim):
        self.periodo.set(f'{inicio:%d/%m} a {fim - timedelta(days=1):%d/%m}')

    def consultar(self, _event=None):
        if self._consultando or not self.app.permitir_trabalho():
            return
        self._consultando = True
        self._ranking_carregado = None
        self.carregar_btn.configure(state='disabled')
        self.maquina_filtro.configure(state='disabled')
        self.categoria_filtro.configure(state='disabled')
        self.filtro_periodo.configure(state='disabled')
        self.estado.set('Carregando os números do período…')
        self.tabela.delete(*self.tabela.get_children())
        for indicador in self.indicadores:
            indicador.set('—')
        conta = self.app.conta
        caminho = self.app.log_db_path
        categoria = self.categoria_filtro.get()
        maquina = self.maquina_filtro.get()
        inicio, fim = gprint_intervalo_periodo(self.filtro_periodo.get(), date.today())
        self._mostrar_periodo(inicio, fim)

        def consultar_em_background():
            try:
                perfis = {perfil.login: perfil for perfil in self.app.acessos.listar_perfis(conta)}
                perfis[conta.login] = conta
                opcoes, destaques = set(), {}
                dados = gprint_comparar_producao(caminho, perfis, inicio, fim,
                    categoria=categoria, filtro_maquina=maquina, opcoes_maquinas=opcoes,
                    incluir_anteriores=True, destaques=destaques)
            except (DPrintBancoIndisponivel, OSError, sqlite3.Error, ValueError):
                logging.exception('Não foi possível consultar a produção do período.')
                self._resposta.put(None)
                return
            self._resposta.put((perfis, dados, opcoes, categoria, maquina, destaques))

        threading.Thread(target=consultar_em_background, daemon=True).start()
        self.after(100, self._mostrar_resultado)

    def _mostrar_resultado(self):
        try:
            resultado = self._resposta.get_nowait()
        except queue.Empty:
            self.after(100, self._mostrar_resultado)
            return
        self._consultando = False
        self.carregar_btn.configure(state='normal')
        self.maquina_filtro.configure(state='readonly')
        self.categoria_filtro.configure(state='readonly')
        self.filtro_periodo.configure(state='readonly')
        if resultado is None:
            self.estado.set('Consulta indisponível. Verifique a rede e clique em Carregar novamente.')
            return
        perfis, dados, opcoes, categoria, maquina, destaques = resultado
        self._maquinas_registradas = opcoes
        self._atualizar_maquinas()
        self._ranking_carregado = (perfis, dados, categoria)
        for indicador, valor in zip(self.indicadores, (
            f'{sum(d.capas_mescladas for d in dados.values()):,}'.replace(',', '.'),
            f'{sum(d.envios_miolo for d in dados.values()):,}'.replace(',', '.'),
            destaques['maquina'], destaques['cliente'],
        )):
            indicador.set(valor)

        metricas = {'Todos': 'total', 'Capa': 'capas_mescladas', 'Miolo': 'envios_miolo'}
        self._mostrar_ranking(metricas[categoria])

        pb = sum(d.miolo_pb for d in dados.values())
        cor = sum(d.miolo_colorido for d in dados.values())
        sem_tipo = sum(d.envios_miolo for d in dados.values()) - pb - cor
        separacao = f'  ·  Miolo: {pb} PB / {cor} coloridos' if categoria != 'Capa' else ''
        if sem_tipo:
            separacao += f' / {sem_tipo} sem classificação'
        historico = [d for login, d in dados.items() if login not in perfis]
        capas_antigas = sum(d.capas_mescladas for d in historico)
        miolos_antigos = sum(d.envios_miolo for d in historico)
        sem_perfil = (f'  ·  Histórico sem perfil: {capas_antigas} capas / {miolos_antigos} miolos'
                      if capas_antigas or miolos_antigos else '')
        self.estado.set(f'{categoria} / {maquina}{separacao}{sem_perfil}  ·  Atualizado às {datetime.now():%H:%M}')

    def _atualizar_maquinas(self):
        nomes = {gprint_nome_equipamento(gprint_nome_maquina(item)).strip()
                 for item in self.app.equipamentos_cache}
        disponiveis = {nome.casefold(): nome for nome in sorted(nomes | self._maquinas_registradas) if nome}
        self.maquina_filtro.configure(values=('Todas', *(disponiveis[chave] for chave in sorted(disponiveis))))
        selecionada = self.maquina_filtro.get()
        self.maquina_filtro.set(disponiveis.get(selecionada.casefold(), 'Todas'))

    def _mostrar_ranking(self, metrica):
        if self._ranking_carregado is None:
            return
        perfis, dados, categoria = self._ranking_carregado
        colunas = self.tabela.cget('columns')
        self.tabela.configure(displaycolumns=tuple(c for c in colunas if c != 'total' or categoria == 'Todos'))
        self.tabela.delete(*self.tabela.get_children())
        for chave, texto, material in (
            ('total', 'Total', 'Todos'),
            ('capas_mescladas', 'Capas', 'Capa'),
            ('envios_miolo', 'Miolos', 'Miolo'),
        ):
            ativa = categoria in ('Todos', material)
            self.tabela.heading(chave, text=texto + (' ↓' if chave == metrica else ''),
                                command=(lambda chave=chave: self._mostrar_ranking(chave)) if ativa else '')

        meu_login = self.app.conta.login
        ranking = gprint_ranking_producao({login: dados[login] for login in perfis}, metrica)
        anteriores = gprint_ranking_producao({login: d for login, d in dados.items() if login not in perfis}, metrica)
        producao_atual = [(login, posicao) for login, posicao in ranking if dados[login].total]
        sem_producao = [(login, None) for login, _ in ranking if not dados[login].total]
        for login, posicao in (*producao_atual, *((login, None) for login, _ in anteriores), *sem_producao):
            perfil = self.app.conta if login == meu_login else perfis.get(login)
            nome = (perfil.nome or login) if perfil else f'{login} (histórico)'
            if login == meu_login:
                nome += ' (você)'
            producao = dados[login]
            self.tabela.insert('', 'end', tags=('proprio',) if login == meu_login else (), values=(
                f'{posicao}º' if posicao else '—', nome,
                f'{producao.total:,}'.replace(',', '.'),
                f'{producao.capas_mescladas:,}'.replace(',', '.'),
                f'{producao.envios_miolo:,}'.replace(',', '.'),
                producao.maquina, producao.cliente,
            ))


class HistoricoTab(ttk.Frame):
    """Busca explicitamente acionada pelo operador; nao consulta DB na abertura."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.dados = []
        self.dados_brutos = {}
        self.ordem_atual = None
        self._busca_em_andamento = False
        self._usuarios_carregados = False
        self._usuarios_historico = ()
        self._opcoes_usuarios = {}
        self._resultado_busca = queue.Queue()
        self.setup_ui()
        # Sem self.after(..., buscar): nao acessar rede apenas por abrir a aba.

    def setup_ui(self):
        main_frame = ttk.Frame(self, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)

        filtros = ttk.LabelFrame(main_frame, text="Filtros", padding=(12, 6, 12, 10))
        filtros.pack(fill=tk.X, pady=(0, 8))
        filtros.columnconfigure((0, 1, 2, 3), weight=1, uniform="filtros")

        def campo(rotulo, widget, linha, coluna):
            margem = (0, 10) if coluna < 3 else 0
            ttk.Label(filtros, text=rotulo).grid(row=2*linha, column=coluna, sticky="w",
                                                padx=margem, pady=(4, 2))
            widget.grid(row=2*linha+1, column=coluna, sticky="ew", padx=margem)
            return widget

        def seletor(rotulo, valores, linha, coluna):
            combo = campo(rotulo, ttk.Combobox(filtros, values=valores, width=12, state="readonly"),
                          linha, coluna)
            combo.current(0)
            return combo

        self.data_inicio = campo("De", ttk.Entry(filtros, width=10), 0, 0)
        self.data_fim = campo("Até", ttk.Entry(filtros, width=10), 0, 1)
        self.data_inicio.insert(0, (datetime.now() - timedelta(days=30)).strftime("%d/%m/%Y"))
        self.data_fim.insert(0, datetime.now().strftime("%d/%m/%Y"))
        self.usuario_combo = seletor("Usuário", ("Todos",), 0, 2)
        self.atualizar_usuarios()
        self.usuario_combo.set(self._usuario_padrao())
        self.maquina_combo = seletor("Máquina", ("Todas",), 0, 3)

        self.lote_entry = campo("Lote", ttk.Entry(filtros, width=12), 1, 0)
        self.pilha_entry = campo("Pilha", ttk.Entry(filtros, width=12), 1, 1)
        self.arquivo_entry = campo("Arquivo PDF", ttk.Entry(filtros, width=12), 1, 2)
        self.tipo_combo = seletor("Tipo", ("Todos", "Capa", "Miolo"), 1, 3)
        self.operacao_combo = seletor("Operação", ("Todas", "PDFs finais de capa", "Capas individuais",
                                        "Todos os eventos", "Montagem", "Mesclagem", "Envio LPR",
                                        "Falha LPR", "Salvo sem envio"), 2, 0)
        self.cliente_entry = campo("Cliente", ttk.Entry(filtros, width=12), 2, 1)
        self.modo_combo = seletor("Modo", ("Todos", "mesclagem", "capa_marcacao", "envio",
                                    "refazer_capa", "refazer_miolo", "dois_na_folha",
                                    "dois_na_folha_rotacionado", "grampo", "Corta_empilha",
                                    "corta_empilha_rotacionado", "um_na_folha", "um_na_folha_atexco"), 2, 2)
        self.limite_combo = seletor("Limite de resultados", ("100", "500", "1000", "3000"), 2, 3)
        self.limite_combo.set("500")

        acoes = ttk.Frame(filtros)
        acoes.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        self.usar_data = tk.BooleanVar(value=True)
        ttk.Label(acoes, text="Período").pack(side=tk.LEFT, padx=(0, 4))
        self.filtro_periodo = ttk.Combobox(acoes, state='readonly', width=17,
                                           values=(*DPRINT_PERIODOS, 'Personalizado'))
        self.filtro_periodo.set('Personalizado')
        self.filtro_periodo.pack(side=tk.LEFT, padx=(0, 10))
        self.filtro_periodo.bind('<<ComboboxSelected>>', self._aplicar_periodo)

        ttk.Checkbutton(acoes, text="Filtrar por data", variable=self.usar_data).pack(side=tk.LEFT)
        self.btn_buscar = ttk.Button(acoes, text="Buscar", command=self.buscar, bootstyle="primary")
        self.btn_buscar.pack(side=tk.RIGHT)
        self.btn_limpar = ttk.Button(acoes, text="Limpar filtros", command=self.limpar_filtros,
                                     bootstyle="secondary-outline")
        self.btn_limpar.pack(side=tk.RIGHT, padx=(0, 8))

        estado = ttk.Frame(main_frame, padding=(2, 0, 2, 5))
        estado.pack(fill=tk.X)
        self.lbl_total_registros = ttk.Label(estado, text="Nenhuma consulta realizada",
                                              font=("Segoe UI", 9, "bold"))
        self.lbl_total_registros.pack(side=tk.LEFT)
        self.lbl_estado = ttk.Label(estado, text="")
        self.lbl_estado.pack(side=tk.RIGHT)

        tree_frame = ttk.Frame(main_frame)
        tree_frame.pack(fill=tk.BOTH, expand=True)
        colunas = ("Data/Hora", "Tipo", "Lote", "Pilha", "Arquivo", "Máquina", "Formato", "Operação",
                   "Qtd", "Cópia", "Situação", "Erro", "Usuário")
        self.ordem_visual = ("Data/Hora", "Usuário", "Tipo", "Arquivo", "Máquina", "Situação",
                             "Qtd", "Lote", "Pilha", "Formato", "Operação", "Cópia", "Erro")
        self.tree = ttk.Treeview(tree_frame, columns=colunas, displaycolumns=self.ordem_visual,
                                 show="headings", height=11)
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)
        larguras = [130, 55, 160, 150, 218, 100, 110, 135, 50, 60, 140, 140, 100]
        for col, larg in zip(colunas, larguras):
            self.tree.heading(col, text=col, command=lambda c=col: self.ordenar_por(c))
            self.tree.column(col, width=larg, minwidth=50)
        self.tree.bind('<Double-1>', self.mostrar_detalhes)

        resumo_frame = ttk.LabelFrame(main_frame, text="Resumo da consulta", bootstyle="secondary")
        resumo_frame.pack(fill=tk.X, pady=(5, 0))
        self.lbl_capa = ttk.Label(resumo_frame, text="CAPA | Preparadas: — | Mescladas: — | PDFs enviados: — | Capas nos PDFs enviados: —",
                                   font=("Segoe UI", 9, "bold"))
        self.lbl_capa.configure(wraplength=1120, justify=tk.LEFT)
        self.lbl_capa.pack(anchor="w", padx=10, pady=2)
        self.lbl_pdf_capa = ttk.Label(resumo_frame, justify=tk.LEFT, wraplength=1120)
        self.lbl_pdf_capa.pack(anchor="w", padx=10, pady=(0, 4))
        self.lbl_miolo = ttk.Label(resumo_frame, text="MIOLO | PDFs montados: — | Envios LPR: — | Falhas: —",
                                    font=("Segoe UI", 9, "bold"))
        self.lbl_miolo.configure(wraplength=1120, justify=tk.LEFT)
        self.lbl_miolo.pack(anchor="w", padx=10, pady=(0, 4))
        self.lbl_nota = ttk.Label(resumo_frame,
                                  text="'Enviado' = LPR aceitou o trabalho; não confirma impressão física. Totais não misturam montagem e envio.",
                                  font=("Segoe UI", 8))
        self.lbl_nota.pack(anchor="w", padx=10, pady=(0, 4))

    def _usuario_padrao(self):
        return 'Todos'

    def atualizar_usuarios(self, usuarios=None):
        if usuarios is not None:
            self._usuarios_historico = usuarios
        anterior = self._opcoes_usuarios.get(self.usuario_combo.get())
        conta = self.app.conta
        nomes = dict(self.app.nomes_usuarios)
        nomes[conta.login] = conta.nome or conta.login
        for login in self._usuarios_historico:
            nomes.setdefault(login.lower(), login.lower())
        logins = sorted(nomes, key=lambda login: (gprint_chave_nome_login(nomes[login]), login))
        self._opcoes_usuarios = {'Todos': None, **{f'{nomes[login]} · @{login}' if nomes[login] != login
                                                  else f'@{login}': login for login in logins}}
        self.usuario_combo.configure(values=tuple(self._opcoes_usuarios))
        self.usuario_combo.set(next((rotulo for rotulo, login in self._opcoes_usuarios.items()
                                     if login == anterior), 'Todos'))

    def _aplicar_periodo(self, evento=None):
        personalizado = self.filtro_periodo.get() == 'Personalizado'
        self.usar_data.set(True)
        if not personalizado:
            inicio, fim = gprint_intervalo_periodo(self.filtro_periodo.get(), date.today())
        for campo, limite in ((self.data_inicio, 'inicio'), (self.data_fim, 'fim')):
            campo.configure(state='normal')
            if not personalizado:
                valor = inicio if limite == 'inicio' else fim - timedelta(days=1)
                campo.delete(0, tk.END)
                campo.insert(0, valor.strftime('%d/%m/%Y'))
                campo.configure(state='readonly')

    def _montar_filtro(self):
        """Cria cláusula WHERE/parametros a partir dos controles, sem acessar o BD."""
        filtros, params = [], []
        if self.usar_data.get():
            try:
                di = datetime.strptime(self.data_inicio.get().strip(), "%d/%m/%Y")
                df = datetime.strptime(self.data_fim.get().strip(), "%d/%m/%Y")
                if df < di:
                    raise ValueError("Data final anterior à inicial")
            except ValueError as exc:
                raise ValueError("Informe datas válidas (dd/mm/aaaa), com início anterior ao fim.") from exc
            filtros += ["data_hora >= ?", "data_hora < ?"]
            params += [di.strftime("%Y-%m-%d"), (df + timedelta(days=1)).strftime("%Y-%m-%d")]
        for campo, widget in (("lote", self.lote_entry), ("pilha", self.pilha_entry),
                              ("arquivo", self.arquivo_entry)):
            valor = widget.get().strip()
            if campo == "lote" and valor.isascii() and valor.isdecimal():
                filtros.append("(gprint_numero_lote(lote, ?) OR gprint_numero_lote(pilha, ?))")
                params.extend((valor, valor))
                continue
            if campo == "pilha":
                pilha = self._pilha_simples(valor)
                if pilha:
                    filtros.append("coalesce(nullif(gprint_pilha_capa(pilha), ''), gprint_pilha_capa(arquivo)) = ?")
                    params.append(pilha)
                    continue
            if valor:
                # Pesquisa literal: % e _ digitados nao sao wildcards SQL.
                valor = valor.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                filtros.append(f"{campo} LIKE ? ESCAPE '\\'")
                params.append(f"%{valor}%")
        tipo = self.tipo_combo.get()
        etapa = self.operacao_combo.get()
        if etapa in ("PDFs finais de capa", "Capas individuais"):
            tipo = "Capa"
        if tipo in ("Capa", "Miolo"):
            filtros.append(gprint_tipo_historico_sql() + " = ?")
            params.append(tipo)
        if etapa == "Capas individuais":
            filtros.append("lower(trim(modo)) = 'capa_marcacao'")
        etapas = {"Capas individuais": ("Montagem OK", "Montagem Erro"),
                  "Montagem": ("Montagem OK", "Montagem Erro"), "Mesclagem": ("Mesclagem OK", "Mesclagem Erro"),
                  "Envio LPR": ("Enviado",), "Falha LPR": DPRINT_FALHAS_ENVIO,
                  "Salvo sem envio": ("Salvo", "Não enviado (manual)", "Falha ao salvar")}
        if etapa in etapas:
            choices = etapas[etapa]
            filtros.append("status IN (" + ",".join("?" for _ in choices) + ")")
            params.extend(choices)
        maquina = self.maquina_combo.get()
        if maquina and maquina != "Todas":
            filtros.append("maquina = ?")
            params.append(maquina)
        usuario = self._opcoes_usuarios.get(self.usuario_combo.get())
        if usuario:
            filtros.append("usuario = ? COLLATE NOCASE")
            params.append(usuario)
        cliente = self.cliente_entry.get().strip()
        if cliente:
            filtros.append("instr(gprint_cliente_historico({cliente_coluna}, arquivo, lote, pilha), ?) > 0")
            params.append(cliente.casefold())
        modo = self.modo_combo.get().strip()
        if modo and modo != "Todos":
            filtros.append("modo = ?")
            params.append(modo)
        return (' WHERE ' + ' AND '.join(filtros)) if filtros else '', params

    @staticmethod
    def _pilha_simples(texto):
        grupo = re.fullmatch(r'(?:pilha[ _-]+)?([a-z][0-9]*)', texto, re.IGNORECASE)
        return grupo[1].upper() if grupo else ''

    def buscar(self):
        if self._busca_em_andamento:
            return
        try:
            where, params = self._montar_filtro()
            limite = int(self.limite_combo.get())
        except ValueError as exc:
            messagebox.showerror("Filtros inválidos", str(exc), parent=self)
            return
        self._busca_em_andamento = True
        operacao = self.operacao_combo.get()
        agrupar = operacao == "PDFs finais de capa" or (
            operacao == "Todas" and self.tipo_combo.get() == "Capa"
            and bool(self.lote_entry.get().strip()) and not self.arquivo_entry.get().strip()
            and self.modo_combo.get() == "Todos")
        self.btn_buscar.configure(state='disabled')
        self.btn_limpar.configure(state='disabled')
        self.lbl_estado.configure(text="Consultando o histórico…")
        # Queries SQLite e checagem de rede fora da thread de Tkinter.
        threading.Thread(target=self._consultar_em_background,
                         args=(where, tuple(params), limite, agrupar, operacao == "Capas individuais"),
                         daemon=True).start()
        self.after(100, self._verificar_resultado)

    def _consultar_em_background(self, where, params, limite, agrupar=False, individuais=False):
        conn = None
        try:
            caminho = self.app.log_db_path
            origem = 'central'
            try:
                gprint_checar_banco_central(caminho)
            except (DPrintBancoIndisponivel, OSError):
                caminho = self.app.log_db_local_path
                origem = 'local'
                if not os.path.isfile(caminho):
                    raise FileNotFoundError("O histórico central está indisponível e não existe banco local.")
            # As consultas abaixo sao apenas SELECT e nao alteram o esquema SQL.
            # O caminho nativo funciona tanto com unidade mapeada quanto com UNC.
            if not os.path.isfile(caminho):
                raise FileNotFoundError('O banco de histórico não foi encontrado.')
            conn = sqlite3.connect(caminho, timeout=15)
            conn.create_function('gprint_pilha_capa', 1, gprint_pilha_capa)
            conn.create_function('gprint_numero_lote', 2, gprint_numero_lote)
            if '{cliente_coluna}' in where:
                colunas = {coluna[1] for coluna in conn.execute('PRAGMA table_info(logs)')}
                where = where.replace('{cliente_coluna}', 'cliente' if 'cliente' in colunas else "''")
                conn.create_function('gprint_cliente_historico', 4,
                    lambda cliente, arquivo, lote, pilha: (
                        str(cliente or '').strip() or gprint_identificar_cliente(arquivo, lote, pilha)
                    ).casefold())
            conn.execute('BEGIN')
            cursor = conn.cursor()
            campos = ("data_hora, lote, pilha, arquivo, maquina, ip, formato, modo, "
                      "quantidade, status, erro, usuario, copia")
            final = None
            if agrupar:
                restricao = ' AND ' if where else ' WHERE '
                cursor.execute("SELECT " + campos + " FROM logs" + where + restricao +
                               "((modo='mesclagem' AND status='Mesclagem OK') OR modo='envio') "
                               "ORDER BY data_hora DESC, id DESC", params)
                grupos_pdf = gprint_pdfs_finais_capa(cursor)
                final = {
                    'grupos': len(grupos_pdf),
                    'mesclados': sum(g['mesclagem'] is not None for g in grupos_pdf),
                    'mescladas': sum(g['mesclagem'][8] or 0 for g in grupos_pdf if g['mesclagem']),
                    'aceitos': sum(g['aceito'] is not None for g in grupos_pdf),
                    'capas_aceitas': sum(g['aceito'][8] or 0 for g in grupos_pdf if g['aceito']),
                }
                rows = [g['aceito'] or g['ultimo'] for g in grupos_pdf[:limite]]
            else:
                cursor.execute("SELECT " + campos + " FROM logs" + where +
                               " ORDER BY data_hora DESC, id DESC LIMIT ?", params + (limite,))
                rows = cursor.fetchall()
            tipo_sql = gprint_tipo_historico_sql()
            cursor.execute("SELECT " + tipo_sql + " AS material, status, modo, "
                           "COUNT(*) AS eventos, COALESCE(SUM(CASE WHEN quantidade > 0 "
                           "THEN quantidade ELSE 0 END),0) AS unidades "
                           "FROM logs" + where + " GROUP BY material, status, modo", params)
            grupos = cursor.fetchall()
            resumo = gprint_resumo_historico_agrupado(grupos)
            usuarios = None
            if not self._usuarios_carregados:
                cursor.execute("SELECT DISTINCT usuario FROM logs WHERE usuario IS NOT NULL "
                               "AND usuario != '' ORDER BY usuario")
                usuarios = [r[0] for r in cursor.fetchall()]
            self._resultado_busca.put((True, rows, resumo, usuarios, origem, final, individuais))
        except Exception as exc:
            self._resultado_busca.put((False, exc))
        finally:
            if conn is not None:
                conn.close()

    def _verificar_resultado(self):
        try:
            resultado = self._resultado_busca.get_nowait()
        except queue.Empty:
            if self.winfo_exists():
                self.after(100, self._verificar_resultado)
            return
        self._busca_em_andamento = False
        self.btn_buscar.configure(state='normal')
        self.btn_limpar.configure(state='normal')
        if not resultado[0]:
            erro = resultado[1]
            self.lbl_estado.configure(text="Não foi possível consultar o histórico.")
            if isinstance(erro, FileNotFoundError):
                messagebox.showwarning("DPrint - Histórico indisponível",
                                       "Não foi possível acessar o banco de dados da produção.\n\n"
                                       "Verifique se a pasta 'produção' está online.\n"
                                       "Se o problema continuar, INFORME O GUILHERME.", parent=self)
            else:
                messagebox.showerror("DPrint - Histórico", f"Falha ao consultar histórico: {erro}", parent=self)
            return
        _, rows, resumo, usuarios, origem, final, individuais = resultado
        if origem == 'local':
            messagebox.showwarning("DPrint - Histórico local",
                                   "O histórico central da produção não está acessível.\n"
                                   "Os dados exibidos são somente do banco local desta estação.\n\n"
                                   "Verifique o diretório 'produção' e, se necessário, INFORME O GUILHERME.",
                                   parent=self)
        if usuarios is not None:
            self.atualizar_usuarios(usuarios)
            self._usuarios_carregados = origem == 'central'
        self.tree.delete(*self.tree.get_children())
        self.dados = []
        self.dados_brutos = {}
        ordem = (("Arquivo", "Situação", "Qtd", "Pilha", "Formato", "Lote", "Usuário",
                  "Data/Hora", "Máquina", "Tipo", "Operação", "Erro", "Cópia")
                 if individuais else self.ordem_visual)
        if tuple(self.tree.cget("displaycolumns")) != ordem:
            self.tree.configure(displaycolumns=ordem)
            self.tree.column("Arquivo", width=415 if individuais else 218)
            self.tree.xview_moveto(0)
        for row in rows:
            material = gprint_material_historico(row[2], row[3], row[7])
            visivel = (
                row[0], material, gprint_resumir_lote(row[1]),
                gprint_resumir_pilha(row[2]), row[3],
                gprint_nome_equipamento(row[4]), row[6], gprint_descricao_modo(row[7]),
                row[8], row[12] or '-',
                gprint_situacao_historico(row[9], material, row[4], row[12]),
                row[10], row[11]
            )
            self.dados.append(visivel)
            iid = self.tree.insert('', tk.END, values=visivel)
            self.dados_brutos[iid] = row
        if final is None:
            unidade = "registros de capas individuais" if individuais else "eventos"
            self.lbl_total_registros.configure(text=f"Exibindo {len(rows)} de {resumo['registros']} {unidade}")
            self.lbl_pdf_capa.configure(text=(
                f"{resumo['capa_pdfs_mesclados']} PDFs mesclados ({resumo['capa_mescladas']} capas)  ·  "
                f"{resumo['capa_pdfs_enviados']} envios aceitos ({resumo['capa_capas_enviadas']} capas)"
            ) if resumo['capa_pdfs_mesclados'] or resumo['capa_pdfs_enviados'] else "")
        else:
            self.lbl_total_registros.configure(text=f"Exibindo {len(rows)} de {final['grupos']} PDFs finais de capa")
            self.lbl_pdf_capa.configure(text=(
                f"{final['mesclados']} PDFs mesclados ({final['mescladas']} capas)  ·  "
                f"{final['aceitos']} PDFs aceitos ({final['capas_aceitas']} capas)  ·  "
                f"{final['grupos'] - final['aceitos']} PDFs sem aceite registrado"))
        self.lbl_capa.configure(text=(
            f"CAPA  ·  {resumo['capa_arquivos_ok']} montagens OK ({resumo['capa_preparadas']} capas)  ·  "
            f"{resumo['capa_arquivos_erro']} erros de montagem  ·  "
            f"{resumo['capa_erros_mesclagem']} erros de mesclagem  ·  "
            f"{resumo['capa_falhas_lpr']} tentativas com falha LPR"))
        self.lbl_miolo.configure(text=(
            f"MIOLO | PDFs montados: {resumo['miolo_pdfs_montados']} | "
            f"Envios LPR: {resumo['miolo_envios_lpr']} | "
            f"Falhas: {resumo['miolo_falhas_lpr']} | "
            f"Cópias salvas sem LPR: {resumo['miolo_pdfs_salvos']}"))
        self.lbl_estado.configure(text="Consulta concluída." +
                                 (" Histórico LOCAL." if origem == 'local' else " Histórico CENTRAL."))

    def limpar_filtros(self):
        self.filtro_periodo.set("Personalizado")
        self._aplicar_periodo()
        self.data_inicio.delete(0, tk.END)
        self.data_inicio.insert(0, (datetime.now() - timedelta(days=30)).strftime("%d/%m/%Y"))
        self.data_fim.delete(0, tk.END)
        self.data_fim.insert(0, datetime.now().strftime("%d/%m/%Y"))
        self.usar_data.set(True)
        for entry in (self.lote_entry, self.pilha_entry, self.arquivo_entry, self.cliente_entry):
            entry.delete(0, tk.END)
        usuario = self._usuario_padrao()
        for combo, valor in ((self.tipo_combo, 'Todos'), (self.operacao_combo, 'Todas'),
                             (self.maquina_combo, 'Todas'), (self.usuario_combo, usuario),
                             (self.modo_combo, 'Todos')):
            combo.set(valor)
        self.limite_combo.set('500')
        self.tree.delete(*self.tree.get_children())
        self.dados, self.dados_brutos = [], {}
        self.lbl_total_registros.configure(text='Nenhuma consulta realizada')
        self.lbl_capa.configure(text='CAPA | Preparadas: — | Mescladas: — | PDFs enviados: — | Capas nos PDFs enviados: —')
        self.lbl_miolo.configure(text='MIOLO | PDFs montados: — | Envios LPR: — | Falhas: —')
        self.lbl_pdf_capa.configure(text="")
        self.lbl_estado.configure(text="")

    def ordenar_por(self, coluna):
        if not self.dados:
            return
        idx_map = {"Data/Hora": 0, "Tipo": 1, "Lote": 2, "Pilha": 3, "Arquivo": 4,
                   "Máquina": 5, "Formato": 6, "Operação": 7, "Qtd": 8,
                   "Cópia": 9, "Situação": 10, "Erro": 11, "Usuário": 12}
        reverse = self.ordem_atual == coluna
        self.ordem_atual = coluna
        itens = list(self.tree.get_children())
        itens.sort(key=lambda iid: self._chave_ordenacao(self.tree.set(iid, coluna), coluna),
                   reverse=reverse)
        for indice, iid in enumerate(itens):
            self.tree.move(iid, '', indice)

    @staticmethod
    def _chave_ordenacao(valor, coluna):
        if coluna == 'Qtd':
            try:
                return int(valor)
            except (ValueError, TypeError):
                return 0
        return str(valor).casefold()

    def mostrar_detalhes(self, _event=None):
        selecao = self.tree.selection()
        if not selecao:
            return
        row = self.dados_brutos.get(selecao[0])
        if row is None:
            return
        titulos = ('Data/hora', 'Diretório do lote', 'Arquivo TXT / Pilha',
                   'Arquivo PDF', 'Máquina', 'IP', 'Fila / Formato', 'Modo',
                   'Quantidade', 'Status', 'Erro', 'Usuário', 'Cópia')
        mensagem = '\n'.join(f'{titulo}: {valor}' for titulo, valor in zip(titulos, row))
        material = gprint_material_historico(row[2], row[3], row[7])
        if material == 'Miolo':
            significado = ('Um PDF montado' if row[9] == 'Montagem OK'
                           else 'Uma tentativa de envio LPR' if row[9] in ('Enviado', 'Falha no envio')
                           else 'Registro desta etapa')
        elif material == 'Capa':
            significado = ('Capas preparadas' if row[9] == 'Montagem OK' else
                           'Capas no PDF final' if row[9] in ('Mesclagem OK', 'Enviado') else
                           'Quantidade registrada pela rotina de capa')
        else:
            significado = 'Quantidade registrada pela rotina original'
        mensagem += f'\n\nSignificado da quantidade: {significado}'
        if row[9] == 'Enviado':
            mensagem += ('\n\nEnviado significa sucesso da rotina LPR, '
                         'não confirma que a impressora terminou fisicamente.')
        messagebox.showinfo('DPrint - Detalhes do registro', mensagem, parent=self)

if __name__ == "__main__":
    # O executavel filho precisa resolver as funcoes do pool antes de abrir a interface.
    multiprocessing.freeze_support()
    
    logging.basicConfig(
        filename='processamento_capas.log',
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    if sys.platform == 'win32':
        try:
            resultado = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                ctypes.c_wchar_p('Docuprint.DPrint')
            )
            if resultado != 0:
                logging.warning("Falha ao identificar DPrint na barra de tarefas: %s", resultado)
        except (AttributeError, OSError) as erro:
            logging.warning("Falha ao identificar DPrint na barra de tarefas: %s", erro)

    if verificar_data_limite():
        root = TkinterDnD.Tk()
        root.withdraw()
        gprint_aplicar_icone(root)
        estilo = Style(theme=CONFIG.get('tema', 'darkly'))
        acessos = DPrintAcessos()
        if '--criar-admin' in sys.argv[1:]:
            try:
                gprint_configurar_admin(root, acessos)
            finally:
                root.destroy()
        else:
            gprint_mostrar_login(root, acessos, estilo)
            root.mainloop()
