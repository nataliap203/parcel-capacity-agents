# Dataset: 20 terenów mieszkaniowych z Warszawy

## O co chodzi

Projekt sprawdza, czy model językowy potrafi przeczytać plan miejscowy i wypisać z niego, co wolno zbudować na danej działce. Ten folder zawiera przykłady testowe: teksty planów i wartości referencyjne, z którymi można porównać wynik programu.

## Pojęcia

- **Plan miejscowy (MPZP)** to dokument gminy, który mówi, co i jak wolno budować na danym obszarze. Gmina uchwala go jako **uchwałę**, czyli dokument prawny z numerem, np. `XXVI/504/2011`.
- **Teren** to wydzielony kawałek obszaru planu, np. jeden kwartał. Każdy teren ma w planie swój **symbol**, np. `MW 5`, i osobny paragraf z zasadami zabudowy.
- **MW** oznacza teren pod bloki (zabudowa mieszkaniowa wielorodzinna). **MU** oznacza teren mieszany, czyli mieszkania razem z usługami. W tym zbiorze są tylko takie tereny.
- **Działka** to jednostka z rejestru gruntów, ta sama, którą się kupuje i sprzedaje. Jedna działka może leżeć na kilku terenach naraz.
- **Parametry** to liczby z planu, które ograniczają zabudowę:
  - **intensywność zabudowy**: ile metrów kwadratowych podłóg wszystkich kondygnacji wolno zbudować na każdy metr kwadratowy działki. Na przykład 2,0 przy działce 1000 m² daje najwyżej 2000 m² podłóg.
  - **maksymalna wysokość** budynku w metrach,
  - **minimalna powierzchnia biologicznie czynna (PBC)**: jaki procent działki musi zostać zielony, np. trawnik albo ogród,
  - **maksymalna liczba kondygnacji**, czyli pięter,
  - **przeznaczenie**: słowny opis, do czego służy teren, np. „zabudowa mieszkaniowa wielorodzinna”.

## Co jest w zbiorze

20 terenów z 10 planów, po 2 tereny z każdego planu.

```
dataset/
  README.md                                  ten plik
  index.csv                                  wszystkie 20 terenów w jednej tabeli
  uchwaly/<uchwala_id>.txt                   pełne teksty 10 uchwał
  tereny/<uchwala_id>__<teren_id>/           osobny folder dla każdego z 20 terenów
    meta.json                                numery, nazwy i daty: który to teren, z którego planu
    labels.json                              wartości referencyjne parametrów
    fragment.txt                             część uchwały dotycząca tylko tego terenu
```

Do ekstrakcji wybierz wiersz z `index.csv` i otwórz folder `tereny/<uchwala_id>__<teren_id>/`. Użyj `symbol` z `meta.json` i tekstu pod ścieżką `text_file` (liczoną od głównego katalogu repo). `fragment.txt` pomaga znaleźć ustalenia szczegółowe, a pełna uchwała zawiera też ustalenia ogólne i odesłania.

Do promptu podawaj symbol i tekst źródłowy. `labels.json` i kolumny z wartościami w `index.csv` zostaw do porównania po ekstrakcji. Podział obejmuje 6 terenów `dev` do strojenia i 14 terenów `test` do oceny.

## Skąd pochodzą dane

Dataset powstał z eksportu bazy `mpzp_warszawa.sqlite` z GeoScan. Baza i skrypty użyte do przygotowania zbioru są w archiwum poza repozytorium. Do bazy trafiły dane z czterech miejsc:

- **Urząd miasta Warszawy** publikuje listę terenów z planów razem z wpisanymi ręcznie parametrami (intensywność, wysokość, PBC, kondygnacje). W tym README nazywamy je „wartościami miasta”.
- **Rejestr gruntów (EGiB)** to państwowa ewidencja wszystkich działek z ich granicami. Dzięki niemu wiadomo, która działka leży na którym terenie.
- **Dziennik Urzędowy Województwa Mazowieckiego** to oficjalna strona, na której publikuje się każdą uchwałę jako PDF. Stamtąd pochodzą teksty uchwał.
- **GeoScan** to osobny projekt, w którym zbudowano bazę. Połączył powyższe źródła, np. przypisał każdej uchwale jej plan i policzył powierzchnie działek.

Do tego dochodzą dwie rzeczy zrobione w tym projekcie:

- **wybór terenów**: skrypt doboru próby wybrał 20 terenów i działkę testową dla każdego,
- **odczyt modelu**: model Claude Fable 5.2 przeczytał każdą uchwałę i wypisał parametry z cytatami. Surowe odpowiedzi są w archiwum anotacji. Większość etykiet czeka na ręczną weryfikację.

## `uchwaly/<uchwala_id>.txt`

