"""Testy partii `ksiega_niedomowien.py <cmd> --all / --all-folders` (v2.2.2) — bez omorfi i sieci.

Filtr folderów (`evaluate_folder`) i wywołania modelu są podmienione; `judge` działa naprawdę
na syntetycznych pakietach, więc numeracja wpisów jest sprawdzana na prawdziwej Księdze.

Pilnujemy: prefiksów flag nie ma (`--all-f` nie znaczy `--all-folders`), błędne kombinacje
kończą się kodem 1 bez żadnej pracy, płatna partia pyta o koszt i bez konsoli wymaga `-y`,
błąd wywołania przerywa partię, odrzucony szkic nie, a `fill`/`judge` losują kolejność.

Uruchom:  python .github/scripts/test_ksiega_batch.py
"""

import builtins
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ksiega_niedomowien as K  # noqa: E402

A, B = "Kansio_A", "Kansio_B"


class _Partia(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.exp = self.root / "export_results"
        self.work = self.exp / K.WORK_DIR_NAME
        for f in (A, B):
            (self.exp / f).mkdir(parents=True)
        patch = mock.patch.object(K, "evaluate_folder", lambda d: {"ok": True, "reasons": []})
        patch.start()
        self.addCleanup(patch.stop)
        # sędzia luk używa lematów omorfi, którego runner CI nie ma; tu liczy się partia, nie lematy
        judge = mock.patch.object(K, "guessed", lambda answer, guess: answer.lower() == guess.strip().lower())
        judge.start()
        self.addCleanup(judge.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def pakiet(self, bid, folder, block, stage="guesses"):
        """Pakiet na etapie: packet | draft | blind | guesses (każdy kolejny zawiera poprzednie)."""
        d = self.work / bid
        d.mkdir(parents=True)
        K.save_json(d / "packet.json", {"id": bid, "folder": folder, "block_no": block, "chant": f"C{block} .",
                                        "roots": ["X"], "truth": {"sentences": ["Yksi lause.", "Toinen."]}})
        order = ["packet", "draft", "blind", "guesses"]
        if order.index(stage) >= 1:
            K.save_json(d / "draft.json", {"fragments": [
                {"text": "Mgła {{1}} tutaj.", "answer": "salaisuus"}, {"text": "Czysta mgła."}]})
        if order.index(stage) >= 2:
            K.save_json(d / "blind.json", {"id": bid, "chant": "C", "fragments": [{"text": "Mgła ____(1) tutaj."}]})
        if order.index(stage) >= 3:
            K.save_json(d / "guesses.json", {"guesses": {"1": "nie wiem"}})
        return d

    def run_main(self, *argv, answer=None):
        out = io.StringIO()
        fake_input = mock.patch.object(builtins, "input", side_effect=EOFError if answer is None else [answer])
        with contextlib.redirect_stdout(out), fake_input:
            code = K.main(["--root", str(self.root), *argv])
        return code, out.getvalue()

    def wpisy(self):
        book = self.exp / f"{K.BOOK_NAME}.md"
        return re.findall(r"kirja:id=([0-9a-f]{10})", book.read_text(encoding="utf-8")) if book.exists() else []


class TestFlagi(_Partia):
    def test_prefiks_flagi_jest_odrzucany(self):
        for argv in (["fill", "--all-f"], ["judge", "--all-fold"], ["prepare", "--all-f"], ["prepare", "--lim", "2"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    K.main(["--root", str(self.root), *argv])
                self.assertEqual(cm.exception.code, 2)

    def test_bledne_kombinacje(self):
        self.pakiet("aaaaaaaaa1", A, 1)
        cases = [(["judge", "--all"], "batch_err_needs_folder"),
                 (["judge", "--all", "--all-folders", A], "batch_err_both"),
                 (["judge", "--all-folders", A], "batch_err_no_arg"),
                 (["draft", "--all", A, "--force"], "batch_err_force"),
                 (["prepare", "--all"], "batch_err_needs_folder"),
                 (["prepare", "--all-folders", "--folder", A], "batch_err_no_arg")]
        for argv, key in cases:
            with self.subTest(argv=argv):
                code, out = self.run_main(*argv)
                self.assertEqual(code, 1, out)
                self.assertIn(K.tr(K.UI_LANG, f"kirja.{key}", cmd=argv[0]).split("{")[0][:30], out)
        self.assertEqual(self.wpisy(), [])


class TestJudgeLosowo(_Partia):
    def test_kolejnosc_wpisow_to_wypisana_kolejnosc(self):
        ids = [f"aaaaaaaa{n:02x}" for n in range(1, 7)]
        for n, bid in enumerate(ids, 1):
            self.pakiet(bid, A, n)
        self.pakiet("bbbbbbbbb1", B, 1)
        code, out = self.run_main("judge", "--all", "Kansio_A", "--seed", "7")
        self.assertEqual(code, 0, out)
        printed = re.findall(r"\d+\. ([0-9a-f]{10})  ::", out)
        self.assertEqual(sorted(printed), ids)            # tylko folder A, każdy raz
        self.assertEqual(self.wpisy(), printed)           # numery wpisów idą za wylosowaną kolejnością
        self.assertNotEqual(printed, ids)                 # ziarno 7 tasuje (gdyby nie, test nic nie mówi)
        self.assertNotIn("bbbbbbbbb1", self.wpisy())

    def test_to_samo_ziarno_ta_sama_kolejnosc(self):
        orders = []
        for _ in range(2):
            self.tearDown(); self.setUp()
            for n in range(1, 6):
                self.pakiet(f"aaaaaaaa{n:02x}", A, n)
            _, out = self.run_main("judge", "--all", A, "--seed", "3")
            orders.append(self.wpisy())
        self.assertEqual(orders[0], orders[1])

    def test_all_folders_bierze_oba_foldery_i_pomija_niegotowe(self):
        self.pakiet("aaaaaaaaa1", A, 1)
        self.pakiet("bbbbbbbbb1", B, 1)
        self.pakiet("aaaaaaaaa2", A, 2, stage="blind")    # bez guesses.json: nie dla judge
        code, out = self.run_main("judge", "--all-folders", "--seed", "1")
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(self.wpisy()), ["aaaaaaaaa1", "bbbbbbbbb1"])


class _Platna(_Partia):
    def setUp(self):
        super().setUp()
        settings = SimpleNamespace(model="m-test", endpoint="https://example.invalid", provider="openrouter")
        p = mock.patch.object(K, "_llm", lambda args, role: (settings, None))
        p.start()
        self.addCleanup(p.stop)
        self.calls = []

    def fake(self, codes):
        """Podmiana komendy: zapisuje pakiet i zwraca kolejny kod; 'call' = błąd wywołania."""
        it = iter(codes)

        def run(args):
            self.calls.append(Path(args.packet).name)
            code = next(it)
            if code == "call":
                args.call_failed = True
                return 1
            return code
        return run


class TestPlatnaPartia(_Platna):
    def test_bez_konsoli_wymaga_y_i_nic_nie_wysyla(self):
        for n in (1, 2):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="blind")
        with mock.patch.dict(K._BATCH_CMDS, fill=self.fake([0, 0])):
            code, out = self.run_main("fill", "--all", A)
        self.assertEqual(code, 1, out)
        self.assertEqual(self.calls, [])
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_summary", cmd="fill", count=2, scope=A, calls=6,
                           model="m-test", endpoint="https://example.invalid"), out)  # 2 pakiety x 3 próby
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_need_yes", cmd="fill"), out)

    def test_odpowiedz_inna_niz_y_anuluje(self):
        self.pakiet("aaaaaaaaa1", A, 1, stage="blind")
        with mock.patch.dict(K._BATCH_CMDS, fill=self.fake([0])):
            code, out = self.run_main("fill", "--all", A, answer="tak")
        self.assertEqual((code, self.calls), (0, []))
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_cancelled"), out)

    def test_y_z_konsoli_uruchamia(self):
        self.pakiet("aaaaaaaaa1", A, 1, stage="blind")
        with mock.patch.dict(K._BATCH_CMDS, fill=self.fake([0])):
            code, _ = self.run_main("fill", "--all", A, answer="Y")
        self.assertEqual((code, self.calls), (0, ["aaaaaaaaa1"]))

    def test_blad_wywolania_przerywa_partie(self):
        for n in (1, 2, 3):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="blind")
        with mock.patch.dict(K._BATCH_CMDS, fill=self.fake([0, "call", 0])):
            code, out = self.run_main("fill", "--all", A, "-y", "--seed", "2")
        self.assertEqual(code, 1, out)
        self.assertEqual(len(self.calls), 2)              # trzeci pakiet nie zapłacił za ten sam błąd
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_aborted", done=1, count=3), out)

    def test_odrzucony_szkic_nie_przerywa_i_daje_kod_4(self):
        for n in (1, 2, 3):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="packet")
        self.pakiet("aaaaaaaaa4", A, 4, stage="draft")    # niezapieczętowany szkic: partia go nie rusza
        with mock.patch.dict(K._BATCH_CMDS, draft=self.fake([4, 0, 4])):
            code, out = self.run_main("draft", "--all", A, "-y")
        self.assertEqual(code, 4, out)
        self.assertEqual(self.calls, ["aaaaaaaaa1", "aaaaaaaaa2", "aaaaaaaaa3"])  # draft: kolejność bloków
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_skipped_drafts", count=1), out)
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_done", cmd="draft", ok=1, count=3), out)

    def test_draft_ostrzega_o_zdaniach_zrodla(self):
        for n in (1, 2):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="packet")
        with mock.patch.dict(K._BATCH_CMDS, draft=self.fake([0, 0])):
            _, out = self.run_main("draft", "--all", A, "-y")
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_privacy", count=4, endpoint="https://example.invalid"), out)


