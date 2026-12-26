<div align="center">

# 📊 OKX BTC 每日报告

### *将只读 BTC 购买记录转换为定时发送、自动去重的邮件报告。*

<p>
  <a href="../../LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-EAB308.svg"></a>
  <a href="../../okx_btc_report.py"><img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-7C3AED?logo=python&logoColor=white"></a>
  <a href="../../template.yaml"><img alt="AWS SAM" src="https://img.shields.io/badge/AWS-SAM-F97316?logo=amazonaws&logoColor=white"></a>
  <a href="#tests"><img alt="Tests: unittest" src="https://img.shields.io/badge/tests-unittest-14B8A6"></a>
  <a href="https://github.com/bycht/okx-btc-daily-report-public"><img alt="Stars" src="https://img.shields.io/github/stars/bycht/okx-btc-daily-report-public?style=social&cacheSeconds=300&v=1"></a>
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

📊 &nbsp;手动追踪 DCA 时，成交、手续费和时间窗口很容易出现偏差。<br>
🔁 &nbsp;邮件成功发送后发生重试，可能产生重复报告。<br>
🔐 &nbsp;Serverless 部署需要安全使用密钥，同时避免长期 AWS 密钥。

</td></tr>
</table>

### ✨ 本项目读取受支持的 BTC 现货成交，计算可配置的 DCA 进度，并通过 Gmail 发送纯文本和 HTML 报告。

**Scheduler → SQS → Lambda → 只读 OKX 数据 → 去重后的 Gmail 报告**

<br>

