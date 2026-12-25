"""Księga Niedomówień (fiń. Sanomattomien kirja) — kryptograficzny dziennik z Północy.

Narzędzie pomocnicze dla skilla `ksiega-niedomowien`. Część deterministyczna
(filtry, podział na bloki, źródło prawdy, sędzia, księga) jest tutaj; część
twórcza (mglisty kontekst z lukami) i ślepe wypełnianie luk robi LLM.

Przepływ jednego bloku:
    scan     -> które foldery z export_results/ się kwalifikują (i dlaczego nie)
    prepare  -> pakiet roboczy: korzenie bloku + fragment źródła prawdy
    draft    -> (opcjonalnie) szkic przez API (draft.json) + seal; po odrzuceniu
                do 2 powtórek z zarzutami walidatora — zamiast agenta ze skillem
    seal     -> walidacja szkicu LLM (draft.json) i zapis ślepej wersji (blind.json)
    fill     -> (opcjonalnie) ślepe zgadywanie przez API (guesses.json) i od razu
                judge — zamiast osobnego agenta platformy
    judge    -> porównanie zgadywań (guesses.json) z prawdą; odgadnięte fragmenty
                znikają, reszta trafia przyrostowo do księgi (samodzielnie: po
                ślepym subagencie)
    status   -> stan księgi i otwartych pakietów

Partie (v2.2.2, opt-in): `prepare|draft|seal|fill|judge --all <folder>` bierze wszystkie
bloki jednego folderu gotowe do danego etapu, `--all-folders` wszystkie foldery naraz
(świadomie bez skrótu: argparse ma tu wyłączone prefiksy flag). `draft` i `fill` w partii
pokazują koszt i pytają y/n (bez konsoli: `-y`); `fill` i `judge` losują kolejność, więc
numery wpisów nie idą po kolei blokami źródła. `--limit N` (v2.2.3) zawęża partię
draft/seal/fill/judge do N losowych gotowych pakietów; bez nazwy folderu losuje ze wszystkich.
Agent ze skillem nie używa `draft`/`fill` w partii — szkic pisze sam, a zgaduje świeży
subagent; `judge --all` wolno.

Lokalizacja (konwencja repo): komunikaty konsoli = tr(UI_LANG, "kirja.*")
z dictionaries/{lang}/reports.yaml; treść Księgi = tr(BOOK_LANG, "book.*")
z dictionaries/{lang}/shamanic.yaml. BOOK_LANG to zawsze "fi", bo filtry
wpuszczają wyłącznie fińskie korpusy.

Wejście: wyłącznie podfoldery export_results/ z fińską nazwą, `<html lang="fi">`
w accessible_text.html, plikiem audio_scripts/raw_roots_chant.txt i bez
"przecieku gramatyki" (dane sprzed podłączenia omorfi są odrzucane).
Źródło prawdy: accessible_text.html ORAZ accessible_text.docx (odpowiedź do luki
musi występować w obu).

Zależności: omorfi (+ automaty *.hfst w katalogu repo) — wymagane, bo bez
analizatora nie da się sprawdzić, czy dane są pozbawione gramatyki. PyYAML
(twarda zależność repo od v1.1). HTML i DOCX czytane biblioteką standardową.
`draft` / `fill` dodatkowo: openai + python-dotenv (już w requirements.txt);
provider i klucz wybiera llm_klient.py (kirja_llm_provider / llm_provider).
"""

import argparse
import hashlib
import html as html_lib
import json
import os
import random
import re
import shutil
import sys
import unicodedata
import zipfile
from datetime import date
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

import llm_klient
# `t` jest tu często nazwą zmiennej pętli (tokeny), więc alias `tr`.
from shamanic_locale import get_ui_lang, t as tr

ROOT = Path(__file__).resolve().parent
UI_LANG = get_ui_lang()
BOOK_LANG = "fi"
BOOK_NAME = "Sanomattomien_kirja"
WORK_DIR_NAME = "_kirja_tyotila"

# Kolejność inna niż w notebooku: chant i tekst są tu sprowadzane do małych liter,
# a wariant "recased" daje wtedy fałszywe odczyty nazw własnych (onet -> One).
OMORFI_MODEL_CANDIDATES = [
    "omorfi.describe.hfst",
    "omorfi.analyse.hfst",
    "omorfi_recased.describe.hfst",
]

# --- progi (dobrane na realnych danych z export_results, patrz SKILL.md) ---
NAME_FI_MIN = 0.5          # odsetek tokenów nazwy folderu znanych omorfi
CHANT_FI_MIN = 0.6         # odsetek słów chantu rozpoznanych jako fińskie
GRAMMAR_LEAK_MAX = 1.0     # (B + 2*G) na 100 terminów TF-IDF; powyżej = dane sprzed omorfi
BLOCK_MIN, BLOCK_MAX = 3, 6
WINDOW_PARAS = 2           # korzenie bloku muszą współwystępować w ≤ 2 sąsiednich akapitach
TRUTH_MAX_CHARS = 1600
GAPS_MIN, FRAGMENTS_MIN, FRAGMENTS_MAX = 3, 4, 9
COPY_NGRAM = 7             # tyle kolejnych słów wspólnych ze źródłem = kopiowanie
DRAFT_RETRIES = 2          # powtórki `draft` z zarzutami po odrzuceniu (łącznie 3 próby)
FILL_RETRIES = 2           # powtórki `fill` po nieużytecznej odpowiedzi (łącznie 3 próby)
ALL_LIMIT = 10 ** 9        # `prepare --all` / `--all-folders`: bez limitu pakietów
YES_ANSWERS = {"y", "yes"}  # pytanie o koszt partii: wszystko inne = nie
MODEL_LANG = "en"          # zarzuty dla modelu: angielskie instrukcje są wykonywane rzetelniej
# Effort myślenia per rola (decyzja maintainera 2026-11-16). Modele rozumujące
# myślą zawsze, a brak pola = effort domyślny providera, za który płacimy (patrz
# llm_klient.EFFORT_PROVIDERS). Drafter `high`: więcej szans na trzymanie się
# reguły o realnych osobach (jedyna reguła promptu bez walidacji w kodzie).
# Filler `low`: ślepe zgadywanie słowa ma być odruchem, nie rozważaniem.
# Effort draftera nadpisuje config `kirja_drafter_effort` (v2.3.0).
DRAFTER_EFFORT = "high"
FILLER_EFFORT = "low"
EFFORT_CHOICES = ("default", "low", "medium", "high", "xhigh")

CONTENT_UPOS = {"NOUN", "PROPN", "VERB", "ADJ", "NUM"}
GAP_RE = re.compile(r"\{\{(\d+)\}\}")
# Ślad znacznika, którego GAP_RE nie rozpoznał ({{2b}}, {{1_}}, {3}), albo luka
# wpisana od razu w kształcie ślepej wersji (____(2)): `fill` i Księga
# przepuściłyby je dosłownie. Szukany po zdjęciu poprawnych znaczników.
BROKEN_GAP_RE = re.compile(r"\{+[^{}\s]*\}*|\}+|_{2,}(?:\(\d*\))?")
WORD_RE = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿĀ-žА-яЁё]+(?:-[0-9A-Za-zÀ-ÖØ-öø-ÿĀ-žА-яЁё]+)*")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+(?=[\"“”'(]?[A-ZÄÖÅ0-9])")

HEADER_FALLBACK_RE = [
    re.compile(r"^-{2,}.*-{2,}$"),
    re.compile(r"^(TTS|Instrukcja TTS|Istruzione TTS|Инструкция TTS)\b", re.I),
]


class Refusal(Exception):
    """Twarda odmowa — folder nie spełnia filtrów Księgi."""


# ==========================================
# omorfi
# ==========================================

_OMORFI = None


def omorfi():
    global _OMORFI
    if _OMORFI is not None:
        return _OMORFI
    try:
        from omorfi.omorfi import Omorfi
    except ImportError:
        sys.exit(tr(UI_LANG, "kirja.err_no_omorfi"))
    model = next((ROOT / p for p in OMORFI_MODEL_CANDIDATES if (ROOT / p).exists()), None)
    if model is None:
        sys.exit(tr(UI_LANG, "kirja.err_no_automata"))
    om = Omorfi()
    om.load_analyser(str(model))
    _OMORFI = om
    return om


@lru_cache(maxsize=131072)
def analyses(surf):
    """Krotki (lemma, UPOS) ze skończoną wagą; pusta krotka = słowo nieznane omorfi."""
    from omorfi.token import Token
    tok = Token.fromsurf(surf)
    omorfi().analyse(tok)
    out = []
    for a in tok.analyses:
        raw = a.raw or ""
        if a.weight == float("inf") or "GUESS=UNKNOWN" in raw:
            continue
        # BLACKLIST=TOOSHORTFORCOMPOUND dotyczy członu złożenia: samodzielne "maa"
        # też go nosi i jest poprawne; odrzucamy tylko złożenia z takim członem
        # (śmieciowe "kapinsk" -> kappi+SK).
        if "BLACKLIST" in raw and "BOUNDARY=COMPOUND" in raw:
            continue
        lemma = "".join(a.get_lemmas() or [])
        if not lemma:
            continue
        if "-" in lemma and "-" not in surf:
            lemma = lemma.replace("-", "")
        out.append((lemma.lower(), a.get_upos()))
    return tuple(out)


def lemmas(surf):
    return {l for l, _ in analyses(surf.lower())}


def common_lemmas(surf):
    """Lematy bez odczytów wyłącznie jako nazwa własna.

    Słownik nazw omorfi jest najsłabszy (i w wariancie recased zgaduje nazwy dla
    małych liter), więc do oceny gramatyki słowo z samymi odczytami PROPN
    traktujemy jak nieznane — tak samo jak nazwiska z transkrypcji.
    """
    an = analyses(surf.lower())
    if an and all(u == "PROPN" for _, u in an):
        return set()
    return {l for l, _ in an}


def fold(s):
    """Usuwa diakrytyki obce dla fińskiego (ń→n, ł→l), zostawia ä/ö/å."""
    s = s.lower().replace("ł", "l")
    out = []
    for ch in s:
        if ch in "äöå":
            out.append(ch)
            continue
        out.append("".join(c for c in unicodedata.normalize("NFD", ch) if not unicodedata.combining(c)))
    return "".join(out)


# ==========================================
# Źródło prawdy: accessible_text.html + .docx
# ==========================================

