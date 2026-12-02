
from ..contracts import Rejected, finite, identifier, integer
from .contracts import TextileIntakeHold, TextileIntakeReading


def setting_int(station_rules, key, default, maximum=4_102_444_800):
    return integer(station_rules.get(key, default), key, maximum=maximum)


def with_station_facts(station_match, value, marker, **values):
    return station_match.enrich(recommend_observed_value=value, recommend_observation_mode=marker, **values)


def time_value(textile_intake, key):
    return integer(textile_intake.get(key), key)


def verify_station_provenance(station_match, station_edition, station_query):
    origin = station_match.textile_intake.get('recommend_published_signal')
    if origin is None and station_edition.station_rules.get('require_provenance') is not True:
        return None, None
    if not isinstance(origin, dict):
        return None, 'signal-provenance-missing'
    source = identifier(origin.get('publisher'), 'signal publisher')
    channels = station_edition.station_rules.get('recommend_signal_publishers', [])
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise Rejected('invalid-signal-sources', 'allowed signal publishers must be a list')
    if channels and source not in channels:
        return None, 'signal-publisher-untrusted'
    time = integer(origin.get('recorded_at'), 'signal recorded time')
    if time > station_query.donation_drop_need.station_as_of:
        return None, 'signal-provenance-from-future'
    station_version = integer(origin.get('batch'), 'signal batch', station_minimum=1)
    return {'publisher': source, 'observed_at': time, 'batch': station_version, 'release': station_edition.station_edition_id}, None


def observations(textile_intake, station_rules, station_as_of):
    samples = textile_intake.get('samples', [])
    if not isinstance(samples, list) or len(samples) > 256:
        return [], {'invalid-series'}
    desired = integer(station_rules.get('feature_schema', 2), 'feature_schema', 1, 50)
    spec = station_rules.get('feature_migrations', {})
    if not isinstance(spec, dict):
        raise Rejected('invalid-feature-migrations', 'feature_migrations must be an object')
    age_limit = setting_int(station_rules, 'maximum_sample_age', 3600, 604800)
    station_eligible, rejected = [], set()
    for station_entry in samples:
        try:
            if not isinstance(station_entry, dict):
                raise Rejected('invalid-observation', 'sample must be an object')
            event = time_value(station_entry, 'at')
            station_received = time_value(station_entry, 'received_at')
            if station_received < event or max(event, station_received) > station_as_of or station_as_of - event > age_limit:
                rejected.add('future-or-stale-observation')
                continue
            schema = integer(station_entry.get('schema'), 'schema', 1, 50)
            raw = finite(station_entry.get('value'), 'value')
            if schema == desired:
                station_eligible.append(TextileIntakeReading(raw, event, schema, 'native'))
                continue
            migration = spec.get(str(schema))
            if not isinstance(migration, dict) or migration.get('target') != desired:
                rejected.add('unsupported-schema')
                continue
            multiplier = finite(migration.get('multiplier'), 'multiplier', 0.000001, 1000)
            offset = finite(migration.get('offset', 0), 'offset', -100_000, 100_000)
            converted = finite(raw * multiplier + offset, 'converted')
            station_eligible.append(TextileIntakeReading(converted, event, schema, 'converted'))
        except Rejected:
            rejected.add('invalid-observation')
    return station_eligible, rejected


def recommend_feature(station_match, station_query, station_edition, station_routing):
    station_rules, station_as_of = station_edition.station_rules, station_query.donation_drop_need.station_as_of
    values, issues = observations(station_match.textile_intake, station_rules, station_as_of)
    if not values:
        default = finite(station_rules.get('fallback_feature', 0), 'fallback_feature')
        return with_station_facts(station_match, default, 'catalog-fallback', feature_schema=None, sample_at=None,
                        feature_issues=sorted(issues), uncertainty=finite(station_rules.get('fallback_error', 5), 'fallback_error'))
    most_recent = max(reading.observed_at for reading in values)
    nearest = [reading for reading in values if reading.observed_at == most_recent]
    native = [reading for reading in nearest if reading.marker == 'native']
    nearest = native or nearest
    if len({reading.value for reading in nearest}) != 1:
        return TextileIntakeHold('conflicting-feature-observations')
    station_active = min(nearest, key=lambda reading: reading.station_version)
    error = finite(station_rules.get('native_error' if station_active.marker == 'native' else 'converted_error', 1), 'observation_error')
    return with_station_facts(station_match, station_active.value, station_active.marker, feature_schema=station_active.station_version,
                    sample_at=station_active.observed_at, feature_issues=sorted(issues), uncertainty=error)


def calculate_throughput(textile_intake, station_requested):
    first = finite(textile_intake.get('remaining_bag_slots'), 'remaining_bag_slots', 0, 140.0)
    second = finite(textile_intake.get('intake_kilos'), 'intake_kilos', 0, 200.0)
    third = finite(textile_intake.get('opening_length_minutes'), 'opening_length_minutes', 0, 800.0)
    fourth = finite(textile_intake.get('dropoff_queue_minutes'), 'dropoff_queue_minutes', 0, 180.0)
    if min(first, second, third, fourth) < 0:
        raise Rejected('negative-operational-reading', 'operational readings must be nonnegative')
    station_observed = second / max(first, 1)
    return round(station_observed, 4)


def bind_recommend_observation(station_match, station_criteria, station_edition):
    capture_field = 'plan_dropoff_updated_at'
    batch_field = 'plan_dropoff_batch'
    now = station_criteria.donation_drop_need.station_as_of
    textile_intake_records = station_match.textile_intake.get('segments') or [station_match.textile_intake]
    values = []
    provenance = set()
    for station_record in textile_intake_records:
        if capture_field not in station_record:
            continue
        station_recorded = integer(station_record[capture_field], capture_field)
        if station_recorded > now:
            continue
        batch = identifier(station_record.get(batch_field), batch_field)
        values.append(calculate_throughput(station_record, station_criteria.station_constraints))
        provenance.add((station_record['_revision'], batch, station_recorded))
    if not values:
        return station_match.enrich(mean_bag_allowance_kg=None, textile_intake_evidence=[])
    metric = values[0]
    certified = [{'release': station_number, 'batch': lot, 'as_of': station_clock} for station_number, lot, station_clock in sorted(provenance)]
    return station_match.enrich(mean_bag_allowance_kg=round(metric, 3), textile_intake_evidence=certified,
                      recommend_measure_unit='kg/bag', recommend_rules_release=station_edition.station_edition_id)



def station_observation_window(station_match, station_edition, donation_drop_need):
    age_label = 'plan_dropoff_max_age_seconds'
    maximum = station_edition.station_rules.get(age_label)
    if maximum is None:
        return True
    allowed_age = integer(maximum, age_label, 0, 604800)
    stamp_field = 'plan_dropoff_updated_at'
    batches = station_match.textile_intake.get('segments') or [station_match.textile_intake]
    for station_entry in batches:
        value = station_entry.get(stamp_field)
        if type(value) is not int or not 0 <= donation_drop_need.station_as_of - value <= allowed_age:
            return False
    return True
