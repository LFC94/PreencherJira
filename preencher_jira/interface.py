import json
import os
import queue
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import unicodedata
import webbrowser
from contextlib import redirect_stdout, redirect_stderr
from contextlib import closing
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime

import pandas as pd

from .versao import IDENTIFICACAO


PASTA = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
         else Path(__file__).resolve().parent.parent)
CONFIG = PASTA / "config.json"
MODOS = {"Demanda": "demanda", "Daily": "daily", "Reunião": "reuniao"}


def coluna_demanda(titulo):
    texto = unicodedata.normalize("NFKD", str(titulo)).encode("ascii", "ignore").decode().lower()
    texto = re.sub(r"[^a-z0-9]+", " ", texto).strip()
    return texto in {"demanda", "issue", "issue key", "key", "chave", "questao chave", "demanda key"}


def chave_demanda(valor):
    chave = str(valor).strip()
    return chave if re.fullmatch(r"[A-Z][A-Z0-9_]*-[0-9]+", chave) else None


def chave_ordenacao(valor):
    texto = str(valor).strip()
    if not texto:
        return (4, "")
    for formato in ("%d/%m/%Y", "%d/%b/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S",
                    "%d/%m/%Y %H:%M:%S"):
        try:
            return (0, datetime.strptime(texto, formato))
        except ValueError:
            pass
    duracao = re.fullmatch(r"(\d+)\s*h(?:\s*(\d+)\s*m?)?", texto, re.IGNORECASE)
    if duracao:
        return (1, int(duracao[1]) * 60 + int(duracao[2] or 0))
    horario = re.fullmatch(r"(\d+):(\d{2})(?::(\d{2}))?", texto)
    if horario:
        return (1, int(horario[1]) * 60 + int(horario[2]) + int(horario[3] or 0) / 60)
    try:
        return (1, float(texto.replace(",", ".")))
    except ValueError:
        pass
    partes = tuple((1, int(p)) if p.isdigit() else (0, p.casefold())
                   for p in re.split(r"(\d+)", texto) if p)
    return (2, partes)


def habilitar_ordenacao(tabela):
    """Permite ordenar as linhas pelos cabeçalhos sem alterar os dados de origem."""
    colunas = tuple(tabela["columns"])
    titulos = {coluna: tabela.heading(coluna, "text") for coluna in colunas}
    direcoes = {}

    def ordenar(coluna):
        descendente = direcoes.get(coluna, False)
        linhas = sorted(tabela.get_children(""),
                        key=lambda item: chave_ordenacao(tabela.set(item, coluna)),
                        reverse=descendente)
        for posicao, item in enumerate(linhas):
            tabela.move(item, "", posicao)
        direcoes.clear()
        direcoes[coluna] = not descendente
        for nome in colunas:
            seta = (" ▼" if descendente else " ▲") if nome == coluna else ""
            tabela.heading(nome, text=titulos[nome] + seta)

    for coluna in colunas:
        tabela.heading(coluna, command=lambda c=coluna: ordenar(c))


def cor_horas(segundos):
    if segundos < 5 * 3600:
        return "laranja"
    if segundos < 6 * 3600:
        return "amarelo"
    if segundos <= 8 * 3600 + 15 * 60:
        return "verde"
    return "azul"


