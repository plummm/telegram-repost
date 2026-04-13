from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class PublishPayload:
    caption: str
    media_paths: list[Path]


class PlatformAdapter(ABC):
    platform_name: str

    @abstractmethod
    async def publish(self, payload: PublishPayload) -> list[str]:
        raise NotImplementedError
