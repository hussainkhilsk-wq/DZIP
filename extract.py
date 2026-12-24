import bz2
import glob
import gzip
import lzma
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import BinaryIO, Literal

SOURCE = os.environ.get("DZIP_SOURCE", "**/*")
DESTINATION = Path(os.environ.get("DZIP_DESTINATION", "./extracted"))
OVERWRITE = False
DELETE_ARCHIVE = False
FAIL_ON_NO_ARCHIVES = False
MAX_FILES = 0
MAX_UNCOMPRESSED_SIZE = 0
ArchiveFormat = Literal["zip", "tar", "compressed", "7zip"]

EXTENSIONS = {
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz",
    ".rar", ".7z", ".tbz2", ".txz"
}


def log(message: str) -> None:
    print(f"[DZIP] {message}", flush=True)


def escape_workflow_command(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def report_error(message: str) -> None:
    print(f"::error::{escape_workflow_command(message)}", flush=True)


def safe_path(base: Path, name: str) -> Path:
    base = base.resolve()
    target = (base / name).resolve()

    try:
        target.relative_to(base)
    except ValueError as error:
        raise ValueError(f"Unsafe archive path: {name}") from error

    return target


def check_limits(file_count: int, uncompressed_size: int) -> None:
    if MAX_FILES and file_count > MAX_FILES:
        raise ValueError(
            f"Archive has {file_count} files; max-files is {MAX_FILES}"
        )

    if MAX_UNCOMPRESSED_SIZE and uncompressed_size > MAX_UNCOMPRESSED_SIZE:
        raise ValueError(
            "Archive expands beyond max-uncompressed-size "
            f"({MAX_UNCOMPRESSED_SIZE} bytes)"
        )


def copy_stream(
    source: BinaryIO,
    destination: Path,
    bytes_already_written: int = 0
) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True)
    bytes_written = 0

    with tempfile.NamedTemporaryFile(
        mode="wb",
        prefix=".dzip-",
        dir=destination.parent,
        delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)

        try:
            while chunk := source.read(1024 * 1024):
                next_size = bytes_already_written + bytes_written + len(chunk)
                if MAX_UNCOMPRESSED_SIZE and next_size > MAX_UNCOMPRESSED_SIZE:
                    raise ValueError(
                        "Archive expands beyond max-uncompressed-size "
                        f"({MAX_UNCOMPRESSED_SIZE} bytes)"
                    )

                temporary.write(chunk)
                bytes_written += len(chunk)

        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise

    try:
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)

    return bytes_written


def extract_zip(archive: Path, destination: Path) -> int:
    with zipfile.ZipFile(archive) as zip_file:
        entries = []
        total_size = 0

        for item in zip_file.infolist():
            target = safe_path(destination, item.filename)
            mode = item.external_attr >> 16
            file_type = mode & 0o170000

            if file_type == 0o120000:
                raise ValueError(f"Symbolic link rejected: {item.filename}")
            if file_type not in (0, 0o100000, 0o040000):
                raise ValueError(f"Unsupported ZIP entry type: {item.filename}")

            if item.is_dir():
                continue
            if target.exists() and not OVERWRITE:
                log(f"Skipping: {item.filename}")
                continue

            entries.append((item, target))
            total_size += item.file_size

        check_limits(len(entries), total_size)

        files_extracted = 0
        bytes_written = 0

        for item, target in entries:
            if target.exists() and not OVERWRITE:
                continue

            with zip_file.open(item) as source:
                bytes_written += copy_stream(source, target, bytes_written)
            files_extracted += 1

        return files_extracted


def extract_tar(archive: Path, destination: Path) -> int:
    with tarfile.open(archive, "r:*") as tar_file:
        members = tar_file.getmembers()
        entries = []
        total_size = 0

        for item in members:
            target = safe_path(destination, item.name)

            if item.isdir():
                continue
            if item.issym() or item.islnk():
                raise ValueError(f"Symbolic or hard link rejected: {item.name}")
            if not item.isreg():
                raise ValueError(f"Unsupported TAR entry type: {item.name}")
            if target.exists() and not OVERWRITE:
                log(f"Skipping: {item.name}")
                continue
            if item.size < 0:
                raise ValueError(f"Invalid TAR entry size: {item.name}")

            entries.append((item, target))
            total_size += item.size

        check_limits(len(entries), total_size)

        files_extracted = 0
        bytes_written = 0

        for item, target in entries:
            if target.exists() and not OVERWRITE:
                continue

            source = tar_file.extractfile(item)
            if source is None:
                raise ValueError(f"Could not read TAR entry: {item.name}")

            with source:
                bytes_written += copy_stream(source, target, bytes_written)
            files_extracted += 1

        return files_extracted


