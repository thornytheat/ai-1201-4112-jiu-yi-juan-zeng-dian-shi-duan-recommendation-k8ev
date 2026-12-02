from dataclasses import dataclass, field

from ..contracts import TextileIntakeMatch


@dataclass(frozen=True)
class TextileIntakeContext:
    station_matches: tuple[TextileIntakeMatch, ...]
    held: dict[str, int]
    station_decision: dict = field(default_factory=dict)


@dataclass(frozen=True)
class TextileIntakeReading:
    value: float
    observed_at: int
    station_version: int
    marker: str


@dataclass(frozen=True)
class TextileIntakeHold:
    code: str
