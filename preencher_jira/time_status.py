import json
from datetime import datetime, time, timedelta

import pandas as pd
from jiraone import LOGIN, PROJECT, USER, endpoint, file_reader
from jiraone.module import time_in_status

from .transicoes import esta_fechada
from .uteis import confirmacao, inputText


def adicionar_inicio_periodo(arquivo, inicio, fim):
    """Acrescenta uma referência sintética para demandas que atravessam o início."""
    if not {"Issue Key", "Created", "Field Type", "Field", "To String"}.issubset(arquivo.columns):
        return arquivo
    limite = pd.Timestamp(inicio)
    fim_exclusivo = pd.Timestamp(fim) + pd.Timedelta(days=1)
    marcadores = []
    for _, grupo in arquivo.groupby("Issue Key", sort=False):
        grupo = grupo.sort_values("Created", kind="stable")
        if grupo["Created"].min() >= limite:
            continue
        campos = grupo["Field"].astype(str).str.strip().str.casefold()
        tipos = grupo["Field Type"].astype(str).str.strip().str.casefold()
        if campos.eq("inicio_periodo").any():
            continue
        status = grupo.loc[campos.eq("status") & tipos.eq("jira")]
        no_periodo = status.loc[(status["Created"] >= limite) & (
            status["Created"] < fim_exclusivo)]
        if no_periodo.empty:
            continue
        anteriores = status.loc[status["Created"] < limite]
        estado = (anteriores.iloc[-1]["To String"] if not anteriores.empty
                  else no_periodo.iloc[0].get("From String"))
        if pd.notna(estado) and esta_fechada(estado):
            continue
        linha = {coluna: None for coluna in arquivo.columns}
        linha.update({"Issue Key": grupo.iloc[0]["Issue Key"],
                      "Summary": grupo.iloc[0].get("Summary"),
                      "Author": "Sistema (início do período)", "Created": limite,
                      "Field Type": "jira", "Field": "inicio_periodo",
                      "To String": estado, "Fim Período": fim_exclusivo})
        marcadores.append(linha)
    if not marcadores:
        return arquivo
    return pd.concat([pd.DataFrame(marcadores), arquivo], ignore_index=True)


def adicionar_fim_periodo(arquivo, inicio, fim):
    """Marca o fim do período quando a demanda ainda estava aberta nessa data."""
    if not {"Issue Key", "Created", "Field Type", "Field", "To String"}.issubset(arquivo.columns):
        return arquivo
    limite = pd.Timestamp(inicio)
    fim_exclusivo = pd.Timestamp(fim) + pd.Timedelta(days=1)
    marcadores = []
    for _, grupo in arquivo.groupby("Issue Key", sort=False):
        grupo = grupo.sort_values("Created", kind="stable")
        campos = grupo["Field"].astype(str).str.strip().str.casefold()
        tipos = grupo["Field Type"].astype(str).str.strip().str.casefold()
        if campos.eq("fim_periodo").any():
            continue
        status = grupo.loc[campos.eq("status") & tipos.eq("jira")]
        no_periodo = status.loc[(status["Created"] >= limite) & (
            status["Created"] < fim_exclusivo)]
        if no_periodo.empty or esta_fechada(no_periodo.iloc[-1]["To String"]):
            continue
        ultimo = no_periodo.iloc[-1]
        linha = {coluna: None for coluna in arquivo.columns}
        linha.update({"Issue Key": ultimo["Issue Key"], "Summary": ultimo.get("Summary"),
                      "Author": "Sistema (fim do período)", "Created": fim_exclusivo - pd.Timedelta(seconds=1),
                      "Field Type": "jira", "Field": "fim_periodo", "To String": "Closed"})
        marcadores.append(linha)
    if not marcadores:
        return arquivo
    return pd.concat([arquivo, pd.DataFrame(marcadores)], ignore_index=True)


def exportar_jira_excel(arquivo_csv, destino="jira.xlsx", usuario=None, periodo=None):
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
    if periodo is not None:
        arquivo = adicionar_inicio_periodo(arquivo, *periodo)
        arquivo = adicionar_fim_periodo(arquivo, *periodo)
        arquivo["Início Período"] = pd.Timestamp(periodo[0])
        arquivo["Fim Período"] = pd.Timestamp(
            periodo[1]) + pd.Timedelta(days=1)
    arquivo = arquivo.sort_values(
        "Created", kind="stable").reset_index(drop=True)
    arquivo.to_excel(destino, index=False, engine="openpyxl")
    return arquivo


