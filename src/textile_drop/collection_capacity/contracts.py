from dataclasses import dataclass

from ..contracts import TextileIntakeMatch


@dataclass(frozen=True)
class TextileIntakeScreening:
    station_eligible: tuple[TextileIntakeMatch, ...]
    station_rejections: dict[str, int]


@dataclass(frozen=True)
class TextileIntakeClearance:
    code: str | None = None
    quantity: float | None = None
    details: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.code is None
