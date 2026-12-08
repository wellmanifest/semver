# Standard: Semantyczne Wersjonowanie i Potoki CI/CD dla Systemów Embedded & Heterogeneous Fleets

Standard formalizuje zasady wersjonowania semantycznego (SemVer 2.0.0), budowania weryfikowalnych tożsamości binarnych oraz wieloetapowych potoków CI/CD dla heterogenicznych systemów rozproszonych łączących komputery brzegowe (np. Raspberry Pi 5 z systemem Linux, środowiskiem kontenerowym i backendem OQL) oraz mikrokontrolery sterujące (np. M5Stack CoreS3 / ESP32-S3 z dedykowanym firmware w C/ESP-IDF).

---

## 1. Wyzwanie architektoniczne: Dlaczego tradycyjny SemVer nie wystarcza w IoT?

W tradycyjnym oprogramowaniu chmurowym SemVer określa wyłącznie zgodność publicznego API biblioteki lub mikroserwisu. W systemach wbudowanych zmiana dotyka wielu niezależnych warstw:
1. **Fizyczna warstwa sprzętowa (Hardware/PCB)**: linie GPIO, magistrale I2C/SPI, poziomy napięć, ograniczenia prądowe sterowników.
2. **Warstwa układowa mikrokontrolera (MCU Firmware)**: pamięć Flash, mapa partycji OTA (A/B dual-bank), pamięć nieulotna NVS, determinizm czasowy pętli sterowania FreeRTOS.
3. **Warstwa protokołu magistralowego / OQL**: definicja kontraktów sygnałów, rejestrów, stanów bezpiecznych (`safe-state`).
4. **Warstwa hosta brzegowego (Edge Host / Linux)**: usługi systemd, kontenery Docker/Podman, interfejsy HTTP/WebSocket API v3, reverse-proxy.
5. **Warstwa platformy/floty (Fleet Management)**: orkiestracja węzłów DisplayNet, StackNet, telemetry and compliance audit.

Wiązanie pojedynczej liczby wersji (np. `v1.2.0`) z całym heterogenicznym systemem prowadzi do dekalibracji, awarii flashowania lub uszkodzenia mechaniki (np. próba wysterowania pompy DRI0050 przez port StackNet, który fizycznie jej nie posiada).

---

## 2. Podział ról i tożsamości wersji (Zasady `SEMVER-001` - `SEMVER-004`)

### 2.1. Separacja poziomów wersjonowania
- **Wersja Systemowa / Platformy (`system_version`)**: SemVer wydania nadrzędnego całej platformy (np. `1.1.60`).
- **Wersja Hosta Brzegowego (`host_version`)**: SemVer oprogramowania działającego na Raspberry Pi 5 (np. `c2004-displaynet v1.1.60`).
- **Wersja Firmware Mikrokontrolera (`mcu_firmware_version`)**: SemVer oprogramowania mikrokontrolera ESP32-S3 (np. `stacknet_controller v1.14.28`).
- **Wersja Kontraktu OQL / Hardware Schema (`schema_version`)**: wersja formalnego dialektu poleceń i rejestrów (np. `stacknet-runtime-v1`, revision 1).

### 2.2. Niezmienna tożsamość binarna (Immutable Binary Identity)
Zgodnie z regułą `SEMVER-002`, wersja SemVer firmware mikrokontrolera MUSI być trwale powiązana z kryptograficznymi skrótami:
- **`sha256`**: skrót SHA-256 surowego pliku `.bin` wprowadzanego do pamięci Flash.
- **`elf_sha256`**: unikalny 64-znakowy hash deskryptora `esp_app_desc_t` osadzony w binariach przez kompilator ESP-IDF.
- **`git_commit`**: pełny 40-znakowy hash rewizji źródłowej Git.
- **`build_identity`**: znacznik czystości drzewa roboczego (`clean` vs `dirty`).

---

## 3. Semantyka zmian SemVer dla systemów Embedded

