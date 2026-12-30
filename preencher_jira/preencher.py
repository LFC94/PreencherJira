# selenium 4
import json
import os.path
import random
import time
import warnings
from datetime import datetime, timedelta

import pandas as pd
from selenium.webdriver.chrome.webdriver import WebDriver as ChromeDriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

from .lote_horas import LoteHoras
from .distribuicao import planejar_demandas, planejar_faltantes, tempo_desenvolvimento
from .pontos import ler_metas_ponto
from .calendario import FERIADOS_FIXOS
from .transicoes import esta_fechada, intervalos_ativos
from .uteis import confirmacao, menuTelas

config = json.load(open('config.json'))
anoLancamento = 2023

def ler_excel_jira(caminho):
    """Lê exportações do Jira sem exibir o aviso de estilo ausente do arquivo."""
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Workbook contains no default style, apply openpyxl's default",
            category=UserWarning,
            module="openpyxl.styles.stylesheet",
        )
        return pd.read_excel(caminho, engine="openpyxl")


def lancarHorasFaltante():
    abrirJiraLoga(faltante=True)


def lancarHorasDaily():
    abrirJiraLoga(faltante=True, daily=True)


def abrirJiraLoga(faltante=False, daily=False):
    lote, linhas = revisarLote(faltante, daily)
    for ordem, demanda, data, segundos, estado in linhas:
        if estado != 'incerto':
            continue
        print(
            f"Confira no Tempo o item {ordem + 1}: {demanda}, {data}, {segundos // 60} min.")
        print("Encerre outras execuções antes de reconciliar este item.")
        resposta = input(
            "Digite 'enviado' se consta no Tempo ou 'repetir' se está ausente: ").strip().lower()
        if resposta not in ('enviado', 'repetir'):
            return
        lote.atualizar(ordem, 'incerto', 'enviado' if resposta ==
                       'enviado' else 'novo')
    if any(linha[-1] == 'incerto' for linha in linhas):
        lote, linhas = revisarLote(faltante, daily, reutilizar=True)
    pendentes = [linha for linha in linhas if linha[-1] == 'novo']
    if not pendentes:
        print("Sem itens novos para enviar.")
        return
    mostrarPreview(pendentes)
    if not confirmacao("A prévia está correta. Iniciar o lançamento?", default=False):
        return

    try:
        enviar_lote(lote, linhas)
    except ValueError as erro:
        print(erro)
    except WebDriverException as erro:
        print(f"Envio interrompido ({type(erro).__name__}). Abra o lote novamente para retomar.")


def enviar_lote(lote, linhas):
    bloqueios = lote.bloqueios_prioridade(linhas)
    if bloqueios:
        data, modo = bloqueios[0]
        raise ValueError(f"Envie ou reconcilie {modo} de {data} antes deste lote.")
    service = ChromeService(ChromeDriverManager().install())
    with ChromeDriver(service=service) as driver:
        url = config['url'] + "/login.jsp?permissionViolation=true&os_destination=%2Fsecure%2FTempo.jspa&page_caps=&user_role=#/my-work/timesheet"
        driver.get(url)
        driver.find_element(
            By.ID, 'login-form-username').send_keys(config['user'])
        driver.find_element(
            By.ID, 'login-form-password').send_keys(config['password'])
        driver.find_element(By.ID, 'login-form-submit').click()
        abrirRegistro(driver, lote, linhas)


