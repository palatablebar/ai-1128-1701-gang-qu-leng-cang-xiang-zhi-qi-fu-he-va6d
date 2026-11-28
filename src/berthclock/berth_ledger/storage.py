import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEMURRAGE_REGISTER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS releases (
    version INTEGER PRIMARY KEY,
    document TEXT UNIQUE NOT NULL,
    issued_at TEXT NOT NULL,
    operator TEXT NOT NULL,
    budget INTEGER NOT NULL CHECK (budget >= 0),
    item_count INTEGER NOT NULL CHECK (item_count > 0),
    body TEXT NOT NULL
);
'''


class DemurrageRegister:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as database:
            database.execute(DEMURRAGE_REGISTER_SCHEMA)

    @contextmanager
    def connection(self):
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self):
        with self.connection() as database:
            database.execute('BEGIN IMMEDIATE')
            try:
                yield database
                database.commit()
            except BaseException:
                database.rollback()
                raise


def version(database):
    return database.execute('SELECT COALESCE(MAX(version), 0) FROM releases').fetchone()[0]
