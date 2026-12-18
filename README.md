# RADAR MCP

Samodzielny serwer MCP do monitorowania Radaru i zarządzania klientami,
harmonogramami oraz workerami. Całość uruchamia się przez `app.py`.

Serwer udostępnia 19 narzędzi Radaru. Opcjonalnie można włączyć dodatkowe
narzędzie dodające konwersację do skrzynki LeadProgress.

```text
Loader → python app.py (stdio) → HTTP API FBAI
                              → API LeadProgress (opcjonalne konwersacje)
```

RADAR MCP korzysta z HTTP API backendu. Nie wymaga innego serwera MCP ani
bezpośredniego dostępu do bazy FBAI.

## Instalacja

Wymagany Python 3.12 lub nowszy. W katalogu projektu wykonaj:

```bash
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
```

Na Windows użyj `venv\Scripts\python.exe` zamiast `venv/bin/python`.

## Konfiguracja loadera

Loader odczytuje pola z `.env.example`. Aby używać `send_pcuse_prompt`, ustaw
`FBAI_ADMIN_PASSWORD` (hasło logowania administratora) oraz
`PCUSE_ADMIN_PASSWORD` (hasło potwierdzające operacje administracyjne) w
środowisku procesu MCP. To dwa osobne poświadczenia; wpisz je bezpośrednio w
konfiguracji usługi, nigdy jako argument narzędzia.

Loader uruchamia komendę `python app.py`
i komunikuje się z procesem przez **stdio** (stdin/stdout). Jeśli loader
udostępnia MCP pod URL-em, ten adres i uwierzytelnianie połączenia ustawia loader.
RADAR MCP nie uruchamia własnego serwera HTTP i nie otwiera portu.

| Zmienna | Wymagana | Znaczenie |
| --- | --- | --- |
| `RADAR_API_URL` | Tak; ma wartość domyślną | Adres backendu Radaru, np. `https://facebook.leadprogressai.app`, bez ścieżki |
| `RADAR_API_TOKEN` | Tak | Token HTTP API backendu FBAI, minimum 32 znaki ASCII bez spacji |
| `RADAR_MCP_ALLOW_WRITES` | Nie; domyślnie `0` | `1` udostępnia administrację i opcjonalne dodawanie konwersacji |
| `FBAI_BASE_URL` | Nie; domyślnie `RADAR_API_URL` | Bazowy adres API FBAI używany przez `send_pcuse_prompt` |
| `FBAI_ADMIN_PASSWORD` | Wymagana dla `send_pcuse_prompt` | Hasło logowania konta administratora FBAI (`admin`) |
| `PCUSE_ADMIN_PASSWORD` | Wymagana dla `send_pcuse_prompt` | Hasło potwierdzające operację (`X-Admin-Password` w FBAI) |
| `CRM_BASE_URL` | Nie | Domyślnie `https://leadprogressai.app` |
| `CRM_INTEGRATION_API_KEY` | Nie | Istniejący klucz integracyjny LeadProgress; pusty ukrywa narzędzie konwersacji |

`RADAR_API_URL` jest adresem usługi, z której narzędzia pobierają dane.
Nie jest adresem tego MCP. Nie konfigurujesz `PUBLIC_ORIGIN`,
`RADAR_MCP_HOST`, `RADAR_MCP_PORT` ani `RADAR_MCP_TOKEN`.

Wygeneruj token API Radaru:

```bash
openssl rand -hex 32
```

Wpisz go jako `RADAR_API_TOKEN` w konfiguracji loadera oraz w `.env.server`
backendu FBAI. Dla administracji ustaw tam również:

```dotenv
RADAR_API_ALLOW_WRITES=1
```

Backend musi mieć wdrożony moduł `fbai.radar_api`. Po zmianie konfiguracji
zrestartuj backend. Klucz CRM pochodzi z konfiguracji integracji LeadProgress;
nie jest losowym tokenem generowanym dla Radaru.

## Uruchomienie lokalne

Przy pierwszej instalacji:

```bash
cp .env.example .env
```

Uzupełnij `.env`, a następnie uruchom:

```bash
venv/bin/python app.py
```

Proces czeka na komunikaty MCP na stdin. Brak strony WWW lub komunikatu
o nasłuchującym porcie jest prawidłowy. Wszystkie narzędzia obsługuje jeden proces.
Stdout służy wyłącznie protokołowi MCP; logi trafiają na stderr.

