from abc import ABC, abstractmethod
from collections.abc import AsyncIterable, Mapping


class FileParser(ABC):
    """
    Contract for tabular import file parsers.

    A parser is responsible only for reading an input file
    and producing normalized row data.

    It must not perform:
        - business validation
        - database operations
        - authorization
        - password encryption
        - logging of sensitive values
    """

    @abstractmethod
    async def parse(
        self,
        file_content: bytes,
    ) -> AsyncIterable[Mapping[str, object]]:
        """
        Parse file content and yield normalized rows.

        Each yielded row is represented as a mapping where:

            key   -> column name
            value -> cell value

        Concrete implementations will be provided for
        supported file formats such as CSV and XLSX.
        """
        raise NotImplementedError