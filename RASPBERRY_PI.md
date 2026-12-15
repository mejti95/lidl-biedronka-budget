# Wdrożenie Budżetu Domowego na Raspberry Pi (Docker)

Ta instrukcja prowadzi krok po kroku od czystej karty SD do działającego serwera domowego na Raspberry Pi, gotowego również do hostowania kolejnych aplikacji.

---

## Krok 1: Przygotowanie karty SD (bez monitora i klawiatury)

1. Na komputerze zainstaluj/otwórz **Raspberry Pi Imager** (`rpi-imager`).
2. Wybierz:
   - **Urządzenie:** swój model Raspberry Pi (np. Pi 4 / Pi 5 / Pi 3B+).
   - **System operacyjny:** **Raspberry Pi OS Lite (64-bit)** *(wersja bez pulpitu zużywa ~150 MB RAM, idealna pod serwer Docker)*.
   - **Pamięć masowa:** Twoja karta SD.
3. Kliknij **Dalej** → **Edytuj ustawienia (OS Customisation)** i ustaw:
   - **Nazwa hosta:** np. `raspberrypi` *(będzie dostępna jako `raspberrypi.local`)*
   - **Nazwa użytkownika i hasło:** np. `pi` + Twoje hasło
   - **Sieć Wi-Fi:** nazwa sieci i hasło *(chyba że podłączasz kablem Ethernet — kabel jest najbardziej stabilny)*
   - **Strefa czasowa:** `Europe/Warsaw`
   - Zakładka **Usługi (Services):** zaznacz **Włącz SSH** (użyj hasła lub dodaj swój klucz z `~/.ssh/id_ed25519.pub`).
4. Zapisz obraz na kartę SD, włóż kartę do Raspberry Pi i podłącz zasilanie.
5. Po ok. 1–2 minutach sprawdź połączenie z tego komputera:
   ```bash
   ssh pi@raspberrypi.local
   ```
   *(Jeśli `raspberrypi.local` nie odpowiada, sprawdź adres IP maliny w panelu swojego routera, np. `ssh mati@192.168.1.50`.)*

---

## Krok 2: Wdrożenie aplikacji jednym poleceniem

Z tego komputera uruchom przygotowany skrypt wdrożeniowy:

```bash
./deploy-pi.sh pi@raspberrypi.local
```

Co zrobi ten skrypt automatycznie:
1. Zainstaluje **Docker** i **Docker Compose** na Raspberry Pi (jeśli jeszcze ich nie ma).
2. Utworzy porządną strukturę `~/apps/budget/` (łatwo potem dodawać kolejne aplikacje jako `~/apps/kolejna-apka/`).
3. Skopiuje kod aplikacji, `Dockerfile`, `docker-compose.yml` oraz **całą Twoją obecną bazę `budget.db`** (wszystkie wyciągi Pekao, CSV, 273 paragony z 2026 r. oraz zapisane sesje Lidl Plus i Moja Biedronka) wraz z plikami PDF/CSV.
4. Zbuduje lekki obraz ARM64 i uruchomi kontener z automatycznym restartem (`restart: unless-stopped`).

Po zakończeniu otwórz w przeglądarce na telefonie lub komputerze w sieci domowej:
**`http://raspberrypi.local:8000`** (lub `http://<IP-RASPBERRY>:8000`).

---

## Codzienna praca na Raspberry Pi

- **Auto-synchronizacja paragonów:** aplikacja codziennie o **07:15** sama pobiera nowe paragony z Lidl Plus i Moja Biedronka (możesz zmienić godzinę zmienną `AUTO_SYNC_HOUR` w `docker-compose.yml`).
- **Dodawanie nowych wyciągów Pekao:** wrzucasz nowy PDF prosto przez stronę w przeglądarce (**Import i Wyciągi** — przeciągnij i upuść).
- **Gdy sesja Moja Biedronka wygaśnie po kilku tygodniach:** na komputerze zaloguj się na `moja.biedronka.pl/panel/paragons`, skopiuj nagłówek `Cookie` z DevTools (F12 → Sieć) i wklej w zakładce **Lidl & Biedronka → Odśwież sesję zdalnie**.
- **Aktualizacja aplikacji po zmianach:** uruchom ponownie `./deploy-pi.sh pi@raspberrypi.local` *(lub jeśli nie chcesz nadpisywać bazy `budget.db` na Pi, skopiuj sam kod i zrób `docker compose up -d --build`)*.

---

## Hostowanie wielu aplikacji na jednym Raspberry Pi

Najwygodniejsza struktura na Raspberry Pi:

```text
~/apps/
├── budget/          # Port 8000 (docker-compose.yml)
├── homeassistant/   # Port 8123
├── caddy/           # Opcjonalny reverse proxy (budzet.home -> :8000 itd.)
└── ...
```

Każdą aplikację trzymasz w osobnym folderze z własnym `docker-compose.yml` na innym porcie (albo spinasz je jedną wspólną siecią Docker `proxy` z **Caddy** / **Nginx Proxy Manager**, żeby mieć ładne adresy bez numerów portów).

### Przydatne komendy na Raspberry Pi:
```bash
cd ~/apps/budget
docker compose ps          # status kontenera
docker compose logs -f     # podgląd logów (w tym auto-synchronizacji)
docker compose restart     # restart aplikacji
```
