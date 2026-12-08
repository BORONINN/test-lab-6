# Сервис бронирования переговорных комнат

Практическая работа № 6, вариант 1.

## Установка

Нужен Python 3.10 или новее. Используется стандартная библиотека, дополнительные пакеты устанавливать не нужно.

В командах ниже используется `python`. Если у вас Python запускается командой `python3`, используйте её вместо `python`.

```bash
git clone https://github.com/BORONINN/test-lab-6.git
cd test-lab-6
```

Для версии PR 4 переключитесь на ветку:

```bash
git switch asonov-part4
```

## Запуск тестов

Команды выполняются из корня проекта. В текущей версии проходят все 56 тестов.

```bash
python -m unittest discover -v
```

### Границы тестов

| Вид | Границы тестов | Команда |
| --- | --- | --- |
| Unit | Отдельные правила времени и пересечения интервалов. Хранилище и уведомления не используются. | `python -m unittest tests.test_rules -v` |
| API | Настоящие `BookingService` и хранилище в памяти. Уведомления заменены mock, время отмены задаётся через `clock`. | `python -m unittest tests.test_service tests.test_cancellation tests.test_notifications -v` |
| Contract | Формат `Booking` и списка, значения в вызове уведомления. Работают настоящий сервис и хранилище в памяти, уведомления заменены mock. | `python -m unittest tests.test_contracts -v` |
| System | Настоящие `BookingService` и SQLite в отдельном временном файле для каждого теста. Уведомления заменены mock, часы фиксированы. | `python -m unittest tests.test_system -v` |

Системные тесты подключают SQLite к сервису напрямую. В них проверяются переоткрытие базы и запросы из разных соединений.

## Запуск с SQLite

`create_service` получает путь к базе, список комнат и сервис уведомлений:

```bash
python - <<'PYTHON'
from unittest.mock import create_autospec

from booking import NotificationService, create_service

notifications = create_autospec(NotificationService, instance=True)
service = create_service("bookings.sqlite", ["room1", "room2"], notifications)
print(service.list_bookings("room1"))
PYTHON
```

При первом запуске создаётся `bookings.sqlite`. При следующих запусках с тем же файлом сохранённые комнаты и брони остаются доступны. В примере уведомления заменены mock, как и в тестах.

## Программный API

Пример с хранилищем в памяти и фиксированными часами:

```python
from datetime import datetime
from unittest.mock import create_autospec

from booking import BookingService, InMemoryBookingRepository, NotificationService

repository = InMemoryBookingRepository(["room1", "room2"])
notifications = create_autospec(NotificationService, instance=True)
service = BookingService(
    repository,
    clock=lambda: datetime(2030, 1, 15, 9, 0),
    notification_service=notifications,
)

booking = service.create_booking(
    room_id="room1",
    user_id="user1",
    start_at=datetime(2030, 1, 15, 10, 0),
    end_at=datetime(2030, 1, 15, 11, 0),
)
print(service.get_booking(booking.id))
print(service.list_bookings("room1"))
print(service.cancel_booking(booking.id, "user1"))
notifications.notify_booking_created.assert_called_once()
```

- `create_booking(room_id, user_id, start_at, end_at) -> Booking` сохраняет бронь со статусом `ACTIVE`. Идентификаторы передаются строками, время - как локальный `datetime` офиса без часового пояса. Некорректное время вызывает `InvalidBookingTimeError`, неизвестная комната - `RoomNotFoundError`, пересечение активных броней - `BookingConflictError`.
- `get_booking(booking_id) -> Booking` возвращает запись любого статуса. Для неизвестного ID возникает `BookingNotFoundError`.
- `list_bookings(room_id) -> list[Booking]` возвращает записи комнаты обоих статусов в порядке начала и ID. Если у комнаты нет записей, возвращается `[]`.
- `cancel_booking(booking_id, user_id) -> Booking` отменяет только свою активную бронь до начала. Возвращает и сохраняет `CANCELLED`; ID, комната, владелец и время не изменяются. Чужая, повторная или поздняя отмена вызывает `BookingCancellationError`, неизвестный ID - `BookingNotFoundError`. В момент начала отмена уже запрещена.

`BookingService` принимает реализацию `BookingRepository`. Метод `add(booking)` проверяет комнату и атомарно отклоняет пересечение активных записей при вставке. `get(booking_id)` возвращает запись или `None`, а `list_for_room(room_id)` возвращает записи комнаты обоих статусов. В хранилище в памяти список доступных комнат задаётся при создании объекта.

## Тесты PR 1

