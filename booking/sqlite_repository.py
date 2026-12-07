from __future__ import annotations

from collections.abc import Iterable

from .models import Booking, BookingStatus


class SqliteBookingRepository:
    def __init__(self, database_path: str, room_ids: Iterable[str] | None = None) -> None:
        self._database_path = database_path

    @classmethod
    def reopen(cls, database_path: str) -> SqliteBookingRepository:
        return cls(database_path)

    def update_status(
        self, booking_id: str, expected_status: BookingStatus, new_status: BookingStatus
    ) -> Booking:
        raise NotImplementedError("SQLite status updates are delivered in PR 4.")

    def add(self, booking: Booking) -> None:
        raise NotImplementedError

    def get(self, booking_id: str) -> Booking | None:
        raise NotImplementedError

    def list_for_room(self, room_id: str) -> list[Booking]:
        raise NotImplementedError