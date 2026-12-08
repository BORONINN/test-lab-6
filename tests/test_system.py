import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest import TestCase
from unittest.mock import create_autospec

from booking import (
    Booking,
    BookingCancellationError,
    BookingConflictError,
    BookingService,
    BookingStatus,
    InvalidBookingTimeError,
    NotificationService,
    SqliteBookingRepository,
)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2030, 1, 15, hour, minute)


class SqliteSystemTests(TestCase):
    def setUp(self) -> None:
        handle, self.database_path = tempfile.mkstemp(suffix=".sqlite")
        os.close(handle)
        self.addCleanup(self._remove_database)
        self.repository = SqliteBookingRepository(
            self.database_path, room_ids=["room1", "room2"]
        )

    def _remove_database(self) -> None:
        if os.path.exists(self.database_path):
            os.remove(self.database_path)

    def _service(self, repository: SqliteBookingRepository) -> BookingService:
        return BookingService(
            repository,
            notification_service=create_autospec(NotificationService, instance=True),
        )

    def _reopen(self) -> SqliteBookingRepository:
        return SqliteBookingRepository.reopen(self.database_path)

    def test_s1_cancelled_interval_can_be_booked_again(self) -> None:
        notifications = create_autospec(NotificationService, instance=True)
        service = BookingService(
            self.repository,
            clock=lambda: at(9),
            notification_service=notifications,
        )
        first = service.create_booking("room1", "user1", at(10), at(11))

        cancelled = service.cancel_booking(first.id, "user1")
        with self.assertRaises(BookingCancellationError):
            service.cancel_booking(first.id, "user1")
        second = service.create_booking("room1", "user2", at(10), at(11))

        self.assertNotEqual(first.id, second.id)
        self.assertEqual(service.get_booking(first.id).status, BookingStatus.CANCELLED)
        self.assertEqual(service.get_booking(second.id).status, BookingStatus.ACTIVE)
        self.assertCountEqual(service.list_bookings("room1"), [cancelled, second])
        self.assertEqual(notifications.notify_booking_created.call_count, 2)

    def test_s2_overlap_rejected_adjacent_and_other_room_booked(self) -> None:
        service = self._service(self.repository)
        first = service.create_booking("room1", "user1", at(10), at(11))

        with self.assertRaises(BookingConflictError):
            service.create_booking("room1", "user2", at(10, 30), at(11, 30))

        adjacent = service.create_booking("room1", "user2", at(11), at(12))
        other_room = service.create_booking("room2", "user3", at(10, 30), at(11, 30))

        self.assertEqual(service.get_booking(first.id).status, BookingStatus.ACTIVE)
        self.assertEqual(len({first.id, adjacent.id, other_room.id}), 3)

    def test_s3_forbidden_cancellation_keeps_booking_active(self) -> None:
        booking = self._service(self.repository).create_booking(
            "room1", "user1", at(10), at(11)
        )

        for user_id, now in (
            ("user2", at(9)),
            ("user1", at(10)),
            ("user1", at(10, 1)),
        ):
            with self.subTest(user_id=user_id, now=now):
                service = BookingService(
                    self.repository,
                    clock=lambda: now,
                    notification_service=create_autospec(NotificationService, instance=True),
                )

                with self.assertRaises(BookingCancellationError):
                    service.cancel_booking(booking.id, user_id)

                saved = service.get_booking(booking.id)
                self.assertEqual(saved, booking)
                self.assertEqual(saved.status, BookingStatus.ACTIVE)

    def test_s4_persisted_booking_survives_reopen_rejected_requests_leave_no_rows(self) -> None:
        service = self._service(self.repository)
        saved = service.create_booking("room1", "user1", at(8), at(8, 30))

        with self.assertRaises(InvalidBookingTimeError):
            service.create_booking("room1", "user2", at(12), at(12, 29))
        with self.assertRaises(InvalidBookingTimeError):
            service.create_booking("room1", "user3", at(19, 30), at(20, 1))

        reopened = self._reopen()
        read_service = self._service(reopened)

        self.assertEqual(read_service.get_booking(saved.id), saved)
        self.assertEqual(read_service.list_bookings("room1"), [saved])

    def test_s5_list_for_room_after_reopen_returns_only_that_room(self) -> None:
        service = self._service(self.repository)
        room1_booking = service.create_booking("room1", "user1", at(10), at(11))
        service.create_booking("room2", "user2", at(10), at(11))

        reopened = self._reopen()
        read_service = self._service(reopened)

        self.assertEqual(read_service.list_bookings("room1"), [room1_booking])
        self.assertEqual(len(read_service.list_bookings("room2")), 1)
        self.assertNotEqual(read_service.list_bookings("room2")[0].room_id, "room1")

    def test_s6_concurrent_booking_allows_only_one_active_row(self) -> None:
        start_together = Barrier(2, timeout=5)

        def try_booking(user_id: str) -> object:
            repository = SqliteBookingRepository.reopen(self.database_path)
            service = self._service(repository)
            start_together.wait()
            try:
                return service.create_booking("room1", user_id, at(10), at(11))
            except BookingConflictError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(try_booking, ["user1", "user2"]))

        persisted = self._service(self._reopen()).list_bookings("room1")
        self.assertEqual(len(persisted), 1)
        self.assertEqual(sum(1 for result in results if result is not None), 1)
        self.assertEqual(sum(1 for result in results if result is None), 1)

    def test_s7_cancelled_booking_survives_reopen(self) -> None:
        service = BookingService(
            self.repository,
            clock=lambda: at(9),
            notification_service=create_autospec(NotificationService, instance=True),
        )
        booking = service.create_booking("room1", "user1", at(10), at(11))
        cancelled = service.cancel_booking(booking.id, "user1")

        read_service = self._service(self._reopen())
        saved = read_service.get_booking(booking.id)

        self.assertEqual(saved, cancelled)
        self.assertEqual(saved.status, BookingStatus.CANCELLED)

    def test_s8_concurrent_cancellation_succeeds_once(self) -> None:
        booking = self._service(self.repository).create_booking(
            "room1", "user1", at(10), at(11)
        )
        before_update = Barrier(2, timeout=5)

        def clock() -> datetime:
            before_update.wait()
            return at(9)

        def try_cancel(user_id: str) -> Booking | BookingCancellationError:
            repository = self._reopen()
            service = BookingService(
                repository,
                clock=clock,
                notification_service=create_autospec(NotificationService, instance=True),
            )
            try:
                return service.cancel_booking(booking.id, user_id)
            except BookingCancellationError as error:
                return error

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(try_cancel, ["user1", "user1"]))

        successful = [result for result in results if isinstance(result, Booking)]
        errors = [
            result for result in results if isinstance(result, BookingCancellationError)
        ]
        read_service = self._service(self._reopen())
        saved = read_service.get_booking(booking.id)

        self.assertEqual(len(successful), 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(saved.status, BookingStatus.CANCELLED)
        self.assertEqual(successful, [saved])
        self.assertEqual(read_service.list_bookings("room1"), [saved])
