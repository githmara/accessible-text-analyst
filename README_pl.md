# Accessible Text Analyst

Wielojęzyczny potok NLP zaprojektowany z myślą o **dostępności dla czytników ekranu** (NVDA, JAWS, VoiceOver, Narrator). Cały kod, wyjścia konsolowe i raporty są przygotowane tak, aby technologia asystująca odczytywała je czysto: bez kolorów ANSI, bez emoji, bez pasków postępu i bez pseudografiki.

> **Inne języki:** [English](README.md) · [русский](README_ru.md) · [suomi](README_fi.md) · [íslenska](README_is.md) · [italiano](README_it.md) · [Deutsch](README_de.md) · [español](README_es.md) · [français](README_fr.md)

> **Status i18n (v1.0).** Przetłumaczone jest tylko README. Narracja w notebooku, całe wyjście konsolowe, `CLAUDE.md` i komentarze w kodzie pozostają w językach oryginalnych (głównie rosyjski, w patchach i warstwie szamańskiej — polski). Tłumaczenie reszty jest świadomie odłożone na v1.1 — szczegóły w `release_notes.md`.

## Zawartość projektu

- `accessible_text_analyst.ipynb` — notatnik Jupyter z kompletnym potokiem analizy (42 komórki: 21 kodu + 21 markdown; narracja w środku notatnika jest po rosyjsku). Zapisuje dwa artefakty dostępnościowe (`accessible_text.html`, `accessible_text.docx`), w których każdy akapit i każde zdanie obcojęzyczne ma własny atrybut `lang` — czytniki ekranu i syntezatory TTS przełączają głos automatycznie, nawet offline.
- `generate_report.py` — skrypt post-procesujący, który zamienia wykonany notatnik w jeden dostępny plik HTML (`analysis_report.html`). Fragmenty obcojęzyczne owija w `<span lang="target_lang">`, a — niezależnie od języka korpusu — twardo oznacza `<span lang="en">` przy treściach technicznie angielskich (tagi POS, etykiety NER, identyfikatory modeli spaCy/Hugging Face, ścieżki ASCII). Kod inline i bloki kodu w narracji dostają hurtem `lang="en"`. W trybie czytelnika (`remove_noise: true`) skraca diagnostyczne pętle „per dokument" do pierwszych kilku dokumentów, zamiast wypisywać setki.
- `run_all.py` — launcher całego darmowego łańcucha lokalnego: rejestruje jądro Jupytera `analyst_env`, jeśli go brakuje, uruchamia notatnik bez interfejsu (bez interaktywnej komórki pytań) i zapisuje jego wyjścia w `.ipynb`, a potem uruchamia `generate_report.py`, `shamanic_pipeline.py` i — dla korpusu fińskiego — `scan` Księgi Niedomówień. Nigdy nie uruchamia kroku płatnego (rytuały LLM, głosy ElevenLabs, `draft`/`fill` Księgi).
- `generate_diagnostic.py` — niezależny generator pełnego raportu **diagnostycznego** (`diagnostic_report.html`) budowanego wprost z eksportów CSV/JSON notatnika (nie z wyjścia `generate_report.py`). Nawigowalna, dostępna dla czytników ekranu struktura: spis treści `<nav>` plus sekcje — każda z własnym nagłówkiem i listami — dla przeglądu, tematów z akapitami, tez, nazwanych encji wg typu i najważniejszych słów kluczowych. Etykiety strukturalne podążają za `ui_lang`; fragmenty korpusu dostają `<span lang="…">`, etykiety NER — `<span lang="en">`.
- `generate_md.py` — konwertuje `analysis_report.html` na `gemini_notebook_report.md` do Gemini Notebook (dawniej NotebookLM). Spany dostępnościowe są rozpakowywane, bo Gemini Notebook ich nie konsumuje.
- `shamanic_pipeline.py` *(opcjonalny)* — post-procesor bez LLM, który zamienia eksportowane przez notatnik pliki CSV/JSON w rytualne artefakty tekstowe (`oracle_script.txt`, `lore_fragments/`, `raw_roots_chant.txt`, `prophecies.txt`, a — gdy włączona jest opcjonalna analiza sentymentu — także `emotional_undertow.txt`), w pełni zlokalizowane we wszystkich dziewięciu wspieranych językach.
- `shamanic_ai.py` *(opcjonalny, oparty na LLM)* — wywołuje LLM (domyślnie OpenAI; OpenRouter albo dowolny endpoint zgodny z OpenAI przez `llm_provider`), by wygenerować cztery głosy narracyjne (`Katla`, `Vieno`, `Lumi`, `Sami`) na tych samych eksportach. Gdy obecny jest opcjonalny `sentiment.csv`, Vieno buduje swoją pieśń na łuku emocjonalnym tekstu zamiast na surowych zdaniach. Wymaga klucza wybranego providera w pliku `golden_key.env`.
- `shamanic_voice.py` *(opcjonalny, wymaga ElevenLabs)* — samodzielny skrypt jednorazowy, który syntetyzuje cztery artefakty narracyjne wytworzone przez `shamanic_ai.py` do plików audio `.mp3` przez API ElevenLabs, loguje każdy sukces/błąd do konsoli i kończy działanie (bez bota, bez serwera). Wymaga `ELEVENLABS_API_KEY` w `golden_key.env` oraz mapowania `voices` w konfiguracji.
- `shamanic_locale.py` — pakiet lokalizacyjny dla obu skryptów szamańskich (szablony, nagłówki i fallbacki Lumi we wszystkich dziewięciu językach).
- `ksiega_niedomowien.py` *(opcjonalny, tylko fiński, z udziałem agenta)* — Księga Niedomówień (*Sanomattomien kirja*): zamienia `raw_roots_chant.txt` w przyrostowo rosnący kryptograficzny dziennik z lukami, których ślepy model nie zdołał odgadnąć. To deterministyczny pomocnik skilla z `skills/ksiega-niedomowien/SKILL.md`; komunikaty konsoli podążają za `ui_lang`.
- `helsinki_reacts.py` *(opcjonalnie, z LLM)* — satyryczny scenariusz streamu: Valtteri z Helsinek reaguje razem z fińskim czatem na nagranie (folder eksportu albo plik tekstowy). Prompt systemowy leży poza kodem (`helsinki_reacts.example.md`, własna kopia w `helsinki_reacts.md`), a język streama idzie za `reacts_lang`, potem `ui_lang`. Wymaga klucza wybranego providera w `golden_key.env`.

## Co robi potok

1. Wczytuje tekst z pliku (`.pdf`, `.txt`, `.docx`, `.md`, `.html` lub obrazów: `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`, `.webp`) lub z URL — usuwając powtarzające się nagłówki/stopki, panele boczne, sekcje „Powiązane artykuły” i podobne szablony. Skanowane PDF-y i obrazy są obsługiwane przez OCR: każdy język z `corpus_languages` czyta stronę własnym silnikiem (OCR wbudowany w Windows 10/11 albo Tesseract dla języka, którego Windows nie ma — dziś islandzkiego), RapidOCR czyta ją jeszcze raz jako zapas, a słownik każdego języka wybiera z wszystkich odczytów formy słownikowe. W pliku `.docx` tabele, pola tekstowe i wstawione obrazy są czytane w kolejności dokumentu: obraz daje swój tekst alternatywny, obraz bez niego czyta ten sam OCR (raz na plik obrazu, choćby się powtarzał), a każdy obraz, którego nie udało się odczytać, jest zgłaszany numerem. Nagłówki, stopki, wykresy i SmartArt nie są czytane, ale podsumowanie wczytania podaje ich liczbę (tekst alternatywny wykresu trafia do treści); śledzone usunięcia są pomijane, a śledzone wstawki czytane.
2. Ustala język każdego słowa ze słowników języków wymienionych w `corpus_languages` (zob. **Język każdego słowa**): język bazowy steruje potokiem spaCy, a obce cytaty i nazwy stają się odcinkami językowymi.
3. Uruchamia spaCy raz na każdy segment tekstu: model języka bazowego przetwarza tekst bazowy razem z obcymi wtrąceniami, a każdy obcy blok — model jego własnego języka, ładowany na żądanie przez `get_nlp()` (owinięte w `functools.lru_cache(maxsize=2)`, więc w pamięci podręcznej są najwyżej dwa modele). Nie ma przebiegu resegmentacji ani drugiego przebiegu wielojęzycznego.
4. Tokenizacja → filtrowanie stop-słów → lematyzacja → tagowanie POS → NER, każdy token analizowany modelem własnego języka.
5. Reprezentacje wektorowe: Bag of Words, TF-IDF + wyszukiwanie auto-zapytaniem z rankingiem kosinusowym.
6. Struktura: zdania → akapity (po 3–6 zdań) → tezy (najlepsze zdanie na akapit). Każde zdanie niesie swój język i swoje obce wtrącenia; każdy akapit — swój przeważający język.
7. Modelowanie tematów przez KMeans na wektorach akapitowych spaCy.
8. *(Opcjonalnie, domyślnie wyłączone)* Per-akapitowa ocena sentymentu modelem `cardiffnlp/twitter-xlm-roberta-base-sentiment`, zapisywana do `sentiment.csv`. Wynik nigdy nie jest pokazywany użytkownikowi — istnieje wyłącznie jako pożywka dla warstwy szamańskiej. Zobacz **Konfiguracja** (`enable_sentiment`).
9. Eksport CSV/JSON + tekstowy raport podsumowujący + dostępny HTML i DOCX + globalny raport HTML (`analysis_report.html`).

