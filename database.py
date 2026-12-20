from __future__ import annotations


import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator
import hashlib
import hmac
import os
import secrets

DB_PATH = Path(os.environ.get("CORPAI_DB", Path(__file__).resolve().parent / "data" / "corpai.db"))

ROLE_OWNER = "Власник"
ROLE_ADMIN = "Адміністратор"
ROLE_EMPLOYEE = "Співробітник"
ROLES = (ROLE_OWNER, ROLE_ADMIN, ROLE_EMPLOYEE)
ROLE_RANK = {ROLE_OWNER: 3, ROLE_ADMIN: 2, ROLE_EMPLOYEE: 1}
ROLE_PERMISSIONS = {
    ROLE_OWNER: frozenset({"chat", "documents", "analytics", "invites", "members", "manage_admins"}),
    ROLE_ADMIN: frozenset({"chat", "documents", "analytics", "invites", "members"}),
    ROLE_EMPLOYEE: frozenset({"chat"}),
}
PBKDF2_ROUNDS = 120_000
INVITE_TTL_DAYS = 7


def company_key(company_name: str) -> str:
    return " ".join(company_name.split()).casefold()


def hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
    except (ValueError, TypeError):
        return False
    check = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS).hex()
    return hmac.compare_digest(check, digest_hex)


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


def now_stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class PermissionDenied(ValueError):
    pass


def can(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def assignable_roles(actor_role: str) -> tuple[str, ...]:
    if can(actor_role, "manage_admins"):
        return (ROLE_ADMIN, ROLE_EMPLOYEE)
    if can(actor_role, "invites"):
        return (ROLE_EMPLOYEE,)
    return ()


def can_manage_member(actor_role: str, target_role: str) -> bool:
    return can(actor_role, "members") and ROLE_RANK.get(actor_role, 0) > ROLE_RANK.get(target_role, 0)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                company_name TEXT NOT NULL,
                company_key TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_key TEXT NOT NULL,
                company_name TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                content TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                uploaded_by TEXT NOT NULL,
                uploaded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_key TEXT NOT NULL,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS query_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_key TEXT NOT NULL,
                company_name TEXT NOT NULL,
                username TEXT NOT NULL,
                question TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                token_count INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT NOT NULL,
                company_key TEXT NOT NULL UNIQUE,
                created_by TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS invitations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                company_key TEXT NOT NULL,
                role TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                used_by TEXT,
                used_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_users_company ON users(company_key);
            CREATE INDEX IF NOT EXISTS idx_documents_company ON documents(company_key);
            CREATE INDEX IF NOT EXISTS idx_chat_owner ON chat_messages(company_key, username);
            CREATE INDEX IF NOT EXISTS idx_logs_company ON query_logs(company_key, created_at);
            CREATE INDEX IF NOT EXISTS idx_invitations_company ON invitations(company_key);

            INSERT OR IGNORE INTO companies (company_name, company_key, created_by, created_at)
            SELECT company_name, company_key, NULL, MIN(created_at)
            FROM users
            GROUP BY company_key;

            UPDATE users
            SET role = 'Власник'
            WHERE role = 'Адміністратор'
              AND id = (
                  SELECT MIN(u.id) FROM users u
                  WHERE u.company_key = users.company_key AND u.role IN ('Адміністратор', 'Власник')
              )
              AND NOT EXISTS (
                  SELECT 1 FROM users o WHERE o.company_key = users.company_key AND o.role = 'Власник'
              );
            """
        )


def _user_view(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "company_name": row["company_name"],
        "company_key": row["company_key"],
        "role": row["role"],
        "created_at": row["created_at"],
    }


def find_company(key: str) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT company_name, company_key
            FROM companies
            WHERE company_key = ?
            LIMIT 1
            """,
            (key,),
        ).fetchone()
    if row is None:
        return None
    return {"company_name": row["company_name"], "company_key": row["company_key"]}


def normalize_invite_code(code: str) -> str:
    return "".join(code.split()).upper()


