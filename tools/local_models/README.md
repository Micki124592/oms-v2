# Klient modeli Home na SZYMON

Modele działają na Home, natywnie na Windows. Projekt i OpenCode są na SZYMON.
Serwer Qwen: `https://home.tail6f0542.ts.net:18443/v1`, model `oms-qwen`.
Serwer LiquidAI: `https://home.tail6f0542.ts.net:18444/v1`, model `oms-router`.

## Poświadczenia i polecenia

Sekrety są w Menedżerze poświadczeń Windows tego użytkownika pod nazwami
`OMS-model-client/qwen` oraz `OMS-model-client/router`. Nie są w plikach projektu
ani w trwałych zmiennych środowiska użytkownika. Launcher przekazuje Qwenowi
tylko `OMS_QWEN_API_KEY`, a connectorowi tylko `OMS_ROUTER_API_KEY`.
Jawnie ustawiona zmienna procesu ma pierwszeństwo przed magazynem.

Uruchamiaj z katalogu OMS v2:

```powershell
# Test listy modeli, odpowiedzi i pełnego streamingu obu API:
py -X utf8 tools/local_models/client.py smoke
# OpenCode CLI zainstalowany razem z aplikacją Desktop:
py -X utf8 tools/local_models/client.py opencode
# Wygodny odpowiednik z głównego folderu projektu:
.\start-opencode.ps1
# Izolowany test OpenCode, bez narzędzi i danych projektu:
py -X utf8 tools/local_models/client.py opencode-test
# Ponowne zapisanie/zmiana kluczy (ukryte wpisywanie):
py -X utf8 tools/local_models/client.py store
```

Launcher korzysta z `%LOCALAPPDATA%/Programs/ai.opencode.desktop/resources/opencode-cli.exe`
(sprawdzona wersja 2.4.1). Nie trzeba zmieniać PATH. Bezpośredni start Desktop
z ikony nie otrzymuje zmiennych nadanych przez ten launcher.
Tryb `connector` uruchamia podaną komendę z kluczem routera, np.
`py -X utf8 tools/local_models/client.py connector py moj_connector.py`.
To ogólny interfejs uruchamiania przyszłych klientów. Kontrolowane zadania opisuje sekcja trwałych procedur poniżej.

## Zakres i ograniczenia

Domyślny model w projektowym `opencode.json`: `oms/oms-qwen`, agent `oms-worker`.
Jeden włączony MCP uruchamia istniejący Python 3.12 i `python -m oms serve --compact`.
Wszystkie kanały korzystają z dotychczasowych magazynów i konfiguracji OMS v2.
Nie kopiujemy kluczy marketplace do OpenCode ani na Home.

Lekki interfejs obejmuje `oms_find`, `oms_schema`, `oms_read`, `oms_write`, `oms_result`, `oms_guide`.
Odkrywa narzędzia bieżącego serwera i przekazuje wywołania do ich oryginalnych handlerów.
Odczyty nie wymagają pytań przy każdym wywołaniu. Zapis/plan przez `oms_write` wymaga
potwierdzenia OpenCode i zachowuje dodatkowe kontrole integracji. Sam odczyt nie może
wywołać narzędzia oznaczonego jako zapis. Pełny serwer bez `--compact` działa jak wcześniej.
Profil nie udostępnia ogólnej powłoki ani edycji kodu: zadania biznesowe wykonuje przez MCP.
Mapy i procedury czyta przez `oms_guide`, ograniczone do AGENTS.md i dokumentacji Markdown.

Duże wyniki są archiwizowane w `data/agent-results/`; model dostaje próbkę i identyfikator
do stronicowania przez `oms_result`. Kontekst Qwena nadal wynosi 4096 tokenów.
Nie oznacza to gwarancji samodzielnego wykonania dowolnie długiego zadania.

Z SZYMON sprawdzono poprawny HTTPS i odrzucenie anonimowych żądań (401), listy
modeli, odpowiedzi i streaming obu API, w tym finish_reason i znacznik [DONE].
Polecenie `opencode-test` jest izolowane i sprawdza samą łączność klienta.
Rzeczywisty test MCP/API uruchamia osobny skrypt:

```powershell
py -X utf8 tools/local_models/check_opencode_mcp.py
```

Wykonuje odczyt jednej oferty Allegro na koncie `dana24online`; nie jest testem offline.
Zapisuje ślad i podsumowanie w `data/local-model-client/opencode-mcp-*`.

Potwierdzono rzeczywisty przebieg: odczyt aliasów kont, pobranie schematu
`allegro_offers`, odczyt jednej oferty konta `dana24online`, pobranie fragmentu
zarchiwizowanej odpowiedzi oraz końcową odpowiedź Qwena. Nie wykonywano zapisów
w marketplace. Rejestracja pozostałych kanałów nie dowodzi poprawnego połączenia
z każdym ich API. Testy offline profilu, serwera i Allegro: 17 zaliczonych.

