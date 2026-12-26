import logging
import os
import ssl

import certifi
from dotenv import load_dotenv
from pg8000 import core
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()
logger = logging.getLogger(__name__)

# pg8000 takes its SSL settings below, so drop the ones in the URL
url = make_url(os.environ["DATABASE_URL"]).set(
    drivername="postgresql+pg8000", query={}
)

ssl_context = ssl.create_default_context(cafile=certifi.where())


def execute_in_one_trip(self, statement, vals=(), oids=(), stream=None):
    """Does what pg8000's own execute_unnamed does, but with one wait, not three.

    pg8000 waits for the database after each part of a query. The database also accepts
    all the parts together, which makes every query about three times as fast.
    """
    context = core.Context(statement, stream=stream)
    self.send_PARSE(core.NULL_BYTE, statement, oids)
    self.send_DESCRIBE_STATEMENT(core.NULL_BYTE)
    self.send_BIND(core.NULL_BYTE, core.make_params(self.py_types, vals))
    self.send_EXECUTE()
    core._write(self._sock, core.SYNC_MSG)
    core._flush(self._sock)
    self.handle_messages(context)
    return context


# This replaces a part inside pg8000, so its version is fixed in requirements.txt
core.CoreConnection.execute_unnamed = execute_in_one_trip

engine = create_engine(
    url,
    pool_pre_ping=True,
    connect_args={"ssl_context": ssl_context},
)
# Without expire_on_commit=False, every commit would cost an extra trip to the database
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def explain(error: DBAPIError) -> tuple[str, int]:
    """A message and status for a database problem, without any inside details."""
    logger.error("Database problem", exc_info=error)
    if isinstance(error, (InterfaceError, OperationalError)):
        return "Twiggy can't reach its database right now. Please try again", 503
    return "Twiggy can't read that text or number. Please check it and try again", 400


class Base(DeclarativeBase):
    pass