<div align="center">

# Informe diario de BTC en OKX

### *Convierte el historial de compras de BTC de solo lectura en un informe programado por correo y sin duplicados.*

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

📊 &nbsp;El seguimiento manual del DCA se desvía entre ejecuciones, comisiones y ventanas temporales.<br>
🔁 &nbsp;Los reintentos pueden duplicar informes después de entregar correctamente un correo.<br>
🔐 &nbsp;Un despliegue serverless necesita secretos sin depender de claves de AWS de larga duración.

</td></tr>
</table>

### ✨ El proyecto lee ejecuciones spot de BTC compatibles, calcula el progreso de un plan DCA configurable y envía por Gmail un informe en texto plano y HTML.

Este repositorio público es una plantilla de código fuente inerte. No contiene workflows activos de GitHub Actions, identidades de despliegue, credenciales de cuenta ni automatización alojada. Mantén la ejecución real en un repositorio privado de despliegue.

**Scheduler → SQS → Lambda → datos de OKX de solo lectura → informe de Gmail sin duplicados**

<br>

[✨ Funciones](#highlights) · [🗺 Flujo](#workflow) · [📊 Informe](#report-content) · [⚡ Inicio rápido](#quick-start) · [🔐 Despliegue privado](#private-deployment-template) · [⚙️ Configuración](#configuration) · [🛡️ Seguridad](#safety-boundaries) · [🧪 Pruebas](#tests) · [📌 Limitaciones](#limitations) · [🌐 Idiomas](#languages)

<a id="languages"></a>

[**English**](../../README.md) · [**简体中文**](README_ZH.md) · [**Español**](README_ES.md) · [**Deutsch**](README_DE.md) · [**日本語**](README_JA.md) · [**Русский**](README_RU.md) · [**Português**](README_PT.md) · [**한국어**](README_KO.md)

</div>

---

<a id="highlights"></a>

## ✨ Funciones destacadas

| Capacidad | Qué hace | Evidencia |
| --- | --- | --- |
| **Acceso de solo lectura al exchange** | Usa solicitudes `GET` autenticadas de OKX para consultar ejecuciones y saldos, además del ticker público BTC-USDT. | `OkxClient.get()` en `okx_btc_report.py` |
| **Plan DCA configurable** | Lee la fecha de inicio y el objetivo diario desde variables de entorno o parámetros de despliegue. | `dca_plan_from_env()` |
| **Entrega adaptativa** | Envía al detectar la primera compra, vuelve a enviar cuando aumenta la instantánea de BTC y emite un informe final si no hubo compras. | `process_record()` |
| **Conciliación de reintentos** | Usa cabeceras de informe deterministas y búsquedas en Gmail para reconocer un correo entregado antes de completar la escritura del estado. | `gmail_report_exists()` |
| **Limpieza acotada** | La primera comprobación diaria puede mover a la papelera de Gmail los informes duplicados más antiguos de ayer. | `cleanup_yesterday_reports()` |
| **Ejemplos de despliegue inertes** | Los archivos operativos de Actions están fuera de `.github/workflows` y nunca se ejecutan en este repositorio público. | `examples/github-actions/` |

La lógica de negocio usa la biblioteca estándar de Python. El entorno administrado de AWS Lambda proporciona `boto3`.

---

<a id="workflow"></a>

## 🗺 Flujo de trabajo

```mermaid
flowchart LR
    A([Programación]) --> B[Cola + Lambda] --> C[Leer secretos + ejecuciones]
    C --> D{¿Enviar?}
    D -->|sí| E[Crear + SMTP] --> F([Entregado])
    D -->|no| G[Silencio / final]
    B --> H[Estado CAS]
    B -. comprobar reintento .-> I[Conciliar por IMAP] --> H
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

La plantilla SAM predeterminada programa cuatro comprobaciones en `Asia/Shanghai`:

| Hora local | Comportamiento si todavía no existe un informe |
| --- | --- |
| `12:30` | Comprueba compras y limpia los informes duplicados de ayer correspondientes al proyecto. |
| `17:00` | Comprueba una primera compra o una instantánea de BTC mayor en el mismo día. |
| `21:30` | Repite la comprobación adaptativa. |
| `23:59` | Envía un informe final si el día sigue sin compras y sin informe. |

Las ejecuciones repetidas con la misma instantánea permanecen en silencio.

---

<a id="report-content"></a>

## 📊 Contenido del informe

Cada informe incluye:

- gasto de BTC de hoy, BTC recibido y precio medio de compra;
- agregados móviles de 7 y 30 días;
- resultados acumulados desde la fecha de inicio del DCA configurada;
- beneficio o pérdida calculado con el ticker BTC-USDT actual;
- gasto planificado, gasto real y diferencia del DCA;
- saldos de stablecoins reconocidas en las cuentas de trading y fondos.

Los instrumentos spot compatibles son `BTC-USD`, `BTC-USDT` y `BTC-USDC`. Las comisiones pagadas en stablecoins aumentan el gasto y las pagadas en BTC reducen el BTC recibido.

El informe omite deliberadamente las tenencias totales de BTC, el precio medio de entrada de la cartera, los saldos de Earn, los swaps, las operaciones de Convert y los pares de BTC que no utilizan stablecoins.

---

<a id="quick-start"></a>

## ⚡ Inicio rápido

### Requisitos

- Python 3.12
- una clave API de OKX con permiso exclusivo de lectura
- una cuenta de Gmail con verificación en dos pasos y contraseña de aplicación
- variables de entorno suministradas fuera del repositorio

La ejecución local no requiere instalar paquetes.

### Configurar una simulación local

Ejemplo para PowerShell:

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

`--dry-run` sigue contactando con OKX e imprime el informe HTML generado en la terminal. No se conecta a Gmail. Trata la salida de la terminal como datos financieros.

Para enviar el correo, ejecuta el comando sin `--dry-run`.

---

<a id="private-deployment-template"></a>

## 🔐 Plantilla de despliegue privado

La ruta de despliegue de ejemplo usa AWS SAM, EventBridge Scheduler, SQS, Lambda, DynamoDB, SSM Parameter Store, SNS, CloudWatch y, de forma opcional, AWS Budget.

Este repositorio público no incluye deliberadamente un directorio `.github/workflows`. Los archivos de `examples/github-actions/` son material de referencia inerte. Cópialos y revísalos únicamente dentro de un repositorio privado de despliegue que sea propietario de los Secrets, Variables y la relación de confianza de AWS reales.

### 1. Preparar la identidad de despliegue

Desde el repositorio privado de despliegue, despliega `infra/bootstrap.yaml` una vez e indica expresamente la identidad de dicho repositorio:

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

La plantilla restringe el sujeto de confianza de OIDC a ese propietario, repositorio y rama.

Una cuenta de AWS solo puede tener un proveedor OIDC de GitHub Actions para la misma URL de proveedor. Reutiliza uno existente o adapta la plantilla bootstrap si tu cuenta ya dispone de uno.

### 2. Configurar Variables del repositorio privado

| Variable | Propósito |
| --- | --- |
| `AWS_REGION` | Región que usa la pila de la aplicación. Las plantillas incluidas apuntan a Singapur. |
| `AWS_DEPLOY_ROLE_ARN` | Rol de despliegue OIDC devuelto por la pila bootstrap. |
| `AWS_CLOUDFORMATION_ROLE_ARN` | Rol de ejecución de CloudFormation devuelto por la pila bootstrap. |
| `AWS_ARTIFACT_BUCKET` | Bucket cifrado de artefactos devuelto por la pila bootstrap. |
| `MONTHLY_BUDGET_AMOUNT` | Presupuesto mensual positivo en USD. |
| `ACTUAL_THRESHOLD_PERCENT` | Porcentaje de alerta de coste real entre `0` y `100`. |
| `FORECAST_THRESHOLD_AMOUNT` | Importe positivo de alerta de coste previsto en USD. |

### 3. Configurar Secrets del repositorio privado

| Secret | Propósito |
| --- | --- |
| `OKX_API_KEY` | Clave API de OKX de solo lectura. |
| `OKX_API_SECRET` | Secreto de la API de OKX. |
| `OKX_API_PASSPHRASE` | Frase de contraseña de la API de OKX. |
| `GMAIL_USER` | Dirección remitente de Gmail. |
| `GMAIL_APP_PASSWORD` | Contraseña de aplicación de Gmail. |
| `REPORT_RECIPIENT` | Destinatario del informe y las alertas. |
| `DCA_START_DATE` | Fecha de inicio del DCA con formato `YYYY-MM-DD`. |
| `DCA_DAILY_AMOUNT` | Objetivo diario positivo en formato decimal. |

El workflow de despliegue de ejemplo escribe las credenciales del exchange y Gmail en parámetros SSM `SecureString`. Los ajustes del DCA y el destinatario se pasan a CloudFormation sin almacenar valores en el código fuente.

### 4. Activar solo en el repositorio privado

Copia los archivos de ejemplo revisados al directorio `.github/workflows/` del repositorio privado y activa manualmente `Deploy AWS BTC Report`. Sus jobs ejecutan la suite unitaria, validan y construyen la aplicación SAM, asumen el rol de AWS mediante OIDC, sincronizan parámetros cifrados y despliegan las pilas de aplicación y presupuesto.

---

<a id="configuration"></a>

## ⚙️ Configuración

### Entorno de ejecución

| Nombre | Necesario para | Notas |
| --- | --- | --- |
| `OKX_API_KEY` | todas las ejecuciones | Basta con permiso de solo lectura. |
| `OKX_API_SECRET` | todas las ejecuciones | Mantenlo fuera del control de código fuente. |
| `OKX_API_PASSPHRASE` | todas las ejecuciones | Mantenlo fuera del control de código fuente. |
| `DCA_START_DATE` | todas las ejecuciones | Valor obligatorio `YYYY-MM-DD`; no existe un valor alternativo en el código fuente. |
| `DCA_DAILY_AMOUNT` | todas las ejecuciones | Decimal positivo obligatorio; no existe un valor alternativo en el código fuente. |
| `GMAIL_USER` | entrega de correo | Dirección remitente de Gmail. |
| `GMAIL_APP_PASSWORD` | entrega de correo | Se aceptan contraseñas de aplicación con espacios. |
| `REPORT_RECIPIENT` | entrega de correo | Obligatorio; el runtime no incluye una dirección personal alternativa. |

### Parámetros de SAM

| Parámetro | Propósito |
| --- | --- |
| `AlertEmail` | Dirección para notificaciones de SNS y presupuesto. |
| `ReportRecipient` | Destinatario del informe diario. |
| `DcaStartDate` | Primera fecha del DCA acumulado. |
| `DcaDailyAmount` | Objetivo diario usado para calcular el progreso. |
| `MonthlyBudgetAmount` | Presupuesto mensual del despliegue en USD. |
| `ActualThresholdPercent` | Porcentaje de alerta de coste real. |
| `ForecastThresholdAmount` | Importe de alerta de coste previsto. |

Los valores de correo, DCA y presupuesto no tienen valores predeterminados en el código fuente.

---

<a id="safety-boundaries"></a>

## 🛡️ Límites de seguridad

- `OkxClient` solo expone solicitudes `GET` autenticadas.
- No existe ningún método para crear órdenes, retirar, transferir o negociar activos.
- Usa una clave API de OKX restringida al permiso de lectura.
- Este repositorio público no tiene workflows activos de GitHub Actions ni recibe Secrets o Variables reales.
- Los archivos de `examples/github-actions/` permanecen inertes hasta que alguien los copie a `.github/workflows/` en otro lugar.
- Un repositorio privado de despliegue puede usar credenciales OIDC temporales vinculadas a su propietario, repositorio y rama exactos.
- Las credenciales del exchange y Gmail se almacenan como valores SSM `SecureString`.
- Git ignora `.env` y `.env.*`.
- Cada instantánea enviada recibe cabeceras de informe deterministas para su conciliación.
- Los cambios de estado de DynamoDB usan actualizaciones condicionales para reducir los envíos duplicados por concurrencia.
- La limpieza de Gmail busca solo los informes del proyecto de ayer y conserva el más reciente.
- Un fallo al limpiar el buzón no bloquea la comprobación actual del informe.
- La salida de la simulación y el contenido del correo incluyen información financiera; trata ambos como datos privados.

Nunca confirmes en Git valores reales del entorno, salidas de CloudFormation, identificadores de cuenta, capturas del buzón ni informes generados.

---

<a id="project-structure"></a>

## 📂 Estructura del proyecto

```text
.
├── okx_btc_report.py                 # cliente OKX, cálculos, renderizado y SMTP
├── aws_lambda_handler.py              # programación, estado, reintentos y limpieza IMAP
├── template.yaml                      # pila SAM de la aplicación
├── infra/
│   ├── bootstrap.yaml                 # roles OIDC y bucket de artefactos
│   └── budget.yaml                    # alertas mensuales de coste opcionales
├── examples/github-actions/
│   ├── daily-okx-btc-report.yml       # ejemplo inerte de despliegue privado
│   └── deploy-aws.yml                 # ejemplo inerte de despliegue OIDC
├── docs/lang/
│   └── README_{ZH,ES,DE,JA,RU,PT,KO}.md # traducciones completas
└── tests/
    ├── test_okx_btc_report.py
    ├── test_aws_lambda_handler.py
    └── test_infrastructure_templates.py
```

Los informes generados, los archivos de entorno locales, las salidas de despliegue, las credenciales y las notas de planificación permanecen fuera del repositorio.

---

<a id="tests"></a>

## 🧪 Pruebas

Ejecuta la suite local completa:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

Comprueba la sintaxis del código fuente sin importar los módulos de la aplicación:

```bash
python -c "import ast, pathlib; [ast.parse(path.read_text(encoding='utf-8')) for path in pathlib.Path('.').glob('*.py')]"
```

Cuando estén instaladas las herramientas opcionales:

```bash
ruff check .
cfn-lint template.yaml infra/bootstrap.yaml infra/budget.yaml
actionlint
sam validate --lint
sam build
```

Las pruebas del repositorio cubren cálculos, renderizado, análisis de la API, construcción de correos, huellas de instantáneas, transiciones de estado, conciliación con Gmail, alcance de la limpieza, payloads del programador y restricciones de infraestructura.

---

<a id="limitations"></a>

## 📌 Limitaciones

- `fills-history` de OKX tiene un horizonte de consulta finito; los despliegues de larga duración pueden necesitar persistencia de operaciones.
- Las stablecoins se tratan como una unidad de valor en USD, por lo que no se modelan desvinculaciones temporales.
- El beneficio y la pérdida usan el último ticker BTC-USDT disponible al crear el informe.
- Los saldos cubren los activos compatibles de las cuentas de trading y fondos; Earn y otros productos quedan fuera del alcance.
- Gmail, OKX y las redes públicas siguen siendo dependencias externas.
- Una compra realizada después de la última comprobación programada puede quedar fuera del informe de ese día.
- Si se interrumpe el proceso tras el éxito de SMTP y antes de escribir en DynamoDB, todavía puede aparecer algún duplicado poco frecuente; las cabeceras deterministas, la conciliación y la limpieza del día siguiente reducen este riesgo.
- Los nombres de recursos cloud de las plantillas incluidas son fijos para este proyecto de ejemplo y pueden entrar en conflicto con un despliegue existente.
- Este proyecto informa sobre datos de la cuenta y no ofrece asesoramiento financiero.

---

<a id="license"></a>

## 📄 Licencia

Publicado bajo la [Licencia MIT](../../LICENSE).