def horas_formatadas(segundos):
    horas, minutos = divmod(int(segundos) // 60, 60)
    return f"{horas}h {minutos:02d}m"


class SaidaLog:
    def __init__(self, mensagens):
        self.mensagens = mensagens
        self.pendente = ""
        self.lock = threading.Lock()

    def write(self, texto):
        with self.lock:
            self.pendente += texto
            while "\n" in self.pendente:
                linha, self.pendente = self.pendente.split("\n", 1)
                if linha.strip():
                    self.mensagens.put((datetime.now(), linha.strip()))
        return len(texto)

    def flush(self):
        with self.lock:
            if self.pendente.strip():
                self.mensagens.put((datetime.now(), self.pendente.strip()))
            self.pendente = ""


class Aplicativo(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Preencher Jira · v{IDENTIFICACAO}")
        self.geometry("1050x680")
        self.minsize(760, 480)
        self.configuracao = {}
        self.campos = {}
        self._cache_pontos = None
        self._pendencias_ponto = []
        ttk.Label(self, text=f"Versão {IDENTIFICACAO}", anchor="e").pack(
            side="bottom", fill="x", padx=14, pady=(0, 8))
        self.log_tab = ttk.LabelFrame(self, text="Log de execução", padding=8)
        self.log_tab.pack(side="bottom", fill="x", padx=12, pady=(0, 8))
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=12, pady=12)
        self.config_tab = ttk.Frame(self.abas, padding=14)
        self.dados_tab = ttk.Frame(self.abas, padding=14)
        self.operacoes_tab = ttk.Frame(self.abas, padding=14)
        self.abas.add(self.operacoes_tab, text="Busca e lançamentos")
        self.abas.add(self.config_tab, text="Configuração")
        self.abas.add(self.dados_tab, text="Dados")
        self.mensagens_log = queue.Queue()
        self.criar_log()
        self.criar_config()
        self.criar_dados()
        self.criar_operacoes()
        self.carregar_config()

    def criar_log(self):
        self.log_tab.columnconfigure(0, weight=1)
        self.log_tab.rowconfigure(1, weight=1)
        ttk.Button(self.log_tab, text="Limpar log", command=self.limpar_log).grid(
            row=0, column=0, sticky="e", pady=(0, 8))
        self.log_texto = tk.Text(self.log_tab, state="disabled", wrap="word", height=6)
        self._links_log = set()
        self.log_texto.grid(row=1, column=0, sticky="nsew")
        barra = ttk.Scrollbar(self.log_tab, command=self.log_texto.yview)
        barra.grid(row=1, column=1, sticky="ns")
        self.log_texto.configure(yscrollcommand=barra.set)
        self.after(150, self.atualizar_log)

    def registrar_log(self, mensagem):
        self.mensagens_log.put((datetime.now(), mensagem))

    def atualizar_log(self):
        while True:
            try:
                horario, mensagem = self.mensagens_log.get_nowait()
            except queue.Empty:
                break
            self.log_texto.configure(state="normal")
            texto = f"{horario:%H:%M:%S}  {mensagem}\n"
            inicio = self.log_texto.index("end-1c")
            self.log_texto.insert("end", texto)
            for ocorrencia in re.finditer(r"\b[A-Z][A-Z0-9_]*-[0-9]+\b", texto):
                chave = ocorrencia[0]
                tag = f"demanda_{chave}"
                if chave not in self._links_log:
                    self._links_log.add(chave)
                    self.log_texto.tag_configure(tag, foreground="#1565c0", underline=True)
                    self.log_texto.tag_bind(tag, "<Button-1>", lambda _, c=chave: self.abrir_demanda(c))
                    self.log_texto.tag_bind(tag, "<Enter>", lambda _: self.log_texto.configure(cursor="hand2"))
                    self.log_texto.tag_bind(tag, "<Leave>", lambda _: self.log_texto.configure(cursor=""))
                self.log_texto.tag_add(tag, f"{inicio}+{ocorrencia.start()}c", f"{inicio}+{ocorrencia.end()}c")
            self.log_texto.see("end")
            self.log_texto.configure(state="disabled")
        self.after(150, self.atualizar_log)

    def limpar_log(self):
        self.log_texto.configure(state="normal")
        self.log_texto.delete("1.0", "end")
        self.log_texto.configure(state="disabled")

    def criar_operacoes(self):
        area = self.operacoes_tab
        area.columnconfigure(1, weight=1)
        area.rowconfigure(7, weight=1)
        hoje = datetime.today()
        self.evolutivas = tk.StringVar(value="1")
        self.inicio_busca = tk.StringVar(value=f"{hoje.year}-01-01")
        self.fim_busca = tk.StringVar(value=hoje.strftime("%Y-%m-%d"))
        self.ano = tk.StringVar(value=str(hoje.year))
        self.modo = tk.StringVar(value="Demanda")
        self.separar = tk.BooleanVar(value=True)
        for linha, (titulo, variavel) in enumerate((
            ("Evolutivas opcionais (ex. 1, 2)", self.evolutivas),
            ("Data inicial (AAAA-MM-DD)", self.inicio_busca),
            ("Data final (AAAA-MM-DD)", self.fim_busca),
        )):
            ttk.Label(area, text=titulo).grid(row=linha, column=0, sticky="w", pady=4)
            ttk.Entry(area, textvariable=variavel).grid(row=linha, column=1, sticky="ew", padx=8)
        busca_opcoes = ttk.Frame(area)
        busca_opcoes.grid(row=3, column=0, sticky="w")
        ttk.Checkbutton(busca_opcoes, text="Separar demandas pelo usuário",
                        variable=self.separar).pack(side="left")
        ttk.Button(area, text="Buscar demandas", command=self.buscar_gui).grid(row=3, column=1, sticky="e")
        opcoes = ttk.Frame(area)
        opcoes.grid(row=4, column=0, columnspan=2, sticky="ew", pady=14)
        ttk.Label(opcoes, text="Ano").pack(side="left")
        ttk.Entry(opcoes, textvariable=self.ano, width=8).pack(side="left", padx=8)
        ttk.Combobox(opcoes, textvariable=self.modo, state="readonly", width=14,
                     values=tuple(MODOS)).pack(side="left", padx=8)
        ttk.Button(opcoes, text="Gerar prévia", command=self.previa_gui).pack(side="left", padx=8)
        ttk.Button(opcoes, text="Recalcular todos os pendentes",
                   command=self.recalcular_gui).pack(side="left", padx=8)
        avisos = ttk.Frame(area)
        avisos.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        self.aviso_ponto = ttk.Label(avisos, text="Verificação do ponto indisponível.")
        self.aviso_ponto.pack(side="left")
        self.ver_pendencias = ttk.Button(avisos, text="Ver horas sem cobertura",
                                         command=self.exibir_pendencias_ponto, state="disabled")
        self.ver_pendencias.pack(side="right", padx=8)
        self.resumo = ttk.Label(area, text="Selecione o tipo e o ano.")
        self.resumo.grid(row=6, column=0, columnspan=2, sticky="w")
        self.prev_tabela = ttk.Treeview(area, columns=("marcado", "data", "issue", "tempo", "estado"),
                                        show="headings")
        for coluna, titulo in (("marcado", "Enviar"), ("data", "Data"), ("issue", "Demanda"),
                              ("tempo", "Duração"), ("estado", "Estado")):
            self.prev_tabela.heading(coluna, text=titulo)
        habilitar_ordenacao(self.prev_tabela)
        self.prev_tabela.column("marcado", width=60, minwidth=55, stretch=False, anchor="center")
        self.prev_tabela.bind("<Button-1>", self.clicar_marcacao)
        self.habilitar_links_demanda(self.prev_tabela, {"issue"}, adicionar=True)
        self.prev_tabela.grid(row=7, column=0, sticky="nsew")
        barra = ttk.Scrollbar(area, command=self.prev_tabela.yview)
        barra.grid(row=7, column=1, sticky="ns")
        self.prev_tabela.configure(yscrollcommand=barra.set)
        acoes = ttk.Frame(area)
        acoes.grid(row=8, column=0, columnspan=2, sticky="ew", pady=8)
        self.ver_demanda = ttk.Button(acoes, text="Horas por demanda",
                                      command=lambda: self.resumo_horas("demanda"), state="disabled")
        self.ver_demanda.pack(side="left", padx=3)
        self.ver_dia = ttk.Button(acoes, text="Horas por dia",
                                  command=lambda: self.resumo_horas("dia"), state="disabled")
        self.ver_dia.pack(side="left", padx=3)
        self.marcar_todos = tk.BooleanVar(value=False)
        self.checkbox_todos = ttk.Checkbutton(acoes, text="Marcar todos", variable=self.marcar_todos,
                                              command=self.alternar_todos, state="disabled")
        self.checkbox_todos.pack(side="left", padx=8)
        self.metodo_envio = tk.StringVar(value="Selenium")
        ttk.Combobox(acoes, textvariable=self.metodo_envio, values=("Selenium", "API Jira"),
                     state="readonly", width=12).pack(side="right", padx=6)
        self.enviar_botao = ttk.Button(acoes, text="Enviar pendentes", command=self.enviar_gui, state="disabled")
        self.enviar_botao.pack(side="right")
        self.lote_preview = None
        self.executando = False
        self.selecionados = set()
        self._marcados_exibidos = set()
        self._carga_agendada = None
        self.ano.trace_add("write", self.agendar_carga)
        self.modo.trace_add("write", self.agendar_carga)
        self.after_idle(self.carregar_salvo)

    def limpar_previa(self):
        self.lote_preview = None
        self.selecionados.clear()
        self._marcados_exibidos.clear()
        self.marcar_todos.set(False)
        self.prev_tabela.delete(*self.prev_tabela.get_children())
        for botao in (self.enviar_botao, self.checkbox_todos, self.ver_demanda, self.ver_dia):
            botao.configure(state="disabled")
        self._pendencias_ponto = []
        self.ver_pendencias.configure(state="disabled")
        self.aviso_ponto.configure(text="Aguardando verificação do ponto.")

    def agendar_carga(self, *_):
        self.limpar_previa()
        self.resumo.configure(text="Carregando lançamentos salvos…")
        if self._carga_agendada is not None:
            self.after_cancel(self._carga_agendada)
        self._carga_agendada = self.after(300, self.carregar_salvo)

    def carregar_salvo(self):
        self._carga_agendada = None
        if self.executando:
            self._carga_agendada = self.after(500, self.carregar_salvo)
            return
        self.limpar_previa()
        try:
            ano = int(self.ano.get())
            if not 2000 <= ano < 2100:
                raise ValueError("Informe um ano entre 2000 e 2099.")
            config = self.config_salva()
            modo = self.modo.get()
            self.atualizar_avisos_ponto(config, ano)
            from .lote_horas import LoteHoras
            lote = LoteHoras(config["url"], config["user"], ano, MODOS[modo],
                             caminho=PASTA / "lancamentos.sqlite3")
            linhas = lote.consultar()
            if linhas is None:
                self.resumo.configure(text=f"{modo} · {ano} · Nenhum lote salvo. Gere a prévia para criar.")
                return
            self.exibir_previa((lote, linhas), config, ano, modo)
        except (OSError, ValueError, sqlite3.Error) as erro:
            self.resumo.configure(text=f"Não foi possível carregar: {erro}")

    def atualizar_avisos_ponto(self, config, ano):
        self._pendencias_ponto = []
        self.ver_pendencias.configure(state="disabled")
        try:
            from .pontos import bloqueios_ponto, horas_sem_cobertura, ler_metas_ponto
            pasta = PASTA / "pontos"
            arquivos = sorted(pasta.glob("*.pdf")) if pasta.is_dir() else []
            assinatura = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in arquivos)
            if self._cache_pontos is None or self._cache_pontos[0] != assinatura:
                self._cache_pontos = (assinatura, ler_metas_ponto(pasta))
            metas = self._cache_pontos[1]
            pendencias = horas_sem_cobertura(
                metas, PASTA / "lancamentos.sqlite3", config["url"], config["user"], ano, config
            )
            bloqueados = bloqueios_ponto(metas, config, ano)
            self._pendencias_ponto = sorted(pendencias + bloqueados, key=lambda item: item["data"])
            if self._pendencias_ponto:
                self.ver_pendencias.configure(state="normal")
            if metas is None:
                self.aviso_ponto.configure(text=f"Sem folhas de ponto · {len(bloqueados)} dia(s) bloqueado(s).")
                return
            if pendencias:
                saldo = sum(item["saldo"] for item in pendencias)
                self.aviso_ponto.configure(
                    text=f"Ponto · {len(pendencias)} dia(s) sem cobertura integral · {horas_formatadas(saldo)}"
                )
            else:
                self.aviso_ponto.configure(
                    text=f"Ponto · Nenhuma hora sem cobertura em {ano} · {len(bloqueados)} dia(s) bloqueado(s)."
                )
        except Exception as erro:
            self.aviso_ponto.configure(text=f"Não foi possível verificar o ponto · {erro}")

    def exibir_pendencias_ponto(self):
        if not self._pendencias_ponto:
            return
        janela = tk.Toplevel(self)
        janela.title(f"Horas sem cobertura · {self.ano.get()}")
        janela.geometry("1000x480")
        area = ttk.Frame(janela, padding=12)
        area.pack(fill="both", expand=True)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(1, weight=1)
        ttk.Label(area, text="Saldo entre o ponto e os registros locais. Roxo indica dia bloqueado, fora do saldo.").grid(
            row=0, column=0, sticky="w", pady=(0, 8))
        colunas = ("data", "ponto", "demanda", "daily", "reuniao", "outros", "saldo", "situacao")
        tabela = ttk.Treeview(area, columns=colunas, show="headings")
        for coluna, titulo in zip(colunas, ("Data", "Ponto", "Demanda", "Daily", "Reunião", "Outros", "Sem cobertura", "Situação / motivo")):
            tabela.heading(coluna, text=titulo)
            tabela.column(coluna, width=115, minwidth=75, anchor="center")
        tabela.column("situacao", width=190, anchor="w")
        tabela.tag_configure("bloqueado", background="#e4d5f7", foreground="#35204d")
        habilitar_ordenacao(tabela)
        tabela.grid(row=1, column=0, sticky="nsew")
        barra = ttk.Scrollbar(area, command=tabela.yview)
        barra.grid(row=1, column=1, sticky="ns")
        tabela.configure(yscrollcommand=barra.set)
        for item in self._pendencias_ponto:
            if item.get("bloqueado"):
                tabela.insert("", "end", values=(item["data"].strftime("%d/%m/%Y"),
                              horas_formatadas(item["ponto"]), "—", "—", "—", "—", "—",
                              item["bloqueado"]), tags=("bloqueado",))
                continue
            modos = item["modos"]
            outros = sum(valor for modo, valor in modos.items() if modo not in ("demanda", "daily", "reuniao"))
            valores = (item["ponto"], modos.get("demanda", 0), modos.get("daily", 0),
                       modos.get("reuniao", 0), outros, item["saldo"])
            tabela.insert("", "end", values=(item["data"].strftime("%d/%m/%Y"),
                          *(horas_formatadas(valor) for valor in valores), "Sem cobertura"))

    def clicar_marcacao(self, evento):
        if self.executando or self.prev_tabela.identify_region(evento.x, evento.y) != "cell":
            return
        if self.prev_tabela.identify_column(evento.x) != "#1":
            return
        item = self.prev_tabela.identify_row(evento.y)
        if not item or not self.lote_preview:
            return
        ordem = int(item)
        if not any(linha[0] == ordem and linha[-1] == "novo" for linha in self.lote_preview[1]):
            return
        if ordem in self.selecionados:
            self.selecionados.remove(ordem)
        else:
            self.selecionados.add(ordem)
        self.atualizar_selecao()
        return "break"

    def habilitar_links_demanda(self, tabela, colunas, adicionar=False):
        def obter_chave(evento):
            if tabela.identify_region(evento.x, evento.y) != "cell":
                return None
            coluna = tabela.identify_column(evento.x)
            linha = tabela.identify_row(evento.y)
            if not coluna or not linha:
                return None
            identificador = tabela.column(coluna, "id")
            if identificador not in colunas:
                return None
            return chave_demanda(tabela.set(linha, identificador))

        def mover(evento):
            tabela.configure(cursor="hand2" if obter_chave(evento) else "")

        def abrir(evento):
            chave = obter_chave(evento)
            if not chave:
                return
            self.abrir_demanda(chave)
            return "break"

        tabela.bind("<Motion>", mover)
        tabela.bind("<Leave>", lambda _: tabela.configure(cursor=""))
        tabela.bind("<Button-1>", abrir, add="+" if adicionar else None)

    def abrir_demanda(self, chave):
        url = str(self.configuracao.get("url", "")).strip().rstrip("/")
        if not url:
            messagebox.showerror("Abrir demanda", "Salve a URL do Jira na configuração.")
            return
        try:
            if not webbrowser.open(f"{url}/browse/{chave}"):
                messagebox.showerror("Abrir demanda", "Não foi possível abrir o navegador.")
        except webbrowser.Error as erro:
            messagebox.showerror("Abrir demanda", str(erro))

    def alternar_todos(self):
        if not self.lote_preview or self.executando:
            return
        self.selecionados = ({linha[0] for linha in self.lote_preview[1] if linha[-1] == "novo"}
                             if self.marcar_todos.get() else set())
        self.atualizar_selecao()

    def atualizar_selecao(self):
        if not self.lote_preview:
            return
        linhas = self.lote_preview[1]
        novos = {linha[0] for linha in linhas if linha[-1] == "novo"}
        for ordem in self._marcados_exibidos ^ self.selecionados:
            self.prev_tabela.set(str(ordem), "marcado", "[x]" if ordem in self.selecionados else "[ ]")
        self._marcados_exibidos = set(self.selecionados)
        self.marcar_todos.set(bool(novos) and self.selecionados == novos)
        self.checkbox_todos.configure(state="normal" if novos else "disabled")
        pode_enviar = bool(self.selecionados) and not any(linha[-1] == "incerto" for linha in linhas)
        self.enviar_botao.configure(state="normal" if pode_enviar else "disabled")

    def executar_em_uma_tarefa(self, tarefa, concluir):
        if self.executando:
            return
        self.executando = True
        self.enviar_botao.configure(state="disabled")
        self.checkbox_todos.configure(state="disabled")
        self.resumo.configure(text="Operação em andamento…")
        self.registrar_log("Operação iniciada.")
        resultados = queue.Queue()
        def executar():
            saida = SaidaLog(self.mensagens_log)
            try:
                with redirect_stdout(saida), redirect_stderr(saida):
                    resultado = tarefa()
                resultados.put((True, resultado))
            except Exception as erro:
                resultados.put((False, str(erro)))
            finally:
                saida.flush()
        def verificar():
            try:
                sucesso, resultado = resultados.get_nowait()
            except queue.Empty:
                self.after(150, verificar)
                return
            self.executando = False
            if sucesso:
                self.registrar_log("Operação concluída.")
                concluir(resultado)
            else:
                self.registrar_log(f"Erro: {resultado}")
                self.resumo.configure(text="Operação interrompida.")
                messagebox.showerror("Operação", resultado)
                self.carregar_salvo()
        threading.Thread(target=executar, daemon=True).start()
        self.after(150, verificar)

    def buscar_gui(self):
        if self.executando:
            return
        try:
            config = self.config_salva()
            evolutivas, inicio, fim = self.evolutivas.get(), self.inicio_busca.get(), self.fim_busca.get()
            separar = self.separar.get()
            from .time_status import consultar_demanda
            acao = "Substituir" if (PASTA / "jira.xlsx").exists() else "Criar"
            filtro = "Filtro do usuário ativo." if separar else "Sem separação por usuário."
            substituir = messagebox.askyesno(
                "Salvar relatório",
                f"{acao} jira.xlsx com o relatório da busca?\n{filtro}\n"
                "Se escolher Não, apenas output.xlsx será gerado.",
                default=messagebox.NO,
            )
            self.lote_preview = None
            self.executar_em_uma_tarefa(
                lambda: consultar_demanda(config, evolutivas, inicio, fim, separar, substituir),
                lambda _: self.resumo.configure(
                    text="Busca concluída. " + ("jira.xlsx atualizado." if substituir
                                               else "Relatório salvo em output.xlsx.")
                )
            )
        except (OSError, ValueError) as erro:
            messagebox.showerror("Busca", str(erro))

    def config_salva(self):
        dados = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
        if not all(dados.get(chave) for chave in ("url", "user", "password")):
            raise ValueError("Salve a configuração do Jira primeiro.")
        return dados

    def previa_gui(self):
        if self.executando:
            return
        try:
            config = self.config_salva()
            ano = int(self.ano.get())
            if not 2000 <= ano < 2100:
                raise ValueError("Informe um ano entre 2000 e 2099.")
            from . import preencher
            preencher.config = config
            preencher.anoLancamento = ano
            if not preencher.periodo_inativo_no_ano(ano) and not messagebox.askyesno(
                "Períodos inativos", f"Sem período inativo configurado para {ano}. Continuar?"
            ):
                return
            modo = self.modo.get()
            from .lote_horas import LoteHoras
            nome_modo = {"Demanda": "demanda", "Daily": "daily", "Reunião": "reuniao"}[modo]
            lote = LoteHoras(config["url"], config["user"], ano, nome_modo)
            reutilizar = True
            if lote.tem_lote():
                resposta = messagebox.askyesnocancel(
                    "Lote existente", "Reutilizar o lote salvo? Escolha Não para recalcular a partir de lancado.xlsx."
                )
                if resposta is None:
                    return
                reutilizar = resposta
            self.lote_preview = None
            def gerar():
                return preencher.revisarLote(faltante=modo != "Demanda", daily=modo == "Daily",
                                             reutilizar=reutilizar)
            self.executar_em_uma_tarefa(gerar, lambda resultado: self.exibir_previa(resultado, config, ano, modo))
        except (OSError, ValueError, TypeError) as erro:
            messagebox.showerror("Prévia", str(erro))

    def recalcular_gui(self):
        if self.executando:
            return
        try:
            config = self.config_salva()
            ano = int(self.ano.get())
            if not 2000 <= ano < 2100:
                raise ValueError("Informe um ano entre 2000 e 2099.")
            if not messagebox.askyesno(
                "Recalcular pendentes",
                f"Substituir os itens novos de demanda, daily e reunião de {ano}? "
                "Itens enviados e incertos serão preservados."
            ):
                return
            from . import preencher
            preencher.config = config
            preencher.anoLancamento = ano
            self.lote_preview = None
            self.prev_tabela.delete(*self.prev_tabela.get_children())
            def concluir(contagens):
                self.carregar_salvo()
                messagebox.showinfo("Recalcular", "\n".join(
                    f"{modo}: {quantidade} novos" for modo, quantidade in contagens.items()
                ))
            self.executar_em_uma_tarefa(preencher.recalcular_lotes, concluir)
        except (OSError, ValueError, TypeError) as erro:
            messagebox.showerror("Recalcular", str(erro))

    def exibir_previa(self, resultado, config, ano, modo):
        if self.modo.get() != modo or self.ano.get() != str(ano):
            self.carregar_salvo()
            return
        lote, linhas = resultado
        self.atualizar_avisos_ponto(config, ano)
        self.selecionados.clear()
        self._marcados_exibidos.clear()
        self.lote_preview = (lote, linhas, config, ano, modo)
        self.ver_demanda.configure(state="normal")
        self.ver_dia.configure(state="normal")
        self.prev_tabela.delete(*self.prev_tabela.get_children())
        total = 0
        for ordem, issue, data, segundos, estado in linhas:
            horas, minutos = divmod(segundos // 60, 60)
            self.prev_tabela.insert("", "end", iid=str(ordem),
                                    values=("[ ]" if estado == "novo" else "—", data, issue,
                                            f"{horas}h {minutos}m", estado))
            if estado == "novo":
                total += segundos
        horas, minutos = divmod(total // 60, 60)
        self.resumo.configure(text=f"{modo} · {ano} · Pendentes {horas}h {minutos}m")
        self.atualizar_selecao()
        if any(linha[-1] == "incerto" for linha in linhas):
            self.resumo.configure(text="Há itens incertos. Confira o Tempo e reconcilie o lote no terminal.")

    def resumo_horas(self, agrupamento):
        if not self.lote_preview or self.executando:
            return
        lote, linhas, _, ano, _ = self.lote_preview
        try:
            historico = lote.historico()
        except Exception as erro:
            messagebox.showerror("Resumo de horas", str(erro))
            return
        totais = {}
        for item in historico:
            chave = item["issue"] if agrupamento == "demanda" else item["str_date"]
            totais[chave] = totais.get(chave, 0) + int(item["time"])
        janela = tk.Toplevel(self)
        titulo = "Horas por demanda" if agrupamento == "demanda" else "Horas por dia"
        janela.title(f"{titulo} · {ano}")
        janela.geometry("620x460")
        area = ttk.Frame(janela, padding=12)
        area.pack(fill="both", expand=True)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(1, weight=1)
        ttk.Label(area, text="Totais de todos os modos e estados do histórico do ano.").grid(
            row=0, column=0, sticky="w", pady=(0, 8))
        tabela = ttk.Treeview(area, columns=("chave", "tempo"), show="headings")
        tabela.heading("chave", text="Demanda" if agrupamento == "demanda" else "Data")
        tabela.heading("tempo", text="Total")
        habilitar_ordenacao(tabela)
        if agrupamento == "demanda":
            self.habilitar_links_demanda(tabela, {"chave"})
        tabela.grid(row=1, column=0, sticky="nsew")
        barra = ttk.Scrollbar(area, command=tabela.yview)
        barra.grid(row=1, column=1, sticky="ns")
        tabela.configure(yscrollcommand=barra.set)
        cores = {"laranja": "#ffcc99", "amarelo": "#fff2a6",
                 "verde": "#c6efce", "azul": "#bdd7ee"}
        for nome, cor in cores.items():
            tabela.tag_configure(nome, background=cor, foreground="#202020")
        def ordenar(chave):
            if agrupamento == "dia":
                return datetime.strptime(chave, "%d/%b/%Y")
            return chave
        for chave in sorted(totais, key=ordenar):
            segundos = totais[chave]
            tabela.insert("", "end", values=(chave, horas_formatadas(segundos)), tags=(cor_horas(segundos),))
        legenda = ttk.Frame(area)
        legenda.grid(row=2, column=0, sticky="w", pady=10)
        for nome, texto in (("laranja", "< 5h"), ("amarelo", "5h a < 6h"),
                            ("verde", "6h a 8h15"), ("azul", "> 8h15")):
            tk.Label(legenda, text=texto, background=cores[nome], foreground="#202020",
                     padx=6, pady=3).pack(side="left", padx=2)

    def enviar_gui(self):
        if self.executando or not self.lote_preview or not self.selecionados:
            return
        lote, linhas, config, ano, modo = self.lote_preview
        escolhidas = [linha for linha in linhas if linha[0] in self.selecionados and linha[-1] == "novo"]
        if not escolhidas or any(linha[-1] == "incerto" for linha in linhas):
            return
        metodo = self.metodo_envio.get()
        destino = "Jira (worklog nativo)" if metodo == "API Jira" else "Tempo"
        if not messagebox.askyesno("Confirmar envio",
                                   f"Enviar {len(escolhidas)} item(ns) de {modo} ({ano}) via {metodo} ao {destino}?"):
            return
        from . import preencher
        preencher.config = config
        preencher.anoLancamento = ano
        def concluir(_):
            self.carregar_salvo()
            messagebox.showinfo("Envio", "Envio concluído.")
        if metodo == "API Jira":
            from .envio_api import enviar_lote_api
            tarefa = lambda: enviar_lote_api(config, lote, escolhidas)
        else:
            tarefa = lambda: preencher.enviar_lote(lote, escolhidas)
        self.executar_em_uma_tarefa(tarefa, concluir)

    def criar_config(self):
        from .distribuicao import LIMITES_PADRAO
        area = self.config_tab
        area.columnconfigure(1, weight=1)
        area.rowconfigure(5, weight=1)
        for linha, (chave, titulo) in enumerate(
            [("url", "URL do Jira"), ("user", "Usuário"), ("password", "Senha")]
        ):
            ttk.Label(area, text=titulo).grid(row=linha, column=0, sticky="w", pady=5)
            valor = tk.StringVar()
            self.campos[chave] = valor
            ttk.Entry(area, textvariable=valor, show="*" if chave == "password" else "").grid(
                row=linha, column=1, sticky="ew", padx=10, pady=5
            )
        quadro_limites = ttk.LabelFrame(area, text="Limites de lançamento", padding=8)
        quadro_limites.grid(row=3, column=0, columnspan=2, sticky="ew", pady=8)
        self.campos_limites = {}
        for i, (chave, titulo) in enumerate((
            ("dailyMinMinutos", "Daily mín. (min)"), ("dailyMaxMinutos", "Daily máx. (min)"),
            ("dailyPreferidoMin", "Preferido mín. (min)"),
            ("dailyPreferidoMax", "Preferido máx. (min)"), ("demandaHoras", "Demanda (h)")
        )):
            ttk.Label(quadro_limites, text=titulo).grid(row=0, column=i, sticky="w", padx=5)
            valor = tk.StringVar(value=str(LIMITES_PADRAO[chave]))
            self.campos_limites[chave] = valor
            ttk.Entry(quadro_limites, textvariable=valor, width=8).grid(
                row=1, column=i, sticky="w", padx=5)
        self.exceder_desenvolvimento = tk.BooleanVar(value=True)
        ttk.Checkbutton(quadro_limites, text="Permitir teto maior se Desenvolvimento durar mais",
                        variable=self.exceder_desenvolvimento).grid(row=2, column=0, columnspan=5, sticky="w")
        ttk.Label(area, text="Férias e feriados").grid(row=4, column=0, columnspan=2, sticky="w", pady=(14, 4))
        painel = ttk.Frame(area)
        painel.grid(row=5, column=0, columnspan=2, sticky="nsew")
        painel.columnconfigure(0, weight=1)
        painel.rowconfigure(0, weight=1)
        self.periodos = ttk.Treeview(painel, columns=("tipo", "inicio", "fim", "motivo"), show="headings")
        for coluna, titulo, largura in (
            ("tipo", "Tipo", 130), ("inicio", "Início", 110),
            ("fim", "Fim", 110), ("motivo", "Motivo", 230)
        ):
            self.periodos.heading(coluna, text=titulo)
            self.periodos.column(coluna, width=largura)
        habilitar_ordenacao(self.periodos)
        self.periodos.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(painel, orient="vertical", command=self.periodos.yview)
        barra.grid(row=0, column=1, sticky="ns")
        self.periodos.configure(yscrollcommand=barra.set)
        self.periodos.bind("<Double-1>", lambda event: self.editar_periodo())
        acoes = ttk.Frame(painel)
        acoes.grid(row=1, column=0, sticky="w", pady=6)
        ttk.Button(acoes, text="Adicionar", command=lambda: self.editar_periodo(novo=True)).pack(side="left", padx=3)
        ttk.Button(acoes, text="Editar", command=self.editar_periodo).pack(side="left", padx=3)
        ttk.Button(acoes, text="Remover", command=self.remover_periodo).pack(side="left", padx=3)
        self.registros_periodos = {}
        botoes = ttk.Frame(area)
        botoes.grid(row=6, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(botoes, text="Recarregar", command=self.carregar_config).pack(side="left", padx=4)
        ttk.Button(botoes, text="Salvar config.json", command=self.salvar_config).pack(side="left", padx=4)

    def carregar_config(self):
        try:
            dados = json.loads(CONFIG.read_text(encoding="utf-8-sig")) if CONFIG.exists() else {}
            if not isinstance(dados, dict):
                raise ValueError("A configuração deve ser um objeto JSON.")
            self.configuracao = dados
            for chave, campo in self.campos.items():
                campo.set(dados.get(chave, ""))
            from .distribuicao import validar_limites
            limites = validar_limites(dados.get("limites"))
            for chave, campo in self.campos_limites.items():
                campo.set(str(limites[chave]))
            self.exceder_desenvolvimento.set(limites["excederSeDesenvolvimento"])
            self.periodos.delete(*self.periodos.get_children())
            self.registros_periodos.clear()
            for chave in ("periodoInativo", "periodoInativoFixo"):
                for item in dados.get(chave, []):
                    self.inserir_periodo(chave, dict(item))
        except (OSError, ValueError) as erro:
            messagebox.showerror("Configuração", str(erro))

    def salvar_config(self):
        try:
            dados = dict(self.configuracao)
            dados.update({chave: campo.get() for chave, campo in self.campos.items()})
            from .distribuicao import validar_limites
            dados["limites"] = validar_limites({
                **{chave: campo.get() for chave, campo in self.campos_limites.items()},
                "excederSeDesenvolvimento": self.exceder_desenvolvimento.get(),
            })
            for chave in ("periodoInativo", "periodoInativoFixo"):
                dados[chave] = [
                    item for tipo, item in self.registros_periodos.values() if tipo == chave
                ]
            if not all(dados[chave].strip() for chave in self.campos):
                raise ValueError("Preencha URL, usuário e senha.")
            CONFIG.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.configuracao = dados
            self.carregar_salvo()
            messagebox.showinfo("Configuração", "config.json salvo.")
        except (OSError, ValueError) as erro:
            messagebox.showerror("Configuração", str(erro))

    def inserir_periodo(self, chave, item):
        fixo = chave == "periodoInativoFixo"
        inicio = item.get("data", item.get("inicio", "")) if fixo else item.get("inicio", "")
        fim = item.get("fim", "")
        identificador = self.periodos.insert(
            "", "end", values=("Fixo anual" if fixo else "Data ou período", inicio, fim, item.get("motivo", ""))
        )
        self.registros_periodos[identificador] = (chave, item)

    def editar_periodo(self, novo=False):
        selecionado = self.periodos.selection()
        if not novo and not selecionado:
            return
        identificador = None if novo else selecionado[0]
        chave, item = self.registros_periodos[identificador] if identificador else ("periodoInativo", {})
        janela = tk.Toplevel(self)
        janela.title("Editar período" if identificador else "Adicionar período")
        janela.transient(self)
        janela.grab_set()
        quadro = ttk.Frame(janela, padding=16)
        quadro.pack(fill="both", expand=True)
        fixo = tk.BooleanVar(value=chave == "periodoInativoFixo")
        inicio = tk.StringVar(value=item.get("data", item.get("inicio", "")))
        fim = tk.StringVar(value=item.get("fim", ""))
        motivo = tk.StringVar(value=item.get("motivo", ""))
        dica = ttk.Label(quadro)
        def atualizar_campos():
            dica.configure(text="DD/MM" if fixo.get() else "DD/MM/AAAA")
            campo_fim.configure(state="disabled" if fixo.get() else "normal")
        ttk.Checkbutton(quadro, text="Repetir todos os anos", variable=fixo,
                        command=atualizar_campos).grid(row=0, columnspan=2, sticky="w", pady=5)
        ttk.Label(quadro, text="Início").grid(row=1, column=0, sticky="w")
        ttk.Entry(quadro, textvariable=inicio).grid(row=1, column=1, sticky="ew")
        dica.grid(row=2, column=1, sticky="w")
        ttk.Label(quadro, text="Fim (opcional)").grid(row=3, column=0, sticky="w")
        campo_fim = ttk.Entry(quadro, textvariable=fim)
        campo_fim.grid(row=3, column=1, sticky="ew")
        ttk.Label(quadro, text="Motivo").grid(row=4, column=0, sticky="w")
        ttk.Entry(quadro, textvariable=motivo).grid(row=4, column=1, sticky="ew")
        atualizar_campos()
        def salvar():
            try:
                formato = "%d/%m" if fixo.get() else "%d/%m/%Y"
                data_inicio = datetime.strptime(inicio.get().strip(), formato)
                if not fixo.get() and fim.get().strip():
                    if datetime.strptime(fim.get().strip(), formato) < data_inicio:
                        raise ValueError("O fim deve ser igual ou posterior ao início.")
                atualizado = dict(item)
                for campo in ("data", "inicio", "fim", "motivo"):
                    atualizado.pop(campo, None)
                atualizado["data" if fixo.get() else "inicio"] = inicio.get().strip()
                if not fixo.get() and fim.get().strip():
                    atualizado["fim"] = fim.get().strip()
                atualizado["motivo"] = motivo.get().strip()
                tipo = "periodoInativoFixo" if fixo.get() else "periodoInativo"
                if identificador:
                    self.periodos.delete(identificador)
                    del self.registros_periodos[identificador]
                self.inserir_periodo(tipo, atualizado)
                janela.destroy()
            except ValueError as erro:
                messagebox.showerror("Data inválida", str(erro), parent=janela)
        ttk.Button(quadro, text="Confirmar", command=salvar).grid(row=5, column=1, sticky="e", pady=10)

    def remover_periodo(self):
        selecionado = self.periodos.selection()
        if selecionado and messagebox.askyesno("Férias e feriados", "Remover o item selecionado?"):
            self.periodos.delete(selecionado[0])
            del self.registros_periodos[selecionado[0]]

    def criar_dados(self):
        area = self.dados_tab
        area.columnconfigure(0, weight=1)
        area.rowconfigure(1, weight=1)
        barra = ttk.Frame(area)
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(barra, text="Abrir arquivo", command=self.escolher_arquivo).pack(side="left", padx=3)
        ttk.Button(barra, text="Importar horas lançadas", command=self.importar_lancado_gui).pack(side="left", padx=3)
        ttk.Button(barra, text="Pontos", command=self.exibir_pontos).pack(side="left", padx=3)
        ttk.Button(barra, text="Importar pontos (PDF)", command=self.importar_pontos_gui).pack(side="left", padx=3)
        for nome in ("jira.xlsx", "lancado.xlsx", "lancamentos.sqlite3"):
            ttk.Button(barra, text=nome, command=lambda n=nome: self.abrir_dados(PASTA / n)).pack(side="left", padx=3)
        self.tabela = ttk.Treeview(area, show="headings")
        self.tabela.grid(row=1, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(area, orient="vertical", command=self.tabela.yview)
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(area, orient="horizontal", command=self.tabela.xview)
        horizontal.grid(row=2, column=0, sticky="ew")
        self.tabela.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.status = ttk.Label(area, text="Selecione um arquivo para visualizar.")
        self.status.grid(row=3, column=0, sticky="w", pady=8)

    def escolher_arquivo(self):
        caminho = filedialog.askopenfilename(
            initialdir=PASTA,
            filetypes=[("Planilhas e histórico", "*.xlsx *.csv *.sqlite3"), ("Todos", "*.*")],
        )
        if caminho:
            self.abrir_dados(Path(caminho))

    def importar_lancado_gui(self):
        caminho = filedialog.askopenfilename(
            title="Selecionar planilha de horas lançadas",
            filetypes=[("Planilhas Excel", "*.xlsx")],
        )
        if not caminho:
            return
        try:
            from .importacao import ler_lancado, registros_lancados
            from .lote_horas import LoteHoras

            config = self.config_salva()
            registros = registros_lancados(ler_lancado(caminho))
            if not registros:
                raise ValueError("A planilha não contém registros.")
            if not messagebox.askyesno(
                "Importar horas lançadas",
                f"Importar {len(registros)} registro(s) como enviados no histórico local?"
            ):
                return
            lote = LoteHoras(config["url"], config["user"], registros[0]["ano"], "importacao")
            inseridos = lote.importar_historico(registros)
            self.registrar_log(f"Importação concluída: {inseridos} novos registros.")
            messagebox.showinfo(
                "Importação concluída",
                f"{inseridos} registro(s) importado(s). "
                f"{len(registros) - inseridos} já constavam no histórico."
            )
            self.abrir_dados(PASTA / "lancamentos.sqlite3")
        except (OSError, ValueError, TypeError, sqlite3.Error) as erro:
            messagebox.showerror("Importação", str(erro))

    def abrir_dados(self, caminho):
        try:
            if not caminho.is_file():
                raise FileNotFoundError(f"Arquivo não encontrado: {caminho}")
            if caminho.suffix.lower() == ".sqlite3":
                with closing(sqlite3.connect(caminho.resolve().as_uri() + "?mode=ro", uri=True)) as banco:
                    dados = pd.read_sql_query("SELECT * FROM lancamentos ORDER BY ano, data, modo, ordem", banco)
            elif caminho.suffix.lower() == ".csv":
                dados = pd.read_csv(caminho)
            else:
                dados = pd.read_excel(caminho, engine="openpyxl")
            self.mostrar_dados(dados, caminho.name)
        except Exception as erro:
            messagebox.showerror("Leitura de dados", str(erro))

    def mostrar_dados(self, dados, nome):
        self.tabela.delete(*self.tabela.get_children())
        colunas = [str(i) for i in range(len(dados.columns))]
        self.tabela.configure(columns=colunas)
        for identificador, titulo in zip(colunas, dados.columns):
            self.tabela.heading(identificador, text=str(titulo))
            self.tabela.column(identificador, width=125, minwidth=70, stretch=False)
        habilitar_ordenacao(self.tabela)
        self.habilitar_links_demanda(
            self.tabela, {identificador for identificador, titulo in zip(colunas, dados.columns)
                          if coluna_demanda(titulo)}
        )
        for linha in dados.head(10000).itertuples(index=False, name=None):
            self.tabela.insert("", "end", values=["" if pd.isna(v) else str(v) for v in linha])
        self.status.configure(text=f"{nome} · {min(len(dados), 10000)} de {len(dados)} registros")

    def importar_pontos_gui(self):
        arquivos = filedialog.askopenfilenames(
            title="Selecionar folhas de ponto", filetypes=[("Folhas de ponto PDF", "*.pdf")]
        )
        if not arquivos:
            return
        from .pontos import ler_pontos

        try:
            pasta = PASTA / "pontos"
            fontes = [Path(arquivo).resolve() for arquivo in arquivos]
            nomes = [fonte.name.casefold() for fonte in fontes]
            if len(set(nomes)) != len(nomes):
                raise ValueError("Selecione arquivos com nomes diferentes.")
            # Valida as folhas antes de alterar a pasta usada pelo projeto.
            with tempfile.TemporaryDirectory() as temporaria:
                for fonte in fontes:
                    shutil.copy2(fonte, Path(temporaria) / fonte.name)
                ler_pontos(temporaria)
            destinos = [(fonte, pasta / fonte.name) for fonte in fontes
                        if fonte != (pasta / fonte.name).resolve()]
            existentes = [destino.name for _, destino in destinos if destino.exists()]
            if existentes and not messagebox.askyesno(
                "Importar pontos", "Substituir os PDFs existentes?\n" + "\n".join(existentes)
            ):
                return
            pasta.mkdir(parents=True, exist_ok=True)
            for fonte, destino in destinos:
                shutil.copy2(fonte, destino)
            self._cache_pontos = None
            self.registrar_log(f"Pontos importados: {len(destinos)} PDF(s).")
            self.exibir_pontos()
        except Exception as erro:
            messagebox.showerror("Importar pontos", str(erro))

    def exibir_pontos(self):
        from .pontos import ler_pontos

        try:
            registros = ler_pontos(PASTA / "pontos")
            if registros is None:
                raise ValueError("Nenhum PDF encontrado na pasta pontos.")
            linhas = []
            for item in registros:
                batidas = item["batidas"]
                horarios = (batidas + [""] * 4)[:4]
                horas, minutos = divmod(item["segundos"] // 60, 60)
                linhas.append({
                    "Data": item["data"].strftime("%d/%m/%Y"),
                    "Entrada 1": horarios[0], "Saída 1": horarios[1],
                    "Entrada 2": horarios[2], "Saída 2": horarios[3],
                    "Batidas adicionais": ", ".join(batidas[4:]),
                    "Total do dia": f"{horas:02d}:{minutos:02d}",
                    "Ajustado": "Sim" if item["ajustado"] else "",
                    "Divergência": "; ".join(
                        f"{nome}: {seg // 3600:02d}:{seg % 3600 // 60:02d}"
                        for nome, seg in item["fontes"]
                    ) if item["divergente"] else "",
                })
            self.mostrar_dados(pd.DataFrame(linhas), "Folhas de ponto")
            self.tabela.tag_configure("ponto_divergente", background="#ffc7c7", foreground="#8b0000")
            for linha, item in zip(self.tabela.get_children(), registros):
                if item["divergente"]:
                    self.tabela.item(linha, tags=("ponto_divergente",))
        except Exception as erro:
            messagebox.showerror("Folhas de ponto", str(erro))


if __name__ == "__main__":
    os.chdir(PASTA)
    Aplicativo().mainloop()