def consultar_demanda(config, evolutivas, dataInicial, dataFinal, separar=False,
                      substituir_jira=False):
    import shutil
    import tempfile
    from datetime import date, timedelta
    from pathlib import Path

    inicio, fim = date.fromisoformat(
        dataInicial), date.fromisoformat(dataFinal)
    if inicio > fim:
        raise ValueError("A data final deve ser igual ou posterior à inicial.")
    evolutivas = [item.strip()
                  for item in evolutivas.split(",") if item.strip()]
    if any(not item.isascii() or not item.isdigit() for item in evolutivas):
        raise ValueError("Informe evolutivas numéricas separadas por vírgula.")
    equipes = ", ".join(
        f'"Evolutiva {item}"' for item in dict.fromkeys(evolutivas))
    usuario_jql = json.dumps(str(config["user"]).strip(), ensure_ascii=False)
    desenvolvedor = f'"Desenvolvedor" in ({usuario_jql})'
    filtro_equipe = f'"Equipe de atendimento" in ({equipes}) OR ' if equipes else ""
    filtro_origem = f"({filtro_equipe}{desenvolvedor})"
    if separar and equipes:
        equipe_com_autor = (f'("Equipe de atendimento" in ({equipes}) '
                            f'AND status CHANGED BY {usuario_jql})')
        filtro_origem = f"({equipe_com_autor} OR {desenvolvedor})"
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
    # Inclui demandas anteriores ao período com atualização desde a data inicial.
    fim_exclusivo = (fim + timedelta(days=1)).isoformat()
    periodo = f'created < "{fim_exclusivo}" AND updated >= "{dataInicial}"  AND updated < "{fim_exclusivo}"'
    key = {"jql": f'{filtro_origem} AND {periodo} ORDER BY created DESC, updated DESC'}
    print(f"consulta: {key.get("jql")}")

    from time import perf_counter

    inicio_busca = perf_counter()
    time_in_status(PROJECT, key, file_reader, pprint=True, is_printable=False,
                   output_format="csv", report_folder="STATUSPAGE",
                   login=LOGIN)
    print(
        f"Histórico pelo fluxo padrão concluído em {perf_counter() - inicio_busca:.1f}s.")

    print("".center(50, "_"))
    print("".center(50, "_"))
    print("".center(50, "_"))

    dados = exportar_jira_excel(
        'STATUSPAGE/time_status.csv', 'output.xlsx', periodo=(inicio, fim)
    )
    print(f"output.xlsx gerado: {dados['Issue Key'].nunique()} demandas"
          + (" · filtro do usuário ativo." if separar else " · sem separação por usuário."))
    if substituir_jira:
        destino = Path("jira.xlsx")
        # A troca ocorre somente após a exportação completa.
        with tempfile.NamedTemporaryFile(dir=destino.resolve().parent, suffix=".xlsx", delete=False) as temporario:
            caminho_temporario = Path(temporario.name)
        try:
            shutil.copyfile("output.xlsx", caminho_temporario)
            caminho_temporario.replace(destino)
        finally:
            caminho_temporario.unlink(missing_ok=True)
        print("jira.xlsx atualizado com o relatório da busca.")


def buscarDemanda():
    with open("config.json", encoding="utf-8-sig") as arquivo:
        config = json.load(arquivo)
    evolutivas = inputText(
        "Quais evolutivas? Separe por vírgula ou deixe vazio")
    inicio = inputText("Data inicial (AAAA-MM-DD)")
    fim = inputText("Data final (AAAA-MM-DD)")
    separar = confirmacao("Deseja separar as demandas pelo usuário?")
    substituir = confirmar_substituicao()
    consultar_demanda(config, evolutivas, inicio, fim,
                      separar, substituir)


def confirmar_substituicao():
    from pathlib import Path

    acao = "Substituir" if Path("jira.xlsx").exists() else "Criar"
    return confirmacao(f"{acao} jira.xlsx com o relatório da busca? (Não mantém apenas output.xlsx)",
                       default=False)