Plik `.env` jest ładowany z katalogu projektu obok `app.py`, niezależnie od
katalogu roboczego loadera. Zmienne środowiskowe mają pierwszeństwo. Można wskazać
inny plik przez opcjonalne `RADAR_MCP_ENV_FILE`; ścieżka względna tej zmiennej
jest liczona od katalogu roboczego procesu. Zmiana `.env` wymaga restartu MCP.
Nie zapisuj `.env` w Git.

## Podłączenie klienta MCP

Jeśli loader pyta o komendę i argumenty, podaj interpreter z zainstalowanymi
zależnościami oraz ścieżkę do `app.py`. Przykład lokalny (dopasuj ścieżki):

```json
{
  "mcpServers": {
    "radar": {
      "command": "/home/adrian/progresja/RADAR_MCP/venv/bin/python",
      "args": ["/home/adrian/progresja/RADAR_MCP/app.py"]
    }
  }
}
```

W kontenerze zarządzanym przez loader użyj ścieżek z tego kontenera, np. komendy
`python` i argumentu `/app/app.py`, jeśli loader umieszcza projekt w `/app`.
Nie wpisuj lokalnej ścieżki z hosta do konfiguracji procesu w kontenerze.

Po podłączeniu pobierz listę narzędzi. Wywołanie `radar_workers` z `limit=5`
sprawdza dodatkowo dostęp do API Radaru. Domyślnie dostępnych jest osiem narzędzi,
po włączeniu administracji 19, a po dodaniu klucza CRM 20.

## Narzędzia Radaru

Monitoring jest dostępny domyślnie:

| Narzędzie | Zastosowanie |
| --- | --- |
| `radar_overview` | Przegląd workerów, heartbeatów i dzisiejszych wyników |
| `radar_clients_statistics` | Statystyki klientów za dziś oraz ostatnie 7 i 30 dni |
| `radar_workers` | Stan workerów, czynności i liczniki |
| `radar_worker_status` | Szczegóły jednego workera |
| `radar_client_results` | Wyniki klienta z wybranego okresu |
| `radar_client_sent_emails` | Paczki e-mail zaakceptowane przez dostawcę |
| `radar_recent_errors` | Kody ostatnich błędów |
| `radar_session_timeline` | Zdarzenia i próby uruchomienia sesji |

Administracja wymaga włączonego zapisu w MCP i API backendu:

| Narzędzie | Zastosowanie |
| --- | --- |
| `radar_clients` | Lista klientów |
| `radar_client_settings` | Ustawienia klienta |
| `radar_create_client` | Utworzenie klienta |
| `radar_edit_client` | Zmiana wskazanych ustawień |
| `radar_prepare_client_deletion` | Podgląd usunięcia i token potwierdzenia |
| `radar_delete_client` | Usunięcie po potwierdzeniu |
| `radar_worker_schedule` | Odczyt kolejki i rewizji |
| `radar_save_worker_schedule` | Zapis całej kolejki z kontrolą rewizji |
| `radar_set_worker_hours` | Ustawienie godzin pracy i przerw |
| `radar_start_worker` | Włączenie istniejącej kolejki |
| `radar_stop_worker` | Wyłączenie kolejki, opcjonalnie zatrzymanie aktywnej pracy |
| `send_pcuse_prompt` | Wysłanie surowego promptu UTF-8 do `POST /api/v1/pcuse` |

`send_pcuse_prompt` loguje się jako administrator FBAI, pobiera CSRF z
`/api/v1/auth/me` i wysyła prompt jako `text/plain; charset=utf-8` z hasłem
potwierdzającym w nagłówku `X-Admin-Password`. Przy timeoutcie lub błędzie
połączenia podczas zapisu MCP nie ponawia żądania; sprawdź stan PCUse przed
ponownym wysłaniem. Narzędzie jest udostępniane, gdy `RADAR_MCP_ALLOW_WRITES=1`.

Przykładowe wejście narzędzia MCP:

```json
{"prompt":"Otwórz wskazaną aplikację i wykonaj polecenie testowe."}
```

Start kolejki nie uruchamia aplikacji desktopowej ani nie loguje do Facebooka.
Zapis harmonogramu zastępuje całą kolejkę i wymaga aktualnej rewizji.
Godziny pracy dotyczą strefy `Europe/Warsaw`.

