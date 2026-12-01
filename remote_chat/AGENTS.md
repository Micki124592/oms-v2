# Zdalny czat — uzupełnienie lokalne
- Wejście: `start.ps1` → `app.py`; protokół Codex w `client.py`, zasady zgód w `policy.py`.
- [README](README.md) zawiera środowisko i tunel; czytaj sekcję dotyczącą zadania.
- Testy są lokalnie w `tests/`: `python -m pytest remote_chat/tests -q` z katalogu OMS.
- Zachowaj rozdział autoryzacji panelu, sesji ChatGPT i zgód na działania marketplace.
- Nie poszerzaj automatycznych zgód przy naprawie samego UI/protokołu.
- Stan/logi są w `data/remote-chat/` projektu; nie podawaj ich jako plików statycznych.
- Nie zmieniaj ani nie restartuj współdzielonego tunelu przy samej aktualizacji dokumentacji.