class TestPoAudycie(_Platna):
    """Znaleziska audytu 2.2.2: M1, M2, L1, L2."""

    def test_fill_pomija_pakiet_z_guesses_i_folder_bez_filtrow(self):
        self.pakiet("aaaaaaaaa1", A, 1, stage="blind")
        self.pakiet("aaaaaaaaa2", A, 2, stage="guesses")  # czeka na judge: drugi fill = druga opłata
        self.pakiet("bbbbbbbbb1", B, 1, stage="blind")    # folder B już nie przechodzi filtrów
        ok = mock.patch.object(K, "evaluate_folder", lambda d: {"ok": d.name != B, "reasons": ["x"]})
        with ok, mock.patch.dict(K._BATCH_CMDS, fill=self.fake([0])):
            code, out = self.run_main("fill", "--all-folders", "-y")
        self.assertEqual((code, self.calls), (0, ["aaaaaaaaa1"]), out)
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_skipped_guesses", count=1), out)
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_skipped_folders", count=1, folders=B), out)

    def test_wielkosc_liter_w_nazwie_folderu(self):
        if not (self.exp / A.lower()).is_dir():
            self.skipTest("system plików rozróżnia wielkość liter — resolve_folder i tak odmówi")
        self.pakiet("aaaaaaaaa1", A, 1)
        code, out = self.run_main("judge", "--all", A.lower())
        self.assertEqual((code, self.wpisy()), (0, ["aaaaaaaaa1"]), out)

    def test_ctrl_c_daje_podsumowanie_i_kod_130(self):
        for n in (1, 2, 3):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="blind")

        def run(args, seen=[]):
            seen.append(1)
            if len(seen) == 2:
                raise KeyboardInterrupt
            return 0
        with mock.patch.dict(K._BATCH_CMDS, fill=run):
            code, out = self.run_main("fill", "--all", A, "-y")
        self.assertEqual(code, 130, out)
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_interrupted", done=1, count=3), out)
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_done", cmd="fill", ok=1, count=3), out)

    def test_prepare_partia_z_limitem_to_blad(self):
        code, out = self.run_main("prepare", "--all", A, "--limit", "2")
        self.assertEqual(code, 1, out)
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_err_limit"), out)


