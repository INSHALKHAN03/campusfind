
from dotenv import load_dotenv
load_dotenv()

from services import db_service

result = db_service.create_user(
    "CF-DB-TEST-001",
    "Database Test",
    "campusfind.dbtest@example.com",
    "Testing",
    "0000000000",
    "TestPassword123"
)

print("Create result:", result)

with db_service.get_connection() as conn:
    count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    print("Users count:", count)

    user = conn.execute(
        "SELECT id, email FROM users WHERE email = ?",
        ("campusfind.dbtest@example.com",)
    ).fetchone()

    print("Saved account:", user)
