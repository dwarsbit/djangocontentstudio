"""
Extra tables in backups: tables no Django model owns, such as those of
another app sharing the database (Umami's analytics), named in
BACKUP_TABLES.

Only their rows are backed up: the app that made the tables keeps their
structure. They are saved beside the fixture (`<name>.tables.gz`), so
the fixture stays a plain loaddata file. The file holds, per table, a
JSON header line, the rows and an end line (`\\.`). On PostgreSQL the
rows are COPY's text format, read and written with COPY on Django's own
connection; on other databases each row is a JSON array.

A restore empties the tables and loads them again, in the transaction
that replaces the Django data.
"""

import base64
import fnmatch
import gzip
import json
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from typing import IO, Iterable, Iterator, Optional

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connections

from ...settings import cs_settings

EXTENSION = ".tables.gz"
END = b"\\.\n"

COPY = "copy"
JSON = "json"

# Rows per INSERT when loading JSON rows, and bytes per COPY write.
BATCH_ROWS = 500
BATCH_BYTES = 1024 * 1024

# Schemas of the database itself, never matched.
SYSTEM_SCHEMAS = ("pg_catalog", "information_schema")


class TablesError(Exception):
    pass


def quote_name(connection, name) -> str:
    """
    A table, schema or column name quoted for SQL, with the quote
    character doubled inside it. Django's quote_name leaves a name that
    already starts and ends with a quote as it is and escapes nothing,
    which is not enough for names read from a file.
    """
    char = "`" if connection.vendor == "mysql" else '"'
    return char + str(name).replace(char, char * 2) + char


@dataclass(frozen=True)
class Table:
    name: str
    # The schema on PostgreSQL; None on databases without schemas.
    schema: Optional[str] = None

    @property
    def label(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name

    def quoted(self, connection) -> str:
        if self.schema:
            return (
                f"{quote_name(connection, self.schema)}."
                f"{quote_name(connection, self.name)}"
            )
        return quote_name(connection, self.name)


def get_patterns(alias: str) -> list[str]:
    """
    The BACKUP_TABLES patterns for a database: a list applies to every
    database backed up, a dict maps database aliases to lists.
    """
    setting = cs_settings.BACKUP_TABLES

    if not setting:
        return []

    if isinstance(setting, dict):
        return [str(pattern) for pattern in setting.get(alias) or []]

    return [str(pattern) for pattern in setting]


def setting_errors() -> list[str]:
    """What is wrong with BACKUP_TABLES' shape, for the system check."""
    setting = cs_settings.BACKUP_TABLES

    if setting is None:
        return []

    def bad_list(value) -> bool:
        return not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) and item.strip() for item in value
        )

    if isinstance(setting, dict):
        errors = []
        for alias, patterns in setting.items():
            if alias not in connections.databases:
                errors.append(f"BACKUP_TABLES names {alias!r}, not in DATABASES.")
            elif bad_list(patterns):
                errors.append(
                    f"BACKUP_TABLES[{alias!r}] must be a list of table names "
                    "or patterns."
                )
        return errors

    if bad_list(setting):
        return [
            "BACKUP_TABLES must be a list of table names or patterns, or a "
            "dict of them per database alias."
        ]

    return []


def is_postgres(connection) -> bool:
    return connection.vendor == "postgresql"


def current_schema(connection) -> Optional[str]:
    if not is_postgres(connection):
        return None

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_schema()")
        return cursor.fetchone()[0]


def list_tables(connection) -> list[Table]:
    """Every table in the database (not views)."""
    with connection.cursor() as cursor:
        if is_postgres(connection):
            cursor.execute(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_type = 'BASE TABLE' "
                "AND table_schema <> ALL(%s) "
                "AND table_schema NOT LIKE 'pg\\_%%' "
                "ORDER BY table_schema, table_name",
                [list(SYSTEM_SCHEMAS)],
            )
            return [Table(name, schema) for schema, name in cursor.fetchall()]

        return [
            Table(info.name)
            for info in connection.introspection.get_table_list(cursor)
            if info.type == "t"
        ]