def revisarLote(faltante=False, daily=False, excel=False, reutilizar=None):
    modo = 'daily' if daily else 'reuniao' if faltante else 'demanda'
    lote = LoteHoras(config['url'], config['user'], anoLancamento, modo)
    if reutilizar is None and lote.tem_lote():
        reutilizar = confirmacao(
            "Já existe um lote salvo. Deseja reutilizar os lançamentos?",
            default=True,
        )
    if reutilizar is None:
        reutilizar = True
    historico = lote.historico()
    if not historico:
        sementes = [item for item in abrirExcelLancado()
                    if datetime.strptime(item['str_date'], "%d/%b/%Y").year == anoLancamento]
        if sementes:
            importacao = LoteHoras(config['url'], config['user'], anoLancamento, 'importacao')
            importacao.carregar(lambda: [], seed=sementes)
    historico = lote.historico(ignorar_novos_do_modo=modo if not reutilizar else None)
    def gerar():
        metas = ler_metas_ponto()
        return verificarDiasFaltante(daily, historico, metas) if faltante else abrirExcel(historico, metas)
    linhas = lote.carregar(gerar, reutilizar=reutilizar)
    for ordem, demanda, data, segundos, estado in linhas:
        horas = "%dh %dm" % hm_from_seconds(segundos)
        print(f"{ordem + 1}. {data} | {demanda} | {horas} | {estado}")
    if excel:
        pd.DataFrame(
            linhas, columns=["ordem", "issue", "str_date", "time", "estado"]
        ).to_excel("printHora.xlsx", index=False)
    return lote, linhas


def mostrarPreview(linhas):
    """Exibe exatamente os lançamentos pendentes antes de abrir o Jira."""
    total = sum(int(linha[3]) for linha in linhas)
    print("\n" + "-" * 60)
    print("PRÉVIA DOS LANÇAMENTOS QUE SERÃO ENVIADOS")
    print("-" * 60)
    for ordem, demanda, data, segundos, _ in linhas:
        print(f"{ordem + 1}. {data} | {demanda} | {hm_from_seconds(segundos)[0]}h "
              f"{hm_from_seconds(segundos)[1]}m")
    horas, minutos = hm_from_seconds(total)
    print("-" * 60)
    print(f"Total: {len(linhas)} lançamento(s) | {horas}h {minutos}m")
    print("-" * 60)


def dataIgual(value, str_hora, str_date, created):
    t1 = datetime.strptime(
        value.get('str_hora'), "%H:%M:%S")
    t2 = datetime.strptime(str_hora, "%H:%M:%S")

    if t2.hour > 18:
        t1 = datetime.strptime('18:00:00', "%H:%M:%S")

    if t1 > t2:
        t3 = t1
        t1 = t2
        t2 = t3

    dif = (t2.hour-t1.hour) * 60
    dif += t2.minute-t1.minute
    time2 = dif * 60
    time = time2 + int(value.get('time'))
    return {
        **value, 'time': time, 'time1': time, 'time0': value.get('time'), 'time2': time2,  'str_hora': str_hora, 'str_date': str_date,  'created': created}


def preparar_transicoes(tabela):
    obrigatorias = {"Issue Key", "Created", "Field Type", "To String"}
    faltantes = obrigatorias - set(tabela.columns)
    if faltantes:
        raise ValueError(f"Colunas ausentes em jira.xlsx: {', '.join(sorted(faltantes))}")

    tabela = tabela.loc[
        tabela["Field Type"].astype(str).str.strip().str.casefold().eq("jira")
    ].copy()
    tabela["Created"] = pd.to_datetime(tabela["Created"], errors="raise", format="mixed")
    tabela = tabela.dropna(subset=["Issue Key", "Created"])
    colunas_evento = [
        coluna for coluna in ("Issue Key", "Created", "Author", "Field", "From",
                              "From String", "To", "To String")
        if coluna in tabela.columns
    ]
    tabela = tabela.drop_duplicates(subset=colunas_evento).sort_values("Created", kind="stable")
    status = (tabela.loc[tabela["Field"].astype(str).str.strip().str.casefold().eq("status")]
              if "Field" in tabela else tabela)
    finais = status.groupby("Issue Key", sort=False).tail(1)
    fechadas = finais["To String"].map(esta_fechada)
    fechamento = finais.loc[fechadas].set_index("Issue Key")["Created"]
    return tabela, fechamento


