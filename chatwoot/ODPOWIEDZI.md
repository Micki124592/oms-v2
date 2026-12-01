# Odpowiedzi z Chatwoot

Nowe publiczne odpowiedzi pracownika w Chatwoot są przekazywane do istniejącego wątku na właściwym koncie. Prywatne notatki, wiadomości botów oraz importowana historia nie są wysyłane.

| Kanał | Obsługa |
| --- | --- |
| Allegro (3 konta) | Tekst do 2000 znaków, załączniki PNG/GIF/BMP/TIFF/JPG/PDF. Wątek musi być otwarty. |
| Empik | Odpowiedź Mirakl M12 z plikami; odbiorca ustalany z faktycznych uczestników wątku. |
| Media Expert | Jak Empik, z własnym hostem, sklepem i kluczem. |
| AliExpress | Zwykła odpowiedź blokowana: brak uprawnień IM. Spory wymagają osobnej akcji w panelu; moduł nie wykonuje zgód na zwrot, propozycji kwot ani innych działań finansowych. |
| eMAG RO/BG/HU | Zwykła odpowiedź blokowana: zaimportowane zgłoszenia/uwagi nie są podłączonym czatem API. |
| Erli | Zwykła odpowiedź blokowana: kanał komentarzy/zwrotów. |
| InPost von Halsky | Zwykła odpowiedź blokowana: kanał zgłoszeń. |

W kanałach bez wysyłki wiadomość pokazuje w Chatwoot błąd z instrukcją odpowiedzi w panelu sprzedawcy. Notatki prywatne działają normalnie we wszystkich kanałach.

## Statusy i ochrona przed duplikatami

- `queued`: nowa odpowiedź pracownika.
- `preparing`: pobrano treść i pliki oraz sprawdzany jest odbiorca.
- `sending`: zapisano pojedynczą próbę przed wywołaniem API.
- `accepted`: API potwierdziło identyfikator odpowiedzi; nie jest to dowód odczytania przez kupującego. W Chatwoot ustawiany jest status `sent`, a nie `delivered`.
- `failed` / `blocked`: jawne odrzucenie lub błąd przed wysyłką. Napisz poprawioną nową odpowiedź, zamiast ponawiać stary wpis przyciskiem interfejsu.
- `uncertain`: wynik może być nieznany po zerwaniu połączenia. Brak automatycznej ponownej wysyłki; kolejne odpowiedzi w tym samym wątku są blokowane do uzgodnienia.

Potwierdzenie jest zapisywane na dysku przed lokalnym ACK. Po awarii worker odtwarza ACK z pliku, bez ponownego POST. `source_id` otrzymuje dokładnie `<oms_thread_key>:<remote_message_id>`, więc synchronizacja przychodząca pomija echo. W czasie wysyłki importer wstrzymuje wyłącznie wychodzące echa tego wątku; przychodzące wiadomości nadal są importowane.

Wątki są chronione wspólną blokadą PostgreSQL. Osobna blokada pliku ogranicza worker do jednej instancji. Po awarii niezakończona próba jest po 15 minutach oznaczana jako niepewna zamiast ponawiana.

Stan `uncertain` wymaga ręcznej weryfikacji w marketplace. Jeżeli odpowiedź istnieje, administrator może zapisać jej dokładny identyfikator przez lokalną akcję bridge `settle` z wynikiem `accepted` i tokenem oryginalnej próby. Jeśli nie ma dowodu wyniku, nie należy resetować stanu ani usuwać plików potwierdzeń.

Nie ma gwarancji transakcyjnej „exactly once” pomiędzy niezależnymi API i bazą Chatwoot: system wybiera zatrzymanie niepewnej próby zamiast ryzyka duplikatu.

## Uruchomienie (z katalogu OMS)

Pierwsza aktywacja wysyłki nowych odpowiedzi i uruchomienie ukrytego procesu Windows:

    ./chatwoot/start-outbound.ps1 -Enable

Ponowne uruchomienie workera, bez zmiany chwili aktywacji:

    ./chatwoot/start-outbound.ps1

Stan:

    .venv-allegro/Scripts/python.exe chatwoot/outbound_worker.py --status

Wyłączenie przyjmowania nowych wysyłek (działa również przy uruchomionym workerze):

    .venv-allegro/Scripts/python.exe chatwoot/outbound_worker.py --disable

Operacja już wysłana do marketplace może zakończyć się po wyłączeniu; jej potwierdzenie trzeba zachować.
Sekrety pozostają w magazynie Windows. Potwierdzenia są w `data/chatwoot-outbound/receipts`, a stan i logi w `data/chatwoot-outbound/`. Nie kasuj potwierdzeń przy rozliczaniu awarii.
Po restarcie Windows wymagane są Docker Desktop oraz uruchomienie workera. Skrypt nie instaluje zadania systemowego ani nie zmienia istniejącej synchronizacji przychodzącej.

## Weryfikacja

Testy adapterów używają symulowanego transportu. `verify_outbound.rb` sprawdza kolejkę, przypisanie konta, blokadę prywatnych notatek i historii, zmiany treści po przejęciu, niepewny wynik i brak duplikatów echa. Dane testowe są wycofywane transakcją. Żaden test nie wysyła wiadomości do klienta.

Rzeczywiste dostarczenie trzeba potwierdzić na pierwszej świadomie wysłanej odpowiedzi BOK; dostęp do odczytu API nie dowodzi uprawnień zapisu.

Źródła: [Allegro — Centrum wiadomości](https://developer.allegro.pl/tutorials/jak-zarzadzac-centrum-wiadomosci-XxWm2K890Fk), [Mirakl Seller M12](https://developer.mirakl.com/content/product/mmp/rest/seller/openapi3/messages/m12).
