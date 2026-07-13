<div align="center">

# Relatório diário de BTC na OKX

### *Transforme o histórico de compras de BTC em modo somente leitura em um relatório agendado por e-mail e sem duplicações.*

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

📊 &nbsp;O acompanhamento manual de DCA se perde entre execuções, taxas e janelas de tempo.<br>
🔁 &nbsp;Novas tentativas podem duplicar relatórios depois que um e-mail já foi entregue.<br>
🔐 &nbsp;Uma implantação serverless precisa de segredos sem depender de chaves da AWS de longa duração.

</td></tr>
</table>

### ✨ O projeto lê execuções spot de BTC compatíveis, calcula o progresso de um plano DCA configurável e envia pelo Gmail um relatório em texto simples e HTML.

Este repositório público é um modelo de código-fonte inerte. Ele não contém workflows ativos do GitHub Actions, identidade de implantação, credenciais de conta ou automação hospedada. Mantenha a execução real em um repositório privado de implantação.

**Scheduler → SQS → Lambda → dados da OKX somente leitura → relatório do Gmail sem duplicações**

<br>

[✨ Destaques](#highlights) · [🗺 Fluxo](#workflow) · [📊 Relatório](#report-content) · [⚡ Início rápido](#quick-start) · [🔐 Implantação privada](#private-deployment-template) · [⚙️ Configuração](#configuration) · [🛡️ Segurança](#safety-boundaries) · [🧪 Testes](#tests) · [📌 Limitações](#limitations) · [🌐 Idiomas](#languages)

<a id="languages"></a>

[**English**](../../README.md) · [**简体中文**](README_ZH.md) · [**Español**](README_ES.md) · [**Deutsch**](README_DE.md) · [**日本語**](README_JA.md) · [**Русский**](README_RU.md) · [**Português**](README_PT.md) · [**한국어**](README_KO.md)

</div>

---

<a id="highlights"></a>

## ✨ Destaques

| Capacidade | O que faz | Evidência |
| --- | --- | --- |
| **Acesso somente leitura à exchange** | Usa requisições `GET` autenticadas da OKX para consultar execuções e saldos, além do ticker público BTC-USDT. | `OkxClient.get()` em `okx_btc_report.py` |
| **Plano DCA configurável** | Lê a data de início e a meta diária de variáveis de ambiente ou parâmetros de implantação. | `dca_plan_from_env()` |
| **Entrega adaptativa** | Envia na primeira compra detectada, envia novamente após uma captura maior de BTC e emite um relatório final quando não há compra. | `process_record()` |
| **Reconciliação de novas tentativas** | Usa cabeçalhos determinísticos e pesquisa no Gmail para reconhecer um e-mail entregue antes da conclusão da gravação do estado. | `gmail_report_exists()` |
| **Limpeza restrita** | A primeira verificação diária pode mover relatórios duplicados mais antigos de ontem para a lixeira do Gmail. | `cleanup_yesterday_reports()` |
| **Exemplos de implantação inertes** | Os arquivos operacionais do Actions ficam fora de `.github/workflows` e nunca são executados neste repositório público. | `examples/github-actions/` |

A lógica de negócio usa a biblioteca padrão do Python. O runtime gerenciado do AWS Lambda fornece `boto3`.

---

<a id="workflow"></a>

## 🗺 Fluxo de trabalho

```mermaid
flowchart LR
    A([Agendamento]) --> B[Fila + Lambda] --> C[Ler segredos + execuções]
    C --> D{Enviar?}
    D -->|sim| E[Gerar + SMTP] --> F([Entregue])
    D -->|não| G[Silêncio / final]
    B --> H[Estado CAS]
    B -. verificar nova tentativa .-> I[Reconciliar por IMAP] --> H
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

O modelo SAM padrão agenda quatro verificações em `Asia/Shanghai`:

| Horário local | Comportamento quando ainda não existe relatório |
| --- | --- |
| `12:30` | Verifica compras e limpa os relatórios duplicados de ontem referentes ao projeto. |
| `17:00` | Verifica a primeira compra ou uma captura de BTC maior no mesmo dia. |
| `21:30` | Repete a verificação adaptativa. |
| `23:59` | Envia um relatório final quando o dia continua sem compra e sem relatório. |

Execuções repetidas com a mesma captura permanecem em silêncio.

---

<a id="report-content"></a>

## 📊 Conteúdo do relatório

Cada relatório contém:

- gasto de hoje em BTC, BTC recebido e preço médio de compra;
- agregações móveis de 7 e 30 dias;
- resultados acumulados desde a data inicial do DCA configurada;
- lucro ou prejuízo calculado com o ticker BTC-USDT atual;
- gasto planejado, gasto real e diferença do DCA;
- saldos de stablecoins reconhecidas nas contas de trading e funding.

Os instrumentos spot compatíveis são `BTC-USD`, `BTC-USDT` e `BTC-USDC`. Taxas pagas em stablecoins aumentam o gasto, e taxas pagas em BTC reduzem o BTC recebido.

O relatório omite deliberadamente o total de BTC em carteira, o preço médio de entrada do portfólio, saldos do Earn, swaps, operações de Convert e pares de BTC que não usam stablecoins.

---

<a id="quick-start"></a>

## ⚡ Início rápido

### Requisitos

- Python 3.12
- uma chave de API da OKX apenas com permissão de leitura
- uma conta do Gmail com verificação em duas etapas e senha de app
- variáveis de ambiente fornecidas fora do repositório

A execução local não requer instalação de pacotes.

### Configurar uma simulação local

Exemplo em PowerShell:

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

`--dry-run` ainda acessa a OKX e imprime o relatório HTML gerado no terminal. Ele não se conecta ao Gmail. Trate a saída do terminal como dados financeiros.

Para enviar o e-mail, execute o comando sem `--dry-run`.

---

<a id="private-deployment-template"></a>

## 🔐 Modelo de implantação privada

O caminho de implantação de exemplo usa AWS SAM, EventBridge Scheduler, SQS, Lambda, DynamoDB, SSM Parameter Store, SNS, CloudWatch e, opcionalmente, AWS Budget.

Este repositório público não inclui deliberadamente um diretório `.github/workflows`. Os arquivos em `examples/github-actions/` são materiais de referência inertes. Copie e revise esses arquivos somente em um repositório privado de implantação que mantenha os Secrets, Variables e a relação de confiança da AWS reais.

### 1. Preparar a identidade de implantação

No repositório privado de implantação, implante `infra/bootstrap.yaml` uma vez e informe explicitamente a identidade desse repositório:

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

O modelo restringe o sujeito de confiança OIDC ao proprietário, repositório e branch informados.

Uma conta da AWS pode ter apenas um provedor OIDC do GitHub Actions para a mesma URL de provedor. Reutilize um provedor existente ou adapte o modelo bootstrap caso sua conta já tenha um.

### 2. Configurar Variables do repositório privado

| Variável | Finalidade |
| --- | --- |
| `AWS_REGION` | Região usada pela pilha da aplicação. Os modelos fornecidos apontam para Singapura. |
| `AWS_DEPLOY_ROLE_ARN` | Role de implantação OIDC retornada pela pilha bootstrap. |
| `AWS_CLOUDFORMATION_ROLE_ARN` | Role de execução do CloudFormation retornada pela pilha bootstrap. |
| `AWS_ARTIFACT_BUCKET` | Bucket criptografado de artefatos retornado pela pilha bootstrap. |
| `MONTHLY_BUDGET_AMOUNT` | Orçamento mensal positivo em USD. |
| `ACTUAL_THRESHOLD_PERCENT` | Percentual de alerta de custo real entre `0` e `100`. |
| `FORECAST_THRESHOLD_AMOUNT` | Valor positivo do alerta de custo previsto em USD. |

### 3. Configurar Secrets do repositório privado

| Secret | Finalidade |
| --- | --- |
| `OKX_API_KEY` | Chave de API da OKX somente leitura. |
| `OKX_API_SECRET` | Segredo da API da OKX. |
| `OKX_API_PASSPHRASE` | Frase secreta da API da OKX. |
| `GMAIL_USER` | Endereço remetente do Gmail. |
| `GMAIL_APP_PASSWORD` | Senha de app do Gmail. |
| `REPORT_RECIPIENT` | Destinatário do relatório e dos alertas. |
| `DCA_START_DATE` | Data inicial do DCA no formato `YYYY-MM-DD`. |
| `DCA_DAILY_AMOUNT` | Meta diária positiva em formato decimal. |

O workflow de implantação de exemplo grava as credenciais da exchange e do Gmail em parâmetros SSM `SecureString`. As configurações de DCA e o destinatário são enviados ao CloudFormation sem valores versionados no código-fonte.

### 4. Ativar somente no repositório privado

Copie os arquivos de exemplo revisados para o diretório `.github/workflows/` do repositório privado e acione manualmente `Deploy AWS BTC Report`. Os jobs executam a suíte de testes unitários, validam e compilam a aplicação SAM, assumem a role da AWS por OIDC, sincronizam parâmetros criptografados e implantam as pilhas da aplicação e do orçamento.

---

<a id="configuration"></a>

## ⚙️ Configuração

### Ambiente de execução

| Nome | Necessário para | Observações |
| --- | --- | --- |
| `OKX_API_KEY` | todas as execuções | A permissão somente leitura é suficiente. |
| `OKX_API_SECRET` | todas as execuções | Mantenha fora do controle de versão. |
| `OKX_API_PASSPHRASE` | todas as execuções | Mantenha fora do controle de versão. |
| `DCA_START_DATE` | todas as execuções | Valor obrigatório em `YYYY-MM-DD`; não há fallback versionado no código-fonte. |
| `DCA_DAILY_AMOUNT` | todas as execuções | Decimal positivo obrigatório; não há fallback versionado no código-fonte. |
| `GMAIL_USER` | entrega de e-mail | Endereço remetente do Gmail. |
| `GMAIL_APP_PASSWORD` | entrega de e-mail | Aceita senha de app com espaços. |
| `REPORT_RECIPIENT` | entrega de e-mail | Obrigatório; o runtime não contém fallback para um endereço pessoal. |

### Parâmetros SAM

| Parâmetro | Finalidade |
| --- | --- |
| `AlertEmail` | Endereço para notificações do SNS e do orçamento. |
| `ReportRecipient` | Destinatário do relatório diário. |
| `DcaStartDate` | Primeira data do DCA acumulado. |
| `DcaDailyAmount` | Meta diária usada no cálculo de progresso. |
| `MonthlyBudgetAmount` | Orçamento mensal da implantação em USD. |
| `ActualThresholdPercent` | Percentual de alerta de custo real. |
| `ForecastThresholdAmount` | Valor do alerta de custo previsto. |

Valores de e-mail, DCA e orçamento não têm padrões versionados no código-fonte.

---

<a id="safety-boundaries"></a>

## 🛡️ Limites de segurança

- `OkxClient` expõe somente requisições `GET` autenticadas.
- Não existe método para enviar ordens, sacar, transferir ou negociar ativos.
- Use uma chave de API da OKX restrita à permissão de leitura.
- Este repositório público não tem workflows ativos do GitHub Actions e não recebe Secrets ou Variables reais.
- Os arquivos em `examples/github-actions/` permanecem inertes até serem copiados para `.github/workflows/` em outro local.
- Um repositório privado de implantação pode usar credenciais OIDC temporárias vinculadas ao proprietário, repositório e branch exatos.
- As credenciais da exchange e do Gmail são armazenadas como valores SSM `SecureString`.
- `.env` e `.env.*` são ignorados pelo Git.
- Cada captura enviada recebe cabeçalhos determinísticos para reconciliação.
- As alterações de estado no DynamoDB usam atualizações condicionais para reduzir envios duplicados por concorrência.
- A limpeza do Gmail pesquisa somente os relatórios do projeto de ontem e preserva o mais recente.
- Uma falha na limpeza da caixa de correio não bloqueia a verificação atual do relatório.
- A saída da simulação e o conteúdo do e-mail incluem informações financeiras; trate ambos como dados privados.

Nunca envie ao controle de versão valores reais de ambiente, saídas do CloudFormation, identificadores de conta, capturas da caixa de correio ou relatórios gerados.

---

<a id="project-structure"></a>

## 📂 Estrutura do projeto

```text
.
├── okx_btc_report.py                 # cliente OKX, cálculos, renderização e SMTP
├── aws_lambda_handler.py              # agendamento, estado, tentativas e limpeza IMAP
├── template.yaml                      # pilha SAM da aplicação
├── infra/
│   ├── bootstrap.yaml                 # roles OIDC e bucket de artefatos
│   └── budget.yaml                    # alertas mensais de custo opcionais
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # exemplo inerte de implantação privada
│   └── deploy-aws.yml                 # exemplo inerte de implantação OIDC
├── docs/lang/
│   └── README_{ZH,ES,DE,JA,RU,PT,KO}.md # traduções completas
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

Relatórios gerados, arquivos de ambiente locais, saídas de implantação, credenciais e notas de planejamento permanecem fora do repositório.

---

<a id="tests"></a>

## 🧪 Testes

Execute a suíte local completa:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

Verifique a sintaxe do código-fonte sem importar os módulos da aplicação:

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

Quando as ferramentas opcionais estiverem instaladas:

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

Os testes do repositório cobrem cálculos, renderização, análise da API, construção de e-mails, impressões digitais de capturas, transições de estado, reconciliação com Gmail, escopo da limpeza, payloads do agendador e restrições de infraestrutura.

---

<a id="limitations"></a>

## 📌 Limitações

- O `fills-history` da OKX tem um horizonte de consulta finito; implantações de longa duração podem precisar persistir as operações.
- As stablecoins são tratadas como uma unidade de valor em USD, então desvios temporários de paridade não são modelados.
- O lucro ou prejuízo usa o ticker BTC-USDT mais recente no momento do relatório.
- Os saldos cobrem ativos compatíveis das contas de trading e funding; Earn e outros produtos ficam fora do escopo.
- Gmail, OKX e a rede pública continuam sendo dependências externas.
- Uma compra feita após a última verificação agendada pode não entrar no relatório do dia.
- Uma interrupção após o sucesso do SMTP e antes da gravação no DynamoDB ainda pode criar um duplicado raro; cabeçalhos determinísticos, reconciliação e limpeza no dia seguinte reduzem esse risco.
- Os nomes de recursos cloud nos modelos fornecidos são fixos para este projeto de exemplo e podem entrar em conflito com uma implantação existente.
- Este projeto relata dados da conta e não oferece aconselhamento financeiro.

---

<a id="license"></a>

## 📄 Licença

Distribuído sob a [Licença MIT](../../LICENSE).
