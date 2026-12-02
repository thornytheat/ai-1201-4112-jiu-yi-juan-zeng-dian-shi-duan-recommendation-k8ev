from ..contracts import Rejected, finite, identifier, integer, words
from .contracts import TextileIntakeClearance


def row_status(textile_intake, station_query):
    if textile_intake.get('intake_state') != 'open':
        return 'closed-record' if textile_intake.get('intake_state') in ('closed', 'paused', 'withdrawn') else 'malformed-state'
    station_begin = integer(textile_intake.get('textile_intake_live_from'), 'textile_intake_live_from')
    end = integer(textile_intake.get('textile_intake_live_until'), 'textile_intake_live_until')
    if station_begin >= end:
        return 'invalid-effective-window'
    if not station_begin <= station_query.donation_drop_need.station_as_of < end:
        return 'outside-effective-window'
    if textile_intake.get('area') != station_query.station_area and textile_intake.get('area') != '*':
        return 'out-of-area'
    if station_query.required:
        station_recorded = {value.casefold() for value in words(textile_intake.get('textile_intake_facets'), 'textile_intake_facets')}
        if not station_query.required <= station_recorded:
            return 'missing-requested-tag'
    flags = words(textile_intake.get('textile_intake_restrictions', []), 'textile_intake_restrictions')
    if 'suspended' in flags:
        return 'suspended-record'
    if 'administrative-hold' in flags:
        return 'administrative-hold'
    return None


def check_station_eligibility(textile_intake, station_query, station_rules):
    try:
        failure = row_status(textile_intake, station_query)
        if failure:
            return TextileIntakeClearance(failure)
        holds = review_holds(textile_intake, station_query, station_rules)
        if holds:
            return TextileIntakeClearance('operator-hold', details=holds)
        protection = clearance_record(textile_intake, station_query, station_rules)
        if protection:
            return TextileIntakeClearance(protection)
        station_constraints = inspect_station_requirements(textile_intake, station_query.station_constraints)
        if station_constraints:
            return TextileIntakeClearance('outside-station-measurements', details=station_constraints)
        if textile_intake.get('food_or_wet') is True:
            return TextileIntakeClearance('textile-contamination-hold')
        if station_query.donation_drop_need.options.get('wet_bags') is True:
            return TextileIntakeClearance('wet-textiles-not-accepted')
        return station_conditions(textile_intake, station_query, station_rules)
    except Rejected as error:
        return TextileIntakeClearance('malformed-' + error.code.removeprefix('invalid-'))


def request_flag(options, name):
    value = options.get(name, False)
    if type(value) is not bool:
        raise Rejected('invalid-boolean', f'{name} must be boolean')
    return value


def served_capacity(textile_intake, total_label, deduction_labels):
    stock = integer(textile_intake.get(total_label), total_label, maximum=100_000)
    deductions = tuple(integer(textile_intake.get(label, 0), label, maximum=100_000) for label in deduction_labels)
    if sum(deductions) > stock:
        return None
    return stock - sum(deductions)


def review_holds(textile_intake, station_query, station_rules):
    holds = textile_intake.get('textile_intake_holds', [])
    if not isinstance(holds, list) or len(holds) > 64:
        raise Rejected('invalid-review-holds', 'review_holds must list time-bounded holds')
    station_active = []
    for station_entry in holds:
        if not isinstance(station_entry, dict):
            raise Rejected('invalid-review-hold', 'review hold must be an object')
        start = integer(station_entry.get('from'), 'review hold start')
        until = integer(station_entry.get('until'), 'review hold end')
        if start >= until:
            raise Rejected('invalid-review-hold', 'invalid review hold interval')
        code = identifier(station_entry.get('code'), 'review hold code')
        scope = station_entry.get('audience', 'all')
        if scope not in ('all', 'public', 'operators'):
            raise Rejected('invalid-review-hold', 'unrecognized review hold audience')
        operator = station_query.donation_drop_need.actor.administrator
        applicable = scope == 'all' or (scope == 'operators' and operator) or (scope == 'public' and not operator)
        if applicable and start <= station_query.donation_drop_need.station_as_of < until:
            station_active.append(code)
    return tuple(sorted(set(station_active)))


def clearance_record(textile_intake, station_query, station_rules):
    wanted = station_rules.get('clearance_version')
    if wanted is None:
        return None
    required = integer(wanted, 'clearance_version', station_minimum=1, maximum=10_000)
    station_stamp = textile_intake.get('textile_intake_approval')
    if not isinstance(station_stamp, dict) or station_stamp.get('schema') != required:
        return 'clearance-version-unavailable'
    write_donation_advice = integer(station_stamp.get('issued'), 'clearance issue time')
    expiry = integer(station_stamp.get('expires'), 'clearance expiry time')
    if not write_donation_advice <= station_query.donation_drop_need.station_as_of < expiry:
        return 'clearance-expired'
    issuers = words(station_rules.get('clearance_issuers', []), 'clearance_issuers')
    if issuers and station_stamp.get('issuer') not in issuers:
        return 'clearance-issuer-unrecognized'
    return None


def station_conditions(textile_intake, station_query, station_rules):
    if textile_intake.get('fulfillment') != 'enabled':
        return TextileIntakeClearance('fulfillment-disabled')
    if textile_intake.get('stop_sale') is not False:
        return TextileIntakeClearance('stop-sale')
    cap = served_capacity(textile_intake, 'on_hand', ('reserved', 'quarantined'))
    if cap is None:
        return TextileIntakeClearance('inconsistent-inventory')
    if cap < max(1, station_query.station_minimum):
        return TextileIntakeClearance('insufficient-available-units')
    requirement = station_query.donation_drop_need.options.get('pickup_mode')
    supports = words(textile_intake.get('pickup_modes', []), 'pickup_modes')
    if requirement is not None and (not isinstance(requirement, str) or requirement not in supports):
        return TextileIntakeClearance('pickup-mode-unavailable')
    station_floor = integer(textile_intake.get('safe_until', 0), 'safe_until')
    buffer = integer(station_rules.get('return_buffer', 0), 'return_buffer', maximum=172_800)
    if station_floor <= station_query.donation_drop_need.station_as_of + buffer:
        return TextileIntakeClearance('fulfillment-safety-window')
    return TextileIntakeClearance(quantity=float(cap), details=('stock-confirmed',))


INTAKE_MEASURES = {'remaining_bag_slots': (140.0, 'min'), 'intake_kilos': (200.0, 'min'), 'opening_length_minutes': (800.0, 'min'), 'dropoff_queue_minutes': (180.0, 'max')}


def inspect_station_requirements(station_option, station_requirements):
    failed = []
    for field, bound in station_requirements.items():
        station_width, direction = INTAKE_MEASURES[field]
        measured = finite(station_option.get(field), field, 0, station_width)
        if direction == 'min' and measured < bound:
            failed.append(field)
        if direction == 'max' and measured > bound:
            failed.append(field)
    return tuple(failed)
