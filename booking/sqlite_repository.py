from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime

from .errors import (
    BookingCancellationError,
    BookingConflictError,
    BookingNotFoundError,
    RoomNotFoundError,
)
from .models import Booking, BookingStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS bookings (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms (id),
    user_id TEXT NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    status TEXT NOT NULL
);
"""


def _format_datetime(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _row_to_booking(row: sqlite3.Row) -> Booking:
    return Booking(
        id=row["id"],
        room_id=row["room_id"],
        user_id=row["user_id"],
        start_at=_parse_datetime(row["start_at"]),
        end_at=_parse_datetime(row["end_at"]),
        status=BookingStatus(row["status"]),
    )


class SqliteBookingRepository:
    def __init__(self, database_path: str, room_ids: Iterable[str] | None = None) -> None:
        self._database_path = database_path
        self._initialize(room_ids)

    @classmethod
    def reopen(cls, database_path: str) -> SqliteBookingRepository:
        return cls(database_path)

    def update_status(
        self, booking_id: str, expected_status: BookingStatus, new_status: BookingStatus
    ) -> Booking:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT id, room_id, user_id, start_at, end_at, status "
                "FROM bookings WHERE id = ?",
                (booking_id,),
            ).fetchone()
            if row is None:
                raise BookingNotFoundError(f"Unknown booking: {booking_id}")

            booking = _row_to_booking(row)
            if booking.status is not expected_status:
                raise BookingCancellationError("The booking status has changed.")
            if new_status is BookingStatus.ACTIVE:
                raise ValueError("Status updates cannot reactivate a booking.")

            conn.execute(
                "UPDATE bookings SET status = ? WHERE id = ?",
                (new_status.value, booking_id),
            )
            updated = replace(booking, status=new_status)
            conn.commit()
            return updated
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def add(self, booking: Booking) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if not self._room_exists(conn, booking.room_id):
                raise RoomNotFoundError(f"Unknown room: {booking.room_id}")

            if (
                booking.status is BookingStatus.ACTIVE
                and self._has_active_conflict(conn, booking)
            ):
                raise BookingConflictError(f"The room is already booked: {booking.room_id}")

            conn.execute(
                """
                INSERT INTO bookings (id, room_id, user_id, start_at, end_at, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    booking.id,
                    booking.room_id,
                    booking.user_id,
                    _format_datetime(booking.start_at),
                    _format_datetime(booking.end_at),
                    booking.status.value,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError as error:
            conn.rollback()
            raise ValueError(f"Booking ID already exists: {booking.id}") from error
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get(self, booking_id: str) -> Booking | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, room_id, user_id, start_at, end_at, status "
                "FROM bookings WHERE id = ?",
                (booking_id,),
            ).fetchone()
            if row is None:
                return None
            return _row_to_booking(row)
        finally:
            conn.close()

    def list_for_room(self, room_id: str) -> list[Booking]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT id, room_id, user_id, start_at, end_at, status "
                "FROM bookings WHERE room_id = ?",
                (room_id,),
            ).fetchall()
            return [_row_to_booking(row) for row in rows]
        finally:
            conn.close()

    def _initialize(self, room_ids: Iterable[str] | None) -> None:
        conn = self._connect()
        try:
            conn.executescript(_SCHEMA)
            if room_ids is not None:
                conn.executemany(
                    "INSERT OR IGNORE INTO rooms (id) VALUES (?)",
                    [(room_id,) for room_id in room_ids],
                )
            conn.commit()
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @staticmethod
    def _room_exists(conn: sqlite3.Connection, room_id: str) -> bool:
        row = conn.execute("SELECT 1 FROM rooms WHERE id = ?", (room_id,)).fetchone()
        return row is not None

    @staticmethod
    def _has_active_conflict(conn: sqlite3.Connection, booking: Booking) -> bool:
        row = conn.execute(
            """
            SELECT 1
            FROM bookings
            WHERE room_id = ?
              AND status = ?
              AND start_at < ?
              AND ? < end_at
            LIMIT 1
            """,
            (
                booking.room_id,
                BookingStatus.ACTIVE.value,
                _format_datetime(booking.end_at),
                _format_datetime(booking.start_at),
            ),
        ).fetchone()
        return row is not None
