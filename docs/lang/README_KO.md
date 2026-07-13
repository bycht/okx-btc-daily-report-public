<div align="center">

# OKX BTC 일일 보고서

### *읽기 전용 BTC 구매 내역을 예약 발송되고 중복이 제거된 이메일 보고서로 변환합니다.*

<p>
  <a href="../../LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-EAB308.svg"></a>
  <a href="../../okx_btc_report.py"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-7C3AED?logo=python&logoColor=white"></a>
  <a href="../../template.yaml"><img alt="AWS SAM" src="https://img.shields.io/badge/AWS-SAM-F97316?logo=amazonaws&logoColor=white"></a>
  <a href="#tests"><img alt="Tests: unittest" src="https://img.shields.io/badge/tests-unittest-14B8A6"></a>
  <a href="https://github.com/okht/okx-btc-daily-report-public"><img alt="Stars" src="https://img.shields.io/github/stars/okht/okx-btc-daily-report-public?style=social&cacheSeconds=300&v=1"></a>
</p>
<p>
  <a href="#safety-boundaries"><img alt="OKX API mode" src="https://img.shields.io/badge/OKX_API-read--only-22C55E"></a>
  <a href="#report-content"><img alt="Gmail transport" src="https://img.shields.io/badge/Gmail-SMTP_%2B_IMAP-A855F7?logo=gmail&logoColor=white"></a>
  <a href="#languages"><img alt="Languages: 8" src="https://img.shields.io/badge/Languages-8-0EA5E9"></a>
  <a href="#safety-boundaries"><img alt="Public automation disabled" src="https://img.shields.io/badge/public_Actions-disabled-EF4444"></a>
</p>

<br>

<table>
<tr><td align="left">

📊 &nbsp;DCA를 수동으로 추적하면 체결, 수수료, 기간 사이에서 계산이 어긋나기 쉽습니다.<br>
🔁 &nbsp;메일이 정상 발송된 뒤 재시도되면 보고서가 중복될 수 있습니다.<br>
🔐 &nbsp;서버리스 배포에는 장기 AWS 키를 사용하지 않는 안전한 비밀 관리가 필요합니다.

</td></tr>
</table>

### ✨ 이 프로젝트는 지원되는 BTC 현물 체결을 읽고, 설정 가능한 DCA 진행 상황을 계산한 뒤, 일반 텍스트와 HTML 보고서를 Gmail로 전송합니다.

이 공개 저장소는 실행되지 않는 소스 템플릿입니다. 활성 GitHub Actions workflow, 배포 ID, 계정 자격 증명, 호스팅 자동화를 포함하지 않습니다. 실제 실행은 비공개 배포 저장소에서 유지하세요.

**Scheduler → SQS → Lambda → 읽기 전용 OKX 데이터 → 중복 제거된 Gmail 보고서**

<br>