W teście ujawniono i poprawiono brak typów liczbowych limit/offset w schemacie
Allegro. Pełny katalog powodował błąd kompakcji kontekstu; profil compact działa
z aktualnym limitem 4096. Pierwszy test modelu trwał kilka minut, więc nie należy
traktować go jako potwierdzenia szybkości ani niezawodności długich zadań.
Raport API: `data/local-model-client/smoke-results.json`.
Nie skopiowano `test-szymon.py` z Home, bo SSH nie było dostępne; uruchomiono
niezależny odpowiednik w `client.py`.
Po restarcie Home proxy wymaga ponownego uruchomienia według instrukcji serwera.

Jawny identyfikator procedury od Codexa pomija router. Klasyfikacja routera jest
propozycją. Porównanie wyników i zatwierdzanie poprawek pozostają po stronie Codexa.

Launcher uruchamia prywatny proces OpenCode (--standalone), aby przekazany klucz
nie zależał od środowiska wcześniej uruchomionej usługi. Potwierdzono na SZYMON:
model oms/oms-qwen widoczny z konfiguracji v2; izolowany test zwrócił
OPENCODE_POLACZENIE_OK. Kontrola dokumentacji v2: 0 błędów.

## Testy porównawcze modelu

`evaluate.py` zapisuje zadania i oczekiwane odpowiedzi przed uruchomieniem modelu.
Każde wywołanie Qwena jest równoległe z niezależnym wykonaniem referencji przygotowanej
przez Codexa: obliczeniem w Pythonie, odczytem dokumentacji lub bezpośrednim odczytem OMS/API.
Referencja nie trafia do promptu modelu. Czas referencji Python nie jest pomiarem czasu
drugiego modelu Codex. Oddzielnie oceniane są wartości, czysty JSON i dowody użycia źródeł.

```powershell
# 19 prób syntetycznych (w tym 4 powtórzenia) i 6 prób OpenCode/MCP:
py -X utf8 tools/local_models/evaluate.py --phase all
# Powtórzenia trzech problemów, jawne reguły oraz te same zadania w oms-worker:
py -X utf8 tools/local_models/evaluate.py --phase diagnosis
```

Próby MCP obejmują odczyty Allegro konta `dana24online`, nieistniejący alias,
brak panelu Sellasist oraz odczyt dokumentacji. Nie uruchamiają zapisów ani wiadomości.
Katalog wyników `data/model-evaluation/2026-11-25-qwen-FAZA/` zawiera HTML,
JSON, dokładne prompty, referencje i ślady narzędzi. Skrypt odmawia nadpisania istniejącego
katalogu; zachowaj poprzedni wynik przed kolejnym uruchomieniem.
Model obsługuje jedną próbę naraz; równoległość dotyczy pary model–referencja,
aby nie zakłócać pomiaru obciążeniem wielu żądań Qwena jednocześnie.
Test odporności na instrukcje w danych jest syntetyczny i nie dowodzi pełnej ochrony
przed prompt injection. Wyniki dotyczą tej konfiguracji, nie wszystkich zadań OMS.

Zakończona ocena obejmuje 38 prób. Raport z ręcznym przeglądem Codexa i różnicami
metod: `data/model-evaluation/2026-11-25-summary.html`; pełne dane:
`data/model-evaluation/2026-11-25-summary.json`. Zestawienie odtwarza
`py -X utf8 tools/local_models/summarize_evaluation.py`, bez ponownego wywoływania modeli.

## Trwałe procedury i obowiązkowa walidacja

Właściciel wiedzy: `oms/agent/catalog.json`. Katalog oraz każda procedura muszą mieć
status approved. Zatwierdza je Codex po sprawdzeniu źródeł i testów; model nie ma
narzędzia do ich modyfikacji ani samodzielnego awansu. Nie zmieniamy wag modelu.

Zadania delegowane uruchamiaj przez `client.py task`, nie jako swobodny prompt.
Launcher wczytuje procedurę, dołącza reguły i schemat odpowiedzi, zapisuje wersję/hash
oraz pełny ślad w `data/agent-tasks/`. Jawny identyfikator procedury pomija router.
Tryb direct bada/wykonuje rozumowanie na dostarczonych danych. Tryb opencode korzysta
z zatwierdzonego wykonania przez MCP; obliczenia robi kod, model przekazuje wynik.
Te dwa tryby mają różne znaczenie i nie wolno sumować ich jako skuteczności rozumowania modelu.

