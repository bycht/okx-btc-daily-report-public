<div align="center">

# OKX BTC Daily Report

### *Turn read-only BTC purchase history into a scheduled, deduplicated email report.*

<p>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="AWS SAM" src="https://img.shields.io/badge/AWS-SAM-FF9900?logo=amazonaws&logoColor=white">
  <img alt="Runtime dependencies" src="https://img.shields.io/badge/runtime-stdlib-8B5CF6">
  <img alt="Timezone" src="https://img.shields.io/badge/timezone-Asia%2FShanghai-0EA5E9">
  <img alt="Test framework" src="https://img.shields.io/badge/tests-unittest-14B8A6">
</p>
<p>
  <img alt="OKX API mode" src="https://img.shields.io/badge/OKX_API-read--only-22C55E">
  <img alt="Gmail transport" src="https://img.shields.io/badge/Gmail-SMTP_%2B_IMAP-A855F7?logo=gmail&logoColor=white">
  <img alt="Public automation" src="https://img.shields.io/badge/public_Actions-disabled-64748B">
  <img alt="Trading disabled" src="https://img.shields.io/badge/trading-disabled-EF4444">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-F59E0B">
</p>

<table>
<tr><td align="left">

📊 &nbsp;Manual DCA tracking drifts across fills, fees, and time windows.<br>
🔁 &nbsp;Retries can duplicate reports after a successful mail delivery.<br>
🔐 &nbsp;Serverless deployment needs secrets without long-lived AWS keys.

</td></tr>
</table>

This project reads supported BTC spot fills, calculates configurable DCA progress, and sends a plain-text plus HTML report through Gmail.

This public repository is an inert source template. It contains no active GitHub Actions workflows, deployment identity, account credentials, or hosted automation. Keep real execution in a private deployment repository.

**Scheduler → SQS → Lambda → read-only OKX data → deduplicated Gmail report**

