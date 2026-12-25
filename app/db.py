import os
import ssl

import certifi
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()

# Use the pg8000 driver. It takes its SSL settings below, not from the URL.
url = make_url(os.environ["DATABASE_URL"]).set(
    drivername="postgresql+pg8000", query={}
)

# Encrypt the connection and check that we are really talking to Neon
ssl_context = ssl.create_default_context(cafile=certifi.where())

engine = create_engine(
    url,
    pool_pre_ping=True,
    connect_args={"ssl_context": ssl_context},
)
# Without expire_on_commit=False, every commit would cost an extra trip to the database
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    """Every table we create will be based on this class."""