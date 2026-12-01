"""Source channel capabilities; not proof that an outbound worker is running."""
CHAT_SOURCES = {'allegro', 'empik', 'mediaexpert'}
UNSUPPORTED = {
    'aliexpress': 'AliExpress: czat IM nie ma uprawnień. Spory i zwroty wymagają osobnej akcji w panelu sprzedawcy; zwykła odpowiedź nie zmienia propozycji ani kwoty zwrotu.',
    'emag': 'eMAG: ten kanał importuje zgłoszenia i uwagi do zamówień. Brak podłączonego API odpowiedzi czatu. Odpowiedz w panelu eMAG.',
    'erli': 'Erli: ten kanał importuje komentarze i zwroty. Brak podłączonego API odpowiedzi czatu. Odpowiedz w panelu Erli.',
    'vonhalsky': 'InPost von Halsky: ten kanał importuje zgłoszenia. Brak podłączonego API odpowiedzi czatu. Odpowiedz w panelu marketplace.',
}
