import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY, message TEXT NOT NULL, created TEXT NOT NULL);
            ''')

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def activity(self, message):
        with self.db() as db:
            db.execute('INSERT INTO activity(message,created) VALUES(?,?)', (message, now()))

    def state(self):
        with self.db() as db:
            return {'tasks': [dict(r) for r in db.execute('SELECT * FROM tasks ORDER BY id DESC LIMIT 100')],
                    'activity': [dict(r) for r in db.execute('SELECT * FROM activity ORDER BY id DESC LIMIT 20')]}

    def task(self, title):
        title = title.strip()
        if not title or len(title) > 180:
            raise ValueError('Zadanie musi mieć od 1 do 180 znaków.')
        with self.db() as db:
            db.execute('INSERT INTO tasks(title,status,created) VALUES(?,?,?)', (title, 'todo', now()))
        self.activity('Dodano zadanie do planu pracy.')

    def move_task(self, ident, status):
        if status not in ('todo', 'doing', 'done'):
            raise ValueError('Nieprawidłowy status zadania.')
        with self.db() as db:
            result = db.execute('UPDATE tasks SET status=? WHERE id=?', (status, ident))
            if not result.rowcount:
                raise ValueError('Nie znaleziono zadania.')
        self.activity('Zmieniono status zadania w planie pracy.')
