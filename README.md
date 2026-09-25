# pacs-download

Small command-line utility for downloading **your authorized study archive** from the Rede D'Or PACS viewer URL.

It uses the same HTTP flow observed in the browser: the viewer URL identifies the authorized study, the PACS archive endpoint prepares/returns the archive, and the resulting pre-signed URL downloads the ZIP containing the DICOM files.

## Security

The viewer URL contains a bearer-like JWT and must be treated as a secret while valid. The program does not persist the token, archive session URL, or S3 pre-signed URL. Prefer invoking the program without a URL argument so the URL is entered without terminal echo and is not stored in shell history.

Only use this tool for studies you are authorized to access. The implementation intentionally accepts viewer URLs only from `viewer.pacs.rededor.com.br`.

## Requirements

Python 3.10+; runtime uses only the Python standard library.

## Install with uv

From the project directory:

```bash
uv tool install .
```

For development:

```bash
uv sync
uv run pacs-download
```

You can also run without installing:

```bash
PYTHONPATH=src python3 -m pacs_download.cli
```

## Usage

Recommended:

```bash
pacs-download
```

The program prompts for the PACS viewer URL without echoing it.

Save to a directory:

```bash
pacs-download -o ~/Downloads
```

Extract after download:

```bash
pacs-download -o ~/Downloads --extract
```

By default `--extract` removes the ZIP after successful extraction. Preserve it with:

```bash
pacs-download -o ~/Downloads --extract --keep-zip
```

If an authorized viewer URL happens to return multiple studies, the interactive CLI asks which one to download. In scripts use `--study N`.

## Current PACS flow

1. Parse the authorized viewer URL.
2. Decode the JWT payload locally to obtain accession number (`an`) and unit (`unit`). No signature validation is attempted or needed for this parsing step; the server validates authorization when called.
3. Call `/api/v1/shell/study` with the original token.
4. Read the selected study's `downloadUrl`.
5. Poll that archive endpoint until `ReadyForDownload`.
6. Download the ZIP from the returned HTTPS pre-signed URL.
7. Validate ZIP integrity; optionally extract it.

## Tests

Install pytest in your development environment, then:

```bash
pytest
```

No real PACS token is included in the tests.

## Troubleshooting

If the server returns 401/403, open the exam portal again and copy a fresh viewer URL. Do not paste real viewer URLs into issue trackers, logs, commits, or screenshots because they contain temporary credentials.
