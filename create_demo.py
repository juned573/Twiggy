"""Creates the two test logins from the README. Safe to run again.

These accounts hold no real data, so their passwords may be public.
"""

from sqlalchemy import select

from app.auth import add_user
from app.db import SessionLocal
from app.models import User
from app.security import hash_password

PASSWORD = "twiggy-demo-2026"
ACCOUNTS = [
    {"username": "demo_veg", "diet": "veg", "allergens": ["peanut"], "city": "Pune"},
    {"username": "demo_nonveg", "diet": "nonveg", "allergens": [], "city": "Bengaluru"},
]

with SessionLocal() as session:
    for account in ACCOUNTS:
        name = account["username"]
        if session.scalar(select(User).where(User.username == name)):
            print(name, "already exists")
            continue
        add_user(
            session,
            User(
                **account,
                name="Demo",
                email=f"{name}@example.invalid",
                password_hash=hash_password(PASSWORD),
                address=f"12 Demo Road, {account['city']}",
                budget=500,
                choices_made=True,
            ),
        )
        print(name, "created")
    session.commit()