class TestLimit(_Platna):
    """v2.2.3: `<cmd> --limit N` = N losowych gotowych pakietów; bez folderu ze wszystkich."""

    def test_judge_limit_bez_folderu_losuje_ze_wszystkich(self):
        for n in range(1, 5):
            self.pakiet(f"aaaaaaaaa{n}", A, n)
            self.pakiet(f"bbbbbbbbb{n}", B, n)
        code, out = self.run_main("judge", "--limit", "3", "--seed", "5")
        self.assertEqual(code, 0, out)
        got = self.wpisy()
        self.assertEqual(len(got), 3)
        self.assertEqual({g[0] for g in got}, {"a", "b"})   # ziarno 5 bierze z obu folderów
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_limited", count=3, total=8, cmd="judge"), out)

    def test_ten_sam_seed_ten_sam_wybor(self):
        picks = []
        for _ in range(2):
            self.tearDown(); self.setUp()
            for n in range(1, 7):
                self.pakiet(f"aaaaaaaaa{n}", A, n, stage="blind")
            with mock.patch.dict(K._BATCH_CMDS, fill=self.fake([0, 0])):
                self.run_main("fill", "--limit", "2", "-y", "--seed", "11")
            picks.append(self.calls)
        self.assertEqual(picks[0], picks[1])
        self.assertEqual(len(picks[0]), 2)

    def test_fill_limit_koszt_dla_n_pakietow(self):
        for n in range(1, 6):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="blind")
        with mock.patch.dict(K._BATCH_CMDS, fill=self.fake([])):
            code, out = self.run_main("fill", "--limit", "2")
        self.assertEqual((code, self.calls), (1, []), out)  # bez konsoli: nic nie wysłane
        self.assertIn(K.tr(K.UI_LANG, "kirja.batch_summary", cmd="fill", count=2,
                           scope=K.tr(K.UI_LANG, "kirja.batch_scope_all"), calls=6,
                           model="m-test", endpoint="https://example.invalid"), out)

    def test_draft_limit_w_folderze_w_kolejnosci_blokow(self):
        for n in range(1, 7):
            self.pakiet(f"aaaaaaaaa{n}", A, n, stage="packet")
        self.pakiet("bbbbbbbbb1", B, 1, stage="packet")
        with mock.patch.dict(K._BATCH_CMDS, draft=self.fake([0, 0, 0])):
            code, out = self.run_main("draft", "--all", A, "--limit", "3", "-y", "--seed", "4")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.calls), 3)
        self.assertTrue(all(c.startswith("a") for c in self.calls))
        self.assertEqual(self.calls, sorted(self.calls))      # draft: wybór losowy, kolejność bloków

    def test_limit_wiekszy_niz_gotowe_bierze_wszystkie(self):
        self.pakiet("aaaaaaaaa1", A, 1)
        code, out = self.run_main("judge", "--limit", "5")
        self.assertEqual((code, self.wpisy()), (0, ["aaaaaaaaa1"]), out)
        self.assertNotIn(K.tr(K.UI_LANG, "kirja.batch_limited", count=1, total=1, cmd="judge")[:20], out)

    def test_bledne_limity(self):
        self.pakiet("aaaaaaaaa1", A, 1)
        for argv, key in ((["judge", "--limit", "0"], "batch_err_limit_value"),
                          (["judge", "--all", A, "--limit", "-1"], "batch_err_limit_value"),
                          (["judge", "aaaaaaaaa1", "--limit", "1"], "batch_err_limit_packet"),
                          (["draft", "aaaaaaaaa1", "--force", "--limit", "1"], "batch_err_limit_packet"),
                          (["draft", "--limit", "2", "--force"], "batch_err_force")):
            with self.subTest(argv=argv):
                code, out = self.run_main(*argv)
                self.assertEqual(code, 1, out)
                self.assertIn(K.tr(K.UI_LANG, f"kirja.{key}", cmd=argv[0]), out)
        self.assertEqual(self.wpisy(), [])

    def test_pojedynczy_pakiet_bez_limitu_dziala_jak_dawniej(self):
        self.pakiet("aaaaaaaaa1", A, 1)
        self.pakiet("aaaaaaaaa2", A, 2)
        code, out = self.run_main("judge", "aaaaaaaaa2")
        self.assertEqual((code, self.wpisy()), (0, ["aaaaaaaaa2"]), out)


