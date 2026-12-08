from .service import BookingService
from .sqlite_repository import SqliteBookingRepository


def create_service(database_path, room_ids, notification_service):
    repository = SqliteBookingRepository(database_path, room_ids)
    return BookingService(repository, notification_service=notification_service)
