import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader


def ler_pontos(pasta="pontos"):
    pasta = Path(pasta)
    arquivos = sorted(pasta.glob("*.pdf")) if pasta.is_dir() else []
    if not arquivos:
        return None
    registros = {}
    for arquivo in arquivos:
        texto = "\n".join(pagina.extract_text() or "" for pagina in PdfReader(arquivo).pages)
        encontrados = 0
        for linha in texto.splitlines():
            data = re.match(r"^\s*(\d{2}/\d{2}/\d{4})\s", linha)
            horas = re.search(r"Horas Trabalhadas\s*:\s*(\d{2}):(\d{2})", linha, re.IGNORECASE)
            if not data:
                continue
            dia = datetime.strptime(data[1], "%d/%m/%Y")
            if not horas and "--" not in linha:
                continue
            segundos = (int(horas[1]) * 60 + int(horas[2])) * 60 if horas else 0
            trecho = linha[:horas.start()] if horas else linha
            batidas = re.findall(r"\b\d{2}:\d{2}\b", trecho)
            batidas = [hora for i, hora in enumerate(batidas) if i == 0 or hora != batidas[i - 1]]
            chave = dia.strftime("%d/%b/%Y")
            encontrados += 1
            if chave in registros:
                registros[chave]["fontes"].append((arquivo.name, segundos))
                continue
            registros[chave] = {"data": dia, "segundos": segundos, "batidas": batidas,
                                "ajustado": "Inserido" in linha or "*" in trecho,
                                "fontes": [(arquivo.name, segundos)]}
        if not encontrados:
            raise ValueError(f"Não foi possível ler horas trabalhadas em {arquivo.name}.")
    for registro in registros.values():
        registro["divergente"] = len({segundos for _, segundos in registro["fontes"]}) > 1
    return sorted(registros.values(), key=lambda item: item["data"])


def ler_metas_ponto(pasta="pontos"):
    registros = ler_pontos(pasta)
    if registros is None:
        return None
    return {item["data"].strftime("%d/%b/%Y"): item["segundos"] for item in registros}


def horas_sem_cobertura(metas, caminho_banco, url, usuario, ano, config=None):
    """Compara o ponto com os registros locais de todos os modos, sem alterar o banco."""
    if metas is None:
        return []
    caminho = Path(caminho_banco)
    totais = defaultdict(lambda: defaultdict(int))
    if caminho.is_file():
        with closing(sqlite3.connect(caminho.resolve().as_uri() + "?mode=ro", uri=True)) as banco:
            try:
                linhas = banco.execute("""
                    SELECT data, modo, SUM(segundos) FROM lancamentos
                    WHERE url = ? AND usuario = ? AND ano = ?
                    GROUP BY data, modo
                """, (url.rstrip("/"), usuario, ano)).fetchall()
            except sqlite3.OperationalError as erro:
                if "no such table" not in str(erro):
                    raise
                linhas = []
        for data, modo, segundos in linhas:
            totais[data][modo] += int(segundos or 0)

    from .calendario import motivo_bloqueio

    pendencias = []
    for data, ponto in metas.items():
        dia = datetime.strptime(data, "%d/%b/%Y")
        if dia.year != ano or ponto <= 0 or (config is not None and motivo_bloqueio(dia.date(), config)):
            continue
        modos = totais[data]
        planejado = sum(modos.values())
        saldo = ponto - planejado
        if saldo > 0:
            pendencias.append({"data": dia, "ponto": ponto, "modos": dict(modos), "saldo": saldo})
    return sorted(pendencias, key=lambda item: item["data"])


def bloqueios_ponto(metas, config, ano):
    from .calendario import dias_bloqueados

    metas = metas or {}
    return [{"data": datetime.combine(dia, datetime.min.time()),
             "ponto": metas.get(dia.strftime("%d/%b/%Y"), 0),
             "modos": {}, "saldo": 0, "bloqueado": motivo}
            for dia, motivo in dias_bloqueados(ano, config)]
