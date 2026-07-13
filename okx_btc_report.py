from __future__ import annotations

import argparse
import base64
import hashlib
import html
import hmac
import json
import os
import smtplib
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from email.message import EmailMessage
from typing import Iterable
from zoneinfo import ZoneInfo


BEIJING = ZoneInfo("Asia/Shanghai")
OKX_BASE_URL = "https://www.okx.com"
USER_AGENT = "okx-btc-daily-report/1.0"
STABLE_QUOTES = {
    "USD",
    "USDG",
    "USDT",
    "USDC",
    "DAI",
    "FDUSD",
    "TUSD",
    "USDE",
    "PYUSD",
}
BTC_SPOT_INST_IDS = ("BTC-USD", "BTC-USDT", "BTC-USDC")
REPORT_DATE_HEADER = "X-OKX-BTC-Report-Date"
REPORT_VERSION_HEADER = "X-OKX-BTC-Report-Version"
SMTP_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class Period:
    label: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class TradeLot:
    timestamp: datetime
    spend_u: Decimal
    btc: Decimal
    source: str
    estimated: bool = False
    trade_id: str = ""


@dataclass(frozen=True)
class Aggregate:
    spend_u: Decimal
    btc: Decimal
    avg_price: Decimal | None
    has_estimate: bool
    has_btc_fee: bool


@dataclass(frozen=True)
class DcaPlan:
    start: datetime
    daily_amount: Decimal


class OkxError(RuntimeError):
    pass


def trade_lots_fingerprint(lots: Iterable[TradeLot]) -> str:
    ordered = sorted(
        lots,
        key=lambda lot: (
            lot.trade_id,
            lot.timestamp,
            lot.source,
            lot.btc,
            lot.spend_u,
            lot.estimated,
        ),
    )
    payload = [
        {
            "timestamp": lot.timestamp.astimezone(BEIJING).isoformat(),
            "trade_id": lot.trade_id,
            "spend_u": format(lot.spend_u, "f"),
            "btc": format(lot.btc, "f"),
            "source": lot.source,
            "estimated": lot.estimated,
        }
        for lot in ordered
    ]
    return hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def decimal_from(value: str | int | float | Decimal) -> Decimal:
    return Decimal(str(value))


def parse_okx_ms(ms: str | int) -> datetime:
    return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).astimezone(BEIJING)


def to_okx_ms(dt: datetime) -> str:
    return str(int(dt.astimezone(timezone.utc).timestamp() * 1000))


def format_money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def format_btc(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP))


def normalize_gmail_app_password(value: str) -> str:
    return "".join(ch for ch in value if ch not in {" ", "-"})


def quote_ccy(inst_id: str) -> str:
    parts = inst_id.split("-")
    return parts[1] if len(parts) >= 2 else ""


def parse_okx_btc_fill(raw: dict) -> TradeLot | None:
    if raw.get("side") != "buy":
        return None
    if raw.get("instType") and raw.get("instType") != "SPOT":
        return None
    inst_id = raw.get("instId", "")
    if not inst_id.startswith("BTC-"):
        return None
    quote = raw.get("tradeQuoteCcy") or quote_ccy(inst_id)
    if quote not in STABLE_QUOTES:
        return None

    size_btc = decimal_from(raw["fillSz"])
    price = decimal_from(raw["fillPx"])
    spend = size_btc * price
    fee = abs(decimal_from(raw.get("fee", "0")))
    fee_ccy = raw.get("feeCcy", "")

    btc_received = size_btc
    if fee_ccy == "BTC":
        btc_received -= fee
    elif fee_ccy in STABLE_QUOTES:
        spend += fee

    return TradeLot(
        timestamp=parse_okx_ms(raw["fillTime"]),
        spend_u=spend,
        btc=btc_received,
        source="spot",
        estimated=False,
        trade_id=f"{inst_id}:{raw.get('tradeId') or ''}",
    )


def aggregate_period(lots: Iterable[TradeLot], period: Period) -> Aggregate:
    selected = [lot for lot in lots if period.start <= lot.timestamp <= period.end]
    spend = sum((lot.spend_u for lot in selected), Decimal("0"))
    btc = sum((lot.btc for lot in selected), Decimal("0"))
    avg = spend / btc if btc > 0 else None
    return Aggregate(
        spend_u=spend,
        btc=btc,
        avg_price=avg,
        has_estimate=any(lot.estimated for lot in selected),
        has_btc_fee=True,
    )