[✨ 功能亮点](#highlights) · [🗺 工作流](#workflow) · [📊 报告内容](#report-content) · [⚡ 快速开始](#quick-start) · [🔐 私有部署](#private-deployment-template) · [⚙️ 配置](#configuration) · [🛡️ 安全边界](#safety-boundaries) · [🧪 测试](#tests) · [📂 项目结构](#project-structure) · [📌 限制](#limitations)

<a id="languages"></a>

[**English**](../../README.md) · [**简体中文**](README_ZH.md) · [**Español**](README_ES.md) · [**Deutsch**](README_DE.md) · [**日本語**](README_JA.md) · [**Русский**](README_RU.md) · [**Português**](README_PT.md) · [**한국어**](README_KO.md)

</div>

---

<a id="highlights"></a>

## ✨ 功能亮点

| 能力 | 作用 | 依据 |
| --- | --- | --- |
| **只读交易所访问** | 通过经过身份验证的 OKX `GET` 请求读取成交和余额，并读取公开的 BTC-USDT 行情。 | `okx_btc_report.py` 中的 `OkxClient.get()` |
| **可配置的 DCA 计划** | 从环境变量或部署参数中读取开始日期与每日目标金额。 | `dca_plan_from_env()` |
| **自适应发送** | 检测到当天首笔买入时发送；同日 BTC 快照变大后再次发送；没有买入时发送最终报告。 | `process_record()` |
| **重试对账** | 使用确定性的报告头与 Gmail 搜索，识别邮件已发送但状态尚未写入的情况。 | `gmail_report_exists()` |
| **限定范围的清理** | 每天首次检查时，可以将昨天较旧的重复报告移入 Gmail 垃圾箱。 | `cleanup_yesterday_reports()` |
| **不可执行的部署示例** | 运维 Actions 文件位于 `.github/workflows` 之外，因此不会在此公开仓库中运行。 | `examples/github-actions/` |

业务逻辑只使用 Python 标准库。AWS Lambda 的托管运行时会提供 `boto3`。

---

<a id="workflow"></a>

## 🗺 工作流

```mermaid
flowchart LR
    A([定时触发]) --> B[队列 + Lambda] --> C[读取密钥 + 成交]
    C --> D{发送？}
    D -->|是| E[生成 + SMTP] --> F([已送达])
    D -->|否| G[静默 / 最终报告]
    B --> H[CAS 状态]
    B -. 重试检查 .-> I[IMAP 对账] --> H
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

默认 SAM 模板会在 `Asia/Shanghai` 时区安排四次检查：

| 本地时间 | 此前尚未生成报告时的行为 |
| --- | --- |
| `12:30` | 检查买入记录，并清理昨天的重复项目报告。 |
| `17:00` | 检查当天首笔买入，或同日变大的 BTC 快照。 |
| `21:30` | 再次执行自适应检查。 |
| `23:59` | 当天仍无买入且没有报告时，发送一份最终报告。 |

对相同快照重复执行时不会再次发送。

---

<a id="report-content"></a>

## 📊 报告内容

每份报告包含：

- 当日 BTC 支出、收到的 BTC 数量与平均买入价；
- 滚动 7 天与 30 天汇总；
- 从所配置 DCA 开始日期起的累计结果；
- 根据当前 BTC-USDT 行情计算的盈亏；
- 计划支出、实际支出与 DCA 差额；
- 交易账户和资金账户中可识别的稳定币余额。

支持的现货交易对为 `BTC-USD`、`BTC-USDT` 和 `BTC-USDC`。以稳定币支付的手续费计入支出，以 BTC 支付的手续费从收到的 BTC 中扣除。

报告会省略 BTC 总持仓、投资组合平均成本价、Earn 余额、Swap、Convert 交易以及使用非稳定币计价的 BTC 交易对。

---

<a id="quick-start"></a>

## ⚡ 快速开始

### 环境要求

- Python 3.12
- 仅授予读取权限的 OKX API 密钥
- 已开启两步验证并创建应用专用密码的 Gmail 账户
- 由仓库外部提供的环境变量

本地运行无需安装任何软件包。

### 配置本地试运行

PowerShell 示例：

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

`--dry-run` 仍会连接 OKX，并将生成的 HTML 报告输出到终端；它不会连接 Gmail。终端输出应作为财务数据妥善处理。

如需发送邮件，请运行不带 `--dry-run` 的命令。

---

<a id="private-deployment-template"></a>

## 🔐 私有部署模板

部署示例使用 AWS SAM、EventBridge Scheduler、SQS、Lambda、DynamoDB、SSM Parameter Store、SNS、CloudWatch，以及可选的 AWS Budget。

此公开仓库特意不包含 `.github/workflows` 目录。`examples/github-actions/` 下的文件仅为不可执行的参考材料。只有在拥有真实 Secrets、Variables 和 AWS 信任关系的私有部署仓库中，经过检查后才应复制这些文件。

### 1. 初始化部署身份

在私有部署仓库中，先部署一次 `infra/bootstrap.yaml`，并明确传入该私有仓库的身份：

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

模板会将 OIDC 信任主体限定为指定的所有者、仓库和分支。

同一 AWS 账户对于相同的提供商 URL 只能拥有一个 GitHub Actions OIDC 提供商。如果账户中已经存在，请复用现有提供商或调整 bootstrap 模板。

### 2. 配置私有仓库 Variables

| 变量 | 用途 |
| --- | --- |
| `AWS_REGION` | 应用栈使用的区域。所附模板面向新加坡区域。 |
| `AWS_DEPLOY_ROLE_ARN` | bootstrap 栈输出的 OIDC 部署角色。 |
| `AWS_CLOUDFORMATION_ROLE_ARN` | bootstrap 栈输出的 CloudFormation 执行角色。 |
| `AWS_ARTIFACT_BUCKET` | bootstrap 栈输出的加密制品存储桶。 |
| `MONTHLY_BUDGET_AMOUNT` | 正数形式的每月美元预算。 |
| `ACTUAL_THRESHOLD_PERCENT` | `0` 到 `100` 之间的实际成本告警百分比。 |
| `FORECAST_THRESHOLD_AMOUNT` | 正数形式的预测成本美元告警金额。 |

### 3. 配置私有仓库 Secrets

| Secret | 用途 |
| --- | --- |
| `OKX_API_KEY` | 只读 OKX API 密钥。 |
| `OKX_API_SECRET` | OKX API Secret。 |
| `OKX_API_PASSPHRASE` | OKX API Passphrase。 |
| `GMAIL_USER` | Gmail 发件地址。 |
| `GMAIL_APP_PASSWORD` | Gmail 应用专用密码。 |
| `REPORT_RECIPIENT` | 报告与告警收件地址。 |
| `DCA_START_DATE` | `YYYY-MM-DD` 格式的 DCA 开始日期。 |
| `DCA_DAILY_AMOUNT` | 正数形式的每日目标金额。 |

部署 workflow 示例会将交易所与 Gmail 凭据写入 SSM `SecureString` 参数。DCA 设置和收件人通过 CloudFormation 传递，不会写入源码。

### 4. 仅在私有仓库中启用

将经过检查的示例文件复制到私有仓库的 `.github/workflows/` 目录，然后手动触发 `Deploy AWS BTC Report`。其中的任务会运行单元测试、验证并构建 SAM 应用、通过 OIDC 代入 AWS 角色、同步加密参数，并部署应用栈和预算栈。

---

<a id="configuration"></a>

## ⚙️ 配置

### 运行时环境

| 名称 | 需要它的运行模式 | 说明 |
| --- | --- | --- |
| `OKX_API_KEY` | 所有运行 | 只读权限即可。 |
| `OKX_API_SECRET` | 所有运行 | 保留在源代码管理之外。 |
| `OKX_API_PASSPHRASE` | 所有运行 | 保留在源代码管理之外。 |
| `DCA_START_DATE` | 所有运行 | 必填的 `YYYY-MM-DD` 值；源码中没有默认回退值。 |
| `DCA_DAILY_AMOUNT` | 所有运行 | 必填的正小数；源码中没有默认回退值。 |
| `GMAIL_USER` | 邮件发送 | Gmail 发件地址。 |
| `GMAIL_APP_PASSWORD` | 邮件发送 | 接受包含空格的应用专用密码。 |
| `REPORT_RECIPIENT` | 邮件发送 | 必填；运行时不提供个人地址回退值。 |

### SAM 参数

| 参数 | 用途 |
| --- | --- |
| `AlertEmail` | SNS 与预算通知地址。 |
| `ReportRecipient` | 每日报告收件地址。 |
| `DcaStartDate` | 累计 DCA 的起始日期。 |
| `DcaDailyAmount` | 进度计算使用的每日目标金额。 |
| `MonthlyBudgetAmount` | 部署的每月美元预算。 |
| `ActualThresholdPercent` | 实际成本告警百分比。 |
| `ForecastThresholdAmount` | 预测成本告警金额。 |

邮件、DCA 和预算值在源码中均无默认值。

---

<a id="safety-boundaries"></a>

## 🛡️ 安全边界

- `OkxClient` 只暴露经过身份验证的 `GET` 请求。
- 项目中不存在下单、提现、转账或交易方法。
- 请使用仅授予读取权限的 OKX API 密钥。
- 此公开仓库没有生效的 GitHub Actions workflow，也不会接收真实 Secrets 或 Variables。
- `examples/github-actions/` 下的文件保持不可执行，直到有人将其复制到其他仓库的 `.github/workflows/` 中。
- 私有部署仓库可以使用临时 OIDC 凭据，并将其绑定到准确的所有者、仓库和分支。
- 交易所与 Gmail 凭据存储为 SSM `SecureString` 值。
- Git 会忽略 `.env` 和 `.env.*`。
- 每个已发送的快照都会获得确定性的报告头，用于对账。
- DynamoDB 状态更新使用条件写入，以减少并发造成的重复发送。
- Gmail 清理只搜索昨天的项目报告，并保留最新一封。
- 邮箱清理失败不会阻止当前报告检查。
- 试运行输出和邮件内容包含财务信息，应将二者作为私密数据处理。

请勿提交真实环境变量值、CloudFormation 输出、账户标识符、邮箱截图或生成的报告。

---

<a id="tests"></a>

## 🧪 测试

运行完整的本地测试套件：

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

在不导入应用模块的情况下检查源码语法：

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

安装可选工具后，可以运行：

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

仓库测试覆盖计算、渲染、API 解析、邮件构建、快照指纹、状态转换、Gmail 对账、清理范围、调度器载荷和基础设施约束。

---

<a id="project-structure"></a>

## 📂 项目结构

```text
.
├── okx_btc_report.py                 # OKX 客户端、计算、渲染与 SMTP
├── aws_lambda_handler.py              # 调度、状态、重试与 IMAP 清理
├── template.yaml                      # 应用 SAM 栈
├── infra/
│   ├── bootstrap.yaml                 # OIDC 角色与制品存储桶
│   └── budget.yaml                    # 可选的每月成本告警
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # 不可执行的私有部署示例
│   └── deploy-aws.yml                 # 不可执行的 OIDC 部署示例
├── docs/lang/
│   └── README_{ZH,ES,DE,JA,RU,PT,KO}.md # 完整翻译
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

生成的报告、本地环境文件、部署输出、凭据与规划笔记均应保留在仓库之外。

---

<a id="limitations"></a>

## 📌 限制

- OKX `fills-history` 的查询时间范围有限；长期运行的部署可能需要持久化交易记录。
- 稳定币按 1 单位美元价值处理，因此不会对短期脱锚建模。
- 盈亏使用报告生成时最新的 BTC-USDT 行情计算。
- 余额覆盖受支持的交易账户和资金账户资产；Earn 及其他产品不在范围内。
- Gmail、OKX 和公网连接仍属于外部依赖。
- 在当天最后一次定时检查后完成的买入，可能无法进入当日报告。
- SMTP 成功后、DynamoDB 写入前发生中断，仍可能产生极少量重复报告；确定性报告头、对账与次日清理会降低这一风险。
- 所附模板中的云资源名称固定用于此示例项目，可能与现有部署发生冲突。
- 本项目只报告账户数据，不提供财务建议。

欢迎提交 Issue 和 Pull Request。

---

<div align="center">

**让 BTC 报告始终可核查，同时保持账户访问私密。**

<br>

MIT License · 由 [bycht](https://github.com/bycht) 维护

</div>
