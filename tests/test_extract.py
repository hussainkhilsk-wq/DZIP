
import gzip
import os
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import extract


class DZIPTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.destination = self.root / "output"
        self.destination.mkdir()
        extract.DESTINATION = self.destination
        extract.OVERWRITE = False
        extract.DELETE_ARCHIVE = False
        extract.FAIL_ON_NO_ARCHIVES = False
        extract.MAX_FILES = 0
        extract.MAX_UNCOMPRESSED_SIZE = 0

    def tearDown(self):
        self.temp.cleanup()

    def test_zip(self):
        archive = self.root / "test.zip"

        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("hello.txt", "DZIP works")

        extract.extract(archive)

        self.assertEqual(
            (self.destination / "hello.txt").read_text(),
            "DZIP works"
        )

    def test_tar(self):
        source = self.root / "hello.txt"
        source.write_text("TAR works")
        archive = self.root / "test.tar"

        with tarfile.open(archive, "w") as tar:
            tar.add(source, arcname="hello.txt")

        extract.extract(archive)

        self.assertEqual(
            (self.destination / "hello.txt").read_text(),
            "TAR works"
        )

    def test_gzip(self):
        archive = self.root / "hello.txt.gz"

        with gzip.open(archive, "wb") as f:
            f.write(b"GZIP works")

        extract.extract(archive)

        self.assertEqual(
            (self.destination / "hello.txt").read_text(),
            "GZIP works"
        )

    def test_path_traversal(self):
        with self.assertRaises(ValueError):
            extract.safe_path(self.destination, "../../outside.txt")

    def test_delete_only_after_success(self):
        archive = self.root / "test.zip"

        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("hello.txt", "safe")

        extract.DELETE_ARCHIVE = True
        extract.extract(archive)

        self.assertFalse(archive.exists())

    def test_max_files_rejects_archive_before_writing(self):
        archive = self.root / "many.zip"

        with zipfile.ZipFile(archive, "w") as zip_file:
            zip_file.writestr("one.txt", "one")
            zip_file.writestr("two.txt", "two")

        extract.MAX_FILES = 1
        with self.assertRaisesRegex(ValueError, "max-files is 1"):
            extract.extract(archive)

        self.assertFalse((self.destination / "one.txt").exists())
        self.assertFalse((self.destination / "two.txt").exists())

    def test_max_uncompressed_size_rejects_archive_before_writing(self):
        archive = self.root / "large.zip"

        with zipfile.ZipFile(archive, "w") as zip_file:
            zip_file.writestr("large.txt", "0123456789")

        extract.MAX_UNCOMPRESSED_SIZE = 5
        with self.assertRaisesRegex(ValueError, "max-uncompressed-size"):
            extract.extract(archive)

        self.assertFalse((self.destination / "large.txt").exists())

    def test_7zip_listing_obeys_limits(self):
        archive = self.root / "sample.7z"
        listing = (
            f"Path = {archive.resolve()}\n"
            "Type = 7z\n\n"
            "Path = one.txt\n"
            "Size = 4\n"
            "Folder = -\n\n"
            "Path = two.txt\n"
            "Size = 5\n"
            "Folder = -\n"
        )

        extract.MAX_FILES = 1
        with self.assertRaisesRegex(ValueError, "max-files is 1"):
            extract.parse_7zip_listing(
                listing,
                archive.resolve(),
                self.destination
            )

    def test_7zip_listing_rejects_traversal(self):
        archive = self.root / "sample.7z"
        listing = (
            f"Path = {archive.resolve()}\n"
            "Type = 7z\n\n"
            "Path = ../outside.txt\n"
            "Size = 4\n"
            "Folder = -\n"
        )

        with self.assertRaisesRegex(ValueError, "Unsafe archive path"):
            extract.parse_7zip_listing(
                listing,
                archive.resolve(),
                self.destination
            )

    def test_compressed_size_limit_does_not_leave_partial_output(self):
        archive = self.root / "large.txt.gz"

        with gzip.open(archive, "wb") as compressed:
            compressed.write(b"more than five bytes")

        extract.MAX_UNCOMPRESSED_SIZE = 5
        with self.assertRaisesRegex(ValueError, "max-uncompressed-size"):
            extract.extract(archive)

        self.assertFalse((self.destination / "large.txt").exists())

    def test_main_writes_extraction_outputs(self):
        archive = self.root / "output.zip"
        output_file = self.root / "github-output"

        with zipfile.ZipFile(archive, "w") as zip_file:
            zip_file.writestr("hello.txt", "DZIP works")

        environment = {
            "DZIP_SOURCE": str(archive),
            "DZIP_DESTINATION": str(self.destination),
            "DZIP_OVERWRITE": "false",
            "DZIP_DELETE_ARCHIVE": "false",
            "DZIP_FAIL_ON_NO_ARCHIVES": "false",
            "DZIP_MAX_FILES": "0",
            "DZIP_MAX_UNCOMPRESSED_SIZE": "0",
            "GITHUB_OUTPUT": str(output_file),
        }

        with patch.dict(os.environ, environment, clear=False):
            extract.main()

        self.assertEqual(
            output_file.read_text().splitlines(),
            [
                "archives-found=1",
                "archives-extracted=1",
                "files-extracted=1",
            ]
        )

    def test_fail_on_no_archives_is_configurable(self):
        output_file = self.root / "github-output"
        environment = {
            "DZIP_SOURCE": str(self.root / "missing" / "**/*"),
            "DZIP_DESTINATION": str(self.destination),
            "DZIP_OVERWRITE": "false",
            "DZIP_DELETE_ARCHIVE": "false",
            "DZIP_FAIL_ON_NO_ARCHIVES": "true",
            "DZIP_MAX_FILES": "0",
            "DZIP_MAX_UNCOMPRESSED_SIZE": "0",
            "GITHUB_OUTPUT": str(output_file),
        }

        with patch.dict(os.environ, environment, clear=False):
            with patch("builtins.print"):
                with self.assertRaises(SystemExit) as exit_error:
                    extract.main()

        self.assertEqual(exit_error.exception.code, 1)
        self.assertEqual(
            output_file.read_text().splitlines(),
            [
                "archives-found=0",
                "archives-extracted=0",
                "files-extracted=0",
            ]
        )


if __name__ == "__main__":
    unittest.main()
