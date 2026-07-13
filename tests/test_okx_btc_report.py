import unittest
from decimal import Decimal
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import okx_btc_report
from okx_btc_report import (
    Period,
    SMTP_TIMEOUT_SECONDS,
    TradeLot,
    OkxClient,
    aggregate_period,
    build_report,
    dca_elapsed_days,
    dca_expected_spend,
    fetch_btc_spot_lots,
    fetch_btc_usdt_price,
    format_money,
    normalize_gmail_app_password,
    parse_funding_stable_balance,
    parse_okx_btc_fill,
    parse_trading_stable_balance,
    trade_lots_fingerprint,
)


class OkxBtcReportTests(unittest.TestCase):
    def setUp(self):
        self.env_patcher = patch.dict(
            okx_btc_report.os.environ,
            {"DCA_START_DATE": "2025-01-01", "DCA_DAILY_AMOUNT": "10"},
        )
        self.env_patcher.start()
        self.addCleanup(self.env_patcher.stop)

    def test_dca_plan_requires_explicit_configuration(self):
        with patch.dict(okx_btc_report.os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "DCA_START_DATE is required"):
                okx_btc_report.dca_plan_from_env()

        with patch.dict(
            okx_btc_report.os.environ,
            {"DCA_START_DATE": "2025-01-01"},
            clear=True,
        ):
            with self.assertRaisesRegex(RuntimeError, "DCA_DAILY_AMOUNT is required"):
                okx_btc_report.dca_plan_from_env()

    def test_parse_okx_btc_fill_deducts_btc_fee(self):
        raw = {
            "instId": "BTC-USDT",
            "side": "buy",
            "fillSz": "0.01",
            "fillPx": "60000",
            "fee": "-0.00001",
            "feeCcy": "BTC",
            "fillTime": "1783570205334",
            "tradeId": "trade-123",
        }

        lot = parse_okx_btc_fill(raw)

        self.assertEqual(lot.spend_u, Decimal("600"))
        self.assertEqual(lot.btc, Decimal("0.00999"))
        self.assertEqual(lot.source, "spot")
        self.assertEqual(lot.trade_id, "BTC-USDT:trade-123")

    def test_parse_okx_btc_fill_includes_stablecoin_fee(self):
        raw = {
            "instId": "BTC-USDT",
            "side": "buy",
            "fillSz": "0.01",
            "fillPx": "60000",
            "fee": "-0.5",
            "feeCcy": "USDT",
            "fillTime": "1783570205334",
        }

        lot = parse_okx_btc_fill(raw)

        self.assertEqual(lot.spend_u, Decimal("600.5"))
        self.assertEqual(lot.btc, Decimal("0.01"))

    def test_aggregate_period_filters_by_time_and_calculates_average(self):
        start = datetime(2026, 7, 9, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        end = datetime(2026, 7, 9, 12, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
        inside = datetime(2026, 7, 9, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        outside = datetime(2026, 7, 8, 23, 59, tzinfo=ZoneInfo("Asia/Shanghai"))
        lots = [
            TradeLot(inside, Decimal("100"), Decimal("0.002"), "spot", False),
            TradeLot(inside, Decimal("25"), Decimal("0.0005"), "convert", True),
            TradeLot(outside, Decimal("999"), Decimal("1"), "spot", False),
        ]

        result = aggregate_period(lots, Period("今日", start, end))

        self.assertEqual(result.spend_u, Decimal("125"))
        self.assertEqual(result.btc, Decimal("0.0025"))
        self.assertEqual(result.avg_price, Decimal("5E+4"))
        self.assertTrue(result.has_estimate)

    def test_trade_lots_fingerprint_is_order_independent(self):
        timestamp = datetime(2026, 7, 9, 8, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        first = TradeLot(
            timestamp,
            Decimal("100"),
            Decimal("0.002"),
            "spot",
            False,
            "trade-1",
        )
        second = TradeLot(
            timestamp,
            Decimal("50"),
            Decimal("0.001"),
            "spot",
            False,
            "trade-2",
        )

        self.assertEqual(
            trade_lots_fingerprint([first, second]),
            trade_lots_fingerprint([second, first]),
        )

    def test_dca_expected_spend_counts_inclusive_beijing_days(self):
        run_at = datetime(2025, 1, 3, 10, 30, tzinfo=ZoneInfo("Asia/Shanghai"))

        self.assertEqual(dca_elapsed_days(run_at), 3)
        self.assertEqual(dca_expected_spend(run_at), Decimal("30"))

    def test_build_report_uses_plain_text_fallback_without_notes(self):
        run_at = datetime(2025, 2, 14, 21, 33, tzinfo=ZoneInfo("Asia/Shanghai"))
        lots = [
            TradeLot(run_at, Decimal("100"), Decimal("0.002"), "spot", False),
        ]

        report = build_report(
            run_at,
            lots,
            stablecoin_balance=Decimal("1234.567"),
            current_btc_price=Decimal("60000"),
        )

        self.assertIn("BTC 定投日报｜截至北京时间 21:33", report)
        self.assertIn("今日\n- 花费 100.00 U\n- 买入 0.00200000 BTC\n- 均价 50000.00 U/BTC", report)
        self.assertNotIn("今日\n- 花费 100.00 U\n- 买入 0.00200000 BTC\n- 均价 50000.00 U/BTC\n- 盈亏", report)
        self.assertIn(
            "近7天\n- 花费 100.00 U\n- 买入 0.00200000 BTC\n- 均价 50000.00 U/BTC\n- 盈亏 +20.00 U (+20.00%)",
            report,
        )
        self.assertIn(
            "近30天\n- 花费 100.00 U\n- 买入 0.00200000 BTC\n- 均价 50000.00 U/BTC\n- 盈亏 +20.00 U (+20.00%)",
            report,
        )
        self.assertIn(
            "累计\n- 花费 100.00 U\n- 买入 0.00200000 BTC\n- 均价 50000.00 U/BTC\n- 盈亏 +20.00 U (+20.00%)",
            report,
        )
        self.assertIn("10.00 U/天定投计划至今45天\n- 应买 450.00 U\n- 实买 100.00 U\n- 少买 350.00 U", report)
        self.assertIn("剩余稳定币 1234.57 U", report)
        self.assertNotIn("**", report)
        self.assertNotIn("####", report)
        self.assertNotIn("备注", report)

    def test_build_report_html_uses_real_email_formatting(self):
        run_at = datetime(2025, 2, 14, 21, 33, tzinfo=ZoneInfo("Asia/Shanghai"))
        lots = [
            TradeLot(run_at, Decimal("100"), Decimal("0.002"), "spot", False),
        ]

        html = okx_btc_report.build_report_html(
            run_at,
            lots,
            stablecoin_balance=Decimal("1234.567"),
            current_btc_price=Decimal("60000"),
        )

        self.assertIn("<h4", html)
        self.assertIn("BTC 定投日报｜截至北京时间 21:33", html)
        self.assertIn("<table", html)
        self.assertIn("<thead>", html)
        self.assertIn("周期</th>", html)
        self.assertIn("<strong>今日</strong>", html)
        self.assertIn("盈亏</th>", html)
        self.assertIn("<strong>近30天</strong>", html)
        self.assertIn("100.00 U</td>", html)
        self.assertIn("+20.00 U (+20.00%)", html)
        self.assertIn("<strong>累计</strong>", html)
        self.assertNotIn("累计（2025-01-01起）", html)
        self.assertIn("<strong>10.00 U/天定投计划至今45天</strong>", html)
        self.assertIn("少买 350.00 U", html)
        self.assertIn("剩余稳定币", html)
        self.assertIn("1234.57 U", html)
        self.assertNotIn("备注", html)

    def test_fetch_btc_usdt_price_uses_public_ticker(self):
        class FakeClient:
            def __init__(self):
                self.calls = []

            def get(self, path, params=None, auth=True):
                self.calls.append((path, params, auth))
                return {"data": [{"last": "61234.56"}]}

        client = FakeClient()

        price = fetch_btc_usdt_price(client)

        self.assertEqual(price, Decimal("61234.56"))
        self.assertEqual(client.calls, [("/api/v5/market/ticker", {"instId": "BTC-USDT"}, False)])

    def test_send_email_attaches_html_alternative(self):
        sent_messages = []

        class FakeSMTP:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def login(self, sender, password):
                self.login_args = (sender, password)

            def send_message(self, msg):
                sent_messages.append(msg)

        original_smtp = okx_btc_report.smtplib.SMTP_SSL
        original_user = okx_btc_report.os.environ.get("GMAIL_USER")
        original_password = okx_btc_report.os.environ.get("GMAIL_APP_PASSWORD")
        try:
            okx_btc_report.smtplib.SMTP_SSL = FakeSMTP
            okx_btc_report.os.environ["GMAIL_USER"] = "sender@example.com"
            okx_btc_report.os.environ["GMAIL_APP_PASSWORD"] = "abcd efgh ijkl mnop"

            okx_btc_report.send_email(
                "subject",
                "plain body",
                "<strong>html body</strong>",
                recipient="recipient@example.com",
            )
        finally:
            okx_btc_report.smtplib.SMTP_SSL = original_smtp
            if original_user is None:
                okx_btc_report.os.environ.pop("GMAIL_USER", None)
            else:
                okx_btc_report.os.environ["GMAIL_USER"] = original_user
            if original_password is None:
                okx_btc_report.os.environ.pop("GMAIL_APP_PASSWORD", None)
            else:
                okx_btc_report.os.environ["GMAIL_APP_PASSWORD"] = original_password

        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0].get_content_subtype(), "alternative")
        self.assertEqual(sent_messages[0].get_body(("plain",)).get_content().strip(), "plain body")
        self.assertEqual(
            sent_messages[0].get_body(("html",)).get_content().strip(),
            "<strong>html body</strong>",
        )

    def test_send_email_accepts_explicit_credentials_and_message_id(self):
        sent_messages = []
        logins = []
        smtp_kwargs = []

        class FakeSMTP:
            def __init__(self, *args, **kwargs):
                smtp_kwargs.append(kwargs)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def login(self, sender, password):
                logins.append((sender, password))

            def send_message(self, msg):
                sent_messages.append(msg)

        original_smtp = okx_btc_report.smtplib.SMTP_SSL
        try:
            okx_btc_report.smtplib.SMTP_SSL = FakeSMTP
            okx_btc_report.send_email(
                "subject",
                "plain body",
                "<strong>html body</strong>",
                sender="sender@example.com",
                password="test pass-word",
                recipient="recipient@example.com",
                message_id="<btc-daily-2026-07-10@okx-btc-daily-report>",
                headers={"X-OKX-BTC-Report-Date": "2026-07-10"},
            )
        finally:
            okx_btc_report.smtplib.SMTP_SSL = original_smtp

        self.assertEqual(logins, [("sender@example.com", "testpassword")])
        self.assertEqual(smtp_kwargs[0]["timeout"], SMTP_TIMEOUT_SECONDS)
        self.assertEqual(len(sent_messages), 1)
        self.assertEqual(sent_messages[0]["To"], "recipient@example.com")
        self.assertEqual(
            sent_messages[0]["Message-ID"],
            "<btc-daily-2026-07-10@okx-btc-daily-report>",
        )
        self.assertEqual(
            sent_messages[0]["X-OKX-BTC-Report-Date"],
            "2026-07-10",
        )

    def test_send_email_ignores_quit_error_after_message_was_sent(self):
        sent_messages = []

        class FakeSMTP:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                raise OSError("QUIT response lost")

            def login(self, sender, password):
                pass

            def send_message(self, msg):
                sent_messages.append(msg)

        with patch("okx_btc_report.smtplib.SMTP_SSL", FakeSMTP):
            okx_btc_report.send_email(
                "subject",
                "body",
                sender="sender@example.com",
                password="password",
                recipient="recipient@example.com",
            )

        self.assertEqual(len(sent_messages), 1)

    @patch("okx_btc_report.paginate_okx")
    def test_fetch_btc_spot_lots_deduplicates_trade_ids(self, paginate):
        row = {
            "instId": "BTC-USDT",
            "instType": "SPOT",
            "side": "buy",
            "fillSz": "0.001",
            "fillPx": "60000",
            "fee": "0",
            "feeCcy": "USDT",
            "fillTime": "1783570205334",
            "tradeId": "trade-123",
        }
        paginate.return_value = [row, dict(row)]
        start = datetime(2026, 7, 1, tzinfo=ZoneInfo("Asia/Shanghai"))
        end = datetime(2026, 7, 10, tzinfo=ZoneInfo("Asia/Shanghai"))

        lots = fetch_btc_spot_lots(object(), start, end)

        self.assertEqual(len(lots), 1)
        self.assertEqual(lots[0].trade_id, "BTC-USDT:trade-123")

    @patch("okx_btc_report.fetch_btc_spot_lots", return_value=[])
    def test_build_lots_uses_the_configured_dca_start(self, fetch_lots):
        start = datetime(2025, 2, 3, tzinfo=ZoneInfo("Asia/Shanghai"))
        run_at = datetime(2025, 2, 14, tzinfo=ZoneInfo("Asia/Shanghai"))
        plan = okx_btc_report.DcaPlan(start=start, daily_amount=Decimal("10"))
        client = object()

        okx_btc_report.build_lots(client, run_at, plan)

        fetch_lots.assert_called_once_with(client, start, run_at)

    def test_parse_stable_balances_from_trading_and_funding_payloads(self):
        trading_payload = {
            "data": [
                {
                    "details": [
                        {"ccy": "USDT", "cashBal": "100.25"},
                        {"ccy": "USDC", "cashBal": "20"},
                        {"ccy": "BTC", "cashBal": "0.5"},
                    ]
                }
            ]
        }
        funding_payload = {
            "data": [
                {"ccy": "USDG", "bal": "3.75"},
                {"ccy": "DAI", "bal": "1"},
                {"ccy": "ETH", "bal": "2"},
            ]
        }

        self.assertEqual(parse_trading_stable_balance(trading_payload), Decimal("120.25"))
        self.assertEqual(parse_funding_stable_balance(funding_payload), Decimal("4.75"))

    def test_format_money_uses_two_decimals(self):
        self.assertEqual(format_money(Decimal("12.345")), "12.35")

    def test_normalize_gmail_app_password_removes_display_separators(self):
        self.assertEqual(normalize_gmail_app_password("abcd efgh-ijkl mnop"), "abcdefghijklmnop")

    def test_okx_headers_include_user_agent(self):
        client = OkxClient("key", "secret", "pass")

        headers = client._headers("GET", "/api/v5/account/balance")

        self.assertIn("User-Agent", headers)
        self.assertIn("okx-btc-daily-report", headers["User-Agent"])


if __name__ == "__main__":
    unittest.main()