def match_tables(alias: str) -> tuple[list[Table], list[str]]:
    """
    The tables BACKUP_TABLES names for a database, parents before the
    tables pointing at them, and the patterns that matched nothing.

    A pattern is a table name or a shell-style pattern ("website*"),
    looked up in the current schema, or "schema.table" ("umami.*").
    Tables Django's models own are never matched: the fixture holds them.
    """
    patterns = get_patterns(alias)

    if not patterns:
        return [], []

    connection = connections[alias]
    current = current_schema(connection)
    tables = list_tables(connection)
    django_tables = set(connection.introspection.django_table_names())

    def owned(table: Table) -> bool:
        return table.schema in (None, current) and table.name in django_tables

    matched: list[Table] = []
    unmatched: list[str] = []

    for pattern in patterns:
        schema_pattern, dot, name_pattern = pattern.rpartition(".")
        found = False

        for table in tables:
            if dot and table.schema is not None:
                hit = fnmatch.fnmatchcase(
                    table.schema, schema_pattern
                ) and fnmatch.fnmatchcase(table.name, name_pattern)
            elif dot:
                # No schemas here: "main.table" never matches.
                hit = False
            else:
                hit = table.schema in (None, current) and fnmatch.fnmatchcase(
                    table.name, pattern
                )

            if hit and not owned(table):
                found = True
                if table not in matched:
                    matched.append(table)

        if not found:
            unmatched.append(pattern)

    return order_tables(connection, matched), unmatched


def foreign_keys(connection, tables: list[Table]) -> dict[Table, set[Table]]:
    """The tables each table points at with a foreign key, among tables."""
    known = set(tables)
    depends: dict[Table, set[Table]] = {table: set() for table in tables}

    with connection.cursor() as cursor:
        if is_postgres(connection):
            cursor.execute(
                "SELECT cn.nspname, c.relname, fn.nspname, f.relname "
                "FROM pg_constraint k "
                "JOIN pg_class c ON c.oid = k.conrelid "
                "JOIN pg_namespace cn ON cn.oid = c.relnamespace "
                "JOIN pg_class f ON f.oid = k.confrelid "
                "JOIN pg_namespace fn ON fn.oid = f.relnamespace "
                "WHERE k.contype = 'f'"
            )
            for schema, name, ref_schema, ref_name in cursor.fetchall():
                table, target = Table(name, schema), Table(ref_name, ref_schema)
                if table in known and target in known and table != target:
                    depends[table].add(target)
            return depends

        for table in tables:
            try:
                relations = connection.introspection.get_relations(cursor, table.name)
            except Exception:
                continue

            # (referenced column, referenced table, ...) per column.
            for relation in relations.values():
                target = Table(relation[1])
                if target in known and target != table:
                    depends[table].add(target)

    return depends


def order_tables(connection, tables: list[Table]) -> list[Table]:
    """Tables with the ones they point at first (as matched on a cycle)."""
    if len(tables) < 2:
        return tables

    depends = foreign_keys(connection, tables)
    sorter = TopologicalSorter()

    for table in tables:
        sorter.add(table, *sorted(depends[table], key=tables.index))

    try:
        return list(sorter.static_order())
    except CycleError:
        return tables


def get_columns(connection, table: Table) -> Optional[list[str]]:
    """
    The columns a backup writes and a restore loads (generated columns
    left out), or None when the table is not there.
    """
    with connection.cursor() as cursor:
        if is_postgres(connection):
            cursor.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = %s "
                "AND is_generated = 'NEVER' ORDER BY ordinal_position",
                [table.schema, table.name],
            )
            columns = [row[0] for row in cursor.fetchall()]
            return columns or None

        names = set(connection.introspection.table_names(cursor))
        if table.name not in names:
            return None

        return [
            column.name
            for column in connection.introspection.get_table_description(
                cursor, table.name
            )
        ]


# Backing up


def encode(value):
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def decode(value):
    if isinstance(value, dict) and set(value) == {"$bytes"}:
        return base64.b64decode(value["$bytes"])
    return value


def raw_cursor(cursor):
    """The driver's cursor under Django's wrapper."""
    return cursor.cursor


class CountingWriter:
    """Writes COPY output to the file and counts its rows (lines)."""

    def __init__(self, file: IO[bytes]):
        self.file = file
        self.rows = 0

    def write(self, data) -> int:
        data = bytes(data)
        self.rows += data.count(b"\n")
        self.file.write(data)
        return len(data)


def copy_out(cursor, sql: str, file: IO[bytes]) -> int:
    writer = CountingWriter(file)
    raw = raw_cursor(cursor)

    if hasattr(raw, "copy_expert"):
        # psycopg 2
        raw.copy_expert(sql, writer)
    else:
        with raw.copy(sql) as copy:
            for data in copy:
                writer.write(data)

    return writer.rows