Pełny tekst uchwały, skopiowany z PDF-a z Dziennika Urzędowego (link jest w `meta.json`, pole `pdf_url`). Tekst wyciągnięto bezpośrednio z PDF-a, bez rozpoznawania obrazu (OCR). Z tego tekstu można wybrać paragrafy do ekstrakcji.

- Zawiera całą uchwałę: przepisy, załączniki, uzasadnienie i odpowiedzi na uwagi mieszkańców. Zasady dla terenów to tylko część tekstu.
- Strony PDF-a są sklejone w jeden tekst. Początek nowej strony widać po nagłówku dziennika: numerze strony w postaci `– 23 –` i napisie `Poz. 8700`.
- Uchwała `125146` z 2011 roku ma zepsute polskie litery (`wysokoċć` zamiast `wysokość`). Tak zapisany był tekst w samym PDF-ie.

## `tereny/.../meta.json`

Informacje o terenie: który to teren, z którego planu i na jakiej działce uruchomić program.

| Pole | Co to |
|---|---|
| `teren_id` | numer terenu w bazie |
| `symbol` | oznaczenie terenu w planie, np. `16.MW`; pod tym symbolem szuka się terenu w tekście uchwały |
| `kategoria` | `MW` (bloki) albo `MU` (mieszkania z usługami) |
| `split` | `dev` albo `test`. Na terenach `dev` (6 sztuk) można poprawiać prompty i patrzeć na wyniki. Tereny `test` (14 sztuk) służą do końcowej oceny i nie powinny wpływać na poprawki. Oba tereny z jednego planu są zawsze w tej samej grupie. |
| `parcel_id` | numer działki testowej, np. `146519_8.0416.22`. Działka leży na tym terenie i ma 300–5000 m². |
| `parcel_share` | jaka część działki leży na tym terenie, od 0 do 1 (1 = cała) |
| `parcel_zones` | wszystkie tereny, na których leży działka, z udziałem każdego |
| `uchwala_id` | numer uchwały w bazie; tak nazywa się plik w `uchwaly/` |
| `plan` | oficjalny numer uchwały, np. `IX/201/2024` |
| `plan_title` | nazwa planu |
| `data_aktu` | data uchwalenia planu |
| `obowiazuje_od` | data, od której plan obowiązuje |
| `pdf_url` | link do oryginalnej uchwały w PDF |
| `text_file` | ścieżka do tekstu uchwały |

## `tereny/.../labels.json`