| Typ zmiany | Warunek w Embedded / IoT | Przykłady z projektu RPi5 + M5Stack CoreS3 |
| :--- | :--- | :--- |
| **MAJOR** (`X.0.0`) | - Niekompatybilna zmiana pinoutu (GPIO).<br>- Zmiana tablicy partycji Flash (np. przesunięcie offsetu OTA).<br>- Usunięcie modułu peryferyjnego z firmware.<br>- Niezgodna zmiana kontraktu autoryzacji (MaskAuth).<br>- Zmiana struktury NVS unieważniająca kalibrację. | - Przeniesienie magistrali SPI W5500 na inne piny M-Bus.<br>- Zmiana rozmiaru partycji `ota_0` z 2MB na 3MB.<br>- Przejście z OQL v1 na OQL v2. |
| **MINOR** (`1.X.0`) | - Dodanie nowego sterownika peryferiów.<br>- Wprowadzenie obsługi nowego złącza (np. COMMU TTL).<br>- Dodanie nowych odczytów telemetrycznych ADC.<br>- Dodanie nowych wstecznie zgodnych kluczy konfiguracyjnych w NVS. | - Dodanie obsługi pompy DRI0050 na UART1 (piny COMMU GPIO43/44).<br>- Rozszerzenie obsługi banku ADC PaHUB2 ADS1110 o kanały 4-5.<br>- Dodanie nowego endpointu diagnostycznego `/api/v1/firmware/status`. |
| **PATCH** (`1.14.X`) | - Poprawka błędów w pętli regulacji PID.<br>- Strojenie filtrów cyfrowych na wejściach ADC.<br>- Optymalizacja timeoutów komunikacyjnych.<br>- Wprowadzenie pacingu transmisji SPI LAN (np. delay 15ms między pakietami).<br>- Naprawa warunków sprawdzania `idle()` przed OTA. | - Zmiana timeoutu proxy z 5.0s na 1.0s (`fast fallback`).<br>- Poprawka obsługi flagi `busy` silnika Tic T249.<br>- Usunięcie wycieku pamięci w asynchronicznym handlerze HTTP. |

---

## 4. Architektura potoku CI/CD dla systemów Heterogenicznych

```mermaid
flowchart TD
    subgraph CI["Potok CI (Continuous Integration)"]
        S1["1. Analiza statyczna: Clang-Tidy, Cppcheck, Ruff, ESLint"]
        S2["2. Dual-Build: Kontener RPi5 (ARM64) + Cross-kompilacja ESP-IDF (xtensa-esp32s3)"]
        S3["3. Ekstrakcja sum kontrolnych: bin SHA256 + ELF SHA256"]
        S4["4. Testy HIL w symulatorze Digital Twin: Mock I2C/SPI/UART + TestQL"]
        S1 --> S2 --> S3 --> S4
    end

    subgraph CD["Potok CD (Continuous Delivery & Safe Deployment)"]
        D1["5. Weryfikacja Preconditions: Odpytanie celu o Safe Idle Outputs (HTTP 409 guard)"]
        D2["6. Autoryzacja: Wygenerowanie tokenu capability MaskAuth ES256"]
        D3["7. Stream A/B LAN OTA: Zapis do partycji nieaktywnej z pacingiem SPI"]
        D4["8. Reboot do stanu Pending Verify"]
        D5{"9. Hardware Self-Test w oknie czasowym"}
        D6["10. esp_ota_mark_app_valid: Anulowanie rollbacku"]
        D7["Rollback: Automatyczny powrót do poprzedniej partycji przez Bootloader"]
        D8["11. Kwit audytowy floty (MaskFleet Compliance Receipt)"]

        D1 --> D2 --> D3 --> D4 --> D5
        D5 -- "Sukces (I2C/LAN/Sensory OK)" --> D6 --> D8
        D5 -- "Błąd/Panic/WDT/Timeout" --> D7
    end

    S4 --> D1
```

### Etap 1: Dual-Build i powiązanie tożsamości
Potok CI/CD nie może traktować mikrokontrolera jak kolejnego kontenera w chmurze. Build hosta (kontenery Docker/Podman dla architektury `linux/arm64` na Raspberry Pi 5) jest ściśle rozdzielony od procesu cross-kompilacji C (`idf.py build` z łańcuchem narzędzi `xtensa-esp32s3-elf-gcc`).
Kompilacja generuje deskryptor `app_desc` zawierający `elf_sha256`.

