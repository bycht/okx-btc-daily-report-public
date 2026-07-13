<div align="center">

# OKX BTC Daily Report

### *Verwandle den schreibgeschützten BTC-Kaufverlauf in einen geplanten, deduplizierten E-Mail-Bericht.*

<p>
  <a href="../../LICENSE"><img alt="Lizenz: MIT" src="https://img.shields.io/badge/License-MIT-EAB308.svg"></a>
  <a href="../../okx_btc_report.py"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-7C3AED?logo=python&logoColor=white"></a>
  <a href="../../template.yaml"><img alt="AWS SAM" src="https://img.shields.io/badge/AWS-SAM-F97316?logo=amazonaws&logoColor=white"></a>
  <a href="#tests"><img alt="Tests: unittest" src="https://img.shields.io/badge/tests-unittest-14B8A6"></a>
  <a href="https://github.com/okht/okx-btc-daily-report-public"><img alt="Sterne" src="https://img.shields.io/github/stars/okht/okx-btc-daily-report-public?style=social&cacheSeconds=300&v=1"></a>
</p>
<p>
  <a href="#safety-boundaries"><img alt="OKX-API-Modus" src="https://img.shields.io/badge/OKX_API-read--only-22C55E"></a>
  <a href="#report-content"><img alt="Gmail-Transport" src="https://img.shields.io/badge/Gmail-SMTP_%2B_IMAP-A855F7?logo=gmail&logoColor=white"></a>
  <a href="#languages"><img alt="Sprachen: 8" src="https://img.shields.io/badge/Languages-8-0EA5E9"></a>
  <a href="#safety-boundaries"><img alt="Öffentliche Automatisierung deaktiviert" src="https://img.shields.io/badge/public_Actions-disabled-EF4444"></a>
</p>

<br>

<table>
<tr><td align="left">

📊 &nbsp;Manuelles DCA-Tracking wird durch Ausführungen, Gebühren und Zeitfenster ungenau.<br>
🔁 &nbsp;Wiederholungsversuche können nach erfolgreicher E-Mail-Zustellung doppelte Berichte erzeugen.<br>
🔐 &nbsp;Serverlose Bereitstellung benötigt Secrets ohne langlebige AWS-Schlüssel.

</td></tr>
</table>

### ✨ Dieses Projekt liest unterstützte BTC-Spot-Ausführungen, berechnet den konfigurierbaren DCA-Fortschritt und sendet über Gmail einen Text- und HTML-Bericht.

Dieses öffentliche Repository ist eine inaktive Quellvorlage. Es enthält keine aktiven GitHub-Actions-Workflows, keine Bereitstellungsidentität, keine Kontozugangsdaten und keine gehostete Automatisierung. Die reale Ausführung gehört in ein privates Bereitstellungs-Repository.

**Zeitplaner → SQS → Lambda → schreibgeschützte OKX-Daten → deduplizierter Gmail-Bericht**

<br>

