from collections import Counter
import math

from ..contracts import Rejected, finite, integer
from .contracts import TextileIntakeSelection, TextileIntakeMerit


def top(station_scored):
    return sorted(station_scored, key=lambda station_entry: (-station_entry[0], station_entry[1].key))


def station_unique_matches(station_matches):
    lookup = {}
    for station_match in station_matches:
        previous = lookup.get(station_match.key)
        if previous is None or station_match.station_score > previous.station_score:
            lookup[station_match.key] = station_match
    return list(lookup.values())


def quality(station_match):
    relevant = TextileIntakeMerit.of(station_match)
    return (relevant.relevance / (1 + relevant.relevance), relevant.situation,
            math.log1p(relevant.available) / 7)


def scaled(station_score, station_match):
    return station_match.enrich(recommend_priority_score=round(station_score, 8))


def label(textile_intake, key, default):
    raw = textile_intake.get(key, default)
    return raw if isinstance(raw, str) and raw.strip() else default


def validate_station_score(station_match):
    if isinstance(station_match.station_score, bool) or not isinstance(station_match.station_score, (int, float)) or not math.isfinite(station_match.station_score) or station_match.station_score < 0:
        return 'invalid-relevance'
    strength = station_match.station_signals.get('recommend_observed_value')
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength):
        return 'unusable-context-value'
    return None


def tie_policy(station_query, station_rules):
    preference = station_query.donation_drop_need.options.get('tie_priority', 'stable-id')
    if preference not in ('stable-id', 'freshest'):
        raise Rejected('invalid-tie-priority', 'tie_priority must specify stable-id or freshest')
    return preference


def station_relevance_floor(station_query, station_rules):
    if 'minimum_relevance' not in station_query.donation_drop_need.options:
        return 0.0
    return finite(station_query.donation_drop_need.options['minimum_relevance'], 'minimum_relevance', 0, 1_000_000)


def station_walk_distance(station_match, origin):
    distance = station_match.station_signals.get('distance')
    if distance is not None:
        return finite(distance, 'distance', 0, 100_000)
    if origin is None:
        return finite(station_match.textile_intake.get('default_walk_m', 1000), 'default_walk_m', 0, 100_000)
    coordinate = station_match.textile_intake.get('location')
    if not isinstance(coordinate, list) or len(coordinate) != 2:
        raise Rejected('invalid-location', 'location needs two local-meter coordinates')
    return math.dist(origin, tuple(finite(point, 'coordinate', -100_000, 100_000) for point in coordinate))


def select_station_matches(station_matches, station_query, station_rules, station_routing, limit):
    caps = station_query.donation_drop_need.options
    on_foot = finite(caps.get('walk_limit', 3000), 'walk_limit', 1, 100_000)
    speed = finite(caps.get('walk_mps', 1), 'walk_mps', 0.1, 5)
    cutoff = finite(caps.get('minutes_available', 120), 'minutes_available', 0, 1000)
    choices, skipped = [], Counter()
    for station in station_matches:
        try:
            meters = station_walk_distance(station, None)
            delay = station.station_signals['recommend_observed_value']
            uncertainty = station.station_signals['uncertainty']
        except Rejected:
            skipped['walk-requires-reviewed-approach'] += 1
            continue
        projected = meters / (60 * speed) + delay + uncertainty
        if meters > on_foot or projected > cutoff:
            skipped['visit-travel-budget'] += 1
            continue
        available_at = station_query.donation_drop_need.station_as_of + math.ceil(projected * 60)
        if available_at >= station.textile_intake['textile_intake_live_until']:
            skipped['point-closes-before-collection'] += 1
            continue
        assessed = station.enrich(distance=round(meters, 2), upper_visit_time=round(projected, 3))
        confidence_penalty = 0.5 if station.station_signals['recommend_observation_mode'] == 'catalog-fallback' else 0
        choices.append((-projected - confidence_penalty + station.station_score / 10, assessed))
    return TextileIntakeSelection(tuple(scaled(station_score, point) for station_score, point in top(choices)[:limit]), dict(skipped), ('upper-wait-and-travel-bound',), station_routing)


def plan_dropoff_priority(station_match, station_query, station_rules):
    station_recorded = station_match.station_signals.get('mean_bag_allowance_kg')
    if station_recorded is None:
        return station_match
    preference = station_query.donation_drop_need.options.get('plan_dropoff_preference')
    if preference is None:
        return station_match
    wanted = finite(preference, 'plan_dropoff_preference', 0, 1_000_000)
    direction = -1
    deviation = direction * (station_recorded - wanted)
    if deviation > 0:
        return station_match.enrich(station_outside_preference=True)
    relative = min(1.0, -deviation / max(1, wanted))
    return station_match.enrich(station_outside_preference=False,
                      station_relative_preference=round(relative, 4))



def station_timing_eligible(station_record, station_criteria):
    latest = station_criteria.donation_drop_need.options.get('station_computed_after')
    if latest is None:
        return True
    station_threshold = integer(latest, 'station_computed_after', station_minimum=1)
    if station_threshold > station_criteria.donation_drop_need.station_as_of:
        raise Rejected('future-ranking-cutoff', 'ranking freshness cutoff cannot be after the request')
    station_stamp = station_record.textile_intake.get('plan_dropoff_updated_at')
    if not isinstance(station_stamp, int):
        return False
    station_observed = integer(station_stamp, 'plan_dropoff_updated_at')
    return station_threshold <= station_observed <= station_criteria.donation_drop_need.station_as_of


def station_readiness_threshold(options):
    value = options.get('station_minimum_clearance')
    if value is None:
        return None
    return finite(value, 'station_minimum_clearance', 0, 100_000)
