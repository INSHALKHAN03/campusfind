import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psycopg
from psycopg.rows import dict_row

BASE_DIR = Path(__file__).resolve().parent.parent



class _HybridRow(dict):
    """Dictionary-style row with SQLite-style numeric indexing."""

    def __getitem__(self, key):
        if isinstance(key, int):
            try:
                key = list(self.keys())[key]
            except IndexError:
                raise IndexError(key) from None
        return super().__getitem__(key)


class _CursorAdapter:
    def __init__(self, cursor, lastrowid=None):
        self._cursor = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount

    @staticmethod
    def _adapt(row):
        return _HybridRow(row) if row is not None else None

    def fetchone(self):
        return self._adapt(self._cursor.fetchone())

    def fetchall(self):
        return [self._adapt(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        for row in self._cursor:
            yield self._adapt(row)


class _ConnectionAdapter:
    """Compatibility layer for existing SQLite-style queries using psycopg 3."""

    def __init__(self, connection):
        self._connection = connection

    @staticmethod
    def _convert_placeholders(sql):
        return sql.replace("?", "%s")

    def execute(self, sql, params=None):
        statement = self._convert_placeholders(sql)
        normalized = statement.lstrip().upper()

        wants_id = (
            normalized.startswith("INSERT INTO USERS ")
            or normalized.startswith("INSERT INTO ITEMS ")
            or normalized.startswith("INSERT INTO CLAIMS ")
        )

        if wants_id and " RETURNING " not in normalized:
            statement = statement.rstrip().rstrip(";") + " RETURNING id"

        cursor = self._connection.execute(statement, params or ())
        lastrowid = None

        if wants_id:
            returned = cursor.fetchone()
            if returned is not None:
                lastrowid = returned["id"]

        return _CursorAdapter(cursor, lastrowid=lastrowid)

    def executemany(self, sql, params_seq):
        cursor = self._connection.cursor()
        cursor.executemany(
            self._convert_placeholders(sql),
            params_seq
        )
        return _CursorAdapter(cursor)

    def executescript(self, script):
        for statement in script.split(";"):
            if statement.strip():
                self._connection.execute(statement)
        return self

    def commit(self):
        self._connection.commit()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return self._connection.__exit__(
            exc_type, exc, traceback
        )

ITEM_CATEGORIES = [
    "Electronics",
    "ID Cards & Keys",
    "Books & Stationery",
    "Bags & Wallets",
    "Clothing & Accessories",
    "Lab & Sports Gear",
    "Other",
]

CAMPUS_LOCATIONS = [
    "Main Library",
    "Engineering Building",
    "Student Union Cafeteria",
    "Science Lab Block",
    "Lecture Hall Complex",
    "Sports Complex",
    "Administration Building",
    "Campus Shuttle Stop",
    "North Dormitory Quad",
    "Other Campus Area",
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def get_db_path() -> str:
    """Retained for compatibility; PostgreSQL is configured through DATABASE_URL."""
    return os.environ.get("DATABASE_URL", "")


def get_connection() -> _ConnectionAdapter:
    database_url = get_db_path().strip()
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL is missing. Add your Neon PostgreSQL connection string "
            "to the local .env file or deployment environment variables."
        )
    connection = psycopg.connect(
        database_url,
        row_factory=dict_row,
        connect_timeout=15,
        sslmode="require",
    )
    return _ConnectionAdapter(connection)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, hash_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
            dklen=32,
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, TypeError):
        return False


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                student_id TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                department TEXT NOT NULL,
                phone TEXT DEFAULT '',
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS items (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                reporter_label TEXT NOT NULL DEFAULT 'Student Reporter',
                report_type TEXT NOT NULL CHECK (report_type IN ('lost', 'found')),
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                location TEXT NOT NULL,
                event_date TEXT NOT NULL,
                custody_info TEXT DEFAULT '',
                image_filename TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'claimed', 'resolved', 'closed')),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS claims (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                claimant_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                lost_item_id INTEGER REFERENCES items(id) ON DELETE SET NULL,
                proof_description TEXT NOT NULL,
                identifying_marks TEXT NOT NULL,
                contact_phone TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
                admin_notes TEXT DEFAULT '',
                reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                reviewed_at TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ai_matches (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                lost_item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                found_item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                match_score INTEGER NOT NULL CHECK (match_score >= 0 AND match_score <= 100),
                explanation TEXT NOT NULL,
                matched_factors TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                UNIQUE(lost_item_id, found_item_id)
            );
            """
        )

        # Seed realistic sample campus items on first startup if catalog is empty
        count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if count == 0:
            now = utc_now_iso()
            sample_items = [
                (
                    None,
                    "Campus Security Desk",
                    "found",
                    "Apple 67W USB-C MacBook Charger",
                    "Electronics",
                    "White Apple USB-C power adapter with a braided 2m USB-C cable and a small blue tape wrap near the plug.",
                    "Main Library",
                    "2026-12-02",
                    "Held at Main Library Front Circulation Desk (Ref #L-204)",
                    "",
                    "open",
                    now,
                ),
                (
                    None,
                    "Campus Security Desk",
                    "lost",
                    "Silver MacBook Pro Charger with Blue Tape",
                    "Electronics",
                    "Lost my white Apple 67W USB-C laptop power brick and MagSafe/USB-C cable on the 2nd floor study tables. Has blue electrical tape near the adapter end.",
                    "Main Library",
                    "2026-12-02",
                    "Please contact via CampusFind if turned in.",
                    "",
                    "open",
                    now,
                ),
                (
                    None,
                    "Campus Security Desk",
                    "found",
                    "Navy Herschel Canvas Backpack",
                    "Bags & Wallets",
                    "Dark navy blue Herschel backpack with tan faux-leather straps. Contains a spiral engineering notebook and silver scientific calculator.",
                    "Engineering Building",
                    "2026-12-01",
                    "Stored at Engineering Hall Room 102 Security Locker",
                    "",
                    "open",
                    now,
                ),
                (
                    None,
                    "Campus Security Desk",
                    "lost",
                    "Dark Blue Backpack with Casio Calculator",
                    "Bags & Wallets",
                    "Left my navy canvas backpack outside Lab 204 in the Engineering Building. Inside is a green spiral notebook and a Casio fx-991EX calculator.",
                    "Engineering Building",
                    "2026-12-01",
                    "Reward of gratitude! Need notebook for finals.",
                    "",
                    "open",
                    now,
                ),
                (
                    None,
                    "Campus Security Desk",
                    "found",
                    "University Student ID & Brass Keys on Navy Lanyard",
                    "ID Cards & Keys",
                    "Found a navy blue university lanyard holding a clear badge sleeve and two brass dorm keys near the main cafeteria seating.",
                    "Student Union Cafeteria",
                    "2026-12-03",
                    "Held at Student Union Information Booth",
                    "",
                    "open",
                    now,
                ),
                (
                    None,
                    "Campus Security Desk",
                    "lost",
                    "Organic Chemistry Textbook (4th Ed.)",
                    "Books & Stationery",
                    "Hardcover Organic Chemistry textbook with yellow sticky tabs on chapters 7-11 and handwritten notes on the inside front cover.",
                    "Science Lab Block",
                    "2026-12-03",
                    "Lost after Tuesday afternoon lab session.",
                    "",
                    "open",
                    now,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO items (
                    user_id, reporter_label, report_type, title, category,
                    description, location, event_date, custody_info,
                    image_filename, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_items,
            )
        conn.commit()


def has_admin_user() -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"
        ).fetchone()
        return row is not None


def create_user(
    student_id: str,
    full_name: str,
    email: str,
    department: str,
    phone: str,
    password: str,
    role: str = "student",
) -> Tuple[Optional[int], Optional[str]]:
    clean_email = email.strip().lower()
    clean_student_id = student_id.strip().upper()
    pw_hash = hash_password(password)
    try:
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO users (
                    student_id, full_name, email, department, phone, password_hash, role, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_student_id,
                    full_name.strip(),
                    clean_email,
                    department.strip(),
                    phone.strip(),
                    pw_hash,
                    role,
                    utc_now_iso(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid), None
    except psycopg.IntegrityError as exc:
        msg = str(exc).lower()
        if "email" in msg:
            return None, "An account with this university email already exists."
        if "student_id" in msg:
            return None, "This Student / Staff ID is already registered."
        return None, "Unable to create account due to duplicate credentials."


def authenticate_user(email: str, password: str) -> Optional[Dict[str, Any]]:
    clean_email = email.strip().lower()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (clean_email,),
        ).fetchone()
        if row and verify_password(password, row["password_hash"]):
            return dict(row)
        return None


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, student_id, full_name, email, department, phone, role, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def create_item(
    user_id: Optional[int],
    reporter_label: str,
    report_type: str,
    title: str,
    category: str,
    description: str,
    location: str,
    event_date: str,
    custody_info: str = "",
    image_filename: str = "",
) -> int:
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO items (
                user_id, reporter_label, report_type, title, category,
                description, location, event_date, custody_info,
                image_filename, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (
                user_id,
                reporter_label.strip(),
                report_type,
                title.strip(),
                category.strip(),
                description.strip(),
                location.strip(),
                event_date.strip(),
                custody_info.strip(),
                image_filename.strip(),
                utc_now_iso(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_item_by_id(item_id: int) -> Optional[Dict[str, Any]]:
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT i.*, u.full_name AS user_full_name, u.email AS user_email,
                   u.department AS user_department, u.student_id AS user_student_id
            FROM items i
            LEFT JOIN users u ON i.user_id = u.id
            WHERE i.id = ?
            """,
            (item_id,),
        ).fetchone()
        return dict(row) if row else None