### Etap 2: Cyfrowy Bliźniak (Digital Twin / HIL)
Przed dopuszczeniem firmware do urządzeń fizycznych, artefakt binarny jest testowany w symulatorze cyfrowego bliźniaka:
- Symulacja magistrali I2C (AXP2101 PMIC, AW9523 ekspander, moduły M122 4In8Out).
- Weryfikacja odpowiedzi protokołu OQL i parsowania ramek UART.
- Wykluczenie wycieków pamięci na stercie FreeRTOS.

### Etap 3: Bezpieczny stan spoczynkowy (`Safe Idle Outputs Precondition`)
Zgodnie z regułą `SEMVER-012` oraz `OQL-018`:
Fizyczne wdrożenie nie może nastąpić, jeśli mikrokontroler wykonuje ruch mechaniczny lub zasila elementy wykonawcze.
Endpoint `/api/v1/firmware` weryfikuje warunek `idle()`:
```c
if (!idle()) {
    return reply(req, "409 Conflict", "stop motor, pump and valve outputs before updating");
}
```
Jeżeli silnik krokowy Tic T249 jest w ruchu (`motion.busy == true`), pompa DRI0050 tłoczy płyn (`pump.enabled == true`) lub zawory M122 są otwarte, kontroler natychmiast odrzuca żądanie kodem `HTTP 409 Conflict`.

### Etap 4: A/B Dual-Bank OTA ze stream pacingiem
- Aktualizacja zapisuje bajty wyłącznie na partycję rezerwową (jeśli aktywna jest `ota_0`, zapis trafia na `ota_1`).
- Nagłówek `If-Match: <current_elf_sha256>` chroni przed równoległym nadpisaniem przez inny proces.
- Kontroler Ethernet SPI (W5500 na module M136) wymaga pacingu ramek (np. 15 ms opóźnienia między blokami 4 KB), aby zapobiec przeciążeniu bufora SPI i zablokowaniu pętli sieciowej.

### Etap 5: Samo-weryfikacja i obrona przed ucegleniem (Self-Verification & Anti-Brick Rollback)
- Po zrestartowaniu urządzenia bootloader uruchamia nową partycję w trybie warunkowym (`ESP_OTA_IMG_PENDING_VERIFY`).
- Nowo uruchomiony firmware przeprowadza automatyczny test peryferiów:
  1. Sprawdzenie szyny zasilania AXP2101.
  2. Skanowanie adresów I2C (czy odpowiadają moduły M122, ekspander AW9523, zegar BM8563).
  3. Nawiązanie łączności sieciowej LAN M136.
- Jeśli testy zakończą się sukcesem, firmware wywołuje funkcję `esp_ota_mark_app_valid_cancel_rollback()`, trwale zatwierdzając partycję jako aktywną.
- Jeżeli wystąpi panika jądra, reset watchdog (WDT) lub upłynie 60 sekund bez potwierdzenia, sprzętowy mechanizm bootloadera automatycznie перезагруzi urządzenie do poprzedniej, w pełni sprawnej partycji.

---

## 5. Separacja operacji Git od wdrożeń fizycznych (`wellmanifest/merge`)

Zgodnie z regułą `SEMVER-018`:
> **Commit i scalenie na gałąź `main` w Git NIE jest równoznaczne z flashowaniem fizycznego sprzętu.**

1. `git merge origin/main` aktualizuje repozytorium kodu źródłowego i metadanych.
2. Deployment to odrębna, autoryzowana operacja operatorska lub orkiestrowana przez MaskFleet:
   - Wymaga ważnego tokenu capability MaskAuth ES256 (ważnego maksymalnie 300 s).
   - Generuje unikalny identyfikator korelacji `X-Correlation-ID`.
   - Podlega pełnemu zapisowi w audycie (`audit_trail`).

---

## 6. Manifest Wydania Heterogenicznego (`Embedded Release Manifest`)

Każde oficjalne wydanie systemu w architekturze RPi5 + M5Stack generuje zwalidowany plik manifestu w formacie JSON zgodny ze schematem [`schemas/embedded-release.schema.json`](../../schemas/embedded-release.schema.json):