def dca_plan_from_env() -> DcaPlan:
    start_text = os.environ.get("DCA_START_DATE")
    amount_text = os.environ.get("DCA_DAILY_AMOUNT")
    if not start_text:
        raise RuntimeError("DCA_START_DATE is required")
    if not amount_text:
        raise RuntimeError("DCA_DAILY_AMOUNT is required")
    try:
        start = datetime.strptime(start_text, "%Y-%m-%d").replace(tzinfo=BEIJING)
    except ValueError as exc:
        raise RuntimeError("DCA_START_DATE must use YYYY-MM-DD format") from exc
    try:
        daily_amount = Decimal(amount_text)
    except InvalidOperation as exc:
        raise RuntimeError("DCA_DAILY_AMOUNT must be a decimal number") from exc
    if not daily_amount.is_finite() or daily_amount <= 0:
        raise RuntimeError("DCA_DAILY_AMOUNT must be greater than zero")
    return DcaPlan(start=start, daily_amount=daily_amount)


def dca_elapsed_days(run_at: datetime, dca_plan: DcaPlan | None = None) -> int:
    dca_plan = dca_plan or dca_plan_from_env()
    start_date = dca_plan.start.date()
    days = (run_at.astimezone(BEIJING).date() - start_date).days + 1
    return max(days, 0)


def dca_expected_spend(run_at: datetime, dca_plan: DcaPlan | None = None) -> Decimal:
    dca_plan = dca_plan or dca_plan_from_env()
    return Decimal(dca_elapsed_days(run_at, dca_plan)) * dca_plan.daily_amount


def periods_for(run_at: datetime, dca_plan: DcaPlan | None = None) -> list[Period]:
    dca_plan = dca_plan or dca_plan_from_env()
    run_at = run_at.astimezone(BEIJING)
    today_start = datetime(run_at.year, run_at.month, run_at.day, tzinfo=BEIJING)
    return [
        Period("今日", today_start, run_at),
        Period("近7天", today_start - timedelta(days=6), run_at),
        Period("近30天", today_start - timedelta(days=29), run_at),
        Period("累计", dca_plan.start, run_at),
        Period("定投", dca_plan.start, run_at),
    ]


def signed_money(value: Decimal) -> str:
    sign = "+" if value >= 0 else ""
    return f"{sign}{format_money(value)}"


def signed_percent(value: Decimal) -> str:
    sign = "+" if value >= 0 else ""
    return f"{sign}{format_money(value)}%"


def profit_loss(aggregate: Aggregate, current_btc_price: Decimal | None) -> tuple[Decimal, Decimal] | None:
    if current_btc_price is None or aggregate.btc <= 0 or aggregate.spend_u <= 0:
        return None
    profit = aggregate.btc * current_btc_price - aggregate.spend_u
    percent = profit / aggregate.spend_u * Decimal("100")
    return profit, percent


def profit_loss_value_text(aggregate: Aggregate, current_btc_price: Decimal | None) -> str:
    values = profit_loss(aggregate, current_btc_price)
    if values is None:
        return "-"
    profit, percent = values
    return f"{signed_money(profit)} U ({signed_percent(percent)})"


def aggregate_items(
    aggregate: Aggregate,
    current_btc_price: Decimal | None = None,
    include_profit_loss: bool = False,
) -> list[str]:
    if aggregate.btc <= 0 or aggregate.avg_price is None:
        return ["无买入"]
    items = [
        f"花费 {format_money(aggregate.spend_u)} U",
        f"买入 {format_btc(aggregate.btc)} BTC",
        f"均价 {format_money(aggregate.avg_price)} U/BTC",
    ]
    if include_profit_loss:
        items.append(f"盈亏 {profit_loss_value_text(aggregate, current_btc_price)}")
    return items


def plain_section(title: str, items: Iterable[str]) -> str:
    bullets = "\n".join(f"- {item}" for item in items)
    return f"{title}\n{bullets}"


def aggregate_cells(
    aggregate: Aggregate,
    current_btc_price: Decimal | None = None,
    include_profit_loss: bool = False,
) -> tuple[str, str, str, str]:
    if aggregate.btc <= 0 or aggregate.avg_price is None:
        return ("无买入", "-", "-", "-")
    pnl = profit_loss_value_text(aggregate, current_btc_price) if include_profit_loss else "-"
    return (
        f"{format_money(aggregate.spend_u)} U",
        f"{format_btc(aggregate.btc)} BTC",
        f"{format_money(aggregate.avg_price)} U/BTC",
        pnl,
    )


