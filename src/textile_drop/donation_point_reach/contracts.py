from dataclasses import dataclass
from collections import Counter
import math
import re
import unicodedata

from ..contracts import TextileIntakeMatch, Rejected

INDEXABLE = ('dropoff_name', 'textile_intake_terms', 'textile_intake_facets', 'text', 'channel')


def station_terms(text):
    station_tokens = unicodedata.normalize('NFKC', text).casefold()
    return tuple(re.findall(r"[^\W_]+(?:[-’'./][^\W_]+)*", station_tokens))


def index_textile_intake(raw):
    counter = Counter()
    for field in INDEXABLE:
        value = raw.get(field, '')
        if isinstance(value, str) and len(value) <= 16_000:
            counter.update(station_terms(value))
        elif isinstance(value, list) and len(value) <= 100:
            for phrase in value:
                if isinstance(phrase, str) and len(phrase) <= 240:
                    counter.update(station_terms(phrase))
    return counter


@dataclass(frozen=True)
class TextileIntakeRecall:
    station_matches: tuple[TextileIntakeMatch, ...]
    indexed: int
    malformed: int


@dataclass(frozen=True)
class TextileIntakeIndex:
    textile_intake_records: dict[str, dict]
    station_terms: dict[str, dict[str, int]]
    lengths: dict[str, int]
    bad: int

    @classmethod
    def station_scope(cls, textile_intake_records, postings):
        valid = {textile_intake['id']: textile_intake for textile_intake in textile_intake_records if isinstance(textile_intake.get('dropoff_name'), str) and textile_intake['dropoff_name'].strip()}
        masked = {}
        lengths = dict.fromkeys(valid, 0)
        for word, frequency in postings.items():
            station_visible = {key: count for key, count in frequency.items() if key in valid}
            if station_visible:
                masked[word] = station_visible
                for key, count in station_visible.items():
                    lengths[key] += count
        return cls(valid, masked, lengths, len(textile_intake_records) - len(valid))


def permitted_sources(textile_intake_records, station_criteria, station_rules):
    station_requested = station_criteria.donation_drop_need.options.get('textile_intake_sources')
    known = station_rules.get('textile_intake_sources')
    if known is not None and (not isinstance(known, list) or any(not isinstance(value, str) for value in known)):
        raise Rejected('invalid-sources', 'published sources must be a list of names')
    if station_requested is not None and (not isinstance(station_requested, list) or any(not isinstance(value, str) for value in station_requested)):
        raise Rejected('invalid-sources', 'sources must be a list of names')
    if station_requested is not None and known is not None and not set(station_requested) <= set(known):
        raise Rejected('unregistered-source', 'requested source is outside the catalog')
    if station_requested is None:
        return textile_intake_records
    selected = set(station_requested)
    return tuple(textile_intake for textile_intake in textile_intake_records if textile_intake.get('textile_intake_publisher', 'operations') in selected)


def checked_station_matches(collected):
    seen = set()
    for match in collected:
        if match.key in seen:
            raise Rejected('duplicate-candidate', 'multiple recall results used the same key', 500)
        if not math.isfinite(match.station_score) or match.station_score < 0:
            raise Rejected('invalid-candidate-score', 'recall produced an invalid score', 500)
        seen.add(match.key)
        yield match
