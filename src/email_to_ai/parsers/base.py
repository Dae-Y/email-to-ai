from abc import ABC, abstractmethod
from pathlib import Path


class BaseEmailParser(ABC):
    @abstractmethod
    def parse(self, file_path: Path, attachment_store):
        raise NotImplementedError