def dca_diff_phrase(diff: Decimal) -> str:
    if diff > 0:
        return f"多买 {format_money(diff)} U"
    if diff < 0:
        return f"少买 {format_money(abs(diff))} U"
    return "刚好持平"


def build_report(
    run_at: datetime,
    lots: Iterable[TradeLot],
    stablecoin_balance: Decimal | None = None,
    current_btc_price: Decimal | None = None,
    dca_plan: DcaPlan | None = None,
) -> str:
    lots = list(lots)
    dca_plan = dca_plan or dca_plan_from_env()
    periods = periods_for(run_at, dca_plan)
    today, week, month, cumulative, dca = [aggregate_period(lots, period) for period in periods]
    elapsed_days = dca_elapsed_days(run_at, dca_plan)
    expected = dca_expected_spend(run_at, dca_plan)
    diff = dca.spend_u - expected
    balance_text = stablecoin_balance_line(stablecoin_balance)

    return "\n\n".join(
        [
            f"BTC 定投日报｜截至北京时间 {run_at.astimezone(BEIJING):%H:%M}",
            plain_section("今日", aggregate_items(today)),
            plain_section("近7天", aggregate_items(week, current_btc_price, include_profit_loss=True)),
            plain_section("近30天", aggregate_items(month, current_btc_price, include_profit_loss=True)),
            plain_section("累计", aggregate_items(cumulative, current_btc_price, include_profit_loss=True)),
            plain_section(
                f"{format_money(dca_plan.daily_amount)} U/天定投计划至今{elapsed_days}天",
                [
                    f"应买 {format_money(expected)} U",
                    f"实买 {format_money(dca.spend_u)} U",
                    dca_diff_phrase(diff),
                ],
            ),
            balance_text,
        ]
    )


def stablecoin_balance_line(stablecoin_balance: Decimal | None) -> str:
    if stablecoin_balance is None:
        return "剩余稳定币读取失败"
    return f"剩余稳定币 {format_money(stablecoin_balance)} U"


def diff_color(diff: Decimal) -> str:
    if diff > 0:
        return "#047857"
    if diff < 0:
        return "#b45309"
    return "#374151"


def profit_loss_display_color(aggregate: Aggregate, current_btc_price: Decimal | None) -> str:
    values = profit_loss(aggregate, current_btc_price)
    if values is None:
        return "#6b7280"
    profit, _percent = values
    return diff_color(profit)


def html_metric_row(
    label: str,
    aggregate: Aggregate,
    current_btc_price: Decimal | None,
    include_profit_loss: bool,
) -> str:
    spend, btc, avg, pnl = aggregate_cells(aggregate, current_btc_price, include_profit_loss)
    pnl_color = profit_loss_display_color(aggregate, current_btc_price) if include_profit_loss else "#6b7280"
    return (
        "<tr>"
        f'<td style="padding:12px 10px; border-top:1px solid #e5e7eb;"><strong>{html.escape(label)}</strong></td>'
        f'<td style="padding:12px 10px; border-top:1px solid #e5e7eb; text-align:right;">{html.escape(spend)}</td>'
        f'<td style="padding:12px 10px; border-top:1px solid #e5e7eb; text-align:right;">{html.escape(btc)}</td>'
        f'<td style="padding:12px 10px; border-top:1px solid #e5e7eb; text-align:right;">{html.escape(avg)}</td>'
        f'<td style="padding:12px 10px; border-top:1px solid #e5e7eb; '
        f'text-align:right; color:{pnl_color}; font-weight:700;">'
        f'{html.escape(pnl)}</td>'
        "</tr>"
    )


