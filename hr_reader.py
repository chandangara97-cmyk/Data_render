"""Read Excel and CSV HR sheets into plain rows, with merged cells filled."""
import csv
import io


def cell(v):
    if v is None:
        return ''
    return v.strftime('%d-%b-%Y') if hasattr(v, 'strftime') else v


def fill(rows, r1, r2, c1, c2):
    """Copy the first cell of a merged area (zero-based, end excluded) across it."""
    value = rows[r1][c1]
    for r in range(r1, min(r2, len(rows))):
        for c in range(c1, min(c2, len(rows[r]))):
            rows[r][c] = value


def read(name, data):
    ext = name.lower().rsplit('.', 1)[-1]
    if ext == 'csv':
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('cp1252', 'replace')
        return [['CSV', list(csv.reader(io.StringIO(text)))]]
    sheets = []
    if ext == 'xls':
        import xlrd
        book = xlrd.open_workbook(file_contents=data, formatting_info=True)
        for s in book.sheets():
            rows = [[cell(xlrd.xldate_as_datetime(c.value, book.datemode))
                     if c.ctype == xlrd.XL_CELL_DATE else c.value for c in s.row(i)]
                    for i in range(s.nrows)]
            for area in s.merged_cells:
                fill(rows, *area)
            sheets.append([s.name, rows])
    elif ext in ('xlsx', 'xlsm'):
        import openpyxl
        for s in openpyxl.load_workbook(io.BytesIO(data), data_only=True):
            rows = [[cell(v) for v in r] for r in s.iter_rows(values_only=True)]
            for m in s.merged_cells.ranges:
                fill(rows, m.min_row - 1, m.max_row, m.min_col - 1, m.max_col)
            sheets.append([s.title, rows])
    else:
        raise ValueError('Python reads .xls, .xlsx, .xlsm and .csv')
    return sheets
