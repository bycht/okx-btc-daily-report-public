import os
import sys
import unittest
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from aws_lambda_handler import (
    BEIJING,
    IMAP_TIMEOUT_SECONDS,
    PARAMETER_NAMES,
    REPORT_DATE_HEADER,
    REPORT_VERSION_HEADER,
    BusyReportError,
    PurchaseSnapshot,
    ReportStateStore,
    cleanup_yesterday_reports,
    gmail_report_exists,
    lambda_handler,
    load_parameters,
    parse_trigger,
    process_record,
    purchase_snapshot,
    report_message_id,
    resolve_report_context,
    send_report,
)
from okx_btc_report import TradeLot


class ConditionalCheckFailed(Exception):
    def __init__(self):
        super().__init__("conditional check failed")
        self.response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeSsmClient:
    def __init__(self, parameters):
        self.parameters = parameters
        self.calls = []

    def get_parameters(self, **kwargs):
        self.calls.append(kwargs)
        return {"Parameters": self.parameters}


class FakeDynamoDbClient:
    def __init__(self, *, old_item=None, current_item=None, acquire_error=None):
        self.old_item = old_item or {}
        self.current_item = current_item or self.old_item
        self.acquire_error = acquire_error
        self.update_calls = []
        self.get_calls = []

    def update_item(self, **kwargs):
        self.update_calls.append(kwargs)
        if kwargs.get("ReturnValues") == "ALL_OLD":
            if self.acquire_error is not None:
                raise self.acquire_error
            return {"Attributes": self.old_item}
        return {}

    def get_item(self, **kwargs):
        self.get_calls.append(kwargs)
        return {"Item": self.current_item}

    @property
    def last_status(self):
        for call in reversed(self.update_calls):
            values = call.get("ExpressionAttributeValues", {})
            for key in (":status", ":sent", ":failed", ":processing"):
                value = values.get(key, {}).get("S")
                if value in {"WAITING", "SENT", "FAILED", "PROCESSING"}:
                    return value
        return None


class FakeLotLoader:
    def __init__(self, lots=None, error=None):
        self.lots = list(lots or [])
        self.error = error
        self.client = object()
        self.calls = []

    def __call__(self, config, run_at):
        self.calls.append({"config": config, "run_at": run_at})
        if self.error is not None:
            raise self.error
        return self.client, list(self.lots)


class FakeReportSender:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def __call__(
        self,
        config,
        run_at,
        report_date,
        message_id,
        client,
        lots,
        snapshot,
    ):
        self.calls.append(
            {
                "config": config,
                "run_at": run_at,
                "report_date": report_date,
                "message_id": message_id,
                "client": client,
                "lots": list(lots),
                "snapshot": snapshot,
            }
        )
        if self.error is not None:
            raise self.error


class FakeMailboxCleaner:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def __call__(self, config, report_date):
        self.calls.append({"config": config, "report_date": report_date})
        if self.error is not None:
            raise self.error
        return 0


