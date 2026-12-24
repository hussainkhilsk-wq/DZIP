
# DZIP

Universal archive extraction for GitHub Actions.

Extract ZIP, TAR, GZIP, BZIP2, XZ, RAR and 7Z archives.

## Features

- Automatic archive detection
- Multiple archive extraction
- Custom destination
- Overwrite control
- Optional archive deletion
- Path traversal protection
- Per-archive file-count and uncompressed-size limits
- GitHub Action outputs for archive and file counts
- Optional failure when no archives match
- No paid APIs

## Usage

```yaml
name: Extract archives

on:
  workflow_dispatch:

jobs:
  extract:
    runs-on: ubuntu-24.04

    steps:
      - name: Checkout
        uses: actions/checkout@v7

      - name: Extract archives
        id: extract
        uses: hussainkhilsk-wq/DZIP@v1
        with:
          source: '**/*'
          destination: './extracted'
          overwrite: 'false'
          delete-archive: 'false'
          max-files: '1000'
          max-uncompressed-size: '104857600'
          fail-on-no-archives: 'true'
```

The limits apply to each archive independently. Set either limit to `0` to leave
it unlimited. `max-files` counts regular files; `max-uncompressed-size` is
measured in bytes and checked against archive metadata before extraction. DZIP
also enforces the size limit while streaming ZIP, TAR, GZIP, BZIP2, and XZ data.

Use the action outputs in later steps:

```yaml
- name: Report extraction results
  run: |
    echo "Archives found: ${{ steps.extract.outputs.archives-found }}"
    echo "Archives extracted: ${{ steps.extract.outputs.archives-extracted }}"
    echo "Files extracted: ${{ steps.extract.outputs.files-extracted }}"
```

Give the extraction step an `id: extract` to reference these outputs.

## Supported formats

| Format | Extension |
|---|---|
| ZIP | .zip |
| TAR | .tar |
| GZIP | .gz |
| TAR.GZ | .tar.gz, .tgz |
| BZIP2 | .bz2 |
| TAR.BZ2 | .tar.bz2, .tbz2 |
| XZ | .xz |
| TAR.XZ | .tar.xz, .txz |
| RAR | .rar |
| 7-Zip | .7z |

RAR and 7Z require the 7-Zip command-line tool.

## Inputs

| Input | Default | Description |
|---|---|---|
| source | **/* | Archive glob |
| destination | ./extracted | Output folder |
| overwrite | false | Replace existing files |
| delete-archive | false | Delete after successful extraction |
| fail-on-no-archives | false | Fail if no supported archives match |
| max-files | 0 | Maximum files per archive; 0 means unlimited |
| max-uncompressed-size | 0 | Maximum uncompressed bytes per archive; 0 means unlimited |

## Outputs

| Output | Description |
|---|---|
| archives-found | Number of supported archives discovered |
| archives-extracted | Number of archives extracted successfully |
| files-extracted | Number of files extracted from successful archives |

## Development

Run tests:

```bash
python -m unittest discover -s tests -v
```

## License

MIT