def dump_table(connection, table: Table, columns: list[str], file) -> dict:
    def quote(name):
        return quote_name(connection, name)

    names = ", ".join(quote(column) for column in columns)
    fmt = COPY if is_postgres(connection) else JSON
    header = {"table": table.label, "schema": table.schema, "name": table.name}
    header.update({"columns": columns, "format": fmt})
    file.write(json.dumps(header).encode("utf-8") + b"\n")

    with connection.cursor() as cursor:
        if fmt == COPY:
            rows = copy_out(
                cursor, f"COPY {table.quoted(connection)} ({names}) TO STDOUT", file
            )
        else:
            rows = 0
            cursor.execute(f"SELECT {names} FROM {table.quoted(connection)}")
            while True:
                batch = cursor.fetchmany(BATCH_ROWS)
                if not batch:
                    break
                for row in batch:
                    line = json.dumps(
                        [encode(value) for value in row], cls=DjangoJSONEncoder
                    )
                    file.write(line.encode("utf-8") + b"\n")
                rows += len(batch)

    file.write(END)
    return {**header, "rows": rows}


def dump(alias: str, tables: list[Table], path: str) -> list[dict]:
    """
    Write the tables' rows to path (gzipped). Returns, per table, what
    the manifest records: its name, columns, format and rows.
    """
    connection = connections[alias]
    entries = []

    with gzip.open(path, "wb") as file:
        for table in tables:
            columns = get_columns(connection, table)
            if columns is None:
                raise TablesError(f"The table {table.label} is not there.")
            entries.append(dump_table(connection, table, columns, file))

    return entries


# Restoring


def check(alias: str, entries: Iterable[dict]) -> list[dict]:
    """
    Whether each backed-up table can be loaded into the database now:
    status "ok", "missing" (no such table), "columns" (columns the
    backup has that the table no longer has) or "engine" (PostgreSQL's
    COPY rows into another database).
    """
    connection = connections[alias]
    result = []

    for entry in entries:
        table = Table(entry["name"], entry.get("schema"))
        item = {"table": entry["table"], "rows": entry.get("rows") or 0}

        if entry.get("format") == COPY and not is_postgres(connection):
            item["status"] = "engine"
        elif not is_postgres(connection) and table.schema:
            item["status"] = "missing"
        else:
            columns = get_columns(connection, table)

            if columns is None:
                item["status"] = "missing"
            else:
                lacking = [c for c in entry.get("columns") or [] if c not in columns]
                item["status"] = "columns" if lacking else "ok"
                if lacking:
                    item["columns"] = lacking

        result.append(item)

    return result


def read_sections(file) -> Iterator[tuple[dict, Iterator[bytes]]]:
    """
    The file's tables: each header with an iterator over its row lines.
    A section's lines must be read (or skipped) before the next one.
    """
    while True:
        line = file.readline()

        if not line:
            return

        if not line.strip():
            continue

        header = json.loads(line.decode("utf-8"))

        def lines():
            while True:
                row = file.readline()
                if not row:
                    raise TablesError(
                        f"The extra tables file ends inside {header['table']}."
                    )
                if row == END:
                    return
                yield row

        section = lines()
        yield header, section

        # Whatever the caller did not read is skipped.
        for _row in section:
            pass


class LinesReader:
    """A file-like read() over row lines, for psycopg 2's copy_expert."""

    def __init__(self, lines: Iterator[bytes]):
        self.lines = lines
        self.buffer = b""

    def read(self, size: int = -1) -> bytes:
        while size < 0 or len(self.buffer) < size:
            try:
                self.buffer += next(self.lines)
            except StopIteration:
                break

        if size < 0:
            data, self.buffer = self.buffer, b""
        else:
            data, self.buffer = self.buffer[:size], self.buffer[size:]

        return data

    def readline(self, size: int = -1) -> bytes:
        if self.buffer:
            data, self.buffer = self.buffer, b""
            return data
        return next(self.lines, b"")


def copy_in(cursor, sql: str, lines: Iterator[bytes]) -> int:
    raw = raw_cursor(cursor)
    rows = 0

    def counted():
        nonlocal rows
        for line in lines:
            rows += 1
            yield line

    if hasattr(raw, "copy_expert"):
        raw.copy_expert(sql, LinesReader(counted()))
        return rows

    with raw.copy(sql) as copy:
        buffer = []
        size = 0

        for line in counted():
            buffer.append(line)
            size += len(line)
            if size >= BATCH_BYTES:
                copy.write(b"".join(buffer))
                buffer, size = [], 0

        if buffer:
            copy.write(b"".join(buffer))

    return rows


