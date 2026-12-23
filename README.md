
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
        uses: hussainkhilsk-wq/DZIP@v1
        with:
          source: '**/*'
          destination: './extracted'
          overwrite: 'false'
          delete-archive: 'false'
```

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

## Development

Run tests:

```bash
python -m unittest discover -s tests -v
```

## License

MIT
