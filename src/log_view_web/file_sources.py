from dataclasses import dataclass
from pathlib import Path
import re
import stat

from .config import ConfigurationError, LogLocation


class FileUnavailableError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class SourceFile:
    name: str
    size: int | None
    rolled_files: tuple["SourceFile", ...] = ()

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {"name": self.name, "size": self.size}
        if self.rolled_files:
            result["rolled_files"] = [file.to_dict() for file in self.rolled_files]
        return result


def valid_filename(filename: object) -> bool:
    return (
        isinstance(filename, str)
        and bool(filename)
        and filename not in {".", ".."}
        and not any(character in filename for character in ("/", "\\", ":", "\0"))
        and not filename.endswith((" ", "."))
    )


def _file_size(location: LogLocation, path: Path) -> int | None:
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or path.resolve().parent != location.base_path:
        return None
    return metadata.st_size


def log_family(location: LogLocation, filename: str) -> str | None:
    parent = location.rolled_parent(filename)
    if parent is not None:
        if not valid_filename(parent) or parent == filename or location.rolled_parent(parent) is not None:
            raise ConfigurationError(f"Invalid rolled_files mapping for {filename!r}: expected a normal log filename.")
        return parent if location.matches(parent) else None
    return filename if location.matches(filename) else None


def is_live_file(location: LogLocation, filename: str) -> bool:
    return (
        log_family(location, filename) == filename
        and not filename.lower().endswith((".gz", ".tgz"))
    )


def _natural_key(file: SourceFile) -> tuple[tuple[int, str | int], ...]:
    return tuple(
        (1, int(part)) if part.isdecimal() else (0, part)
        for part in re.split(r"([0-9]+)", file.name)
    )


def list_files(location: LogLocation) -> tuple[SourceFile, ...]:
    if location.is_remote:
        from .remote_client import list_remote_files
        return list_remote_files(location)

    files: dict[str, SourceFile] = {}
    rolled: dict[str, list[SourceFile]] = {}
    for path in location.base_path.iterdir():
        if not valid_filename(path.name):
            continue
        parent = log_family(location, path.name)
        if parent is None:
            continue
        size = _file_size(location, path)
        if size is not None:
            file = SourceFile(path.name, size)
            if parent == path.name:
                files[path.name] = file
            else:
                rolled.setdefault(parent, []).append(file)
    for parent, children in rolled.items():
        active = files.get(parent)
        files[parent] = SourceFile(
            parent, active.size if active else None,
            tuple(sorted(children, key=lambda file: (_natural_key(file), file.name))),
        )
    return tuple(files[name] for name in sorted(files))


def resolve_file(location: LogLocation, filename: str) -> Path:
    if not valid_filename(filename) or log_family(location, filename) is None:
        raise FileUnavailableError("The selected file is not allowed by this location.")
    if location.is_remote:
        return location.base_path / filename
    path = location.base_path / filename
    if _file_size(location, path) is None:
        raise FileUnavailableError("The selected file is not a regular file in this location.")
    return path
