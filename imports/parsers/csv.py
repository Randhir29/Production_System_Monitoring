import csv
import io
from collections.abc import AsyncIterable, Mapping

from imports.parsers.base import FileParser


class CSVParser(FileParser):
    """
    CSV implementation of the generic FileParser contract.

    Responsibility:
        - decode CSV file content
        - read CSV headers
        - convert each row into a mapping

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
        Parse CSV file content and yield normalized rows.
        """

        text = file_content.decode("utf-8-sig")

        reader = csv.DictReader(
            io.StringIO(text)
        )

        if reader.fieldnames is None:
            return

        for row in reader:
            normalized_row = {
                key.strip(): value
                for key, value in row.items()
                if key is not None
            }

            yield normalized_row