class TestPrepare(_Partia):
    def test_prepare_all_bez_limitu(self):
        blocks = [{"id": f"aaaaaaaaa{n}", "folder": A, "block_no": n, "chant": "C .", "roots": [],
                   "truth": {"sentences": []}} for n in range(1, 5)]
        with mock.patch.object(K, "build_blocks", lambda folder: (blocks, {})):
            code, out = self.run_main("prepare", "--all", A)
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(p.name for p in self.work.iterdir()), [b["id"] for b in blocks])


class TestZnacznikLuki(unittest.TestCase):
    """v2.3.0: uszkodzony znacznik ({{2b}}, {{1_}}) nie przechodzi po cichu do Księgi."""

    def bledy(self, tekst, answer=""):
        frags = [{"text": f"Mgła {{{{{n}}}}} tutaj.", "answer": f"salaisuus{n}"} for n in (1, 2, 3)]
        frags.append({"text": tekst, "answer": answer})
        truth = SimpleNamespace(paras=["Aivan toinen lause."], contains=lambda a: True)
        with mock.patch.object(K, "lemmas", lambda w: {w}):
            errors, _ = K.validate_draft({"roots": ["X"]}, {"fragments": frags}, truth)
        return errors

    def test_uszkodzone(self):
        for tekst, znacznik in (("Tuuli {{2b}} vie.", "{{2b}}"), ("Tuuli {{1_}} vie.", "{{1_}}"),
                                ("Tuuli {4} vie.", "{4}"), ("Tuuli {{4} vie.", "{{4}"),
                                ("Tuuli {{ 4 }} vie.", "{{"), ("Tuuli 4}} vie.", "}}"),
                                ("Tuuli ____(4) vie.", "____(4)")):
            with self.subTest(tekst=tekst):
                self.assertIn(("err_broken_gap", {"k": 4, "marker": znacznik}), self.bledy(tekst))

    def test_uszkodzony_obok_poprawnego(self):
        self.assertIn(("err_broken_gap", {"k": 4, "marker": "{{4b}}"}),
                      self.bledy("Tuuli {{4}} ja {{4b}} vie.", "lumi"))

    def test_poprawne_przechodza(self):
        for tekst, ans in (("[whispers] Tuuli {{4}} vie — savu…", "lumi"), ("Pelkkää sumua (ja lunta).", "")):
            with self.subTest(tekst=tekst):
                self.assertEqual(self.bledy(tekst, ans), [])

    def test_komunikat_dla_modelu(self):
        tekst = K._render(K.MODEL_LANG, [("err_broken_gap", {"k": 4, "marker": "{{2b}}"})])[0]
        self.assertIn('"{{2b}}"', tekst)

    def test_komunikat_pokazuje_poprawny_wzor_w_kazdym_jezyku(self):
        for plik in sorted((ROOT / "dictionaries").glob("*/reports.yaml")):
            with self.subTest(jezyk=plik.parent.name):
                tekst = K._render(plik.parent.name, [("err_broken_gap", {"k": 4, "marker": "{4}"})])[0]
                self.assertIn(" {{1}}", tekst)
                self.assertNotIn("{{{", tekst)