def extract_compressed(archive: Path, destination: Path) -> int:
    name = archive.name.lower()

    if name.endswith(".gz"):
        output_name, opener = archive.name[:-3], gzip.open
    elif name.endswith(".bz2"):
        output_name, opener = archive.name[:-4], bz2.open
    elif name.endswith(".xz"):
        output_name, opener = archive.name[:-3], lzma.open
    else:
        raise ValueError("Unsupported compressed file")

    if not output_name:
        raise ValueError("Invalid compressed filename")

    target = safe_path(destination, output_name)
    if target.exists() and not OVERWRITE:
        log(f"Skipping: {output_name}")
        return 0

    check_limits(1, 0)

    with opener(archive, "rb") as source:
        copy_stream(source, target)

    return 1


def parse_7zip_listing(
    listing: str,
    archive_path: Path,
    destination: Path
) -> list[tuple[str, Path, int]]:
    records = []
    current: dict[str, str] = {}

    for line in listing.splitlines():
        if not line.strip():
            if current:
                records.append(current)
                current = {}
            continue

        if " = " in line:
            key, value = line.split(" = ", 1)
            current[key] = value

    if current:
        records.append(current)

    entries = []
    for record in records:
        name = record.get("Path", "")
        if not name:
            continue

        if (
            Path(name).resolve() == archive_path
            and ("Type" in record or "Physical Size" in record)
        ):
            continue
        if record.get("Symbolic Link") or record.get("Hard Link"):
            raise ValueError(f"Symbolic or hard link rejected: {name}")

        target = safe_path(destination, name)
        if record.get("Folder") == "+":
            continue
        if target.exists() and not OVERWRITE:
            log(f"Skipping: {name}")
            continue

        try:
            size = int(record.get("Size", "0"))
        except ValueError as error:
            raise ValueError(f"Invalid 7-Zip entry size: {name}") from error
        if size < 0:
            raise ValueError(f"Invalid 7-Zip entry size: {name}")

        entries.append((name, target, size))

    check_limits(len(entries), sum(size for _, _, size in entries))
    return entries


def extract_7zip(archive: Path, destination: Path) -> int:
    executable = shutil.which("7zz") or shutil.which("7z")
    if not executable:
        raise RuntimeError("7-Zip executable not found")

    destination.mkdir(parents=True, exist_ok=True)
    archive_path = archive.resolve()

    listing = subprocess.run(
        [executable, "l", "-slt", str(archive_path)],
        capture_output=True,
        text=True,
        check=True
    )
    entries = parse_7zip_listing(
        listing.stdout,
        archive_path,
        destination
    )

    command = [
        executable,
        "x",
        str(archive_path),
        f"-o{destination.resolve()}",
        "-y",
        "-aoa" if OVERWRITE else "-aos"
    ]
    subprocess.run(command, check=True)

    return len(entries)


def detect_format(archive: Path) -> ArchiveFormat:
    name = archive.name.lower()

    if name.endswith(".zip"):
        return "zip"
    if name.endswith((
        ".tar", ".tar.gz", ".tgz", ".tar.bz2",
        ".tbz2", ".tar.xz", ".txz"
    )):
        return "tar"
    if name.endswith((".gz", ".bz2", ".xz")):
        return "compressed"
    if name.endswith((".rar", ".7z")):
        return "7zip"

    with open(archive, "rb") as file:
        signature = file.read(8)

    if signature.startswith(b"PK"):
        return "zip"
    if signature.startswith(b"Rar!"):
        return "7zip"
    if signature.startswith(b"7z"):
        return "7zip"
    if signature.startswith(b"\x1f\x8b"):
        return "compressed"
    if tarfile.is_tarfile(archive):
        return "tar"

    raise ValueError(f"Unknown archive format: {archive.name}")