[Highlights](#highlights) · [Workflow](#workflow) · [Report](#report-content) · [Quick start](#quick-start) · [Private deployment](#private-deployment-template) · [Configuration](#configuration) · [Safety](#safety-boundaries) · [Tests](#tests) · [Limitations](#limitations)

</div>

---

## Highlights

| Capability | What it does | Evidence |
| --- | --- | --- |
| **Read-only exchange access** | Uses authenticated OKX `GET` requests for fills and balances, plus the public BTC-USDT ticker. | `OkxClient.get()` in `okx_btc_report.py` |
| **Configurable DCA plan** | Reads the start date and daily target from environment variables or deployment parameters. | `dca_plan_from_env()` |
| **Adaptive delivery** | Sends on the first detected buy, sends again after a larger BTC snapshot, and emits a final no-buy report. | `process_record()` |
| **Retry reconciliation** | Uses deterministic report headers and Gmail search to recognize mail delivered before a state write completed. | `gmail_report_exists()` |
| **Narrow cleanup** | The first daily check can move older duplicate reports from yesterday to Gmail Trash. | `cleanup_yesterday_reports()` |
| **Inert deployment examples** | Operational Actions files live outside `.github/workflows` and never run in this public repository. | `examples/github-actions/` |

The business logic uses the Python standard library. AWS Lambda supplies `boto3` in its managed runtime.

---

## Workflow

```mermaid
flowchart LR
    A([Schedule]) --> B[Queue + Lambda] --> C[Read secrets + fills]
    C --> D{Send?}
    D -->|yes| E[Build + SMTP] --> F([Delivered])
    D -->|no| G[Quiet / final]
    B --> H[CAS state]
    B -. retry check .-> I[IMAP reconcile] --> H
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

The default SAM template schedules four checks in `Asia/Shanghai`:

| Local time | Behavior when no earlier report exists |
| --- | --- |
| `12:30` | Check for buys and clean yesterday's duplicate project reports. |
| `17:00` | Check for a first buy or a larger same-day BTC snapshot. |
| `21:30` | Repeat the adaptive check. |
| `23:59` | Send one final report when the day still has no buy and no report. |

Repeated execution against the same snapshot stays quiet.

---

## Report content

Each report contains:

- today's BTC spend, received BTC, and average buy price;
- rolling 7-day and 30-day aggregates;
- cumulative results from the configured DCA start date;
- profit or loss calculated from the current BTC-USDT ticker;
- planned spend, actual spend, and the DCA difference;
- recognized stablecoin balances from the trading and funding accounts.

Supported spot instruments are `BTC-USD`, `BTC-USDT`, and `BTC-USDC`. Stablecoin-paid fees increase spend, and BTC-paid fees reduce received BTC.

The report intentionally omits total BTC holdings, average portfolio entry price, Earn balances, swaps, Convert transactions, and non-stablecoin BTC pairs.

---

## Quick start

### Requirements

- Python 3.12
- an OKX API key with read permission only
- a Gmail account with two-step verification and an app password
- environment variables supplied outside the repository

No package installation is required for local execution.

### Configure a local dry run

PowerShell example:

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

`--dry-run` still contacts OKX and prints the generated HTML report to the terminal. It does not connect to Gmail. Treat terminal output as financial data.

To send the email, run the command without `--dry-run`.

---

## Private deployment template

The example deployment path uses AWS SAM, EventBridge Scheduler, SQS, Lambda, DynamoDB, SSM Parameter Store, SNS, CloudWatch, and an optional AWS Budget.

This public repository deliberately has no `.github/workflows` directory. The files under `examples/github-actions/` are inert reference material. Copy and review them only inside a private deployment repository that owns the real Secrets, Variables, and AWS trust relationship.

### 1. Bootstrap the deployment identity

From the private deployment repository, deploy `infra/bootstrap.yaml` once and supply that private repository identity explicitly:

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

The template restricts the OIDC trust subject to that owner, repository, and branch.

An AWS account can have only one GitHub Actions OIDC provider for the same provider URL. Reuse an existing provider or adapt the bootstrap template when your account already has one.

### 2. Configure private-repository variables

| Variable | Purpose |
| --- | --- |
| `AWS_REGION` | Region used by the application stack. The supplied templates target Singapore. |
| `AWS_DEPLOY_ROLE_ARN` | OIDC deployment role returned by the bootstrap stack. |
| `AWS_CLOUDFORMATION_ROLE_ARN` | CloudFormation execution role returned by the bootstrap stack. |
| `AWS_ARTIFACT_BUCKET` | Encrypted artifact bucket returned by the bootstrap stack. |
| `MONTHLY_BUDGET_AMOUNT` | Positive monthly USD budget. |
| `ACTUAL_THRESHOLD_PERCENT` | Actual-cost alert percentage from `0` to `100`. |
| `FORECAST_THRESHOLD_AMOUNT` | Positive forecasted-cost alert amount in USD. |

### 3. Configure private-repository secrets

| Secret | Purpose |
| --- | --- |
| `OKX_API_KEY` | Read-only OKX API key. |
| `OKX_API_SECRET` | OKX API secret. |
| `OKX_API_PASSPHRASE` | OKX API passphrase. |
| `GMAIL_USER` | Gmail sender address. |
| `GMAIL_APP_PASSWORD` | Gmail app password. |
| `REPORT_RECIPIENT` | Report and alert recipient. |
| `DCA_START_DATE` | DCA start date in `YYYY-MM-DD` format. |
| `DCA_DAILY_AMOUNT` | Positive decimal daily target. |

The example deployment workflow writes exchange and Gmail credentials to SSM `SecureString` parameters. DCA settings and the recipient are passed to CloudFormation without source-controlled values.

### 4. Activate only in the private repository

Copy the reviewed example files into the private repository's `.github/workflows/` directory, then trigger `Deploy AWS BTC Report` manually. Its jobs run the unit suite, validate and build the SAM application, assume the AWS role through OIDC, sync encrypted parameters, and deploy the application and budget stacks.

---

## Configuration

### Runtime environment

| Name | Required for | Notes |
| --- | --- | --- |
| `OKX_API_KEY` | all runs | Read-only permission is sufficient. |
| `OKX_API_SECRET` | all runs | Keep outside source control. |
| `OKX_API_PASSPHRASE` | all runs | Keep outside source control. |
| `DCA_START_DATE` | all runs | Required `YYYY-MM-DD` value; no source-controlled fallback. |
| `DCA_DAILY_AMOUNT` | all runs | Required positive decimal; no source-controlled fallback. |
| `GMAIL_USER` | email delivery | Gmail sender address. |
| `GMAIL_APP_PASSWORD` | email delivery | App password with spaces accepted. |
| `REPORT_RECIPIENT` | email delivery | Required; the runtime has no personal fallback. |

### SAM parameters

| Parameter | Purpose |
| --- | --- |
| `AlertEmail` | SNS and budget notification address. |
| `ReportRecipient` | Daily report recipient. |
| `DcaStartDate` | First cumulative DCA date. |
| `DcaDailyAmount` | Daily target used by the progress calculation. |
| `MonthlyBudgetAmount` | Monthly USD budget for the deployment. |
| `ActualThresholdPercent` | Actual-cost alert percentage. |
| `ForecastThresholdAmount` | Forecasted-cost alert amount. |

Email, DCA, and budget values have no source-controlled default.

---

## Safety boundaries

- `OkxClient` exposes authenticated `GET` requests only.
- No order placement, withdrawal, transfer, or trading method exists.
- Use an OKX API key restricted to read permission.
- This public repository has no active GitHub Actions workflows and receives no live Secrets or Variables.
- Files under `examples/github-actions/` are inert until someone copies them into `.github/workflows/` elsewhere.
- A private deployment repository can use temporary OIDC credentials bound to its exact owner, repository, and branch.
- Exchange and Gmail credentials are stored as SSM `SecureString` values.
- `.env` and `.env.*` are ignored by Git.
- Every sent snapshot receives deterministic report headers for reconciliation.
- DynamoDB state changes use conditional updates to reduce concurrent duplicate sends.
- Gmail cleanup searches project reports from yesterday only and preserves the latest one.
- Mailbox cleanup failure does not block the current report check.
- Dry-run output and email content contain financial information; handle both as private data.

Never commit real environment values, CloudFormation outputs, account identifiers, mailbox screenshots, or generated reports.

---

## Project structure

```text
.
├── okx_btc_report.py                 # OKX client, calculations, rendering, SMTP
├── aws_lambda_handler.py              # scheduling, state, retries, IMAP cleanup
├── template.yaml                      # application SAM stack
├── infra/
│   ├── bootstrap.yaml                 # OIDC roles and artifact bucket
│   └── budget.yaml                    # optional monthly cost alerts
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # inert private-deployment example
│   └── deploy-aws.yml                 # inert OIDC deployment example
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

Generated reports, local environment files, deployment outputs, credentials, and planning notes stay outside the repository.

---

## Tests

Run the complete local suite:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

Check source syntax without importing application modules:

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

When the optional tools are installed:

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

The repository tests cover calculations, rendering, API parsing, email construction, snapshot fingerprints, state transitions, Gmail reconciliation, cleanup scope, scheduler payloads, and infrastructure constraints.

---

## Limitations

- OKX `fills-history` has a finite query horizon; long-running deployments may need trade persistence.
- Stablecoins are treated as one unit of USD value, so short-term depegs are not modeled.
- Profit and loss uses the latest BTC-USDT ticker at report time.
- Balances cover supported trading and funding assets; Earn and other products stay outside scope.
- Gmail, OKX, and public networking remain external dependencies.
- A buy placed after the final scheduled check can miss that day's report.
- SMTP success followed by interruption before the DynamoDB write can still create a rare duplicate; deterministic headers, reconciliation, and next-day cleanup reduce this risk.
- Cloud resource names in the supplied templates are fixed to this example project and can conflict with an existing deployment.
- This project reports account data and does not provide financial advice.

---

## License

Released under the [MIT License](LICENSE).