def search_items(
    query: str = "",
    report_type: str = "all",
    category: str = "all",
    location: str = "all",
    status: str = "all",
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    sql = """
        SELECT i.*, u.full_name AS user_full_name, u.department AS user_department
        FROM items i
        LEFT JOIN users u ON i.user_id = u.id
        WHERE 1=1
    """
    params: List[Any] = []

    if query.strip():
        like = f"%{query.strip()}%"
        sql += " AND (i.title LIKE ? OR i.description LIKE ? OR i.location LIKE ? OR i.category LIKE ?)"
        params.extend([like, like, like, like])

    if report_type in ("lost", "found"):
        sql += " AND i.report_type = ?"
        params.append(report_type)

    if category and category != "all":
        sql += " AND i.category = ?"
        params.append(category)

    if location and location != "all":
        sql += " AND i.location = ?"
        params.append(location)

    if status and status != "all":
        sql += " AND i.status = ?"
        params.append(status)

    sql += " ORDER BY i.created_at DESC, i.id DESC"

    if limit is not None and limit > 0:
        sql += " LIMIT ?"
        params.append(limit)

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def get_user_items(user_id: int, report_type: str = "all") -> List[Dict[str, Any]]:
    sql = """
        SELECT i.*,
               (SELECT COUNT(*) FROM claims c WHERE c.item_id = i.id AND c.status = 'pending') AS pending_claims_count,
               (SELECT MAX(m.match_score) FROM ai_matches m WHERE m.lost_item_id = i.id OR m.found_item_id = i.id) AS top_match_score
        FROM items i
        WHERE i.user_id = ?
    """
    params: List[Any] = [user_id]
    if report_type in ("lost", "found"):
        sql += " AND i.report_type = ?"
        params.append(report_type)
    sql += " ORDER BY i.created_at DESC, i.id DESC"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def get_open_opposite_items(item_id: int) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    source = get_item_by_id(item_id)
    if not source:
        return None, []
    opposite_type = "found" if source["report_type"] == "lost" else "lost"
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM items
            WHERE report_type = ? AND status = 'open' AND id != ?
            ORDER BY created_at DESC, id DESC
            LIMIT 25
            """,
            (opposite_type, item_id),
        ).fetchall()
        return source, [dict(r) for r in rows]


def update_item_status(item_id: int, status: str) -> bool:
    if status not in ("open", "claimed", "resolved", "closed"):
        return False
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE items SET status = ? WHERE id = ?",
            (status, item_id),
        )
        conn.commit()
        return cur.rowcount > 0


def delete_item(item_id: int) -> Optional[str]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT image_filename FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if not row:
            return None
        image_filename = row["image_filename"] or ""
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.commit()
        return image_filename


def create_claim(
    item_id: int,
    claimant_id: int,
    lost_item_id: Optional[int],
    proof_description: str,
    identifying_marks: str,
    contact_phone: str,
) -> Tuple[Optional[int], Optional[str]]:
    with get_connection() as conn:
        item = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if not item:
            return None, "The selected item could not be found."
        if item["report_type"] != "found":
            return None, "Ownership claims can only be submitted on found items."
        if item["status"] in ("resolved", "closed"):
            return None, "This item has already been resolved or closed."
        if item["user_id"] == claimant_id:
            return None, "You cannot submit an ownership claim on an item you reported."

        existing = conn.execute(
            """
            SELECT id FROM claims
            WHERE item_id = ? AND claimant_id = ? AND status = 'pending'
            """,
            (item_id, claimant_id),
        ).fetchone()
        if existing:
            return None, "You already have a pending claim for this item."

        cur = conn.execute(
            """
            INSERT INTO claims (
                item_id, claimant_id, lost_item_id, proof_description,
                identifying_marks, contact_phone, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                item_id,
                claimant_id,
                lost_item_id if lost_item_id else None,
                proof_description.strip(),
                identifying_marks.strip(),
                contact_phone.strip(),
                utc_now_iso(),
            ),
        )
        conn.execute(
            "UPDATE items SET status = 'claimed' WHERE id = ? AND status = 'open'",
            (item_id,),
        )
        conn.commit()
        return int(cur.lastrowid), None


