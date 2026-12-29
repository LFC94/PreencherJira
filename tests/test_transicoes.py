import unittest
from datetime import datetime

import pandas as pd

from preencher_jira.transicoes import esta_fechada, intervalos_ativos
from preencher_jira.time_status import adicionar_fim_periodo


class TesteIntervalos(unittest.TestCase):
    def test_reabertura_apos_fechamento(self):
        dados = pd.DataFrame([
            ("2026-03-05 09:00", "Aberto", "Desenvolvimento"),
            ("2026-07-21 15:00", "Desenvolvimento", "Closed"),
            ("2026-09-02 09:00", "Fechado", "Reaberto"),
            ("2026-09-02 10:00", "Reaberto", "Desenvolvimento"),
            ("2026-09-04 15:00", "Desenvolvimento", "Fechado"),
        ], columns=["Created", "From String", "To String"])
        dados["Created"] = pd.to_datetime(dados["Created"])
        dados["Field"] = "status"
        periodos = intervalos_ativos(dados, datetime(2026, 9, 1), datetime(2026, 10, 1))
        self.assertEqual(len(periodos), 1)
        self.assertEqual(periodos[0][0], datetime(2026, 9, 2, 9))
        self.assertEqual(periodos[0][1].date().isoformat(), "2026-09-03")

    def test_fechado_em_portugues(self):
        self.assertTrue(esta_fechada(" Fechado "))
        self.assertTrue(esta_fechada("Closed"))
        self.assertFalse(esta_fechada("Reaberto"))

    def test_fim_sintetico_inclui_ultimo_dia(self):
        dados = pd.DataFrame([
            ("A-1", "2026-09-02 09:00", "jira", "status", "Aberto", "Desenvolvimento"),
            ("A-2", "2026-09-03 10:00", "jira", "status", "Aberto", "Fechado"),
        ], columns=["Issue Key", "Created", "Field Type", "Field", "From String", "To String"])
        dados["Created"] = pd.to_datetime(dados["Created"])
        resultado = adicionar_fim_periodo(dados, "2026-09-01", "2026-09-30")
        marcadores = resultado[resultado["Field"].eq("fim_periodo")]
        self.assertEqual(marcadores["Issue Key"].tolist(), ["A-1"])
        intervalos = intervalos_ativos(resultado[resultado["Issue Key"].eq("A-1")])
        self.assertEqual(intervalos[0][1].date().isoformat(), "2026-09-30")
        self.assertEqual(len(adicionar_fim_periodo(resultado, "2026-09-01", "2026-09-30")),
                         len(resultado))


if __name__ == "__main__":
    unittest.main()
