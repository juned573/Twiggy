from sqlalchemy import text

from app.db import engine

with engine.connect() as connection:
    print("Connected!", connection.execute(text("select version()")).scalar())