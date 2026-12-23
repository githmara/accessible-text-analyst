"""Testy wyboru analizy omorfi przy równych wagach (`_wybierz_analize_omorfi` w notatniku).

omorfi zna trzy odczyty PROPN formy „Putin” (Putta, Putti, Putin), wszystkie z wagą 0.
Do 2.2.3 wygrywał pierwszy z listy automatu: lemat *Putta* trafiał do keywords_tfidf.csv
i bramka przecieku gramatyki Księgi odrzucała cały folder (1.27 > 1.0, 2026-12-23).

Funkcja jest wycinana z notatnika przez `ast`, bo jego import uruchomiłby cały potok.
Odczyty poniżej to prawdziwe wyniki omorfi, więc runner CI nie potrzebuje automatów.

Uruchom:  python .github/scripts/test_lematy_omorfi.py   (tylko stdlib)
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ZRODLO = (ROOT / "accessible_text_analyst.py").read_text(encoding="utf-8")
NAZWA = "_wybierz_analize_omorfi"


def _funkcja():
    for wezel in ast.parse(ZRODLO).body:
        if isinstance(wezel, ast.FunctionDef) and wezel.name == NAZWA:
            ns = {}
            exec(compile(ast.Module([wezel], []), "notatnik", "exec"), ns)
            return ns[NAZWA]
    raise AssertionError(f"{NAZWA} zniknęła z notatnika")


PUTIN = [("PROPN", "Putta", "Case=Ins|Number=Plur", 0.0),
         ("PROPN", "Putti", "Case=Gen|Number=Sing", 0.0),
         ("PROPN", "Putin", "Case=Nom|Number=Sing", 0.0)]


class TestWyborAnalizy(unittest.TestCase):
    def setUp(self):
        self.wybierz = _funkcja()

    def test_putin_nie_jest_putta(self):
        # Cały odczyt, nie sam lemat: morfologia musi pochodzić z tej samej analizy.
        self.assertEqual(self.wybierz(PUTIN, "Putin"), PUTIN[2])

    def test_wielkosc_liter_nie_przeszkadza(self):
        self.assertEqual(self.wybierz(PUTIN, "putin")[1], "Putin")

    def test_lemat_spacy_spoza_remisu_zostawia_kolejnosc_automatu(self):
        self.assertEqual(self.wybierz(PUTIN, "Putinni"), PUTIN[0])

    def test_nizsza_waga_wygrywa_z_lematem_spacy(self):
        odczyty = [("NOUN", "samalaki", "", 10.0), ("NOUN", "sama", "", 0.0)]
        self.assertEqual(self.wybierz(odczyty, "samalaki")[1], "sama")

    def test_potok_uzywa_wyboru(self):
        # Definicja i wywołanie w komponencie omorfi_lemmas.
        self.assertIn(f"{NAZWA}(matching, tok.lemma_)", ZRODLO)
        self.assertNotIn("min(matching, key=", ZRODLO)


if __name__ == "__main__":
    unittest.main()
