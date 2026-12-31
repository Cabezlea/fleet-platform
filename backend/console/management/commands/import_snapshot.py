"""Import one consistent SQLite snapshot into a freshly migrated PostgreSQL company."""

import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    def handle(self, *args, **kwargs):
        if connection.vendor != "postgresql":
            raise CommandError("The target must be PostgreSQL.")
        with TemporaryDirectory() as directory:
            source = Path(directory) / "purchasing.sqlite3"
            fixture = Path(directory) / "snapshot.json"
            with source.open("xb") as file:
                shutil.copyfileobj(sys.stdin.buffer, file)
            if not source.stat().st_size:
                raise CommandError("Missing source.")
            db = sqlite3.connect(source)
            try:
                if (
                    db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                    or db.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise CommandError("Repair SQLite integrity errors before migration.")
                if not db.execute(
                    "SELECT 1 FROM django_migrations WHERE app='purchasing'"
                ).fetchone():
                    raise CommandError("Expected the Django purchasing database.")
            finally:
                db.close()

            def sqlite(*cmd):
                subprocess.run(
                    [sys.executable, str(settings.BASE_DIR / "manage.py"), *cmd],
                    check=True,
                    env={**os.environ, "FLEET_POSTGRES": "0", "FLEET_DATA_DIR": directory},
                )

            sqlite("migrate", "--noinput")
            sqlite(
                "dumpdata",
                "--all",
                "--natural-foreign",
                "--exclude=contenttypes",
                "--exclude=auth.permission",
                "--exclude=sessions",
                "--exclude=console.loginbucket",
                "-o",
                str(fixture),
            )
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(931207)")
                for model in apps.get_models():
                    if (
                        model._meta.label_lower
                        not in (
                            "contenttypes.contenttype",
                            "auth.permission",
                            "console.loginbucket",
                        )
                        and model._base_manager.exists()
                    ):
                        raise CommandError(
                            "Target already contains data. Refusing to merge or replace records."
                        )
                call_command("loaddata", str(fixture))
                # Compare every copied table before committing the import.
                db = sqlite3.connect(source)
                try:
                    for model in apps.get_models(include_auto_created=True):
                        if model._meta.label_lower in (
                            "contenttypes.contenttype",
                            "auth.permission",
                            "sessions.session",
                            "console.loginbucket",
                        ):
                            continue
                        table = connection.ops.quote_name(model._meta.db_table)
                        if (
                            db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                            != model._base_manager.count()
                        ):
                            raise CommandError(
                                f"Row count mismatch in {table}. Import rolled back."
                            )
                finally:
                    db.close()
