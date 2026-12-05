import io
from collections.abc import AsyncIterable, Mapping

from openpyxl import load_workbook

from app.imports.parsers.base import FileParser


class XLSXParser(FileParser):
    """
    XLSX implementation of the generic FileParser contract.

    Responsibility:
        - read XLSX workbook content
        - read the first worksheet
        - extract the header row
        - convert worksheet rows into normalized mappings

    This parser does NOT perform:
        - business validation
        - database validation
        - duplicate checking
        - authorization
        - database writes
        - password handling
    """

    async def parse(
        self,
        file_content: bytes,
    ) -> AsyncIterable[Mapping[str, object]]:
        """
        Parse XLSX file content and yield normalized rows.
        """

        workbook = load_workbook(
            filename=io.BytesIO(file_content),
            read_only=True,
            data_only=True,
        )

        try:
            worksheet = workbook.active

            rows = worksheet.iter_rows(
                values_only=True
            )

            try:
                headers = next(rows)
            except StopIteration:
                return

            normalized_headers = [
                str(header).strip()
                if header is not None
                else ""
                for header in headers
            ]

            for row in rows:
                normalized_row = {
                    header: value
                    for header, value in zip(
                        normalized_headers,
                        row,
                    )
                    if header
                }

                yield normalized_row

        finally:
            workbook.close()