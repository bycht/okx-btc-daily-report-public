from __future__ import annotations

import hashlib
import imaplib
import json
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Iterable

from okx_btc_report import (
    BEIJING,
    OkxClient,
    REPORT_DATE_HEADER,
    REPORT_VERSION_HEADER,
    TradeLot,
    build_lots,
    build_report,
    build_report_html,
    fetch_btc_usdt_price,
    fetch_stablecoin_balance,
    normalize_gmail_app_password,
    send_email,
    trade_lots_fingerprint,
)


LOGGER = logging.getLogger(__name__)

PARAMETER_NAMES = {
    "OKX_API_KEY": "/okx-btc-report/prod/okx-api-key",
    "OKX_API_SECRET": "/okx-btc-report/prod/okx-api-secret",
    "OKX_API_PASSPHRASE": "/okx-btc-report/prod/okx-api-passphrase",
    "GMAIL_USER": "/okx-btc-report/prod/gmail-user",
    "GMAIL_APP_PASSWORD": "/okx-btc-report/prod/gmail-app-password",
}

TRIGGER_NAMES = {"primary", "followup", "evening", "final"}
IMAP_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class ReportTrigger:
    name: str
    scheduled_at: datetime | None

    @property
    def is_primary(self) -> bool:
        return self.name == "primary"

    @property
    def is_final(self) -> bool:
        return self.name == "final"


@dataclass(frozen=True)
class PurchaseSnapshot:
    btc: Decimal
    spend_u: Decimal
    fingerprint: str


@dataclass(frozen=True)
class StoredState:
    status: str | None = None
    sent_at: int | None = None
    last_sent_btc: Decimal | None = None
    last_sent_spend_u: Decimal | None = None
    last_sent_fingerprint: str | None = None

    @property
    def has_previous_send(self) -> bool:
        return (
            self.status == "SENT"
            or self.sent_at is not None
            or self.last_sent_btc is not None
            or self.last_sent_fingerprint is not None
        )


@dataclass(frozen=True)
class LockResult:
    status: str
    previous: StoredState


class BusyReportError(RuntimeError):
    pass


def parse_trigger(body: str) -> ReportTrigger:
    payload = json.loads(body)
    trigger = payload.get("trigger") if isinstance(payload, dict) else None
    if trigger not in TRIGGER_NAMES:
        raise ValueError(f"Unsupported trigger: {trigger}")

    scheduled_at_raw = payload.get("scheduled_at")
    scheduled_at = None
    if scheduled_at_raw is not None:
        if not isinstance(scheduled_at_raw, str):
            raise ValueError("scheduled_at must be an ISO-8601 string")
        try:
            scheduled_at = datetime.fromisoformat(
                scheduled_at_raw.replace("Z", "+00:00")
            )
        except ValueError as exc:
            raise ValueError(f"Invalid scheduled_at: {scheduled_at_raw}") from exc
        if scheduled_at.tzinfo is None:
            raise ValueError("scheduled_at must include a timezone")

    return ReportTrigger(trigger, scheduled_at)


def resolve_report_context(
    trigger: ReportTrigger,
    now: datetime,
) -> tuple[datetime, str]:
    current = now.astimezone(BEIJING)
    if trigger.scheduled_at is None:
        return current, current.date().isoformat()

    scheduled = trigger.scheduled_at.astimezone(BEIJING)
    if scheduled > current + timedelta(minutes=5):
        raise ValueError("scheduled_at cannot be in the future")
    report_date = scheduled.date()
    end_of_report_date = datetime.combine(report_date, time.max, tzinfo=BEIJING)
    run_at = min(current, end_of_report_date)
    return run_at, report_date.isoformat()


def _decimal_text(value: Decimal) -> str:
    return format(value, "f")


def purchase_snapshot(
    lots: Iterable[TradeLot],
    report_date: date,
    cutoff: datetime,
) -> PurchaseSnapshot:
    day_start = datetime.combine(report_date, time.min, tzinfo=BEIJING)
    day_end = min(
        cutoff.astimezone(BEIJING),
        datetime.combine(report_date, time.max, tzinfo=BEIJING),
    )
    selected = [
        lot
        for lot in lots
        if day_start <= lot.timestamp.astimezone(BEIJING) <= day_end
    ]
    btc = sum((lot.btc for lot in selected), Decimal("0"))
    spend_u = sum((lot.spend_u for lot in selected), Decimal("0"))
    fingerprint = trade_lots_fingerprint(selected)
    return PurchaseSnapshot(btc=btc, spend_u=spend_u, fingerprint=fingerprint)


