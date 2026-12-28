# TrueScan — MinerU-powered financial document scanner

TrueScan sends each PDF as a **single document** to MinerU 4.x. It does not split a PDF into separate page uploads. This preserves source page indices, reduces repeated model startup, and gives MinerU the opportunity to recognize tables that continue across pages.

## What was improved

- MinerU 4.x SDK integration (`parse` + `RenderFormat.CONTENT_LIST`).
- Standard tier by default, with `MINERU_TIER=basic` available for lower-resource machines.
- Hybrid OCR mode (`MINERU_OCR_MODE=auto`) by default. Set `ocr` to force OCR on every page or `txt` to use text-layer extraction only.
- Full-document parsing in one MinerU call rather than starting the parser separately for each page.
- Better image normalization, EXIF rotation handling, multi-frame TIFF support, and optional password-unlocking for PDFs when called through Python.
- Server binds locally unless `APP_PASSWORD` is set, and uses the platform `PORT`, so it can run behind a hosting proxy.
- Upload size limit and host checks.
- Installation scripts and a diagnostic scanner test.

## Install locally (recommended first)

Use a Linux or Windows computer/server with Python 3.12. MinerU 4.x supports Python 3.11–3.14; 3.12 is the recommended starting point.

### Linux

```bash
chmod +x install_mineru.sh
./install_mineru.sh
source .venv/bin/activate
python portal_server.py
```

### Windows PowerShell

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\install_mineru.ps1
.\.venv\Scripts\Activate.ps1
python portal_server.py
```

Open `http://127.0.0.1:8765`.

The first model download is substantial (MinerU documentation estimates roughly 2–3 GB for model weights) and may take time. Keep the machine connected to the internet until model downloads and verification finish.

### Verify installation and scan

```bash
python check_mineru.py path/to/a/sample.pdf
python -m unittest -v test_scanner_adapter.py
```

## Configuration

| Environment variable | Default | Purpose |
|---|---|---|
| `MINERU_TIER` | `standard` | `basic`, `standard`, or `advanced` |
| `MINERU_OCR_MODE` | `auto` | `auto`, `ocr`, or `txt` |
| `PORT` | `8765` | Hosting platform port |
| `HOST` | `127.0.0.1` (`0.0.0.0` with a password) | Server bind address |
| `APP_PASSWORD` | empty | Login password (any user name). Required for any non-local `HOST` |
| `MAX_UPLOAD_MB` | `100` | Maximum upload size |
| `APP_HOSTS` | local hosts | Comma-separated extra allowed hostnames |

For a lower-memory CPU machine, try `MINERU_TIER=basic`. Standard is the preferred quality setting for complex financial layouts when the machine has enough RAM/CPU. Advanced uses more inference compute and should be enabled only after benchmarking.

## Hosting / Render

The web server is compatible with a platform-provided `PORT`, but **that does not mean a small web-hosting instance can run MinerU models**. Standard parsing needs substantial memory/CPU and the model files must be present on disk. On a constrained host, run MinerU on a dedicated machine or GPU/CPU server and place the application behind an authenticated HTTPS reverse proxy. Do not expose an unauthenticated scanner containing financial documents to the public internet.

Set `APP_HOSTS` to the exact public hostname if your hosting platform does not set `RENDER_EXTERNAL_HOSTNAME`. Set `APP_PASSWORD` and use HTTPS. Docker and Render will not start without it.

## Data handling

Local mode processes uploaded files on the machine running this app. Do not configure a remote parsing service unless the office has approved sending the documents to that service. Avoid committing financial PDFs, model files, credentials, or Firebase secrets to the repository.

## Important limits

- OCR and table recognition are probabilistic. Always review extracted financial figures against the original pages.
- A multi-page table may still require manual checking, especially when headings repeat or rows continue without labels.
- This scanner produces structured text/table blocks. The ASI portal's item matching, current-year column selection, and note-total reconciliation are separate downstream checks; successful OCR does not prove an item was mapped correctly.


## Refinements in this build

- The scan endpoint submits the complete PDF to MinerU in one parse operation instead of reinitializing MinerU for each page. Original page indices and table cells are retained for downstream recognition.
- The ASI live-entry review now detects two reporting-date columns (for example, 31.03.2026 and 31.03.2025) and displays the date beside each candidate value. For paired values, the reviewer must select which reporting date to insert; the app no longer silently takes the first numeric column.
- Opening/Closing column labels are also retained as reporting-period labels when a source uses those headings rather than calendar dates.
- Run `python -m py_compile *.py` to check Python syntax before deployment.
