from collections import Counter

from .contracts import TextileIntakeScreening
from .conditions import check_station_eligibility 


def visible_textile_intakes(station_edition, station_query):
    allowed, station_blocked = [], Counter()
    for textile_intake in station_edition.textile_intake_records:
        open_station_transaction = station_edition.authority.get(textile_intake['id'])
        if station_edition.station_edition_id != station_edition.station_head_version and (open_station_transaction is None or not check_station_eligibility(open_station_transaction, station_query, station_edition.live_settings).usable):
            station_blocked['current-fulfillment-unavailable'] += 1
            continue
        allowed.append(textile_intake)
    return tuple(allowed), dict(station_blocked)


def review_station_match(station_match, station_query, station_rules):
    return check_station_eligibility(station_match.textile_intake, station_query, station_rules)


def screen_textile_intakes(station_matches, station_query, station_rules):
    station_rejections = Counter()
    station_eligible_pool = []
    for station_match in station_matches:
        station_verdict = review_station_match(station_match, station_query, station_rules)
        if station_verdict.usable:
            station_eligible_pool.append(station_match.enrich(recommend_clearance_quantity=station_verdict.quantity, checks=station_verdict.details))
        else:
            station_rejections[station_verdict.code] += 1
    return TextileIntakeScreening(tuple(station_eligible_pool), dict(station_rejections))


def station_eligibility_summary(station_result):
    return {'eligible': len(station_result.station_eligible), 'excluded': sum(station_result.station_rejections.values()),
            'reason_codes': tuple(sorted(station_result.station_rejections))}
