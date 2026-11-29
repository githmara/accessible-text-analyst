"""Testy `ksiega_niedomowien.py tidy` (v2.2.1) — syntetyczna Księga w katalogu tymczasowym, bez omorfi i sieci.

Powrót do bloku, który ma już wpis (refren folderu się zmienił, więc ten sam blok dostał
nowy id i drugi wpis na końcu Księgi), zamyka `tidy --apply`: nowszy wpis zajmuje miejsce
i numer starego. Pilnujemy tego oraz kopii: zastąpiona narracja żyje już tylko w kopii,
więc kolejne `tidy --apply` nie może nadpisać kopii poprzedniego (do 2.2.0 nadpisywało
`*.bak` i stary wpis znikał bezpowrotnie).

Uruchom:  python .github/scripts/test_ksiega_tidy.py
"""

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ksiega_niedomowien as K  # noqa: E402

BOOK, TILA, AVAIN = "Sanomattomien_kirja.md", "Sanomattomien_kirja.tila.json", "Sanomattomien_kirja.avain.json"


def _sekcja(no, bid, folder, block):
    return (f"\n---\n\n## Merkintä {no} — {folder}\n\n<!-- kirja:id={bid} | folder={folder} "
            f"| block={block} | gaps=2/3 | date=2026-11-01 -->\n\nKATLA: X\n\nVIENO:\n\n> narracja {bid}\n")


class _Ksiega(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.exp = self.root / "export_results"
        self.exp.mkdir()
        self.state = {"blocks": {}, "entries": 0}
        self.key = {}
        (self.exp / BOOK).write_text("# Sanomattomien kirja\n\n*intro*\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def dopisz(self, bid, folder, block):
        """Jak judge: wpis na końcu Księgi, rekord na końcu tila.json, klucz w avain.json."""
        self.state["entries"] += 1
        no = self.state["entries"]
        with (self.exp / BOOK).open("a", encoding="utf-8") as fh:
            fh.write(_sekcja(no, bid, folder, block))
        self.state["blocks"][bid] = {"folder": folder, "block_no": block, "chant": f"C {bid}", "gaps": 3,
                                     "guessed": 1, "date": "2026-11-01", "status": "in_book", "entry": no}
        self.key[bid] = {"entry": no, "folder": folder, "open": {"1": "x"}, "removed_obvious": []}
        self.zapisz()

    def zapisz(self):
        (self.exp / TILA).write_text(json.dumps(self.state), encoding="utf-8")
        (self.exp / AVAIN).write_text(json.dumps(self.key), encoding="utf-8")

    def wczytaj(self):
        self.state = json.loads((self.exp / TILA).read_text(encoding="utf-8"))
        self.key = json.loads((self.exp / AVAIN).read_text(encoding="utf-8"))

    def tidy(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = K.main(["--root", str(self.root), "tidy", "--apply"])
        self.assertEqual(code, 0, out.getvalue())
        self.wczytaj()
        return out.getvalue()

    def kolejnosc(self, plik=BOOK):
        return re.findall(r"## Merkintä (\d+) — .*?kirja:id=([0-9a-f]{10})",
                          (self.exp / plik).read_text(encoding="utf-8"), re.S)


class TestPowrotDoBloku(_Ksiega):
    def test_nowszy_wpis_na_miejscu_starego(self):
        self.dopisz("aaaaaaaaa1", "A", 1)
        self.dopisz("bbbbbbbbb1", "B", 1)
        self.dopisz("aaaaaaaaf1", "A", 1)   # powrót do bloku 1 folderu A — wpis 3 na końcu
        self.tidy()
        self.assertEqual(self.kolejnosc(), [("1", "aaaaaaaaf1"), ("2", "bbbbbbbbb1")])
        self.assertEqual(self.state["entries"], 2)
        self.assertEqual(self.state["blocks"]["aaaaaaaaf1"]["replaces"], ["aaaaaaaaa1"])
        self.assertEqual({k: v["entry"] for k, v in self.key.items()}, {"aaaaaaaaf1": 1, "bbbbbbbbb1": 2})

    def test_drugie_tidy_nie_nadpisuje_kopii_pierwszego(self):
        self.dopisz("aaaaaaaaa1", "A", 1)
        self.dopisz("bbbbbbbbb1", "B", 1)
        self.dopisz("aaaaaaaaf1", "A", 1)
        out1 = self.tidy()
        self.assertIn(K.tr(K.UI_LANG, "kirja.tidy_done", count=1, entries=2, bak=".bak"), out1)
        self.dopisz("bbbbbbbbf1", "B", 1)   # drugi powrót, tym razem do bloku folderu B
        out2 = self.tidy()
        self.assertIn(K.tr(K.UI_LANG, "kirja.tidy_done", count=1, entries=2, bak=".2.bak"), out2)
        # narracja zastąpiona w pierwszym przebiegu przetrwała w swojej kopii…
        self.assertIn("narracja aaaaaaaaa1", (self.exp / (BOOK + ".bak")).read_text(encoding="utf-8"))
        self.assertIn("aaaaaaaaa1", json.loads((self.exp / (AVAIN + ".bak")).read_text(encoding="utf-8")))
        # …a kopia drugiego przebiegu to stan sprzed niego, z trzema plikami pod jednym numerem
        self.assertIn("narracja bbbbbbbbb1", (self.exp / (BOOK + ".2.bak")).read_text(encoding="utf-8"))
        for name in (BOOK, TILA, AVAIN):
            self.assertTrue((self.exp / (name + ".2.bak")).exists(), name)
        self.assertEqual(self.kolejnosc(), [("1", "aaaaaaaaf1"), ("2", "bbbbbbbbf1")])

    def test_wspolny_numer_gdy_brakuje_jednej_kopii(self):
        for name in (BOOK, TILA, AVAIN):
            (self.exp / name).write_text("{}", encoding="utf-8")
        (self.exp / (TILA + ".bak")).write_text("{}", encoding="utf-8")   # tylko jedna z trzech
        paths = [self.exp / n for n in (BOOK, TILA, AVAIN)]
        self.assertEqual(K.backup_suffix(paths), ".2.bak")

    def test_brakujacy_plik_nie_cofa_numeru_kopii(self):
        # audyt 2.2.1, U1: avain.json zniknął, ale jego .bak z dawnego przebiegu został
        self.dopisz("aaaaaaaaa1", "A", 1)
        self.dopisz("aaaaaaaaf1", "A", 1)
        (self.exp / (AVAIN + ".bak")).write_text('{"dawny": 1}', encoding="utf-8")
        (self.exp / AVAIN).unlink()
        out = self.tidy()
        self.assertIn(K.tr(K.UI_LANG, "kirja.tidy_done", count=1, entries=1, bak=".2.bak"), out)
        self.assertEqual((self.exp / (AVAIN + ".bak")).read_text(encoding="utf-8"), '{"dawny": 1}')
        self.assertFalse((self.exp / (BOOK + ".bak")).exists())


if __name__ == "__main__":
    unittest.main()
