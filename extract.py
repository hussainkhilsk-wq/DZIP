
import os
import sys
import glob
import shutil
import tarfile
import zipfile
import gzip
import bz2
import lzma
import subprocess
from pathlib import Path
from typing import Literal

SOURCE = os.environ.get("DZIP_SOURCE", "**/*")
DESTINATION = Path(os.environ.get("DZIP_DESTINATION", "./extracted"))
OVERWRITE = os.environ.get("DZIP_OVERWRITE", "false").lower() == "true"
DELETE_ARCHIVE = os.environ.get("DZIP_DELETE_ARCHIVE", "false").lower() == "true"
ArchiveFormat = Literal["zip", "tar", "compressed", "7zip"]

EXTENSIONS = {
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz",
    ".rar", ".7z", ".tbz2", ".txz"
}


def log(message: str) -> None:
    print(f"[DZIP] {message}", flush=True)


def safe_path(base: Path, name: str) -> Path:
    base = base.resolve()
    target = (base / name).resolve()

    if os.path.commonpath([str(base), str(target)]) != str(base):
        raise ValueError(f"Unsafe archive path: {name}")

    return target


def extract_zip(archive: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            target = safe_path(destination, item.filename)

            mode = item.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                raise ValueError(f"Symbolic link rejected: {item.filename}")

            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            if target.exists() and not OVERWRITE:
                log(f"Skipping: {item.filename}")
                continue

            target.parent.mkdir(parents=True, exist_ok=True)

            with z.open(item) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def extract_tar(archive: Path, destination: Path) -> None:
    with tarfile.open(archive, "r:*") as tar:
        members = tar.getmembers()

        for item in members:
            safe_path(destination, item.name)

        for item in members:
            target = safe_path(destination, item.name)

            if item.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue

            if target.exists() and not OVERWRITE:
                log(f"Skipping: {item.name}")
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            tar.extract(item, destination, filter="data")


def extract_compressed(archive: Path, destination: Path) -> None:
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
        return

    target.parent.mkdir(parents=True, exist_ok=True)

    with opener(archive, "rb") as src, open(target, "wb") as dst:
        shutil.copyfileobj(src, dst)


def extract_7zip(archive: Path, destination: Path) -> None:
    executable = shutil.which("7zz") or shutil.which("7z")

    if not executable:
        raise RuntimeError("7-Zip executable not found")

    destination.mkdir(parents=True, exist_ok=True)
    archive_path = archive.resolve()

    # Inspect archive entries before extraction.
    listing = subprocess.run(
        [executable, "l", "-slt", str(archive_path)],
        capture_output=True,
        text=True,
        check=True
    )

    for line in listing.stdout.splitlines():
        if line.startswith("Path = "):
            name = line[7:]
            if name and name != str(archive_path):
                safe_path(destination, name)

    command = [
        executable,
        "x",
        str(archive_path),
        f"-o{destination.resolve()}",
        "-y",
        "-aoa" if OVERWRITE else "-aos"
    ]

    subprocess.run(command, check=True)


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


def extract(archive: Path) -> None:
    archive = Path(archive)
    fmt = detect_format(archive)

    DESTINATION.mkdir(parents=True, exist_ok=True)
    log(f"Extracting: {archive}")

    if fmt == "zip":
        extract_zip(archive, DESTINATION)
    elif fmt == "tar":
        extract_tar(archive, DESTINATION)
    elif fmt == "compressed":
        extract_compressed(archive, DESTINATION)
    elif fmt == "7zip":
        extract_7zip(archive, DESTINATION)

    if DELETE_ARCHIVE:
        archive.unlink()
        log(f"Deleted: {archive}")

    log(f"Completed: {archive}")


def main() -> None:
    archives: list[Path] = []

    for item in glob.glob(SOURCE, recursive=True):
        path = Path(item)

        if not path.is_file():
            continue

        if path.resolve() == Path(__file__).resolve():
            continue

        if path.suffix.lower() in EXTENSIONS:
            archives.append(path)

    archives = sorted(set(archives))

    if not archives:
        log("No supported archives found.")
        return

    successes = 0
    failures: list[tuple[Path, Exception]] = []

    for archive in archives:
        try:
            extract(archive)
            successes += 1
        except Exception as error:
            failures.append((archive, error))
            log(f"FAILED: {archive}: {error}")

    log(f"Result: {successes}/{len(archives)} successful.")

    for archive, error in failures:
        print(f"::error title=DZIP failed::{archive}: {error}")

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
