# Dane i artefakty

Powrót: [AGENTS](../AGENTS.md).

| Miejsce | Zawartość |
| --- | --- |
| data/reports/links/ | Raporty audytu z unikalnymi nazwami |
| data/locks/ | Blokady lokalnych magazynów poświadczeń |
| data/empik/, emag/, erli/, aliexpress/, vonhalsky/, mediaexpert/ | Lokalne plany, statusy i potwierdzenia przeniesionych integracji |
| config/imports/ | Opcjonalne lokalne materiały konfiguracyjne; wykluczone z Git |
| .env | Konfiguracja tej instalacji; wykluczona z Git |
| docs/audit/ | Raport porządków i manifest pochodzenia kodu, bez sekretów |

Każda integracja zapisuje własne plany i potwierdzenia w swoim podfolderze danych.
Nie kopiowano starych danych, raportów, tokenów ani sesji.
Zachowuj eksporty źródłowe. Ignorowanie przez Git nie szyfruje danych.

Gdy dostępna jest poprzednia instalacja, plany kanałów zachowują dotychczasowe katalogi data/*_mcp. Lokalizację stanu usług opisuje [podmapa usług](maps/services.md).

## Prywatność w Git

Katalogi `data/`, `outputs/`, `sites/`, załączniki oraz biblioteka roboczych zdjęć i zestawów pozostają lokalne i są wykluczone z Git. Nie dodawaj ich z `git add -f`. Przykłady do repozytorium muszą być syntetyczne. Raporty mogą zawierać dane firmowe lub dane klientów; nie zapisuj w nich tokenów, cookies ani kluczy.
