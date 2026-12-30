from collections import defaultdict
from datetime import datetime, timedelta
from random import Random

TEMPO_REVISAO = 45 * 60
TEMPO_INTERMEDIARIO = 90 * 60
LIMITE_DEMANDA = 300 * 3600

LIMITES_PADRAO = {"dailyMinMinutos": 5, "dailyMaxMinutos": 17,
                  "dailyPreferidoMin": 7, "dailyPreferidoMax": 10,
                  "demandaHoras": 300, "excederSeDesenvolvimento": True}


def validar_limites(valores=None):
    limites = {**LIMITES_PADRAO, **(valores or {})}
    for chave in LIMITES_PADRAO:
        if chave != "excederSeDesenvolvimento":
            limites[chave] = int(limites[chave])
    if not (1 <= limites["dailyMinMinutos"] <= limites["dailyPreferidoMin"]
            <= limites["dailyPreferidoMax"] <= limites["dailyMaxMinutos"] <= 1440):
        raise ValueError("Os minutos da daily devem seguir a ordem mínimo, preferido mínimo, preferido máximo, máximo.")
    if limites["demandaHoras"] <= 0:
        raise ValueError("O limite por demanda deve ser positivo.")
    return limites


def tempo_desenvolvimento(eventos, fechamento=None):
    """Conta as horas úteis observadas entre entrada e saída de Desenvolvimento."""
    total = 0
    eventos = sorted(eventos, key=lambda evento: evento[0])
    for indice, (inicio, status) in enumerate(eventos):
        if str(status).strip().casefold() != "desenvolvimento":
            continue
        fim = eventos[indice + 1][0] if indice + 1 < len(eventos) else fechamento
        if fim is None or fim <= inicio:
            continue
        dia = inicio.replace(hour=0, minute=0, second=0, microsecond=0)
        while dia.date() <= fim.date():
            if dia.weekday() < 5:
                abertura = max(inicio, dia.replace(hour=8))
                encerramento = min(fim, dia.replace(hour=18))
                total += max(0, int((encerramento - abertura).total_seconds()))
            dia += timedelta(days=1)
    return total


def meta_diaria(data):
    # A meta fica estável para a data em todos os modos do mesmo planejamento.
    sorteio = Random(f"jornada:{data}")
    if sorteio.random() < 0.8:
        centro = sorteio.choice((470, 485))
        minutos = round(sorteio.gauss(centro, 8))
    else:
        minutos = sorteio.randint(410, 530)
    return max(410, min(530, minutos)) * 60


def meta_para_data(data, metas):
    return meta_diaria(data) if metas is None else metas.get(data, 0)


def tempo_daily(data, limites=None):
    limites = validar_limites(limites)
    # A mesma data recebe a mesma duração na reserva e no lançamento.
    sorteio = Random(f"daily:{data}")
    if sorteio.random() < 0.8:
        return sorteio.randint(limites["dailyPreferidoMin"], limites["dailyPreferidoMax"]) * 60
    minimo, maximo = limites["dailyMinMinutos"], limites["dailyMaxMinutos"]
    moda = (limites["dailyPreferidoMin"] + limites["dailyPreferidoMax"]) // 2
    return round(sorteio.triangular(minimo, maximo, moda)) * 60


def resumir_historico(historico):
    totais = defaultdict(int)
    issues = set()
    for item in historico:
        data = item["str_date"]
        totais[data] += int(item["time"])
        issues.add((data, item["issue"]))
    return totais, issues


