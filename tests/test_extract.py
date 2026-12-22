
import gzip
import os
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
