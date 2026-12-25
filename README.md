# TrueScan

Converts PDF or image statements to Excel (and a text PDF), compares digital PDF entries
with the original by position, and shows the results on a web page.

## Run on your computer
    pip install -r requirements.txt
    python truescan.py

Scanned pages and images also need Tesseract OCR. Their results are marked "needs review".

## Run online (Render, Docker)
1. Create a Web Service from this repository and choose Docker.
2. Add the environment variable `TRUESCAN_PASSWORD` (12 characters or more).
3. Deploy, open the service address and sign in with any username and that password.

Everyone who has the password sees the same latest upload.
Download results after each run: uploaded files may not survive a restart.

## Instructions understood
`balance sheet`, `profit and loss`, `without schedules`, `financial only`

**Do not commit client documents to this repository.**
