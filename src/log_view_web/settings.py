from contextlib import closing
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
from typing import Literal

from .log_parser import DEFAULT_FORMAT, PARSER_FORMATS, ParserFormat, parser_definition
from .log_reader import validate_line_buffer_size


SourceKind = Literal["server", "upload"]


@dataclass(frozen=True, slots=True)
class FileIdentity:
    kind: SourceKind
    key: str

    @classmethod
    def server(cls, path: Path) -> "FileIdentity":
        return cls("server", os.path.normcase(str(path.resolve())))

    @classmethod
    def remote(cls, location_id: str, filename: str) -> "FileIdentity":
        clean_file = filename.replace("\\", "/").strip("/")
        return cls("server", f"remote://{location_id}/{clean_file}")

    @classmethod
    def upload(cls, filename: str) -> "FileIdentity":
        return cls("upload", filename.replace("\\", "/").rsplit("/", 1)[-1])


class SettingsError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class FileSettings:
    parser_format: str
    line_buffer_size: int


@dataclass(frozen=True, slots=True)
class SettingsStore:
    path: Path

    def initialize(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as connection, connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS file_settings (
                        source_kind TEXT NOT NULL CHECK (source_kind IN ('server', 'upload')),
                        source_key TEXT NOT NULL,
                        parser_format TEXT NOT NULL,
                        line_buffer_size INTEGER,
                        PRIMARY KEY (source_kind, source_key)
                    )
                """)
                columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(file_settings)")
                }
                if "line_buffer_size" not in columns:
                    connection.execute(
                        "ALTER TABLE file_settings ADD COLUMN line_buffer_size INTEGER"
                    )
                connection.execute(
                    "SELECT source_kind, source_key, parser_format, line_buffer_size "
                    "FROM file_settings LIMIT 0"
                )
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS saved_filters (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                        scope TEXT NOT NULL CHECK (scope IN ('file', 'family', 'all')),
                        source_kind TEXT,
                        source_key TEXT,
                        expression TEXT NOT NULL
                    )
                """)
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS parser_formats (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                        pattern TEXT NOT NULL,
                        timestamp_format TEXT NOT NULL
                    )
                """)
                connection.executemany("""
                    UPDATE parser_formats
                    SET timestamp_format = ?
                    WHERE id = ? AND name = ? AND pattern = ? AND timestamp_format = ''
                """, [
                    (item.timestamp_format, item.id, item.name, item.pattern.pattern)
                    for item in PARSER_FORMATS
                ])
                connection.executemany("""
                    INSERT INTO parser_formats (id, name, pattern, timestamp_format)
                    VALUES (?, ?, ?, ?) ON CONFLICT (id) DO NOTHING
                """, [
                    (item.id, item.name, item.pattern.pattern, item.timestamp_format)
                    for item in PARSER_FORMATS
                ])
        except (OSError, sqlite3.Error) as error:
            raise SettingsError(f"Cannot initialize settings database at {self.path}.") from error

    def get_format(self, identity: FileIdentity) -> str:
        return self.get_file_settings(identity, 1).parser_format

    def get_file_settings(
        self, identity: FileIdentity, default_line_buffer_size: int,
    ) -> FileSettings:
        validate_line_buffer_size(default_line_buffer_size)
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                row = connection.execute(
                    "SELECT parser_format, line_buffer_size FROM file_settings "
                    "WHERE source_kind = ? AND source_key = ?",
                    (identity.kind, identity.key),
                ).fetchone()
            format_id = DEFAULT_FORMAT if row is None else row[0]
            line_buffer_size = (
                default_line_buffer_size if row is None or row[1] is None else row[1]
            )
            self.get_parser(format_id)
            validate_line_buffer_size(line_buffer_size)
            return FileSettings(format_id, line_buffer_size)
        except (sqlite3.Error, ValueError) as error:
            raise SettingsError("Could not read the saved file settings.") from error

    def save_format(self, identity: FileIdentity, parser_format: str) -> None:
        self.get_parser(parser_format)
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                row = connection.execute(
                    "SELECT line_buffer_size FROM file_settings "
                    "WHERE source_kind = ? AND source_key = ?",
                    (identity.kind, identity.key),
                ).fetchone()
                if parser_format == DEFAULT_FORMAT and (row is None or row[0] is None):
                    connection.execute(
                        "DELETE FROM file_settings WHERE source_kind = ? AND source_key = ?",
                        (identity.kind, identity.key),
                    )
                else:
                    connection.execute("""
                        INSERT INTO file_settings (
                            source_kind, source_key, parser_format, line_buffer_size
                        )
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT (source_kind, source_key)
                        DO UPDATE SET parser_format = excluded.parser_format
                    """, (
                        identity.kind, identity.key, parser_format,
                        None if row is None else row[0],
                    ))
        except sqlite3.Error as error:
            raise SettingsError("Could not save the parser setting.") from error

    def save_file_settings(
        self, identity: FileIdentity, settings: FileSettings, default_line_buffer_size: int,
    ) -> None:
        self.get_parser(settings.parser_format)
        validate_line_buffer_size(settings.line_buffer_size)
        validate_line_buffer_size(default_line_buffer_size)
        override = (
            None
            if settings.line_buffer_size == default_line_buffer_size
            else settings.line_buffer_size
        )
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                if settings.parser_format == DEFAULT_FORMAT and override is None:
                    connection.execute(
                        "DELETE FROM file_settings WHERE source_kind = ? AND source_key = ?",
                        (identity.kind, identity.key),
                    )
                else:
                    connection.execute("""
                        INSERT INTO file_settings (
                            source_kind, source_key, parser_format, line_buffer_size
                        )
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT (source_kind, source_key)
                        DO UPDATE SET parser_format = excluded.parser_format,
                                      line_buffer_size = excluded.line_buffer_size
                    """, (
                        identity.kind, identity.key, settings.parser_format, override,
                    ))
        except sqlite3.Error as error:
            raise SettingsError("Could not save the file settings.") from error

    def list_parsers(self) -> list[dict[str, str]]:
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                rows = connection.execute("SELECT id, name FROM parser_formats ORDER BY rowid").fetchall()
            return [{"id": row[0], "name": row[1]} for row in rows]
        except sqlite3.Error as error:
            raise SettingsError("Could not read parser formats.") from error

    def get_parser(self, format_id: object) -> ParserFormat:
        if not isinstance(format_id, str) or not format_id:
            raise ValueError("Select a supported parser format.")
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                row = connection.execute(
                    "SELECT name, pattern, timestamp_format FROM parser_formats WHERE id = ?",
                    (format_id,),
                ).fetchone()
            if row is not None:
                try:
                    return parser_definition(dict(zip(("name", "pattern", "timestamp_format"), row)), format_id)
                except ValueError as error:
                    raise SettingsError("Could not read the saved parser definition.") from error
        except sqlite3.Error as error:
            raise SettingsError("Could not read parser formats.") from error
        raise ValueError("Select a supported parser format.")

    def save_parser(self, parser: ParserFormat, *, create: bool) -> None:
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                values = (parser.name, parser.pattern.pattern, parser.timestamp_format, parser.id)
                if create:
                    connection.execute("""
                        INSERT INTO parser_formats (name, pattern, timestamp_format, id)
                        VALUES (?, ?, ?, ?)
                    """, values)
                else:
                    cursor = connection.execute("""
                        UPDATE parser_formats SET name = ?, pattern = ?, timestamp_format = ?
                        WHERE id = ?
                    """, values)
                    if cursor.rowcount != 1:
                        raise ValueError("Select a supported parser format.")
        except sqlite3.IntegrityError as error:
            raise ValueError("A parser with this name already exists. Choose a different name.") from error
        except sqlite3.Error as error:
            raise SettingsError("Could not save the parser definition.") from error

    def list_filters(self) -> list[dict[str, object]]:
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                rows = connection.execute(
                    "SELECT id, name, scope, source_kind, source_key, expression "
                    "FROM saved_filters ORDER BY name COLLATE NOCASE"
                ).fetchall()
            return [
                {"id": row[0], "name": row[1], "scope": row[2],
                 "target": {"kind": row[3], "key": row[4]} if row[3] else None,
                 "expression": json.loads(row[5])}
                for row in rows
            ]
        except (sqlite3.Error, ValueError) as error:
            raise SettingsError("Could not read saved filter trees.") from error

    def save_filter(
        self, identifier: str, name: str, scope: str, target: FileIdentity | None,
        expression: str, *, create: bool,
    ) -> None:
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                values = (name, scope, target.kind if target else None,
                          target.key if target else None, expression, identifier)
                if create:
                    connection.execute(
                        "INSERT INTO saved_filters (name, scope, source_kind, source_key, expression, id) "
                        "VALUES (?, ?, ?, ?, ?, ?)", values,
                    )
                else:
                    cursor = connection.execute(
                        "UPDATE saved_filters SET name = ?, scope = ?, source_kind = ?, "
                        "source_key = ?, expression = ? WHERE id = ?", values,
                    )
                    if cursor.rowcount != 1:
                        raise ValueError("The saved filter no longer exists.")
        except sqlite3.IntegrityError as error:
            raise ValueError("A filter with this name already exists. Choose a different name.") from error
        except sqlite3.Error as error:
            raise SettingsError("Could not save the filter tree.") from error

    def delete_filter(self, identifier: str) -> bool:
        try:
            with closing(sqlite3.connect(self.path)) as connection, connection:
                cursor = connection.execute("DELETE FROM saved_filters WHERE id = ?", (identifier,))
                return cursor.rowcount == 1
        except sqlite3.Error as error:
            raise SettingsError("Could not delete the filter tree.") from error