Usunięcie klienta wymaga pokazania ostrzeżenia i wpisania dokładnego ID przez
człowieka w kolejnej odpowiedzi. Token jest jednorazowy i ważny 10 minut.
Przechowuje go proces HTTP API: restart backendu go unieważnia, a przygotowanie
i usunięcie muszą trafić do tej samej instancji procesu API.

Brak danych oznacza `null`, nie zero. Uwzględniaj paginację i oznaczenia
niepełnych wyników. Akceptacja paczki przez dostawcę poczty nie potwierdza
jej dostarczenia do odbiorcy.

## Opcjonalne dodawanie konwersacji

`radar_send_crm_message` pojawia się po ustawieniu `RADAR_MCP_ALLOW_WRITES=1`
i klucza `CRM_INTEGRATION_API_KEY`. Wywołuje bezpośrednio endpoint LeadProgress
`POST /api/integrations/conversations`.

```json
{
  "mailbox_user_id": 42,
  "sender_email": "contact@example.com",
  "subject": "Zapytanie o współpracę",
  "body": "Treść wiadomości do zapisania w CRM",
  "phone_only": false,
  "source_id": "facebook:manual:example-001"
}
```

Dla trybu **ZADZWOŃ** podaj `"phone_only": true`, `"sender_email": ""` oraz numer
w osobnym polu `phone`. Przykład (dane fikcyjne):

```json
{
  "mailbox_user_id": 311,
  "sender_email": "",
  "phone": "+48 123 456 789",
  "phone_only": true,
  "subject": "Kontakt telefoniczny",
  "body": "Lead do kontaktu telefonicznego"
}
```

POST jest formularzem `application/x-www-form-urlencoded` z pustym
`email_address`, numerem w `phone` i `phone_only=1`.
Pominięcie parametru lub `false` zachowuje dotychczasowe `phone_only=0`.

To przykładowe dane. `mailbox_user_id` to ID użytkownika/skrzynki LeadProgress,
a nie klienta Radaru. Agent może dodawać konwersacje w ramach zleconego zadania
bez osobnego potwierdzenia każdej wiadomości. Parametr `confirmed` został usunięty.
Po aktualizacji zrestartuj MCP i odśwież listę narzędzi w kliencie.
Klient MCP może niezależnie wymagać zgody na zapis; takie potwierdzenia konfiguruje się w kliencie.

Narzędzie zapisuje konwersację przychodzącą do CRM; nie wysyła odpowiedzi przez
SMTP. W trybie e-mail zwraca `conversation_id` i `thread_id`; w trybie
ZADZWOŃ zwraca `phone_lead_id`. Oba tryby zwracają `created` i `source_id`.
HTTP 201 oznacza nowy zapis (`created=true`), a HTTP 200 istniejący wpis
(`created=false`). ZADZWOŃ zapisuje kontakt telefoniczny, bez tworzenia wątku e-mail.
Po niepewnym wyniku, np. timeoutcie, sprawdź stan w CRM przed ponowieniem
i zachowaj tę samą treść oraz `source_id`. Serwer nie ponawia zapisów automatycznie.

## Rozwiązywanie problemów

| Objaw | Co sprawdzić |
| --- | --- |
| Błąd przy starcie | Token API, adresy usług, zależności i logi stderr loadera |
| HTTP 401 od API Radaru | Zgodność `RADAR_API_TOKEN` po obu stronach |
| HTTP 403 przy administracji | Obie flagi zapisu: w MCP i backendzie |
| HTTP 404/405 lub HTML z API | Wdrożenie `fbai.radar_api` oraz właściwy routing |
| HTTP 503 z API | Konfiguracja tokenu i stan backendu/bazy |
| Tylko osiem narzędzi | Flaga zapisu lub nieodświeżona lista narzędzi w kliencie |
| Brak narzędzia konwersacji | Klucz CRM i flaga zapisu |
| Timeout po zapisie | Rzeczywisty stan operacji przed ponowieniem |

## Pliki projektu

```text
app.py                 Uruchomienie całego serwera
requirements.txt       Zależności aplikacji
README.md              Instalacja i obsługa
.env.example           Pola konfiguracji dla loadera
.env                   Twoja lokalna konfiguracja, poza Git
radar_mcp/
  __init__.py
  server.py            Narzędzia MCP i transport stdio
  config.py            Konfiguracja i walidacja
  api.py               Klient HTTP API Radaru
  crm.py               Opcjonalny zapis konwersacji
```
