
from preencher_jira import preencher
from preencher_jira.time_status import buscarDemanda
from preencher_jira.uteis import menuTelas


def menu():
    MENU = {
        '1': {'title': 'Buscar Demanda', 'function': buscarDemanda},
        '2': {'title': 'Gerar Dados', 'function': preencher.inicio},
    }

    menuTelas(MENU)


if __name__ == "__main__":
    menu()