def report_message_id(report_date: str, fingerprint: str) -> str:
    return (
        f"<btc-daily-{report_date}-{fingerprint[:16]}"
        "@okx-btc-daily-report>"
    )


def load_parameters(ssm_client) -> dict[str, str]:
    response = ssm_client.get_parameters(
        Names=list(PARAMETER_NAMES.values()),
        WithDecryption=True,
    )
    by_name = {
        item["Name"]: item["Value"]
        for item in response.get("Parameters", [])
    }
    missing = [path for path in PARAMETER_NAMES.values() if path not in by_name]
    if missing:
        raise RuntimeError(f"Missing SSM parameters: {', '.join(missing)}")
    return {
        env_name: by_name[path]
        for env_name, path in PARAMETER_NAMES.items()
    }


def _is_conditional_check_failure(exc: Exception) -> bool:
    return (
        getattr(exc, "response", {})
        .get("Error", {})
        .get("Code")
        == "ConditionalCheckFailedException"
    )


def _stored_decimal(item: dict, name: str) -> Decimal | None:
    value = item.get(name, {}).get("N")
    return Decimal(value) if value is not None else None


def _stored_int(item: dict, name: str) -> int | None:
    value = item.get(name, {}).get("N")
    return int(value) if value is not None else None


def stored_state_from_item(item: dict) -> StoredState:
    return StoredState(
        status=item.get("status", {}).get("S"),
        sent_at=_stored_int(item, "sent_at"),
        last_sent_btc=_stored_decimal(item, "last_sent_btc"),
        last_sent_spend_u=_stored_decimal(item, "last_sent_spend_u"),
        last_sent_fingerprint=item.get("last_sent_fingerprint", {}).get("S"),
    )