def abrirExcel(historico=None, metas=None):
    tabela, _ = preparar_transicoes(ler_excel_jira('jira.xlsx'))
    inicio_periodo = fim_periodo = None
    if "Início Período" in tabela and "Fim Período" in tabela:
        inicios = pd.to_datetime(tabela["Início Período"], errors="coerce").dropna()
        fins = pd.to_datetime(tabela["Fim Período"], errors="coerce").dropna()
        if not inicios.empty and not fins.empty:
            inicio_periodo, fim_periodo = inicios.min().to_pydatetime(), fins.max().to_pydatetime()
    elif "Field" in tabela and "Fim Período" in tabela:
        marcadores = tabela.loc[tabela["Field"].eq("inicio_periodo")]
        fins = pd.to_datetime(marcadores["Fim Período"], errors="coerce").dropna()
        if not marcadores.empty and not fins.empty:
            inicio_periodo = marcadores["Created"].min().to_pydatetime()
            fim_periodo = fins.max().to_pydatetime()
    intervalos_por_issue = {
        issue: intervalos_ativos(registros, inicio_periodo, fim_periodo)
        for issue, registros in tabela.groupby("Issue Key")
    }
    curtas = {}
    colunas_transicao = {"Author", "From String", "To String"}
    if colunas_transicao.issubset(tabela.columns):
        autor_usuario = tabela["Author"].astype(
            str).str.strip().eq(str(config["user"]).strip())
        ocorrencias_por_issue = autor_usuario.groupby(
            tabela["Issue Key"]).transform("sum")
        filtro = (
            autor_usuario
            & ocorrencias_por_issue.eq(1)
            & tabela["From String"].astype(str).str.strip().eq("Revisão de Código")
            & tabela["To String"].astype(str).str.strip().eq("Teste")
        )
        if inicio_periodo is not None:
            filtro &= tabela["Created"] >= inicio_periodo
        if fim_periodo is not None:
            filtro &= tabela["Created"] < fim_periodo
        for _, registro in tabela.loc[filtro].sort_values("Created").iterrows():
            issue = registro["Issue Key"]
            data = registro["Created"].to_pydatetime()
            if any(inicio <= data <= fim for inicio, fim, _ in intervalos_por_issue[issue]):
                curtas.setdefault(issue, data)

    grupos = []
    for issue, intervalos in intervalos_por_issue.items():
        if issue in curtas:
            continue
        for inicio, fim, eventos in intervalos:
            grupos.append({"issue": issue, "inicio": inicio, "fim": fim,
                           "duracao": fim - inicio,
                           "desenvolvimento": tempo_desenvolvimento(eventos, fim)})

    lote = LoteHoras(config["url"], config["user"], anoLancamento, "demanda")
    registros = planejar_demandas(grupos, curtas, historico or [], lote.totais_outros_anos(), metas,
                                  config.get("limites"))
    filtrados = registros if metas is not None else filtraFeriasTimeZerado(registros)
    return [item for item in filtrados
            if datetime.strptime(item["str_date"], "%d/%b/%Y").year == anoLancamento]


def gerar_planos_integrados(historico):
    metas = ler_metas_ponto()
    # A primeira passagem identifica as datas com atividade.
    estimativa = abrirExcel(historico, metas)
    datas_ativas = {item["str_date"] for item in historico + estimativa}
    daily = [item for item in verificarDiasFaltante(True, historico, metas)
             if item["str_date"] in datas_ativas]
    demanda = abrirExcel(historico + daily, metas)
    base = historico + daily + demanda
    reuniao = [item for item in verificarDiasFaltante(False, base, metas)
               if item["str_date"] in datas_ativas]
    return {"daily": daily, "demanda": demanda, "reuniao": reuniao}


def recalcular_lotes():
    lote = LoteHoras(config['url'], config['user'], anoLancamento, 'demanda')
    if not lote.historico():
        sementes = [item for item in abrirExcelLancado()
                    if datetime.strptime(item['str_date'], "%d/%b/%Y").year == anoLancamento]
        if sementes:
            importacao = LoteHoras(config['url'], config['user'], anoLancamento, 'importacao')
            importacao.carregar(lambda: [], seed=sementes)
    return lote.recalcular_pendentes(gerar_planos_integrados)
