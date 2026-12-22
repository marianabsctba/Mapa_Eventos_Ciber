import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import update_events as u


def ev(nome, inicio, fim=None, pais="Brasil", url="https://exemplo.org/", **k):
    return u.evento(nome, inicio, fim, k.pop("cidade", "Recife"), pais, url, **k)


class Datas(unittest.TestCase):
    def test_formatos(self):
        for texto, esperado in {
            "June 29 - July 2": ("2027-06-29", "2027-07-02"),
            "February 8–12": ("2027-02-08", "2027-02-12"),
            "Dec 7-11": ("2027-12-07", "2027-12-11"),
            "September 22": ("2027-09-22", "2027-09-22"),
        }.items():
            self.assertEqual(u.datas_em_ingles(texto, 2027), esperado, texto)
        self.assertIsNone(u.datas_em_ingles("TBA", 2027))


class Locais(unittest.TestCase):
    def test_separar(self):
        for texto, esperado in {
            "Denver, CO, USA": ("Denver", "Estados Unidos"),
            "Isla Vista USA": ("Isla Vista", "Estados Unidos"),
            "Seoul, Republic of Korea": ("Seoul", "Coreia do Sul"),
            "Romania, Constanța": ("Constanța", "Romênia"),
            "Abidjan Côte d’Ivoire": ("Abidjan", "Costa do Marfim"),
            "Macau": ("Macau", "Macau"),
        }.items():
            self.assertEqual(u.separar_local(texto), esperado, texto)


class Filtro(unittest.TestCase):
    def test_relevancia(self):
        for nome in ("BSides Recife", "SunSecCon", "GYN Hacker Conference", "Encontro LGPD"):
            self.assertTrue(u.fala_de_seguranca(nome), nome)
        for nome in ("Southwest Food Security Summit", "Hackathon CODA.CE", "PyCon", "HackTown"):
            self.assertFalse(u.fala_de_seguranca(nome), nome)

    def test_url_perigosa(self):
        self.assertIsNone(ev("X", "2027-01-01", url="javascript:alert(1)"))


class Juncao(unittest.TestCase):
    def test_curadoria_prevalece(self):
        oficial = {**ev("BSides Rio de Janeiro 2027", "2027-03-20"), "verified": True}
        r = u.juntar([[oficial], [ev("BSides Rio de Janeiro", "2027-04-03")]])
        self.assertEqual([(e["start"], e.get("a_confirmar")) for e in r], [("2027-03-20", None)])

    def test_divergencia_vira_aviso(self):
        r = u.juntar([[ev("BSides Vitória", "2027-06-05"), ev("BSides Vitória", "2027-06-20")]])
        self.assertEqual(len(r), 1)
        self.assertTrue(r[0]["a_confirmar"])

    def test_nao_junta_eventos_distintos(self):
        casos = [
            (ev("BSides London", "2027-05-01", pais="Reino Unido"), ev("BSides London (Canada)", "2027-05-01", pais="Canadá", url="https://b.org")),
            (ev("OffensiveCon", "2027-05-21", pais="Alemanha"), ev("OffensiveCon Tokyo", "2027-10-27", pais="Japão")),
            (ev("FC 2027", "2027-02-08", tipo="academico"), ev("Voting", "2027-02-12", tipo="academico")),
        ]
        for a, b in casos:
            self.assertEqual(len(u.juntar([[a, b]])), 2, a["name"])


class Falhas(unittest.TestCase):
    def test_fonte_fora_do_ar_mantem_eventos(self):
        def quebrada():
            raise OSError("fora do ar")
        antigas, u.FONTES = u.FONTES, [("X", quebrada, "https://x.org"), ("Y", lambda: iter(()), "https://y.org")]
        try:
            antes = {"events": [{**ev("A Sec", "2099-01-01"), "source": n} for n in "XY"]}
            listas, saude = u.coletar(antes)
        finally:
            u.FONTES = antigas
        self.assertEqual([len(x) for x in listas], [1, 1])
        self.assertEqual([s["ok"] for s in saude], [False, False])


class Arquivos(unittest.TestCase):
    def test_curadoria(self):
        eventos, radar = u.carregar_curadoria()
        nomes = {p["nome"] for p in __import__("json").loads((u.RAIZ / "dados/paises.json").read_text("utf-8"))}
        for e in eventos:
            self.assertLessEqual(e["start"], e["end"], e["name"])
            self.assertIn(e["country"], nomes | {"Online"}, e["name"])
            self.assertTrue(e["url"].startswith("http"), e["name"])
        self.assertTrue(radar)

    def test_ics(self):
        e = {**ev("Ação; teste, " + "é" * 80, "2027-01-31"), "id": "1", "status": "CONFIRMADO"}
        t = u.gerar_ics([e])
        self.assertIn("DTEND;VALUE=DATE:20270201", t)
        self.assertIn("Ação\\; teste\\,", t)
        self.assertTrue(all(len(x.encode()) <= 75 for x in t.split("\r\n")))


if __name__ == "__main__":
    unittest.main()
