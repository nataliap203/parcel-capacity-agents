# MPZP Multi-Agent Screening

Projekt porównuje dwie strategie ekstrakcji ustaleń planistycznych z warszawskich uchwał MPZP. Wynik ekstrakcji zawiera wartości, cytaty i numery paragrafów.

**Autorzy:** Mikołaj Fiedorczuk, Natalia Pieczko

## Do wtorku 15.12

- [x] **Wczytanie datasetu.** Dla każdego przypadku pobrać symbol terenu i ścieżkę do tekstu uchwały z `meta.json`.
- [ ] **Strategia B.** Jeden agent wyciąga ustalenia z tekstu uchwały dla wskazanego terenu i zwraca JSON.
- [ ] **Strategia S.** Agenci działają kolejno. Ekstraktor wyciąga ustalenia, krytyk sprawdza cytaty, a krok raportu zapisuje wynik w tym samym formacie JSON co B.
- [ ] **Benchmark na JSON-ach.** Uruchomić B i S na tych samych przypadkach, porównać wyniki z `labels.json` i zapisać osobne podsumowanie dla obu strategii.

## Architektura agentów

Role strategii S na podstawie [dokumentacji wstępnej (§ 3.2–3.6)](docs/System%20wieloagentowy%20do%20rozwi%C4%85zywania%20zada%C5%84%20-%20dokumentacja%20wst%C4%99pna.pdf). Gotowy dataset dostarcza symbol terenu i tekst uchwały. Agenci zapisują wyniki we wspólnym stanie grafu.

### Agent Ekstrakcji

```mermaid
flowchart TB
    META["Symbol terenu z meta.json"] --> BM25["Wybierz paragrafy przez BM25"]
    TEXT["Tekst uchwały z datasetu"] --> PARSE["Podziel tekst na numerowane paragrafy"] --> BM25
    BM25 --> EXTRACT["Odczytaj ustalenia ogólne i szczegółowe"]
    EXTRACT --> CONSTRAINTS["Constraint: parametr, status, zakres, wartość, cytat i paragraf (jednostka wynika z parametru)"]
```

### Krytyk

```mermaid
flowchart TB
    IN["Ograniczenia i tekst uchwał"] --> VERIFY["Sprawdź w kodzie obecność cytatu i podanej wartości"]
    VERIFY --> CHECK["Oceń wyjątki, odesłania, ustalenia ogólne, konflikty i jednostki"]
    CHECK --> OUT["Ograniczenia ze statusami i uwagi Feedback"]
```

### Agent Raportu

```mermaid
flowchart TB
    IN["Ograniczenia po weryfikacji"] --> CALC["Kalkulator PUM: trzy scenariusze lub wskazanie braków"]
    IN --> MERGE["Złóż kartę działki z parametrami i cytatami"]
    CALC --> MERGE
    MERGE --> OUT["Report: JSON i Markdown z wynikiem, brakami i zastrzeżeniami"]
```

## Konfiguracja i prompty

Ustawienia są w [config.yaml](config.yaml) i walidowane w [config.py](src/projekt_nlp/config.py). Prompty leżą w `prompts/<prompt_version>/`: `ekstrakcja.md`, `krytyk.md`, `baseline.md` i `zasady_parametrow.md`. Ostatni plik z zasadami odczytu 5 parametrów trafia do promptów B i S, więc różnica wyników nie wynika z innej instrukcji, tylko z orkiestracji. Zmiana treści promptu oznacza nowy katalog (`v2/`) i nową wartość `prompt_version`. Dzięki temu każdy wynik w `runs/` (pole `prompt_version` w `RunTrace`) da się powiązać z promptem.

**Ograniczenie powtarzalności.** Chcieliśmy `temperature: 0`, ale `claude-sonnet-5-5` nie przyjmuje innej wartości niż domyślna (`langchain-anthropic` zgłasza `ValueError`). Dlatego `model.temperature` to `null`, a wyniki mogą różnić się między powtórzeniami tego samego przypadku. Benchmark powtarza przypadki (`RunTrace.repetition`), żeby to zmierzyć.

## Dataset

[Dataset](dataset/README.md) zawiera 20 terenów z 10 planów i podział na 6 przypadków dev oraz 14 test. `labels.json` trafia wyłącznie do benchmarku. Etykiety pochodzą z danych miasta i preanotacji modelu, a ręczna weryfikacja pozostaje w toku.

## Szybki start

Obecnie działa demonstracja `example`. B, S i benchmark są na liście zadań powyżej.

```bash
uv sync
cp .env.example .env  # przy pierwszej konfiguracji
uv run example
uv run example --break-quote
```

Przed uruchomieniem ustaw `ANTHROPIC_API_KEY` w `.env`. `--break-quote` celowo psuje cytat, żeby pokazać ponowienie ekstrakcji po uwadze krytyka.