class ReportStateStore:
    def __init__(self, client, table_name: str):
        self.client = client
        self.table_name = table_name

    @staticmethod
    def _key(report_date: str) -> dict[str, dict[str, str]]:
        return {"report_date": {"S": report_date}}

    def acquire(
        self,
        report_date: str,
        owner: str,
        trigger: str,
        now: datetime,
    ) -> LockResult:
        now_epoch = int(now.timestamp())
        lock_expires = now_epoch + 600
        ttl = now_epoch + 400 * 24 * 60 * 60
        try:
            response = self.client.update_item(
                TableName=self.table_name,
                Key=self._key(report_date),
                UpdateExpression=(
                    "SET #status=:processing, lock_owner=:owner, "
                    "lock_expires_at=:lock, #trigger=:trigger, "
                    "processing_at=:now, expires_at=:ttl "
                    "ADD attempts :one"
                ),
                ConditionExpression=(
                    "attribute_not_exists(report_date) OR "
                    "#status IN (:waiting, :sent, :failed) OR "
                    "(#status=:processing AND lock_expires_at < :now)"
                ),
                ExpressionAttributeNames={
                    "#status": "status",
                    "#trigger": "trigger",
                },
                ExpressionAttributeValues={
                    ":processing": {"S": "PROCESSING"},
                    ":waiting": {"S": "WAITING"},
                    ":sent": {"S": "SENT"},
                    ":failed": {"S": "FAILED"},
                    ":owner": {"S": owner},
                    ":trigger": {"S": trigger},
                    ":lock": {"N": str(lock_expires)},
                    ":now": {"N": str(now_epoch)},
                    ":ttl": {"N": str(ttl)},
                    ":one": {"N": "1"},
                },
                ReturnValues="ALL_OLD",
            )
            return LockResult(
                "ACQUIRED",
                stored_state_from_item(response.get("Attributes", {})),
            )
        except Exception as exc:
            if not _is_conditional_check_failure(exc):
                raise

        item = self.client.get_item(
            TableName=self.table_name,
            Key=self._key(report_date),
            ConsistentRead=True,
        ).get("Item", {})
        return LockResult("BUSY", stored_state_from_item(item))

    def mark_sent(
        self,
        report_date: str,
        owner: str,
        now: datetime,
        snapshot: PurchaseSnapshot,
    ) -> None:
        self.client.update_item(
            TableName=self.table_name,
            Key=self._key(report_date),
            UpdateExpression=(
                "SET #status=:sent, sent_at=:now, last_checked_at=:now, "
                "last_sent_btc=:btc, last_sent_spend_u=:spend, "
                "last_sent_fingerprint=:fingerprint "
                "REMOVE lock_owner, lock_expires_at, processing_at, "
                "failed_at, last_error "
                "ADD sent_count :one"
            ),
            ConditionExpression="#status=:processing AND lock_owner=:owner",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":sent": {"S": "SENT"},
                ":processing": {"S": "PROCESSING"},
                ":owner": {"S": owner},
                ":now": {"N": str(int(now.timestamp()))},
                ":btc": {"N": _decimal_text(snapshot.btc)},
                ":spend": {"N": _decimal_text(snapshot.spend_u)},
                ":fingerprint": {"S": snapshot.fingerprint},
                ":one": {"N": "1"},
            },
        )

    def mark_checked(
        self,
        report_date: str,
        owner: str,
        now: datetime,
        *,
        has_previous_send: bool,
        baseline: PurchaseSnapshot | None = None,
    ) -> None:
        status = "SENT" if has_previous_send else "WAITING"
        update = (
            "SET #status=:status, last_checked_at=:now "
            "REMOVE lock_owner, lock_expires_at, processing_at, "
            "failed_at, last_error"
        )
        values = {
            ":status": {"S": status},
            ":processing": {"S": "PROCESSING"},
            ":owner": {"S": owner},
            ":now": {"N": str(int(now.timestamp()))},
        }
        if baseline is not None:
            update = (
                "SET #status=:status, last_checked_at=:now, "
                "last_sent_btc=:btc, last_sent_spend_u=:spend, "
                "last_sent_fingerprint=:fingerprint "
                "REMOVE lock_owner, lock_expires_at, processing_at, "
                "failed_at, last_error"
            )
            values.update(
                {
                    ":btc": {"N": _decimal_text(baseline.btc)},
                    ":spend": {"N": _decimal_text(baseline.spend_u)},
                    ":fingerprint": {"S": baseline.fingerprint},
                }
            )
        self.client.update_item(
            TableName=self.table_name,
            Key=self._key(report_date),
            UpdateExpression=update,
            ConditionExpression="#status=:processing AND lock_owner=:owner",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues=values,
        )

    def mark_failed(
        self,
        report_date: str,
        owner: str,
        now: datetime,
        error: str,
    ) -> None:
        self.client.update_item(
            TableName=self.table_name,
            Key=self._key(report_date),
            UpdateExpression=(
                "SET #status=:failed, failed_at=:now, last_error=:error "
                "REMOVE lock_owner, lock_expires_at, processing_at"
            ),
            ConditionExpression="#status=:processing AND lock_owner=:owner",
            ExpressionAttributeNames={"#status": "status"},
            ExpressionAttributeValues={
                ":failed": {"S": "FAILED"},
                ":processing": {"S": "PROCESSING"},
                ":owner": {"S": owner},
                ":now": {"N": str(int(now.timestamp()))},
                ":error": {"S": error[:1000]},
            },
        )


def fetch_report_lots(
    config: dict[str, str],
    run_at: datetime,
) -> tuple[OkxClient, list[TradeLot]]:
    client = OkxClient(
        config["OKX_API_KEY"],
        config["OKX_API_SECRET"],
        config["OKX_API_PASSPHRASE"],
    )
    return client, build_lots(client, run_at)


def send_report(
    config: dict[str, str],
    run_at: datetime,
    report_date: str,
    message_id: str,
    client: OkxClient,
    lots: Iterable[TradeLot],
    snapshot: PurchaseSnapshot,
) -> None:
    lots = list(lots)
    stablecoin_balance = fetch_stablecoin_balance(client)
    current_btc_price = fetch_btc_usdt_price(client)
    subject = f"每日 BTC 买入统计 - {report_date}"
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
    send_email(
        subject,
        body,
        html_body,
        sender=config["GMAIL_USER"],
        password=config["GMAIL_APP_PASSWORD"],
        recipient=os.environ["REPORT_RECIPIENT"],
        message_id=message_id,
        headers={
            REPORT_DATE_HEADER: report_date,
            REPORT_VERSION_HEADER: snapshot.fingerprint,
        },
    )