def insert_rows(cursor, connection, table: Table, columns, lines) -> int:
    def quote(name):
        return quote_name(connection, name)

    sql = (
        f"INSERT INTO {table.quoted(connection)} "
        f"({', '.join(quote(c) for c in columns)}) "
        f"VALUES ({', '.join(['%s'] * len(columns))})"
    )
    rows = 0
    batch = []

    for line in lines:
        batch.append([decode(value) for value in json.loads(line.decode("utf-8"))])
        if len(batch) >= BATCH_ROWS:
            cursor.executemany(sql, batch)
            rows += len(batch)
            batch = []

    if batch:
        cursor.executemany(sql, batch)
        rows += len(batch)

    return rows


def reset_sequences(cursor, connection, table: Table) -> None:
    """
    Move the table's sequences to the rows loaded: PostgreSQL's serial
    and identity columns, SQLite's AUTOINCREMENT.
    """

    def quote(name):
        return quote_name(connection, name)

    if connection.vendor == "sqlite":
        cursor.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_sequence'")
        if cursor.fetchone():
            cursor.execute(
                "UPDATE sqlite_sequence SET seq = "
                f"COALESCE((SELECT MAX(rowid) FROM {table.quoted(connection)}), 0) "
                "WHERE name = %s",
                [table.name],
            )
        return

    if not is_postgres(connection):
        return

    cursor.execute(
        "SELECT a.attname, pg_get_serial_sequence(%s, a.attname) "
        "FROM pg_attribute a WHERE a.attrelid = %s::regclass "
        "AND a.attnum > 0 AND NOT a.attisdropped",
        [table.quoted(connection), table.quoted(connection)],
    )

    for column, sequence in cursor.fetchall():
        if not sequence:
            continue

        highest = f"SELECT MAX({quote(column)}) FROM {table.quoted(connection)}"
        cursor.execute(
            f"SELECT setval(%s, COALESCE(({highest}), 1), ({highest}) IS NOT NULL)",
            [sequence],
        )


def load(alias: str, path: str, entries: list[dict]) -> int:
    """
    Empty the tables of entries (the manifest's, in the file's order) and
    load their rows from the file at path; other tables in the file are
    left as they are. Runs in the caller's transaction. Returns the rows
    loaded.
    """
    if not entries:
        return 0

    connection = connections[alias]
    tables = [Table(entry["name"], entry.get("schema")) for entry in entries]
    # The checked entries decide what is loaded, never the file's headers:
    # a header must match its entry, and every column must be one the
    # table has now.
    by_label = {table.label: (table, entry) for table, entry in zip(tables, entries)}
    total = 0

    with gzip.open(path, "rb") as file, connection.cursor() as cursor:
        empty(cursor, connection, tables)

        for header, lines in read_sections(file):
            if header.get("table") not in by_label:
                continue

            table, entry = by_label[header["table"]]
            columns = list(entry.get("columns") or [])
            check_header(connection, table, entry, header, columns)

            if entry.get("format") == COPY:
                names = ", ".join(quote_name(connection, c) for c in columns)
                total += copy_in(
                    cursor,
                    f"COPY {table.quoted(connection)} ({names}) FROM STDIN",
                    lines,
                )
            else:
                total += insert_rows(cursor, connection, table, columns, lines)

        for table in tables:
            reset_sequences(cursor, connection, table)

    return total


def check_header(connection, table: Table, entry: dict, header: dict, columns):
    """Refuse a section whose header does not match its manifest entry, or
    that names columns the table does not have."""
    if (
        header.get("name") != table.name
        or (header.get("schema") or None) != table.schema
        or list(header.get("columns") or []) != columns
        or header.get("format") != entry.get("format")
    ):
        raise TablesError(
            f"The extra tables file does not match the manifest for {table.label}."
        )

    known = get_columns(connection, table)

    if known is None or not columns or any(c not in known for c in columns):
        raise TablesError(
            f"The backup of {table.label} has columns the table does not have."
        )


def empty(cursor, connection, tables: list[Table]) -> None:
    """Empty the tables about to be loaded: all at once on PostgreSQL."""
    if is_postgres(connection):
        cursor.execute(
            "TRUNCATE " + ", ".join(table.quoted(connection) for table in tables)
        )
        return

    # Tables pointing at others first.
    for table in reversed(tables):
        cursor.execute(f"DELETE FROM {table.quoted(connection)}")
