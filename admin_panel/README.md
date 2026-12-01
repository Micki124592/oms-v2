# OMS Control

Właścicielska instrukcja lokalnego panelu administracyjnego OMS.

## Uruchomienie

Z katalogu OMS: `powershell -File admin_panel/start.ps1` albo dwuklik `admin_panel/Uruchom-OMS.cmd`.
Panel: http://127.0.0.1:8798/. Wymaga Python 3.11+; backend używa standardowej biblioteki.
Port jest przypisany wyłącznie do loopback. Nie podpinaj tunelu bez osobnego mechanizmu logowania.
Uruchomiony proces czyta pliki HTML/CSS/JS przy żądaniu; zmiana backendu wymaga restartu tego procesu.

## Widoki

- Przegląd: obecność 10 modułów i odczyt HTTP lokalnych narzędzi. Nie jest to potwierdzenie logowania/API marketplace.
- Integracje: moduły i roboczy panel Sellasist `ono_plus` (ono-plus.sellasist.pl).
- Herdr Studio: dedykowana sesja `oms-admin`, terminale w katalogu OMS, wejście tekstowe, sterowanie, ręczne uruchomienie Codex.
- Plan pracy: lokalne zadania w SQLite; zadanie samo nie wykonuje operacji.
- Marże ofert: natywny widok pod ikoną `%` i zakładką „Marże ofert”, bez zewnętrznego panelu i iframe.

### Marże i import zakupów

Widok zachowuje obliczenia, miniaturki, filtry, szczegóły zestawów, rozdzielenie prowizji i dostawy oraz eksport CSV z poprzedniego panelu. CSS jest dopasowany do OMS Control, a identyfikatory DOM odseparowane. Dane finansowe są pobierane z chronionego `/api/margins`; pełne surowe dane i pliki nie są udostępniane statycznie.

Aktualny cennik: `ceny zakupu nexo.xlsx`, import 24.11.2026, arkusz Sheet1: `Symbol`, `Nazwa`, `Cena netto`, `Cena brutto`. Odczyt OOXML używa biblioteki standardowej; źródłowy Excel pozostaje niezmieniony. Symbol jest dopasowywany dokładnie po usunięciu skrajnych spacji, bez dopasowania po nazwie/EAN lub zmiany wielkości liter. Obie kwoty pochodzą bezpośrednio z kolumn. Powtarzający się konfliktowy SKU i błędne/brakujące kwoty pozostają poza dopasowaniem.

400 SKU → 358 ofert po własnym SKU + 597 ofert ze składników zestawu = 955 kosztów dla 1091 ofert. 136 ofert nie ma pełnego kosztu. Ilości i skład pochodzą z zapisanego Sellasist. Własna cena SKU ma pierwszeństwo; netto i brutto składników sumujemy osobno, również w zestawach zagnieżdżonych. Nie używamy starych cen do uzupełniania nowego cennika. Jawne zero jest poprawnym kosztem, brak ceny nie jest zerem.

Oferty: zapis Sellasist z 23.10.2026, tylko `active` w tym zapisie; prowizje Allegro dana24online z 26.10.2026. Nie wykonano nowego odczytu marketplace. Te daty i ograniczenie są widoczne w interfejsie. Nowy import zakupów nie dowodzi aktualności ofert. Ceny sprzedaży, prowizje, zdjęcia i pozostałe dane ofert pozostały identyczne ze źródłem. Dostawa Smart! nadal jest scenariuszem, a nie historią rozliczeń.

Ponowny import (ścieżki podaj jawnie):

```powershell
python -m admin_panel.margins --workbook "C:\sciezka\ceny.xlsx" --offers "C:\sciezka\offers.json"
```

Stan: `data/admin-panel/margins/current.json`; raport: `import-report.json`; nienaruszone źródła i hash SHA-256: `sources/`. Wszystko pozostaje w ignorowanym `data/`. Import zapisuje dane atomowo. Zapisane założenia kalkulatora pozostają tylko w przeglądarce; po zmianie hasha cennika stary zakup nie zastępuje nowego importu. Inne koszty są zachowane. Ceny zakupu nie są wyliczane z VAT; pomocniczy VAT dla ręcznej zmiany netto podpowiadamy tylko wtedy, gdy para cen pozwala na jednoznaczne ustalenie stawki w granicy zaokrągleń.

## Herdr

Oficjalne wydanie Windows v0.9.5 jest lokalnie w `data/admin-panel/runtime/herdr`; SHA-256 sprawdzono względem metadanych GitHub. Nowa instalacja: `python -m admin_panel.install_herdr`; instalator nie zastępuje istniejącego wydania. Dokumentacja: https://github.com/herdrdev/herdr.
Konfiguracja, logi i stan tej sesji są w `data/admin-panel/herdr`. Nie przechwytujemy aktywnej sesji użytkownika. Zamknięcie panelu nie zatrzymuje Herdr. „Wyślij z Enter” może wykonać polecenie w terminalu; „Wklej szkic” nie wysyła Enter. Nie zmieniamy zasad zgód Codex i nie uruchamiamy zadań agentów automatycznie.

## Weryfikacja

```powershell
python -m unittest tests.test_admin_panel tests.test_admin_margins -v
node admin_panel/check_margins.mjs
node --check admin_panel/static/app.js
python tools/context_guardian.py check
```

Testy HTTP wymagają dostępnego loopback. Testy nie wykonują zmian marketplace. Kontrola JS obejmuje rzeczywisty import i start odizolowanego widoku DOM, obliczenia, dokładne brutto i progi dostawy. Nie zastępuje pełnego testu przeglądarkowego.