# abrir registro


def abrirExcelLancado():
    arr = []
    path_to_file = 'lancado.xlsx'
    if os.path.exists(path_to_file):
        tabela = ler_excel_jira(path_to_file)
        for i, issue in enumerate(tabela["Questão-chave"]):
            created = tabela.loc[i, "data de Trabalho"]
            str_date = created.strftime("%d/%b/%Y")
            hora = float("{:.2f}".format(tabela.loc[i, "Horas"]))
            time = hora * 60 * 60
            arr.append({
                'str_date': str_date,
                'time': int(time),
                'hora': hora,
                'issue': issue
            })

    return arr


def abrirRegistro(driver, lote, linhas):
    for ordem, demanda, data, segundos, estado in linhas:
        if estado != 'novo':
            continue
        horas = "%dh %dm" % hm_from_seconds(segundos)
        if not preencher(driver, demanda, horas, formataDataJira(data),
                         lambda: lote.atualizar(ordem, 'novo', 'incerto')):
            print("O lote foi atualizado por outra execução. Abra o envio novamente.")
            return
        lote.atualizar(ordem, 'incerto', 'enviado')
        print(f"{demanda} | {data} | {horas} | enviado")


def preencher(driver, demanda, hora, data, iniciar_envio):
    print({'data': data, 'demanda': demanda}, end='\n')
    time.sleep(2)
    driver.find_element(
        by=By.XPATH, value='//*[@id="tempo-nav"]/div[2]/div/div[2]/div[3]/span[3]/button').click()
    inputDemanda = driver.find_element(
        by=By.XPATH, value='//*[@id="issuePickerInput"]')
    inputDemanda.send_keys(demanda)
    time.sleep(2)
    inputDemanda.send_keys(Keys.ENTER)
    inputTime = driver.find_element(
        by=By.XPATH, value='//*[@id="timeSpentSeconds"]')
    inputTime.send_keys(hora)
    inputData = driver.find_element(
        by=By.XPATH, value='//*[@id="started"]')
    i = 1
    campo = ''
    while i < 12:
        inputData.send_keys(Keys.BACKSPACE)
        i += 1
    inputData.send_keys(campo + data)

    time.sleep(2)
    espera = WebDriverWait(driver, 20)
    salvar = espera.until(EC.element_to_be_clickable(
        (By.XPATH, '//*[@id="tempo-nav"]/div[2]/div/div[3]/div[1]/div[3]/div/div/div[2]/footer/div[2]/button[1]')))
    if not iniciar_envio():
        return False
    salvar.click()
    espera.until(EC.invisibility_of_element_located((By.ID, 'started')))
    return True


def separarPorData(newTabela, lancado=True):

    countHora = []
    if (lancado):
        countHora = separarPorData(abrirExcelLancado(), False)

    for i in range(len(newTabela)):
        value = newTabela[i]
        data = value.get('str_date')
        cont = int(value.get('time'))

        if checkStrDate(countHora, data):
            for i in range(len(countHora)):
                value2 = countHora[i]
                if value2.get('str_date') == data:
                    cont += int(value2.get('time'))
                    countHora[i] = {**value2, 'time': cont}
        else:
            countHora.append({
                'str_date': data,
                'time': cont
            })
    return countHora


def somarFaltante(newTabela, countHora, newTabelaFaltante):
    totais = {item['str_date']: item['time'] for item in countHora}
    for candidato in newTabelaFaltante:
        data = candidato['str_date']
        total = totais.get(data, 0)
        faltante = min(int(candidato['time']), 28000 - total)
        if faltante > 0:
            newTabela.append({**candidato, 'time': faltante})
            totais[data] = total + faltante
    return newTabela


