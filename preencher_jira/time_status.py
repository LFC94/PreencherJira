import json

import pandas as pd
from jiraone import LOGIN, PROJECT, USER, endpoint, file_reader
from jiraone.module import time_in_status

from .uteis import confirmacao, inputText


def exportar_jira_excel(arquivo_csv, destino="jira.xlsx", usuario=None):
    """Converte o CSV do relatório para o formato consumido por preencher.py."""
    arquivo = pd.read_csv(arquivo_csv)
    colunas = {"Issue Key", "Created"}
    ausentes = colunas - set(arquivo.columns)
    if ausentes:
        nomes = ", ".join(sorted(ausentes))
        raise ValueError(f"CSV sem as colunas obrigatórias: {nomes}")

    if usuario is not None and "Author" not in arquivo.columns:
        raise ValueError("CSV sem a coluna obrigatória para separação: Author")

    if usuario is not None:
        demandas_do_usuario = arquivo.loc[
            arquivo["Author"].eq(usuario), "Issue Key"
        ].dropna().unique()
        arquivo = arquivo[arquivo["Issue Key"].isin(demandas_do_usuario)]

    arquivo = arquivo.copy()
    arquivo["Created"] = pd.to_datetime(
        arquivo["Created"], errors="raise", utc=True, format="mixed"
    ).dt.tz_convert(None)
    arquivo = arquivo.sort_values("Created", kind="stable").reset_index(drop=True)
    arquivo.to_excel(destino, index=False, engine="openpyxl")
    return arquivo


def consultar_demanda(config, evolutivas, dataInicial, dataFinal, separar=False):
    from datetime import date

    inicio, fim = date.fromisoformat(dataInicial), date.fromisoformat(dataFinal)
    if inicio > fim:
        raise ValueError("A data final deve ser igual ou posterior à inicial.")
    evolutivas = [item.strip() for item in evolutivas.split(",") if item.strip()]
    if not evolutivas or any(not item.isascii() or not item.isdigit() for item in evolutivas):
        raise ValueError("Informe evolutivas numéricas separadas por vírgula.")
    equipes = ", ".join(f'"Evolutiva {item}"' for item in dict.fromkeys(evolutivas))
    LOGIN.api = False
    LOGIN(**{
        "user": config['user'],
        "password": config['password'],
        "url": config['url'],
    }
    )

    # count_start_at = 0
    # validate = LOGIN.get(endpoint.myself())
    # print(validate)
    # extract = LOGIN.get(endpoint.search_users(count_start_at))
    # print(endpoint.search_users(count_start_at))
    # print(extract)

    # key = ["COM-12", "COM-14"]
    # key = "COM-12"  # as a string
    # key = "COM-12,COM-14" # a string separated by comma
    # key = 10034 # an integer denoting the issueid
    # key = ["COM-12", "COM-114", "TPS-14", 10024] # a list of issue keys or issue ids
    # # a dict using JQL
    # name = config['user']
    # key = {
    #     "jql": 'updated >= 2022-01-01 AND updated <= 2022-12-31 AND author in ("'+name+'") ORDER BY updated DESC'}

    print("".center(50, "_"))
    print(" Buscar as demandas ".center(50, "-"))
    key = {
        "jql": f'"Equipe de atendimento" in ({equipes}) AND created >= {dataInicial} AND created <= {dataFinal} ORDER BY created DESC, updated DESC'}

    time_in_status(PROJECT, key, file_reader, pprint=True, is_printable=False,
                            output_format="csv", report_folder="STATUSPAGE",
                            login=LOGIN)

    print("".center(50, "_"))
    print("".center(50, "_"))
    print("".center(50, "_"))

    if separar:
        dados = exportar_jira_excel(
            'STATUSPAGE/time_status.csv', 'output.xlsx', config['user']
        )
        print(f"Arquivo filtrado gerado em output.xlsx: {dados['Issue Key'].nunique()} demandas")
    else:
        dados = exportar_jira_excel('STATUSPAGE/time_status.csv', 'jira.xlsx')
        print(f"Arquivo jira.xlsx gerado: {dados['Issue Key'].nunique()} demandas")


def buscarDemanda():
    with open("config.json", encoding="utf-8-sig") as arquivo:
        config = json.load(arquivo)
    evolutivas = inputText("Quais evolutivas? Separe por vírgula (ex.: 1, 2, 3)")
    inicio = inputText("Data inicial (AAAA-MM-DD)")
    fim = inputText("Data final (AAAA-MM-DD)")
    separar = confirmacao("Deseja separar as demandas pelo usuário?")
    consultar_demanda(config, evolutivas, inicio, fim, separar)
