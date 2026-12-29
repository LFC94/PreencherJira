from datetime import datetime

import pandas as pd


def ler_lancado(caminho):
    tabela = pd.read_excel(caminho, engine="openpyxl")
    colunas = {str(coluna).strip().casefold(): coluna for coluna in tabela.columns}
    nomes = ("questão-chave", "data de trabalho", "horas")
    if any(nome not in colunas for nome in nomes):
        raise ValueError("A planilha precisa das colunas Questão-chave, data de Trabalho e Horas.")
    tabela = tabela[[colunas[nome] for nome in nomes]].copy()
    tabela.columns = ["Questão-chave", "data de Trabalho", "Horas"]
    tabela = tabela.dropna(how="all")
    tabela["data de Trabalho"] = pd.to_datetime(tabela["data de Trabalho"], format="mixed", dayfirst=True, errors="raise")
    tabela["Horas"] = pd.to_numeric(tabela["Horas"].astype(str).str.replace(",", ".", regex=False), errors="raise")
    if (tabela.isna().any().any() or (tabela["Horas"] <= 0).any()
            or (tabela["Horas"] > 24).any()):
        raise ValueError("Todas as linhas precisam de demanda, data e horas entre 0 e 24.")
    tabela["Questão-chave"] = tabela["Questão-chave"].astype(str).str.strip()
    if tabela["Questão-chave"].eq("").any():
        raise ValueError("Há demandas vazias na planilha.")
    return tabela.drop_duplicates().reset_index(drop=True)


def registros_lancados(tabela):
    return [
        {"issue": issue, "str_date": data.strftime("%d/%b/%Y"), "time": round(float(horas) * 60) * 60,
         "ano": data.year}
        for issue, data, horas in tabela.itertuples(index=False, name=None)
    ]
