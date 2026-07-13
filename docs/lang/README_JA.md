<div align="center">

# OKX BTC Daily Report

### *読み取り専用のBTC購入履歴から、スケジュール実行される重複防止済みのメールレポートを生成します。*

<p>
  <a href="../../LICENSE"><img alt="ライセンス: MIT" src="https://img.shields.io/badge/License-MIT-EAB308.svg"></a>
  <a href="../../okx_btc_report.py"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-7C3AED?logo=python&logoColor=white"></a>
  <a href="../../template.yaml"><img alt="AWS SAM" src="https://img.shields.io/badge/AWS-SAM-F97316?logo=amazonaws&logoColor=white"></a>
  <a href="#tests"><img alt="テスト: unittest" src="https://img.shields.io/badge/tests-unittest-14B8A6"></a>
  <a href="https://github.com/okht/okx-btc-daily-report-public"><img alt="スター" src="https://img.shields.io/github/stars/okht/okx-btc-daily-report-public?style=social&cacheSeconds=300&v=1"></a>
</p>
<p>
  <a href="#safety-boundaries"><img alt="OKX APIモード" src="https://img.shields.io/badge/OKX_API-read--only-22C55E"></a>
  <a href="#report-content"><img alt="Gmail送信" src="https://img.shields.io/badge/Gmail-SMTP_%2B_IMAP-A855F7?logo=gmail&logoColor=white"></a>
  <a href="#languages"><img alt="言語: 8" src="https://img.shields.io/badge/Languages-8-0EA5E9"></a>
  <a href="#safety-boundaries"><img alt="公開自動化は無効" src="https://img.shields.io/badge/public_Actions-disabled-EF4444"></a>
</p>

<br>

<table>
<tr><td align="left">

📊 &nbsp;手作業のDCA追跡は、約定、手数料、時間範囲の違いでずれていきます。<br>
🔁 &nbsp;メール送信成功後の再試行により、レポートが重複することがあります。<br>
🔐 &nbsp;サーバーレスデプロイでは、長期AWSキーを使わずにシークレットを扱う必要があります。

</td></tr>
</table>

### ✨ このプロジェクトは、対応するBTC現物約定を読み取り、設定可能なDCA進捗を計算し、Gmail経由でプレーンテキストとHTMLのレポートを送信します。

この公開リポジトリは、実行されないソーステンプレートです。アクティブなGitHub Actionsワークフロー、デプロイ用ID、アカウント認証情報、ホスト型自動化は含まれません。実際の実行環境は非公開のデプロイ用リポジトリに置いてください。

**スケジューラー → SQS → Lambda → 読み取り専用OKXデータ → 重複防止済みGmailレポート**

<br>