## Wspierane języki

| Kod  | Język      | Model spaCy            | NER / wektory  |
|------|------------|------------------------|----------------|
| pl   | polski     | `pl_core_news_lg`      | spaCy          |
| ru   | rosyjski   | `ru_core_news_lg`      | spaCy          |
| en   | angielski  | `en_core_web_lg`       | spaCy          |
| it   | włoski     | `it_core_news_lg`      | spaCy          |
| de   | niemiecki  | `de_core_news_lg`      | spaCy          |
| es   | hiszpański | `es_core_news_lg`      | spaCy          |
| fr   | francuski  | `fr_core_news_lg`      | spaCy          |
| fi   | fiński     | `fi_core_news_lg`      | spaCy          |
| is   | islandzki  | `spacy.blank("is")` + Hugging Face | `mideind/IceBERT` (wektory), `grammatek/icelandic-ner-bert` (NER) |

Dla islandzkiego nie ma pełnego modelu spaCy, więc do pustego potoku wpięte są dwa modele Hugging Face. Pierwsze pobranie zajmuje ~1,3 GB na dysku i wymaga połączenia z Internetem; kolejne uruchomienia korzystają z cache HF.

**Opcjonalne ulepszenie fińskiej morfologii (omorfi).** Statystyczny lematyzator w `fi_core_news_lg` słabo radzi sobie z fińską morfologią aglutynacyjną — regularnie produkuje śmieciowe lematy w rodzaju *kytköknen* czy *pisttää*. Jeśli zainstalowany jest czysto pythonowy pakiet `omorfi`, a jego automaty FST zostały pobrane (patrz Instalacja, krok 5), notatnik dokłada komponent `omorfi_lemmas`, który nadpisuje lematy i cechy morfologiczne UD analizami słownikowymi wszędzie tam, gdzie zgadzają się one z częścią mowy z taggera spaCy (`kytköksistä` → `kytkös`, `Euroopassa` → `Eurooppa`, `pistät` → `pistää`). Bez pakietu lub automatów potok po cichu zostaje przy standardowym zachowaniu spaCy.

## Język każdego słowa

Języki tekstu wymieniasz w `corpus_languages` (`config.json`; dawna nazwa `ocr_languages` nadal jest czytana). Ze słowników tych języków notatnik ustala:

1. **Język bazowy** (`LANG`) — język, którego słownik zna największą część słów korpusu (udziały są wypisywane). Steruje głównym potokiem spaCy.
2. **Język każdego słowa** (`odcinki_jezykowe.py`). Słowo, którego nie zna słownik bazy, a zna słownik innego wymienionego języka, należy do tego języka; słowo znane kilku z nich trafia do najmniejszego alfabetu, który mieści wszystkie jego litery — dzięki temu angielskiego słowa nie przejmuje słownik polski, który zna wiele angielskich form, a `Łódź` zostaje polska. Pismo jest faktem: słowo zapisane cyrylicą w tekście łacińskim dostaje język cyrylicki, nawet gdy żaden nie jest wymieniony.
3. **Obce odcinki** — co najmniej dwa kolejne obce słowa jednego języka w obrębie zdania albo jedno słowo z literami, których nie ma alfabet bazy. Odcinek obejmujący całe zdania jest **blokiem** i przetwarza go własny model spaCy (zdania, NER, lematy). Odcinek wewnątrz zdania bazowego jest **wtrąceniem**: zdanie zostaje przy modelu bazy, a wtrącenie dostaje lematy i tagi POS od modelu swojego języka.

Wynik niesie eksport: `<span lang="…">` w `accessible_text.html` i osobny `Run` z `<w:lang>` w `accessible_text.docx` dla każdego obcego zdania i każdego wtrącenia, więc czytnik ekranu przełącza głos dokładnie na cytacie albo nazwisku, a nie na całym zdaniu. Wszystkie odcinki są też wypisane w `language_spans.csv`, a `sentences.csv` ma kolumnę `lang`.

Słowniki: wektory spaCy (skończona lista form) dla polskiego, angielskiego, rosyjskiego, włoskiego, niemieckiego, hiszpańskiego i francuskiego; `omorfi` dla fińskiego; BÍN (`islenska`) dla islandzkiego — te same słowniki, których używa głosowanie OCR. Przy jednym języku w `corpus_languages` żaden słownik się nie ładuje i oznaczane są tylko słowa innego pisma. Brak słownika zatrzymuje przebieg komunikatem, który mówi, co zrobić.

**Które języki wymienić.** Zmierzone na 20 fińskich transkryptach (55 000 słów), w których pada wiele polskich nazwisk: przy `["fi", "en"]` notatnik znajduje 34 odcinki angielskie (terminy i cytaty); przy `["fi", "pl", "en"]` znajduje dodatkowo 57 odcinków polskich — polskie nazwiska i kilka polskich zwrotów, czytane teraz głosem polskim zamiast fińskiego — i żadne angielskie słowo nie trafia do polskiego. Dlatego:

- wymień każdy język, z którego w tekście padają **cytaty**;
- dla tekstu napisanego w jednym języku, który wspomina **nazwy** z innego (polskie nazwiska w fińskim tekście), dodaj język tych nazw: nazwy w formie podstawowej i nazwy z literami, których nie ma alfabet bazy (`ł`, `ś`), przeczyta wtedy głos ich języka. Nazwa odmieniona wyłącznie literami alfabetu bazy (`Kowalskille`) i tak zostaje w języku bazowym;
- nie wymieniaj języka, którego w tekście nie ma: dodaje tylko fałszywych kandydatów.

**Dlaczego nie detektor statystyczny.** Do ATA 1.x `lingua-language-detector` klasyfikował całe zdania. Na tych samych transkryptach oznaczył 127 zdań jako obce, niemal wszystkie błędnie; heurystyki potrzebne, by to stłumić, zostawiały 2 zdania i żadnego z angielskich cytatów. ATA 2.0 go usunęło. Raport globalny (`generate_report.py`) oznacza obce słowa w rosyjskiej narracji tymi samymi słownikami (języki z `corpus_languages` plus angielski).

## Wymagania

