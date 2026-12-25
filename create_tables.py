"""Creates missing tables, and adds columns that older tables don't have yet.

Safe to run again: it never deletes anything.
"""

from sqlalchemy import inspect, text
from sqlalchemy.schema import CreateColumn

import app.models  # noqa: F401  (loads our table definitions)
from app.db import Base, engine

Base.metadata.create_all(engine)

with engine.begin() as connection:
    for table in Base.metadata.sorted_tables:
        existing = {column["name"] for column in inspect(engine).get_columns(table.name)}
        for column in table.columns:
            if column.name not in existing:
                definition = CreateColumn(column).compile(dialect=engine.dialect)
                connection.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {definition}"))
                if column.unique:
                    connection.execute(
                        text(f"ALTER TABLE {table.name} ADD UNIQUE ({column.name})")
                    )
                print(f"Added {table.name}.{column.name}")

print("Tables:", sorted(inspect(engine).get_table_names()))
