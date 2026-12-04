# Sellasist — opisy sekcyjne, zdjęcia i Fotolister

Dokument właścicielski procedury. Ustalenia użytkownika i udany test: 2026-11-19.
Wejście: [mapa OMS](../AGENTS.md). Nie odtwarzaj procedury od zera i nie szukaj jej wyłącznie w historii czatów.

## Zakres i źródła

- Pracujemy wyłącznie na **ono-plus.sellasist.pl** (`ono_plus`). Stary panel pomijamy, dopóki użytkownik nie poleci inaczej.
- Docelowe pole: **Uniwersalny opis, datacell_id=14**. Nie zapisuj opisu do Długiego opisu (13).
- Wzorzec treści z dwoma przykładami: [lokalna kopia instrukcji](../assets/product-content/standards/INSTRUKCJA_I_DWA_PRZYKLADY.md).
- Instrukcja zdjęć użytkownika: [STANDARD_ZDJEC_PRODUKTOWYCH.md](../assets/product-content/standards/STANDARD_ZDJEC_PRODUKTOWYCH.md).
- Wizualny wzór układu: lokalna referencja `assets/product-content/references/2026-11-19-uklad-opisu.png` (prywatny plik poza Git). To wzór wyglądu, nie skład aktualnego zestawu.
- Pochodzenie i sumy kontrolne kopii: [manifest](../assets/product-content/standards/sources.json).
- Biblioteka zdjęć składników: [zasady i indeks](../assets/product-content/README.md).

## Potwierdzona metoda API

To wewnętrzne API panelu HTTP, nie standardowy publiczny PUT produktu. Wymaga bieżącej zalogowanej sesji panelu i CSRF. Sam apiKey publicznego REST nie zastępuje sesji.

1. Odczytaj aktualny produkt i komórkę 13 do porównania po zapisie. Zachowaj istniejące sekcje 14 przed ich zastąpieniem.
2. Odczytaj edytor: `GET /admin/descriptions/edit/product/{product_id}/14`.
3. Przygotuj JSON listy sekcji, używając rzeczywistych ID zdjęć w Fotolisterze.
4. Wyślij `POST /admin/descriptions/edit/product/{product_id}/14` na host ono-plus.
5. Body to formularz `application/x-www-form-urlencoded; charset=UTF-8`:

```text
minigalleries_to_delete={}
sections_lang_2=<JSON listy sekcji>
product_id=<ID zestawu lub produktu>
datacell_id=14
csrf=<bieżący token panelu>
```

Nagłówki użyte w udanym teście: `X-Requested-With: XMLHttpRequest`, `Accept: application/json`. Użyto sesji bieżącego panelu (`credentials: include`). Zapis nie wymaga klikania i ręcznego układania sekcji w interfejsie.

Nie używaj `PUT /api/v1/products/{id}` z `description` do tego zadania: zapis zwykłego HTML nie tworzy bloków, może również dotknąć Długiego opisu.

## Fotolister — ID, które należy wykorzystać

Najpierw sprawdź, czy obraz już istnieje w bibliotece lub galerii składnika. Nie przesyłaj ponownie tych samych plików bez potrzeby.

- Publiczne `GET /api/v1/images/{product_id}` zwraca zdjęcia składnika. **`image.id_image` to ID Fotolistera.** Główne `id` wpisu jest ID powiązania i nie może go zastąpić.
- Nowe zdjęcie przesyłamy do Fotolistera, zapisując mapowanie pliku i odpowiedzi. Dawniej skuteczny upload plikowy panelu: `https://panel.fotolister.pl/libs/upload.php`, parametry `id_user`, `category`, `rescale`, `watermark`. Ustawienia i konto odczytaj z obecnego panelu, nie ze starego.
- Odpowiedź uploadu Fotolistera: JSON-RPC, **`result.idFile`**. Do sekcji trafia `fotolister:<idFile>`.
- Publiczne `POST /api/v1/images` dokumentuje `fotolister_id` i `image_id`. Ta droga nie została potwierdzona aktualnym uploadem; historyczne próby zwracały błąd obrazu. Nie uznawaj jej za przetestowaną zamiennie z uploadem Fotolistera.
- Nie wymyślaj ID. Nie wstawiaj zewnętrznych URL-i jako finalnych `IMAGE.url`.
- Nigdy nie wysyłaj nagłówka apiKey Sellasist do Fotolistera ani do hostów zdjęć. Oddziel klienta pobierania zdjęć od klienta Sellasist.

## Stały układ opisów użytkownika

Każdy wiersz produktowy to osobna sekcja: **zdjęcie zawsze po lewej, tekst zawsze po prawej**. Oba elementy mają `width: "50"`. Nie stosuj naprzemiennego układu z drugiego wiersza testowego.

```json
[
  {
    "items": [
      {"type":"IMAGE","url":"fotolister:ID_Z_BIBLIOTEKI","title":"Nazwa zdjecia","alt":"Opis zdjecia","width":"50"},
      {"type":"TEXT","content":"<h2>Nagłówek</h2><p>Pełna treść sekcji.</p>","width":"50"}
    ],
    "visibility":""
  }
]
```

