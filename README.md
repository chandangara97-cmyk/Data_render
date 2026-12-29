# ASI Portal — scan → refine → extract → fill → audit → P&L derive/reconcile

Flow:
  data/samples/<unit>.pdf
    → refine.py (deskew/crop/denoise/contrast/blank-drop + page map)
    → scan_bridge.py → mineru_scan.scan()   (UNCHANGED)
    → extract.py → match.py → asi/filler.py
    → asi/scrutiny.py + asi/audit.py
    → asi/derive_pl.py → asi/reconcile.py

## Run
pip install -r requirements.txt
python server.py              # http://127.0.0.1:8766
python -m unittest -v tests/test_all.py

## Base instructions (Firebase)
Synonyms, exclusion rules, item placement and instructions are read from the Realtime Database
(`asi_2025_26`) on each scan. If it cannot be read, `data/base.json` is used and the page says so.

    export FIREBASE_URL=https://<your-db-url>   # copy from Firebase console > Realtime Database
    export FIREBASE_AUTH=<token>                # only if reads are not public

## Routes
GET /api/scan/<unit>          full pipeline on data/samples/<unit>.pdf
GET /api/refine/<unit>        refine only → refined PDF + map
GET /api/schedule/<unit>      populated items V (fixture units)
GET /api/scrutiny/<unit>      Block R
GET /api/audit/<unit>         wrong + conflicts + definitions
GET /api/pl/<unit>            derived ASI P&L
GET /api/pl-reconcile/<unit>  derived vs book P&L
GET /api/roundtrip/<unit>     fill → derive → reconcile

## Scanner contract (unchanged)
mineru_scan.scan(path) -> list[page]; page -> list[block]
  block = {'type':'text','page_idx':n,'text':...}
        | {'type':'table','page_idx':n,'table_body':'<table>…'}
        | {'cells':[...]}

## Performance notes
- The dashboard does not load the Excel export library until Excel export is selected.
- Item codes are fetched only when hand-mapping controls are present.
- Startup status requests return small progress metadata; the saved result is fetched separately.
- PDF pages with no embedded text are batched into one MinerU call, avoiding model reloads per page.
- The interface uses system fonts to avoid blocking the first render on third-party font requests.