class TestEffortSzkicu(_Partia):
    """Od configu do wysłanego żądania: `_llm` → `cmd_draft` → `chat_json`."""

    def wyslany_effort(self, provider, model, effort):
        for pamiec in (K.llm_klient._NO_EFFORT, K.llm_klient._THINKING_WARNED):
            pamiec.clear()
        szkic = json.dumps({"fragments": [
            {"text": f"{s} {{{{{n}}}}}.", "answer": a}
            for n, (s, a) in enumerate((("A", "yksi"), ("B", "kaksi"), ("C", "kolme")), 1)] + [{"text": "D."}]})
        wyslane = []

        def create(**kw):
            wyslane.append(kw)
            msg = SimpleNamespace(content=szkic, refusal=None, reasoning="mysl")
            return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="stop")], usage=None)

        klient = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        cfg = {"llm_provider": provider, "llm_model": model, "llm_base_url": "http://x.invalid/v1",
               "kirja_drafter_effort": effort}
        bid = f"{len(list(self.work.glob('*'))) + 1:010x}"
        d = self.pakiet(bid, A, 1, stage="packet")
        truth = SimpleNamespace(paras=["Yksi lause."], contains=lambda a: True)
        with mock.patch.object(K, "_read_config", lambda: cfg), \
                mock.patch.object(K.llm_klient, "build_client", lambda s, l: klient), \
                mock.patch.object(K, "Truth", lambda f: truth), mock.patch.object(K, "lemmas", lambda w: {w}):
            kod, out = self.run_main("draft", bid)
        self.assertEqual(kod, 0, out)
        self.assertEqual(len(wyslane), 1, out)
        naglowek = (d / "draft_thinking_1.txt").read_text(encoding="utf-8")
        return wyslane[0], naglowek

    def test_effort_z_configu_dochodzi_do_zadania(self):
        claude = "anthropic/claude-sonnet-5.6"
        for effort, oczekiwany in (("medium", "medium"), ("", "high")):
            with self.subTest(effort=effort):
                kw, naglowek = self.wyslany_effort("openrouter", claude, effort)
                self.assertEqual(kw["extra_body"]["reasoning"], {"effort": oczekiwany})
                self.assertIn(f"effort: {oczekiwany}\n", naglowek)

    def test_model_nieczytelny_dostaje_low_a_compat_nic(self):
        kw, _ = self.wyslany_effort("openrouter", "openai/gpt-6.1-sol", "high")
        self.assertEqual(kw["extra_body"]["reasoning"], {"effort": "low"})
        kw, _ = self.wyslany_effort("openai_compat", "lokalny", "high")
        self.assertNotIn("reasoning", kw.get("extra_body") or {})
        self.assertNotIn("reasoning_effort", kw)


if __name__ == "__main__":
    unittest.main()