Poprawne odpowiedzi dla terenu, czyli wartości parametrów. Są dwa niezależne źródła: wartości wpisane przez urząd miasta i odczyt tekstu uchwały przez model. W 56 z 60 porównań liczbowych oba źródła się zgadzają (szczegóły w sekcji [Gdzie miasto i uchwała się różnią](#gdzie-miasto-i-uchwała-się-różnią)).

### `miasto`

Wartości parametrów według urzędu miasta, zamienione na liczby:

| Pole | Co to |
|---|---|
| `przeznaczenie` | słowny opis, np. „zabudowa wielorodzinna” |
| `intensywnosc_max` | maksymalna intensywność zabudowy, liczba bez jednostki |
| `max_wysokosc` | maksymalna wysokość w metrach |
| `min_pbc` | minimalna powierzchnia biologicznie czynna w procentach |
| `max_kondygnacje` | maksymalna liczba kondygnacji; miasto podaje ją tylko dla 4 z 20 terenów |

`null` oznacza, że miasto nie podało wartości. Miasto zapisuje liczby jako tekst z przecinkiem, a brak wartości jako spację albo zero. Przy zamianie:
- `"1,5"` zamienia się na `1.5`,
- pusty tekst albo spacja daje `null`,
- `0` przy intensywności, wysokości i kondygnacjach daje `null`, bo miasto wpisuje tam zero, gdy plan nic nie ustala. Przy PBC zero zostaje zerem, bo 0% zieleni jest możliwą wartością.

### `miasto_surowe`

Te same cztery liczby w dokładnie takiej postaci, w jakiej zapisało je miasto, np. `"3,2"` albo `" "`. Przydają się, gdy trzeba sprawdzić, czy zamiana na liczby poszła dobrze.

### `z_uchwaly`

Te same 5 parametrów odczytanych z tekstu uchwały przez model. Przy każdym parametrze są pola:

| Pole | Co to |
|---|---|
| `value` | wartość liczbowa |
| `value_text` | wartość słowna (tylko dla przeznaczenia) |
| `unit` | jednostka: `m`, `%`, `wskaznik` albo `kondygnacje` |
| `status` | jak pewny jest odczyt: `verified` (liczba jest wprost w tekście), `inferred` (wynika z tekstu pośrednio), `missing` (uchwała tego nie ustala), `conflicting` (uchwała podaje sprzeczne wartości) |
| `quote` | dosłowny cytat z uchwały, z którego wzięto wartość |
| `section` | paragraf, w którym jest cytat, np. `§ 34 ust. 2 pkt 7` |
| `page` | numer strony dziennika, na której jest cytat; policzony przez skrypt, nie przez model |
| `quote_ok` | sprawdzenie skryptem: `true`, gdy cytat naprawdę jest w tekście uchwały i zawiera liczbę; `null` przy `missing` |
| `note` | komentarz modelu, np. o wyjątkach albo o drugiej wartości dla części terenu |

### `z_uchwaly_zrodlo`

Nazwa modelu, który zrobił odczyt, i przypomnienie, że człowiek go nie sprawdził.

## `tereny/.../fragment.txt`

Tylko te kawałki uchwały, które dotyczą tego terenu. Plik przydaje się, gdy chce się ręcznie sprawdzić wartość z `labels.json` bez przeszukiwania całej uchwały. Do odczytu odesłań i ustaleń ogólnych użyj pełnego tekstu z `uchwaly/`.

Skrypt dzieli uchwałę na paragrafy i ustępy, a potem bierze te, w których pada symbol terenu (najwyżej 12). Każdy kawałek zaczyna się od nagłówka `### § N ust. K (s. P)`, gdzie P to numer strony dziennika.

## `index.csv`

Wszystkie 20 terenów w jednej tabeli, do otwarcia w Excelu albo Arkuszach Google. Plik ma liczby z przecinkiem, żeby polska wersja arkusza czytała je jako liczby.

| Kolumna | Co to |
|---|---|
| `teren_id`, `symbol`, `split`, `plan`, `uchwala_id`, `parcel_id` | to samo co w `meta.json` |
| `przeznaczenie_miasto` | przeznaczenie według miasta |
| `przeznaczenie_uchwala` | przeznaczenie odczytane z uchwały przez model |
| `<parametr>_miasto` | wartość według miasta |
| `<parametr>_uchwala` | wartość odczytana z uchwały przez model |
| `<parametr>_porownanie` | czy obie wartości się zgadzają: `zgodne`, `RÓŻNE`, `tylko u miasta`, `tylko w uchwale` albo `brak w obu` |
| `<parametr>_paragraf` | paragraf uchwały, z którego model wziął wartość |

`<parametr>` to `intensywnosc_max`, `max_wysokosc`, `min_pbc` albo `max_kondygnacje`.

Wyników programu tu nie ma. Każde uruchomienie zapisuje swój wynik w folderze `runs/`.

## Gdzie miasto i uchwała się różnią

| Parametr | Zgodne | Różne | Pozostałe |
|---|---|---|---|
| intensywność | 18 | 2 | – |
| wysokość | 18 | 2 | – |
| PBC | 20 | 0 | – |
| kondygnacje | 2 | 0 | 13 brak w obu, 3 tylko w uchwale, 2 tylko u miasta |

Cztery różnice sprawdzono ręcznie w tekście uchwał:

| Teren | Miasto podaje | Uchwała mówi | Wyjaśnienie |
|---|---|---|---|
| B.32.MWU | intensywność 1,8 | § 56 ust. 2 pkt 1: „maksymalną intensywność zabudowy: 1,2” | miasto ma błąd albo inną wersję planu (nie sprawdzono) |
| D.11.MW(U) | intensywność 1,4 | § 100 ust. 2 pkt 1: „maksymalną intensywność zabudowy: 1,0” | jak wyżej |
| A3.MW/U | wysokość 24 m | § 22 ust. 2 pkt 6: „a) maksymalną: 20 m, b) maksymalną dla zwyżek: 24 m” | uchwała podaje dwie wysokości; miasto wpisało tę dla zwyżek, czyli wyższych fragmentów budynku |
| C8 MW/U | wysokość 17 m | § 20 ust. 8 pkt 2: „b) … 14 m, z zastrzeżeniem pkt c, c) … w wyznaczonej strefie wysokościowej - 17 m” | uchwała podaje dwie wysokości; miasto wpisało tę dla wyznaczonej strefy |

Przy tych czterech terenach wynik zgodny z miastem nie musi być dobry. Przy pozostałych 56 zgodnych wartościach dwa niezależne źródła podają to samo, więc wartość jest bardzo prawdopodobnie poprawna. Człowiek przeczytał w całości tylko zasady dla terenu `MW 5`.

## Ograniczenia

- Urząd miasta też odczytywał uchwały ręcznie, więc jego wartości mogą zawierać błędy.
- Wybrano tylko tereny, dla których miasto podaje intensywność, wysokość i PBC. To łatwiejsze przypadki niż przeciętny teren.
- Odczyt z uchwały (`z_uchwaly` i kolumny `*_uchwala`) zrobił jeden model. Cała próbka czeka na dokończenie ręcznej weryfikacji.