def get_claims_by_claimant(claimant_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.*,
                   i.title AS item_title, i.category AS item_category,
                   i.location AS item_location, i.event_date AS item_date,
                   i.custody_info AS item_custody, i.status AS item_status,
                   i.image_filename AS item_image,
                   li.title AS lost_item_title,
                   adm.full_name AS reviewer_name
            FROM claims c
            JOIN items i ON c.item_id = i.id
            LEFT JOIN items li ON c.lost_item_id = li.id
            LEFT JOIN users adm ON c.reviewed_by = adm.id
            WHERE c.claimant_id = ?
            ORDER BY c.created_at DESC, c.id DESC
            """,
            (claimant_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_claims_for_reporter(user_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.*,
                   i.title AS item_title, i.location AS item_location,
                   u.full_name AS claimant_name, u.department AS claimant_department
            FROM claims c
            JOIN items i ON c.item_id = i.id
            JOIN users u ON c.claimant_id = u.id
            WHERE i.user_id = ?
            ORDER BY c.created_at DESC, c.id DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_claims(status: str = "all") -> List[Dict[str, Any]]:
    sql = """
        SELECT c.*,
               i.title AS item_title, i.category AS item_category,
               i.location AS item_location, i.event_date AS item_date,
               i.description AS item_description, i.custody_info AS item_custody,
               i.image_filename AS item_image, i.status AS item_status,
               u.full_name AS claimant_name, u.email AS claimant_email,
               u.student_id AS claimant_student_id, u.department AS claimant_department,
               li.title AS lost_item_title, li.description AS lost_item_description,
               (SELECT m.match_score FROM ai_matches m
                WHERE m.found_item_id = c.item_id AND m.lost_item_id = c.lost_item_id
                LIMIT 1) AS linked_match_score
        FROM claims c
        JOIN items i ON c.item_id = i.id
        JOIN users u ON c.claimant_id = u.id
        LEFT JOIN items li ON c.lost_item_id = li.id
        WHERE 1=1
    """
    params: List[Any] = []
    if status in ("pending", "approved", "rejected"):
        sql += " AND c.status = ?"
        params.append(status)
    sql += " ORDER BY CASE c.status WHEN 'pending' THEN 0 ELSE 1 END, c.created_at DESC, c.id DESC"

    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def review_claim(
    claim_id: int,
    decision: str,
    admin_notes: str,
    admin_id: int,
) -> Tuple[bool, str]:
    if decision not in ("approved", "rejected"):
        return False, "Invalid claim review decision."

    now = utc_now_iso()
    with get_connection() as conn:
        claim = conn.execute(
            "SELECT * FROM claims WHERE id = ?",
            (claim_id,),
        ).fetchone()
        if not claim:
            return False, "Claim record not found."
        if claim["status"] != "pending":
            return False, f"Claim has already been {claim['status']}."

        conn.execute(
            """
            UPDATE claims
            SET status = ?, admin_notes = ?, reviewed_by = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (decision, admin_notes.strip(), admin_id, now, claim_id),
        )

        if decision == "approved":
            conn.execute(
                "UPDATE items SET status = 'resolved' WHERE id = ?",
                (claim["item_id"],),
            )
            if claim["lost_item_id"]:
                conn.execute(
                    "UPDATE items SET status = 'resolved' WHERE id = ?",
                    (claim["lost_item_id"],),
                )
            conn.execute(
                """
                UPDATE claims
                SET status = 'rejected',
                    admin_notes = 'Another verified ownership claim was approved for this item.',
                    reviewed_by = ?,
                    reviewed_at = ?
                WHERE item_id = ? AND id != ? AND status = 'pending'
                """,
                (admin_id, now, claim["item_id"], claim_id),
            )
        else:
            remaining_pending = conn.execute(
                "SELECT COUNT(*) FROM claims WHERE item_id = ? AND status = 'pending'",
                (claim["item_id"],),
            ).fetchone()[0]
            if remaining_pending == 0:
                conn.execute(
                    "UPDATE items SET status = 'open' WHERE id = ? AND status = 'claimed'",
                    (claim["item_id"],),
                )

        conn.commit()
        return True, f"Claim #{claim_id} has been {decision}."


