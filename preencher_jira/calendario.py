from datetime import date, datetime


# Datas anuais no formato (dia, mês) e nome do feriado.
FERIADOS_FIXOS = {
    (1, 1): "Confraternização Universal",
    (21, 4): "Tiradentes",
    (1, 5): "Dia do Trabalho",
    (7, 9): "Independência do Brasil",
    (12, 10): "Nossa Senhora Aparecida",
    (2, 11): "Finados",
    (15, 11): "Proclamação da República",
    (20, 11): "Dia da Consciência Negra",
    (25, 12): "Natal",
}


def motivo_bloqueio(dia, config):
    """Retorna o motivo do bloqueio configurado para a data."""
    for periodo in config.get("periodoInativo", []):
        inicio = datetime.strptime(periodo["inicio"], "%d/%m/%Y").date()
        fim = datetime.strptime(periodo.get("fim") or periodo["inicio"], "%d/%m/%Y").date()
        if inicio <= dia <= fim:
            return periodo.get("motivo") or "Período inativo"
    for fixo in config.get("periodoInativoFixo", []):
        texto = fixo.get("data", fixo.get("inicio", ""))
        try:
            numero, mes = map(int, texto.replace("/", "-").split("-"))
        except (TypeError, ValueError):
            continue
        if (dia.day, dia.month) == (numero, mes):
            return fixo.get("motivo") or FERIADOS_FIXOS.get((numero, mes), "Feriado fixo")
    return FERIADOS_FIXOS.get((dia.day, dia.month))


def dias_bloqueados(ano, config):
    from datetime import timedelta

    dia = date(ano, 1, 1)
    while dia.year == ano:
        motivo = motivo_bloqueio(dia, config)
        if motivo:
            yield dia, motivo
        dia += timedelta(days=1)
