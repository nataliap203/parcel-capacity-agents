## Zasady odczytu parametrów

Dla wskazanego terenu odczytaj pięć parametrów. Używaj wyłącznie tekstu uchwały. Nie zgaduj i nie uzupełniaj wartości wiedzą spoza tekstu.

### Parametry i jednostki

- `przeznaczenie` – przeznaczenie podstawowe terenu, słownie (np. „zabudowa mieszkaniowa wielorodzinna”). Wpisz je w `value_text`, bez `value`. Przeznaczenie uzupełniające, nakazy i zakazy opisz w `note`.
- `intensywnosc_max` – maksymalna intensywność zabudowy jako wskaźnik: stosunek powierzchni całkowitej kondygnacji nadziemnych do powierzchni działki (np. 1,8). Zapisz liczbę z kropką dziesiętną (`1.8`). Gdy plan podaje tylko przedział lub minimum i maksimum, weź maksimum.
- `max_wysokosc` – maksymalna wysokość zabudowy w metrach. Gdy plan podaje wysokość w metrach i w kondygnacjach, wysokość w metrach trafia tutaj, a kondygnacje do osobnego parametru. Jeśli plan podaje kilka wysokości (zwyżki, dominanty, wyznaczona strefa), weź podstawową wysokość obowiązującą na całym terenie, a pozostałe opisz w `note`. Wyższa wartość obowiązująca tylko na części terenu nie jest maksymalną wysokością terenu.
- `min_pbc` – minimalny udział powierzchni biologicznie czynnej w procentach powierzchni działki lub terenu (np. 25). Jeśli plan podaje wartość jako ułamek (0,25), przelicz na procenty i napisz o tym w `note`.
- `max_kondygnacje` – maksymalna liczba kondygnacji nadziemnych jako liczba (np. 4). Gdy plan podaje kondygnacje razem z poddaszem użytkowym, podaj samą liczbę kondygnacji i opisz poddasze w `note`. Nie wyliczaj kondygnacji z wysokości, ale liczba kondygnacji podana w zdaniu o wysokości (np. „20 m n.p.t. – 6 kondygnacji”) też się liczy. Kondygnacje podziemne pomijaj. Przy zakresie (np. „4–6 kondygnacji”) weź górną granicę.

### Format liczb

Każdą liczbę (`value`) zapisz jako liczbę JSON z kropką dziesiętną, np. `2.2`, a nie jako tekst ani z przecinkiem (`"2,2"`). Tekst w `value_text` jest tylko dla przeznaczenia. Każdy parametr występuje w odpowiedzi dokładnie raz.

### Gdzie szukać

- Ustalenia szczegółowe dla terenu (`scope`: `szczegolowe`) to paragraf dotyczący symbolu tego terenu.
- Ustalenia ogólne (`scope`: `ogolne`) to przepisy obowiązujące wszystkie tereny lub grupę terenów (definicje, zasady dla zabudowy mieszkaniowej, wskaźniki). Stosuj je, gdy paragraf terenu nie podaje własnej wartości albo wprost się do nich odsyła.
- Gdy ustalenie szczegółowe różni się od ogólnego, pierwszeństwo ma szczegółowe. Wspomnij o tym w `note`.
- Zwracaj uwagę na odesłania („zgodnie z § …”), wyjątki („z wyjątkiem …”, „w rejonie …”) i warunki szczególne. Wpisz je w `note`.
- Nie przenoś wartości z innych terenów, nawet jeśli mają podobny symbol (np. `MW 5` i `MW 15`).

### Status

- `verified` – wartość wprost wynika z cytatu.
- `inferred` – wartość wynika z tekstu pośrednio (np. z odesłania do definicji albo przepisu ogólnego). Wyjaśnij w `note`, jak do niej doszedłeś.
- `conflicting` – tekst podaje dla terenu sprzeczne wartości i nie da się wskazać, która obowiązuje. Podaj wartość z cytatu, który uznajesz za najbardziej prawdopodobny, a drugi opisz w `note`.
- `missing` – tekst nie podaje parametru dla tego terenu. Nie wypełniaj wtedy `value`, `value_text`, `quote` ani `section`.

### Cytat i paragraf

- `quote` to dosłowny, ciągły fragment tekstu uchwały, w którym widać wartość. Nie parafrazuj, nie łącz odległych fragmentów, nie poprawiaj pisowni ani interpunkcji. Przepisuj znaki dokładnie tak, jak są w tekście, także zepsute (np. `wysokoċć` zamiast `wysokość`). Wybierz fragment możliwie krótki, ale zawierający wartość.
- Nagłówków fragmentów w nawiasach kwadratowych (np. `[§ 24 ust. 2, s. 40474]`) nie kopiuj do `quote`. Weź z nich numer paragrafu i ustępu do `section`.
- `section` to jak najdokładniejsze odwołanie, np. „§ 56 ust. 2 pkt 1”.
- Każdy parametr występuje w odpowiedzi co najwyżej raz.