class _ParaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lang, self.paras, self._cur = None, [], None

    def handle_starttag(self, tag, attrs):
        if tag == "html":
            self.lang = (dict(attrs).get("lang") or "").lower() or None
        elif tag == "p":
            self._cur = []

    def handle_endtag(self, tag):
        if tag == "p" and self._cur is not None:
            text = re.sub(r"\s+", " ", "".join(self._cur)).strip()
            if text:
                self.paras.append(text)
            self._cur = None

    def handle_data(self, data):
        if self._cur is not None:
            self._cur.append(data)


def read_html(path):
    p = _ParaParser()
    p.feed(path.read_text(encoding="utf-8", errors="replace"))
    return p.lang, p.paras


def read_docx(path):
    xml = zipfile.ZipFile(path).read("word/document.xml").decode("utf-8")
    paras = []
    for para in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        if re.search(r'<w:pStyle w:val="(Heading|Title)', para):
            continue  # nagłówek H1 dokładany przez notebook
        text = "".join(re.findall(r"<w:t(?: [^>]*)?>(.*?)</w:t>", para, flags=re.S))
        text = re.sub(r"\s+", " ", html_lib.unescape(text)).strip()
        if text:
            paras.append(text)
    return paras


def norm_space(s):
    return re.sub(r"\s+", " ", s).strip().lower()


class Truth:
    """Obie wersje accessible_text. Akapity z HTML; DOCX jako kontrola krzyżowa."""

    def __init__(self, folder):
        h, d = folder / "accessible_text.html", folder / "accessible_text.docx"
        self.lang, self.paras, docx_paras = None, [], []
        if h.exists():
            self.lang, self.paras = read_html(h)
        if d.exists():
            docx_paras = read_docx(d)
            if not self.paras:
                self.paras = docx_paras
        self.has_html, self.has_docx = h.exists(), d.exists()
        self.html_text = norm_space(" ".join(self.paras)) if self.has_html else ""
        self.docx_text = norm_space(" ".join(docx_paras))
        self.versions_agree = (not (self.has_html and self.has_docx)
                               or [norm_space(p) for p in self.paras] == [norm_space(p) for p in docx_paras]
                               or [norm_space(p) for p in self.paras] == [norm_space(p) for p in docx_paras[1:]])

    def contains(self, span):
        s = norm_space(span)
        texts = [t for t in (self.html_text, self.docx_text) if t]
        return bool(texts) and all(s in t for t in texts)


# ==========================================
# raw_roots_chant.txt
# ==========================================

@lru_cache(maxsize=1)
def known_header_lines():
    lines = set()
    try:
        import yaml
        for f in (ROOT / "dictionaries").glob("*/shamanic.yaml"):
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            hdr = ((data.get("roots") or {}).get("header")) or ""
            lines |= {ln.strip() for ln in hdr.splitlines() if ln.strip()}
    except Exception:
        pass
    return lines


def parse_chant(path):
    """Zwraca (lista korzeni w kolejności, usunięte linie nagłówka, linie nierozpoznane)."""
    roots, header, junk = [], [], []
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw.strip().lstrip("﻿")
        if not line:
            continue
        if line in known_header_lines() or any(r.search(line) for r in HEADER_FALLBACK_RE):
            header.append(line)
            continue
        if line.endswith(" .") or line.endswith("."):
            parts = [p.strip() for p in line.rstrip(".").split(" . ")]
            parts = [p for p in parts if p]
            if parts and all(p == p.upper() for p in parts):
                roots.extend(parts)
                continue
        junk.append(line)
    return roots, header, junk


# ==========================================
# Filtry
# ==========================================

def classify_word(w):
    """'base' — forma słownikowa; 'inflected' — fińska forma odmieniona; 'unknown'."""
    parts = w.lower().split()
    res = []
    for p in parts:
        L = common_lemmas(p)
        res.append("unknown" if not L else ("base" if p in L else "inflected"))
    if "inflected" in res:
        return "inflected"
    return "base" if "base" in res else "unknown"


def is_content(w):
    for p in w.lower().split():
        an = analyses(p)
        if not an:
            continue  # nazwy własne i transkrypcje Whispera — treść
        if not any(l == p and u in CONTENT_UPOS for l, u in an):
            return False
    return True


_SENT_END_RE = re.compile(r"""[.!?…:;]["'»”)\]]*\s*$|^\s*["'«„“(\[]*\s*$""")


def source_names(paras):
    """Słowa (małymi literami) poświadczone w źródle jako imię: z wielkiej litery
    w środku zdania i z odczytem PROPN omorfi dla tej formy (Anna, Satu).

    TF-IDF w notatniku obniża wielkość liter, więc lemat PROPN *Anna* trafia do
    keywords jako *anna* i bez tego wyglądałby jak rozkaźnik od antaa.
    """
    names = set()
    for p in paras:
        for m in WORD_RE.finditer(p):
            w = m.group(0)
            # ogon 8 znaków: sam cudzysłów/spacje = początek akapitu (ostrożnie)
            if "-" in w or not w[:1].isupper() or _SENT_END_RE.search(p[max(0, m.start() - 8):m.start()]):
                continue
            if any(u == "PROPN" for _, u in analyses(w)):
                names.add(w.lower())
    return names


def grammar_leak(folder, para_tokens, names=frozenset()):
    """Wskaźnik przecieku gramatyki liczony na pełnym keywords_tfidf.csv.

    B = znane fińskie formy odmienione (lemmatyzator nie uciął końcówki),
    G = śmieciowe lematy spaCy (np. *mietia* ← mieti, omorfi: miettiä).
    `names` (source_names) nie liczą się do B: to imiona po obniżeniu liter.
    """
    import csv
    kw = folder / "keywords_tfidf.csv"
    terms = []
    if kw.exists():
        with kw.open(encoding="utf-8-sig") as f:
            terms = [r.get("term", "") for r in csv.DictReader(f)]
    if not terms:
        roots, _, _ = parse_chant(folder / "audio_scripts" / "raw_roots_chant.txt")
        terms = [r.lower() for r in roots]
    words = {p.lower() for t in terms for p in t.split()}
    toks = sorted(para_tokens)
    B = sorted(w for w in words
               if w not in names and common_lemmas(w) and w not in common_lemmas(w))
    G = []
    for w in words:
        if common_lemmas(w) or len(w) < 4:
            continue
        stem = w[:max(3, len(w) - 2)]
        cands = [s for s in toks if s.startswith(stem)]
        if cands and all(common_lemmas(s) for s in cands):
            G.append(w)
    rate = (len(B) + 2 * len(G)) / max(1, len(terms)) * 100
    return rate, B, sorted(G)


_OMORFI_META_RE = re.compile(r'<meta name="ata-omorfi" content="(\w+)">')


def omorfi_in_report(folder):
    """Czy omorfi poprawiał lematy w przebiegu, z którego są eksporty folderu.

    Świadek: znacznik `ata-omorfi` w analysis_report.html, który generate_report.py
    pisze dopiero po bramce źródła (wyjścia notatnika = źródło z configu = ten
    folder). 'active' | 'inactive' | 'absent' — z raportu; None — raportu brak,
    jest sprzed znacznika albo starszy niż keywords_tfidf.csv (notatnik puszczono
    ponownie bez raportu), więc nic o tym przebiegu nie mówi.
    """
    rep, kw = folder / "analysis_report.html", folder / "keywords_tfidf.csv"
    if not rep.is_file():
        return None
    if kw.is_file() and kw.stat().st_mtime > rep.stat().st_mtime:
        return None
    with rep.open(encoding="utf-8", errors="replace") as f:
        m = _OMORFI_META_RE.search(f.read(4096))
    return m.group(1) if m else None


def leak_reason(folder, rate, examples):
    """Powód odmowy za przeciek gramatyki — ton zależy od tego, co wie raport.

    omorfi był w przebiegu, a przeciek jest: winny może być silnik (korekta
    lematów w notatniku), nie wiek danych. omorfi nie było: wiadomo, co zrobić.
    Brak świadka: dawny komunikat plus uczciwe „nie wiadomo”.
    """
    kw = {"rate": f"{rate:.2f}", "max": GRAMMAR_LEAK_MAX, "examples": examples}
    status = omorfi_in_report(folder)
    if status == "active":
        return tr(UI_LANG, "kirja.reason_grammar_leak_engine", **kw)
    if status == "inactive":
        return tr(UI_LANG, "kirja.reason_grammar_leak_no_omorfi", **kw)
    note = "kirja.leak_omorfi_absent" if status == "absent" else "kirja.leak_omorfi_unknown"
    return tr(UI_LANG, "kirja.reason_grammar_leak", **kw) + " " + tr(UI_LANG, note)


def tokens_of(text):
    out = []
    for m in WORD_RE.finditer(text):
        w = m.group(0).lower()
        out.append(w)
        if "-" in w:
            out.extend(x for x in w.split("-") if x)
    return out


