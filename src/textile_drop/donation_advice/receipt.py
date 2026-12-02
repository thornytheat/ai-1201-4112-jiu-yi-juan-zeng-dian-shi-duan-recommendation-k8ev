from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from ..contracts import Rejected, finite
from .contracts import DonationAdvice, SUBJECT_FIELD


def title_row(item):
    return {SUBJECT_FIELD: item.key, 'dropoff_name': item.textile_intake['dropoff_name'], 'row_version': item.textile_intake['_revision'],
            'recall_channels': list(item.station_channels), 'order_score': item.station_signals['recommend_priority_score']}


def cash(value):
    return str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reconcile_reasons(station_options, screened, station_context, station_selection):
    station_rejections = Counter(screened.station_rejections)
    station_rejections.update(station_context.held)
    station_rejections.update(station_selection.holds)
    if station_options.malformed:
        station_rejections['unindexable-label'] += station_options.malformed
    return dict(sorted(station_rejections.items()))


def station_proof_marker(station_match):
    return { 'context': station_match.station_signals['recommend_observation_mode'], 'checks': list(station_match.station_signals.get('checks', ())) }


def handoff_note(station_edition, station_query, items, station_rejections):
    messages = station_edition.station_rules.get('recommend_handoff_directory', {})
    if not isinstance(messages, dict):
        raise Rejected('invalid-handoff-rules', 'handoff_messages must be an object')
    if items:
        return None
    action = None
    if station_query.write_donation_advice in messages:
        action = messages[station_query.write_donation_advice]
    else:
        for code, _ in Counter(station_rejections).most_common():
            if code in messages:
                action = messages[code]
                break
    if action is None:
        action = messages.get('default')
    if action is None:
        return None
    if not isinstance(action, dict) or set(action) != {'team', 'action'} or any(
        not isinstance(value, str) or not 0 < len(value) < 200 for value in action.values()
    ):
        raise Rejected('invalid-handoff-rules', 'a handoff requires a team and action')
    return action


def estimate_bounds(value, error, fixed, variable):
    lower = fixed + variable * max(0.0, value - error)
    center = fixed + variable * value
    upper = fixed + variable * (value + error)
    return tuple(cash(station_number) for station_number in (lower, center, upper))


def format_donation_advice(station_selection, station_query, station_edition):
    results = []
    feature_unit = station_edition.station_rules.get('feature_unit', 'units')
    estimate_unit = station_edition.station_rules.get('estimate_unit', feature_unit)
    for station_match in station_selection.found:
        raw, error = station_match.station_signals['recommend_observed_value'], station_match.station_signals['uncertainty']
        fixed = finite(station_match.textile_intake.get('fixed_fee', 0), 'fixed_fee')
        variable = finite(station_match.textile_intake.get('usage_fee', 1), 'usage_fee')
        lower, center, upper = estimate_bounds(raw, error, fixed, variable)
        station_response = title_row(station_match) | station_proof_marker(station_match)
        station_response['estimate'] = {'low': lower, 'typical': center, 'high': upper, 'unit': estimate_unit}
        station_response['feature'] = {'value': raw, 'unit': feature_unit, 'event_at': station_match.station_signals['sample_at'],
                               'schema': station_match.station_signals['feature_schema'], 'ignored': station_match.station_signals['feature_issues']}
        if 'distance' in station_match.station_signals:
            station_response['walk_m'] = station_match.station_signals['distance']
        results.append(station_response)
    return DonationAdvice(results, {'using_fallback': any(textile_intake['context'] == 'catalog-fallback' for textile_intake in results)})


def document_station_evidence(records, selected):
    decisions = {station_match.key: station_match for station_match in selected}
    for item in records:
        handle = item[SUBJECT_FIELD]
        station_verified = decisions.get(handle)
        if station_verified is None:
            raise Rejected('unknown-station-decision', 'a receipt refers to a record outside the selected set', 500)
        lineage = station_verified.station_signals.get('textile_intake_evidence', [])
        value = station_verified.station_signals.get('mean_bag_allowance_kg')
        if value is None:
            continue
        station_version = station_verified.station_signals['recommend_rules_release']
        item['station_context'] = {
            'mean_bag_allowance_kg': value, 'unit': station_verified.station_signals['recommend_measure_unit'],
            'rules_revision': station_version, 'source_observations': lineage,
        }


def plan_dropoff_report(station_docket, station_selection, station_query, station_edition):
    selected = {station_match.key: station_match for station_match in station_selection.found}
    visits = []
    for suggestion in station_docket.items:
        station = selected[suggestion[SUBJECT_FIELD]]
        visits.append({'dropoff': station.key, 'travel_and_wait_upper_minutes': station.station_signals['upper_visit_time'],
                       'available_bag_slots': station.station_signals['recommend_clearance_quantity'], 'live_until': station.textile_intake['textile_intake_live_until'],
                       'observed_slot': station.station_signals['sample_at']})
    return {'suggested_visits': visits, 'district': station_query.station_area,
            'requires_time_confirmation': any(item['observed_slot'] is None for item in visits)}



def station_release_consistency(items, station_edition_id):
    superseded = []
    for item in items:
        updated = item['row_version']
        if updated > station_edition_id:
            raise Rejected('future-receipt-row', 'a result cannot refer to a row from a future publication', 500)
        if updated < station_edition_id:
            superseded.append(item[SUBJECT_FIELD])
    return {'unchanged_station_keys': sorted(superseded), 'last_rule_release': station_edition_id}