[✨ Highlights](#highlights) · [🗺 Ablauf](#workflow) · [📊 Bericht](#report-content) · [⚡ Schnellstart](#quick-start) · [🔐 Private Bereitstellung](#private-deployment-template) · [⚙️ Konfiguration](#configuration) · [🛡️ Sicherheit](#safety-boundaries) · [🧪 Tests](#tests) · [📌 Einschränkungen](#limitations) · [🌐 Sprachen](#languages)

<a id="languages"></a>

[**English**](../../README.md) · [**简体中文**](README_ZH.md) · [**Español**](README_ES.md) · [**Deutsch**](README_DE.md) · [**日本語**](README_JA.md) · [**Русский**](README_RU.md) · [**Português**](README_PT.md) · [**한국어**](README_KO.md)

</div>

---

<a id="highlights"></a>

## ✨ Highlights

| Fähigkeit | Funktionsweise | Nachweis |
| --- | --- | --- |
| **Schreibgeschützter Börsenzugriff** | Verwendet authentifizierte OKX-`GET`-Anfragen für Ausführungen und Guthaben sowie den öffentlichen BTC-USDT-Ticker. | `OkxClient.get()` in `okx_btc_report.py` |
| **Konfigurierbarer DCA-Plan** | Liest Startdatum und Tagesziel aus Umgebungsvariablen oder Bereitstellungsparametern. | `dca_plan_from_env()` |
| **Adaptive Zustellung** | Sendet beim ersten erkannten Kauf, erneut bei einem größeren BTC-Snapshot und abschließend einen Bericht ohne Kauf. | `process_record()` |
| **Abgleich bei Wiederholungsversuchen** | Erkennt mit deterministischen Berichtskopfzeilen und der Gmail-Suche E-Mails, die vor Abschluss des Statusschreibens zugestellt wurden. | `gmail_report_exists()` |
| **Eng begrenzte Bereinigung** | Die erste tägliche Prüfung kann ältere doppelte Projektberichte von gestern in den Gmail-Papierkorb verschieben. | `cleanup_yesterday_reports()` |
| **Inaktive Bereitstellungsbeispiele** | Betriebsbezogene Actions-Dateien liegen außerhalb von `.github/workflows` und werden in diesem öffentlichen Repository nie ausgeführt. | `examples/github-actions/` |

Die Geschäftslogik verwendet die Python-Standardbibliothek. AWS Lambda stellt `boto3` in seiner verwalteten Laufzeit bereit.

---

<a id="workflow"></a>

## 🗺 Ablauf

```mermaid
flowchart LR
    A([Zeitplan]) --> B[Warteschlange + Lambda] --> C[Secrets + Ausführungen lesen]
    C --> D{Senden?}
    D -->|ja| E[Erstellen + SMTP] --> F([Zugestellt])
    D -->|nein| G[Still / Abschluss]
    B --> H[CAS-Status]
    B -. Wiederholungsprüfung .-> I[IMAP-Abgleich] --> H
    F ~~~ Z[" "]
    H ~~~ Z

    style A fill:#FEF3C7,stroke:#F59E0B,stroke-width:2px,color:#000
    style B fill:#DBEAFE,stroke:#3B82F6,stroke-width:2px,color:#000
    style C fill:#EDE9FE,stroke:#8B5CF6,stroke-width:2px,color:#000
    style D fill:#FFFBEB,stroke:#F59E0B,color:#000
    style E fill:#DBEAFE,stroke:#3B82F6,stroke-width:2px,color:#000
    style F fill:#DCFCE7,stroke:#22C55E,stroke-width:2px,color:#000
    style G fill:#F8FAFC,stroke:#94A3B8,stroke-dasharray:4 3,color:#000
    style H fill:#F0FDF4,stroke:#22C55E,color:#000
    style I fill:#FEF2F2,stroke:#EF4444,color:#000
    style Z fill:transparent,stroke:transparent,color:#000,opacity:0,width:120px
```

Die standardmäßige SAM-Vorlage plant vier Prüfungen in `Asia/Shanghai`:

| Ortszeit | Verhalten, wenn noch kein Bericht vorhanden ist |
| --- | --- |
| `12:30` | Auf Käufe prüfen und doppelte Projektberichte von gestern bereinigen. |
| `17:00` | Auf einen ersten Kauf oder einen größeren BTC-Snapshot desselben Tages prüfen. |
| `21:30` | Die adaptive Prüfung wiederholen. |
| `23:59` | Einen letzten Bericht senden, wenn der Tag weiterhin keinen Kauf und keinen Bericht aufweist. |

Wiederholte Ausführungen mit demselben Snapshot bleiben still.

---

<a id="report-content"></a>

## 📊 Berichtsinhalt

Jeder Bericht enthält:

- die heutigen BTC-Ausgaben, die erhaltene BTC-Menge und den durchschnittlichen Kaufpreis;
- rollierende Zusammenfassungen für 7 und 30 Tage;
- kumulierte Ergebnisse ab dem konfigurierten DCA-Startdatum;
- Gewinn oder Verlust, berechnet anhand des aktuellen BTC-USDT-Tickers;
- geplante Ausgaben, tatsächliche Ausgaben und die DCA-Differenz;
- erkannte Stablecoin-Guthaben aus Handels- und Finanzierungskonten.

Unterstützte Spot-Instrumente sind `BTC-USD`, `BTC-USDT` und `BTC-USDC`. In Stablecoins gezahlte Gebühren erhöhen die Ausgaben, in BTC gezahlte Gebühren verringern die erhaltene BTC-Menge.

Der Bericht lässt den gesamten BTC-Bestand, den durchschnittlichen Einstiegspreis des Portfolios, Earn-Guthaben, Swaps, Convert-Transaktionen und BTC-Paare ohne Stablecoin bewusst aus.

---

<a id="quick-start"></a>

## ⚡ Schnellstart

### Voraussetzungen

- Python 3.12
- ein OKX-API-Schlüssel ausschließlich mit Leseberechtigung
- ein Gmail-Konto mit Bestätigung in zwei Schritten und App-Passwort
- außerhalb des Repositorys bereitgestellte Umgebungsvariablen

Für die lokale Ausführung ist keine Paketinstallation erforderlich.

### Lokalen Probelauf konfigurieren

PowerShell-Beispiel:

```powershell
$env:OKX_API_KEY="<read-only-api-key>"
$env:OKX_API_SECRET="<api-secret>"
$env:OKX_API_PASSPHRASE="<api-passphrase>"

$env:GMAIL_USER="sender@example.com"
$env:GMAIL_APP_PASSWORD="<gmail-app-password>"
$env:REPORT_RECIPIENT="recipient@example.com"

$env:DCA_START_DATE = Read-Host "DCA start date (YYYY-MM-DD)"
$env:DCA_DAILY_AMOUNT = Read-Host "Positive daily target"

python .\okx_btc_report.py --dry-run
```

`--dry-run` kontaktiert weiterhin OKX und gibt den erzeugten HTML-Bericht im Terminal aus. Es stellt keine Verbindung zu Gmail her. Behandle die Terminalausgabe als Finanzdaten.

Führe den Befehl ohne `--dry-run` aus, um die E-Mail zu senden.

---

<a id="private-deployment-template"></a>

## 🔐 Vorlage für private Bereitstellung

Der beispielhafte Bereitstellungspfad verwendet AWS SAM, EventBridge Scheduler, SQS, Lambda, DynamoDB, SSM Parameter Store, SNS, CloudWatch und optional ein AWS Budget.

Dieses öffentliche Repository enthält bewusst kein Verzeichnis `.github/workflows`. Die Dateien unter `examples/github-actions/` sind inaktives Referenzmaterial. Kopiere und prüfe sie ausschließlich in einem privaten Bereitstellungs-Repository, das die echten Secrets, Variablen und die AWS-Vertrauensbeziehung verwaltet.

### 1. Bereitstellungsidentität einrichten

Stelle `infra/bootstrap.yaml` einmal aus dem privaten Bereitstellungs-Repository bereit und gib die Identität dieses privaten Repositorys ausdrücklich an:

```bash
aws cloudformation deploy \
  --template-file infra/bootstrap.yaml \
  --stack-name okx-btc-daily-report-bootstrap \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    GitHubOwner="<github-owner>" \
    GitHubRepository="<private-deployment-repository>" \
    GitHubBranch="main"
```

Die Vorlage beschränkt das OIDC-Vertrauenssubjekt auf diesen Eigentümer, dieses Repository und diesen Branch.

Ein AWS-Konto kann für dieselbe Provider-URL nur einen GitHub-Actions-OIDC-Provider besitzen. Verwende einen vorhandenen Provider erneut oder passe die Bootstrap-Vorlage an, falls in deinem Konto bereits einer vorhanden ist.

### 2. Variablen des privaten Repositorys konfigurieren

| Variable | Zweck |
| --- | --- |
| `AWS_REGION` | Von der Anwendungs-Stack verwendete Region. Die mitgelieferten Vorlagen sind auf Singapur ausgerichtet. |
| `AWS_DEPLOY_ROLE_ARN` | Von der Bootstrap-Stack zurückgegebene OIDC-Bereitstellungsrolle. |
| `AWS_CLOUDFORMATION_ROLE_ARN` | Von der Bootstrap-Stack zurückgegebene CloudFormation-Ausführungsrolle. |
| `AWS_ARTIFACT_BUCKET` | Von der Bootstrap-Stack zurückgegebener verschlüsselter Artefakt-Bucket. |
| `MONTHLY_BUDGET_AMOUNT` | Positives monatliches Budget in USD. |
| `ACTUAL_THRESHOLD_PERCENT` | Schwellenwert für tatsächliche Kosten von `0` bis `100` Prozent. |
| `FORECAST_THRESHOLD_AMOUNT` | Positiver Schwellenwert für prognostizierte Kosten in USD. |

### 3. Secrets des privaten Repositorys konfigurieren

| Secret | Zweck |
| --- | --- |
| `OKX_API_KEY` | Schreibgeschützter OKX-API-Schlüssel. |
| `OKX_API_SECRET` | OKX-API-Secret. |
| `OKX_API_PASSPHRASE` | OKX-API-Passphrase. |
| `GMAIL_USER` | Gmail-Absenderadresse. |
| `GMAIL_APP_PASSWORD` | Gmail-App-Passwort. |
| `REPORT_RECIPIENT` | Empfänger für Bericht und Benachrichtigungen. |
| `DCA_START_DATE` | DCA-Startdatum im Format `YYYY-MM-DD`. |
| `DCA_DAILY_AMOUNT` | Positives dezimales Tagesziel. |

Der beispielhafte Bereitstellungs-Workflow schreibt Börsen- und Gmail-Zugangsdaten in SSM-`SecureString`-Parameter. DCA-Einstellungen und Empfänger werden ohne im Quellcode gespeicherte Werte an CloudFormation übergeben.

### 4. Nur im privaten Repository aktivieren

Kopiere die geprüften Beispieldateien in das Verzeichnis `.github/workflows/` des privaten Repositorys und starte anschließend `Deploy AWS BTC Report` manuell. Die Jobs führen die Unit-Test-Suite aus, validieren und bauen die SAM-Anwendung, übernehmen die AWS-Rolle über OIDC, synchronisieren verschlüsselte Parameter und stellen die Anwendungs- sowie Budget-Stacks bereit.

---

<a id="configuration"></a>

## ⚙️ Konfiguration

### Laufzeitumgebung

| Name | Erforderlich für | Hinweise |
| --- | --- | --- |
| `OKX_API_KEY` | alle Ausführungen | Leseberechtigung ist ausreichend. |
| `OKX_API_SECRET` | alle Ausführungen | Außerhalb der Versionskontrolle aufbewahren. |
| `OKX_API_PASSPHRASE` | alle Ausführungen | Außerhalb der Versionskontrolle aufbewahren. |
| `DCA_START_DATE` | alle Ausführungen | Erforderlicher Wert im Format `YYYY-MM-DD`; kein im Quellcode gespeicherter Rückfallwert. |
| `DCA_DAILY_AMOUNT` | alle Ausführungen | Erforderliche positive Dezimalzahl; kein im Quellcode gespeicherter Rückfallwert. |
| `GMAIL_USER` | E-Mail-Zustellung | Gmail-Absenderadresse. |
| `GMAIL_APP_PASSWORD` | E-Mail-Zustellung | App-Passwort; Leerzeichen werden akzeptiert. |
| `REPORT_RECIPIENT` | E-Mail-Zustellung | Erforderlich; die Laufzeit besitzt keinen persönlichen Rückfallwert. |

### SAM-Parameter

| Parameter | Zweck |
| --- | --- |
| `AlertEmail` | Adresse für SNS- und Budgetbenachrichtigungen. |
| `ReportRecipient` | Empfänger des täglichen Berichts. |
| `DcaStartDate` | Erstes Datum für die kumulierte DCA-Berechnung. |
| `DcaDailyAmount` | Tagesziel für die Fortschrittsberechnung. |
| `MonthlyBudgetAmount` | Monatliches USD-Budget für die Bereitstellung. |
| `ActualThresholdPercent` | Prozentualer Schwellenwert für tatsächliche Kosten. |
| `ForecastThresholdAmount` | Schwellenwert für prognostizierte Kosten. |

E-Mail-, DCA- und Budgetwerte haben keine im Quellcode gespeicherten Standardwerte.

---

<a id="safety-boundaries"></a>

## 🛡️ Sicherheitsgrenzen

- `OkxClient` stellt ausschließlich authentifizierte `GET`-Anfragen bereit.
- Es gibt keine Methode zum Platzieren von Orders, Abheben, Übertragen oder Handeln.
- Verwende einen OKX-API-Schlüssel, der auf Leseberechtigung beschränkt ist.
- Dieses öffentliche Repository enthält keine aktiven GitHub-Actions-Workflows und empfängt keine produktiven Secrets oder Variablen.
- Dateien unter `examples/github-actions/` bleiben inaktiv, bis sie an anderer Stelle nach `.github/workflows/` kopiert werden.
- Ein privates Bereitstellungs-Repository kann temporäre OIDC-Zugangsdaten verwenden, die an seinen genauen Eigentümer, das Repository und den Branch gebunden sind.
- Börsen- und Gmail-Zugangsdaten werden als SSM-`SecureString`-Werte gespeichert.
- `.env` und `.env.*` werden von Git ignoriert.
- Jeder gesendete Snapshot erhält deterministische Berichtskopfzeilen für den Abgleich.
- DynamoDB-Statusänderungen verwenden bedingte Aktualisierungen, um gleichzeitige doppelte Sendungen zu reduzieren.
- Die Gmail-Bereinigung sucht ausschließlich nach Projektberichten von gestern und bewahrt den neuesten auf.
- Ein Fehler bei der Postfachbereinigung blockiert die aktuelle Berichtsprüfung nicht.
- Ausgaben des Probelaufs und E-Mail-Inhalte enthalten Finanzinformationen; behandle beides als private Daten.

Übertrage niemals echte Umgebungswerte, CloudFormation-Ausgaben, Kontoidentifikatoren, Postfach-Screenshots oder erzeugte Berichte in das Repository.

---

<a id="project-structure"></a>

## 📂 Projektstruktur

```text
.
├── okx_btc_report.py                 # OKX-Client, Berechnungen, Darstellung, SMTP
├── aws_lambda_handler.py              # Zeitplanung, Status, Wiederholungen, IMAP-Bereinigung
├── template.yaml                      # SAM-Stack der Anwendung
├── infra/
│   ├── bootstrap.yaml                 # OIDC-Rollen und Artefakt-Bucket
│   └── budget.yaml                    # optionale monatliche Kostenwarnungen
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # inaktives Beispiel für private Bereitstellung
│   └── deploy-aws.yml                 # inaktives OIDC-Bereitstellungsbeispiel
├── docs/lang/
│   └── README_{ZH,ES,DE,JA,RU,PT,KO}.md # vollständige Übersetzungen
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

Erzeugte Berichte, lokale Umgebungsdateien, Bereitstellungsausgaben, Zugangsdaten und Planungsnotizen bleiben außerhalb des Repositorys.

---

<a id="tests"></a>

## 🧪 Tests

Vollständige lokale Suite ausführen:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

Quellsyntax ohne Import der Anwendungsmodule prüfen:

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

Wenn die optionalen Werkzeuge installiert sind:

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

Die Repository-Tests decken Berechnungen, Darstellung, API-Parsing, E-Mail-Erstellung, Snapshot-Fingerprints, Statusübergänge, Gmail-Abgleich, Bereinigungsumfang, Scheduler-Payloads und Infrastrukturgrenzen ab.

---

<a id="limitations"></a>

## 📌 Einschränkungen

- OKX `fills-history` besitzt einen begrenzten Abfragezeitraum; langfristige Bereitstellungen benötigen möglicherweise eine Speicherung der Trades.
- Stablecoins werden als eine Einheit USD-Wert behandelt, daher werden kurzfristige Abweichungen von der Bindung nicht modelliert.
- Gewinn und Verlust verwenden den neuesten BTC-USDT-Ticker zum Berichtszeitpunkt.
- Guthaben umfassen unterstützte Handels- und Finanzierungswerte; Earn und andere Produkte bleiben außerhalb des Umfangs.
- Gmail, OKX und öffentliche Netzwerke bleiben externe Abhängigkeiten.
- Ein Kauf nach der letzten geplanten Prüfung kann im Bericht dieses Tages fehlen.
- Auf einen SMTP-Erfolg kann vor dem DynamoDB-Schreibvorgang eine Unterbrechung folgen, die in seltenen Fällen ein Duplikat erzeugt; deterministische Kopfzeilen, Abgleich und die Bereinigung am Folgetag reduzieren dieses Risiko.
- Cloud-Ressourcennamen in den mitgelieferten Vorlagen sind für dieses Beispielprojekt festgelegt und können mit einer bestehenden Bereitstellung kollidieren.
- Dieses Projekt berichtet Kontodaten und stellt keine Finanzberatung bereit.

---

<a id="license"></a>

## 📄 Lizenz

Veröffentlicht unter der [MIT-Lizenz](../../LICENSE).