[✨ ハイライト](#highlights) · [🗺 ワークフロー](#workflow) · [📊 レポート](#report-content) · [⚡ クイックスタート](#quick-start) · [🔐 非公開デプロイ](#private-deployment-template) · [⚙️ 設定](#configuration) · [🛡️ 安全性](#safety-boundaries) · [🧪 テスト](#tests) · [📌 制約](#limitations) · [🌐 言語](#languages)

<a id="languages"></a>

[**English**](../../README.md) · [**简体中文**](README_ZH.md) · [**Español**](README_ES.md) · [**Deutsch**](README_DE.md) · [**日本語**](README_JA.md) · [**Русский**](README_RU.md) · [**Português**](README_PT.md) · [**한국어**](README_KO.md)

</div>

---

<a id="highlights"></a>

## ✨ ハイライト

| 機能 | 動作 | 根拠 |
| --- | --- | --- |
| **取引所への読み取り専用アクセス** | 約定と残高には認証済みOKX `GET` リクエストを使い、BTC-USDTには公開ティッカーを使います。 | `okx_btc_report.py` の `OkxClient.get()` |
| **設定可能なDCAプラン** | 開始日と1日あたりの目標額を、環境変数またはデプロイパラメーターから読み取ります。 | `dca_plan_from_env()` |
| **適応型配信** | 最初の購入を検出したとき、BTCスナップショットが増えたとき、最終的に購入がなかったときにレポートを送信します。 | `process_record()` |
| **再試行時の照合** | 決定的なレポートヘッダーとGmail検索を使い、状態の書き込み完了前に配信されたメールを認識します。 | `gmail_report_exists()` |
| **限定的なクリーンアップ** | 毎日の最初の確認で、昨日の古い重複プロジェクトレポートをGmailのゴミ箱へ移動できます。 | `cleanup_yesterday_reports()` |
| **実行されないデプロイ例** | 運用用Actionsファイルは `.github/workflows` の外にあり、この公開リポジトリでは実行されません。 | `examples/github-actions/` |

ビジネスロジックはPython標準ライブラリを使用します。AWS Lambdaのマネージドランタイムには `boto3` が含まれています。

---

<a id="workflow"></a>

## 🗺 ワークフロー

```mermaid
flowchart LR
    A([スケジュール]) --> B[キュー + Lambda] --> C[シークレット + 約定を取得]
    C --> D{送信?}
    D -->|はい| E[生成 + SMTP] --> F([配信済み])
    D -->|いいえ| G[待機 / 最終]
    B --> H[CAS状態]
    B -. 再試行確認 .-> I[IMAP照合] --> H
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

標準のSAMテンプレートは、`Asia/Shanghai` で4回の確認をスケジュールします。

| 現地時刻 | それ以前のレポートがない場合の動作 |
| --- | --- |
| `12:30` | 購入を確認し、昨日の重複プロジェクトレポートを整理します。 |
| `17:00` | 最初の購入、または同日中に増えたBTCスナップショットを確認します。 |
| `21:30` | 適応型の確認を繰り返します。 |
| `23:59` | その日に購入もレポートもない場合、最終レポートを1通送信します。 |

同じスナップショットに対する繰り返し実行では何も送信しません。

---

<a id="report-content"></a>

## 📊 レポート内容

各レポートには次の内容が含まれます。

- 当日のBTC購入額、受取BTC数量、平均購入価格
- 直近7日間と30日間の集計
- 設定したDCA開始日からの累計結果
- 現在のBTC-USDTティッカーから算出した損益
- 計画購入額、実際の購入額、DCAとの差額
- 取引口座と資金口座で認識されたステーブルコイン残高

対応する現物銘柄は `BTC-USD`、`BTC-USDT`、`BTC-USDC` です。ステーブルコインで支払った手数料は購入額に加算され、BTCで支払った手数料は受取BTC数量から差し引かれます。

レポートには、BTC総保有量、ポートフォリオの平均取得価格、Earn残高、スワップ、Convert取引、ステーブルコイン以外を使うBTCペアを意図的に含めません。

---

<a id="quick-start"></a>

## ⚡ クイックスタート

### 必要条件

- Python 3.12
- 読み取り権限のみに制限したOKX APIキー
- 2段階認証とアプリパスワードを設定したGmailアカウント
- リポジトリ外から渡す環境変数

ローカル実行にパッケージのインストールは不要です。

### ローカルのドライランを設定する

PowerShellの例：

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

`--dry-run` でもOKXへ接続し、生成したHTMLレポートをターミナルへ出力します。Gmailには接続しません。ターミナル出力は金融データとして扱ってください。

メールを送信するには、`--dry-run` を外してコマンドを実行します。

---

<a id="private-deployment-template"></a>

## 🔐 非公開デプロイ用テンプレート

デプロイ例では、AWS SAM、EventBridge Scheduler、SQS、Lambda、DynamoDB、SSM Parameter Store、SNS、CloudWatch、および任意のAWS Budgetを使用します。

この公開リポジトリには、意図的に `.github/workflows` ディレクトリを置いていません。`examples/github-actions/` 配下のファイルは実行されない参考資料です。実際のSecrets、Variables、AWSの信頼関係を管理する非公開デプロイ用リポジトリ内だけで、コピーして内容を確認してください。

### 1. デプロイ用IDを初期設定する

非公開デプロイ用リポジトリから `infra/bootstrap.yaml` を一度デプロイし、その非公開リポジトリのIDを明示的に指定します。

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

テンプレートはOIDCの信頼対象を、その所有者、リポジトリ、ブランチに限定します。

同じプロバイダーURLに対して、1つのAWSアカウントが持てるGitHub Actions OIDCプロバイダーは1つだけです。既存のプロバイダーを再利用するか、アカウントにすでに存在する場合はBootstrapテンプレートを調整してください。

### 2. 非公開リポジトリのVariablesを設定する

| Variable | 用途 |
| --- | --- |
| `AWS_REGION` | アプリケーションスタックで使うリージョン。付属テンプレートはシンガポールを対象とします。 |
| `AWS_DEPLOY_ROLE_ARN` | Bootstrapスタックが返すOIDCデプロイロール。 |
| `AWS_CLOUDFORMATION_ROLE_ARN` | Bootstrapスタックが返すCloudFormation実行ロール。 |
| `AWS_ARTIFACT_BUCKET` | Bootstrapスタックが返す暗号化済みアーティファクトバケット。 |
| `MONTHLY_BUDGET_AMOUNT` | 正の月間予算額（USD）。 |
| `ACTUAL_THRESHOLD_PERCENT` | `0` から `100` までの実コスト通知しきい値（%）。 |
| `FORECAST_THRESHOLD_AMOUNT` | 正の予測コスト通知しきい値（USD）。 |

### 3. 非公開リポジトリのSecretsを設定する

| Secret | 用途 |
| --- | --- |
| `OKX_API_KEY` | 読み取り専用のOKX APIキー。 |
| `OKX_API_SECRET` | OKX APIシークレット。 |
| `OKX_API_PASSPHRASE` | OKX APIパスフレーズ。 |
| `GMAIL_USER` | Gmailの送信元アドレス。 |
| `GMAIL_APP_PASSWORD` | Gmailのアプリパスワード。 |
| `REPORT_RECIPIENT` | レポートと通知の送信先。 |
| `DCA_START_DATE` | `YYYY-MM-DD` 形式のDCA開始日。 |
| `DCA_DAILY_AMOUNT` | 正の10進数で指定する1日あたりの目標額。 |

デプロイ用ワークフロー例は、取引所とGmailの認証情報をSSM `SecureString` パラメーターへ書き込みます。DCA設定と送信先は、ソース管理された値を使わずにCloudFormationへ渡されます。

### 4. 非公開リポジトリ内だけで有効化する

確認済みのサンプルファイルを、非公開リポジトリの `.github/workflows/` ディレクトリへコピーし、`Deploy AWS BTC Report` を手動実行します。ジョブはユニットテスト一式の実行、SAMアプリケーションの検証とビルド、OIDCを介したAWSロールの引き受け、暗号化パラメーターの同期、アプリケーションおよび予算スタックのデプロイを行います。

---

<a id="configuration"></a>

## ⚙️ 設定

### 実行環境

| 名前 | 必要な場面 | 備考 |
| --- | --- | --- |
| `OKX_API_KEY` | すべての実行 | 読み取り権限だけで十分です。 |
| `OKX_API_SECRET` | すべての実行 | ソース管理の外で保管してください。 |
| `OKX_API_PASSPHRASE` | すべての実行 | ソース管理の外で保管してください。 |
| `DCA_START_DATE` | すべての実行 | `YYYY-MM-DD` 形式の必須値。ソース管理されたフォールバック値はありません。 |
| `DCA_DAILY_AMOUNT` | すべての実行 | 正の10進数で指定する必須値。ソース管理されたフォールバック値はありません。 |
| `GMAIL_USER` | メール配信 | Gmailの送信元アドレス。 |
| `GMAIL_APP_PASSWORD` | メール配信 | 空白を含むアプリパスワードも使用できます。 |
| `REPORT_RECIPIENT` | メール配信 | 必須です。実行環境に個人用のフォールバック値はありません。 |

### SAMパラメーター

| Parameter | 用途 |
| --- | --- |
| `AlertEmail` | SNSと予算通知の送信先アドレス。 |
| `ReportRecipient` | 日次レポートの送信先。 |
| `DcaStartDate` | DCA累計計算の初日。 |
| `DcaDailyAmount` | 進捗計算で使う1日あたりの目標額。 |
| `MonthlyBudgetAmount` | デプロイ用の月間予算額（USD）。 |
| `ActualThresholdPercent` | 実コスト通知のしきい値（%）。 |
| `ForecastThresholdAmount` | 予測コスト通知のしきい値。 |

メール、DCA、予算の値には、ソース管理されたデフォルト値がありません。

---

<a id="safety-boundaries"></a>

## 🛡️ 安全上の境界

- `OkxClient` が公開する認証済みリクエストは `GET` だけです。
- 注文、出金、振替、取引を行うメソッドはありません。
- 読み取り権限だけに制限したOKX APIキーを使用してください。
- この公開リポジトリにはアクティブなGitHub Actionsワークフローがなく、実際のSecretsやVariablesも受け取りません。
- `examples/github-actions/` 配下のファイルは、別の場所で `.github/workflows/` にコピーされるまで実行されません。
- 非公開デプロイ用リポジトリでは、正確な所有者、リポジトリ、ブランチに紐付いた一時OIDC認証情報を使用できます。
- 取引所とGmailの認証情報は、SSM `SecureString` の値として保存されます。
- `.env` と `.env.*` はGitの管理対象外です。
- 送信する各スナップショットには、照合用の決定的なレポートヘッダーが付与されます。
- DynamoDBの状態変更では条件付き更新を使い、同時実行による重複送信を抑えます。
- Gmailのクリーンアップは昨日のプロジェクトレポートだけを検索し、最新の1件を保持します。
- メールボックスのクリーンアップに失敗しても、現在のレポート確認は続行されます。
- ドライラン出力とメール本文には金融情報が含まれます。どちらも個人データとして扱ってください。

実際の環境変数値、CloudFormation出力、アカウント識別子、メールボックスのスクリーンショット、生成済みレポートをコミットしないでください。

---

<a id="project-structure"></a>

## 📂 プロジェクト構成

```text
.
├── okx_btc_report.py                 # OKXクライアント、計算、レンダリング、SMTP
├── aws_lambda_handler.py              # スケジュール、状態、再試行、IMAPクリーンアップ
├── template.yaml                      # アプリケーション用SAMスタック
├── infra/
│   ├── bootstrap.yaml                 # OIDCロールとアーティファクトバケット
│   └── budget.yaml                    # 任意の月間コスト通知
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # 非公開デプロイ用の実行されない例
│   └── deploy-aws.yml                 # 実行されないOIDCデプロイ例
├── docs/lang/
│   └── README_{ZH,ES,DE,JA,RU,PT,KO}.md # 完全な翻訳
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

生成済みレポート、ローカル環境ファイル、デプロイ出力、認証情報、計画メモはリポジトリ外で管理します。

---

<a id="tests"></a>

## 🧪 テスト

ローカルの全テストを実行します。

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

アプリケーションモジュールをインポートせずにソース構文を確認します。

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

任意ツールをインストールしている場合：

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

リポジトリのテストは、計算、レンダリング、API解析、メール生成、スナップショットのフィンガープリント、状態遷移、Gmail照合、クリーンアップ範囲、スケジューラーペイロード、インフラ制約を対象とします。

---

<a id="limitations"></a>

## 📌 制約

- OKXの `fills-history` には検索可能期間の上限があるため、長期運用では取引データの永続化が必要になる場合があります。
- ステーブルコインは1単位のUSD価値として扱うため、短期的なデペッグはモデル化されません。
- 損益はレポート作成時点の最新BTC-USDTティッカーを使用します。
- 残高は対応する取引口座と資金口座の資産を対象とし、Earnなどのプロダクトは範囲外です。
- Gmail、OKX、公開ネットワークは外部依存関係です。
- 最後の予定確認後に行われた購入は、その日のレポートに反映されないことがあります。
- SMTP成功後、DynamoDBへの書き込み前に中断すると、まれに重複が発生します。決定的なヘッダー、照合、翌日のクリーンアップによってこのリスクを軽減します。
- 付属テンプレートのクラウドリソース名は、このサンプルプロジェクト向けに固定されているため、既存デプロイと競合する可能性があります。
- このプロジェクトはアカウントデータを報告するもので、金融助言を提供しません。

---

<a id="license"></a>

## 📄 ライセンス

[MIT License](../../LICENSE) の下で公開されています。
