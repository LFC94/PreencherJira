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
            proxima_ordem = banco.execute("""
                SELECT COALESCE(MAX(ordem) + 1, 0) FROM lancamentos
                WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
            """, self.chave).fetchone()[0]
            consulta = """
                SELECT ordem, demanda, data, segundos, estado FROM lancamentos
                WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
                ORDER BY ordem
            """
            criado = banco.execute(
                "INSERT OR IGNORE INTO lotes VALUES (?, ?, ?, ?)", self.chave
            ).rowcount
            if not reutilizar and not criado:
                banco.execute("""
                    DELETE FROM lancamentos WHERE url = ? AND usuario = ? AND ano = ?
                    AND modo = ? AND estado = 'novo'
                """, self.chave)
                criado = 1
            if criado:
                registros = list(seed)
                inicio = proxima_ordem
                banco.executemany("""
                    INSERT INTO lancamentos (url, usuario, ano, modo, ordem, demanda, data, segundos, estado)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    (*self.chave, inicio + ordem, str(item["issue"]), item["str_date"], segundos, "enviado")
                    for ordem, item in enumerate(registros)
                    if (segundos := int(item["time"]) // 60 * 60) > 0
                ))
                deslocamento = len(registros)
                banco.executemany("""
                    INSERT INTO lancamentos (url, usuario, ano, modo, ordem, demanda, data, segundos)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    (*self.chave, inicio + ordem + deslocamento, str(item["issue"]), item["str_date"], segundos)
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

    def consultar(self):
        """Lê o lote salvo sem criar ou alterar registros."""
        from pathlib import Path

        caminho = Path(self.caminho)
        if not caminho.is_file():
            return None
        with closing(sqlite3.connect(caminho.resolve().as_uri() + "?mode=ro", uri=True)) as banco:
            try:
                existe = banco.execute(
                    "SELECT 1 FROM lotes WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?",
                    self.chave,
                ).fetchone()
                if not existe:
                    return None
                return banco.execute("""
                    SELECT ordem, demanda, data, segundos, estado FROM lancamentos
                    WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
                    ORDER BY ordem
                """, self.chave).fetchall()
            except sqlite3.OperationalError as erro:
                if "no such table" in str(erro):
                    return None
                raise

    def bloqueios_prioridade(self, linhas):
        prioridade = {"daily": 0, "demanda": 1, "reuniao": 2}
        modo = self.chave[3]
        if modo not in prioridade:
            return []
        datas = {data for _, _, data, _, estado in linhas if estado == "novo"}
        with closing(sqlite3.connect(self.caminho)) as banco:
            pendentes = banco.execute("""
                SELECT modo, data FROM lancamentos
                WHERE url = ? AND usuario = ? AND ano = ?
                  AND estado IN ('novo', 'incerto')
            """, self.chave[:3]).fetchall()
        return sorted({(data, anterior) for anterior, data in pendentes
                       if data in datas and anterior in prioridade
                       and prioridade[anterior] < prioridade[modo]})

    def recalcular_pendentes(self, gerar_planos):
        """Recalcula os três modos juntos, preservando enviados e incertos."""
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
            proximas = dict(banco.execute("""
                SELECT modo, MAX(ordem) + 1 FROM lancamentos
                WHERE url = ? AND usuario = ? AND ano = ? GROUP BY modo
            """, self.chave[:3]).fetchall())
            banco.execute("""
                DELETE FROM lancamentos WHERE url = ? AND usuario = ? AND ano = ?
                AND modo IN ('demanda', 'daily', 'reuniao') AND estado = 'novo'
            """, self.chave[:3])
            linhas = banco.execute("""
                SELECT demanda, data, segundos FROM lancamentos
                WHERE url = ? AND usuario = ? AND ano = ?
            """, self.chave[:3]).fetchall()
            historico = [{"issue": issue, "str_date": data, "time": segundos}
                         for issue, data, segundos in linhas]
            planos = gerar_planos(historico)
            for modo, registros in planos.items():
                chave = (*self.chave[:3], modo)
                banco.execute("INSERT OR IGNORE INTO lotes VALUES (?, ?, ?, ?)", chave)
                ordem = proximas.get(modo, 0)
                for item in registros:
                    segundos = int(item["time"]) // 60 * 60
                    if segundos <= 0:
                        continue
                    banco.execute("""
                        INSERT INTO lancamentos
                        (url, usuario, ano, modo, ordem, demanda, data, segundos)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (*chave, ordem, item["issue"], item["str_date"], segundos))
                    ordem += 1
            return {modo: len(registros) for modo, registros in planos.items()}

    def historico(self, ignorar_novos_do_modo=None):
        with closing(sqlite3.connect(self.caminho)) as banco:
            try:
                linhas = banco.execute("""
                    SELECT demanda, data, segundos FROM lancamentos
                    WHERE url = ? AND usuario = ? AND ano = ?
                      AND (? IS NULL OR modo != ? OR estado != 'novo')
                    ORDER BY data, ordem
                """, (*self.chave[:3], ignorar_novos_do_modo, ignorar_novos_do_modo)).fetchall()
            except sqlite3.OperationalError:
                return []
        return [
            {"issue": demanda, "str_date": data, "time": segundos}
            for demanda, data, segundos in linhas
        ]

    def totais_outros_anos(self):
        from pathlib import Path

        if not Path(self.caminho).is_file():
            return {}
        with closing(sqlite3.connect(self.caminho)) as banco:
            try:
                return dict(banco.execute("""
                    SELECT demanda, SUM(segundos) FROM lancamentos
                    WHERE url = ? AND usuario = ? AND ano != ?
                    GROUP BY demanda
                """, self.chave[:3]).fetchall())
            except sqlite3.OperationalError as erro:
                if "no such table" in str(erro):
                    return {}
                raise

    def importar_historico(self, registros):
        with closing(sqlite3.connect(self.caminho)) as banco, banco:
            banco.execute("""
                CREATE TABLE IF NOT EXISTS lancamentos (
                    url TEXT, usuario TEXT, ano INTEGER, modo TEXT,
                    ordem INTEGER, demanda TEXT, data TEXT, segundos INTEGER,
                    estado TEXT DEFAULT 'novo',
                    PRIMARY KEY (url, usuario, ano, modo, ordem)
                )
            """)
            banco.execute("BEGIN IMMEDIATE")
            inseridos = 0
            for item in registros:
                chave = (*self.chave[:2], item["ano"])
                existe = banco.execute("""
                    SELECT 1 FROM lancamentos WHERE url = ? AND usuario = ? AND ano = ?
                    AND demanda = ? AND data = ? AND segundos = ?
                """, (*chave, item["issue"], item["str_date"], item["time"])).fetchone()
                if existe:
                    banco.execute("""
                        UPDATE lancamentos SET estado = 'enviado'
                        WHERE url = ? AND usuario = ? AND ano = ?
                        AND demanda = ? AND data = ? AND segundos = ?
                        AND estado IN ('novo', 'incerto')
                    """, (*chave, item["issue"], item["str_date"], item["time"]))
                    continue
                ordem = banco.execute("""
                    SELECT COALESCE(MAX(ordem) + 1, 0) FROM lancamentos
                    WHERE url = ? AND usuario = ? AND ano = ? AND modo = 'importacao'
                """, chave).fetchone()[0]
                banco.execute("""
                    INSERT INTO lancamentos VALUES (?, ?, ?, 'importacao', ?, ?, ?, ?, 'enviado')
                """, (*chave, ordem, item["issue"], item["str_date"], item["time"]))
                inseridos += 1
            return inseridos

    def atualizar(self, ordem, anterior, novo):
        with closing(sqlite3.connect(self.caminho)) as banco, banco:
            resultado = banco.execute("""
                UPDATE lancamentos SET estado = ?
                WHERE url = ? AND usuario = ? AND ano = ? AND modo = ?
                  AND ordem = ? AND estado = ?
            """, (novo, *self.chave, ordem, anterior))
            return resultado.rowcount == 1
