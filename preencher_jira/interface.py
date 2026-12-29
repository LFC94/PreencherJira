import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime

import pandas as pd


PASTA = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
         else Path(__file__).resolve().parent.parent)
CONFIG = PASTA / "config.json"


class Aplicativo(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Preencher Jira")
        self.geometry("1050x680")
        self.minsize(760, 480)
        self.configuracao = {}
        self.campos = {}
        self.abas = ttk.Notebook(self)
        self.abas.pack(fill="both", expand=True, padx=12, pady=12)
        self.config_tab = ttk.Frame(self.abas, padding=14)
        self.dados_tab = ttk.Frame(self.abas, padding=14)
        self.abas.add(self.config_tab, text="Configuração")
        self.abas.add(self.dados_tab, text="Dados")
        self.criar_config()
        self.criar_dados()
        self.carregar_config()

    def criar_config(self):
        area = self.config_tab
        area.columnconfigure(1, weight=1)
        area.rowconfigure(4, weight=1)
        for linha, (chave, titulo) in enumerate(
            [("url", "URL do Jira"), ("user", "Usuário"), ("password", "Senha")]
        ):
            ttk.Label(area, text=titulo).grid(row=linha, column=0, sticky="w", pady=5)
            valor = tk.StringVar()
            self.campos[chave] = valor
            ttk.Entry(area, textvariable=valor, show="*" if chave == "password" else "").grid(
                row=linha, column=1, sticky="ew", padx=10, pady=5
            )
        ttk.Label(area, text="Férias e feriados").grid(row=3, column=0, columnspan=2, sticky="w", pady=(14, 4))
        painel = ttk.Frame(area)
        painel.grid(row=4, column=0, columnspan=2, sticky="nsew")
        painel.columnconfigure(0, weight=1)
        painel.rowconfigure(0, weight=1)
        self.periodos = ttk.Treeview(painel, columns=("tipo", "inicio", "fim", "motivo"), show="headings")
        for coluna, titulo, largura in (
            ("tipo", "Tipo", 130), ("inicio", "Início", 110),
            ("fim", "Fim", 110), ("motivo", "Motivo", 230)
        ):
            self.periodos.heading(coluna, text=titulo)
            self.periodos.column(coluna, width=largura)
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
        botoes.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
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
            for chave in ("periodoInativo", "periodoInativoFixo"):
                dados[chave] = [
                    item for tipo, item in self.registros_periodos.values() if tipo == chave
                ]
            if not all(dados[chave].strip() for chave in self.campos):
                raise ValueError("Preencha URL, usuário e senha.")
            CONFIG.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.configuracao = dados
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
            self.tabela.delete(*self.tabela.get_children())
            colunas = [str(i) for i in range(len(dados.columns))]
            self.tabela.configure(columns=colunas)
            for identificador, nome in zip(colunas, dados.columns):
                self.tabela.heading(identificador, text=str(nome))
                self.tabela.column(identificador, width=150, minwidth=70, stretch=False)
            for linha in dados.head(10000).itertuples(index=False, name=None):
                self.tabela.insert("", "end", values=["" if pd.isna(v) else str(v) for v in linha])
            self.status.configure(text=f"{caminho.name} · {min(len(dados), 10000)} de {len(dados)} registros")
        except Exception as erro:
            messagebox.showerror("Leitura de dados", str(erro))


if __name__ == "__main__":
    os.chdir(PASTA)
    Aplicativo().mainloop()
