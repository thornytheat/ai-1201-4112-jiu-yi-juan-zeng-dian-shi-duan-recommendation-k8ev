from dataclasses import dataclass, field

from ..contracts import DonationDropNeed, Rejected, finite, words

AREA = 'district'


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class DonationDropNeedQuery:
    donation_drop_need: DonationDropNeed
    station_terms: tuple[str, ...]
    station_area: str
    station_minimum: float
    required: frozenset[str]
    station_changes: tuple[dict, ...] = ()
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_donation_advice: str | None = None
    station_constraints: dict[str, float] = field(default_factory=dict)


@dataclass
class DonationDropNeedDraft:
    text: str
    station_area: str
    station_minimum: float
    station_terms: tuple[str, ...] = ()
    station_changes: list[dict] = field(default_factory=list)
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_donation_advice: str | None = None


def start(donation_drop_need, rules):
    station_chosen = donation_drop_need.options.get(AREA, rules.get('district_default', ''))
    if not isinstance(station_chosen, str) or len(station_chosen.strip()) > 64:
        raise Rejected('invalid-area', f'{AREA} must be a short string')
    station_minimum = finite(donation_drop_need.options.get('minimum', 0), 'minimum', maximum=100_000)
    required = words(donation_drop_need.options.get('donation_drop_need_requires', []), 'donation_drop_need_requires')
    return DonationDropNeedDraft(donation_drop_need.text, station_chosen.strip().casefold(), station_minimum), frozenset(tag.casefold() for tag in required)


def review_areas(station_rules):
    areas = station_rules.get('district_coverage', [])
    if not isinstance(areas, list) or len(areas) > 100:
        raise Rejected('invalid-areas', 'areas must be a bounded list')
    normal = [value.strip().casefold() for value in words(areas, 'district_coverage')]
    if len(set(normal)) != len(normal) or any(len(value) > 64 for value in normal):
        raise Rejected('invalid-areas', 'area names must be distinct after normalization')
    if areas != normal:
        raise Rejected('invalid-areas', 'published areas must use their canonical lowercase names')
    default = station_rules.get('district_default', '')
    if normal and default not in normal:
        raise Rejected('invalid-default-area', 'default_area must belong to published coverage')
    return normal


def allow_required_terms(required, station_rules):
    if 'donation_drop_need_allowed_facets' not in station_rules:
        return
    allowed = {tag.casefold() for tag in words(station_rules['donation_drop_need_allowed_facets'], 'donation_drop_need_allowed_facets')}
    if not required <= allowed:
        raise Rejected('invalid-required-tag', 'one or more constraints are outside this catalog')


DONATION_DROP_NEED = {'remaining_bag_slots': (140.0, 'min'), 'intake_kilos': (200.0, 'min'), 'opening_length_minutes': (800.0, 'min'), 'dropoff_queue_minutes': (180.0, 'max')}


def read_donation_drop_need(options):
    station_payload = options.get('donation_drop_need', {})
    if not isinstance(station_payload, dict):
        raise Rejected('invalid-station-requirements', 'supply requirements as named measurements')
    unknown = station_payload.keys() - DONATION_DROP_NEED.keys()
    if unknown:
        raise Rejected('unsupported-station-measurement', 'unrecognized measures: ' + ', '.join(sorted(unknown)))
    return {name: finite(value, name, maximum=DONATION_DROP_NEED[name][0])
            for name, value in station_payload.items()}
