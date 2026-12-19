from contextlib import contextmanager
import sqlite3
from pathlib import Path


class TelegramHistory:
    def __init__(self, database_path: str) -> None:
        self._database_path = Path(database_path)
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(
                """
                create table if not exists telegram_sessions (
                    id integer primary key autoincrement,
                    telegram_user_id integer not null,
                    chat_id integer not null,
                    created_at text not null default current_timestamp
                );
                create table if not exists telegram_active_sessions (
                    telegram_user_id integer not null,
                    chat_id integer not null,
                    session_id integer not null references telegram_sessions(id),
                    primary key (telegram_user_id, chat_id)
                );
                create table if not exists telegram_messages (
                    id integer primary key autoincrement,
                    session_id integer not null references telegram_sessions(id),
                    role text not null check (role in ('user', 'assistant')),
                    content text not null,
                    created_at text not null default current_timestamp
                );
                create index if not exists telegram_messages_session_idx
                    on telegram_messages (session_id, id);
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self._database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("pragma foreign_keys = on")
        connection.execute("pragma busy_timeout = 10000")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def active_session(self, telegram_user_id: int, chat_id: int) -> int:
        with self._connection() as connection:
            row = connection.execute(
                """
                select session_id from telegram_active_sessions
                where telegram_user_id = ? and chat_id = ?
                """,
                (telegram_user_id, chat_id),
            ).fetchone()
            if row:
                return int(row["session_id"])
            return self._create_session(connection, telegram_user_id, chat_id)

    def new_session(self, telegram_user_id: int, chat_id: int) -> int:
        with self._connection() as connection:
            return self._create_session(connection, telegram_user_id, chat_id)

    def _create_session(
        self,
        connection: sqlite3.Connection,
        telegram_user_id: int,
        chat_id: int,
    ) -> int:
        cursor = connection.execute(
            "insert into telegram_sessions (telegram_user_id, chat_id) values (?, ?)",
            (telegram_user_id, chat_id),
        )
        session_id = int(cursor.lastrowid)
        connection.execute(
            """
            insert into telegram_active_sessions
                (telegram_user_id, chat_id, session_id)
            values (?, ?, ?)
            on conflict (telegram_user_id, chat_id)
            do update set session_id = excluded.session_id
            """,
            (telegram_user_id, chat_id, session_id),
        )
        return session_id

    def history(self, session_id: int, limit: int = 12) -> list[dict[str, str]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                select role, content from telegram_messages
                where session_id = ?
                order by id desc
                limit ?
                """,
                (session_id, limit),
            ).fetchall()
        return [
            {"role": row["role"], "content": row["content"]}
            for row in reversed(rows)
        ]

    def append_turn(
        self, session_id: int, user_message: str, assistant_message: str
    ) -> None:
        with self._connection() as connection:
            connection.executemany(
                """
                insert into telegram_messages (session_id, role, content)
                values (?, ?, ?)
                """,
                [
                    (session_id, "user", user_message),
                    (session_id, "assistant", assistant_message),
                ],
            )
