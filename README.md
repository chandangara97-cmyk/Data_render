# TrueScan

Converts PDF or image statements to Excel (and a text PDF) and shows the results on a web page.

**All PDF pages and images are scanned by [MinerU](https://github.com/opendatalab/MinerU), and by nothing else.**
There is no fallback reader, so every result is marked "needs review".

## MinerU server
On a machine with enough memory (a GPU is best):

    pip install "mineru[torch]"
    mineru-api --host 0.0.0.0 --port 8000 --api-key CHOOSE_A_KEY

In TrueScan set `MINERU_API_URL` to that address and `MINERU_API_KEY` to the key. Use HTTPS over the
internet, because your documents are sent to it.

## Run on your computer
    pip install -r requirements.txt
    python truescan.py

Set `MINERU_API_URL` first (or install `mineru[torch]` here to scan on this computer).

## Run online (Render, Docker)
1. Create a Web Service from this repository and choose Docker.
2. Deploy and open the service address.
3. Put the service behind HTTPS. Do not expose the application over plain HTTP.

There is no sign-in: anyone who has the address can use the service. Each browser has a
private workspace, deleted after an hour without use or on restart. Uploaded financial
documents are processed by MinerU; if a remote MinerU API is configured, documents are
sent to that service.

## Unit data page
Open `/unit`, choose the kind of data and a file.

| Data | Script |
|---|---|
| Balance sheet, P&L | `fetch_balance_sheet.py` (uses `fetch_entries.py`) |
| Salary, attendance | `fetch_salary.py` |
| Man-day return | `fetch_manday.py` |
| Fixed assets | `fetch_fixed_assets.py` |
| Other | `fetch_other.py` |

Each script also runs alone: `python fetch_salary.py file.xlsx`.

## Instructions understood
`balance sheet`, `profit and loss`, `without schedules`, `financial only`

**Do not commit client documents to this repository.**


## ASI item recognition updates

The portal now identifies the current-year amount column from table headings (for example
`31.03.2026`, `2025-26`, or `Current year`) rather than assuming the first numeric cell
is the current-year amount. The detected column is carried forward to continuation pages
within the same uploaded file. When no heading can be identified, the portal falls back
to the first numeric cell after the item-description cell and keeps the confirmation review.

Confirmed item-name corrections are stored in the shared Firebase Realtime Database at:

    /asi_2025_26/itemAliases/{normalised_item_name}

The browser loads this dictionary before scanning and uses it to match equivalent labels
in later files and other browsers. Firebase Realtime Database rules must permit reads and
writes to this path for the intended users. If writes are denied, the confirmation still
works for the current session, but the alias will not be shared.
