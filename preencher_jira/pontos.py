import re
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
            if chave in registros and registros[chave]["segundos"] != segundos:
                raise ValueError(f"Folhas com horas divergentes em {data[1]}.")
            registros[chave] = {"data": dia, "segundos": segundos, "batidas": batidas,
                                "ajustado": "Inserido" in linha or "*" in trecho}
            encontrados += 1
        if not encontrados:
            raise ValueError(f"Não foi possível ler horas trabalhadas em {arquivo.name}.")
    return sorted(registros.values(), key=lambda item: item["data"])


def ler_metas_ponto(pasta="pontos"):
    registros = ler_pontos(pasta)
    if registros is None:
        return None
    return {item["data"].strftime("%d/%b/%Y"): item["segundos"] for item in registros}
