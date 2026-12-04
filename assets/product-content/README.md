# Biblioteka treści i zdjęć produktów

Procedura właścicielska: [Sellasist — opisy sekcyjne](../../docs/SELLASIST_UNIVERSAL_DESCRIPTION.md).

- `standards/`: pełne kopie instrukcji użytkownika oraz `sources.json` z pochodzeniem i SHA-256.
- `references/`: wzory wyglądu opisów. Nie są fotografiami pojedynczych składników ani potwierdzeniem zawartości zestawu.
- `products/ono_plus/{product_id}-{ean-lub-no-ean}/originals/`: niezmienne zdjęcia składnika otrzymane od użytkownika lub z ustalonego katalogu; zachowaj pochodzenie.
- `products/.../derived/`: wygenerowane lub zmodyfikowane wersje; nigdy nie nadpisuj oryginałów.
- `sets/ono_plus/{set_id}/`: zdjęcia całego zestawu, sekcje, mapowanie grafik i podglądy konkretnego zestawu.
- `index.json`: rejestr zdjęć i wariantów; sprawdź przed proszeniem o ponowne przesłanie lub przed kolejnym generowaniem.

Przy dodawaniu pliku zapisuj panel, ID produktu, EAN, SKU, nazwę, model/kolor/pojemność, źródło, datę, ścieżkę, SHA-256, rolę, wymiary oraz mapowanie do Fotolistera. Jedno zdjęcie może być referencją do wielu zestawów. Nie zakładaj, że zgodność EAN wystarcza przy innym wariancie.

Nowy materiał użytkownika kopiuj z załącznika do `originals/` przed dalszą obróbką. Deduplikuj po SHA-256; różne ujęcia zachowuj osobno. Numerów ID nie przenoś automatycznie między panelami. Zdjęcie montażu zestawu nie zastępuje źródłowego zdjęcia składnika.

Robocze katalogi `products/`, `sets/`, `references/` oraz `index.json` są prywatne, lokalne i wykluczone z Git. W repozytorium pozostają instrukcje i standardy. Lokalne zachowanie pliku nie oznacza dodatkowej kopii bezpieczeństwa.
