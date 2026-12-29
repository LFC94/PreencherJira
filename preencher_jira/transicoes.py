from datetime import timedelta

import pandas as pd


def esta_fechada(status):
    return str(status).strip().casefold() in {"closed", "fechado"}


def intervalos_ativos(registros, limite_inicio=None, limite_fim=None):
    """Separa os ciclos abertos e limita cada um ao período solicitado."""
    registros = registros.sort_values("Created", kind="stable")
    if registros.empty:
        return []
    if "Field" in registros:
        campos = registros["Field"].astype(str).str.strip().str.casefold()
        status = registros.loc[campos.isin(["status", "inicio_periodo", "fim_periodo"])]
        fechamentos_sinteticos = set(
            registros.loc[campos.eq("fim_periodo"), "Created"].dt.to_pydatetime()
        )
    else:
        status = registros
        fechamentos_sinteticos = set()
    eventos = [(linha["Created"].to_pydatetime(), linha.get("To String"))
               for _, linha in status.iterrows()]
    inicio = registros.iloc[0]["Created"].to_pydatetime()
    fim_observado = registros.iloc[-1]["Created"].to_pydatetime()
    if not status.empty and esta_fechada(status.iloc[0].get("From String")):
        inicio = None
    intervalos = []

    def adicionar(abertura, fechamento):
        if abertura is None:
            return
        if limite_inicio is not None:
            abertura = max(abertura, limite_inicio)
        if limite_fim is not None:
            fechamento = min(fechamento, limite_fim - timedelta(microseconds=1))
        if abertura > fechamento:
            return
        anteriores = [(data, estado) for data, estado in eventos if data <= abertura]
        estado_inicial = (anteriores[-1][1] if anteriores
                          else status.iloc[0].get("From String") if not status.empty else None)
        estados = [(abertura, estado_inicial)] if pd.notna(estado_inicial) else []
        estados.extend((data, estado) for data, estado in eventos if abertura < data <= fechamento)
        intervalos.append((abertura, fechamento, estados))

    for data, estado in eventos:
        if esta_fechada(estado):
            if inicio is not None:
                # Mantém a regra de não planejar o dia do fechamento.
                if data in fechamentos_sinteticos:
                    fim = data + timedelta(seconds=1)
                else:
                    fim = (data.replace(hour=0, minute=0, second=0, microsecond=0)
                           if data.date() > inicio.date() else data)
                adicionar(inicio, fim - timedelta(microseconds=1))
            inicio = None
        elif inicio is None:
            inicio = data
    if inicio is not None:
        adicionar(inicio, fim_observado)
    return intervalos
