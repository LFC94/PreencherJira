VERSAO = "2.0.0"

try:
    from ._versao_compilacao import COMPILACAO
except ImportError:
    COMPILACAO = "desenvolvimento"

IDENTIFICACAO = f"{VERSAO} · {COMPILACAO}"
