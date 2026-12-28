import sqlite3
from contextlib import closing


class LoteHoras:
    def __init__(self, url, usuario, ano, modo, caminho="lancamentos.sqlite3"):
        self.chave = (url.rstrip("/"), usuario, ano, modo)
        self.caminho = caminho

    def carregar(self, gerar):
        with closing(sqlite3.connect(self.caminho)) as banco, banco:
            banco.execute("""
                CREATE TABLE IF NOT EXISTS lotes (
                    url TEXT, usuario TEXT, ano INTEGER, modo TEXT,
                    PRIMARY KEY (url, usuario, ano, modo)
                )
            """)
            banco.execute("""
                CREATE TABLE IF NOT EXISTS lancamentos (
                    url TEXT, usuario TEXT, ano INTEGER, modo TEXT,
                    ordem INTEGER, demanda TEXT, data TEXT, segundos INTEGER,
                    estado TEXT DEFAULT 'novo',
                    PRIMARY KEY (url, usuario, ano, modo, ordem)
                )
            """)
            banco.execute("BEGIN IMMEDIATE")
            consulta = """
                SELECT ordem, demanda, data, segundos, estado FROM lancamentos
                WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
                ORDER BY ordem
            """
            criado = banco.execute(
                "INSERT OR IGNORE INTO lotes VALUES (?, ?, ?, ?)", self.chave
            ).rowcount
            if criado:
                banco.executemany("""
                    INSERT INTO lancamentos (url, usuario, ano, modo, ordem, demanda, data, segundos)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    (*self.chave, ordem, str(item["issue"]), item["str_date"], segundos)
                    for ordem, item in enumerate(gerar())
                    if (segundos := int(item["time"]) // 60 * 60) > 0
                ))
            return banco.execute(consulta, self.chave).fetchall()

    def atualizar(self, ordem, anterior, novo):
        with closing(sqlite3.connect(self.caminho)) as banco, banco:
            resultado = banco.execute("""
                UPDATE lancamentos SET estado = ?
                WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
                  AND ordem = ? AND estado = ?
            """, (novo, *self.chave, ordem, anterior))
            return resultado.rowcount == 1