- Python 3.12 lub nowszy (zależności przetestowane na Pythonie 3.14).
- ~1,5 GB wolnego miejsca na dysku na modele `_lg` spaCy (po jednym na język). Dodaj ~1,3 GB, jeśli włączasz wsparcie dla islandzkiego (Hugging Face `transformers` + `torch` + IceBERT + icelandic-ner-bert). Islandzki NER czyta cały dokument w nakładających się oknach: na CPU ok. 4 tys. znaków na sekundę, więc książka (1 MB tekstu islandzkiego) to kilka minut.
- Wsparcie OCR (opcjonalne): pakiety `winrt-*` (poniżej 1 MB) oraz, dla każdego języka z `corpus_languages`, pakiet językowy Windows z optycznym rozpoznawaniem znaków (Ustawienia > Czas i język > Język i region); `rapidocr` z `onnxruntime` (modele, około 40 MB, pobierają się przy pierwszym wywołaniu OCR); dla języka bez silnika Windows (dziś islandzkiego) `tesserocr` i model tessdata_best tego języka w katalogu `tessdata` repozytorium (islandzki: https://github.com/tesseract-ocr/tessdata_best/raw/main/isl.traineddata, około 9,5 MB) oraz słownik `islenska` (~62 MB). OCR nie potrzebuje już `torch`. Brak silnika albo słownika zatrzymuje przebieg komunikatem, który wskazuje naprawę. Słownik islandzki: The Database of Icelandic Morphology (BÍN), The Árni Magnússon Institute for Icelandic Studies, autorka i redaktorka Kristín Bjarnadóttir, CC BY-SA 4.0.
- Dodaj ~130 MB, jeśli włączasz ulepszenie fińskiej morfologii (automaty FST `omorfi` pobierane poleceniem `omorfi-download`).
- Połączenie z Internetem przy pierwszym uruchomieniu (pobieranie modeli).

## Konfiguracja środowiska

Wybierz jedną z trzech opcji poniżej. Wszystkie kończą się tym samym `pip install -r requirements.txt` i pobraniem modeli spaCy.

### Opcja A — lokalny `venv` (zalecana do codziennego użytku)

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate

# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Katalog `.venv/` jest w `.gitignore`. Z poziomu aktywnego venv przejdź do sekcji **Instalacja**.

### Opcja B — Anaconda / Miniconda

```bash
conda create -n accessible-text-analyst python=3.14
conda activate accessible-text-analyst
```

Następnie przejdź do **Instalacji**. `pip` dołączony do Anacondy działa bez problemu — projekt nie ma osobnej listy pakietów Conda.

### Opcja C — Google Colab (bez instalacji lokalnej)

Otwórz nowy notatnik w Colab i wklej do pierwszej komórki:

```python
!git clone https://github.com/<your-fork>/accessible_text_analyst.git
%cd accessible_text_analyst
!pip install -r requirements.txt
!python -m spacy download en_core_web_lg
# Dodaj linie poniżej tylko dla języków, których faktycznie potrzebujesz:
# !python -m spacy download pl_core_news_lg
# !python -m spacy download ru_core_news_lg
# !python -m spacy download it_core_news_lg
# !python -m spacy download fi_core_news_lg
# !python -m spacy download de_core_news_lg
# !python -m spacy download es_core_news_lg
# !python -m spacy download fr_core_news_lg
```

Następnie wgraj `config.json` (lub `config.ini`) przez panel Files, ustaw `source_file` i uruchom notatnik. Uwaga: sesje Colab są ulotne — pobrane modele i artefakty `export_results/` znikają, gdy runtime się skończy. Do dłuższej pracy zamontuj Google Drive i zapisuj wyjście tam.

## Instalacja

```bash
# 1. Zależności Pythona
pip install -r requirements.txt

# 2. Modele spaCy — pobierz tylko te języki, których naprawdę potrzebujesz.
# Warianty *_lg są wymagane, bo modelowanie tematów potrzebuje wektorów słów.
python -m spacy download pl_core_news_lg
python -m spacy download ru_core_news_lg
python -m spacy download en_core_web_lg
python -m spacy download it_core_news_lg
python -m spacy download fi_core_news_lg
python -m spacy download de_core_news_lg
python -m spacy download es_core_news_lg
python -m spacy download fr_core_news_lg

# 3. (Opcjonalnie) Wsparcie dla islandzkiego — odkomentuj `transformers` i
# `torch` w requirements.txt i ponownie uruchom `pip install -r requirements.txt`.
# IceBERT i icelandic-ner-bert są wtedy pobierane z Hugging Face przy pierwszym uruchomieniu.

# 4. (Opcjonalnie) Analiza sentymentu — odkomentuj `transformers`, `torch`,
# `sentencepiece`, `protobuf` i `tiktoken` w requirements.txt, ponownie uruchom
# instalację i ustaw "enable_sentiment": true w config.json. Model
# (~1,1 GB) jest pobierany z Hugging Face przy pierwszym uruchomieniu i potem cache'owany.
# Wszystkie pięć pakietów jest potrzebnych razem do zbudowania tokenizatora XLM-RoBERTa.

# 5. (Opcjonalnie) Ulepszenie fińskiej morfologii — odkomentuj `omorfi`
# w requirements.txt, ponownie uruchom instalację, a następnie pobierz automaty
# FST (~130 MB plików *.hfst rozpakowanych do korzenia repozytorium; są w .gitignore).
# Uruchom z korzenia repozytorium:
omorfi-download

# 6. (Opcjonalnie) Sprawdź zainstalowane wersje wobec granic z
# requirements.txt i wobec PyPI. Tylko ostrzega, niczego nie blokuje:
python audyt_zaleznosci.py
```

## Konfiguracja

Skopiuj przykładowy plik konfiguracyjny do lokalnej kopii. Akceptowane są zarówno `config.json`, jak i `config.ini` — **zawartość jest w obu przypadkach JSON-em**; rozszerzenie `.ini` jest czysto ergonomicznym ustępstwem wobec nietechnicznych użytkowników Windows, dla których `.json` nie ma żadnego skojarzonego programu.

```bash
# Wybierz jedno:
cp config.example.json config.json
cp config.example.ini  config.ini
```

`config.json` i `config.ini` oba są w `.gitignore`, więc każdy użytkownik trzyma własną lokalną kopię.

Zawartość:

```json
{
  "source_file": "C:/path/to/document.pdf",
  "custom_patterns": [],
  "remove_noise": true,
  "corpus_languages": ["en"],
  "enable_sentiment": false,
  "ui_lang": "",
  "lumi_katla_lines": null,
  "lumi_vieno_lines": null,
  "llm_provider": "",
  "llm_model": "",
  "llm_base_url": "",
  "shamanic_effort": "",
  "kirja_llm_provider": "",
  "kirja_drafter_model": "",
  "kirja_drafter_effort": "",
  "kirja_filler_model": "",
  "reacts_llm_provider": "",
  "reacts_model": "",
  "reacts_effort": "",
  "reacts_lang": "",
  "voices": {
    "katla": "",
    "vieno": "",
    "lumi": "",
    "sami": ""
  }
}
```

| Klucz              | Typ              | Cel |
|--------------------|------------------|-----|
| `source_file`      | string           | Ścieżka do pliku (`.pdf`, `.txt`, `.docx`, `.md`, `.html` lub obraz) **albo** URL (`http://`, `https://`). Pusty string lub brak pliku → wbudowany przykładowy korpus. |
| `custom_patterns`  | string[]         | Opcjonalna lista wyrażeń regularnych usuwanych z surowego tekstu (żywe nagłówki, stopki, powtarzające się szablony). Przykład: `["Editorial: .*", "Copyright \\d{4}"]`. |
| `remove_noise`     | boolean          | Przełącza `generate_report.py` między trybem czytelnika (`true`, ukrywa paski ładowania Hugging Face/torch i tabele lematyzacji/POS) a pełnym trybem diagnostycznym (`false`). |
| `corpus_languages` | string[]         | Języki TEKSTU (kody paczek językowych: `de`, `en`, `es`, `fi`, `fr`, `is`, `it`, `pl`, `ru`); dawna nazwa `ocr_languages` nadal jest czytana. Ich słowniki wybierają język bazowy i język każdego słowa (zob. **Język każdego słowa**), a przy skanowanych PDF-ach i obrazach każdy z nich czyta stronę własnym silnikiem OCR. Wymieniaj tylko języki, które naprawdę występują w tekście: nadmiarowy język spowalnia OCR i dodaje fałszywych kandydatów. Łacinkę i cyrylicę można mieszać (`["fi", "ru"]`). |
| `enable_sentiment` | boolean          | Włącza opcjonalną per-akapitową analizę sentymentu (domyślnie `false`). Wymaga zakomentowanych zależności sentymentu (zobacz Instalacja krok 4). Zapisuje `sentiment.csv`; wynik nigdy nie jest pokazywany użytkownikowi, służy wyłącznie jako pożywka dla warstwy szamańskiej (rytuał `emotional_undertow.txt` i pieśń Vieno). Przy jakimkolwiek błędzie ładowania jest po cichu pomijana — bez fallbacku. |
| `ui_lang`          | string           | Język UI dla wyjścia konsoli i atrybutu `<html lang>` generowanego raportu (`pl` / `en` / `ru` / `fi` / `is` / `it` / `de` / `es` / `fr`). Pusty string lub nieznany kod → fallback `en`. Niezależny od języka analizowanego korpusu — ten ustalają słowniki `corpus_languages`. |
| `lumi_katla_lines` | integer lub null | Opcjonalny limit ornamentu dla raportu Lumi z `shamanic_ai.py`: ile niepustych linii monologu Katli widzi Lumi. `null` lub brak klucza = cała treść; integer N > 0 = pierwsze N linii. |
| `lumi_vieno_lines` | integer lub null | To samo co `lumi_katla_lines`, dla pieśni ech Vieno. |
| `voices`           | obiekt          | Mapuje każdy głos szamański (`katla` / `vieno` / `lumi` / `sami`) na identyfikator głosu ElevenLabs, używany przez `shamanic_voice.py`. Głos z pustym lub brakującym ID jest pomijany. Potrzebne tylko, jeśli uruchamiasz dyspozytor audio. |
| `llm_provider` | string | Provider LLM dla `shamanic_ai.py` i Księgi: `openai` (domyślnie), `openrouter` albo `openai_compat`. Każdy provider czyta z `golden_key.env` wyłącznie własny klucz — patrz *Providerzy LLM i klucze* poniżej. |
| `llm_model` | string | Model dla tego providera. Pusty = domyślny providera (`gpt-6.1-sol` / `openai/gpt-6.1-sol`); wymagany dla `openai_compat`. |
| `llm_base_url` | string | Adres endpointu, czytany **wyłącznie** przez `openai_compat` (np. `http://localhost:1234/v1`). Ignorowany przez `openai` i `openrouter`, które mają adresy na sztywno. |
| `shamanic_effort` | string | Effort myślenia rytuałów (`shamanic_ai.py`): `low`, `medium` albo `high`. Pusty = `medium` tam, gdzie myślenie wraca czytelne (Claude przez OpenRouter); gdzie indziej pole nie jest wysyłane i decyduje ustawienie domyślne modelu. Effort powyżej `low` dostaje tylko Claude przez OpenRouter; przez `openai_compat` pole nigdy nie jest wysyłane. |
| `kirja_llm_provider` | string | Opcjonalne nadpisanie providera dla Księgi (`ksiega_niedomowien.py draft` / `fill`). Pusty = `llm_provider`. |
| `kirja_drafter_model` | string | Model dla `draft` (autor szkiców Księgi przez API). Pusty = domyślny providera albo `llm_model`, gdy Księga używa providera globalnego. |
| `kirja_drafter_effort` | string | Effort myślenia dla `draft`: `low`, `medium` albo `high`. Pusty = `high`. Effort powyżej `low` dostaje tylko Claude przez OpenRouter; pozostałe modele dostają `low`. Przez `openai_compat` pole nigdy nie jest wysyłane. |
| `kirja_filler_model` | string | Model dla `fill` (ślepy wypełniacz luk Księgi). Ten sam fallback co `kirja_drafter_model`. |
| `reacts_llm_provider` | string | Opcjonalne nadpisanie providera dla `helsinki_reacts.py`. Pusty = `llm_provider`. |
| `reacts_model` | string | Model dla `helsinki_reacts.py`. Pusty = domyślny providera albo `llm_model`, gdy Helsinki Reacts używa providera globalnego. |
| `reacts_effort` | string | Effort myślenia dla `helsinki_reacts.py`: `low`, `medium` albo `high`. Pusty = `medium` tam, gdzie myślenie wraca czytelne, gdzie indziej `low`. `--effort` ma pierwszeństwo. Effort powyżej `low` dostaje tylko Claude przez OpenRouter; przez `openai_compat` pole nigdy nie jest wysyłane. |
| `reacts_lang` | string | Język streama `helsinki_reacts.py` (kod jak w `ui_lang`). Pusty = `ui_lang`. `fi` = stream po fińsku; każdy inny = jego przekład z fińskimi wtrąceniami. |

> **Providerzy LLM i klucze.** Klucz jest przywiązany do jednego hosta i nigdy nie jest wysyłany gdzie indziej: `openai` → `OPENAI_API_KEY` → `api.openai.com`; `openrouter` → `OPENROUTER_API_KEY` → `openrouter.ai`; `openai_compat` → `LLM_COMPAT_API_KEY` → `llm_base_url`. Provider jest wybierany jawnie, nigdy nie jest zgadywany z adresu, więc skierowanie jednego skryptu do innej usługi nie może ani ujawnić klucza pierwszej usługi, ani zepsuć drugiego skryptu. Klucz sprzed v1.7.0 `kirja_filler_base_url` (wysyłał `OPENAI_API_KEY` pod dowolny adres) jest odrzucany z komunikatem migracyjnym. W OpenRouterze identyfikatory modeli mają prefiks dostawcy (`openai/gpt-4o`, `anthropic/claude-sonnet-5.5`), a ustawienia prywatności konta pozwalają wykluczyć dostawców, którzy mogą trenować na Twoich promptach.

> **Analiza sentymentu — koszt CPU.** Przy `enable_sentiment: true` przebieg per akapit jest obliczeniowo kosztowny na CPU — z grubsza porównywalny z uruchomieniem lokalnego Whisper (mowa na tekst) na CPU. Na starszych lub ograniczonych termicznie maszynach to utrzymujące się obciążenie może być realnym obciążeniem dla procesora; włączaj je świadomie, najlepiej na maszynie z GPU lub z zapasem mocy na długotrwałą pracę pod pełnym obciążeniem.

> **`ui_lang` — zakres lokalizacji.** Wyjście konsolowe samodzielnych skryptów (`generate_report.py`, `generate_md.py`, `generate_diagnostic.py`, `shamanic_pipeline.py`, `shamanic_ai.py`, `ksiega_niedomowien.py`, `helsinki_reacts.py`) jest lokalizowane przez `ui_lang`. Wyjście stdout **notatnika nie jest** lokalizowane — jest zahardkodowane po rosyjsku (tylko nazwa pliku z tezami podąża za wykrytym językiem korpusu). Raport w trybie czytnika `analysis_report.html` zachowuje rosyjską narrację notatnika (jego korzeniem jest `<html lang="ru">`); w pełni zlokalizowanym przez `ui_lang`, skierowanym do użytkownika artefaktem jest **`diagnostic_report.html`** produkowany przez `generate_diagnostic.py`. Tłumaczenia w `fi` / `is` / `it` / `de` / `es` / `fr` są w wersji draft i nie zweryfikowane — zgłaszaj nieścisłości na GitHubie.

> **Ścieżki Windows i regexy — ważne.** Treść configu jest JSON-em, a JSON nie ma składni raw-string. Pojedynczy backslash escapeuje kolejny znak (`\U`, `\d`, `\n` są specjalne), więc ścieżka windowsowa zapisana jako `"C:\Users\marek\doc.pdf"` da błąd parsowania JSON. Są dwa poprawne sposoby:
>
> - **Forward slashe** (najprostsze, działają też na Windows): `"C:/Users/marek/doc.pdf"`.
> - **Podwójne backslashe**: `"C:\\Users\\marek\\doc.pdf"`.
>
> Ta sama reguła obowiązuje dla każdego wyrażenia regularnego w `custom_patterns`: pisz `"\\d{4}"`, nie `"\d{4}"`; pisz `"Copyright \\d{4}"`, nie `"Copyright \d{4}"`. W JSON nie ma składni `r"…"` dla raw-stringów.

## Uruchamianie

Skrypty numerowane poniżej są uruchamiane **po kolei**: każdy konsumuje artefakty wyprodukowane przez poprzedni.

### Skrót: cały łańcuch lokalny (`run_all.py`)

```bash
# notatnik -> generate_report.py -> shamanic_pipeline.py -> scan Księgi (tylko fiński)
python run_all.py
# użyj wyjść już zapisanych w notatniku
python run_all.py --skip-notebook
# pełna diagnostyka ostrzeżeń bibliotek, niezależna od configa
python run_all.py --warnings-as-errors
```

Kroki 1, 2 i 4 poniżej, a dla korpusu fińskiego także `scan` Księgi Niedomówień, jednym poleceniem. Uruchamiaj go Pythonem z `.venv` repo: jeśli brakuje jądra `analyst_env`, zostanie zarejestrowane dla tego interpretera. Łańcuch zatrzymuje się na pierwszym kroku, który się wywróci; kod wyjścia 3 oznacza, że odmówiła bramka źródła raportu (patrz krok 2). Notatnik celowo wycisza ostrzeżenia bibliotek, żeby nie trafiały do raportu z analizą. `--warnings-as-errors` to osobny tryb pełnej diagnostyki: pomija `config.json` i przepuszcza kopię notatnika z syntetycznym korpusem przez każdy komponent (PDF z naprawą fontu i skanem do OCR, wszystkie formaty wejścia i adres URL z lokalnego serwera, sentyment, islandzki, omorfi). Rejestruje każde ostrzeżenie, także w kodzie, który łapie wyjątki, i wypisuje je wszystkie pod nagłówkiem komórki, w brzmieniu biblioteki, z miejscem wywołania. Znane, nieszkodliwe ostrzeżenia (`diagnostyka.ZNANE_OSTRZEZENIA`) dostają osobną linię i nie liczą się do wyniku. Tryb wymaga wszystkich zależności opcjonalnych z `requirements.txt` i modelu `fi_core_news_lg`, a komponent, który się nie załaduje, zatrzymuje go z komunikatem. Notatnik i `export_results/` zostają nietknięte, raport i dalsze kroki się nie uruchamiają; kod wyjścia 4 = są nowe ostrzeżenia, 0 = żadnego. Rejestr obejmuje moduł `warnings` w procesie notatnika: komunikaty wysyłane przez `logging` (np. przez `transformers`) i ostrzeżenia procesów potomnych są poza nim. Gdy biblioteka podmieni rejestr (np. `logging.captureWarnings`), tryb kończy się kodem 1 zamiast fałszywego „czysto”; tak samo przerwanie Ctrl+C, po wypisaniu zebranych ostrzeżeń. Uruchamiaj go po aktualizacji bibliotek.

### 1. Notatnik (obowiązkowy)

```bash
jupyter notebook accessible_text_analyst.ipynb
# (Cell → Run All)
# Bez interfejsu (CI): komórki 0-39 przez nbclient, bez interaktywnej cell_qa_rag
python -c "import nbformat as f; from nbclient import NotebookClient as C; nb=f.read('accessible_text_analyst.ipynb',4); c=C(nb,timeout=None); c.create_kernel_manager(); c.start_new_kernel(); c.start_new_kernel_client(); [c.execute_cell(x,i) for i,x in enumerate(nb.cells[:40])]; f.write(nb,'accessible_text_analyst.ipynb'); c.km.shutdown_kernel(now=True)"
```

To jest sekwencyjny potok ze współdzielonym stanem globalnym. **Nie zmieniaj kolejności komórek i nie uruchamiaj ich poza kolejnością.** Notatnik zapisuje `export_results/<project>/sentences.csv`, `paragraphs.csv`, `theses.csv`, `keywords_tfidf.csv`, `paragraphs_with_topics.csv`, `topic_keywords.json`, `entities.csv`, `accessible_text.html`, `accessible_text.docx` i `theses.txt`.

### 2. Raporty HTML (zalecane)

```bash
python generate_report.py
# → export_results/<project>/analysis_report.html
```

`generate_report.py` czyta wyjścia komórek bezpośrednio z pliku `.ipynb`, więc raport HTML musi być generowany ze **świeżo wykonanego** notatnika. `requirements.txt` listuje `nbstripout` — jeśli został aktywowany w lokalnej konfiguracji git, wyjścia notatnika są usuwane przy commicie. Generuj raport _przed_ commitem albo wyłącz nbstripout dla swojego workflow.

**Bramka źródła.** Zanim cokolwiek zapisze, `generate_report.py` sprawdza, czy wyjścia notatnika należą do `source_file` z configu, i w przeciwnym razie odmawia (kod wyjścia 3, nic nie jest zapisywane). Trzy kontrole: ścieżka źródła i folder eksportu wydrukowane przez notatnik muszą zgadzać się z configiem, a zapisany przebieg musi dojść do końca komórki eksportu; `paragraphs.csv` i `sentences.csv` nie mogą być nowsze niż `.ipynb` (inaczej wyjścia ostatniego przebiegu nie zostały zapisane — typowe przy uruchamianiu notatnika w VS Code bez zapisu); a początki stron wydrukowane przez notatnik muszą występować w pliku źródłowym (porównanie jako ciąg samych liter, więc sklejone przeniesienia, usunięte numery stron i kolontytuły nie mają znaczenia). Gdy treści nie da się porównać — skany czytane przez OCR, obrazy, adresy URL, zniekształcona warstwa tekstu PDF — decydują dwie pierwsze kontrole, a konsola to mówi. Raport zapisuje też, czy omorfi brał udział w przebiegu (`<meta name="ata-omorfi">`); czyta to Księga Niedomówień.

Dla ustrukturyzowanego, pełnego widoku **diagnostycznego** budowanego wprost z eksportów CSV/JSON:

```bash
python generate_diagnostic.py
# → export_results/<project>/diagnostic_report.html
```

`generate_diagnostic.py` czyta wyłącznie wyeksportowane CSV/JSON, więc — w odróżnieniu od `generate_report.py` — nie potrzebuje świeżo wykonanego notatnika, a jedynie eksportów, które notatnik zapisał. Wynik to nawigowalny dokument (spis treści, nagłówki, listy) obejmujący tematy, tezy, encje wg typu i najważniejsze słowa kluczowe.

### 3. Markdown dla Gemini Notebook (opcjonalnie)

```bash
python generate_md.py
# → export_results/<project>/gemini_notebook_report.md
```

Konwertuje raport HTML na Markdown z rozpakowanymi spanami dostępnościowymi (Gemini Notebook — dawniej NotebookLM — nie konsumuje `<span lang="…">`). Uruchom tylko jeśli chcesz wczytać raport do Gemini Notebook.

### 4. Szamański post-procesor bez LLM (opcjonalnie)

```bash
python shamanic_pipeline.py
# → export_results/<project>/audio_scripts/oracle_script.txt
#                                          /raw_roots_chant.txt
#                                          /prophecies.txt
#                                          /lore_fragments/intercepted_log_T*_P*.txt
#                                          /emotional_undertow.txt   # tylko jeśli istnieje sentiment.csv
```

Generuje rytualne artefakty tekstowe wprost z eksportów CSV/JSON notatnika — bez wywołania LLM, bez sieci. Wszystkie stringi pochodzą z `shamanic_locale.py` i są w pełni zlokalizowane we wszystkich dziewięciu wspieranych językach. Gdy obecny jest opcjonalny `sentiment.csv`, generuje dodatkowo `emotional_undertow.txt` — per-akapitowy „przypływ nastroju" plus podsumowanie bilansu; bez niego ten jeden rytuał jest po prostu pomijany.

### 5. Szamański post-procesor LLM (opcjonalnie, wymaga klucza API LLM)

```bash
python shamanic_ai.py
# → export_results/<project>/audio_scripts/katla_entity_monologue.txt
#                                          /vieno_echoes_chant.txt
#                                          /lumi_final_report.txt
#                                          /sami_energetic_spark.txt
```

Wymaga klucza wybranego providera (`llm_provider`, domyślnie `openai`). Stwórz `golden_key.env` w katalogu głównym projektu z potrzebnym kluczem:

```
OPENAI_API_KEY=sk-...          # llm_provider: openai (default)
OPENROUTER_API_KEY=sk-or-...   # llm_provider: openrouter
LLM_COMPAT_API_KEY=...         # llm_provider: openai_compat (llm_base_url)
```

`golden_key.env` pasuje do `*.env` w `.gitignore`, więc nie zostanie zacommitowany. Cztery głosy odpalają się po kolei:

1. **Katla** przemienia listę encji (`entities.csv`) w monolog zamrożonych północnych duchów.
2. **Vieno** intonuje pieśń wokół listy słów kluczowych/tematów. Domyślnie wplata pięć surowych zdań z korpusu jako echa z innego wymiaru; gdy obecny jest opcjonalny `sentiment.csv`, zamiast tego czyta łuk emocjonalny tekstu (per-akapitowe nastroje, zredukowane (downsampled), by zmieścić się w limicie tokenów modelu na długich korpusach) i pozwala mu kształtować dynamikę pieśni.
3. **Lumi** czyta `prophecies.txt` (obowiązkowo) plus monolog Katli i pieśń Vieno (opcjonalny ornament) i produkuje końcowy meldunek. Zlokalizowane stringi fallbacku obsługują przypadek, gdy Katli lub Vieno brakuje.
4. **Sami** czyta meldunek Lumi i dostarcza energetyczną syntezę z iskrą nadziei lub wezwaniem do działania.

### 6. Szamański dyspozytor audio (opcjonalny, wymaga ElevenLabs)

```bash
python shamanic_voice.py
# → export_results/<project>/audio_scripts/katla_entity_monologue.mp3
#                                          /vieno_echoes_chant.mp3
#                                          /lumi_final_report.mp3
#                                          /sami_energetic_spark.mp3
```

Samodzielny skrypt jednorazowy, który czyta cztery artefakty narracyjne wytworzone przez `shamanic_ai.py` i syntetyzuje każdy do `.mp3` przez model ElevenLabs `eleven_multilingual_v2` (sam wykrywa język mowy, więc nie przekazujemy parametru języka). Loguje każdy sukces lub błąd do konsoli i kończy działanie — nie ma bota, serwera ani sesji interaktywnej. Potrzebuje dwóch rzeczy:

- `ELEVENLABS_API_KEY` w `golden_key.env` (ten sam plik, który zawiera klucze LLM).
- mapowania `voices` w `config.json` / `config.ini`, które przypisuje identyfikator głosu ElevenLabs każdemu z `katla`, `vieno`, `lumi`, `sami`. Głos z pustym ID lub bez artefaktu jest pomijany (najpierw uruchom `shamanic_ai.py`); awaria jednego głosu nie przerywa pozostałych.

> **Prywatność i koszt.** Tak jak `shamanic_ai.py` z OpenAI, ten skrypt wysyła treść artefaktów do usługi zewnętrznej (ElevenLabs) w celu syntezy, a ElevenLabs to **płatne** API. Treść opuszcza twój komputer — nie uruchamiaj go na materiałach, których nie możesz udostępnić na zewnątrz.

### 7. Księga Niedomówień (opcjonalnie, tylko fiński, z udziałem agenta)

```bash
python ksiega_niedomowien.py scan              # które foldery export_results/ się kwalifikują
python ksiega_niedomowien.py scan --blocks     # do tego bloki zrobione / otwarte / pozostałe (wolne; z --folder automatycznie)
python ksiega_niedomowien.py status            # postęp według folderów: wpisy, bloki oczywiste, otwarte pakiety
python ksiega_niedomowien.py tidy              # wpisy zastąpione nowszym wpisem tego samego bloku (podgląd; --apply porządkuje)
python ksiega_niedomowien.py prepare --folder <name> --limit 3
#   → export_results/_kirja_tyotila/<id>/packet.json
python ksiega_niedomowien.py draft <id>        # opcjonalnie: szkic przez API + seal, do 2 powtórek
python ksiega_niedomowien.py seal <id>         # waliduje draft.json, zapisuje blind.json
python ksiega_niedomowien.py fill <id>         # opcjonalnie: ślepe zgadywanie przez API, potem judge
python ksiega_niedomowien.py judge <id>        # → export_results/Sanomattomien_kirja.md
# <id> = id pakietu wypisane przez prepare, początek nazwy folderu albo ścieżka do folderu pakietu
# partie: prepare|draft|seal|fill|judge --all <folder> albo --all-folders (draft/fill pytają o koszt; bez konsoli -y)
# draft|seal|fill|judge --limit N: N losowych pakietów gotowych do danego kroku, ze wszystkich folderów (z --all <folder>: z tego folderu)
```

Gra zbudowana na `raw_roots_chant.txt`. Dla każdego bloku 3–6 kolejnych korzeni LLM pisze mglisty fiński wpis dziennika z lukami, których odpowiedzi są dosłownymi fragmentami tekstu źródłowego — muszą występować w **obu** plikach `accessible_text.html` i `accessible_text.docx`, czyli w obu wersjach źródła prawdy. Potem osobny, ślepy model próbuje wypełnić luki wyłącznie na podstawie wpisu; każda odgadnięta luka uchodzi za oczywistą i jej fragment jest usuwany. To, co zostaje — KATLA (system ostrzegania) czytająca korzenie i VIENO (szamańska narratorka) z niedopowiedzianymi lukami — jest dopisywane do `export_results/Sanomattomien_kirja.md`. Klucz odpowiedzi trafia do `Sanomattomien_kirja.avain.json`, a stan do `Sanomattomien_kirja.tila.json`; ponowne uruchomienie nigdy nie dubluje wpisów.

Skrypt to połowa deterministyczna (filtry, bloki, źródło prawdy, walidacja, ocena, Księga). Połowę twórczą — napisanie `draft.json` — wykonuje agent według `skills/ksiega-niedomowien/SKILL.md` albo model przez API w trybie `draft`.

**Filtry wejścia.** Kwalifikują się tylko podfoldery `export_results/` z fińską nazwą, `<html lang="fi">`, fińskim chantem i bez przecieku gramatyki; wszystko inne jest odrzucane z podaniem powodu. Linia `roots.header` jest usuwana, jeśli występuje. Test *przecieku gramatyki* wyłapuje korpusy przetworzone przed włączeniem omorfi (v1.5.0): na pełnym `keywords_tfidf.csv` liczy formy odmienione, które przetrwały lematyzację, oraz śmieciowe lematy spaCy, i odrzuca folder powyżej 1,0 na 100 terminów. Wymaga omorfi (krok 5 instalacji). Gdy folder ma aktualny `analysis_report.html`, odmowa za przeciek gramatyki mówi, co wie raport: omorfi brał udział w przebiegu (wtedy poprawki może wymagać sam silnik — korekta fińskich lematów w notatniku; zgłoś przykłady), omorfi zabrakło (zainstaluj go i puść notatnik ponownie) albo przebieg nie miał żadnego kroku omorfi. Bez aktualnego raportu mówi, że tego nie wiadomo.

**Dlaczego tylko fiński.** Gra żyje z tego, czego lematyzacja nie dopowiada, więc ma sens tylko tam, gdzie sprowadzenie słowa do lematu odbiera mu realną treść. Fiński jest aglutynacyjny: to, co polski czy rosyjski wyrażają częściowo osobnymi przyimkami, a angielski głównie szykiem i słowami funkcyjnymi, fiński zamyka w samym słowie — piętnaście przypadków (`talossa` „w domu”, `talosta` „z domu”, `taloon` „do domu”, `talolle` „ku domowi”, `talotta` „bez domu”), sufiksy dzierżawcze (`taloni` „mój dom”, `talonsa` „jego/jej/ich dom”), klityki (`-ko` pytanie, `-kin` „też”, `-han` emfaza) i formy czasownika niosące naraz osobę, czas, tryb i stronę bierną (`tehtäisiinkö` „czy zostałoby to zrobione?”). Chant sprowadza to wszystko do `TALO` i `TEHDÄ`: znika kto, gdzie, skąd, dokąd, czyje i czy — dokładnie te luki, które słuchacz musi wypełnić. W polskim i rosyjskim lemat traci końcówkę fleksyjną, ale spora część relacji siedzi w osobnym słowie (przyimku), więc lemat nigdy nie niósł jej sam; angielski traci niewiele poza liczbą i czasem. Islandzki (cztery przypadki, w dużej mierze rządzone przez przyimki) i włoski (przyimki i rodzajniki, słaba fleksja imienna) są bliżsi odpowiednio wzorcowi polsko-rosyjskiemu i angielskiemu. Technicznie narzędzie potrzebuje też słownikowego analizatora, żeby wykazać, że chant jest pozbawiony gramatyki, i dopasować korzenie z powrotem do odmienionego tekstu; w tym pipeline'ie ma go tylko fiński (omorfi), a progi skalibrowano na prawdziwych fińskich korpusach.

**Autor szkiców przez API (`draft`).** Obniża próg wejścia: agent nie jest potrzebny. Skrypt wysyła pakiet (chant, korzenie i zdania źródła z `truth.sentences`) do skonfigurowanego providera, zapisuje `draft.json` i go pieczętuje; gdy `seal` odrzuci szkic, model dostaje go z powrotem razem z konkretnymi zarzutami walidatora, maksymalnie 2 powtórki (3 próby). Kody wyjścia jak w `seal` (0 zapieczętowany, 4 nadal odrzucony — popraw ostatni `draft.json` ręcznie albo skillem). Istniejący `draft.json` nigdy nie jest nadpisywany bez `--force`. Skill pozostaje mocniejszym trybem: nielimitowane powtórki, a agent czyta zarzuty na bieżąco. Jednej reguły nie da się sprawdzić deterministycznie w żadnym trybie: *nie przypisuj realnym osobom faktów ani zarzutów, których nie ma w zdaniach źródła*. Mówią o niej i prompt autora szkiców, i skill, ale nic jej nie weryfikuje — przeczytaj wpisy o realnych osobach, zanim je udostępnisz.

**Ślepy wypełniacz (`fill`).** Wysyła wyłącznie `blind.json` — nigdy odpowiedzi ani źródło — do skonfigurowanego providera, zapisuje `guesses.json` i od razu uruchamia `judge`. Provider: `kirja_llm_provider` (pusty = `llm_provider`); model: `kirja_filler_model`; `--provider` / `--model` nadpisują oba. Samodzielne `judge` służy do zgadywań ślepego subagenta. Zarówno `draft`, jak i `fill` najpierw żądają schematu JSON (structured outputs); gdy endpoint go odrzuci, schodzą do zwykłego trybu JSON, a potem do samego promptu. `fill` ponawia dwa razy, gdy odpowiedź jest bezużyteczna albo brakuje w niej luki. Każda bezużyteczna odpowiedź trafia do folderu pakietu (`draft_reply_N.txt` / `fill_reply_N.txt`, z `finish_reason` i ewentualną odmową), a konsola mówi, gdzie.

**Partie (`--all`, `--all-folders`).** Opcjonalne. `prepare`, `draft`, `seal`, `fill` i `judge` z `--all <folder>` biorą każdy blok jednego folderu gotowy do danego kroku; `--all-folders` bierze naraz każdy kwalifikujący się folder i nie ma krótszej formy (skrypt odrzuca skrócone flagi, więc `--all-f` to błąd, a nie `--all-folders`). Przed `draft` albo `fill` partia wypisuje liczbę pakietów, najgorszą możliwą liczbę wywołań modelu i dostawcę, po czym pyta y/N; bez konsoli wymaga `-y`. `fill` i `judge` tasują pakiety i wypisują kolejność, więc numery wpisów nie idą za blokami źródła. Odrzucony szkic albo odmowa odpowiedzi trafia do raportu na końcu, a partia leci dalej; nieudane wywołanie (klucz, limit zapytań, środki, sieć) ją zatrzymuje, a reszta zostaje otwarta. `fill` zostawia pakiety, które mają już `guesses.json`, dla `judge` (drugi fill byłby płatny ponownie), `--all-folders` pomija i wymienia foldery, które nie przechodzą już filtrów, a `--limit` nie łączy się z partią `prepare`. `--force` nie łączy się z partią: odrzucone szkice poprawia się pojedynczo. Agent prowadzony skillem nigdy nie uruchamia `draft` ani `fill` jako partii — szkice pisze sam, a zgaduje świeży subagent — ale `judge --all` jest w porządku. Od 2.2.2 skrypt wszędzie odrzuca skrócone flagi (`--lim` nie znaczy już `--limit`). Od 2.2.3 `draft`, `seal`, `fill` i `judge` przyjmują `--limit N`: partia losuje N pakietów gotowych do danego kroku, ze wszystkich folderów, gdy nie podano nazwy (`fill --limit 5`), albo z jednego folderu przez `--all <folder> --limit 5`. Wybór jest losowy dla każdego kroku, a `draft` i `seal` zachowują potem kolejność bloków; identyfikatora pakietu nie łączy się z `--limit`.

**Podpięcie skilla.**

- *Claude Code:* skopiuj `skills/ksiega-niedomowien/` do `~/.claude/skills/` (osobiście) albo do `.claude/skills/` w swojej kopii repo. To repo ma `.claude/` w `.gitignore`, dlatego skill jest dostarczany w `skills/`.
- *Aplikacje Claude:* spakuj folder `ksiega-niedomowien/` do ZIP-a (sam folder musi być korzeniem archiwum) i dodaj go w **Customize → Skills**; wykonywanie kodu musi być włączone, a sesja potrzebuje dostępu do Twojej kopii repo, bo automaty omorfi i `export_results/` są na Twoim dysku. Używaj zakładki **Code** z sesją **lokalną**: w zwykłym trybie czatu albo w sesji chmurowej pliki czytane przez agenta — łącznie z fragmentami źródła — są kopiowane do środowiska w chmurze.
- *Inni agenci:* `SKILL.md` to zwykła procedura w Markdownie z nagłówkiem YAML; może ją wykonać każdy agent, który potrafi uruchamiać lokalne polecenia w repo. Jeśli nie umie uruchomić niezależnego subagenta, do ślepego kroku użyj `fill`.
- Asystent czysto czatowy bez lokalnego wykonywania poleceń (np. custom GPT) tego nie uruchomi: omorfi i jego ~130 MB automatów muszą działać obok Twoich danych.

> **Prywatność i koszt.** Trzy poziomy, od najmniejszej do największej ilości danych: `fill` wysyła wyłącznie mglisty tekst wpisu (nie źródło); `draft` wysyła dosłowne zdania źródła (`truth.sentences`) i przed wywołaniem wypisuje, ile ich jest; agent prowadzony przez skill czyta fragmenty źródła i wysyła je do własnego dostawcy modelu — a w sesji chmurowej pracuje na kopii plików w chmurze. Wszystkie wywołania API są płatne. Używaj ich tylko na materiale, który możesz udostępnić tym dostawcom.

### 8. Helsinki Reacts (opcjonalnie, wymaga klucza API LLM)

```bash
python helsinki_reacts.py <project> [<project> …]
# → export_results/_streams/<project>.md
python helsinki_reacts.py notes.txt             # działa też dowolny plik tekstowy
python helsinki_reacts.py <project> --dry-run   # pokaż, co zostałoby wysłane, nic nie wysyłaj
python helsinki_reacts.py <project> --lang en   # język streama dla tego przebiegu
python helsinki_reacts.py <project> --kirja     # dołącz wpis folderu z Księgi Niedomówień
```

Satyryczny scenariusz streamu: Valtteri, streamer z Helsinek, reaguje razem ze swoim czatem na nagranie, a Lumi, chłodny syntezator mowy, czyta donejty. Wejściem jest goła nazwa folderu z `export_results/` (tekst jego `accessible_text.html` bez znaczników i nagłówków) albo dowolny plik tekstowy; scenariusz trafia do `export_results/_streams/<nazwa>.md`, a kolejny przebieg tej samej nazwy dostaje `_2`, `_3`.

**Prompt należy do Ciebie.** Prompt systemowy nie siedzi w kodzie: domyślny `helsinki_reacts.example.md` jest celowo skromny. Skopiuj go do `helsinki_reacts.md` (jest w `.gitignore` i używany automatycznie, gdy istnieje) i zmieniaj, co chcesz, albo wskaż dowolny plik przez `--prompt`. Jedna reguła więcej lub mniej mocno zmienia stream, więc porównaj kilka przebiegów, zanim zostaniesz przy wersji. Skrypt sam dokleja tylko to, co musi działać niezależnie od promptu: nagranie, język wyjścia i — z `--kirja` — blok Księgi Niedomówień.

**Język.** `--lang`, potem `reacts_lang` z configu, potem `ui_lang`. Fiński daje sam stream, zwykłą fińszczyzną; każdy inny język daje jego przekład, w którym krótkie fińskie wtrącenia zostają bez tłumaczenia.

**Księga Niedomówień (`--kirja`).** Dla folderu z wpisem w `Sanomattomien_kirja.md` czat dostaje mglisty tekst wpisu i chybione odpowiedzi ślepego wypełniacza jako teorie do kłótni. Klucz odpowiedzi nigdy nie trafia do modelu, a stała reguła nie pozwala Valtteriemu zestawiać luki z nagraniem, bo luki kryją słowa z tego samego nagrania. Bez wpisu stream powstaje bez Księgi.

Provider i model: `reacts_llm_provider` / `reacts_model` (puste = `llm_provider` / `llm_model`), nadpisywane przez `--provider` / `--model`. Effort myślenia: `medium` tam, gdzie myślenie wraca czytelne (Claude przez OpenRouter), gdzie indziej `low` (przez `openai_compat` pole nigdy nie jest wysyłane); nadpisuje go `reacts_effort` w configu, a `--effort low|medium|high` ma pierwszeństwo przed oboma. Każde wejście jest czytane przed pierwszym wywołaniem, więc pusty plik albo plik spoza UTF-8 zatrzymuje przebieg bez kosztu. Odpowiedź krótsza niż `--min-chars` (1500) jest odrzucana jako odmowa i zachowywana w `_streams/<nazwa>.rejected.md`. Czytelne myślenie (Claude przez OpenRoutera) trafia obok streamu do `_streams/<nazwa>.thinking.txt`, z providerem, modelem, faktycznie wysłanym effortem i liczbą tokenów rozumowania w nagłówku; odrzucona odpowiedź dostaje `<nazwa>.rejected.thinking.txt`.

> **Prywatność i koszt.** Cały tekst każdego nagrania trafia do skonfigurowanego providera, a to płatne API; skrypt mówi o tym przed pierwszym wywołaniem. Wynik to satyra o materiale napisana przez AI: przeczytaj ją przed udostępnieniem, zwłaszcza gdy wymienia prawdziwe osoby — nic nie sprawdza, co model im przypisuje.

## Wyjście

Każdy analizowany korpus dostaje własny podkatalog w `export_results/`, nazwany po pliku źródłowym (z usuniętą ścieżką i rozszerzeniem) albo po `domain_slug` dla URL-i. Wbudowany przykładowy korpus używa `export_results/_default/`.

Każdy podkatalog zawiera:

| Plik                            | Produkowany przez | Opis                                              |
|---------------------------------|-------------------|---------------------------------------------------|
| `sentences.csv`                 | notatnik          | każde zdanie z jego indeksem i językiem (`lang`)  |
| `paragraphs.csv`                | notatnik          | akapity (po 3–6 zdań)                             |
| `theses.csv`, `theses.txt`      | notatnik          | jedna teza na akapit (zdanie o najwyższym TF-IDF); nazwa pliku `.txt` zależy od języka korpusu (np. `tezy.txt` dla polskiego, `тезисы.txt` dla rosyjskiego) |
| `keywords_tfidf.csv`            | notatnik          | słowa kluczowe (uni/bi/trigramy) z wagami TF-IDF  |
| `paragraphs_with_topics.csv`    | notatnik          | akapity z przypisanym tematem KMeans              |
| `topic_keywords.json`           | notatnik          | słowa kluczowe per temat                          |
| `entities.csv`                  | notatnik          | wszystkie nazwane encje i ich etykiety            |
| `language_spans.csv`            | notatnik          | obce odcinki językowe: dokument, przesunięcia znaków, język, `block` albo `inline`, tekst |
| `sentiment.csv`                 | notatnik *(opcjonalnie)* | per-akapitowy sentyment (`para_id`, `label`, `score`, `lang`) — tylko gdy `enable_sentiment` jest `true`; pożywka dla warstwy szamańskiej, nigdy nie pokazywana użytkownikowi |
| `accessible_text.html`          | notatnik          | `lang` na każdym akapicie plus `<span lang>` na każdym obcym zdaniu i wtrąceniu (cytat, nazwisko) — czytniki ekranu automatycznie przełączają głos per fragment |
| `accessible_text.docx`          | notatnik          | ta sama treść z `<w:lang>` ustawionym per `Run` (`pl-PL`, `ru-RU`, `en-US`, `it-IT`, `fi-FI`, `is-IS`, `de-DE`, `es-ES`, `fr-FR`) — Word i SAPI używają tego offline, bez detektora online |
| `analysis_report.html`           | `generate_report.py` | globalny dostępny raport HTML                  |
| `diagnostic_report.html`         | `generate_diagnostic.py` | ustrukturyzowany raport diagnostyczny (tematy, tezy, encje wg typu, słowa kluczowe) z eksportów CSV/JSON |
| `gemini_notebook_report.md` | `generate_md.py`     | Markdown gotowy dla Gemini Notebook (dawniej NotebookLM) |
| `audio_scripts/*.txt`           | `shamanic_pipeline.py`, `shamanic_ai.py` | rytualne / narracyjne artefakty tekstowe |
| `audio_scripts/*.mp3`           | `shamanic_voice.py` *(opcjonalnie)* | cztery głosy narracyjne zsyntetyzowane do audio przez ElevenLabs |

## Dostępność

To jest centralna wartość projektu. Wszystko poniżej jest celowe i musi być zachowane przy modyfikacjach potoku:

- **Bez kolorów ANSI, emoji i pseudografiki w stdout.** Czytnik ekranu czyta dosłownie każdy znak — `[OK]` zamiast „🟢”, `---` zamiast „───━━━”.
- **Wyciszone paski postępu** (`tqdm`, `transformers`, `torch`) — `cell_model._silence_hf_progress()` wycisza paski ładowania Hugging Face/torch i ostrzeżenia przed pobraniem IceBERT i icelandic-ner-bert dla islandzkiego; `cell_corpus._silence_ocr_progress()` robi to samo dla silników OCR.
- **Tagi `lang` per akapit, per zdanie i per odcinek w eksporcie.** `accessible_text.html` i `accessible_text.docx` mają kod ISO 639-1 na każdym akapicie, na każdym obcym zdaniu i na każdym obcym wtrąceniu (cytat albo nazwisko wewnątrz zdania). NVDA, JAWS, Narrator, VoiceOver, Word i SAPI respektują te tagi i przełączają głos automatycznie — nawet offline.
- **Twardo wpisane oznaczanie angielskiego w raporcie HTML.** `generate_report.py` zawsze owija technicznie angielskie fragmenty — tagi POS (`NOUN`, `VERB`, `ADJ`), etykiety NER (`PER`, `ORG`, `[orgName]`), identyfikatory modeli spaCy / Hugging Face, ścieżki ASCII, bloki kodu — w `<span lang="en">`, więc nie są już wymawiane domyślnym rosyjskim głosem dokumentu.
- **Per-fragmentowe oznaczanie obcego korpusu w HTML.** Gdy korpus nie jest rosyjski, ustrukturyzowane wyjścia (cytaty zdań, listy słów kluczowych, słowa tematów, wiersze rankingu RAG, tabele lematyzacji) są owinięte w `<span lang="target_lang">`.
- **Liniowa struktura HTML** (`<main>`, poprawna hierarchia nagłówków).

### Odczytywanie wyników jako użytkownik nierosyjskojęzyczny

Narracja notatnika i wyjście `print()` większości komórek są w języku rosyjskim. Dwie cechy interfejsu Jupytera czynią to wrogim dla użytkowników nierosyjskojęzycznych korzystających z czytników ekranu — pipeline dostarcza dla każdej z nich konkretne obejście:

- **Jupyter w przeglądarce ma na sztywno wpisane `lang="en"` na dokumencie**, a podpowiedź „Przetłumaczyć tę stronę?" i tak nigdy nie pojawia się dla stron na `localhost`. Notatnik z rosyjską narracją jest więc czytany angielskim głosem TTS — totalny chaos. Pragmatyczne rozwiązanie to **rozszerzenie Jupyter w VS Code**: jego widok listy komórek wypowiada tylko etykiety `code cell` / `markdown cell` bez tagów ISO, można Enter-em przechodzić przez komórki kodu i ↓ pomijać komórki markdown bez słuchania ich treści, a problem twardego angielskiego ogranicza się do widoku outputów (`Ctrl+Shift+↓`), którego można po prostu nie otwierać.
- **`generate_report.py` jest praktycznie obowiązkowy dla użytkowników nierosyjskojęzycznych.** Generuje `analysis_report.html` z `<html lang="ru">` i pełnym zestawem tagów `<span lang="…">` per fragment. Otwarty w normalnej przeglądarce (nie wewnątrz Jupytera) wyzwala podpowiedź „Przetłumaczyć tę stronę?" dla rosyjskiej narracji, jednocześnie zachowując przełączanie głosu TTS na fragmentach korpusu i na terminach technicznych po angielsku (POS, NER, nazwy modeli).
- **Interaktywne Q&A zapisuje `qa_results.html` i otwiera plik za Ciebie.** `cell_qa_rag` nadal wypisuje pytanie i top-3 trafienia do stdout — ale dodatkowo zapisuje tę samą treść do `export_results/<project>/qa_results.html` i wywołuje `webbrowser.open()`, więc strona ląduje w systemowej przeglądarce, gdzie tłumaczenie i per-fragmentowe przełączanie głosu TTS działają. Widok outputów w Jupyterze, gdzie twarde `lang="en"` czyni rosyjskie obwoluty nieczytelne dla czytnika ekranu, nie jest więc już jedyną drogą do wyniku. Każde nowe pytanie nadpisuje plik.

## Znane ograniczenia

- **Pochodzenie zapożyczeń nie jest tagowane.** Tagowanie językowe (atrybuty `lang`, zob. *Język każdego słowa*) obejmuje słowa, które zna słownik innego wymienionego języka, oraz fragmenty zapisane obcym pismem: greckie litery, łacinkę w tekście cyrylicą. Jawny znacznik pochodzenia (`греч.`, `łac.`, `z niemieckiego`, `имеет греческое происхождение`) nie zostaje powiązany z zapożyczonym słowem, a słowo przepisane pismem tekstu (`фразис` w tekście rosyjskim) zachowuje język korpusu. Takie znaczniki nie mają stałej postaci (skrót, przymiotnik, całe wyrażenie), a oznaczenie cyrylickiego `фразис` jako greki przełączyłoby czytnik ekranu na grecki głos, co brzmi gorzej niż domyślny rosyjski.
- **Fiński: pierwsze słowo zdania.** Na początku zdania każde słowo ma wielką literę i tagger spaCy bierze czasem tryb rozkazujący albo wykrzyknik za nazwę własną: `Anna kuulua.` („niech będzie słychać”) staje się imieniem *Anna*, `Oota, miten…` („czekaj, jak…”) imieniem *Oota*. Korekta omorfi nigdy nie nadpisuje słowa oznaczonego jako nazwa, bo inaczej prawdziwe imiona zmieniałyby się w pospolite słowa (*Tuskia* → *tuska*, „udręka”). Takie słowo zachowuje zapisaną formę jako lemat i może trafić do list lematów, słów kluczowych i śpiewu korzeni (`anna`, `oota`). Gdy tagger uzna słowo za wykrzyknik, omorfi podstawia czasownik (*Oota* → `oottaa`, od v1.11.1). Kontrola przecieku gramatyki w Księdze Niedomówień nie liczy słowa kluczowego, którego źródło używa także jako imienia w środku zdania (*Anna Maria …*).
- **Nazwiska zapisane bez znaków diakrytycznych.** Obce nazwisko jest oznaczane tylko wtedy, gdy sam zapis daje dowód: litery, których nie ma w alfabecie bazy (`Kaczyński`), forma znana wyłącznie słownikowi innego wymienionego języka albo inne pismo (`Качиньский` dostaje rosyjski). Wiele redakcji usuwa znaki diakrytyczne z obcych nazwisk. W nagłówkach z kanałów RSS zebranych 15 listopada 2026 (Google News dla każdego kraju i własne kanały portali) fińskie redakcje napisały *Swiatek* w 8 z 8 nagłówków i *Kaczynski* w 2 z 3, choć *Wałęsa* zachował litery w 6 z 7; w nagłówkach francuskich, włoskich, hiszpańskich i szwedzkich forma bez znaków przeważała przy co najmniej dwóch z tych trzech nazwisk, niemieckie i angielskie redakcje przeważnie zachowywały litery, a rosyjskie transkrybują na cyrylicę. Nazwisko bez znaków, łącznie z formami odmienionymi (*Kaczynskin*), składa się wyłącznie z liter alfabetu bazy i w tej postaci nie ma go w żadnym słowniku, więc zostaje w języku bazy i czyta je głos bazy, niezależnie od listy w `corpus_languages`. Sam tekst tego nie rozstrzyga, a ATA nie odgaduje usuniętych liter: porównywanie każdego nieznanego słowa z liter bazy ze słownikami obcymi pozbawionymi znaków diakrytycznych przełączałoby głos także na zwykłych słowach. Nazwisko z języka, dla którego nie ma tu paczki (*Erdoğan*), również zostaje w języku bazy.

## Układ repozytorium

```
accessible_text_analyst/
├── accessible_text_analyst.ipynb   # główny potok (42 komórki)
├── generate_report.py              # generator raportu HTML (widok czytelnika)
├── generate_diagnostic.py          # diagnostyczny raport HTML z eksportów CSV/JSON
├── generate_md.py                  # konwerter na Markdown dla Gemini Notebook
├── shamanic_pipeline.py            # opcjonalnie: rytualny post-procesor bez LLM
├── shamanic_ai.py                  # opcjonalnie: rytualni narratorzy LLM
├── llm_klient.py                   # wybór providera LLM i klucza (wspólny)
├── shamanic_voice.py               # opcjonalnie: dyspozytor audio ElevenLabs (jednorazowy)
├── shamanic_locale.py              # pakiet lokalizacyjny dla warstwy szamańskiej
├── ksiega_niedomowien.py           # opcjonalnie: Księga Niedomówień (tylko fiński)
├── helsinki_reacts.py              # opcjonalnie: scenariusze streamów Helsinki Reacts (LLM)
├── helsinki_reacts.example.md      # domyślny prompt Helsinki Reacts (wersjonowany)
├── helsinki_reacts.md              # Twoja kopia tego promptu (gitignorowana)
├── skills/ksiega-niedomowien/SKILL.md  # skill agenta dla ksiega_niedomowien.py
├── config.example.json             # szablon konfiguracji, rozszerzenie JSON (wersjonowane)
├── config.example.ini              # szablon konfiguracji, rozszerzenie INI (wersjonowane)
├── config.json / config.ini        # twoja lokalna konfiguracja (gitignored)
├── golden_key.env                  # klucze LLM i ElevenLabs (gitignored)
├── requirements.txt                # zależności pip
├── CLAUDE.md                       # przewodnik dla Claude Code
├── README.md                       # kanoniczne README (po angielsku)
├── README_pl.md, README_ru.md, …   # tłumaczenia (link zwrotny na górze)
├── VERSION                         # przygotowywany cykl wydania (`X.Y.Z-WIP` do wydania)
├── release_notes.md                # release notes w odwrotnej kolejności chronologicznej
└── export_results/                 # wyniki analizy (gitignored)
    ├── Sanomattomien_kirja.md      # Księga Niedomówień, dopisywana przyrostowo
    ├── _streams/                   # scenariusze Helsinki Reacts
    └── <project_name>/
        ├── sentences.csv
        ├── paragraphs.csv
        ├── theses.csv
        ├── theses.txt              # nazwa zależna od języka korpusu
        ├── accessible_text.html
        ├── accessible_text.docx
        ├── analysis_report.html
        ├── diagnostic_report.html
        ├── gemini_notebook_report.md
        └── audio_scripts/…
```

## Licencja

Wydane na [licencji MIT](LICENSE). Potok jest dystrybuowany wyłącznie jako kod źródłowy — bez binarek — a notatnik ze swojej natury jest edytowalny komórka po komórce w przeglądarce albo w rozszerzeniu Jupyter dla VS Code. Licencja MIT po prostu czyni wprost to, co i tak wynika z formatu.