def save_ai_matches(source_item: Dict[str, Any], matches: List[Dict[str, Any]]) -> None:
    now = utc_now_iso()
    with get_connection() as conn:
        for match in matches:
            candidate_id = int(match["candidate_id"])
            if source_item["report_type"] == "lost":
                lost_id, found_id = source_item["id"], candidate_id
            else:
                lost_id, found_id = candidate_id, source_item["id"]

            factors_json = json.dumps(match.get("matched_factors", []))
            conn.execute(
                """
                INSERT INTO ai_matches (
                    lost_item_id, found_item_id, match_score, explanation, matched_factors, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(lost_item_id, found_item_id) DO UPDATE SET
                    match_score = excluded.match_score,
                    explanation = excluded.explanation,
                    matched_factors = excluded.matched_factors,
                    created_at = excluded.created_at
                """,
                (
                    lost_id,
                    found_id,
                    int(match["match_score"]),
                    match["explanation"],
                    factors_json,
                    now,
                ),
            )
        conn.commit()


def _parse_match_row(row: Dict[str, Any]) -> Dict[str, Any]:
    item = dict(row)
    try:
        item["matched_factors"] = json.loads(item.get("matched_factors") or "[]")
    except (json.JSONDecodeError, TypeError):
        item["matched_factors"] = []
    return item