def subtrairHora(newTabela, countHora):
    reajustar = False
    for i in range(len(countHora)):
        value = countHora[i]
        time = int(value.get('time'))
        # print(value.get('str_date') + "**********************", end='\n')
        while time > 32001:
            timeInicio = time
            # print(time, end='\n')
            if checkStrDate(newTabela, value.get('str_date')):
                for indes in range(len(newTabela)):
                    possui = False
                    valueSobra = newTabela[indes]
                    if valueSobra.get('str_date') == value.get('str_date'):
                        # print({**valueSobra, 'indes': indes}, end='\n')
                        possui = True
                        timeSub = int(valueSobra.get('time')/2)
                        newTabela[indes] = {**valueSobra, 'time': timeSub}
                        time -= (valueSobra.get('time')/2)
                        # print({**newTabela[indes], 'indes': indes}, end='\n')
                        if time < 32100:
                            break
                if timeInicio == time:
                    time = 0
            else:
                time = 0
    if (reajustar):
        return subtrairHora(newTabela, separarPorData(newTabela))

    return newTabela


def printHora(arr, excel=False):
    retorno = []
    for i in range(len(arr)):
        value = arr[i]
        # if value.get('time') > 14400:
        stime = value.get('time')
        hours = "%dh %dm" % hm_from_seconds(stime)
        hours2 = timedelta(seconds=stime)
        linha = {**value, 'hours': hours, 'hours2': str(hours2)}
        print(linha, end='\n')
        retorno.append(linha)

    print("****************************")
    if excel:
        df = pd.DataFrame(retorno).to_excel("printHora.xlsx")
        print(df)
    return retorno


def checkIssue(arr, issue):
    if len(arr) < 1:
        return False
    for dic in arr:
        if dic.get('issue') == issue:
            return True
    return False


def checkStrDate(arr, str_date):
    if len(arr) < 1:
        return False
    for dic in arr:
        if dic.get('str_date') == str_date:
            return True
    return False


