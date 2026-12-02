from math import hypot

from ..contracts import Rejected, finite
from ..textile_fractions.service import parse_station_query
from ..donation_point_reach.service import retrieve_textile_intakes
from ..collection_capacity.service import screen_textile_intakes, visible_textile_intakes
from .contracts import (
    ASSIGNMENT_FIELDS, REASON_CAPACITY, REASON_FRACTION, REASON_STATION_CLOSED,
    UNSCHEDULED_FIELDS, DiversionBatch, DiversionOrder, accepted_fractions,
)


def station_distance(order, station_record):
    x, y = station_record['location']
    return round(hypot(x - order.origin[0], y - order.origin[1]), 2)


def order_request_body(batch: DiversionBatch, order: DiversionOrder):
    options = {'district': batch.area, 'minimum': 0, 'origin': list(order.origin)}
    if batch.pickup_mode is not None:
        options['pickup_mode'] = batch.pickup_mode
    return {
        'query': 'textile drop district:' + batch.area,
        'at': batch.station_as_of,
        'limit': 30,
        'options': options,
    }


def bag_capacity(station_record):
    """站点可用于本批分流的袋位：以发布的 remaining_bag_slots 为准。"""
    value = station_record.get('remaining_bag_slots')
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Rejected('invalid-number', 'remaining_bag_slots must be numeric')
    capacity = finite(value, 'remaining_bag_slots', 0, 140.0)
    return int(capacity)


def eligible_stations(batch, order, station_edition, need_factory):
    """返回该户可去的 (站点行, 步行米) 列表，已经过既有资格流水线和衣类筛选。"""
    need = need_factory(order_request_body(batch, order))
    station_query = parse_station_query(need, station_edition.station_rules)
    visible, _ = visible_textile_intakes(station_edition, station_query)
    pool = retrieve_textile_intakes(station_query, station_edition, visible)
    screened = screen_textile_intakes(pool.station_matches, station_query, station_edition.station_rules)
    choices = []
    for match in screened.station_eligible:
        record = match.textile_intake
        if order.fraction not in accepted_fractions(record):
            continue
        choices.append((record, station_distance(order, record)))
    choices.sort(key=lambda item: (item[1], item[0]['id']))
    return choices


def scarcity_key(order, options_by_order):
    options = options_by_order[order.order_id]
    # 可去站点越少越先派；同宽度时先派大件多袋的，再按稳定标识排序，保证可重复。
    return (len(options), -order.bags, order.order_id)


def plan_diversion(batch, station_edition, need_factory, slot_override=None):
    """稀缺优先的分流：先给只能去少数站点的户留位（如厚被），再派普通衣物户。

    slot_override 携带此前批次已经占用的袋位，使多组同时提交时共享同一站点空位。
    """
    options_by_order, failures = {}, set()
    for order in batch.orders:
        try:
            options_by_order[order.order_id] = eligible_stations(batch, order, station_edition, need_factory)
        except Rejected:
            options_by_order[order.order_id] = []
            failures.add(order.order_id)

    remaining, starting = {}, {}
    for order in batch.orders:
        for record, _ in options_by_order[order.order_id]:
            capacity = slot_override.get(record['id'], bag_capacity(record)) if slot_override else bag_capacity(record)
            remaining.setdefault(record['id'], capacity)
            starting.setdefault(record['id'], capacity)

    assignments, unscheduled = [], []
    ordered = sorted(batch.orders, key=lambda item: scarcity_key(item, options_by_order))
    for order in ordered:
        options = options_by_order[order.order_id]
        if not options:
            reason = REASON_STATION_CLOSED if order.order_id in failures else REASON_FRACTION
            unscheduled.append(unscheduled_row(order, reason))
            continue
        placed = False
        for record, walk_m in options:
            if remaining[record['id']] >= order.bags:
                remaining[record['id']] -= order.bags
                assignments.append(assignment_row(order, record, walk_m, remaining[record['id']]))
                placed = True
                break
        if not placed:
            unscheduled.append(unscheduled_row(order, REASON_CAPACITY))

    assignments.sort(key=lambda row: (row['order_id'], row['donation_station']))
    unscheduled.sort(key=lambda row: row['order_id'])
    station_loads = [
        {'donation_station': station_id,
         'bags_reserved': starting[station_id] - left,
         'remaining_bag_slots': left}
        for station_id, left in sorted(remaining.items())
    ]
    return {
        'assignments': [project(row, ASSIGNMENT_FIELDS) for row in assignments],
        'unscheduled': [project(row, UNSCHEDULED_FIELDS) for row in unscheduled],
        'station_loads': station_loads,
    }


def nearest_first_diversion(batch, station_edition, need_factory):
    """朴素就近贪心：用于对照说明稀缺户（厚被）为何需要留位保护。"""
    remaining = {}
    assignments, unscheduled = [], []
    for order in batch.orders:
        try:
            options = eligible_stations(batch, order, station_edition, need_factory)
            failure = False
        except Rejected:
            options, failure = [], True
        for record, _ in options:
            remaining.setdefault(record['id'], bag_capacity(record))
        placed = False
        for record, walk_m in options:
            if remaining[record['id']] >= order.bags:
                remaining[record['id']] -= order.bags
                assignments.append(assignment_row(order, record, walk_m, remaining[record['id']]))
                placed = True
                break
        if not placed:
            reason = REASON_STATION_CLOSED if failure else (REASON_FRACTION if not options else REASON_CAPACITY)
            unscheduled.append(unscheduled_row(order, reason))
    assignments.sort(key=lambda row: (row['order_id'], row['donation_station']))
    unscheduled.sort(key=lambda row: row['order_id'])
    return {'assignments': [project(row, ASSIGNMENT_FIELDS) for row in assignments],
            'unscheduled': [project(row, UNSCHEDULED_FIELDS) for row in unscheduled]}


def assignment_row(order, record, walk_m, remaining_after):
    return {
        'order_id': order.order_id,
        'household': order.household,
        'fraction': order.fraction,
        'bags': order.bags,
        'donation_station': record['id'],
        'dropoff_name': record['dropoff_name'],
        'walk_m': walk_m,
        'remaining_after': remaining_after,
        'row_version': record['_revision'],
    }


def unscheduled_row(order, reason):
    return {
        'order_id': order.order_id,
        'household': order.household,
        'fraction': order.fraction,
        'bags': order.bags,
        'reason': reason,
    }


def project(row, fields):
    return {field: row[field] for field in fields}