def _special_mailbox(list_rows: Iterable[bytes], flag: bytes) -> bytes:
    expected = flag.lower()
    for row in list_rows:
        if not isinstance(row, bytes) or not row.startswith(b"("):
            continue
        flags_end = row.find(b")")
        if flags_end < 0:
            continue
        flags = {value.lower() for value in row[1:flags_end].split()}
        if expected not in flags:
            continue

        remainder = row[flags_end + 1 :].strip()
        if remainder.startswith(b'"'):
            delimiter_end = remainder.find(b'"', 1)
            if delimiter_end < 0:
                continue
            mailbox = remainder[delimiter_end + 1 :].strip()
        else:
            parts = remainder.split(maxsplit=1)
            if len(parts) != 2:
                continue
            mailbox = parts[1]
        if mailbox:
            return mailbox
    raise RuntimeError(f"Gmail mailbox with flag {flag.decode()} was not found")


def _logout_imap(client) -> None:
    try:
        client.logout()
    except Exception:
        LOGGER.warning("Failed to close Gmail IMAP session", exc_info=True)


def _open_gmail_all_mail(
    config: dict[str, str],
    *,
    readonly: bool,
    imap_factory,
):
    client = imap_factory(
        "imap.gmail.com",
        993,
        timeout=IMAP_TIMEOUT_SECONDS,
    )
    try:
        status, _ = client.login(
            config["GMAIL_USER"],
            normalize_gmail_app_password(config["GMAIL_APP_PASSWORD"]),
        )
        if status != "OK":
            raise RuntimeError("Gmail IMAP login failed")

        status, mailboxes = client.list()
        if status != "OK":
            raise RuntimeError("Gmail IMAP mailbox listing failed")
        mailboxes = mailboxes or []
        all_mailbox = _special_mailbox(mailboxes, b"\\All")

        status, _ = client.select(all_mailbox, readonly=readonly)
        if status != "OK":
            raise RuntimeError("Gmail All Mail selection failed")
        return client, mailboxes
    except Exception:
        _logout_imap(client)
        raise


def _search_report_uids(
    client,
    report_date: str,
    fingerprint: str | None = None,
) -> list[bytes]:
    criteria: list[str] = ["HEADER", REPORT_DATE_HEADER, report_date]
    if fingerprint is not None:
        criteria.extend(["HEADER", REPORT_VERSION_HEADER, fingerprint])
    status, data = client.uid("SEARCH", None, *criteria)
    if status != "OK":
        raise RuntimeError("Gmail report search failed")
    raw_uids = data[0].split() if data and data[0] else []
    return sorted(raw_uids, key=int)


def cleanup_yesterday_reports(
    config: dict[str, str],
    report_date: str,
    imap_factory=imaplib.IMAP4_SSL,
) -> int:
    yesterday = (date.fromisoformat(report_date) - timedelta(days=1)).isoformat()
    client, mailboxes = _open_gmail_all_mail(
        config,
        readonly=False,
        imap_factory=imap_factory,
    )
    try:
        _special_mailbox(mailboxes, b"\\Trash")
        uids = _search_report_uids(client, yesterday)
        if len(uids) <= 1:
            return 0

        older_uids = b",".join(uids[:-1])
        status, _ = client.uid(
            "STORE",
            older_uids,
            "+X-GM-LABELS",
            r"(\Trash)",
        )
        if status != "OK":
            raise RuntimeError("Gmail report cleanup failed")
        return len(uids) - 1
    finally:
        _logout_imap(client)


def gmail_report_exists(
    config: dict[str, str],
    report_date: str,
    fingerprint: str,
    imap_factory=imaplib.IMAP4_SSL,
) -> bool:
    client, _ = _open_gmail_all_mail(
        config,
        readonly=True,
        imap_factory=imap_factory,
    )
    try:
        return bool(_search_report_uids(client, report_date, fingerprint))
    finally:
        _logout_imap(client)