[PR 1 - создание и чтение бронирований](https://github.com/BORONINN/test-lab-6/pull/1)

| Сценарии | Что проверяется |
| --- | --- |
| U1–U4 | Порядок границ, рабочий день 08:00–20:00, длительность 30–120 минут, пересечение и соприкосновение интервалов. Проверки вызываются напрямую. |
| A2–A3 | Чтение обоих статусов, выборка по комнате, отказ при пересечении и сохранение только одной брони при одновременных запросах. Используется сервис с хранилищем в памяти. |

- [Red - тесты и заготовки API](https://github.com/BORONINN/test-lab-6/commit/80d4bbd4bda99733e07eb5cdeab5c99a3702ed3b).
- [Green - рабочая реализация](https://github.com/BORONINN/test-lab-6/commit/85a1e9ddf9192c66e3fd75c58b7e7f0ec483d0e2).


## Отмена и часы

`clock` - функция без аргументов, возвращающая локальный `datetime` без часового пояса. По умолчанию используется `datetime.now`. В тестах часы задаются явно: проверки не зависят от даты запуска и не используют ожидания.

Хранилище предоставляет `update_status(booking_id, expected_status, new_status) -> Booking`. В памяти проверка ожидаемого статуса и обновление выполняются под одной блокировкой, в SQLite — в одной транзакции `BEGIN IMMEDIATE`. Если статус уже изменился, возникает `BookingCancellationError`. Это не позволяет двум запросам успешно отменить одну бронь. Неизвестный ID вызывает `BookingNotFoundError`. Обновление не удаляет запись; реактивация через этот метод запрещена.

## Уведомления

Компонент `notification_service` обязательно передаётся в `BookingService` по интерфейсу `NotificationService`. Его метод — `notify_booking_created(user_id, booking_id, room_id, start_at, end_at)`. Идентификаторы передаются строками, начало и конец — как `datetime`. Метод возвращает `None`.

После успешного сохранения сервис вызывает этот метод один раз с именованными аргументами. Значения берутся из созданной брони; секунды времени не округляются. Если валидация или сохранение завершается ошибкой, вызова нет. Отмена не вызывает уведомление о создании.

Реализация внешнего сервиса в проект не входит. Пример и тесты используют `create_autospec(NotificationService, instance=True)`: mock проверяет сигнатуру и фиксирует вызовы, не отправляя сообщений. Если внешний компонент выбрасывает исключение, оно передаётся вызывающему коду; уже сохранённая бронь остаётся в хранилище. Повторные отправки не реализованы.

## Тесты PR 2

[PR 2 — отмена и уведомления](https://github.com/BORONINN/test-lab-6/pull/2)

| Сценарий | Проверки |
| --- | --- |
| A1 | Статус ACTIVE, сохранение возвращаемой записи, один вызов уведомления, сохранение до вызова. |
| A4 | Отмена владельцем, сохранение CANCELLED, неизменность остальных полей, доступность записи после отмены. |
| C1 | Формат Booking отдельно для создания и чтения. |
| C2 | Формат заполненного списка и пустой список отдельными тестами. |
| C3 | Сигнатура вызова Notification Service и пять значений из созданной брони. |
| C4 | Сохранение секунд начала и окончания отдельными тестами. |

Дополнительно проверяются запреты чужой, повторной и поздней отмены, неизвестный ID, освобождение интервала и отсутствие уведомления при отказе в создании. В API-тестах работают настоящая бизнес-логика и хранилище в памяти. Часы фиксированы, внешний компонент заменён mock. Контрактные тесты проверяют структуры Python и вызовы интерфейса. Системные сценарии S2, S4, S5, S6 относятся к PR 3, а S1, S3, S7, S8 — к PR 4.

Тесты API и контрактов разделены по поведению и имеют независимую подготовку. Несколько утверждений используются для проверки одного результата, например отказа без изменения записи. Составные проверки чтения и соседних интервалов из PR 1 разделены на отдельные тесты.

### История изменений PR 2

- [test: define booking cancellation rules (Red)](https://github.com/BORONINN/test-lab-6/commit/ddc2d64a754aff07e9eb807b2923e2d6db61d499).
- [feat: implement booking cancellation (Green)](https://github.com/BORONINN/test-lab-6/commit/148c0fc24bc50f37880365b4606d1d5e927d1739).
- [test: define booking notification contracts (Red)](https://github.com/BORONINN/test-lab-6/commit/4de19529903e32b0eedf25f06bc93587a9d573d9).
- [feat: notify after saving a booking (Green)](https://github.com/BORONINN/test-lab-6/commit/0b177bb5ffca5f177a139edef1135520be69be80).
- [test: separate booking API scenarios](https://github.com/BORONINN/test-lab-6/commit/1fe075cec2044cbcfddf7479375d8b980e7b4a9a).

Проверенный коммит реализации PR 2: `1fe075cec2044cbcfddf7479375d8b980e7b4a9a`.

## Хранилище SQLite

[PR 3 — создание и чтение броней в SQLite](https://github.com/BORONINN/test-lab-6/pull/3)

`SqliteBookingRepository(database_path, room_ids=...)` создаёт файл SQLite, таблицы `rooms` и `bookings`, регистрирует комнаты. `SqliteBookingRepository.reopen(database_path)` открывает существующую базу без повторной регистрации комнат.

Метод `add` проверяет комнату и пересечение с активными бронями в одной транзакции (`BEGIN IMMEDIATE`). Реализованы `get`, `list_for_room` и `update_status`. Проверка ожидаемого статуса и его изменение тоже выполняются в одной транзакции. При ошибке изменения откатываются, соединение закрывается.

В системных тестах хранилище подключается к сервису напрямую:

```python
from booking import BookingService, SqliteBookingRepository
from unittest.mock import create_autospec
from booking import NotificationService

repository = SqliteBookingRepository("bookings.sqlite", room_ids=["room1", "room2"])
service = BookingService(
    repository,
    notification_service=create_autospec(NotificationService, instance=True),
)
```

## Тесты PR 3 (system)

| Сценарий | Что проверяется |
| --- | --- |
| S2 | Пересечение в одной комнате отклоняется. Соседний интервал и пересекающийся интервал в другой комнате создаются. |
| S4 | После переоткрытия файла валидная бронь читается; отклонённые запросы не оставили строк. |
| S5 | После переоткрытия `list_bookings` для комнаты не смешивает записи других комнат. |
| S6 | Два параллельных запроса через разные соединения к одному файлу: одна бронь и один `BookingConflictError`. |

Системные тесты подключают `SqliteBookingRepository` к `BookingService` напрямую; Notification Service заменён `create_autospec`.

### TDD-коммиты PR 3

- [Red — системные тесты SQLite](https://github.com/BORONINN/test-lab-6/commit/e443026ac4500a979b06b497cb74d92677d3288c).
- [Green — реализация хранилища](https://github.com/BORONINN/test-lab-6/commit/b4dea4d32377d2655b97aba246642785539f5ea2).

## PR 4 — отмена бронирований в SQLite

[Изменения ветки asonov-part4](https://github.com/BORONINN/test-lab-6/compare/main...asonov-part4)

Ссылка на PR будет добавлена после его создания.

В SQLite реализован `update_status`. Проверка ожидаемого статуса и его изменение выполняются в одной транзакции `BEGIN IMMEDIATE`. При одновременной отмене один запрос успешен, второй получает `BookingCancellationError`. Остальные поля брони сохраняются, при ошибке изменения откатываются.

### Системные сценарии PR 4

| Сценарий | Что проверяется |
| --- | --- |
| S1 | После отмены тот же интервал бронируется снова. Повторная отмена отклоняется. У записей разные ID: старая остаётся `CANCELLED`, новая получает `ACTIVE`. Уведомлений о создании — два. |
| S3 | Чужая отмена, отмена ровно в момент начала и после начала отклоняются. После каждой попытки запись в базе остаётся `ACTIVE`. |
| S7 | После переоткрытия базы отменённая бронь доступна по ID со статусом `CANCELLED`. |
| S8 | Два запроса из разных соединений отменяют одну бронь: один успех и один `BookingCancellationError`. В базе остаётся одна запись `CANCELLED`. |

В S8 барьер в тестовых часах позволяет обоим запросам прочитать `ACTIVE` до обновления. После этого запросы проверяют атомарную отмену в SQLite.

### TDD-коммиты PR 4

| Этап | Коммит | Результат системных тестов |
| --- | --- | --- |
| Red | [add cancellation tests](https://github.com/BORONINN/test-lab-6/commit/78b10900abc8cf5b0a9a6d2856d7ed8db2331646) | Из 8 тестов 5 проходят. S1, S7, S8 завершаются с `NotImplementedError`, поскольку отмена в SQLite ещё не реализована. |
| Green | [implement sqlite cancellation](https://github.com/BORONINN/test-lab-6/commit/5174a3ddb41147e86da78209fa46290314476222) | Все 8 тестов проходят. |
| Refactor | [simplify test setup](https://github.com/BORONINN/test-lab-6/commit/7c3ac47208c6020f898d688df3af84167d9a9f25) | Повторяющаяся настройка сервиса вынесена в общий метод. Все 8 тестов проходят. |

Проверить этапы локально можно командами:

```bash
git switch --detach 78b1090
python -m unittest tests.test_system -v
git switch --detach 5174a3d
python -m unittest tests.test_system -v
git switch --detach 7c3ac47
python -m unittest tests.test_system -v
git switch asonov-part4
```

Итоговый коммит реализации: [`d5ff34d7eb8d5e6de919fde66f4101f745e07870`](https://github.com/BORONINN/test-lab-6/commit/d5ff34d7eb8d5e6de919fde66f4101f745e07870). В нём добавлен обычный запуск через `create_service`. На этой версии проходят все 56 тестов проекта.
