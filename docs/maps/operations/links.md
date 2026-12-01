# Audyt istniejących powiązań

Powrót: [operacje](../operations.md). Kod: [links.py](../../../oms/operations/links.py).
Testy: [test_links.py](../../../tests/test_links.py).
Przykład syntetyczny: [links.json](../../../examples/links.json).

## Wejście

Obiekt JSON z listami offers i products. Kody oraz identyfikatory muszą być tekstem, aby zachować zera początkowe.

Oferta wymaga: channel, account, id, panel. Dla eMAG także market: ro/bg/hu.
product_id wskazuje produkt w danym panelu Sellasist; brak oznacza brak powiązania.
Produkt wymaga panel i id. W jednym pliku można porównywać różne konta, ale nie łączyć ich identyfikatorów.

Pola porównania: model, variant, kind (single albo set), quantity (dodatnia liczba sztuk produktu).
Dla zestawu: components jako lista obiektów sku i quantity.
SKU składników należy wcześniej sprowadzić do tej samej tożsamości w konkretnym panelu.
Liczba butelek wynika z components, nie z samego quantity produktu.
sku i ean są opcjonalnymi kodami wspierającymi; ich zgodność nie zastępuje pozostałych pól.
Ceny, waluty i VAT są poza zakresem tej procedury.

## Wynik

| Status | Znaczenie |
| --- | --- |
| confirmed | Komplet porównywanych danych zgodny; nie jest to potwierdzenie aktualności źródła API. |
| mismatch | Co najmniej jedna jawna różnica modelu, wariantu, rodzaju, ilości, kodów lub składu. |
| needs_review | Brak wymaganych danych do potwierdzenia zgodności. |
| missing_link | Oferta nie wskazuje produktu. |
| target_missing | Brak produktu o danym ID w podanym panelu. |
| ambiguous_target | Więcej niż jeden produkt o tym samym ID w panelu. |

Kolejność składników nie wpływa na wynik; powtórzone SKU są sumowane.
Brak informacji o składzie zestawu wymaga przeglądu.
Brakujący produkt w niepełnym eksporcie nie dowodzi błędu powiązania w usłudze.
Procedura nie wybiera nowego produktu i nie zapisuje niczego w marketplace.

## Uruchomienie

`python -m oms audit-links --input examples/links.json --output data/reports/przyklad.json`

CLI zapisuje pełny raport i odmawia nadpisania istniejącego pliku.
MCP oms_audit_links przyjmuje obie listy, zapisuje raport z unikalną nazwą i zwraca podsumowanie oraz do 20 pozycji.

## Porównanie zapisu eMAG HU

[emag_hu_snapshot.py](../../../oms/operations/emag_hu_snapshot.py) zestawia aktywny eksport eMAG HU z zapisanymi powiązaniami i kartami z Sellasist ono_plus. Działa offline i wyróżnia konflikt między tytułem a opisem eMAG. Raport nie traktuje stanu magazynowego jako liczby sztuk w zestawie.