class FakeDeliveryChecker:
    def __init__(self, result=False, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def __call__(self, config, report_date, fingerprint):
        self.calls.append(
            {
                "config": config,
                "report_date": report_date,
                "fingerprint": fingerprint,
            }
        )
        if self.error is not None:
            raise self.error
        return self.result


class FakeImapClient:
    def __init__(self, search_uids=b""):
        self.search_uids = search_uids
        self.login_calls = []
        self.select_calls = []
        self.uid_calls = []
        self.logged_out = False

    def login(self, username, password):
        self.login_calls.append((username, password))
        return "OK", [b"logged in"]

    def list(self):
        return "OK", [
            b'(\\HasNoChildren \\All) "/" "[Gmail]/All Mail"',
            b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Trash"',
        ]

    def select(self, mailbox, readonly=False):
        self.select_calls.append((mailbox, readonly))
        return "OK", [b"3"]

    def uid(self, command, *args):
        self.uid_calls.append((command, args))
        if command == "SEARCH":
            return "OK", [self.search_uids]
        return "OK", [b""]

    def logout(self):
        self.logged_out = True
        return "BYE", [b"logged out"]


class AwsLambdaHandlerTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 7, 10, 12, 30, tzinfo=BEIJING)

    @staticmethod
    def valid_ssm_client():
        return FakeSsmClient(
            [
                {"Name": path, "Value": f"secret-{env_name.lower()}"}
                for env_name, path in PARAMETER_NAMES.items()
            ]
        )

    @staticmethod
    def lot(hour, minute, btc="0.001", spend="100", trade_id="trade-1"):
        return TradeLot(
            datetime(2026, 7, 10, hour, minute, tzinfo=BEIJING),
            Decimal(spend),
            Decimal(btc),
            "spot",
            False,
            trade_id,
        )

    @staticmethod
    def sent_item(
        *,
        btc="0.001",
        spend="100",
        fingerprint="old-fingerprint",
        sent_at=None,
    ):
        item = {
            "status": {"S": "SENT"},
            "last_sent_btc": {"N": btc},
            "last_sent_spend_u": {"N": spend},
            "last_sent_fingerprint": {"S": fingerprint},
        }
        if sent_at is not None:
            item["sent_at"] = {"N": str(sent_at)}
        return item

    def process(
        self,
        trigger,
        *,
        lots=None,
        ddb=None,
        sender=None,
        cleaner=None,
        now=None,
        scheduled_at=None,
        ssm=None,
        loader_error=None,
        delivery_checker=None,
    ):
        payload = {"trigger": trigger}
        if scheduled_at is not None:
            payload["scheduled_at"] = scheduled_at
        record = {"body": __import__("json").dumps(payload)}
        loader = FakeLotLoader(lots, loader_error)
        sender = sender or FakeReportSender()
        cleaner = cleaner or FakeMailboxCleaner()
        delivery_checker = delivery_checker or FakeDeliveryChecker()
        ddb = ddb or FakeDynamoDbClient()
        ssm = ssm or self.valid_ssm_client()
        with patch.dict(os.environ, {"STATE_TABLE_NAME": "report-state"}):
            result = process_record(
                record,
                "req-1",
                now or self.now,
                ssm,
                ddb,
                sender,
                loader,
                cleaner,
                delivery_checker,
            )
        return result, loader, sender, cleaner, ddb, ssm

    def test_parse_trigger_accepts_four_slots_and_scheduler_time(self):
        for name in ("primary", "followup", "evening", "final"):
            trigger = parse_trigger(
                f'{{"trigger":"{name}","scheduled_at":"2026-07-10T04:30:00Z"}}'
            )
            self.assertEqual(trigger.name, name)
            self.assertEqual(trigger.scheduled_at.isoformat(), "2026-07-10T04:30:00+00:00")

    def test_parse_trigger_rejects_watchdog_and_naive_time(self):
        with self.assertRaisesRegex(ValueError, "Unsupported trigger"):
            parse_trigger('{"trigger":"watchdog"}')
        with self.assertRaisesRegex(ValueError, "must include a timezone"):
            parse_trigger(
                '{"trigger":"primary","scheduled_at":"2026-07-10T12:30:00"}'
            )

    def test_resolve_report_context_rejects_future_schedule(self):
        trigger = parse_trigger(
            '{"trigger":"primary","scheduled_at":"2026-07-10T05:00:00Z"}'
        )
        with self.assertRaisesRegex(ValueError, "cannot be in the future"):
            resolve_report_context(trigger, self.now)

    def test_final_retry_after_midnight_keeps_previous_report_date(self):
        trigger = parse_trigger(
            '{"trigger":"final","scheduled_at":"2026-07-10T15:59:00Z"}'
        )
        run_at, report_date = resolve_report_context(
            trigger,
            datetime(2026, 7, 11, 0, 5, tzinfo=BEIJING),
        )

        self.assertEqual(report_date, "2026-07-10")
        self.assertEqual(run_at, datetime(2026, 7, 10, 23, 59, 59, 999999, tzinfo=BEIJING))

    def test_final_retry_uses_actual_time_for_lock_and_scheduled_day_for_report(self):
        actual_now = datetime(2026, 7, 11, 0, 5, tzinfo=BEIJING)
        result, loader, sender, _, ddb, _ = self.process(
            "final",
            now=actual_now,
            scheduled_at="2026-07-10T15:59:00Z",
        )

        self.assertEqual(result, {"status": "sent", "report_date": "2026-07-10"})
        self.assertEqual(
            loader.calls[0]["run_at"],
            datetime(2026, 7, 10, 23, 59, 59, 999999, tzinfo=BEIJING),
        )
        self.assertEqual(sender.calls[0]["report_date"], "2026-07-10")
        self.assertEqual(
            ddb.update_calls[0]["ExpressionAttributeValues"][":now"],
            {"N": str(int(actual_now.timestamp()))},
        )

    def test_purchase_snapshot_is_order_independent_and_day_scoped(self):
        first = self.lot(9, 0, trade_id="trade-1")
        second = self.lot(10, 0, btc="0.002", spend="210", trade_id="trade-2")
        old = TradeLot(
            datetime(2026, 7, 9, 23, 59, tzinfo=BEIJING),
            Decimal("999"),
            Decimal("1"),
            "spot",
            False,
            "old",
        )

        left = purchase_snapshot([first, second, old], self.now.date(), self.now)
        right = purchase_snapshot([second, old, first], self.now.date(), self.now)

        self.assertEqual(left, right)
        self.assertEqual(left.btc, Decimal("0.003"))
        self.assertEqual(left.spend_u, Decimal("310"))

    def test_report_message_id_changes_with_snapshot(self):
        first = report_message_id("2026-07-10", "a" * 64)
        second = report_message_id("2026-07-10", "b" * 64)

        self.assertEqual(
            first,
            "<btc-daily-2026-07-10-aaaaaaaaaaaaaaaa@okx-btc-daily-report>",
        )
        self.assertNotEqual(first, second)

    def test_load_parameters_maps_fixed_ssm_paths(self):
        values = {
            path: f"value-{index}"
            for index, path in enumerate(PARAMETER_NAMES.values(), start=1)
        }
        client = FakeSsmClient(
            [
                {"Name": name, "Value": value}
                for name, value in reversed(list(values.items()))
            ]
        )

        result = load_parameters(client)

        self.assertEqual(
            result,
            {env_name: values[path] for env_name, path in PARAMETER_NAMES.items()},
        )
        self.assertEqual(
            client.calls,
            [{"Names": list(PARAMETER_NAMES.values()), "WithDecryption": True}],
        )

    def test_load_parameters_rejects_missing_values(self):
        with self.assertRaisesRegex(RuntimeError, "Missing SSM parameters"):
            load_parameters(FakeSsmClient([]))

    def test_state_store_acquires_sent_state_with_lock_and_ttl(self):
        client = FakeDynamoDbClient(old_item=self.sent_item())
        result = ReportStateStore(client, "report-state").acquire(
            "2026-07-10", "req-1", "followup", self.now
        )

        self.assertEqual(result.status, "ACQUIRED")
        self.assertEqual(result.previous.last_sent_btc, Decimal("0.001"))
        call = client.update_calls[0]
        values = call["ExpressionAttributeValues"]
        now_epoch = int(self.now.timestamp())
        self.assertEqual(values[":lock"], {"N": str(now_epoch + 600)})
        self.assertEqual(values[":ttl"], {"N": str(now_epoch + 400 * 24 * 60 * 60)})
        self.assertIn("#status IN (:waiting, :sent, :failed)", call["ConditionExpression"])
        self.assertEqual(call["ReturnValues"], "ALL_OLD")

    def test_state_store_returns_busy_after_rejected_lock(self):
        client = FakeDynamoDbClient(
            current_item={"status": {"S": "PROCESSING"}},
            acquire_error=ConditionalCheckFailed(),
        )

        result = ReportStateStore(client, "report-state").acquire(
            "2026-07-10", "req-2", "evening", self.now
        )

        self.assertEqual(result.status, "BUSY")
        self.assertTrue(client.get_calls[0]["ConsistentRead"])

    def test_state_store_commits_sent_snapshot_with_processing_cas(self):
        client = FakeDynamoDbClient()
        snapshot = PurchaseSnapshot(Decimal("0.002"), Decimal("205"), "fingerprint")

        ReportStateStore(client, "report-state").mark_sent(
            "2026-07-10", "req-1", self.now, snapshot
        )

        call = client.update_calls[0]
        self.assertEqual(
            call["ConditionExpression"],
            "#status=:processing AND lock_owner=:owner",
        )
        self.assertEqual(call["ExpressionAttributeValues"][":btc"], {"N": "0.002"})
        self.assertIn("ADD sent_count :one", call["UpdateExpression"])
        self.assertIn("REMOVE lock_owner", call["UpdateExpression"])

    def test_state_store_marks_waiting_or_preserves_sent_baseline(self):
        waiting_client = FakeDynamoDbClient()
        store = ReportStateStore(waiting_client, "report-state")
        store.mark_checked(
            "2026-07-10",
            "req-1",
            self.now,
            has_previous_send=False,
        )
        self.assertEqual(waiting_client.last_status, "WAITING")

        sent_client = FakeDynamoDbClient()
        baseline = PurchaseSnapshot(Decimal("0.001"), Decimal("100"), "old")
        ReportStateStore(sent_client, "report-state").mark_checked(
            "2026-07-10",
            "req-2",
            self.now,
            has_previous_send=True,
            baseline=baseline,
        )
        self.assertEqual(sent_client.last_status, "SENT")
        self.assertEqual(
            sent_client.update_calls[0]["ExpressionAttributeValues"][":fingerprint"],
            {"S": "old"},
        )

    def test_state_store_failure_cannot_overwrite_committed_send(self):
        client = FakeDynamoDbClient()
        ReportStateStore(client, "report-state").mark_failed(
            "2026-07-10", "req-1", self.now, "SMTP uncertain"
        )

        call = client.update_calls[0]
        self.assertEqual(
            call["ConditionExpression"],
            "#status=:processing AND lock_owner=:owner",
        )
        self.assertIn("REMOVE lock_owner", call["UpdateExpression"])

    def test_cleanup_only_trashes_older_yesterday_reports(self):
        imap = FakeImapClient(b"12 8 10")
        factory_calls = []
        config = {
            "GMAIL_USER": "sender@example.com",
            "GMAIL_APP_PASSWORD": "abcd efgh-ijkl",
        }

        moved = cleanup_yesterday_reports(
            config,
            "2026-07-10",
            imap_factory=lambda host, port, **kwargs: (
                factory_calls.append((host, port, kwargs)) or imap
            ),
        )

        self.assertEqual(moved, 2)
        self.assertEqual(
            factory_calls,
            [("imap.gmail.com", 993, {"timeout": IMAP_TIMEOUT_SECONDS})],
        )
        self.assertEqual(imap.login_calls, [("sender@example.com", "abcdefghijkl")])
        self.assertEqual(
            imap.select_calls,
            [(b'"[Gmail]/All Mail"', False)],
        )
        self.assertEqual(
            imap.uid_calls[0],
            (
                "SEARCH",
                (None, "HEADER", REPORT_DATE_HEADER, "2026-07-09"),
            ),
        )
        self.assertEqual(
            imap.uid_calls[1],
            ("STORE", (b"8,10", "+X-GM-LABELS", r"(\Trash)")),
        )
        self.assertTrue(imap.logged_out)

    def test_cleanup_leaves_zero_or_one_yesterday_report_untouched(self):
        for uids in (b"", b"42"):
            imap = FakeImapClient(uids)
            moved = cleanup_yesterday_reports(
                {"GMAIL_USER": "u", "GMAIL_APP_PASSWORD": "p"},
                "2026-07-10",
                imap_factory=lambda host, port, client=imap, **kwargs: client,
            )
            self.assertEqual(moved, 0)
            self.assertEqual(len(imap.uid_calls), 1)

    def test_gmail_delivery_check_matches_date_and_fingerprint(self):
        imap = FakeImapClient(b"77")

        exists = gmail_report_exists(
            {"GMAIL_USER": "u", "GMAIL_APP_PASSWORD": "p"},
            "2026-07-10",
            "fingerprint",
            imap_factory=lambda host, port, **kwargs: imap,
        )

        self.assertTrue(exists)
        self.assertEqual(imap.select_calls, [(b'"[Gmail]/All Mail"', True)])
        self.assertEqual(
            imap.uid_calls[0],
            (
                "SEARCH",
                (
                    None,
                    "HEADER",
                    REPORT_DATE_HEADER,
                    "2026-07-10",
                    "HEADER",
                    REPORT_VERSION_HEADER,
                    "fingerprint",
                ),
            ),
        )

    def test_primary_no_buy_cleans_yesterday_then_defers(self):
        result, loader, sender, cleaner, ddb, _ = self.process("primary")

        self.assertEqual(
            result,
            {"status": "deferred_no_buy", "report_date": "2026-07-10"},
        )
        self.assertEqual(len(cleaner.calls), 1)
        self.assertEqual(len(loader.calls), 1)
        self.assertEqual(sender.calls, [])
        self.assertEqual(ddb.last_status, "WAITING")

    def test_followup_no_buy_defers_without_mailbox_cleanup(self):
        ddb = FakeDynamoDbClient(old_item={"status": {"S": "WAITING"}})
        result, _, sender, cleaner, ddb, _ = self.process("followup", ddb=ddb)

        self.assertEqual(result["status"], "deferred_no_buy")
        self.assertEqual(cleaner.calls, [])
        self.assertEqual(sender.calls, [])
        self.assertEqual(ddb.last_status, "WAITING")

    def test_first_buy_sends_complete_report(self):
        lot = self.lot(11, 0)
        result, loader, sender, _, ddb, _ = self.process("primary", lots=[lot])

        self.assertEqual(result, {"status": "sent", "report_date": "2026-07-10"})
        self.assertEqual(sender.calls[0]["client"], loader.client)
        self.assertEqual(sender.calls[0]["snapshot"].btc, Decimal("0.001"))
        self.assertIn("2026-07-10", sender.calls[0]["message_id"])
        self.assertEqual(ddb.last_status, "SENT")

    def test_same_snapshot_after_send_is_silent(self):
        lot = self.lot(11, 0)
        current = purchase_snapshot([lot], self.now.date(), self.now)
        ddb = FakeDynamoDbClient(
            old_item=self.sent_item(
                btc="0.001",
                spend="100",
                fingerprint=current.fingerprint,
            )
        )

        result, _, sender, _, ddb, _ = self.process(
            "followup", lots=[lot], ddb=ddb
        )

        self.assertEqual(result["status"], "skipped_no_new_buy")
        self.assertEqual(sender.calls, [])
        self.assertEqual(ddb.last_status, "SENT")

    def test_same_btc_quantity_with_changed_spend_is_not_a_new_buy(self):
        lot = self.lot(16, 0, btc="0.001", spend="101")
        ddb = FakeDynamoDbClient(
            old_item=self.sent_item(btc="0.001", spend="100")
        )

        result, _, sender, _, _, _ = self.process(
            "followup",
            lots=[lot],
            ddb=ddb,
            now=datetime(2026, 7, 10, 17, 0, tzinfo=BEIJING),
        )

        self.assertEqual(result["status"], "skipped_no_new_buy")
        self.assertEqual(sender.calls, [])

    def test_new_buy_after_previous_send_sends_latest_report(self):
        lots = [
            self.lot(11, 0, trade_id="trade-1"),
            self.lot(16, 0, btc="0.002", spend="205", trade_id="trade-2"),
        ]
        ddb = FakeDynamoDbClient(old_item=self.sent_item())

        result, _, sender, _, ddb, _ = self.process(
            "followup",
            lots=lots,
            ddb=ddb,
            now=datetime(2026, 7, 10, 17, 0, tzinfo=BEIJING),
        )

        self.assertEqual(result["status"], "sent")
        self.assertEqual(sender.calls[0]["snapshot"].btc, Decimal("0.003"))
        self.assertEqual(ddb.last_status, "SENT")

    def test_final_without_any_buy_forces_one_report(self):
        result, _, sender, _, ddb, _ = self.process(
            "final",
            now=datetime(2026, 7, 10, 23, 59, tzinfo=BEIJING),
        )

        self.assertEqual(result["status"], "sent")
        self.assertEqual(sender.calls[0]["snapshot"].btc, Decimal("0"))
        self.assertEqual(ddb.last_status, "SENT")

    def test_final_after_prior_send_without_new_buy_is_silent(self):
        ddb = FakeDynamoDbClient(
            old_item=self.sent_item(btc="0", spend="0", fingerprint="empty")
        )
        result, _, sender, _, _, _ = self.process(
            "final",
            ddb=ddb,
            now=datetime(2026, 7, 10, 23, 59, tzinfo=BEIJING),
        )

        self.assertEqual(result["status"], "skipped_no_new_buy")
        self.assertEqual(sender.calls, [])

    def test_legacy_sent_at_rebuilds_baseline_and_detects_later_buy(self):
        sent_at = int(datetime(2026, 7, 10, 12, 30, tzinfo=BEIJING).timestamp())
        ddb = FakeDynamoDbClient(
            old_item={
                "status": {"S": "SENT"},
                "sent_at": {"N": str(sent_at)},
            }
        )
        lots = [
            self.lot(11, 0, trade_id="trade-1"),
            self.lot(16, 0, trade_id="trade-2"),
        ]

        result, _, sender, _, _, _ = self.process(
            "followup",
            ddb=ddb,
            lots=lots,
            now=datetime(2026, 7, 10, 17, 0, tzinfo=BEIJING),
        )

        self.assertEqual(result["status"], "sent")
        self.assertEqual(sender.calls[0]["snapshot"].btc, Decimal("0.002"))

    def test_legacy_sent_at_uses_end_of_stored_second(self):
        sent_at = int(datetime(2026, 7, 10, 12, 30, tzinfo=BEIJING).timestamp())
        ddb = FakeDynamoDbClient(
            old_item={
                "status": {"S": "SENT"},
                "sent_at": {"N": str(sent_at)},
            }
        )
        lot = TradeLot(
            datetime(2026, 7, 10, 12, 30, 0, 500000, tzinfo=BEIJING),
            Decimal("100"),
            Decimal("0.001"),
            "spot",
            False,
            "trade-same-second",
        )

        result, _, sender, _, _, _ = self.process(
            "followup",
            ddb=ddb,
            lots=[lot],
            now=datetime(2026, 7, 10, 17, 0, tzinfo=BEIJING),
        )

        self.assertEqual(result["status"], "skipped_no_new_buy")
        self.assertEqual(sender.calls, [])

    def test_failed_delivery_is_reconciled_before_smtp_retry(self):
        ddb = FakeDynamoDbClient(old_item={"status": {"S": "FAILED"}})
        checker = FakeDeliveryChecker(result=True)

        result, _, sender, _, ddb, _ = self.process(
            "followup",
            ddb=ddb,
            lots=[self.lot(16, 0)],
            now=datetime(2026, 7, 10, 17, 0, tzinfo=BEIJING),
            delivery_checker=checker,
        )

        self.assertEqual(
            result,
            {"status": "reconciled_sent", "report_date": "2026-07-10"},
        )
        self.assertEqual(len(checker.calls), 1)
        self.assertEqual(sender.calls, [])
        self.assertEqual(ddb.last_status, "SENT")

    def test_primary_cleanup_failure_does_not_block_report_check(self):
        cleaner = FakeMailboxCleaner(RuntimeError("IMAP unavailable"))
        with patch("aws_lambda_handler.LOGGER.exception") as log_exception:
            result, _, sender, _, ddb, _ = self.process(
                "primary",
                lots=[self.lot(11, 0)],
                cleaner=cleaner,
            )

        self.assertEqual(result["status"], "sent")
        self.assertEqual(len(sender.calls), 1)
        self.assertEqual(ddb.last_status, "SENT")
        log_exception.assert_called_once()

    def test_busy_check_raises_for_sqs_retry_without_loading_secrets(self):
        ddb = FakeDynamoDbClient(
            current_item={"status": {"S": "PROCESSING"}},
            acquire_error=ConditionalCheckFailed(),
        )
        ssm = self.valid_ssm_client()

        with self.assertRaisesRegex(BusyReportError, "retry required"):
            self.process("followup", ddb=ddb, ssm=ssm)

        self.assertEqual(ssm.calls, [])

    def test_report_error_is_marked_failed_and_rethrown(self):
        sender = FakeReportSender(RuntimeError("SMTP unavailable"))
        ddb = FakeDynamoDbClient()

        with self.assertRaisesRegex(RuntimeError, "SMTP unavailable"):
            self.process(
                "primary",
                lots=[self.lot(11, 0)],
                sender=sender,
                ddb=ddb,
            )

        self.assertEqual(ddb.last_status, "FAILED")

    def test_okx_error_is_marked_failed(self):
        ddb = FakeDynamoDbClient()
        with self.assertRaisesRegex(RuntimeError, "OKX unavailable"):
            self.process(
                "primary",
                ddb=ddb,
                loader_error=RuntimeError("OKX unavailable"),
            )
        self.assertEqual(ddb.last_status, "FAILED")

    def test_missing_parameters_are_marked_failed_before_okx_call(self):
        ddb = FakeDynamoDbClient()
        with self.assertRaisesRegex(RuntimeError, "Missing SSM parameters"):
            self.process("primary", ddb=ddb, ssm=FakeSsmClient([]))
        self.assertEqual(ddb.last_status, "FAILED")

    def test_send_report_uses_prefetched_data_and_report_headers(self):
        config = {
            "GMAIL_USER": "sender@example.com",
            "GMAIL_APP_PASSWORD": "app-password",
        }
        client = object()
        lots = [self.lot(11, 0)]
        snapshot = PurchaseSnapshot(Decimal("0.001"), Decimal("100"), "version")
        message_id = report_message_id("2026-07-10", snapshot.fingerprint)

        with (
            patch("aws_lambda_handler.fetch_stablecoin_balance", return_value="balance"),
            patch("aws_lambda_handler.fetch_btc_usdt_price", return_value="price"),
            patch("aws_lambda_handler.build_report", return_value="plain body"),
            patch("aws_lambda_handler.build_report_html", return_value="html body"),
            patch("aws_lambda_handler.send_email") as email_sender,
            patch.dict(os.environ, {"REPORT_RECIPIENT": "recipient@example.com"}),
        ):
            send_report(
                config,
                self.now,
                "2026-07-10",
                message_id,
                client,
                lots,
                snapshot,
            )

        email_sender.assert_called_once_with(
            "每日 BTC 买入统计 - 2026-07-10",
            "plain body",
            "html body",
            sender="sender@example.com",
            password="app-password",
            recipient="recipient@example.com",
            message_id=message_id,
            headers={
                REPORT_DATE_HEADER: "2026-07-10",
                REPORT_VERSION_HEADER: "version",
            },
        )

    def test_lambda_handler_builds_regional_clients_and_processes_records(self):
        records = [
            {"body": '{"trigger":"primary"}'},
            {"body": '{"trigger":"followup"}'},
        ]
        clients = {"ssm": object(), "dynamodb": object()}
        client_calls = []

        def client(service_name, *, region_name):
            client_calls.append((service_name, region_name))
            return clients[service_name]

        fake_boto3 = SimpleNamespace(client=client)
        context = SimpleNamespace(aws_request_id="req-5")
        process_results = [
            {"status": "sent", "report_date": "2026-07-10"},
            {"status": "skipped_no_new_buy", "report_date": "2026-07-10"},
        ]

        with (
            patch.dict(sys.modules, {"boto3": fake_boto3}),
            patch.dict(os.environ, {"AWS_REGION": "ap-southeast-1"}),
            patch("aws_lambda_handler.process_record", side_effect=process_results) as process,
        ):
            result = lambda_handler({"Records": records}, context)

        self.assertEqual(result, {"results": process_results})
        self.assertEqual(
            client_calls,
            [("ssm", "ap-southeast-1"), ("dynamodb", "ap-southeast-1")],
        )
        self.assertEqual(process.call_count, 2)
        self.assertEqual(process.call_args_list[0].args[0], records[0])
        self.assertEqual(process.call_args_list[1].args[0], records[1])


if __name__ == "__main__":
    unittest.main()