def html_metrics_table(
    rows: Iterable[tuple[str, Aggregate, bool]],
    current_btc_price: Decimal | None,
) -> str:
    body = "".join(
        html_metric_row(label, aggregate, current_btc_price, include_profit_loss)
        for label, aggregate, include_profit_loss in rows
    )
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse; margin:0 0 18px 0; background:#ffffff; '
        'border:1px solid #e5e7eb; border-radius:8px; overflow:hidden;">'
        "<thead>"
        '<tr style="background:#f9fafb; color:#374151; font-size:13px;">'
        '<th style="padding:10px; text-align:left;">周期</th>'
        '<th style="padding:10px; text-align:right;">花费</th>'
        '<th style="padding:10px; text-align:right;">买入</th>'
        '<th style="padding:10px; text-align:right;">均价</th>'
        '<th style="padding:10px; text-align:right;">盈亏</th>'
        "</tr>"
        "</thead>"
        f"<tbody>{body}</tbody>"
        "</table>"
    )


def html_plan_table(title: str, expected: Decimal, actual: Decimal, diff: Decimal) -> str:
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse; margin:0; background:#ffffff; border:1px solid #e5e7eb; '
        'border-radius:8px; overflow:hidden;">'
        "<tbody>"
        f'<tr><td colspan="2" style="padding:12px 12px 8px 12px;"><strong>{html.escape(title)}</strong></td></tr>'
        f'<tr><td style="padding:8px 12px; color:#6b7280;">应买</td>'
        f'<td style="padding:8px 12px; text-align:right;">{format_money(expected)} U</td></tr>'
        f'<tr><td style="padding:8px 12px; color:#6b7280;">实买</td>'
        f'<td style="padding:8px 12px; text-align:right;">{format_money(actual)} U</td></tr>'
        f'<tr><td style="padding:8px 12px 14px 12px; color:#6b7280;">差额</td>'
        f'<td style="padding:8px 12px 14px 12px; text-align:right; color:{diff_color(diff)}; font-weight:700;">'
        f'{html.escape(dca_diff_phrase(diff))}</td></tr>'
        "</tbody>"
        "</table>"
    )


def build_report_html(
    run_at: datetime,
    lots: Iterable[TradeLot],
    stablecoin_balance: Decimal | None = None,
    current_btc_price: Decimal | None = None,
    dca_plan: DcaPlan | None = None,
) -> str:
    lots = list(lots)
    dca_plan = dca_plan or dca_plan_from_env()
    periods = periods_for(run_at, dca_plan)
    today, week, month, cumulative, dca = [aggregate_period(lots, period) for period in periods]
    elapsed_days = dca_elapsed_days(run_at, dca_plan)
    expected = dca_expected_spend(run_at, dca_plan)
    diff = dca.spend_u - expected

    return "\n".join(
        [
            '<!doctype html>',
            '<html lang="zh-CN">',
            '<body style="margin:0; padding:0; background:#f3f4f6; color:#111827;">',
            '<div style="max-width:640px; margin:0 auto; padding:24px 14px; '
            'font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif; font-size:15px;">',
            '<div style="background:#ffffff; border:1px solid #e5e7eb; border-radius:10px; padding:22px;">',
            f'<h4 style="margin:0 0 4px 0; font-size:20px; line-height:1.35;">'
            f'BTC 定投日报｜截至北京时间 {run_at.astimezone(BEIJING):%H:%M}</h4>',
            '<p style="margin:0 0 18px 0; color:#6b7280; font-size:13px;">买入统计和定投进度</p>',
            html_metrics_table(
                [
                    ("今日", today, False),
                    ("近7天", week, True),
                    ("近30天", month, True),
                    ("累计", cumulative, True),
                ],
                current_btc_price,
            ),
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse;">',
            "<tr>",
            '<td style="vertical-align:top; padding:0 8px 0 0; width:60%;">',
            html_plan_table(
                f"{format_money(dca_plan.daily_amount)} U/天定投计划至今{elapsed_days}天",
                expected,
                dca.spend_u,
                diff,
            ),
            "</td>",
            '<td style="vertical-align:top; padding:0 0 0 8px; width:40%;">',
            '<div style="background:#eef6ff; border:1px solid #bfdbfe; border-radius:8px; padding:14px 16px;">',
            '<div style="font-size:13px; color:#1f4f82; margin-bottom:6px;">剩余稳定币</div>',
            f'<div style="font-size:22px; line-height:1.25; font-weight:800; color:#0f172a;">'
            f'{html.escape(format_money(stablecoin_balance))} U</div>'
            if stablecoin_balance is not None
            else '<div style="font-size:16px; line-height:1.35; font-weight:700; color:#92400e;">读取失败</div>',
            "</div>",
            "</td>",
            "</tr>",
            "</table>",
            "</div>",
            "</div>",
            "</body>",
            "</html>",
        ]
    )


