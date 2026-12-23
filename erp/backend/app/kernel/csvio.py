import csv
import io
from typing import Iterable

from fastapi.responses import Response

from .errors import DomainError

DANGEROUS = ('=', '+', '-', '@', '\t', '\r')


def safe_cell(value) -> str:
    text = '' if value is None else str(value)
    return "'" + text if text.startswith(DANGEROUS) else text


def csv_response(filename: str, headers: list[str], rows: Iterable[list]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
    return Response('\ufeff' + buf.getvalue(), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{filename}"', 'X-Content-Type-Options': 'nosniff'})


def read_csv(text: str, max_rows: int = 5000) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')), strict=True)
    rows = []
    try:
        headers = [name.strip() for name in (reader.fieldnames or [])]
        if any(not name for name in headers) or len(headers) != len(set(headers)):
            raise DomainError('csv_headers', 'CSV headers must be non-empty and unique')
        reader.fieldnames = headers
        for row in reader:
            if len(rows) >= max_rows:
                raise DomainError('csv_row_limit', f'CSV must contain no more than {max_rows} data rows')
            if None in row or any(value is None for value in row.values()):
                raise DomainError('csv_columns', 'CSV row does not match the header columns', details={'line': reader.line_num})
            rows.append({key: value.strip() for key, value in row.items()})
    except csv.Error as error:
        raise DomainError('csv_invalid', 'Invalid CSV format', details={'line': reader.line_num}) from error
    return rows