def evaluate_folder(folder):
    """Werdykt dla jednego folderu: dict z polami ok, reasons, ... (bez wyjątków)."""
    v = {"folder": folder.name, "ok": False, "reasons": []}
    if folder.name.startswith(("_", ".")) or folder.name == WORK_DIR_NAME:
        v["reasons"].append(tr(UI_LANG, "kirja.reason_technical"))
        return v
    chant = folder / "audio_scripts" / "raw_roots_chant.txt"
    if not chant.exists():
        v["reasons"].append(tr(UI_LANG, "kirja.reason_no_chant"))
        return v

    name_toks = [t for t in re.split(r"[_\s\-\.]+", folder.name) if t and not t.isdigit()]
    name_fi = sum(bool(lemmas(t)) for t in name_toks) / max(1, len(name_toks))
    v["name_fi"] = round(name_fi, 2)
    if name_fi < NAME_FI_MIN:
        v["reasons"].append(tr(UI_LANG, "kirja.reason_name_not_fi", ratio=f"{name_fi:.2f}", min=NAME_FI_MIN))

    truth = Truth(folder)
    v["lang"] = truth.lang
    if not (truth.has_html or truth.has_docx):
        v["reasons"].append(tr(UI_LANG, "kirja.reason_no_truth"))
    elif truth.lang not in (None, "fi"):
        v["reasons"].append(tr(UI_LANG, "kirja.reason_lang_not_fi", code=truth.lang))
    if truth.has_html and truth.has_docx and not truth.versions_agree:
        v["reasons"].append(tr(UI_LANG, "kirja.reason_versions_differ"))
    if not (truth.has_html and truth.has_docx):
        v["warning"] = tr(UI_LANG, "kirja.warn_single_version")

    roots, header, junk = parse_chant(chant)
    v["header_stripped"] = bool(header)
    v["n_roots"] = len(roots)
    if not roots:
        v["reasons"].append(tr(UI_LANG, "kirja.reason_empty_chant"))
        return v
    fi_ratio = sum(classify_word(r) != "unknown" for r in roots) / len(roots)
    v["chant_fi"] = round(fi_ratio, 2)
    if fi_ratio < CHANT_FI_MIN:
        v["reasons"].append(tr(UI_LANG, "kirja.reason_chant_not_fi", ratio=f"{fi_ratio:.2f}", min=CHANT_FI_MIN))

    if not v["reasons"]:
        para_tokens = {t for p in truth.paras for t in tokens_of(p)}
        rate, B, G = grammar_leak(folder, para_tokens, source_names(truth.paras))
        v["grammar_leak"] = round(rate, 2)
        v["leak_examples"] = (B + G)[:8]
        v["omorfi_report"] = omorfi_in_report(folder)
        if rate > GRAMMAR_LEAK_MAX:
            v["reasons"].append(leak_reason(folder, rate, ", ".join((B + G)[:6])))
    v["ok"] = not v["reasons"]
    return v


# ==========================================
# Bloki
# ==========================================

def split_sentences(p):
    return [s.strip() for s in SENT_SPLIT_RE.split(p) if s.strip()]


class Index:
    def __init__(self, truth):
        self.paras = truth.paras
        self.sents = [split_sentences(p) for p in self.paras]
        self.sent_lemmas = []
        for sl in self.sents:
            row = []
            for s in sl:
                toks = tokens_of(s)
                row.append([(fold(t), {fold(l) for l in lemmas(t)}) for t in toks])
            self.sent_lemmas.append(row)

    @staticmethod
    def _part_hits(part, toks):
        p = fold(part)
        unknown = not lemmas(part)
        for t, L in toks:
            if p in L or t == p:
                return True
            if unknown and len(p) >= 4 and t.startswith(p) and len(t) - len(p) <= 4:
                if not L or any(l.startswith(p) for l in L):
                    return True
        return False

    def sentence_hits(self, root, pi, si):
        toks = self.sent_lemmas[pi][si]
        return all(self._part_hits(part, toks) for part in root.lower().split())

    def para_hits(self, root, pi):
        return any(self.sentence_hits(root, pi, si) for si in range(len(self.sents[pi])))

    def window_hits(self, roots, win):
        return {r for r in roots if any(self.para_hits(r, pi) for pi in win)}

    def cover(self, roots):
        """Zachłanne pokrycie korzeni oknami po WINDOW_PARAS akapitów.

        Zwraca listę (okno, trafione_korzenie). Mniej okien = bardziej zwarta prawda.
        """
        n = len(self.paras)
        windows = [list(range(s, min(n, s + WINDOW_PARAS))) for s in range(n)]
        hits = [self.window_hits(roots, w) for w in windows]
        left, out = set(roots), []
        while left:
            k = max(range(n), key=lambda i: (len(hits[i] & left), -i))
            got = hits[k] & left
            if not got:
                break
            out.append((windows[k], got))
            left -= got
        return out

    def attested(self, root):
        return any(self.para_hits(root, pi) for pi in range(len(self.paras)))


def _chunk(seq, idx):
    """Podział ciągu korzeni na ciągłe bloki BLOCK_MIN..BLOCK_MAX (DP).

    Koszt bloku = liczba okien źródła potrzebnych do pokrycia jego korzeni;
    przy remisie wygrywają bloki bliższe 5 korzeniom.
    """
    n = len(seq)
    if n < BLOCK_MIN:
        return []
    cache = {}

    def cost(i, j):
        if (i, j) not in cache:
            cache[(i, j)] = len(idx.cover(seq[i:j])) + abs((j - i) - 5) * 0.1
        return cache[(i, j)]

    INF = float("inf")
    best = [INF] * (n + 1)
    prev = [None] * (n + 1)
    best[0] = 0
    for j in range(1, n + 1):
        for size in range(BLOCK_MIN, BLOCK_MAX + 1):
            i = j - size
            if i >= 0 and best[i] < INF and best[i] + cost(i, j) < best[j]:
                best[j], prev[j] = best[i] + cost(i, j), i
    end = n
    while end > 0 and best[end] == INF:
        end -= 1  # resztę (< BLOCK_MIN) dokleja się do ostatniego bloku niżej
    cuts, j = [], end
    while j > 0:
        cuts.append((prev[j], j)); j = prev[j]
    cuts.reverse()
    if cuts and end < n:
        i0, _ = cuts[-1]
        cuts[-1] = (i0, n)
    return [seq[i:j] for i, j in cuts]


def build_blocks(folder):
    truth = Truth(folder)
    roots, _, _ = parse_chant(folder / "audio_scripts" / "raw_roots_chant.txt")
    idx = Index(truth)
    seq, dropped = [], {"grammar": [], "filler": [], "unattested": []}
    seen = set()
    for r in roots:
        if r in seen:
            continue
        seen.add(r)
        if classify_word(r) == "inflected":
            dropped["grammar"].append(r)
        elif not is_content(r):
            dropped["filler"].append(r)
        elif not idx.attested(r):
            dropped["unattested"].append(r)
        else:
            seq.append(r)

    blocks = []
    for n, block in enumerate(_chunk(seq, idx), 1):
        cover = idx.cover(block)
        budget = TRUTH_MAX_CHARS // max(1, len(cover))
        sents = []
        for win, got in cover:
            cand = [(pi, si) for pi in win for si in range(len(idx.sents[pi]))
                    if any(idx.sentence_hits(r, pi, si) for r in got)]
            scored = sorted(cand, key=lambda ps: (-sum(idx.sentence_hits(r, *ps) for r in got), ps))
            keep, total, need = [], 0, set(got)
            for ps in scored:  # najpierw zdania wnoszące brakujące korzenie
                adds = {r for r in need if idx.sentence_hits(r, *ps)}
                s = idx.sents[ps[0]][ps[1]]
                if (adds or total + len(s) <= budget) and not (total + len(s) > budget * 1.5 and keep):
                    keep.append(ps); total += len(s); need -= adds
            sents.extend(idx.sents[pi][si] for pi, si in sorted(keep))
        bid = hashlib.sha1(f"{folder.name}|{' . '.join(block)}".encode("utf-8")).hexdigest()[:10]
        blocks.append({"id": bid, "folder": folder.name, "block_no": n, "roots": block,
                       "chant": " . ".join(block) + " .",
                       "truth": {"paragraph_ids": sorted({p + 1 for w, _ in cover for p in w}),
                                 "places": len(cover), "sentences": sents}})
    return blocks, dropped


# ==========================================
# Księga i stan
# ==========================================

def export_dir(args):
    return Path(args.root).resolve() / "export_results" if args.root else ROOT / "export_results"


def book_paths(exp):
    return (exp / f"{BOOK_NAME}.md", exp / f"{BOOK_NAME}.tila.json",
            exp / f"{BOOK_NAME}.avain.json", exp / WORK_DIR_NAME)