class OkxClient:
    def __init__(self, api_key: str, api_secret: str, passphrase: str, base_url: str = OKX_BASE_URL):
        self.api_key = api_key
        self.api_secret = api_secret
        self.passphrase = passphrase
        self.base_url = base_url.rstrip("/")

    def _timestamp(self) -> str:
        return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _headers(self, method: str, request_path: str, body: str = "") -> dict[str, str]:
        timestamp = self._timestamp()
        payload = f"{timestamp}{method.upper()}{request_path}{body}"
        signature = base64.b64encode(
            hmac.new(self.api_secret.encode(), payload.encode(), hashlib.sha256).digest()
        ).decode()
        return {
            "OK-ACCESS-KEY": self.api_key,
            "OK-ACCESS-SIGN": signature,
            "OK-ACCESS-TIMESTAMP": timestamp,
            "OK-ACCESS-PASSPHRASE": self.passphrase,
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }

    def get(self, path: str, params: dict[str, str] | None = None, auth: bool = True) -> dict:
        query = urllib.parse.urlencode(params or {})
        request_path = f"{path}?{query}" if query else path
        headers = self._headers("GET", request_path) if auth else {
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        request = urllib.request.Request(self.base_url + request_path, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            raise OkxError(f"OKX HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise OkxError(f"OKX network error: {exc.reason}") from exc

        if payload.get("code") != "0":
            raise OkxError(f"OKX API error {payload.get('code')}: {payload.get('msg')}")
        return payload


def paginate_okx(client: OkxClient, path: str, params: dict[str, str], auth: bool = True) -> list[dict]:
    rows: list[dict] = []
    cursor: str | None = None
    while True:
        page_params = dict(params)
        page_params["limit"] = "100"
        if cursor:
            page_params["after"] = cursor
        payload = client.get(path, page_params, auth=auth)
        page = payload.get("data", [])
        rows.extend(page)
        if len(page) < 100:
            break
        cursor = page[-1].get("billId") or page[-1].get("tradeId")
        if not cursor:
            break
        time.sleep(0.12)
    return rows


def fetch_btc_spot_lots(client: OkxClient, start: datetime, end: datetime) -> list[TradeLot]:
    lots: list[TradeLot] = []
    seen_trade_ids: set[str] = set()
    for inst_id in BTC_SPOT_INST_IDS:
        rows = paginate_okx(
            client,
            "/api/v5/trade/fills-history",
            {
                "instType": "SPOT",
                "instId": inst_id,
                "begin": to_okx_ms(start),
                "end": to_okx_ms(end),
            },
            auth=True,
        )
        for row in rows:
            trade_id = row.get("tradeId")
            dedupe_key = f"{row.get('instId', inst_id)}:{trade_id}"
            if trade_id and dedupe_key in seen_trade_ids:
                continue
            lot = parse_okx_btc_fill(row)
            if lot:
                lots.append(lot)
                if trade_id:
                    seen_trade_ids.add(dedupe_key)
    return lots


def build_lots(
    client: OkxClient,
    run_at: datetime,
    dca_plan: DcaPlan | None = None,
) -> list[TradeLot]:
    dca_plan = dca_plan or dca_plan_from_env()
    return fetch_btc_spot_lots(client, dca_plan.start, run_at)


def parse_trading_stable_balance(payload: dict) -> Decimal:
    total = Decimal("0")
    for account in payload.get("data", []):
        for detail in account.get("details", []):
            if detail.get("ccy") in STABLE_QUOTES:
                total += decimal_from(detail.get("cashBal") or detail.get("availBal") or "0")
    return total


def parse_funding_stable_balance(payload: dict) -> Decimal:
    total = Decimal("0")
    for row in payload.get("data", []):
        if row.get("ccy") in STABLE_QUOTES:
            total += decimal_from(row.get("bal") or row.get("availBal") or "0")
    return total


def fetch_stablecoin_balance(client: OkxClient) -> Decimal:
    ccy = ",".join(sorted(STABLE_QUOTES))
    trading = parse_trading_stable_balance(client.get("/api/v5/account/balance", {"ccy": ccy}, auth=True))
    funding = parse_funding_stable_balance(client.get("/api/v5/asset/balances", {"ccy": ccy}, auth=True))
    return trading + funding


def fetch_btc_usdt_price(client: OkxClient) -> Decimal:
    payload = client.get("/api/v5/market/ticker", {"instId": "BTC-USDT"}, auth=False)
    rows = payload.get("data", [])
    if not rows or not rows[0].get("last"):
        raise OkxError("OKX BTC-USDT ticker missing last price")
    return decimal_from(rows[0]["last"])


def send_email(
    subject: str,
    body: str,
    html_body: str | None = None,
    *,
    sender: str | None = None,
    password: str | None = None,
    recipient: str | None = None,
    message_id: str | None = None,
    headers: dict[str, str] | None = None,
) -> None:
    sender = sender or os.environ["GMAIL_USER"]
    password = normalize_gmail_app_password(password or os.environ["GMAIL_APP_PASSWORD"])
    recipient = recipient or os.environ["REPORT_RECIPIENT"]

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    if message_id:
        msg["Message-ID"] = message_id
    for name, value in (headers or {}).items():
        msg[name] = value
    msg.set_content(body)
    if html_body is not None:
        msg.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    sent = False
    try:
        with smtplib.SMTP_SSL(
            "smtp.gmail.com",
            465,
            timeout=SMTP_TIMEOUT_SECONDS,
            context=context,
        ) as server:
            server.login(sender, password)
            server.send_message(msg)
            sent = True
    except Exception:
        if sent:
            return
        raise


def client_from_env() -> OkxClient:
    missing = [
        name
        for name in ("OKX_API_KEY", "OKX_API_SECRET", "OKX_API_PASSPHRASE")
        if not os.environ.get(name)
    ]
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")
    return OkxClient(
        api_key=os.environ["OKX_API_KEY"],
        api_secret=os.environ["OKX_API_SECRET"],
        passphrase=os.environ["OKX_API_PASSPHRASE"],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Send daily OKX BTC buy-cost report.")
    parser.add_argument("--dry-run", action="store_true", help="Print the report without sending email.")
    args = parser.parse_args(argv)

    run_at = datetime.now(BEIJING)
    subject = f"每日 BTC 买入统计 - {run_at:%Y-%m-%d}"
    try:
        client = client_from_env()
        lots = build_lots(client, run_at)
        stablecoin_balance = fetch_stablecoin_balance(client)
        current_btc_price = fetch_btc_usdt_price(client)
        body = build_report(
            run_at,
            lots,
            stablecoin_balance=stablecoin_balance,
            current_btc_price=current_btc_price,
        )
        html_body = build_report_html(
            run_at,
            lots,
            stablecoin_balance=stablecoin_balance,
            current_btc_price=current_btc_price,
        )
        if args.dry_run:
            print(html_body)
        else:
            today_start = datetime(
                run_at.year,
                run_at.month,
                run_at.day,
                tzinfo=BEIJING,
            )
            today_lots = [
                lot for lot in lots if today_start <= lot.timestamp <= run_at
            ]
            fingerprint = trade_lots_fingerprint(today_lots)
            send_email(
                subject,
                body,
                html_body,
                message_id=(
                    f"<btc-daily-{run_at:%Y-%m-%d}-{fingerprint[:16]}"
                    "@okx-btc-daily-report>"
                ),
                headers={
                    REPORT_DATE_HEADER: f"{run_at:%Y-%m-%d}",
                    REPORT_VERSION_HEADER: fingerprint,
                },
            )
            print(f"sent: {subject}")
        return 0
    except Exception as exc:
        failure_body = (
            f"BTC买入统计（截至北京时间 {run_at:%H:%M}）\n"
            f"失败：{exc}\n"
            "备注：OKX/Gmail 云端任务执行失败，请检查 GitHub Secrets 与 API 权限。"
        )
        failure_html = (
            "<!doctype html><html lang=\"zh-CN\"><body>"
            f"<h4>BTC买入统计（截至北京时间 {run_at:%H:%M}）</h4>"
            f"<p><strong>失败：</strong>{html.escape(str(exc))}</p>"
            "<p>OKX/Gmail 云端任务执行失败，请检查 GitHub Secrets 与 API 权限。</p>"
            "</body></html>"
        )
        print(failure_body, file=sys.stderr)
        if not args.dry_run:
            try:
                send_email(subject, failure_body, failure_html)
                print(f"sent failure notice: {subject}")
                return 1
            except Exception as mail_exc:
                print(f"failed to send failure notice: {mail_exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