def planejar_demandas(grupos, revisoes, historico, limites_anteriores=None, metas=None, parametros=None):
    parametros = validar_limites(parametros)
    teto = parametros["demandaHoras"] * 3600
    totais, issues = resumir_historico(historico)
    acumulado = defaultdict(int, limites_anteriores or {})
    for item in historico:
        acumulado[item["issue"]] += int(item["time"])
    desenvolvimento = defaultdict(int)
    for item in grupos:
        desenvolvimento[item["issue"]] += item.get("desenvolvimento", 0)
    limites = {issue: max(teto, segundos) if parametros["excederSeDesenvolvimento"] else teto
               for issue, segundos in desenvolvimento.items()}
    for issue in revisoes:
        limites[issue] = teto
    if not grupos and not revisoes:
        return []
    datas = [item["inicio"].date() for item in grupos]
    datas += [item.date() for item in revisoes.values()]
    finais = [item["fim"].date() for item in grupos]
    finais += [item.date() for item in revisoes.values()]
    dia, fim = min(datas), max(finais)
    resultado = []
    while dia <= fim:
        data = dia.strftime("%d/%b/%Y")
        ativos = [item for item in grupos if item["inicio"].date() <= dia <= item["fim"].date()]
        ativos.sort(key=lambda item: (item["duracao"], str(item["issue"])))
        curtas = [issue for issue, inicio in revisoes.items() if inicio.date() == dia]
        if (ativos or curtas) and (metas is not None or dia.weekday() < 5):
            reserva = 0 if (data, "GRA-149") in issues else tempo_daily(data, parametros)
            restante = max(0, meta_para_data(data, metas) - totais[data] - reserva)
            cursor = datetime.combine(dia, datetime.min.time()).replace(hour=8)
            fim_expediente = cursor.replace(hour=18)
            for issue in sorted(curtas):
                if (data, issue) in issues:
                    continue
                segundos = min(TEMPO_REVISAO, restante, max(0, limites[issue] - acumulado[issue]))
                if segundos >= 60:
                    resultado.append({"issue": issue, "str_date": data, "time": segundos // 60 * 60})
                    issues.add((data, issue))
                    restante -= segundos // 60 * 60
                    acumulado[issue] += segundos // 60 * 60
            for indice, item in enumerate(ativos):
                if (data, item["issue"]) in issues:
                    continue
                inicio = max(cursor, item["inicio"])
                limite = min(fim_expediente, item["fim"])
                # Issues intermediárias recebem uma parcela limitada. A mais longa pode completar o saldo.
                capacidade = max(0, int((limite - inicio).total_seconds()))
                if indice < len(ativos) - 1 and item["inicio"].date() < dia < item["fim"].date():
                    capacidade = min(capacidade, TEMPO_INTERMEDIARIO)
                saldo_issue = max(0, limites[item["issue"]] - acumulado[item["issue"]])
                segundos = min(capacidade, restante, saldo_issue) // 60 * 60
                if segundos:
                    resultado.append({"issue": item["issue"], "str_date": data, "time": segundos})
                    issues.add((data, item["issue"]))
                    restante -= segundos
                    acumulado[item["issue"]] += segundos
                    cursor = inicio + timedelta(seconds=segundos)
        dia += timedelta(days=1)
    return resultado


def planejar_faltantes(ano, historico, daily, dia_ativo, metas=None, parametros=None):
    parametros = validar_limites(parametros)
    totais, issues = resumir_historico(historico)
    resultado = []
    dia = datetime(ano, 1, 1)
    fim = datetime(ano + 1, 1, 1)
    issue = "GRA-149" if daily else "GRA-71"
    while dia < fim:
        data = dia.strftime("%d/%b/%Y")
        dia_permitido = metas.get(data, 0) > 0 if metas is not None else dia.weekday() < 5 and dia_ativo(data)
        if dia_permitido and (data, issue) not in issues:
            saldo = max(0, meta_para_data(data, metas) - totais[data])
            if daily:
                segundos = tempo_daily(data, parametros)
                if saldo < segundos:
                    dia += timedelta(days=1)
                    continue
            else:
                reserva = 0 if (data, "GRA-149") in issues else tempo_daily(data, parametros)
                segundos = max(0, saldo - reserva)
            segundos = segundos // 60 * 60
            if segundos:
                resultado.append({"issue": issue, "str_date": data, "time": segundos})
        dia += timedelta(days=1)
    return resultado
