# Budżet Domowy — Finanse, Paragony Lidl & Biedronka, Raty

Lokalna aplikacja webowa (React + TypeScript + FastAPI + SQLite) do analizy domowego budżetu, wyciągów kartowych **Bank Pekao**, miesięcznych rachunków i rat z pliku CSV oraz **automatycznego pobierania e-paragonów z Lidl Plus i Moja Biedronka**.

**100% prywatności:** aplikacja działa wyłącznie lokalnie na Twoim komputerze lub Raspberry Pi. Nie korzysta z żadnych zewnętrznych serwerów pośredniczących — łączy się bezpośrednio z oficjalnymi domenami `accounts.lidl.com`, `tickets.lidlplus.com` oraz `moja.biedronka.pl`, a wszystkie dane i tokeny trzyma tylko w lokalnej bazie SQLite.

---

## Funkcje

- **Lidl Plus — bezpośrednie API (OAuth2 PKCE):**
  - Pobiera pełne paragony z listą produktów, ilościami, cenami jednostkowymi, rabatami `Lidl Plus voucher` i kaucjami PET.
- **Moja Biedronka — e-Paragony JPK:**
  - Lokalne okno logowania Chromium (przechodzisz Turnstile + kod SMS ręcznie na oficjalnej stronie `moja.biedronka.pl`), po czym aplikacja pobiera oficjalne podpisane e-paragony JSON (`JPK_KASA_PARAGON_v2-0`) z pełną listą produktów i rabatów.
  - Obsługa ręcznego importu e-paragonów PDF/JSON (drag & drop lub folder `paragony/`).
- **Dashboard Produktów i Zakupów:**
  - Podział na **cały rok** lub **dowolny miesiąc** (kliknięcie słupka miesiąca filtruje cały widok).
  - Porównanie **Lidl vs Biedronka**, suma rabatów, średni koszyk, podział na kategorie spożywcze (Nabiał, Warzywa i Owoce, Pieczywo, Mięso/Ryby, Napoje, Słodycze, Chemia…).
  - Wyszukiwarka pojedynczych produktów + wykres **miesięcznych wydatków** oraz **historii ceny jednostkowej** każdego produktu.
- **Wyciągi z karty (Bank Pekao PDF):**
  - Automatyczny parser PDF z weryfikacją sumy co do grosza, automatyczną kategoryzacją, regułami i automatycznym parowaniem paragonów Lidl/Biedronka z transakcjami z karty.
- **Budżet, Rachunki stałe i Harmonogram Rat (CSV):**
  - Edytowalna tabela roczna, wykres spadku obciążenia ratami w kolejnych miesiącach oraz porównanie **Plan vs Rzeczywistość**.
- **Przychody i Portfel Inwestycji:**
  - Śledzenie miesięcznych przychodów, inwestycji (ETF, Obligacje, IKE/IKZE, Akcje, Krypto, Gotówka), wpłat i alokacji.
- **Auto-synchronizacja dzienna + gotowy Docker na Raspberry Pi.**

---

## Szybkie uruchomienie (Linux / macOS)

### Wymagania
- `python3` + [`uv`](https://docs.astral.sh/uv/)
- `node` + `npm`
- `poppler-utils` (`pdftotext` — do parsowania wyciągów PDF)
- opcjonalnie `chromium` (do okna logowania Moja Biedronka na komputerze z pulpitem)

### Instalacja i start
```bash
git clone https://github.com/mejti95/lidl-biedronka-budget.git
cd lidl-biedronka-budget

# 1. Zależności backendu
cd app/backend
uv sync
cd ../..

# 2. Build frontendu
cd app/frontend
npm install
npm run build
cd ../..

# 3. Uruchomienie aplikacji
./start.sh
```
Otwórz w przeglądarce: **`http://127.0.0.1:8000`**

---

## Uruchomienie przez Docker / Raspberry Pi

```bash
docker compose up -d --build
```
Aplikacja będzie dostępna pod **`http://localhost:8000`** (lub `http://<IP-RASPBERRY>:8000`).  
Pełna instrukcja konfiguracji od zera na Raspberry Pi znajduje się w pliku [`RASPBERRY_PI.md`](RASPBERRY_PI.md).

---

## Jak podłączyć Lidl Plus i Moja Biedronka

1. **Lidl Plus:**
   - Wejdź w **Lidl & Biedronka → Połączenia i Import**.
   - Kliknij **Generuj link OAuth2**, zaloguj się na oficjalnej stronie `accounts.lidl.com`, a po przekierowaniu na `com.lidlplus.app://callback?code=...` wklej ten adres w aplikacji (na Linuxie możesz też zarejestrować lokalny handler URI dla `com.lidlplus.app://`).
   - Kliknij **Synchronizuj paragony Lidl**.
2. **Moja Biedronka:**
   - Kliknij **Otwórz okno logowania Moja Biedronka** (otwiera lokalne okno Chromium na `moja.biedronka.pl`).
   - Zaloguj się na swoje konto (Turnstile + SMS) — po zalogowaniu aplikacja sama pobierze e-paragony JPK i zapisze sesję lokalnie do kolejnych synchronizacji jednym kliknięciem.
   - *(Na serwerze bez ekranu, np. Raspberry Pi, możesz wkleić nagłówek `Cookie` z przeglądarki w sekcji „Odśwież sesję zdalnie” lub wrzucić pobrane e-paragony JSON/PDF metodą przeciągnij i upuść.)*

## Format pliku CSV budżetu (opcjonalny)

Możesz wgrać własny plik `.csv` z rocznym planem rachunków i rat w formacie tabeli miesięcznej:
```csv
2026,styczeń,luty,marzec,kwiecień,maj,czerwiec,lipiec,sierpień,wrzesień,październik,listopad,grudzień
Internet,99,99,99,99,99,99,99,99,99,99,99,99
Rata sprzęt,250,250,250,250,250,250,,,,,,
Prąd,450,,450,,450,,450,,450,,450,
```
