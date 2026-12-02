from math import hypot

from ..contracts import TextileIntakeMatch, Rejected, finite, words
from .contracts import station_terms


def cap(rules):
    value = rules.get('recall_limit', 100)
    if type(value) is not int or not 1 <= value <= 300:
        raise Rejected('invalid-recall-limit', 'recall_limit must be between 1 and 300')
    return value


def ordered(values):
    return sorted(values, key=lambda station_option: (-station_option.station_score, station_option.key))


def minimum_coverage(size, rules):
    ratio = finite(rules.get('minimum_coverage', 0.45), 'minimum_coverage', 0.01, 1.0)
    return max(1, int(size * ratio + 0.99999999))


def station_phrase_exclusions(station_query, candidate_words):
    raw = station_query.donation_drop_need.options.get('exclude_terms', [])
    station_blocked = {word for phrase in words(raw, 'exclude_terms') for word in station_terms(phrase)}
    return bool(station_blocked & set(candidate_words))


def point(value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise Rejected('invalid-location', 'location needs two local-meter coordinates')
    return tuple(finite(value[i], 'coordinate', -100_000, 100_000) for i in range(2))


def find_textile_intakes(station_query, station_index, station_rules):
    origin = point(station_query.donation_drop_need.options['origin']) if 'origin' in station_query.donation_drop_need.options else None
    radius = finite(station_query.donation_drop_need.options.get('radius', 3000), 'radius', 10, 50_000)
    wanted = set(station_query.station_terms)
    station_floor = minimum_coverage(len(wanted), station_rules)
    station_scored = []
    for key, textile_intake in station_index.textile_intake_records.items():
        if station_phrase_exclusions(station_query, station_terms(textile_intake['dropoff_name'])):
            continue
        found = {word for word in wanted if key in station_index.station_terms.get(word, {})}
        if len(found) < station_floor:
            continue
        distance = None
        if origin is not None:
            try:
                x, y = point(textile_intake.get('location'))
            except Rejected:
                continue
            distance = hypot(x - origin[0], y - origin[1])
            if distance > radius:
                continue
        station_score = len(found) / max(1, len(wanted))
        if distance is not None:
            station_score *= 1 + (1 - distance / radius) / 3
        station_scored.append(TextileIntakeMatch(textile_intake, station_score, ('coverage',) if origin is None else ('coverage', 'within-radius'),
                          {'distance': distance}))
    return ordered(station_scored)


def textile_intake_sources(textile_intake_records, request, rules):
    choices = request.options.get('donation_stream_filter', [])
    if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
        raise Rejected('invalid-station-origin', 'origin selection must be a list of codes')
    stations = rules.get('plan_dropoff_stations', [])
    permitted = rules.get('plan_dropoff_sources', [])
    if not isinstance(stations, list) or not isinstance(permitted, list):
        raise Rejected('invalid-station-provenance', 'publication must register its sources')
    if choices and not set(choices) <= set(stations):
        raise Rejected('unregistered-station-origin', 'the selected origin is outside current coverage')
    if not choices and not permitted:
        return textile_intake_records
    return tuple(item for item in textile_intake_records
                 if (not choices or item.get('donation_stream') in choices)
                 and (not permitted or item.get('collection_vendor') in permitted))



def station_field_presence(records, input):
    station_requested = input.options.get('station_required_fields', [])
    if not isinstance(station_requested, list) or len(station_requested) > 8 or any(not isinstance(key, str) for key in station_requested):
        raise Rejected('invalid-required-fields', 'required_fields needs up to eight names')
    required = frozenset(station_requested)
    if not required:
        return records
    supported = frozenset(('remaining_bag_slots', 'intake_kilos', 'opening_length_minutes', 'dropoff_queue_minutes'))
    if not required <= supported:
        raise Rejected('invalid-required-fields', 'only known operational fields can be required')
    return tuple(textile_intake for textile_intake in records if all(textile_intake.get(key) is not None for key in required))
