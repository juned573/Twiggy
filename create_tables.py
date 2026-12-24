from sqlalchemy import inspect

import app.models  # noqa: F401  (loads our table definitions)
from app.db import Base, engine

Base.metadata.create_all(engine)
print("Tables:", sorted(inspect(engine).get_table_names()))