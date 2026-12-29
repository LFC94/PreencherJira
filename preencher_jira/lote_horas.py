import sqlite3
from contextlib import closing


class LoteHoras:
    def __init__(self, url, usuario, ano, modo, caminho="lancamentos.sqlite3"):
        self.chave = (url.rstrip("/"), usuario, ano, modo)
        self.caminho = caminho

    def carregar(self, gerar, reutilizar=True, seed=()):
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
            if not reutilizar and not criado:
                banco.execute("DELETE FROM lancamentos WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?", self.chave)
                banco.execute("DELETE FROM lotes WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?", self.chave)
                banco.execute("INSERT INTO lotes VALUES (?, ?, ?, ?)", self.chave)
                criado = 1
            if criado:
                registros = list(seed)
                banco.executemany("""
                    INSERT INTO lancamentos (url, usuario, ano, modo, ordem, demanda, data, segundos, estado)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    (*self.chave, ordem, str(item["issue"]), item["str_date"], segundos, "enviado")
                    for ordem, item in enumerate(registros)
                    if (segundos := int(item["time"]) // 60 * 60) > 0
                ))
                deslocamento = len(registros)
                banco.executemany("""
                    INSERT INTO lancamentos (url, usuario, ano, modo, ordem, demanda, data, segundos)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    (*self.chave, ordem + deslocamento, str(item["issue"]), item["str_date"], segundos)
                    for ordem, item in enumerate(gerar())
                    if (segundos := int(item["time"]) // 60 * 60) > 0
                ))
            return banco.execute(consulta, self.chave).fetchall()

    def tem_lote(self):
        with closing(sqlite3.connect(self.caminho)) as banco:
            try:
                return banco.execute(
                    "SELECT 1 FROM lotes WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?",
                    self.chave,
                ).fetchone() is not None
            except sqlite3.OperationalError:
                return False

    def historico(self):
        with closing(sqlite3.connect(self.caminho)) as banco:
            try:
                linhas = banco.execute("""
                    SELECT demanda, data, segundos FROM lancamentos
                    WHERE url = ? AND usuario = ? AND ano = ?
                    ORDER BY data, ordem
                """, self.chave[:3]).fetchall()
            except sqlite3.OperationalError:
                return []
        return [
            {"issue": demanda, "str_date": data, "time": segundos}
            for demanda, data, segundos in linhas
        ]

    def atualizar(self, ordem, anterior, novo):
        with closing(sqlite3.connect(self.caminho)) as banco, banco:
            resultado = banco.execute("""
                UPDATE lancamentos SET estado = ?
                WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
                  AND ordem = ? AND estado = ?
            """, (novo, *self.chave, ordem, anterior))
            return resultado.rowcount == 1
