# Loty do Los Angeles

Najtańsze loty z Polski do LA, wrzesień 2027, 2–3 tygodnie, 2–8 osób.

**Strona:** https://remikwyrostek.github.io/loty-la/

- `aktualizuj.py` co 2 godziny (Google raz dziennie) pobiera ceny z Kiwi.com i Google Flights (SerpApi, klucz w sekrecie `SERPAPI_KEY`) i zapisuje je w `site/data.json`. Uruchamia go GitHub Actions.
- Ręczne odświeżenie: zakładka **Actions** → **Aktualizuj ceny** → **Run workflow**.
- Daty, miasta i długość pobytu zmienisz na początku pliku `aktualizuj.py`.
- Jeśli ceny się nie pobiorą, strona pokazuje poprzednie z datą sprawdzenia, a uruchomienie w Actions kończy się błędem.
