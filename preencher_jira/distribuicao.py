from collections import defaultdict
from datetime import datetime, timedelta
from random import Random

JORNADA = 480 * 60
TEMPO_REVISAO = 45 * 60
TEMPO_INTERMEDIARIO = 90 * 60


def tempo_daily(data):
    # A mesma data recebe a mesma duração na reserva e no lançamento.
    sorteio = Random(f"daily:{data}")
    if sorteio.random() < 0.8:
        return sorteio.randint(7, 10) * 60
    return round(sorteio.triangular(5, 17, 8)) * 60


def resumir_historico(historico):
    totais = defaultdict(int)
    issues = set()
    for item in historico:
        data = item["str_date"]
        totais[data] += int(item["time"])
        issues.add((data, item["issue"]))
    return totais, issues


def planejar_demandas(grupos, revisoes, historico):
    totais, issues = resumir_historico(historico)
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
        if (ativos or curtas) and dia.weekday() < 5:
            reserva = 0 if (data, "GRA-149") in issues else tempo_daily(data)
            restante = max(0, JORNADA - totais[data] - reserva)
            cursor = datetime.combine(dia, datetime.min.time()).replace(hour=8)
            fim_expediente = cursor.replace(hour=18)
            for issue in sorted(curtas):
                if (data, issue) in issues:
                    continue
                segundos = min(TEMPO_REVISAO, restante)
                if segundos >= 60:
                    resultado.append({"issue": issue, "str_date": data, "time": segundos // 60 * 60})
                    restante -= segundos // 60 * 60
            for indice, item in enumerate(ativos):
                if (data, item["issue"]) in issues:
                    continue
                inicio = max(cursor, item["inicio"])
                limite = min(fim_expediente, item["fim"])
                # Issues intermediárias recebem uma parcela limitada. A mais longa pode completar o saldo.
                capacidade = max(0, int((limite - inicio).total_seconds()))
                if indice < len(ativos) - 1 and item["inicio"].date() < dia < item["fim"].date():
                    capacidade = min(capacidade, TEMPO_INTERMEDIARIO)
                segundos = min(capacidade, restante) // 60 * 60
                if segundos:
                    resultado.append({"issue": item["issue"], "str_date": data, "time": segundos})
                    restante -= segundos
                    cursor = inicio + timedelta(seconds=segundos)
        dia += timedelta(days=1)
    return resultado


def planejar_faltantes(ano, historico, daily, dia_ativo):
    totais, issues = resumir_historico(historico)
    resultado = []
    dia = datetime(ano, 1, 1)
    fim = datetime(ano + 1, 1, 1)
    issue = "GRA-149" if daily else "GRA-71"
    while dia < fim:
        data = dia.strftime("%d/%b/%Y")
        if dia.weekday() < 5 and dia_ativo(data) and (data, issue) not in issues:
            saldo = max(0, JORNADA - totais[data])
            if daily:
                segundos = tempo_daily(data)
                if saldo < segundos:
                    dia += timedelta(days=1)
                    continue
            else:
                reserva = 0 if (data, "GRA-149") in issues else tempo_daily(data)
                segundos = max(0, saldo - reserva)
            segundos = segundos // 60 * 60
            if segundos:
                resultado.append({"issue": issue, "str_date": data, "time": segundos})
        dia += timedelta(days=1)
    return resultado
