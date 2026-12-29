from preencher_jira.interface import Aplicativo, PASTA

if __name__ == "__main__":
    import os

    os.chdir(PASTA)
    Aplicativo().mainloop()
