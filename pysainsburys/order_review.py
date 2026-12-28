"""Read-only facts about an existing order. Never proof of payment or permission."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def _card_label(payment: object) -> str | None:
    if not isinstance(payment, dict):
        return None
    masked = payment.get("masked_card_number")
    if not isinstance(masked, str):
        return None
    match = re.fullmatch(r"[*•]{4,20}([0-9]{4})", masked)
    if not match:
        return None
    network = payment.get("card_network")
    known = ("Visa", "Visa Debit", "Mastercard", "Mastercard Debit", "American Express")
    return f"{network if network in known else 'Card'} ending {match[1]}"


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
        return stamp.astimezone(UTC) if stamp.tzinfo else None
    except (ValueError, OverflowError):
        return None


@dataclass(frozen=True, slots=True)
class OrderReview:
    """Snapshot for display. An open cutoff alone cannot establish eligibility."""

    order_id: str
    cutoff_time: datetime | None
    is_cutoff: bool | None
    is_in_amend_mode: bool | None
    card_label: str | None = field(repr=False)

    slot_start_time: datetime | None = None
    slot_end_time: datetime | None = None

    @property
    def slot_window(self) -> tuple[datetime, datetime] | None:
        """Return one complete, increasing slot in UTC, never a guessed window."""
        start, end = self.slot_start_time, self.slot_end_time
        return (start, end) if start and end and start < end else None

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, expected_id: str) -> OrderReview:
        """Project only the requested order. Keep missing or invalid flags unknown."""
        ids = [data[k] for k in ("order_uid", "order_id") if data.get(k) is not None]
        if (
            not expected_id
            or not ids
            or any(
                not isinstance(uid, str | int)
                or isinstance(uid, bool)
                or str(uid) != expected_id
                for uid in ids
            )
        ):
            raise ValueError("The requested order could not be verified.")
        cutoff = data.get("is_cutoff")
        amending = data.get("is_in_amend_mode")
        return cls(
            order_id=expected_id,
            cutoff_time=_timestamp(data.get("cutoff_time")),
            is_cutoff=cutoff if isinstance(cutoff, bool) else None,
            is_in_amend_mode=amending if isinstance(amending, bool) else None,
            card_label=_card_label(data.get("payment")),
            slot_start_time=_timestamp(data.get("slot_start_time")),
            slot_end_time=_timestamp(data.get("slot_end_time")),
        )

    def with_status(self, current: OrderReview) -> OrderReview:
        """Use the earlier deadline and never reopen a closed order."""
        if self.order_id != current.order_id:
            raise ValueError("Order status mismatch.")
        # Even for the same order, a reschedule can change its deadline.
        # Never combine amendment facts from visibly different revisions.
        for first, second in (
            (self.slot_start_time, current.slot_start_time),
            (self.slot_end_time, current.slot_end_time),
        ):
            if first is not None and second is not None and first != second:
                raise ValueError("Order slot changed between reads.")
        # Keep both boundaries from one observation. Two partial responses
        # cannot establish that a particular window was ever reserved.
        source = current if current.slot_window and not self.slot_window else self
        deadlines = [t for t in (self.cutoff_time, current.cutoff_time) if t]
        cutoff = current.is_cutoff if current.is_cutoff is not None else self.is_cutoff
        amending = self.is_in_amend_mode
        if amending is None:
            amending = current.is_in_amend_mode
        elif (
            current.is_in_amend_mode is not None
            and current.is_in_amend_mode != amending
        ):
            amending = None
        return OrderReview(
            order_id=self.order_id,
            cutoff_time=min(deadlines, default=None),
            is_cutoff=True if self.is_cutoff else cutoff,
            is_in_amend_mode=amending,
            card_label=self.card_label,
            slot_start_time=source.slot_start_time,
            slot_end_time=source.slot_end_time,
        )

    def cutoff_passed(self, *, now: datetime) -> bool | None:
        """Report a closed window on either signal, an open one only on agreement."""
        if now.utcoffset() is None:
            raise ValueError("An aware observation time is required.")
        if self.is_cutoff is True or (self.cutoff_time and self.cutoff_time <= now):
            return True
        if self.is_cutoff is False and self.cutoff_time:
            return False
        return None
