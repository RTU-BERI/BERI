"""Explicit one-process local demo launcher; never a production server."""
import atexit
import ipaddress
import logging
import signal
from io import StringIO
from threading import Event, Thread

from django.conf import settings
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.contrib.staticfiles.management.commands.runserver import Command as Runserver
from django.core.management.base import CommandError
from django.core.servers.basehttp import WSGIServer


def run_maintenance(stop):
    from apps.payments.services import resolve_due_payments

    def expire():
        call_command("expire_reservations", stdout=StringIO())

    def recover():
        call_command("process_initial_payments", stdout=StringIO())

    operations = [expire]
    if settings.PAYMENT_ADAPTER == "test":
        operations += [recover, resolve_due_payments]
    try:
        while not stop.is_set():
            for operation in operations:
                if stop.is_set():
                    return
                try:
                    close_old_connections()
                    operation()
                except Exception:
                    logging.getLogger(__name__).exception("Ошибка фоновой операции %s", operation.__name__)
            stop.wait(15)
    finally:
        connections.close_all()


class LocalServer(WSGIServer):
    def server_bind(self):
        super().server_bind()
        if not ipaddress.ip_address(self.socket.getsockname()[0]).is_loopback:
            raise CommandError("The auth demo must bind a loopback address.")
        settings.BERI_LOCAL_BIND_CONFIRMED = True

    def serve_forever(self, poll_interval=0.5):
        stop = Event()
        worker = Thread(target=run_maintenance, args=(stop,), name="beri-demo-maintenance", daemon=True)

        def shutdown_worker():
            stop.set()
            worker.join(timeout=2)

        worker.start()
        # В режиме autoreload процесс может выйти из главного потока.
        atexit.register(shutdown_worker)
        try:
            return super().serve_forever(poll_interval)
        finally:
            atexit.unregister(shutdown_worker)
            shutdown_worker()


class Command(Runserver):
    help = "Serve the local auth demo on loopback only, without production guarantees."
    server_cls = LocalServer

    def run(self, **options):
        if options["use_reloader"]:
            return super().run(**options)
        previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
        try:
            return super().run(**options)
        finally:
            signal.signal(signal.SIGTERM, previous)

    def inner_run(self, *args, **options):
        if self.addr not in {"127.0.0.1", "::1"}:
            raise CommandError("Use run_local_demo 127.0.0.1:8000 (never 0.0.0.0).")
        if not settings.DEBUG or not settings.ALLOWED_HOSTS or not set(settings.ALLOWED_HOSTS) <= {"localhost", "127.0.0.1", "[::1]"}:
            raise CommandError("The demo requires DEBUG and loopback-only ALLOWED_HOSTS.")
        return super().inner_run(*args, **options)
