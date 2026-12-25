import asyncio
import os

from app import genie
from app.db import SessionLocal
from app.security import get_user_by_token


async def main():
    with SessionLocal() as session:
        user_id = get_user_by_token(session, os.environ["T"]).id
    while message := input("\nYou: "):
        async for event in genie.reply(user_id, message):
            print(event)


asyncio.run(main())