def load_json(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def done_ids(exp):
    book, state_p, _, _ = book_paths(exp)
    ids = set(load_json(state_p, {}).get("blocks", {}).keys())
    if book.exists():
        ids |= set(re.findall(r"kirja:id=([0-9a-f]{10})", book.read_text(encoding="utf-8")))
    return ids


_BOOK_COMMENT_RE = re.compile(r"kirja:id=([0-9a-f]{10}) \| folder=(.+?) \| block=(\d+)")


def book_progress(exp):
    """Co z każdego folderu jest już w Księdze, wśród bloków oczywistych i w otwartych pakietach.

    {folder (NFC): {"entries": [nr wpisu], "obvious": n, "done": {id bloku}, "open": [(katalog, packet)],
                    "recs": {id: rekord}, "superseded": {stary id: nowy id}}}.
    Bez omorfi i bez build_blocks — tanie, więc `scan` i `status` mogą to pokazywać zawsze.
    Wpis obecny w Księdze, ale bez rekordu w tila.json, liczy się jako zrobiony (numer "?").

    Zastąpiony = starszy rekord tego samego folderu i numeru bloku. Id bloku to skrót jego
    korzeni, więc gdy refren folderu się zmieni (np. po ponownym przebiegu notatnika z lepszymi
    lematami), ten sam blok wraca pod nowym id i dostaje drugi wpis. Kolejność chronologiczna
    = kolejność w tila.json (judge tylko dopisuje); wpisy znane wyłącznie z Księgi są najstarsze.
    """
    book, state_p, _, _ = book_paths(exp)
    prog = {}

    def slot(folder):
        return prog.setdefault(unicodedata.normalize("NFC", folder),
                               {"entries": [], "obvious": 0, "done": set(), "open": [],
                                "recs": {}, "superseded": {}})

    tila = load_json(state_p, {}).get("blocks", {})
    if book.exists():
        for bid, folder, block in _BOOK_COMMENT_RE.findall(book.read_text(encoding="utf-8")):
            if bid not in tila:
                sl = slot(folder)
                sl["done"].add(bid)
                sl["entries"].append("?")
                sl["recs"][bid] = {"block_no": int(block), "entry": "?", "status": "in_book"}
    for bid, rec in tila.items():
        sl = slot(rec.get("folder", "?"))
        sl["done"].add(bid)
        sl["recs"][bid] = rec
        if rec.get("status") == "obvious":
            sl["obvious"] += 1
        else:
            sl["entries"].append(rec.get("entry", "?"))
    for sl in prog.values():
        last = {}
        for bid, rec in sl["recs"].items():
            last.setdefault(rec.get("block_no"), []).append(bid)
        for chain in last.values():
            for old in chain[:-1]:
                sl["superseded"][old] = chain[-1]
    for d, pk in _open_packets(exp):
        slot(pk.get("folder", "?"))["open"].append((d, pk))
    return prog


def _entry_label(rec):
    return str(rec.get("entry")) if rec.get("status") != "obvious" else tr(UI_LANG, "kirja.label_obvious")


def _entry_numbers(p):
    """Numery wpisów folderu; zastąpione z dopiskiem, przez co (inaczej "nr 12, 16" nic nie mówi)."""
    ids = [b for b, r in p["recs"].items() if r.get("status") != "obvious"]
    ids.sort(key=lambda b: (0, p["recs"][b]["entry"]) if isinstance(p["recs"][b].get("entry"), int) else (1, 0))
    out = []
    for b in ids:
        lab = _entry_label(p["recs"][b])
        new = p["superseded"].get(b)
        out.append(tr(UI_LANG, "kirja.superseded_mark", old=lab, new=_entry_label(p["recs"][new])) if new else lab)
    return ", ".join(out) or "-"


def _open_summary(p):
    return "; ".join(f"{d.name} [{_packet_files(d)}]" for d, _ in p["open"]) or "-"


def _scan_target(exp, name):
    """Folder dla `scan --folder`: dokładna nazwa albo jednoznaczny początek nazwy (jak w `prepare`)."""
    cand = exp / name
    if cand.is_dir():
        return cand
    low = unicodedata.normalize("NFC", name).lower()
    matches = [d for d in exp.iterdir()
               if d.is_dir() and unicodedata.normalize("NFC", d.name).lower().startswith(low)]
    return matches[0] if len(matches) == 1 else cand


def resolve_folder(exp, name):
    cand = exp / name
    if not cand.is_dir():
        matches = [d for d in exp.iterdir() if d.is_dir() and d.name.lower().startswith(name.lower())]
        if len(matches) != 1:
            raise Refusal(tr(UI_LANG, "kirja.err_ambiguous_folder", name=name))
        cand = matches[0]
    v = evaluate_folder(cand)
    if not v["ok"]:
        raise Refusal(tr(UI_LANG, "kirja.refusal_folder", name=cand.name, reasons="; ".join(v["reasons"])))
    return cand, v


# ==========================================
# Komendy
# ==========================================

def cmd_scan(args):
    exp = export_dir(args)
    folders = [_scan_target(exp, args.folder)] if args.folder else sorted(d for d in exp.iterdir() if d.is_dir())
    verdicts = [evaluate_folder(f) if f.is_dir() else
                {"folder": f.name, "ok": False, "reasons": [tr(UI_LANG, "kirja.reason_missing")]} for f in folders]
    # Postęp w Księdze: bez tego scan nie mówił, że folder ma już wpisy albo otwarty pakiet,
    # i łatwo było wracać do wyczerpanych folderów. Bloki liczymy tylko na życzenie
    # (--folder albo --blocks), bo build_blocks kosztuje kilka sekund na folder.
    prog = book_progress(exp)
    count_blocks = bool(args.folder or args.blocks)
    for v in verdicts:
        p = prog.get(unicodedata.normalize("NFC", v["folder"]))
        info = {"entries": list(p["entries"]) if p else [], "obvious": p["obvious"] if p else 0,
                "open_packets": [d.name for d, _ in p["open"]] if p else [],
                "superseded": sorted(p["superseded"]) if p else []}
        if v["ok"] and count_blocks:
            ids = {b["id"] for b in build_blocks(exp / v["folder"])[0]}
            done = len(ids & (p["done"] if p else set()))
            opened = len(ids & set(info["open_packets"]))
            # nieaktualne = zrobione bloki, których nie ma w obecnym refrenie folderu
            info.update(blocks_total=len(ids), blocks_done=done, blocks_open=opened,
                        blocks_left=len(ids) - done - opened,
                        blocks_stale=len((p["done"] if p else set()) - ids))
        v["book"] = info
    if args.json:
        print(json.dumps(verdicts, ensure_ascii=False, indent=2))
        return 0 if all(v["ok"] for v in verdicts) or not args.folder else 2
    for v in verdicts:
        if v["ok"]:
            header = tr(UI_LANG, "kirja.header_stripped" if v.get("header_stripped") else "kirja.header_none")
            print(tr(UI_LANG, "kirja.scan_ok", folder=v["folder"], rate=v.get("grammar_leak"), header=header))
        else:
            print(tr(UI_LANG, "kirja.scan_rejected", folder=v["folder"]))
        for r in v["reasons"]:
            print(f"       - {r}")
        if v.get("warning"):
            print(f"       ! {v['warning']}")
        p, b = prog.get(unicodedata.normalize("NFC", v["folder"])), v["book"]
        if p:
            print(tr(UI_LANG, "kirja.scan_book", entries=len(p["entries"]), numbers=_entry_numbers(p),
                     obvious=p["obvious"], open=_open_summary(p)))
        elif v["ok"]:
            print(tr(UI_LANG, "kirja.scan_book_none"))
        if "blocks_total" in b:
            print(tr(UI_LANG, "kirja.scan_blocks", done=b["blocks_done"], total=b["blocks_total"],
                     open=b["blocks_open"], left=b["blocks_left"], stale=b["blocks_stale"]))
    return 0 if all(v["ok"] for v in verdicts) or not args.folder else 2


def cmd_prepare(args):
    exp = export_dir(args)
    _, _, _, work = book_paths(exp)
    if args.all or args.all_folders:
        if args.all and args.all_folders:
            print(tr(UI_LANG, "kirja.batch_err_both"))
            return 1
        if args.all and not args.folder:
            print(tr(UI_LANG, "kirja.batch_err_needs_folder", cmd="prepare"))
            return 1
        if args.all_folders and args.folder:
            print(tr(UI_LANG, "kirja.batch_err_no_arg"))
            return 1
        if args.limit != 1:  # `--limit` z partią byłby po cichu pominięty (audyt 2.2.2, L2)
            print(tr(UI_LANG, "kirja.batch_err_limit"))
            return 1
        args.limit = ALL_LIMIT
    if args.folder:
        try:
            folders = [resolve_folder(exp, args.folder)[0]]
        except Refusal as e:
            print(tr(UI_LANG, "kirja.refusal", message=e))
            return 3
    else:
        folders = [d for d in sorted(exp.iterdir()) if d.is_dir() and evaluate_folder(d)["ok"]]
    done = done_ids(exp)
    created = []
    for folder in folders:
        blocks, dropped = build_blocks(folder)
        if args.verbose:
            print(tr(UI_LANG, "kirja.info_blocks", folder=folder.name, count=len(blocks),
                     dropped="; ".join(f"{tr(UI_LANG, 'kirja.drop_' + k)}={v}" for k, v in dropped.items() if v) or "-"))
        for b in blocks:
            if b["id"] in done:
                continue
            d = work / b["id"]
            if (d / "packet.json").exists():
                created.append(d)
                continue
            b["created"] = date.today().isoformat()
            save_json(d / "packet.json", b)
            created.append(d)
            if len(created) >= args.limit:
                break
        if len(created) >= args.limit:
            break
    if not created:
        print(tr(UI_LANG, "kirja.info_up_to_date"))
        return 0
    for d in created[: args.limit]:
        p = load_json(d / "packet.json", {})
        print(tr(UI_LANG, "kirja.packet_line", path=d, folder=p["folder"], block=p["block_no"], chant=p["chant"]))
    print(tr(UI_LANG, "kirja.next_hint", id=created[0].name))
    return 0


def _ngrams(words, n):
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def validate_draft(packet, draft, truth):
    """Błędy szkicu jako [(klucz kirja.*, kwargs)] — renderowane osobno dla operatora i modelu."""
    errors = []
    frags = draft.get("fragments") if isinstance(draft, dict) else None
    if not isinstance(frags, list) or not all(isinstance(f, dict) for f in frags):
        frags = []
    if not (FRAGMENTS_MIN <= len(frags) <= FRAGMENTS_MAX):
        errors.append(("err_fragment_count", dict(count=len(frags), min=FRAGMENTS_MIN, max=FRAGMENTS_MAX)))
    root_lemmas = {fold(p) for r in packet["roots"] for p in r.lower().split()}
    all_text = " ".join(str(f.get("text", "")) for f in frags).lower()
    src_words = tokens_of(" ".join(truth.paras))
    src_ngrams = _ngrams(src_words, COPY_NGRAM)
    gaps, seen_nums = 0, set()
    for k, f in enumerate(frags, 1):
        text, ans = str(f.get("text", "")), str(f.get("answer") or "").strip()
        nums = GAP_RE.findall(text)
        broken = BROKEN_GAP_RE.search(GAP_RE.sub(" ", text))
        if broken:
            errors.append(("err_broken_gap", dict(k=k, marker=broken.group(0))))
        if len(nums) > 1:
            errors.append(("err_multi_gap", dict(k=k)))
        if nums and not ans:
            errors.append(("err_gap_no_answer", dict(k=k)))
        if ans and not nums:
            errors.append(("err_answer_no_gap", dict(k=k)))
        if nums:
            gaps += 1
            if nums[0] in seen_nums:
                errors.append(("err_dup_gap", dict(k=k, gap=nums[0])))
            seen_nums.add(nums[0])
            if not truth.contains(ans):
                errors.append(("err_answer_not_in_truth", dict(k=k, answer=ans)))
            ans_l = {fold(l) for w in tokens_of(ans) for l in (lemmas(w) or {w})}
            if ans_l and ans_l <= root_lemmas:
                errors.append(("err_answer_is_root", dict(k=k, answer=ans)))
            if ans.lower() in GAP_RE.sub("", all_text):
                errors.append(("err_answer_in_text", dict(k=k, answer=ans)))
        copied = _ngrams(tokens_of(GAP_RE.sub(" ", text)), COPY_NGRAM) & src_ngrams
        if copied:
            errors.append(("err_copied", dict(k=k, ngram=sorted(copied)[0])))
    if gaps < GAPS_MIN:
        errors.append(("err_too_few_gaps", dict(gaps=gaps, min=GAPS_MIN)))
    return errors, gaps


def _render(lang, errors):
    return [tr(lang, f"kirja.{k}", **kw) for k, kw in errors]


def _write_blind(d, packet, draft, gaps):
    blind = {"id": packet["id"], "chant": packet["chant"],
             "fragments": [{"text": GAP_RE.sub(lambda m: f"____({m.group(1)})", f["text"])}
                           for f in draft["fragments"]]}
    save_json(d / "blind.json", blind)
    # nowa ślepa wersja = stare zgadywania nieaktualne
    (d / "guesses.json").unlink(missing_ok=True)
    print(tr(UI_LANG, "kirja.ok_sealed", gaps=gaps, path=d / "blind.json"))
    return blind


def cmd_seal(args):
    d = Path(args.packet)
    packet = load_json(d / "packet.json", None)
    draft = load_json(d / "draft.json", None)
    if not packet or not draft:
        print(tr(UI_LANG, "kirja.err_packet_missing"))
        return 1
    exp = export_dir(args)
    folder, _ = resolve_folder(exp, packet["folder"])
    errors, gaps = validate_draft(packet, draft, Truth(folder))
    if errors:
        print(tr(UI_LANG, "kirja.draft_rejected"))
        for e in _render(UI_LANG, errors):
            print(f"  - {e}")
        return 4
    blind = _write_blind(d, packet, draft, gaps)
    print(json.dumps(blind, ensure_ascii=False, indent=2))
    return 0


def _norm_set(text):
    out = []
    for w in tokens_of(text):
        L = {fold(l) for l in lemmas(w)} | {fold(w)}
        if analyses(w) and not any(u in CONTENT_UPOS for _, u in analyses(w)) and not w.isdigit():
            continue  # pomijamy słowa funkcyjne
        out.append(L)
    return out


def _similar(a, b):
    """1 - znormalizowana odległość Levenshteina."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return 1 - prev[-1] / max(len(a), len(b))


def guessed(answer, guess):
    """Czy zgadywanie trafia w prawdę? Porównanie po lematach omorfi (+ prefiksy nazw)."""
    if not guess:
        return False
    a, g = _norm_set(answer), _norm_set(guess)
    if not a:
        return norm_space(answer) == norm_space(guess)

    def close(x, y):
        if len(x) < 4 or len(y) < 4:
            return False
        # odmiana nazw własnych nieznanych omorfi (Kaczyński ~ Kaczyńskin)
        if (x.startswith(y) or y.startswith(x)) and abs(len(x) - len(y)) <= 3:
            return True
        # człon główny złożenia (pommiuhkaukset ~ uhkaukset)
        if min(len(x), len(y)) >= 5 and (x.endswith(y) or y.endswith(x)):
            return True
        # warianty pisowni / literówki (palovarotin ~ palovaroitin)
        return min(len(x), len(y)) >= 6 and _similar(x, y) >= 0.85

    def hit(aset):
        return any(aset & gset or any(close(x, y) for x in aset for y in gset) for gset in g)

    hits = sum(hit(s) for s in a)
    return hits / len(a) >= (1.0 if len(a) <= 2 else 2 / 3)


def _read_config():
    """config.json, potem config.ini (treść zawsze JSON) — konwencja repo."""
    for name in ("config.json", "config.ini"):
        p = ROOT / name
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8-sig"))
            except (OSError, json.JSONDecodeError):
                return {}
    return {}


FILLER_PROMPT = """You are the blind gap-filler for a Finnish cryptic-diary game. \
Answer only from the text below and your own knowledge of Finnish.
Below is a JSON entry: a chant of root words and fragments of a misty Finnish text. \
Each gap is written as ____(N). For every gap, guess the single most likely word or short \
phrase in Finnish, in the grammatical form that fits the sentence. Ignore bracketed audio \
tags like [whispers].

ENTRY:
{entry}

Reply with ONLY a JSON object, no prose, in exactly this shape:
{shape}"""


def _parse_guesses(text):
    """Wyciąga {"guesses": {...}} z odpowiedzi modelu (toleruje ```json i prozę wokół)."""
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    g = data.get("guesses", data) if isinstance(data, dict) else None
    if not isinstance(g, dict):
        return None
    return {str(k): str(v) for k, v in g.items()}


DRAFTER_PROMPT = """You write one entry of "Sanomattomien kirja" (The Book of the Unsaid), a cryptic \
diary from the far North built from a chant of Finnish root words. KATLA, an automated warning system, \
reads the roots; VIENO, a shamanic narrator, weaves a misty Finnish text around them, with gaps. A separate \
blind model will later try to guess every gap from your text alone; guessed gaps are removed as obvious, \
only the genuinely unsaid ones stay in the Book.

INPUT (JSON): the chant, the block's roots, and the source sentences ("truth") in which those roots occur.
<<PACKET>>

RULES:
- Write in Finnish, in the rhythm of a ritual, broken diary from the North: short sentences, images of \
snow, wind, aurora, machines. A stream of consciousness, not a summary. The roots may surface in any form.
- {fmin}-{fmax} fragments, at least {gmin} gaps, at most one gap per fragment. A gap is written {{{{n}}}} \
with a unique number n (1, 2, 3, ...).
- Every fragment with a gap has an "answer": a span copied verbatim (exactly that form and spelling) \
from one of the truth sentences. The sentence around the gap must take that form grammatically. A gap \
hides something concrete: who, what, where, how much, which word the source used.
- The answer must not be one of the block's roots and must not appear anywhere else in the entry.
- Do not copy the source: never reuse {ngram} or more consecutive words from the truth sentences.
- Do not attribute to real people (e.g. politicians named in the source) facts or accusations that are \
not in the truth sentences. The mist obscures what the source says; it never invents new allegations.
- Optionally one ElevenLabs audio tag at the start of a fragment ([whispers], [slowly], [sighs]), sparingly.
- Aim for gaps that are hard but fair: ideally some get guessed and some stay unsaid.
<<PROBLEMS>>
Reply with ONLY a JSON object, no prose, in exactly this shape:
{{"fragments": [{{"text": "... {{{{1}}}} ...", "answer": "..."}}, {{"text": "a fragment without a gap"}}]}}
""".format(fmin=FRAGMENTS_MIN, fmax=FRAGMENTS_MAX, gmin=GAPS_MIN, ngram=COPY_NGRAM)

DRAFT_PROBLEMS = """
YOUR PREVIOUS ATTEMPT WAS REJECTED by the validator. Fix exactly these problems and keep the rest of \
the entry as it was:
<<LIST>>

Previous attempt:
<<DRAFT>>
"""

BAD_JSON_PROBLEM = 'the reply was not a JSON object with a "fragments" list'


def _llm(args, role):
    """(settings, client) dla roli "filler" / "drafter" albo komunikat błędu i None."""
    cfg = _read_config()
    try:
        llm = llm_klient.resolve(cfg, UI_LANG, provider_key="kirja_llm_provider",
                                 provider=args.provider,
                                 model=args.model or cfg.get(f"kirja_{role}_model"),
                                 legacy_keys=llm_klient.LEGACY_KEYS)
        # Tutaj, a nie w cmd_draft: partia woła _llm przed pytaniem o koszt, więc
        # zły effort w configu zatrzyma ją, zanim cokolwiek wyśle.
        if role == "drafter" and not getattr(args, "effort", None):
            args.effort = llm_klient.effort_from_config(cfg, "kirja_drafter_effort", UI_LANG)
        return llm, llm_klient.build_client(llm, UI_LANG)
    except llm_klient.LLMConfigError as e:
        print(e)
        args.call_failed = True
        return None


# Schematy kanoniczne. Do API idzie llm_klient.schema_for_api(...) (bez limitów,
# additionalProperties: false); po naszej stronie i tak waliduje _parse_* + seal.
DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "fragments": {
            "type": "array", "minItems": FRAGMENTS_MIN, "maxItems": FRAGMENTS_MAX,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "minLength": 1,
                             "description": "One misty Finnish fragment; at most one gap written {{n}}."},
                    "answer": {"type": "string",
                               "description": "Verbatim span from the truth sentences that fills this "
                                              "fragment's gap; empty string when the fragment has no gap."},
                },
                "required": ["text", "answer"],
            },
        },
    },
    "required": ["fragments"],
}


def guesses_schema(nums):
    return {
        "type": "object",
        "properties": {"guesses": {
            "type": "object",
            "properties": {n: {"type": "string", "description": f"Finnish guess for gap ____({n})."} for n in nums},
            "required": list(nums),
        }},
        "required": ["guesses"],
    }


FILL_PROBLEM = """

YOUR PREVIOUS REPLY WAS UNUSABLE: {reason}. Reply again with ONLY the JSON object in the shape above."""


def _parse_draft(text):
    """{"fragments": [...]} z odpowiedzi modelu (toleruje ```json i prozę wokół) albo None."""
    m = re.search(r"\{.*\}", text or "", flags=re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("fragments"), list):
        return None
    frags = []
    for f in data["fragments"]:
        if not isinstance(f, dict) or not isinstance(f.get("text"), str):
            return None
        item = {"text": f["text"]}
        if str(f.get("answer") or "").strip():
            item["answer"] = str(f["answer"]).strip()
        frags.append(item)
    return {"fragments": frags}


def _effort(args, role_default):
    """Effort roli; `args.effort` nadpisuje (ukryte `--effort` z pomiarów albo config,
    patrz _llm), `default` = nie wysyłaj pola."""
    chosen = getattr(args, "effort", None) or role_default
    return None if chosen == "default" else chosen


def _save_thinking(path, reply, llm):
    """Czytelne myślenie modelu obok pakietu — płacimy za nie, więc ma się dać przeczytać.

    OpenRouter oddaje streszczenie w `message.reasoning`; OpenAI Chat Completions
    nie oddaje żadnego tekstu (sam licznik tokenów) — wtedy plik nie powstaje.
    Nagłówek podaje effort, który NAPRAWDĘ poszedł (`reply.effort_sent`): także po
    obniżeniu na modelu nieczytelnym i po odrzuceniu pola przez model (audyt 2.0.1, Z1).
    """
    if reply.reasoning:
        effort = reply.effort_sent
        path.write_text(f"provider: {llm.provider}\nmodel: {llm.model}\neffort: {effort or 'default'}\n"
                        f"reasoning_tokens: {reply.reasoning_tokens}\n\n{reply.reasoning}\n",
                        encoding="utf-8")


def _clear_draft_leftovers(d):
    """Myśli i diagnostyka poprzedniego szkicu (`--force`, przerwany bieg) nie mogą leżeć
    obok nowego draft.json — przegląd czyta je razem (audyt 2.0.1, Z2)."""
    for pattern in ("draft_thinking_*.txt", "draft_reply_*.txt"):
        for old in d.glob(pattern):
            old.unlink()


def cmd_draft(args):
    """Szkic przez API + seal; po odrzuceniu do DRAFT_RETRIES powtórek z zarzutami.

    Wysyła packet (chant, korzenie, truth.sentences = dosłowne zdania źródła) —
    to więcej niż `fill`, który widzi tylko blind.json.
    """
    d = Path(args.packet)
    packet = load_json(d / "packet.json", None)
    if not packet:
        print(tr(UI_LANG, "kirja.err_no_packet"))
        return 1
    if (d / "draft.json").exists() and not args.force:
        print(tr(UI_LANG, "kirja.err_draft_exists", path=d / "draft.json"))
        return 1
    exp = export_dir(args)
    folder, _ = resolve_folder(exp, packet["folder"])
    truth = Truth(folder)
    got = _llm(args, "drafter")
    if got is None:
        return 1
    llm, client = got
    _clear_draft_leftovers(d)
    effort = _effort(args, DRAFTER_EFFORT)
    sents = packet["truth"]["sentences"]
    print(tr(UI_LANG, "kirja.draft_privacy", count=len(sents), endpoint=llm.endpoint))
    base = DRAFTER_PROMPT.replace("<<PACKET>>", json.dumps(
        {"chant": packet["chant"], "roots": packet["roots"], "truth": sents}, ensure_ascii=False, indent=1))
    problems, draft = "", None
    attempts = DRAFT_RETRIES + 1
    for n in range(1, attempts + 1):
        print(tr(UI_LANG, "kirja.llm_drafter", model=llm.model, endpoint=llm.endpoint, n=n, max=attempts))
        try:
            reply = llm_klient.chat_json(client, llm, base.replace("<<PROBLEMS>>", problems),
                                         DRAFT_SCHEMA, "kirja_draft", UI_LANG, effort=effort)
        except Exception as e:  # sieć, klucz, model, kontekst — bez powtórek
            print(tr(UI_LANG, "kirja.err_call", error=e))
            args.call_failed = True  # partia: konto/sieć — dalsze pakiety padłyby tak samo
            return 1
        _save_thinking(d / f"draft_thinking_{n}.txt", reply, llm)
        parsed = _parse_draft(reply.text)
        if parsed is None:
            print(tr(UI_LANG, "kirja.warn_bad_reply"))
            llm_klient.save_diagnostics(d / f"draft_reply_{n}.txt", reply, UI_LANG)
            objections, prev = [BAD_JSON_PROBLEM], reply.text[:4000]
        else:
            draft = parsed
            save_json(d / "draft.json", draft)
            errors, gaps = validate_draft(packet, draft, truth)
            if not errors:
                _write_blind(d, packet, draft, gaps)
                return 0
            print(tr(UI_LANG, "kirja.draft_rejected"))
            for e in _render(UI_LANG, errors):
                print(f"  - {e}")
            objections, prev = _render(MODEL_LANG, errors), json.dumps(draft, ensure_ascii=False, indent=1)
        if n < attempts:
            print(tr(UI_LANG, "kirja.draft_retry", count=len(objections)))
            problems = (DRAFT_PROBLEMS.replace("<<LIST>>", "\n".join(f"- {o}" for o in objections))
                        .replace("<<DRAFT>>", prev))
    if draft is None:
        print(tr(UI_LANG, "kirja.draft_gave_up_no_draft", attempts=attempts))
    else:
        print(tr(UI_LANG, "kirja.draft_gave_up", attempts=attempts, path=d / "draft.json"))
    return 4


def cmd_fill(args):
    """Ślepe wypełnienie przez API i od razu judge. Wysyła WYŁĄCZNIE blind.json."""
    d = Path(args.packet)
    blind = load_json(d / "blind.json", None)
    if not blind:
        print(tr(UI_LANG, "kirja.err_no_blind"))
        return 1
    got = _llm(args, "filler")
    if got is None:
        return 1
    llm, client = got

    nums = sorted({n for f in blind["fragments"] for n in re.findall(r"____\((\d+)\)", f["text"])}, key=int)
    entry = json.dumps({"chant": blind["chant"], "fragments": [f["text"] for f in blind["fragments"]]},
                       ensure_ascii=False, indent=1)
    shape = json.dumps({"guesses": {n: "..." for n in nums}}, ensure_ascii=False)
    print(tr(UI_LANG, "kirja.llm_filler", model=llm.model, endpoint=llm.endpoint))
    base = FILLER_PROMPT.format(entry=entry, shape=shape)
    schema = guesses_schema(nums)
    attempts = FILL_RETRIES + 1
    guesses, missing, problem = None, list(nums), ""
    for n in range(1, attempts + 1):
        if n > 1:
            print(tr(UI_LANG, "kirja.fill_retry", n=n, max=attempts))
        try:
            reply = llm_klient.chat_json(client, llm, base + problem, schema, "kirja_guesses", UI_LANG,
                                         effort=_effort(args, FILLER_EFFORT))
        except Exception as e:  # sieć, klucz, model, kontekst — bez powtórek
            print(tr(UI_LANG, "kirja.err_call", error=e))
            args.call_failed = True  # partia: konto/sieć — dalsze pakiety padłyby tak samo
            return 1
        got_now = _parse_guesses(reply.text)
        if got_now is None:
            print(tr(UI_LANG, "kirja.warn_bad_reply"))
            llm_klient.save_diagnostics(d / f"fill_reply_{n}.txt", reply, UI_LANG)
            reason = ("it was empty" if not reply.text.strip()
                      else 'it was not a JSON object with a "guesses" object')
        else:
            # zachowujemy najlepszy dotychczasowy wynik (najmniej brakujących luk)
            now_missing = [g for g in nums if not got_now.get(g, "").strip()]
            if guesses is None or len(now_missing) < len(missing):
                guesses, missing = got_now, now_missing
            if not missing:
                break
            print(tr(UI_LANG, "kirja.warn_missing_guess", gaps=", ".join(missing)))
            reason = "it had no guess for gap(s) " + ", ".join(missing)
        problem = FILL_PROBLEM.format(reason=reason)
    if guesses is None:
        print(tr(UI_LANG, "kirja.err_fill_gave_up", attempts=attempts, path=d))
        return 1
    save_json(d / "guesses.json", {"guesses": guesses,
                                   "filler": {"provider": llm.provider, "model": llm.model}})
    print(tr(UI_LANG, "kirja.ok_guesses", path=d / "guesses.json", count=len(nums)))
    return cmd_judge(args)


def cmd_judge(args):
    d = Path(args.packet)
    packet, draft = load_json(d / "packet.json", None), load_json(d / "draft.json", None)
    blind, guesses = load_json(d / "blind.json", None), load_json(d / "guesses.json", None)
    if not all([packet, draft, blind, guesses]):
        print(tr(UI_LANG, "kirja.err_packet_incomplete"))
        return 1
    exp = export_dir(args)
    resolve_folder(exp, packet["folder"])  # filtr jeszcze raz — nie ma obejścia
    book, state_p, key_p, _ = book_paths(exp)
    if packet["id"] in done_ids(exp):
        print(tr(UI_LANG, "kirja.info_already_in_book", id=packet["id"]))
        return 0
    raw = guesses.get("guesses", guesses)
    g = {str(k): str(v) for k, v in raw.items() if isinstance(v, (str, int, float))}
    gap_marker = tr(BOOK_LANG, "book.gap_marker")
    kept, removed, open_key = [], [], {}
    for f in draft["fragments"]:
        nums = GAP_RE.findall(f["text"])
        if not nums:
            kept.append(f["text"])
            continue
        n = nums[0]
        if guessed(f["answer"], g.get(n, "")):
            removed.append({"gap": n, "answer": f["answer"], "guess": g.get(n, "")})
        else:
            open_key[n] = f["answer"]
            kept.append(GAP_RE.sub(gap_marker, f["text"]))
    state = load_json(state_p, {"blocks": {}, "entries": 0})
    record = {"folder": packet["folder"], "block_no": packet["block_no"], "chant": packet["chant"],
              "gaps": len(open_key) + len(removed), "guessed": len(removed),
              "date": date.today().isoformat()}
    if not open_key:
        record["status"] = "obvious"
        state["blocks"][packet["id"]] = record
        save_json(state_p, state)
        print(tr(UI_LANG, "kirja.obvious", count=len(removed)))
        return 0

    state["entries"] = state.get("entries", 0) + 1
    no = state["entries"]
    title = packet["folder"].replace("_", " ")
    if not book.exists():
        book.write_text(f"# {tr(BOOK_LANG, 'book.title')}\n\n*{tr(BOOK_LANG, 'book.intro', gap=gap_marker)}*\n",
                        encoding="utf-8")
    vieno = "\n>\n".join(f"> {line}" for line in kept)
    entry = (f"\n---\n\n## {tr(BOOK_LANG, 'book.entry_heading', no=no, title=title)}\n\n"
             f"<!-- kirja:id={packet['id']} | folder={packet['folder']} | block={packet['block_no']} "
             f"| gaps={len(open_key)}/{len(open_key) + len(removed)} | date={record['date']} -->\n\n"
             f"{tr(BOOK_LANG, 'book.katla_label')}: {packet['chant']}\n\n"
             f"{tr(BOOK_LANG, 'book.vieno_label')}\n\n{vieno}\n")
    with book.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    key = load_json(key_p, {})
    key[packet["id"]] = {"entry": no, "folder": packet["folder"], "open": open_key,
                         "removed_obvious": removed}
    save_json(key_p, key)
    record.update(status="in_book", entry=no)
    state["blocks"][packet["id"]] = record
    save_json(state_p, state)
    print(tr(UI_LANG, "kirja.ok_entry", no=no, book=book.name, open=len(open_key), removed=len(removed)))
    for r in removed:
        print(tr(UI_LANG, "kirja.removed_line", gap=r["gap"], answer=r["answer"], guess=r["guess"]))
    return 0


def cmd_status(args):
    exp = export_dir(args)
    book, state_p, _, work = book_paths(exp)
    state = load_json(state_p, {"blocks": {}, "entries": 0})
    blocks = state.get("blocks", {})
    exists = tr(UI_LANG, "kirja.status_exists" if book.exists() else "kirja.status_missing")
    print(tr(UI_LANG, "kirja.status_book", path=book, state=exists))
    print(tr(UI_LANG, "kirja.status_counts", entries=state.get("entries", 0),
             obvious=sum(1 for b in blocks.values() if b.get("status") == "obvious")))
    prog = book_progress(exp)
    if prog:
        print(tr(UI_LANG, "kirja.status_folders_header"))
        for folder in sorted(prog):
            p = prog[folder]
            print(tr(UI_LANG, "kirja.status_folder_line", folder=folder, entries=len(p["entries"]),
                     numbers=_entry_numbers(p), obvious=p["obvious"]))
            for d, pk in p["open"]:
                print(tr(UI_LANG, "kirja.status_open", id=d.name, block=pk.get("block_no", "?"),
                         files=_packet_files(d)))
        print(tr(UI_LANG, "kirja.status_hint"))
        stale = sum(len(p["superseded"]) for p in prog.values())
        if stale:
            print(tr(UI_LANG, "kirja.status_tidy_hint", count=stale))
    return 0


_SECTION_SEP = "\n---\n\n## "


def backup_suffix(paths):
    """Pierwszy wolny sufiks kopii dla WSZYSTKICH podanych plików naraz: `.bak`, `.2.bak`, `.3.bak`…

    Kopia z poprzedniego `tidy --apply` to jedyne miejsce, gdzie przetrwała zastąpiona narracja,
    więc kolejne `tidy` nie może jej nadpisać (2.2.1). Wspólny numer trzyma trójkę Księga/stan/klucz
    z jednego przebiegu razem.
    """
    n = 1
    while True:
        suffix = ".bak" if n == 1 else f".{n}.bak"
        if not any(p.with_name(p.name + suffix).exists() for p in paths):
            return suffix
        n += 1


def cmd_tidy(args):
    """Usuwa wpisy zastąpione nowszym wpisem tego samego bloku (zob. book_progress).

    Nowszy wpis zajmuje miejsce starego w Księdze, wpisy są numerowane od nowa, a z tila.json,
    avain.json i _kirja_tyotila/ znika wszystko po starym bloku. Bez --apply tylko podgląd.
    Przed zapisem kopie trzech plików idą obok nich pod pierwszym wolnym sufiksem
    (`*.bak`, potem `*.2.bak`…) — nigdy na kopię wcześniejszego przebiegu.
    """
    exp = export_dir(args)
    book, state_p, key_p, work = book_paths(exp)
    prog = book_progress(exp)
    target = {old: new for p in prog.values() for old, new in p["superseded"].items()}
    if not target:
        print(tr(UI_LANG, "kirja.tidy_none"))
        return 0
    for folder in sorted(prog):
        p = prog[folder]
        for old, new in p["superseded"].items():
            ro, rn = p["recs"][old], p["recs"][new]
            print(tr(UI_LANG, "kirja.tidy_line", folder=folder, block=ro.get("block_no", "?"),
                     old=_entry_label(ro), old_chant=ro.get("chant", "?"),
                     new=_entry_label(rn), new_chant=rn.get("chant", "?")))
    if not args.apply:
        print(tr(UI_LANG, "kirja.tidy_dry"))
        return 0

    raw = book.read_bytes().decode("utf-8") if book.exists() else ""
    # judge dopisuje w trybie tekstowym, więc Księga bywa mieszana (Windows + sandbox Linuksa);
    # przepisując ją, ujednolicamy do przeważającego końca linii
    crlf = raw.count("\r\n")
    nl = "\r\n" if crlf >= raw.count("\n") - crlf else "\n"
    head, *secs = raw.replace("\r\n", "\n").split(_SECTION_SEP)
    order = []
    for sec in secs:
        m = _BOOK_COMMENT_RE.search(sec)
        order.append(m.group(1) if m else None)
    if None in order or len(set(order)) != len(order):
        print(tr(UI_LANG, "kirja.tidy_err_book", book=book.name))
        return 1
    by_id = dict(zip(order, secs))
    # nowszy wpis wskakuje na miejsce pierwszego zastąpionego; pozostałe zastąpione wypadają
    new_order, placed = [], set()
    for bid in order:
        cur = target.get(bid, bid)
        if cur in by_id and cur not in placed:
            new_order.append(cur)
            placed.add(cur)
    num = {}
    for no, bid in enumerate(new_order, 1):
        heading, rest = by_id[bid].split("\n", 1)
        folder = _BOOK_COMMENT_RE.search(rest).group(2)
        by_id[bid] = tr(BOOK_LANG, "book.entry_heading", no=no, title=folder.replace("_", " ")) + "\n" + rest
        num[bid] = no

    state = load_json(state_p, {"blocks": {}, "entries": 0})
    key = load_json(key_p, {})
    for old, new in target.items():
        state["blocks"].pop(old, None)
        key.pop(old, None)
        if new in state["blocks"]:
            state["blocks"][new].setdefault("replaces", []).append(old)
    for store in (state["blocks"], key):
        for bid, rec in store.items():
            if bid in num:
                rec["entry"] = num[bid]
    state["entries"] = len(new_order)

    # sufiks liczony po wszystkich trzech nazwach, także brakującym teraz plikom — inaczej
    # nowa trójka mogłaby stanąć obok ocalałej kopii innego przebiegu (audyt 2.2.1, U1)
    bak = backup_suffix([book, state_p, key_p])
    for p in (book, state_p, key_p):
        if p.exists():
            shutil.copy2(p, p.with_name(p.name + bak))
    book.write_bytes((head + "".join(_SECTION_SEP + by_id[b] for b in new_order)).replace("\n", nl).encode("utf-8"))
    save_json(state_p, state)
    save_json(key_p, key)
    for old in target:
        if (work / old).is_dir():
            shutil.rmtree(work / old)
    print(tr(UI_LANG, "kirja.tidy_done", count=len(target), entries=len(new_order), bak=bak))
    return 0


# ==========================================
# Wskazanie pakietu z linii poleceń
# ==========================================

# Etap, na który czeka komenda — używany tylko przy wskazaniu nazwą folderu,
# żeby `draft <folder>` wziął następny blok bez szkicu, `fill <folder>` następny
# zapieczętowany itd. Jawne id/ścieżka wybiera pakiet bez filtra (komenda sama
# zgłosi, czego brakuje).
_STAGE = {
    "draft": lambda d: not (d / "blind.json").exists(),
    "seal": lambda d: (d / "draft.json").exists() and not (d / "blind.json").exists(),
    "fill": lambda d: (d / "blind.json").exists(),
    "judge": lambda d: (d / "guesses.json").exists(),
}


def _open_packets(exp):
    """[(katalog, packet)] pakietów, których bloku nie ma jeszcze w Księdze, w kolejności bloków."""
    work = book_paths(exp)[3]
    if not work.exists():
        return []
    done = done_ids(exp)
    out = []
    for d in sorted(work.iterdir()):
        pk = load_json(d / "packet.json", None) if d.is_dir() else None
        if pk and d.name not in done:
            out.append((d, pk))
    return sorted(out, key=lambda x: (x[1].get("folder", ""), x[1].get("block_no", 0)))


def _packet_files(d):
    have = [n for n in ("draft.json", "blind.json", "guesses.json") if (d / n).exists()]
    return ", ".join(have) or tr(UI_LANG, "kirja.status_only_packet")


def resolve_packet(args):
    """Pakiet z argumentu: ścieżka, id (lub jego początek) albo nazwa folderu (lub jej początek).

    Toleruje dosłowne słowo "packet" przepisane z dokumentacji (`draft packet <id>`,
    `draft "packet <id>"`). Zwraca katalog pakietu albo None po wypisaniu listy otwartych.
    """
    words = " ".join(args.packet).split(None, 1) if args.packet else []
    if len(words) == 2 and words[0].lower() == "packet":
        words = [words[1]]
    raw = unicodedata.normalize("NFC", (words[0] if words else "").strip().strip("\"'"))
    exp = export_dir(args)
    packets = _open_packets(exp)
    if raw:
        cand = Path(raw)
        if (cand / "packet.json").is_file():
            return cand
        work = book_paths(exp)[3]
        if (work / raw / "packet.json").is_file():
            return work / raw
        low = raw.lower()
        by_id = [d for d, _ in packets if len(low) >= 4 and d.name.startswith(low)]
        if len(by_id) == 1:
            return by_id[0]
        by_folder = [(d, pk) for d, pk in packets
                     if unicodedata.normalize("NFC", pk.get("folder", "")).lower().startswith(low)]
        if len({pk["folder"] for _, pk in by_folder}) == 1:
            ready = [(d, pk) for d, pk in by_folder if _STAGE[args.cmd](d)]
            if args.cmd == "draft":  # najpierw bloki bez szkicu, potem do poprawki
                ready.sort(key=lambda x: (x[0] / "draft.json").exists())
            if ready:
                d, pk = ready[0]
                print(tr(UI_LANG, "kirja.info_packet_chosen", id=d.name, folder=pk["folder"],
                         block=pk["block_no"]))
                return d
        print(tr(UI_LANG, "kirja.err_packet_not_found", arg=raw, cmd=args.cmd))
    else:
        print(tr(UI_LANG, "kirja.err_packet_not_given", cmd=args.cmd))
    if not packets:
        print(tr(UI_LANG, "kirja.info_no_open_packets"))
        return None
    print(tr(UI_LANG, "kirja.open_packets_header"))
    for d, pk in packets:
        print(tr(UI_LANG, "kirja.open_packet_line", id=d.name, folder=pk["folder"], block=pk["block_no"],
                 files=_packet_files(d)))
    print(tr(UI_LANG, "kirja.packet_usage", cmd=args.cmd, id=packets[0][0].name))
    return None


_BATCH_READY = dict(_STAGE, draft=lambda d: not (d / "draft.json").exists() and not (d / "blind.json").exists(),
                    # pakiet z guesses.json czeka na judge — ponowny fill zapłaciłby drugi raz (audyt 2.2.2, M1)
                    fill=lambda d: (d / "blind.json").exists() and not (d / "guesses.json").exists())
_BATCH_CMDS = {"draft": lambda a: cmd_draft(a), "seal": lambda a: cmd_seal(a),
               "fill": lambda a: cmd_fill(a), "judge": lambda a: cmd_judge(a)}
_BATCH_PAID = {"draft": ("drafter", DRAFT_RETRIES + 1), "fill": ("filler", FILL_RETRIES + 1)}
_BATCH_SHUFFLED = ("fill", "judge")  # numer wpisu nadaje judge, więc tu losujemy kolejność


def _confirm(args):
    """Pytanie o koszt partii. Bez konsoli (agent, CI) tylko z -y — bez tracebacku EOFError."""
    if args.yes:
        return True
    try:
        answer = input(tr(UI_LANG, "kirja.batch_confirm"))
    except EOFError:
        print()
        print(tr(UI_LANG, "kirja.batch_need_yes", cmd=args.cmd))
        return None
    return answer.strip().lower() in YES_ANSWERS


def run_batch(args):
    """`<cmd> --all <folder>` / `<cmd> --all-folders`: każdy gotowy pakiet po kolei, jeden proces.

    Błąd jednego pakietu (szkic odrzucony, odmowa dostawcy, folder już nie przechodzi
    filtrów) idzie do raportu, a partia leci dalej; błąd wywołania (klucz, limit, sieć)
    zatrzymuje ją, bo każdy następny pakiet zapłaciłby za to samo. Kod wyjścia: 0 wszystko,
    4 tylko odrzucone szkice, 1 cokolwiek innego (także przerwana partia).
    """
    cmd = args.cmd
    if args.all and args.all_folders:
        print(tr(UI_LANG, "kirja.batch_err_both"))
        return 1
    if args.limit is not None:
        if args.limit < 1:
            print(tr(UI_LANG, "kirja.batch_err_limit_value"))
            return 1
        if not (args.all or args.all_folders) and args.packet:
            print(tr(UI_LANG, "kirja.batch_err_limit_packet", cmd=cmd))
            return 1
    if getattr(args, "force", False):  # po błędach --limit: komunikat o fladze, którą wpisano (audyt 2.2.3, L1)
        print(tr(UI_LANG, "kirja.batch_err_force"))
        return 1
    if args.limit is not None and not (args.all or args.all_folders):
        args.all_folders = True  # `<cmd> --limit N` bez folderu = losowo ze wszystkich
    exp = export_dir(args)
    if args.all_folders:
        if args.packet:
            print(tr(UI_LANG, "kirja.batch_err_no_arg"))
            return 1
        folder, scope = None, tr(UI_LANG, "kirja.batch_scope_all")
    else:
        if not args.packet:
            print(tr(UI_LANG, "kirja.batch_err_needs_folder", cmd=cmd))
            return 1
        folder = resolve_folder(exp, " ".join(args.packet))[0].name  # Refusal -> kod 3 w main
        scope = folder
    # nazwa wpisana inną wielkością liter przechodzi resolve_folder na Windows (audyt 2.2.2, M2)
    key = lambda s: unicodedata.normalize("NFC", s).lower()  # noqa: E731
    opened = [(d, pk) for d, pk in _open_packets(exp)
              if folder is None or key(pk.get("folder", "")) == key(folder)]
    if folder is None:  # folder, który przestał przechodzić filtry, nie dostaje płatnego wywołania (M1)
        verdict = {}
        for _, pk in opened:
            name = pk.get("folder", "")
            if name not in verdict:
                verdict[name] = (exp / name).is_dir() and evaluate_folder(exp / name)["ok"]
        refused = [(d, pk) for d, pk in opened if not verdict[pk.get("folder", "")]]
        if refused:
            print(tr(UI_LANG, "kirja.batch_skipped_folders", count=len(refused),
                     folders=", ".join(sorted({pk.get("folder", "") for _, pk in refused}))))
            opened = [(d, pk) for d, pk in opened if verdict[pk.get("folder", "")]]
    todo = [(d, pk) for d, pk in opened if _BATCH_READY[cmd](d)]
    if cmd == "draft":
        waiting = sum(1 for d, _ in opened if (d / "draft.json").exists() and not (d / "blind.json").exists())
        if waiting:
            print(tr(UI_LANG, "kirja.batch_skipped_drafts", count=waiting))
    if cmd == "fill":
        guessed_already = sum(1 for d, _ in opened if (d / "guesses.json").exists())
        if guessed_already:
            print(tr(UI_LANG, "kirja.batch_skipped_guesses", count=guessed_already))
    if not todo:
        print(tr(UI_LANG, "kirja.batch_none", cmd=cmd, scope=scope))
        return 0
    rng = random.Random(args.seed)
    if args.limit is not None and args.limit < len(todo):
        total = len(todo)
        picked = set(map(id, rng.sample(todo, args.limit)))
        todo = [x for x in todo if id(x) in picked]  # draft/seal zostają w kolejności bloków
        print(tr(UI_LANG, "kirja.batch_limited", count=len(todo), total=total, cmd=cmd))
    if cmd in _BATCH_SHUFFLED:
        rng.shuffle(todo)
        print(tr(UI_LANG, "kirja.batch_order", count=len(todo)))
        for n, (d, pk) in enumerate(todo, 1):
            print(tr(UI_LANG, "kirja.batch_order_line", n=n, id=d.name, folder=pk["folder"], block=pk["block_no"]))
    if cmd in _BATCH_PAID:
        role, tries = _BATCH_PAID[cmd]
        got = _llm(args, role)
        if got is None:
            return 1
        llm = got[0]
        print(tr(UI_LANG, "kirja.batch_summary", cmd=cmd, count=len(todo), scope=scope,
                 calls=len(todo) * tries, model=llm.model, endpoint=llm.endpoint))
        if cmd == "draft":
            sents = sum(len(pk["truth"]["sentences"]) for _, pk in todo)
            print(tr(UI_LANG, "kirja.batch_privacy", count=sents, endpoint=llm.endpoint))
        ok = _confirm(args)
        if ok is None:
            return 1
        if not ok:
            print(tr(UI_LANG, "kirja.batch_cancelled"))
            return 0
    failed, done, interrupted = [], 0, False
    try:
        for n, (d, pk) in enumerate(todo, 1):
            print(tr(UI_LANG, "kirja.batch_item", n=n, count=len(todo), id=d.name, folder=pk["folder"],
                     block=pk["block_no"]))
            args.packet, args.call_failed = str(d), False
            try:
                code = _BATCH_CMDS[cmd](args)
            except Refusal as e:
                print(tr(UI_LANG, "kirja.refusal", message=e))
                code = 3
            if code == 0:
                done += 1
                continue
            failed.append((d, pk, code))
            if args.call_failed:  # kod 1 zostaje w `failed`, więc wynik partii też będzie 1
                print(tr(UI_LANG, "kirja.batch_aborted", done=done, count=len(todo)))
                break
    except KeyboardInterrupt:  # Ctrl+C: podsumowanie zamiast gołego tracebacku (audyt 2.2.2, L1)
        interrupted = True
        print()
        print(tr(UI_LANG, "kirja.batch_interrupted", done=done, count=len(todo)))
    print(tr(UI_LANG, "kirja.batch_done", cmd=cmd, ok=done, count=len(todo)))
    if failed:
        print(tr(UI_LANG, "kirja.batch_failed_header"))
        for d, pk, code in failed:
            print(tr(UI_LANG, "kirja.batch_failed_line", id=d.name, folder=pk["folder"], block=pk["block_no"],
                     code=code))
    if interrupted:
        return 130
    if not failed:
        return 0
    return 4 if all(c == 4 for _, _, c in failed) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Księga Niedomówień / Sanomattomien kirja", allow_abbrev=False)
    ap.add_argument("--root", help=argparse.SUPPRESS)  # testy: inny katalog z export_results/
    sub = ap.add_subparsers(dest="cmd", required=True)

    def parser(name):  # prefiksy flag wyłączone: `--all-f` nie może znaczyć `--all-folders`
        return sub.add_parser(name, allow_abbrev=False)

    def batch_flags(s, paid=False, stage=True):
        s.add_argument("--all", action="store_true")
        s.add_argument("--all-folders", action="store_true")
        if paid:
            s.add_argument("-y", "--yes", action="store_true")
        if stage:  # `prepare` ma własne --limit (liczba nowych bloków)
            s.add_argument("--limit", type=int)  # N losowych gotowych pakietów; bez folderu = wszystkie foldery
            s.add_argument("--seed", type=int, help=argparse.SUPPRESS)  # testy: powtarzalny wybór i kolejność

    s = parser("scan"); s.add_argument("--folder"); s.add_argument("--json", action="store_true")
    s.add_argument("--blocks", action="store_true")
    s.add_argument("folder_pos", nargs="?", metavar="FOLDER")
    s = parser("prepare"); s.add_argument("--folder"); s.add_argument("--limit", type=int, default=1)
    s.add_argument("folder_pos", nargs="?", metavar="FOLDER")
    s.add_argument("--verbose", action="store_true")
    batch_flags(s, stage=False)
    s = parser("draft"); s.add_argument("packet", nargs="*", metavar="ID"); s.add_argument("--force", action="store_true")
    s.add_argument("--provider", choices=sorted(llm_klient.PROVIDERS)); s.add_argument("--model")
    # pomiary: effort inny niż ustalony dla roli (`default` = bez pola)
    s.add_argument("--effort", choices=EFFORT_CHOICES, help=argparse.SUPPRESS)
    batch_flags(s, paid=True)
    s = parser("seal"); s.add_argument("packet", nargs="*", metavar="ID")
    batch_flags(s)
    s = parser("fill"); s.add_argument("packet", nargs="*", metavar="ID")
    s.add_argument("--provider", choices=sorted(llm_klient.PROVIDERS)); s.add_argument("--model")
    s.add_argument("--effort", choices=EFFORT_CHOICES, help=argparse.SUPPRESS)
    batch_flags(s, paid=True)
    s = parser("judge"); s.add_argument("packet", nargs="*", metavar="ID")
    batch_flags(s)
    parser("status")
    s = parser("tidy"); s.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if getattr(args, "folder_pos", None) and not args.folder:  # `prepare <folder>` bez --folder
        args.folder = args.folder_pos
    if args.cmd in _STAGE and (args.all or args.all_folders or args.limit is not None):
        try:
            return run_batch(args)
        except Refusal as e:
            print(tr(UI_LANG, "kirja.refusal", message=e))
            return 3
    if args.cmd in _STAGE:
        found = resolve_packet(args)
        if found is None:
            return 1
        args.packet = str(found)
    try:
        return {"scan": cmd_scan, "prepare": cmd_prepare, "draft": cmd_draft, "seal": cmd_seal, "fill": cmd_fill,
                "judge": cmd_judge, "status": cmd_status, "tidy": cmd_tidy}[args.cmd](args)
    except Refusal as e:
        print(tr(UI_LANG, "kirja.refusal", message=e))
        return 3


if __name__ == "__main__":
    sys.exit(main())