def _insert_user(
    conn: sqlite3.Connection,
    username: str,
    password: str,
    company_name: str,
    key: str,
    role: str,
) -> dict:
    try:
        cur = conn.execute(
            """
            INSERT INTO users (username, password_hash, company_name, company_key, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (username, hash_password(password), company_name, key, role, now_stamp()),
        )
    except sqlite3.IntegrityError as exc:
        raise ValueError("Користувач з таким логіном уже існує.") from exc
    row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _user_view(row)


def _register_new_company(username: str, password: str, company_name: str) -> dict:
    company_name = " ".join(company_name.split())
    if len(company_name) < 2 or len(company_name) > 80:
        raise ValueError("Назва компанії: від 2 до 80 символів.")
    key = company_key(company_name)
    with connect() as conn:
        looks_like_code = conn.execute(
            "SELECT 1 FROM invitations WHERE code = ?", (normalize_invite_code(company_name),)
        ).fetchone()
        if looks_like_code:
            raise ValueError(
                "Схоже, ви ввели код запрошення замість назви компанії. "
                "Оберіть режим «Приєднатися за кодом запрошення»."
            )
        try:
            conn.execute(
                """
                INSERT INTO companies (company_name, company_key, created_by, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (company_name, key, username, now_stamp()),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                "Компанія з такою назвою вже існує. Попросіть її адміністратора надіслати вам код запрошення."
            ) from exc
        return _insert_user(conn, username, password, company_name, key, ROLE_OWNER)


def _register_by_invitation(username: str, password: str, code: str) -> dict:
    invalid = "Код запрошення недійсний, уже використаний або прострочений."
    with connect() as conn:
        invite = conn.execute(
            """
            SELECT i.role, i.expires_at, i.used_by, c.company_name, c.company_key
            FROM invitations i
            JOIN companies c ON c.company_key = i.company_key
            WHERE i.code = ?
            """,
            (code,),
        ).fetchone()
        if invite is None or invite["used_by"] is not None or invite["expires_at"] < now_stamp():
            raise ValueError(invalid)
        user = _insert_user(
            conn, username, password, invite["company_name"], invite["company_key"], invite["role"]
        )
        cur = conn.execute(
            "UPDATE invitations SET used_by = ?, used_at = ? WHERE code = ? AND used_by IS NULL",
            (username, now_stamp(), code),
        )
        if cur.rowcount == 0:
            raise ValueError(invalid)
        return user


def create_user(
    username: str,
    password: str,
    company_name: str | None = None,
    invite_code: str | None = None,
) -> dict:
    username = username.strip()
    if len(username) < 3 or len(username) > 32:
        raise ValueError("Логін має містити від 3 до 32 символів.")
    if any(ch.isspace() for ch in username):
        raise ValueError("Логін не повинен містити пробілів.")
    if len(password) < 6:
        raise ValueError("Пароль має містити щонайменше 6 символів.")

    if invite_code is not None:
        code = normalize_invite_code(invite_code)
        if not code:
            raise ValueError("Введіть код запрошення.")
        return _register_by_invitation(username, password, code)
    return _register_new_company(username, password, company_name or "")


def authenticate(username: str, password: str) -> dict | None:
    username = username.strip()
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        return None
    return _user_view(row)


def get_user(user_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return _user_view(row) if row else None


def _actor_role(conn: sqlite3.Connection, company_key_value: str, actor: str) -> str:
    row = conn.execute(
        "SELECT role FROM users WHERE username = ? AND company_key = ?",
        (actor, company_key_value),
    ).fetchone()
    if row is None:
        raise PermissionDenied("Недостатньо прав для цієї дії.")
    return row["role"]


def _member_row(conn: sqlite3.Connection, company_key_value: str, username: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT username, role FROM users WHERE username = ? AND company_key = ?",
        (username, company_key_value),
    ).fetchone()
    if row is None:
        raise ValueError("Користувача не знайдено.")
    return row


def list_members(company_key_value: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, username, role, created_at
            FROM users
            WHERE company_key = ?
            ORDER BY
                CASE role WHEN 'Власник' THEN 0 WHEN 'Адміністратор' THEN 1 ELSE 2 END,
                username
            """,
            (company_key_value,),
        ).fetchall()
    return [dict(row) for row in rows]


def change_member_role(company_key_value: str, actor: str, target_username: str, new_role: str) -> None:
    with connect() as conn:
        actor_role = _actor_role(conn, company_key_value, actor)
        if not can(actor_role, "manage_admins"):
            raise PermissionDenied("Змінювати ролі може лише власник компанії.")
        if new_role not in (ROLE_ADMIN, ROLE_EMPLOYEE):
            raise ValueError("Оберіть роль: Адміністратор або Співробітник.")
        target = _member_row(conn, company_key_value, target_username)
        if target["role"] == ROLE_OWNER:
            raise PermissionDenied("Роль власника змінити не можна.")
        conn.execute(
            "UPDATE users SET role = ? WHERE username = ? AND company_key = ?",
            (new_role, target_username, company_key_value),
        )


def remove_member(company_key_value: str, actor: str, target_username: str) -> None:
    with connect() as conn:
        actor_role = _actor_role(conn, company_key_value, actor)
        target = _member_row(conn, company_key_value, target_username)
        if target_username == actor:
            raise PermissionDenied("Не можна видалити власний акаунт.")
        if not can_manage_member(actor_role, target["role"]):
            raise PermissionDenied("Недостатньо прав для видалення цього користувача.")
        conn.execute(
            "DELETE FROM chat_messages WHERE company_key = ? AND username = ?",
            (company_key_value, target_username),
        )
        conn.execute(
            "DELETE FROM users WHERE username = ? AND company_key = ?",
            (target_username, company_key_value),
        )


def create_invitation(company_key_value: str, role: str, created_by: str) -> dict:
    with connect() as conn:
        actor_role = _actor_role(conn, company_key_value, created_by)
        if not can(actor_role, "invites") or role not in assignable_roles(actor_role):
            raise PermissionDenied("Ваша роль не дозволяє створювати запрошення з такою роллю.")
        code = secrets.token_hex(5).upper()
        expires_at = (datetime.now() + timedelta(days=INVITE_TTL_DAYS)).strftime("%Y-%m-%d %H:%M")
        conn.execute(
            """
            INSERT INTO invitations (code, company_key, role, created_by, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (code, company_key_value, role, created_by, now_stamp(), expires_at),
        )
    return {"code": code, "role": role, "expires_at": expires_at}


def list_invitations(company_key_value: str, limit: int = 50) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT code, role, created_by, created_at, expires_at, used_by, used_at
            FROM invitations
            WHERE company_key = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (company_key_value, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def revoke_invitation(code: str, company_key_value: str, actor: str) -> bool:
    with connect() as conn:
        actor_role = _actor_role(conn, company_key_value, actor)
        row = conn.execute(
            "SELECT role FROM invitations WHERE code = ? AND company_key = ? AND used_by IS NULL",
            (code, company_key_value),
        ).fetchone()
        if row is None:
            return False
        if not can(actor_role, "invites") or row["role"] not in assignable_roles(actor_role):
            raise PermissionDenied("Недостатньо прав для відкликання цього запрошення.")
        conn.execute("DELETE FROM invitations WHERE code = ?", (code,))
    return True


def add_document(
    company_key_value: str,
    company_name: str,
    filename: str,
    file_type: str,
    content: str,
    uploaded_by: str,
) -> dict:
    text = content.strip()
    if not text:
        raise ValueError("У файлі немає тексту для бази знань.")
    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO documents (
                company_key, company_name, filename, file_type, content,
                char_count, uploaded_by, uploaded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                company_key_value,
                company_name,
                filename,
                file_type,
                text,
                len(text),
                uploaded_by,
                now_stamp(),
            ),
        )
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def list_documents(company_key_value: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, file_type, char_count, uploaded_by, uploaded_at
            FROM documents
            WHERE company_key = ?
            ORDER BY id DESC
            """,
            (company_key_value,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_document_texts(company_key_value: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT id, filename, content, uploaded_by, uploaded_at
            FROM documents
            WHERE company_key = ?
            ORDER BY id DESC
            """,
            (company_key_value,),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_document(document_id: int, company_key_value: str) -> bool:
    with connect() as conn:
        cur = conn.execute(
            "DELETE FROM documents WHERE id = ? AND company_key = ?",
            (document_id, company_key_value),
        )
    return cur.rowcount > 0


def add_message(company_key_value: str, username: str, role: str, content: str) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO chat_messages (company_key, username, role, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (company_key_value, username, role, content, now_stamp()),
        )


def get_messages(company_key_value: str, username: str, limit: int = 200) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT role, content, created_at
            FROM chat_messages
            WHERE company_key = ? AND username = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (company_key_value, username, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def clear_messages(company_key_value: str, username: str) -> None:
    with connect() as conn:
        conn.execute(
            "DELETE FROM chat_messages WHERE company_key = ? AND username = ?",
            (company_key_value, username),
        )


def log_query(
    company_key_value: str,
    company_name: str,
    username: str,
    question: str,
    token_count: int | None = None,
) -> None:
    chars = len(question)
    tokens = token_count if token_count is not None else estimate_tokens(question)
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO query_logs (
                company_key, company_name, username, question, char_count, token_count, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (company_key_value, company_name, username, question.strip(), chars, int(tokens), now_stamp()),
        )


def company_metrics(company_key_value: str) -> dict:
    with connect() as conn:
        queries = conn.execute(
            "SELECT COUNT(*) AS n FROM query_logs WHERE company_key = ?",
            (company_key_value,),
        ).fetchone()["n"]
        documents = conn.execute(
            "SELECT COUNT(*) AS n FROM documents WHERE company_key = ?",
            (company_key_value,),
        ).fetchone()["n"]
        employees = conn.execute(
            "SELECT COUNT(*) AS n FROM users WHERE company_key = ?",
            (company_key_value,),
        ).fetchone()["n"]
    return {
        "queries": queries,
        "documents": documents,
        "employees": employees,
    }


def activity_by_day(company_key_value: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS requests
            FROM query_logs
            WHERE company_key = ?
            GROUP BY day
            ORDER BY day
            """,
            (company_key_value,),
        ).fetchall()
    return [dict(row) for row in rows]


def activity_by_user(company_key_value: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT username, COUNT(*) AS requests
            FROM query_logs
            WHERE company_key = ?
            GROUP BY username
            ORDER BY requests DESC, username ASC
            """,
            (company_key_value,),
        ).fetchall()
    return [dict(row) for row in rows]


def recent_logs(company_key_value: str, limit: int = 30) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT created_at, username, char_count, token_count, question
            FROM query_logs
            WHERE company_key = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (company_key_value, limit),
        ).fetchall()
    return [dict(row) for row in rows]


init_db()