def get_ai_matches_for_item(item_id: int) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT m.*,
                   li.title AS lost_title, li.location AS lost_location, li.category AS lost_category,
                   li.event_date AS lost_date, li.status AS lost_status,
                   fi.title AS found_title, fi.location AS found_location, fi.category AS found_category,
                   fi.event_date AS found_date, fi.status AS found_status,
                   fi.custody_info AS found_custody, fi.image_filename AS found_image
            FROM ai_matches m
            JOIN items li ON m.lost_item_id = li.id
            JOIN items fi ON m.found_item_id = fi.id
            WHERE m.lost_item_id = ? OR m.found_item_id = ?
            ORDER BY m.match_score DESC, m.created_at DESC
            """,
            (item_id, item_id),
        ).fetchall()
        return [_parse_match_row(r) for r in rows]


def get_ai_matches_for_user(user_id: int, limit: int = 8) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT m.*,
                   li.title AS lost_title, li.location AS lost_location, li.user_id AS lost_user_id,
                   fi.title AS found_title, fi.location AS found_location, fi.user_id AS found_user_id,
                   fi.status AS found_status, fi.custody_info AS found_custody
            FROM ai_matches m
            JOIN items li ON m.lost_item_id = li.id
            JOIN items fi ON m.found_item_id = fi.id
            WHERE (li.user_id = ? OR fi.user_id = ?) AND m.match_score >= 40
            ORDER BY m.match_score DESC, m.created_at DESC
            LIMIT ?
            """,
            (user_id, user_id, limit),
        ).fetchall()
        return [_parse_match_row(r) for r in rows]


