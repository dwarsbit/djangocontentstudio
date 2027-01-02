"""
PostgresHuey: an enqueue sends NOTIFY, and an idle worker waits for it
instead of polling the task table, checking every listen_fallback seconds
anyway. The queue tests need PostgreSQL (TEST_POSTGRES_HOST).
"""

import os
import threading
import time
import uuid
from unittest import mock

import pytest

from content_studio.contrib.settings import huey as huey_module
from content_studio.contrib.settings.huey import (
    PostgresHuey,
    PostgresStorage,
    SqlStorage,
    channel_name,
)

postgresql = pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_HOST"), reason="Needs PostgreSQL."
)


def test_channel_names_fit_postgres():
    name = channel_name("x" * 500)

    assert len(name) <= 63
    assert name.startswith("huey_") and name.isidentifier()
    assert channel_name("site") == channel_name("site")
    assert channel_name("site") != channel_name("other")


@pytest.fixture
def make_queue(db):
    from django.db import connection

    from content_studio.contrib.settings.huey import postgres_database

    if connection.vendor != "postgresql":
        pytest.skip("Needs PostgreSQL.")

    made = []

    def make(**kwargs):
        queue = PostgresHuey(
            f"listen-{uuid.uuid4().hex}",
            database=postgres_database(connection.settings_dict),
            immediate=False,
            **kwargs,
        )
        made.append(queue)
        return queue

    yield make

    for queue in made:
        queue.storage.flush_queue()
        queue.storage.close()


def healthy(storage, timeout=5.0):
    listener = storage.listener()
    deadline = time.monotonic() + timeout
    while not listener.healthy and time.monotonic() < deadline:
        time.sleep(0.02)
    assert listener.healthy
    return listener


class Worker(threading.Thread):
    """Calls dequeue() like Huey's worker: no sleep, the storage blocks."""

    def __init__(self, storage):
        super().__init__(daemon=True)
        self.storage = storage
        self.stop = threading.Event()
        self.got = []

    def run(self):
        while not self.stop.is_set():
            data = self.storage.dequeue()
            if data is not None:
                self.got.append((time.monotonic(), data))


def wait_for(condition, timeout):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


@postgresql
def test_a_waiting_worker_starts_a_new_task_at_once(make_queue):
    queue = make_queue(listen_fallback=30)
    healthy(queue.storage)
    worker = Worker(queue.storage)
    worker.start()
    time.sleep(0.3)  # Idle: waiting for a notification.

    sent = time.monotonic()
    queue.storage.enqueue(b"task")

    try:
        assert wait_for(lambda: worker.got, 2)
        received, data = worker.got[0]
        assert data == b"task"
        assert received - sent < 0.5
    finally:
        worker.stop.set()
        worker.join(3)


@postgresql
def test_an_idle_worker_does_not_poll_the_table(make_queue):
    queue = make_queue(listen_fallback=30)
    healthy(queue.storage)

    with mock.patch.object(SqlStorage, "dequeue", return_value=None) as polled:
        worker = Worker(queue.storage)
        worker.start()
        time.sleep(2.5)
        worker.stop.set()
        worker.join(3)

    # One look when it starts, none while nothing is enqueued.
    assert polled.call_count == 1


@postgresql
def test_a_lost_notification_costs_at_most_the_fallback(make_queue):
    queue = make_queue(listen_fallback=1.5)
    healthy(queue.storage)
    worker = Worker(queue.storage)
    worker.start()
    time.sleep(0.2)

    with mock.patch.object(PostgresStorage, "notify"):
        queue.storage.enqueue(b"quiet")

    try:
        assert wait_for(lambda: worker.got, 3.5)
    finally:
        worker.stop.set()
        worker.join(3)


@postgresql
def test_the_listener_listens_again_after_the_server_drops_it(make_queue):
    from django.db import connection

    queue = make_queue(listen_fallback=30)
    listener = healthy(queue.storage)
    pid = listener._connection.info.backend_pid

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_terminate_backend(%s)", [pid])

    assert wait_for(
        lambda: listener.healthy
        and listener._connection is not None
        and listener._connection.info.backend_pid != pid,
        10,
    )

    worker = Worker(queue.storage)
    worker.start()
    time.sleep(0.2)
    sent = time.monotonic()
    queue.storage.enqueue(b"after")

    try:
        assert wait_for(lambda: worker.got, 2)
        assert worker.got[0][0] - sent < 0.5
    finally:
        worker.stop.set()
        worker.join(3)


@postgresql
def test_dequeue_returns_within_its_wait_so_the_worker_can_stop(make_queue):
    queue = make_queue(listen_fallback=30)
    healthy(queue.storage)
    queue.storage.dequeue()

    started = time.monotonic()
    assert queue.storage.dequeue() is None
    assert time.monotonic() - started < 1.5


@postgresql
def test_tasks_are_drained_before_waiting(make_queue):
    queue = make_queue(listen_fallback=30)
    healthy(queue.storage)

    for n in range(3):
        queue.storage.enqueue(f"t{n}".encode())

    started = time.monotonic()
    got = [queue.storage.dequeue() for _ in range(3)]

    assert got == [b"t0", b"t1", b"t2"]
    assert time.monotonic() - started < 0.5


@postgresql
def test_without_listen_it_polls(make_queue):
    queue = make_queue(listen=False)

    assert queue.storage.blocking is False
    queue.storage.enqueue(b"task")
    assert queue.storage.dequeue() == b"task"
    assert queue.storage._listener is None


@postgresql
def test_close_stops_the_listener(make_queue):
    queue = make_queue()
    listener = healthy(queue.storage)

    queue.storage.close()

    assert wait_for(lambda: not listener._thread.is_alive(), 7)
    # A later dequeue starts a new one.
    queue.storage.dequeue()
    assert queue.storage._listener is not listener


def test_a_notify_failure_only_logs(caplog):
    storage = PostgresStorage.__new__(PostgresStorage)
    storage.channel, storage.listen_fallback = "huey_x", 10
    storage.database = mock.Mock(execute_sql=mock.Mock(side_effect=RuntimeError))

    storage.notify()

    assert "notify the workers" in caplog.text
    assert huey_module.logger.name == "content_studio.tasks"


@postgresql
def test_a_consumer_runs_a_task_at_once(make_queue):
    queue = make_queue(listen_fallback=30)
    done = threading.Event()

    @queue.task()
    def ping():
        done.set()

    consumer = queue.create_consumer(workers=1, worker_type="thread", periodic=False)
    consumer.start()

    try:
        healthy(queue.storage)
        time.sleep(0.5)  # The worker is idle.
        sent = time.monotonic()
        ping()
        assert done.wait(2)
        assert time.monotonic() - sent < 0.5
    finally:
        consumer.stop(graceful=True)