```json
{
  "$schema": "https://wellmanifest.dev/schemas/semver/embedded-release/v1",
  "schema": "wellmanifest.semver/embedded-release/v1",
  "release_id": "rel-9b7e41ac",
  "system_version": "1.1.60",
  "target_platform": "c2004-heterogeneous-fleet",
  "created_at": "2026-10-13T06:20:00Z",
  "components": [
    {
      "component_id": "c2004-host-displaynet",
      "tier": "edge_host",
      "target_hardware": "Raspberry Pi 5 (ARM64)",
      "version": "1.1.60",
      "git_commit": "e21a9a7a65a1e0a09a3e4ebda039cab938d4f790",
      "binary_identity": {
        "sha256": "4a71b8e6f159a4358d7c2f6d2b31c9a0d8e4b7c61f2a3e5c9b7d8e1f4a3c2b1a"
      }
    },
    {
      "component_id": "stacknet-controller-firmware",
      "tier": "microcontroller_firmware",
      "target_hardware": "M5Stack CoreS3 (ESP32-S3)",
      "version": "1.14.28",
      "git_commit": "d2379bbf469d8115b2abdacbe0671908b2e659f7",
      "binary_identity": {
        "sha256": "2720c49d9858dbfeb591fc495524d08943023a9c0cbe9e2c8672671e3800b1d1",
        "elf_sha256": "686d8cf89341e235539941b22a3fb78ce233a3f5f823c1b1be60fb0a215ee7f2",
        "image_size_bytes": 1700176,
        "target_partition": "ota_0"
      }
    }
  ],
  "compatibility": {
    "min_host_version": "1.1.58",
    "min_mcu_firmware_version": "1.14.25",
    "oql_contract_version": "stacknet-runtime-v1",
    "nvs_migration_required": false
  },
  "pipeline_attestation": {
    "pipeline_id": "pipe-run-20261013-0544",
    "hil_simulation_passed": true,
    "safe_state_preconditions_verified": true,
    "dual_build_verified": true,
    "static_safety_analyzed": true
  }
}
```

---

## 7. Atomowe podbijanie wersji przy zmianach materialnych (`SEMVER-024` - `SEMVER-026`)

Zgodnie z regułą #23 standardu `wellmanifest/new-project` (*Require Material Delivery*), podbicie wersji i powiązane projekcje dołączają do swojego materialnego ticketa implementacyjnego zamiast tworzyć osobny PR wyłącznie pod wydanie.

1. **Atomowość nośników (`SEMVER-024`, `SEMVER-026`)**: Zmiana głównej wersji w `VERSION` musi iść w parze z aktualizacją zadeklarowanych nośników wtórnych (`pyproject.toml`, `package.json`, `Cargo.toml`, `__version__`, nagłówki C firmware) z wyłączeniem dynamicznych odwołań (np. `version = {file = "VERSION"}`) oraz niezależnie wersjonowanych submodułów Git.
2. **Wymuszenie przy zmianie materialnej (`SEMVER-025`)**: Każda gałąź/PR wprowadzająca zmianę w plikach objętych przez `material_paths` (lub poza listą `non_material_paths`) w `.governance/semver-policy.json` musi ściśle zwiększyć wartość SemVer względem bazy scalenia (`merge-base`). Równa wersja, cofnięcie wersji lub niepoprawny format SemVer zatrzymuje bramkę (`fail closed`).
3. **Deklaratywna polityka repozytorium**: Zasady dla danego repozytorium opisuje plik `.governance/semver-policy.json` walidowany wobec schematu [`schemas/bump-policy.schema.json`](../../schemas/bump-policy.schema.json) (bez uprawnień wykonawczych: `authority: "none"`, `effect_model: "read-only-conformance"`).
4. **Spójność workstreamów**: Repozytoria korzystające z `new-project.governance/v2` muszą przyznawać uprawnienia do pliku `VERSION` workstreamom realizującym zmiany materialne (np. `application`), aby `SEMVER-025` nie kolidowało z `GOV-WORKSTREAM-003`.
