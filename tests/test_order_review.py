"""No retailer calls or real order data."""

from dataclasses import asdict
from datetime import UTC, datetime
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock

from pysainsburys.order_review import OrderReview
from pysainsburys.orders import OrderHandle

NOW = datetime(2026, 12, 27, 19, tzinfo=UTC)


class ReviewTest(TestCase):
    def test_sensitive_fields_never_retained(self) -> None:
        data = {
            "order_uid": "1",
            "payment": {
                "masked_card_number": "************1234",
                "card_network": "Visa",
                "card_uid": "unwanted",
                "expiry_year": "unwanted",
            },
            "failed_payments": [{"info": "unwanted"}],
            "delivery_address": "unwanted",
        }
        result = OrderReview.from_dict(data, expected_id="1")
        self.assertEqual(result.card_label, "Visa ending 1234")
        self.assertNotIn("unwanted", str(asdict(result)))
        self.assertNotIn("1234", repr(result))

    def test_identity_requires_a_string_or_integer(self) -> None:
        malformed: tuple[object, ...] = (True, False, 1.5, {}, [])
        for uid in malformed:
            with self.subTest(uid=uid), self.assertRaises(ValueError):
                OrderReview.from_dict({"order_id": uid}, expected_id=str(uid))

    def test_mask_validation(self) -> None:
        data = {"order_id": "1"}
        for masked in [1234, "1234", "****12345", "1111111111111111", "****1234\n"]:
            payload = dict(data, payment={"masked_card_number": masked})
            self.assertIsNone(
                OrderReview.from_dict(payload, expected_id="1").card_label
            )
        payment = {"card_network": "untrusted", "masked_card_number": "****0000"}
        result = OrderReview.from_dict(dict(data, payment=payment), expected_id="1")
        self.assertEqual(result.card_label, "Card ending 0000")

    def test_cutoff(self) -> None:
        data = {"order_id": 1, "is_cutoff": False, "is_in_amend_mode": True}
        for stamp, passed in [
            ("2026-12-27T19:00:00Z", True),
            ("2026-12-27T21:00:00+01:00", False),
            ("2026-12-27T21:00:00", None),
            ("invalid", None),
        ]:
            result = OrderReview.from_dict(
                dict(data, cutoff_time=stamp), expected_id="1"
            )
            self.assertIs(result.cutoff_passed(now=NOW), passed)
            self.assertTrue(result.is_in_amend_mode)
        closed = OrderReview.from_dict(dict(data, is_cutoff=True), expected_id="1")
        self.assertTrue(closed.cutoff_passed(now=NOW))
        with self.assertRaises(ValueError):
            closed.cutoff_passed(now=NOW.replace(tzinfo=None))

    def test_slot_window_requires_one_complete_observation(self) -> None:
        start = {"order_uid": "1", "slot_start_time": "2026-12-27T20:00:00+01:00"}
        partial = OrderReview.from_dict(start, expected_id="1")
        end = {"order_uid": "1", "slot_end_time": "2026-12-27T20:00:00Z"}
        other = OrderReview.from_dict(end, expected_id="1")
        self.assertIsNone(partial.with_status(other).slot_window)
        full = OrderReview.from_dict({**start, **end}, expected_id="1")
        self.assertEqual(
            partial.with_status(full).slot_window, (NOW, NOW.replace(hour=20))
        )
        for stamp in [
            None,
            "invalid",
            "2026-12-27T20:00:00",
            NOW.isoformat(),
            "2026-12-27T18:00:00Z",
        ]:
            data = dict(start, slot_end_time=stamp)
            self.assertIsNone(OrderReview.from_dict(data, expected_id="1").slot_window)

    def test_incomplete(self) -> None:
        for raw in [None, "false", 0]:
            data = {"order_id": "1", "is_cutoff": raw, "is_in_amend_mode": raw}
            result = OrderReview.from_dict(data, expected_id="1")
            self.assertIsNone(result.cutoff_passed(now=NOW))
            self.assertIsNone(result.is_in_amend_mode)
            self.assertIsNone(result.card_label)


class OrderReadTest(IsolatedAsyncioTestCase):
    async def test_scoped_read(self) -> None:
        api = AsyncMock()
        api.send_request.return_value = {"order_uid": "order-1", "is_cutoff": True}
        result = await OrderHandle(api, "order-1").review()
        self.assertTrue(result.is_cutoff)
        api.send_request.assert_awaited_once_with(
            endpoint="get_order", ORDER_ID="order-1"
        )

    async def test_status_from_a_moved_slot_is_rejected(self) -> None:
        for boundary in ("slot_start_time", "slot_end_time"):
            api = AsyncMock()
            api.send_request.side_effect = [
                {
                    "order_id": 1,
                    "slot_start_time": NOW.isoformat(),
                    "slot_end_time": "2026-12-27T20:00:00Z",
                },
                {
                    "order_uid": "1",
                    boundary: "2026-12-28T19:00:00Z",
                    "is_cutoff": False,
                    "cutoff_time": "2026-12-28T12:00:00Z",
                },
            ]
            with self.assertRaisesRegex(ValueError, "slot changed"):
                await OrderHandle(api, "1").review()
            self.assertEqual(api.send_request.await_count, 2)

    async def test_bad_order(self) -> None:
        api = AsyncMock()
        with self.assertRaises(ValueError):
            await OrderHandle(api, "../1").review()
        api.send_request.assert_not_awaited()
        for raw in [{}, {"order_uid": "2"}, {"order_id": "1", "order_uid": "2"}]:
            api.send_request.return_value = raw
            with self.assertRaises(ValueError):
                await OrderHandle(api, "1").review()
        api.send_request.return_value = []
        with self.assertRaises(TypeError):
            await OrderHandle(api, "1").review()

    async def test_status_conflict_leaves_amendment_unknown(self) -> None:
        for initial, status, expected in [
            (True, False, None),
            (False, True, None),
            (True, True, True),
            (False, False, False),
            (None, True, True),
            (False, None, False),
            (None, None, None),
        ]:
            with self.subTest(initial=initial, status=status):
                api = AsyncMock()
                api.send_request.side_effect = [
                    {"order_id": 1, "is_in_amend_mode": initial},
                    {"order_uid": "1", "is_in_amend_mode": status, "is_cutoff": True},
                ]
                result = await OrderHandle(api, "1").review()
                self.assertIs(result.is_in_amend_mode, expected)
                self.assertIs(result.is_cutoff, True)

    async def test_status_fallback_checks_identity(self) -> None:
        for uid, expected in [("1", False), ("2", None), (None, None)]:
            api = AsyncMock()
            api.send_request.side_effect = [
                {"order_id": 1, "cutoff_time": "2026-12-27T21:00:00Z"},
                {
                    "order_uid": uid,
                    "cutoff_time": "2026-12-27T22:00:00Z",
                    "is_cutoff": False,
                    "payment": {"masked_card_number": "****1234"},
                },
            ]
            review = await OrderHandle(api, "1").review()
            self.assertIs(review.cutoff_passed(now=NOW), expected)
            self.assertIsNone(review.card_label)
            self.assertEqual(review.cutoff_time, NOW.replace(hour=21))
            api.send_request.assert_awaited_with(endpoint="get_order_status")
