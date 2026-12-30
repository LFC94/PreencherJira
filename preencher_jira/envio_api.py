from datetime import datetime

from jiraone import LOGIN


def enviar_lote_api(config, lote, linhas):
    """Envia worklogs nativos do Jira usando a sessão do jiraone."""
    bloqueios = lote.bloqueios_prioridade(linhas)
    if bloqueios:
        data, modo = bloqueios[0]
        raise ValueError(f"Envie ou reconcilie {modo} de {data} antes deste lote.")
    LOGIN.api = False
    LOGIN(user=config["user"], password=config["password"], url=config["url"])
    for ordem, demanda, data, segundos, estado in linhas:
        if estado != "novo":
            continue
        dia = datetime.strptime(data, "%d/%b/%Y").strftime("%Y-%m-%d")
        payload = {"timeSpentSeconds": int(segundos), "started": f"{dia}T09:00:00.000-0300"}
        if not lote.atualizar(ordem, "novo", "incerto"):
            raise ValueError("O lançamento foi alterado por outra execução.")
        url = f"{config['url'].rstrip('/')}/rest/api/2/issue/{demanda}/worklog"
        resposta = LOGIN.post(url, payload=payload, timeout=60)
        resposta.raise_for_status()
        lote.atualizar(ordem, "incerto", "enviado")
        print(f"{demanda} | {data} | enviado por API")