[✨ 주요 기능](#highlights) · [🗺 워크플로](#workflow) · [📊 보고서](#report-content) · [⚡ 빠른 시작](#quick-start) · [🔐 비공개 배포](#private-deployment-template) · [⚙️ 설정](#configuration) · [🛡️ 안전](#safety-boundaries) · [🧪 테스트](#tests) · [📌 제한 사항](#limitations) · [🌐 언어](#languages)

<a id="languages"></a>

[**English**](../../README.md) · [**简体中文**](README_ZH.md) · [**Español**](README_ES.md) · [**Deutsch**](README_DE.md) · [**日本語**](README_JA.md) · [**Русский**](README_RU.md) · [**Português**](README_PT.md) · [**한국어**](README_KO.md)

</div>

---

<a id="highlights"></a>

## ✨ 주요 기능

| 기능 | 동작 | 근거 |
| --- | --- | --- |
| **거래소 읽기 전용 접근** | 인증된 OKX `GET` 요청으로 체결과 잔액을 조회하고 공개 BTC-USDT 시세도 읽습니다. | `okx_btc_report.py`의 `OkxClient.get()` |
| **설정 가능한 DCA 계획** | 환경 변수 또는 배포 매개변수에서 시작일과 일일 목표 금액을 읽습니다. | `dca_plan_from_env()` |
| **적응형 전송** | 첫 매수가 감지되면 전송하고, BTC 스냅샷이 커지면 다시 전송하며, 매수가 없으면 최종 보고서를 보냅니다. | `process_record()` |
| **재시도 조정** | 결정적 보고서 헤더와 Gmail 검색을 사용해 상태 쓰기 전에 발송이 완료된 메일을 식별합니다. | `gmail_report_exists()` |
| **제한된 정리 범위** | 매일 첫 확인에서 어제 생성된 이전 중복 보고서를 Gmail 휴지통으로 이동할 수 있습니다. | `cleanup_yesterday_reports()` |
| **실행되지 않는 배포 예제** | 운영용 Actions 파일이 `.github/workflows` 밖에 있어 이 공개 저장소에서는 실행되지 않습니다. | `examples/github-actions/` |

비즈니스 로직은 Python 표준 라이브러리를 사용합니다. AWS Lambda 관리형 런타임에서 `boto3`를 제공합니다.

---

<a id="workflow"></a>

## 🗺 워크플로

```mermaid
flowchart LR
    A([예약]) --> B[대기열 + Lambda] --> C[비밀 + 체결 읽기]
    C --> D{전송?}
    D -->|예| E[생성 + SMTP] --> F([전달 완료])
    D -->|아니요| G[대기 / 최종]
    B --> H[CAS 상태]
    B -. 재시도 확인 .-> I[IMAP 조정] --> H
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

기본 SAM 템플릿은 `Asia/Shanghai` 기준으로 네 번 확인하도록 예약합니다.

| 현지 시간 | 이전 보고서가 없을 때의 동작 |
| --- | --- |
| `12:30` | 매수를 확인하고 어제 생성된 프로젝트 중복 보고서를 정리합니다. |
| `17:00` | 첫 매수 또는 같은 날 더 커진 BTC 스냅샷을 확인합니다. |
| `21:30` | 적응형 확인을 반복합니다. |
| `23:59` | 하루 동안 매수와 보고서가 모두 없으면 최종 보고서를 전송합니다. |

같은 스냅샷으로 반복 실행해도 추가 전송 없이 종료됩니다.

---

<a id="report-content"></a>

## 📊 보고서 내용

각 보고서에는 다음 정보가 포함됩니다.

- 오늘의 BTC 지출, 받은 BTC 수량, 평균 매수가;
- 최근 7일 및 30일 집계;
- 설정된 DCA 시작일부터의 누적 결과;
- 현재 BTC-USDT 시세로 계산한 손익;
- 계획 지출, 실제 지출, DCA 차이;
- 거래 및 자금 계정에서 인식된 스테이블코인 잔액.

지원되는 현물 상품은 `BTC-USD`, `BTC-USDT`, `BTC-USDC`입니다. 스테이블코인으로 낸 수수료는 지출에 더하고, BTC로 낸 수수료는 받은 BTC에서 뺍니다.

보고서에서는 전체 BTC 보유량, 포트폴리오 평균 진입가, Earn 잔액, Swap, Convert 거래, 스테이블코인을 사용하지 않는 BTC 페어를 의도적으로 제외합니다.

---

<a id="quick-start"></a>

## ⚡ 빠른 시작

### 요구 사항

- Python 3.12
- 읽기 권한만 부여한 OKX API 키
- 2단계 인증과 앱 비밀번호를 설정한 Gmail 계정
- 저장소 외부에서 제공되는 환경 변수

로컬 실행에는 패키지 설치가 필요하지 않습니다.

### 로컬 드라이런 설정

PowerShell 예시:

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

`--dry-run`도 OKX에 연결하며 생성된 HTML 보고서를 터미널에 출력합니다. Gmail에는 연결하지 않습니다. 터미널 출력을 금융 데이터로 취급하세요.

이메일을 보내려면 `--dry-run` 없이 명령을 실행하세요.

---

<a id="private-deployment-template"></a>

## 🔐 비공개 배포 템플릿

예제 배포 경로는 AWS SAM, EventBridge Scheduler, SQS, Lambda, DynamoDB, SSM Parameter Store, SNS, CloudWatch와 선택적 AWS Budget을 사용합니다.

이 공개 저장소에는 `.github/workflows` 디렉터리가 없습니다. `examples/github-actions/` 아래의 파일은 실행되지 않는 참고 자료입니다. 실제 Secrets, Variables, AWS 신뢰 관계를 관리하는 비공개 배포 저장소 안에서만 검토 후 복사하세요.

### 1. 배포 ID 초기화

비공개 배포 저장소에서 `infra/bootstrap.yaml`을 한 번 배포하고 해당 비공개 저장소의 ID를 명시적으로 전달합니다.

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

이 템플릿은 OIDC 신뢰 주체를 해당 소유자, 저장소, 브랜치로 제한합니다.

한 AWS 계정에는 동일한 제공자 URL을 사용하는 GitHub Actions OIDC 제공자를 하나만 둘 수 있습니다. 계정에 이미 있다면 기존 제공자를 재사용하거나 bootstrap 템플릿을 조정하세요.

### 2. 비공개 저장소 Variables 설정

| 변수 | 용도 |
| --- | --- |
| `AWS_REGION` | 애플리케이션 스택이 사용하는 리전입니다. 제공된 템플릿은 싱가포르를 대상으로 합니다. |
| `AWS_DEPLOY_ROLE_ARN` | bootstrap 스택이 반환한 OIDC 배포 역할입니다. |
| `AWS_CLOUDFORMATION_ROLE_ARN` | bootstrap 스택이 반환한 CloudFormation 실행 역할입니다. |
| `AWS_ARTIFACT_BUCKET` | bootstrap 스택이 반환한 암호화된 아티팩트 버킷입니다. |
| `MONTHLY_BUDGET_AMOUNT` | 양수로 입력하는 월간 USD 예산입니다. |
| `ACTUAL_THRESHOLD_PERCENT` | `0`부터 `100` 사이의 실제 비용 알림 비율입니다. |
| `FORECAST_THRESHOLD_AMOUNT` | 양수로 입력하는 예상 비용 알림 금액(USD)입니다. |

### 3. 비공개 저장소 Secrets 설정

| Secret | 용도 |
| --- | --- |
| `OKX_API_KEY` | 읽기 전용 OKX API 키입니다. |
| `OKX_API_SECRET` | OKX API Secret입니다. |
| `OKX_API_PASSPHRASE` | OKX API Passphrase입니다. |
| `GMAIL_USER` | Gmail 발신 주소입니다. |
| `GMAIL_APP_PASSWORD` | Gmail 앱 비밀번호입니다. |
| `REPORT_RECIPIENT` | 보고서 및 알림 수신 주소입니다. |
| `DCA_START_DATE` | `YYYY-MM-DD` 형식의 DCA 시작일입니다. |
| `DCA_DAILY_AMOUNT` | 양의 소수로 입력하는 일일 목표입니다. |

예제 배포 workflow는 거래소와 Gmail 자격 증명을 SSM `SecureString` 매개변수에 기록합니다. DCA 설정과 수신자는 소스에 값을 저장하지 않고 CloudFormation으로 전달됩니다.

### 4. 비공개 저장소에서만 활성화

검토한 예제 파일을 비공개 저장소의 `.github/workflows/` 디렉터리에 복사한 뒤 `Deploy AWS BTC Report`를 수동으로 실행합니다. 해당 jobs는 단위 테스트를 실행하고, SAM 애플리케이션을 검증 및 빌드하고, OIDC로 AWS 역할을 맡고, 암호화된 매개변수를 동기화하고, 애플리케이션 및 예산 스택을 배포합니다.

---

<a id="configuration"></a>

## ⚙️ 설정

### 런타임 환경

| 이름 | 필요한 실행 | 참고 |
| --- | --- | --- |
| `OKX_API_KEY` | 모든 실행 | 읽기 전용 권한이면 충분합니다. |
| `OKX_API_SECRET` | 모든 실행 | 소스 제어 밖에서 관리하세요. |
| `OKX_API_PASSPHRASE` | 모든 실행 | 소스 제어 밖에서 관리하세요. |
| `DCA_START_DATE` | 모든 실행 | 필수 `YYYY-MM-DD` 값이며 소스에 기본 대체값이 없습니다. |
| `DCA_DAILY_AMOUNT` | 모든 실행 | 필수 양의 소수이며 소스에 기본 대체값이 없습니다. |
| `GMAIL_USER` | 이메일 전송 | Gmail 발신 주소입니다. |
| `GMAIL_APP_PASSWORD` | 이메일 전송 | 공백이 포함된 앱 비밀번호도 허용합니다. |
| `REPORT_RECIPIENT` | 이메일 전송 | 필수이며 런타임에 개인 주소 대체값이 없습니다. |

### SAM 매개변수

| 매개변수 | 용도 |
| --- | --- |
| `AlertEmail` | SNS 및 예산 알림 주소입니다. |
| `ReportRecipient` | 일일 보고서 수신자입니다. |
| `DcaStartDate` | 누적 DCA의 첫 날짜입니다. |
| `DcaDailyAmount` | 진행률 계산에 사용하는 일일 목표입니다. |
| `MonthlyBudgetAmount` | 배포의 월간 USD 예산입니다. |
| `ActualThresholdPercent` | 실제 비용 알림 비율입니다. |
| `ForecastThresholdAmount` | 예상 비용 알림 금액입니다. |

이메일, DCA, 예산 값에는 소스 제어된 기본값이 없습니다.

---

<a id="safety-boundaries"></a>

## 🛡️ 안전 경계

- `OkxClient`는 인증된 `GET` 요청만 제공합니다.
- 주문 제출, 출금, 이체, 거래 메서드는 존재하지 않습니다.
- 읽기 권한만 허용한 OKX API 키를 사용하세요.
- 이 공개 저장소에는 활성 GitHub Actions workflow가 없으며 실제 Secrets 또는 Variables를 받지 않습니다.
- `examples/github-actions/` 아래 파일은 다른 위치의 `.github/workflows/`로 복사되기 전까지 실행되지 않습니다.
- 비공개 배포 저장소는 정확한 소유자, 저장소, 브랜치에 연결된 임시 OIDC 자격 증명을 사용할 수 있습니다.
- 거래소와 Gmail 자격 증명은 SSM `SecureString` 값으로 저장됩니다.
- Git은 `.env`와 `.env.*`를 무시합니다.
- 전송된 모든 스냅샷에는 조정을 위한 결정적 보고서 헤더가 부여됩니다.
- DynamoDB 상태 변경은 조건부 업데이트를 사용해 동시 실행으로 인한 중복 전송을 줄입니다.
- Gmail 정리는 어제 생성된 프로젝트 보고서만 검색하고 가장 최신 보고서를 보존합니다.
- 사서함 정리에 실패해도 현재 보고서 확인은 중단되지 않습니다.
- 드라이런 출력과 이메일 내용에는 금융 정보가 포함되므로 모두 비공개 데이터로 취급하세요.

실제 환경 값, CloudFormation 출력, 계정 식별자, 사서함 스크린샷, 생성된 보고서를 커밋하지 마세요.

---

<a id="project-structure"></a>

## 📂 프로젝트 구조

```text
.
├── okx_btc_report.py                 # OKX 클라이언트, 계산, 렌더링, SMTP
├── aws_lambda_handler.py              # 예약, 상태, 재시도, IMAP 정리
├── template.yaml                      # 애플리케이션 SAM 스택
├── infra/
│   ├── bootstrap.yaml                 # OIDC 역할과 아티팩트 버킷
│   └── budget.yaml                    # 선택적 월간 비용 알림
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # 실행되지 않는 비공개 배포 예제
│   └── deploy-aws.yml                 # 실행되지 않는 OIDC 배포 예제
├── docs/lang/
│   └── README_{ZH,ES,DE,JA,RU,PT,KO}.md # 전체 번역
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

생성된 보고서, 로컬 환경 파일, 배포 출력, 자격 증명, 계획 메모는 저장소 밖에서 관리합니다.

---

<a id="tests"></a>

## 🧪 테스트

전체 로컬 테스트 스위트를 실행합니다.

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

애플리케이션 모듈을 가져오지 않고 소스 구문을 확인합니다.

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

선택적 도구가 설치되어 있다면 다음 명령을 실행할 수 있습니다.

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

저장소 테스트는 계산, 렌더링, API 파싱, 이메일 구성, 스냅샷 지문, 상태 전환, Gmail 조정, 정리 범위, 스케줄러 payload, 인프라 제약을 검증합니다.

---

<a id="limitations"></a>

## 📌 제한 사항

- OKX `fills-history`의 조회 기간은 제한되어 있으며 장기 배포에는 거래 기록 영속화가 필요할 수 있습니다.
- 스테이블코인은 1단위의 USD 가치로 처리하므로 단기 디페깅은 모델링하지 않습니다.
- 손익은 보고 시점의 최신 BTC-USDT 시세를 사용합니다.
- 잔액은 지원되는 거래 및 자금 계정 자산을 포함하며 Earn과 기타 상품은 범위 밖입니다.
- Gmail, OKX, 공개 네트워크는 외부 종속성으로 남습니다.
- 마지막 예약 확인 뒤 이루어진 매수는 해당 날짜의 보고서에서 누락될 수 있습니다.
- SMTP 성공 후 DynamoDB 쓰기 전에 중단되면 드물게 중복이 생길 수 있습니다. 결정적 헤더, 조정, 다음 날 정리로 이 위험을 줄입니다.
- 제공된 템플릿의 클라우드 리소스 이름은 이 예제 프로젝트에 고정되어 있어 기존 배포와 충돌할 수 있습니다.
- 이 프로젝트는 계정 데이터를 보고하며 금융 자문을 제공하지 않습니다.

---

<a id="license"></a>

## 📄 라이선스

[MIT License](../../LICENSE)에 따라 배포됩니다.