def get_all_ai_matches(limit: int = 25) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT m.*,
                   li.title AS lost_title, li.location AS lost_location, li.status AS lost_status,
                   fi.title AS found_title, fi.location AS found_location, fi.status AS found_status
            FROM ai_matches m
            JOIN items li ON m.lost_item_id = li.id
            JOIN items fi ON m.found_item_id = fi.id
            ORDER BY m.match_score DESC, m.created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_parse_match_row(r) for r in rows]


def get_campus_stats() -> Dict[str, Any]:
    with get_connection() as conn:
        total_items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        open_lost = conn.execute(
            "SELECT COUNT(*) FROM items WHERE report_type = 'lost' AND status = 'open'"
        ).fetchone()[0]
        open_found = conn.execute(
            "SELECT COUNT(*) FROM items WHERE report_type = 'found' AND status IN ('open', 'claimed')"
        ).fetchone()[0]
        resolved_items = conn.execute(
            "SELECT COUNT(*) FROM items WHERE status = 'resolved'"
        ).fetchone()[0]
        pending_claims = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE status = 'pending'"
        ).fetchone()[0]
        approved_claims = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE status = 'approved'"
        ).fetchone()[0]
        total_students = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'student'"
        ).fetchone()[0]
        ai_match_count = conn.execute(
            "SELECT COUNT(*) FROM ai_matches WHERE match_score >= 50"
        ).fetchone()[0]

        return {
            "total_items": total_items,
            "open_lost": open_lost,
            "open_found": open_found,
            "resolved_items": resolved_items,
            "pending_claims": pending_claims,
            "approved_claims": approved_claims,
            "total_students": total_students,
            "ai_match_count": ai_match_count,
        }


def get_student_stats(user_id: int) -> Dict[str, int]:
    with get_connection() as conn:
        lost_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE user_id = ? AND report_type = 'lost'",
            (user_id,),
        ).fetchone()[0]
        found_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE user_id = ? AND report_type = 'found'",
            (user_id,),
        ).fetchone()[0]
        resolved_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE user_id = ? AND status = 'resolved'",
            (user_id,),
        ).fetchone()[0]
        active_claims = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE claimant_id = ? AND status = 'pending'",
            (user_id,),
        ).fetchone()[0]
        approved_claims = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE claimant_id = ? AND status = 'approved'",
            (user_id,),
        ).fetchone()[0]
        ai_suggestions = conn.execute(
            """
            SELECT COUNT(*) FROM ai_matches m
            JOIN items li ON m.lost_item_id = li.id
            JOIN items fi ON m.found_item_id = fi.id
            WHERE (li.user_id = ? OR fi.user_id = ?) AND m.match_score >= 50
            """,
            (user_id, user_id),
        ).fetchone()[0]

        return {
            "lost_count": lost_count,
            "found_count": found_count,
            "resolved_count": resolved_count,
            "active_claims": active_claims,
            "approved_claims": approved_claims,
            "ai_suggestions": ai_suggestions,
        }