def extract(archive: Path) -> int:
    archive = Path(archive)
    fmt = detect_format(archive)

    DESTINATION.mkdir(parents=True, exist_ok=True)
    log(f"Extracting: {archive}")

    if fmt == "zip":
        files_extracted = extract_zip(archive, DESTINATION)
    elif fmt == "tar":
        files_extracted = extract_tar(archive, DESTINATION)
    elif fmt == "compressed":
        files_extracted = extract_compressed(archive, DESTINATION)
    else:
        files_extracted = extract_7zip(archive, DESTINATION)

    if DELETE_ARCHIVE:
        archive.unlink()
        log(f"Deleted: {archive}")

    log(f"Completed: {archive}")
    return files_extracted


def parse_boolean(name: str, default: str = "false") -> bool:
    value = os.environ.get(name, default).strip().lower()
    if value in {"true", "1", "yes"}:
        return True
    if value in {"false", "0", "no"}:
        return False
    raise ValueError(f"{name} must be true or false")


def parse_limit(name: str) -> int:
    value = os.environ.get(name, "0").strip()
    try:
        limit = int(value)
    except ValueError as error:
        raise ValueError(f"{name} must be a non-negative integer") from error
    if limit < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return limit


def configure_from_environment() -> None:
    global SOURCE
    global DESTINATION
    global OVERWRITE
    global DELETE_ARCHIVE
    global FAIL_ON_NO_ARCHIVES
    global MAX_FILES
    global MAX_UNCOMPRESSED_SIZE

    SOURCE = os.environ.get("DZIP_SOURCE", "**/*")
    destination = os.environ.get("DZIP_DESTINATION", "./extracted")
    if not destination.strip():
        raise ValueError("DZIP_DESTINATION cannot be empty")
    DESTINATION = Path(destination)

    OVERWRITE = parse_boolean("DZIP_OVERWRITE")
    DELETE_ARCHIVE = parse_boolean("DZIP_DELETE_ARCHIVE")
    FAIL_ON_NO_ARCHIVES = parse_boolean("DZIP_FAIL_ON_NO_ARCHIVES")
    MAX_FILES = parse_limit("DZIP_MAX_FILES")
    MAX_UNCOMPRESSED_SIZE = parse_limit("DZIP_MAX_UNCOMPRESSED_SIZE")


def write_outputs(
    archives_found: int,
    archives_extracted: int,
    files_extracted: int
) -> None:
    output_file = os.environ.get("GITHUB_OUTPUT")
    if not output_file:
        return

    with open(output_file, "a", encoding="utf-8") as output:
        output.write(f"archives-found={archives_found}\n")
        output.write(f"archives-extracted={archives_extracted}\n")
        output.write(f"files-extracted={files_extracted}\n")


def main() -> None:
    try:
        configure_from_environment()
    except ValueError as error:
        log(f"Invalid input: {error}")
        report_error(f"Invalid input: {error}")
        sys.exit(1)

    archives: list[Path] = []
    destination = DESTINATION.resolve()
    current_directory = Path.cwd().resolve()

    for item in glob.glob(SOURCE, recursive=True):
        path = Path(item)
        if not path.is_file() or path.resolve() == Path(__file__).resolve():
            continue
        if path.suffix.lower() not in EXTENSIONS:
            continue

        if destination == current_directory:
            archives.append(path)
            continue

        try:
            path.resolve().relative_to(destination)
        except ValueError:
            archives.append(path)

    archives = sorted(set(archives))
    if not archives:
        log("No supported archives found.")
        write_outputs(0, 0, 0)
        if FAIL_ON_NO_ARCHIVES:
            report_error("No supported archives found.")
            sys.exit(1)
        return

    successes = 0
    files_extracted = 0
    failures: list[tuple[Path, Exception]] = []

    for archive in archives:
        try:
            files_extracted += extract(archive)
            successes += 1
        except Exception as error:
            failures.append((archive, error))
            log(f"FAILED: {archive}: {error}")
            report_error(f"{archive}: {error}")

    log(f"Result: {successes}/{len(archives)} successful.")
    write_outputs(len(archives), successes, files_extracted)

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