def _previous_snapshot(
    state: StoredState,
    lots: list[TradeLot],
    report_date: date,
    current: PurchaseSnapshot,
) -> PurchaseSnapshot | None:
    if not state.has_previous_send:
        return None

    if state.last_sent_btc is not None:
        spend = state.last_sent_spend_u or Decimal("0")
        fingerprint = state.last_sent_fingerprint or hashlib.sha256(
            f"{_decimal_text(state.last_sent_btc)}:{_decimal_text(spend)}".encode()
        ).hexdigest()
        return PurchaseSnapshot(state.last_sent_btc, spend, fingerprint)

    if state.sent_at is not None:
        sent_at = (
            datetime.fromtimestamp(state.sent_at, tz=BEIJING)
            + timedelta(seconds=1)
            - timedelta(microseconds=1)
        )
        return purchase_snapshot(lots, report_date, sent_at)

    return current


def process_record(
    record: dict,
    request_id: str,
    now: datetime,
    ssm_client,
    dynamodb_client,
    report_sender=send_report,
    lot_loader=fetch_report_lots,
    mailbox_cleaner=cleanup_yesterday_reports,
    delivery_checker=gmail_report_exists,
) -> dict[str, str]:
    trigger = parse_trigger(record["body"])
    run_at, report_date = resolve_report_context(trigger, now)
    state_now = now.astimezone(BEIJING)
    report_day = date.fromisoformat(report_date)
    store = ReportStateStore(dynamodb_client, os.environ["STATE_TABLE_NAME"])
    lock_result = store.acquire(
        report_date,
        request_id,
        trigger.name,
        state_now,
    )

    if lock_result.status == "BUSY":
        raise BusyReportError(
            f"Report check is busy for {report_date}; retry required"
        )

    try:
        config = load_parameters(ssm_client)
        if trigger.is_primary:
            try:
                mailbox_cleaner(config, report_date)
            except Exception:
                LOGGER.exception("Failed to clean up yesterday's duplicate reports")

        client, lots = lot_loader(config, run_at)
        lots = list(lots)
        current_snapshot = purchase_snapshot(lots, report_day, run_at)
        previous_snapshot = _previous_snapshot(
            lock_result.previous,
            lots,
            report_day,
            current_snapshot,
        )
        has_previous_send = lock_result.previous.has_previous_send
        has_new_buy = (
            previous_snapshot is not None
            and current_snapshot.btc > previous_snapshot.btc
        )
        should_send = (
            has_new_buy
            or (not has_previous_send and current_snapshot.btc > 0)
            or (trigger.is_final and not has_previous_send)
        )

        if not should_send:
            store.mark_checked(
                report_date,
                request_id,
                state_now,
                has_previous_send=has_previous_send,
                baseline=previous_snapshot,
            )
            status = (
                "skipped_no_new_buy"
                if has_previous_send
                else "deferred_no_buy"
            )
            return {"status": status, "report_date": report_date}

        message_id = report_message_id(
            report_date,
            current_snapshot.fingerprint,
        )
        if lock_result.previous.status in {"FAILED", "PROCESSING"}:
            try:
                already_delivered = delivery_checker(
                    config,
                    report_date,
                    current_snapshot.fingerprint,
                )
            except Exception:
                LOGGER.exception("Failed to reconcile Gmail delivery state")
                already_delivered = False
            if already_delivered:
                store.mark_sent(
                    report_date,
                    request_id,
                    state_now,
                    current_snapshot,
                )
                return {
                    "status": "reconciled_sent",
                    "report_date": report_date,
                }

        report_sender(
            config,
            run_at,
            report_date,
            message_id,
            client,
            lots,
            current_snapshot,
        )
        store.mark_sent(
            report_date,
            request_id,
            state_now,
            current_snapshot,
        )
    except Exception as exc:
        try:
            store.mark_failed(report_date, request_id, state_now, str(exc))
        except Exception:
            LOGGER.exception("Failed to persist report failure state")
        raise

    return {"status": "sent", "report_date": report_date}


def lambda_handler(event: dict, context) -> dict[str, list[dict[str, str]]]:
    import boto3

    region = os.environ.get("AWS_REGION", "ap-southeast-1")
    ssm_client = boto3.client("ssm", region_name=region)
    dynamodb_client = boto3.client("dynamodb", region_name=region)
    now = datetime.now(BEIJING)
    results = [
        process_record(
            record,
            context.aws_request_id,
            now,
            ssm_client,
            dynamodb_client,
        )
        for record in event.get("Records", [])
    ]
    return {"results": results}
