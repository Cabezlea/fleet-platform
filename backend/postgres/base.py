from django.db.backends.postgresql.base import DatabaseWrapper as PostgreSQL


class DatabaseWrapper(PostgreSQL):
    def prepare_database(self):
        super().prepare_database()
        if self.pg_version < 180000:
            raise RuntimeError(
                "Fleet requires PostgreSQL 18+ for LIKE on case-insensitive columns."
            )
        with self.cursor() as cursor:
            cursor.execute("""CREATE COLLATION IF NOT EXISTS public.nocase
            (provider = icu, locale = 'und-u-ks-level2', deterministic = false)""")
