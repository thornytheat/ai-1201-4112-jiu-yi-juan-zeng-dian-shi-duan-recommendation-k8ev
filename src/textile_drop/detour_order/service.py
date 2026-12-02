from collections import Counter

from ..contracts import Rejected
from .contracts import TextileIntakeSelection
from .selection import station_timing_eligible, station_readiness_threshold, station_relevance_floor, select_station_matches, validate_station_score, tie_policy, station_unique_matches, plan_dropoff_priority


def order_station_matches(station_context, station_query, station_rules):
    valid = []
    station_omitted = Counter()
    station_threshold = station_relevance_floor(station_query, station_rules)
    clearance = station_readiness_threshold(station_query.donation_drop_need.options)
    for station_match in station_unique_matches(station_context.station_matches):
        write_donation_advice = validate_station_score(station_match)
        if write_donation_advice:
            station_omitted[write_donation_advice] += 1
        elif not station_timing_eligible(station_match, station_query):
            station_omitted['older-than-requested-observation'] += 1
        elif clearance is not None and (station_match.station_signals.get('recommend_clearance_quantity') or 0) < clearance:
            station_omitted['requested-clearance-unavailable'] += 1
        elif station_match.station_score < station_threshold:
            station_omitted['insufficient-relevance'] += 1
        else:
            station_option = plan_dropoff_priority(station_match, station_query, station_rules)
            if station_option.station_signals.get('station_outside_preference'):
                station_omitted['station-request-preference'] += 1
            else:
                valid.append(station_option)
    limit = station_query.donation_drop_need.limit
    if not valid:
        return TextileIntakeSelection((), dict(station_omitted), ('no-eligible-candidates',), station_context.station_decision)
    station_outcome = select_station_matches(valid, station_query, station_rules, station_context.station_decision, limit)
    station_priority = tie_policy(station_query, station_rules)
    found = station_outcome.found
    if station_priority == 'freshest' and len(found) > 1 and len({station_match.station_signals['recommend_priority_score'] for station_match in found}) == 1:
        found = tuple(sorted(found, key=lambda station_match: (-station_match.textile_intake['_revision'], station_match.key)))
    returned = {station_match.key for station_match in found}
    station_eligible = {station_match.key for station_match in valid}
    if len(returned) != len(station_outcome.found) or len(returned) > limit or not returned <= station_eligible:
        raise Rejected('invalid-selection-set', 'selection violated uniqueness, capacity or eligibility', 500)
    station_omitted.update(station_outcome.holds)
    return TextileIntakeSelection(found, dict(station_omitted), station_outcome.notes, station_outcome.route)
