# TrueScan

Converts PDF or image statements to Excel (and a text PDF), compares digital PDF entries
with the original by position, and shows the results on a web page.

## Run on your computer
    pip install -r requirements.txt
    python truescan.py

Scanned pages and images also need Tesseract OCR. Their results are marked "needs review".

## Run online (Render, Docker)
1. Create a Web Service from this repository and choose Docker.
2. Deploy and open the service address. No password is needed.

Each browser has a private workspace, deleted after an hour without use or on restart.
Anyone with the address can use the server, but cannot see your upload.
To require a sign-in, set `TRUESCAN_PASSWORD` (12 characters or more).

## Instructions understood
`balance sheet`, `profit and loss`, `without schedules`, `financial only`

**Do not commit client documents to this repository.**