Separatory są osobnymi sekcjami IMAGE na pełną szerokość, bez tekstowej kolumny. Wstawiaj je między grupami sekcji według wzoru użytkownika. Nie zastępuj separatora rzędem myślników w HTML. Separator również musi mieć potwierdzony ID Fotolistera. Wymóg kwadratu 1:1 dotyczy zdjęć produktów; zamówiony szeroki separator stanowi osobny typ materiału zgodny z referencją. Nie przerabiaj automatycznie każdego separatora na kwadrat.

Historycznie występował firmowy baner `fotolister:163925472`. Nie dodawaj go bez sprawdzenia aktualnej biblioteki i zgodności z bieżącym zleceniem. Test trzech sekcji nie zawierał tego banera.

Treść według instrukcji: otwarcie; dlaczego warto; osobne główne składniki/cechy; zastosowanie; sposób korzystania i kompatybilność, gdy dotyczą produktu; specyfikacja; FAQ; dokładna zawartość; zakończenie. Zachowuj rozwinięty styl, nagłówki, krótkie akapity, pogrubienia i listy. Nie przenoś składu z przykładów.

## Weryfikacja i dowód działania

- Odpowiedź ma potwierdzić `status: "ok"` i właściwe `product_id`, `datacell_id`.
- Porównaj zapisaną listę z `data_languages["2"].sections` z wysłaną listą JSON.
- Wykonaj niezależny ponowny odczyt edytora, sprawdź liczbę sekcji i ładowanie zdjęć w podglądzie.
- Porównaj komórkę 13 przed i po. Samo HTTP 200 nie jest dowodem poprawności opisu.
- Nie zapisuj cookies, CSRF, kluczy ani całych stron panelu w repozytorium.

**Udany test 2026-11-19:** zestaw 2234, zapis POST do `/admin/descriptions/edit/product/2234/14`, HTTP 200, `status=ok`, `data.id=1`. Odpowiedź zwróciła dokładne 3 sekcje i 3 obrazy; ponownie otwarta karta pokazała „Sekcje: 3, zdjęcia: 3”. Użytkownik potwierdził „Super działa”.

Niezależny odczyt publicznego produktu po teście potwierdził dokładną zgodność komórki 13 z kopią przed zapisem (`longDescriptionUnchanged=true`).

| Zdjęcie testowe | ID produktu | ID Fotolistera | ID powiązania — nie do IMAGE.url |
| --- | --- | --- | --- |
| Terra czarna | 1471 | 169792750 | 1699 |
| Fuse czarna 1 l | 1184 | 169792277 | 1402 |
| Cola Classic | 1171 | 169792248 | 1389 |

ID są potwierdzonym historycznym odczytem w ono-plus z dnia testu; przed kolejnym użyciem sprawdź aktualność i właściwy wariant. Test korzystał z istniejących zdjęć w Fotolisterze; nie przeprowadzono nowego uploadu.

## Praca ze zdjęciami i trwałość

Przed proszeniem o ponowne przesłanie zdjęcia sprawdź bibliotekę projektu po panelu, ID, EAN, wariancie i sumie pliku. Nowe zdjęcia użytkownika zachowuj jako niezmienne oryginały. Wyniki generowania/edycji przechowuj oddzielnie. Nowe prompty muszą korzystać z właściwych referencji; nie wymyślaj niewidocznych detali.

Przesyłane przez użytkownika fotografie przedstawiają **rzeczywiste produkty**, nie luźne wzory dla generatora. Nie przebudowuj etykiet, butelek, opakowań, logotypów, kolorów ani konstrukcji. Przy kompozycjach zestawu preferuj tradycyjny montaż oryginalnych fotografii; dopuszczalne kadrowanie nie może ucinać przedstawianego produktu ani zmieniać jego cech. Nie retuszuj drobnych nadruków przez ich odtwarzanie. Przy małym materiale źródłowym nie przedstawiaj powiększenia jako odzyskania szczegółów.

Na start zarchiwizowano sześć referencji katalogowych składników zestawu 2234 (1471, 1184, 1171, 1530, 1383, 1382), z pochodzeniem i SHA-256 w indeksie. Nie są oznaczone jako pojedyncze zdjęcia przesłane przez użytkownika ani jako zweryfikowane wizualnie. Kopia lokalna paczki standardów i biblioteki z tego dnia znajduje się w `data/terra_2fuse_4syrops_2026-11-19/archive_product_content_20261119/`; nie jest kopią na innym nośniku.

Zdjęcia produktowe: 1:1, preferowane 2000×2000 (minimum 1200×1200), tło #FFFFFF, rzeczywiste proporcje, dokładna liczba sztuk, wierne logo i etykiety; bez niezamówionych dodatków. Dokładną biel trzeba sprawdzić, a nie jedynie zadeklarować w prompcie. Pełne reguły są w zachowanej instrukcji użytkownika.

Materiały lokalne przygotowuj w ramach zlecenia. Zapis do Sellasist i publikacja wymagają polecenia obejmującego dane działanie; nie pytaj ponownie o już udzieloną zgodę. Obecne zlecenie utrwala metodę i standard, nie zastępuje testowego opisu gotowym opisem sprzedażowym.
