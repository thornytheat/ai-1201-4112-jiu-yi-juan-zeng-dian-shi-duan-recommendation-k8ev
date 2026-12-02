from dataclasses import dataclass, field

from ..contracts import TextileIntakeMatch


@dataclass(frozen=True)
class TextileIntakeSelection:
    found: tuple[TextileIntakeMatch, ...]
    holds: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    route: dict = field(default_factory=dict)


@dataclass(frozen=True)
class TextileIntakeMerit:
    relevance: float
    situation: float
    available: float

    @classmethod
    def of(cls, station_match):
        return cls(station_match.station_score, station_match.station_signals['recommend_observed_value'], station_match.station_signals.get('recommend_clearance_quantity') or 0.0)
