# Chatwoot

Powrót: [integracje](../integrations.md), [narzędzia](../tools.md).

Wyłącznie odczyt lokalnego Chatwoot http://localhost:3001. Usługa Docker, import historii i worker odpowiedzi nie są częścią tego modułu. Nie ma narzędzia wysyłki.

- Rejestracja: [server.py](../../../oms/integrations/chatwoot/server.py).
- Wykonanie: [client.py](../../../oms/integrations/chatwoot/client.py).
- Testy: [test_chatwoot_mcp.py](../../../tests/test_chatwoot_mcp.py).

Konta i uruchomienie: [środowisko](../../development.md).
Zasady upoważnienia i weryfikacji zmian: [AGENTS](../../../AGENTS.md).

Polityka kanałów: [reply_policy.py](../../../oms/integrations/chatwoot/reply_policy.py). Informacja reply_info odzwierciedla atrybuty rozmowy, nie potwierdza uruchomienia workera.