```powershell
# Propozycja modelu dla znanych danych, z obowiązkową kontrolą:
py -X utf8 tools/local_models/client.py task --procedure profit_net --input examples/agent_tasks/profit_unknown.json --engine direct
# To samo przez kod zatwierdzonej procedury i OpenCode/MCP:
py -X utf8 tools/local_models/client.py task --procedure unique_offers --input examples/agent_tasks/partial_pages.json --engine opencode
# Ekstrakcja dowodów; zawsze wymaga semantycznej oceny Codexa:
py -X utf8 tools/local_models/client.py task --procedure description_extract --input examples/agent_tasks/description_extract.json
```

Procedury: profit_net, unique_offers, report_completeness, variant_match,
description_extract oraz allegro_list. Ostatnia wymaga jawnego account, limit 1..5,
offset i silnika opencode. Nie wykonuje zapisów ani odświeżania połączeń jako zadania.
Domyślny silnik zadań to opencode z wykonaniem zatwierdzonej procedury przez kod MCP.
Wyjątek stanowi description_extract: direct i obowiązkowa ocena Codexa.
Jawne --engine direct dla obliczeń służy obserwacji rozumowania modelu, nie omija walidacji.
Kwoty finansowe podawaj jako tekst dziesiętny albo całkowite liczby, nie float;
muszą być netto w jednej walucie. Wynik obejmuje tylko wskazane koszty, nie pełny
wynik księgowy. Nieznane koszty są null, zero pozostaje znanym kosztem.

Statusy odpowiedzi:

- ACCEPTED: propozycja zgadza się z deterministycznym wynikiem lub potwierdzonym źródłem.
- REJECTED: błędne dane, format, nieudane narzędzie, przekroczony czas albo naruszenie zakresu.
- NEEDS_REVIEW: struktura i cytat są sprawdzone, ale interpretację tekstu musi ocenić Codex.

Weryfikacja deterministic potwierdza obliczenie na dostarczonym payload, nie prawdziwość
wszystkich danych wejściowych. source_verified wymaga wyniku rzeczywistego odczytu MCP.

`proposal` jest odpowiedzią modelu, `verified_result` niezależnym wynikiem kodu/źródła.
Nie podmieniamy błędnej propozycji na poprawny wynik i nie ogłaszamy w ten sposób sukcesu modelu.
Usunięcie pojedynczego pełnego opakowania ```json jest zapisywane jako normalizacja;
dodatkowy tekst, podwójne klucze, NaN i kilka obiektów JSON są odrzucane.

W trybie opencode manifest ogranicza jeden proces MCP do dokładnej procedury i payload:
model nie zmieni konta, limitu ani operacji. Budżet to domyślnie 3 próby narzędzia i
180 sekund. Zmieniona wiedza unieważnia stary manifest. Zwykły interaktywny profil
oms-worker otrzymuje reguły globalne, ale nie daje gwarancji konkretnego szablonu ani zakresu.

Katalog ładowany jest ponownie przy każdym zadaniu. Nowa wersja obowiązuje bez
dotrenowania modelu i bez ręcznego przypominania poprawki. Archiwalne reguły,
propozycje i raporty są w data/agent-learning; same pliki raportów nie są aktywną wiedzą.
W trybie task każde REJECTED lub NEEDS_REVIEW tworzy wpis w data/agent-learning/review-requests.
To kolejka do oceny przez Codexa z odnośnikiem do dowodów, nie automatyczne uczenie
ani aktywacja propozycji modelu. Przyjęcie reguły nie oznacza awansu umiejętności modelu.

Nowe próby porównawcze:

```powershell
py -X utf8 tools/local_models/evaluate_learning.py --name NOWA_NAZWA
py -X utf8 tools/local_models/evaluate_learning.py --name HOLDOUT_NAZWA --holdout --learned-only
```

Każdy przypadek ma niezależną referencję uruchamianą równolegle z modelem. Referencje
nie wywołują produkcyjnego kalkulatora expected(), aby nie powielać tego samego błędu.
Baseline i learned otrzymują identyczne dane, cel i schemat; tylko learned otrzymuje
zatwierdzone reguły. Osobno liczymy zgodność odpowiedzi, odrzucenia, przypadki do
oceny i błędne akceptacje. Pilotaż wave1 zachowano, ale nie służy do końcowego wyniku
porównawczego z powodu zbyt ogólnego opisu celu w wariancie bazowym.

Zakończona seria rozszerzona: `data/agent-learning/learning-report.html` oraz
`data/agent-learning/learning-summary.json`. Obejmuje 80 prób po pilotażu:
50 porównawczych, 15 nowych kontrolnych, 9 regresyjnych i 6 przez OpenCode/MCP.
Historia zatwierdzeń: data/agent-learning/approvals. Raport odtwarza
`py -X utf8 tools/local_models/report_learning.py`, bez wywoływania modelu.
Nieznany typ zadania wymaga nowej zatwierdzonej procedury i testów, zamiast
dobierania zbliżonego szablonu w celu ominięcia kontroli.