def hm_from_seconds(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    # days, hours = divmod(hours, 24)
    return (hours, minutes)


def formataDataJira(data):
    data = datetime.strptime(data, "%d/%b/%Y")
    dia = data.strftime("%d")
    ano = data.strftime("%Y")
    numMes = data.strftime("%m")
    meses = {
        '01': 'jan',
        '02': 'fev',
        '03': 'mar',
        '04': 'abr',
        '05': 'mai',
        '06': 'jun',
        '07': 'jul',
        '08': 'ago',
        '09': 'set',
        '10': 'out',
        '11': 'nov',
        '12': 'dez'}
    return "%s/%s/%s" % (dia, meses.get(numMes), ano)


def filtraFeriasTimeZerado(arrTabela, filZerado=True):
    arrRetorno = []
    for i in range(len(arrTabela)):
        value = arrTabela[i]
        if verificarPeriodoInativo(value.get('str_date')):
            # print({'d': value.get('str_date'), 'if': 1})
            continue

        weekday = datetime.strptime(
            value.get('str_date'), "%d/%b/%Y").weekday()
        if weekday == 5 or weekday == 6:
            # print({'d': value.get('str_date'), 'if': 2})
            continue

        if int(value.get('time')) < 100 and filZerado:
            # print({**value, 'if': 3})
            continue

        arrRetorno.append(value)

    return arrRetorno


def verificarLancamentoIndevido():

    jalancado = abrirExcelLancado()

    for i in range(len(jalancado)):
        value = jalancado[i]

        if verificarPeriodoInativo(value.get('str_date')):
            print({**value})

        weekday = datetime.strptime(
            value.get('str_date'), "%d/%b/%Y").weekday()
        if weekday == 5 or weekday == 6:
            print({**value})


def verificarPeriodoInativo(str_date):
    global anoLancamento

    periodoInativo = [
        {'start': datetime(2000, 1, 1), 'end': datetime(anoLancamento, 1, 1)},
        {'start': datetime(anoLancamento+1, 1, 1), 'end': datetime(2100, 1, 1)}
    ]

    feriados = [
        {'data': datetime(anoLancamento, mes, dia)}
        for dia, mes in FERIADOS_FIXOS
    ]

    if "periodoInativo" in config and len(config['periodoInativo']):
        for inativo in config['periodoInativo']:
            if "fim" in inativo and inativo['fim']:
                periodoInativo.append(
                    {
                        'start':  datetime.strptime(inativo['inicio'], "%d/%m/%Y"),
                        'end': datetime.strptime(inativo['fim'], "%d/%m/%Y"),
                    }
                )
            else:
                feriados.append(
                    {'data':  datetime.strptime(inativo['inicio'], "%d/%m/%Y")})

    for fixo in config.get("periodoInativoFixo", []):
        data = fixo.get("data", fixo.get("inicio", ""))
        try:
            dia, mes = [int(parte)
                        for parte in data.replace("/", "-").split("-")]
            feriados.append({'data': datetime(anoLancamento, mes, dia)})
        except (TypeError, ValueError):
            continue

    created = str_date
    created = datetime.strptime(created, "%d/%b/%Y")
    created = datetime(
        int(created.strftime("%Y")),
        int(created.strftime("%m")),
        int(created.strftime("%d"))
    )
    for index in range(len(periodoInativo)):
        periodo = periodoInativo[index]

        start = periodo.get("start")
        end = periodo.get("end")

        if start.date() <= created.date() <= end.date():
            return True

    for index in range(len(feriados)):
        feriado = feriados[index]

        data = feriado.get("data")

        if data.date() == created.date():
            return True

    return False


def verificarDiasFaltante(daily=False, lancados=None, metas=None):
    return planejar_faltantes(
        anoLancamento, lancados or [], daily,
        lambda data: not verificarPeriodoInativo(data), metas, config.get("limites"),
    )


def getHorasDemandaLancadoData():
    printHora(separarPorData(abrirExcelLancado(), False))


def getHorasDemandaData():
    _, linhas = revisarLote()
    registros = [{'str_date': data, 'time': segundos}
                 for _, _, data, segundos, _ in linhas]
    printHora(separarPorData(registros, False))


def getHorasDemanda():
    revisarLote(excel=True)


def getHorasFaltantes():
    revisarLote(faltante=True, excel=True)


def getHorasFaltantesDaily():
    revisarLote(faltante=True, daily=True, excel=True)


def menu():
    MENU = {
        '1': {'title': 'Lancar Horas Daily', 'function': lancarHorasDaily},
        '2': {'title': 'Lancar Horas Faltantes (Demanda)', 'function': abrirJiraLoga},
        '3': {'title': 'Lancar Horas Faltantes (Reuniao)', 'function': lancarHorasFaltante},
        '4': {'title': 'Ver horas demanda lancado por data', 'function': getHorasDemandaLancadoData},
        '5': {'title': 'Ver horas demanda por data', 'function': getHorasDemandaData},
        '6': {'title': 'Ver horas demanda', 'function': getHorasDemanda},
        '7': {'title': 'Ver horas faltante', 'function': getHorasFaltantes},
        '8': {'title': 'Ver horas daily', 'function': getHorasFaltantesDaily},
    }
    menuTelas(MENU)


def inicio():
    print("".center(50, "_"))
    global anoLancamento
    anoLancamento = int(input("\n Ano lancado (2023)? =>"))
    if not periodo_inativo_no_ano(anoLancamento):
        continuar = confirmacao(
            f"Não há período inativo configurado para {anoLancamento}. Continuar?",
            default=False,
        )
        if not continuar:
            print("Operação cancelada.")
            return
    menu()


def periodo_inativo_no_ano(ano):
    if config.get("periodoInativoFixo"):
        return True
    for periodo in config.get("periodoInativo", []):
        inicio = periodo.get("inicio", "")
        fim = periodo.get("fim", inicio)
        try:
            ano_inicio = datetime.strptime(inicio, "%d/%m/%Y").year
            ano_fim = datetime.strptime(fim, "%d/%m/%Y").year
        except ValueError:
            continue
        if ano_inicio <= ano <= ano_fim:
            return True
    return False
