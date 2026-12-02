from dataclasses import dataclass

from ..contracts import Rejected, finite, identifier, integer, object_value, words

# 已登记的旧衣类别。站点只可声明其中的类别，住户只可投其中的类别。
TEXTILE_FRACTIONS = (
    'thick-bedding',      # 厚被等大件被褥，只有少数站点收
    'everyday-clothing',  # 普通衣物
    'outerwear',          # 外套
    'footwear',           # 鞋类
    'bags',               # 箱包
    'soft-furnishings',   # 布艺软装（窗帘、桌布等）
)

# 站点未显式声明 accepted_textile_fractions 时，按普通旧衣点兜底：
# 厚被、软装都不是默认收件范围，避免把站点不收的衣类派过去。
DEFAULT_ACCEPTED_FRACTIONS = (
    'everyday-clothing',
    'outerwear',
    'footwear',
    'bags',
)

# 分流去向的字段顺序（输出凭据保持稳定）。
ASSIGNMENT_FIELDS = ('order_id', 'household', 'fraction', 'bags',
                     'donation_station', 'dropoff_name', 'walk_m', 'remaining_after')
UNSCHEDULED_FIELDS = ('order_id', 'household', 'fraction', 'bags', 'reason')

# 未排上原因：
# - fraction-not-accepted：当前发布版没有任何站点收这一衣类
# - no-capacity-left：能收的站点空位都被本批订单占满
REASON_FRACTION = 'fraction-not-accepted'
REASON_CAPACITY = 'no-capacity-left'
REASON_STATION_CLOSED = 'no-open-station'


@dataclass(frozen=True)
class DiversionOrder:
    order_id: str
    household: str
    fraction: str
    bags: int
    origin: tuple[float, float]


@dataclass(frozen=True)
class DiversionBatch:
    batch_id: str
    station_as_of: int
    area: str
    pickup_mode: str | None
    orders: tuple[DiversionOrder, ...]

    @classmethod
    def from_body(cls, body):
        data = object_value(body, 'diversion batch')
        unknown = data.keys() - {'batch_id', 'at', 'district', 'pickup_mode', 'orders'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported batch fields: ' + ', '.join(sorted(unknown)))
        batch_id = identifier(data.get('batch_id'), 'batch_id')
        station_as_of = integer(data.get('at'), 'at')
        area = data.get('district', '')
        if not isinstance(area, str) or not area.strip() or len(area.strip()) > 64:
            raise Rejected('invalid-area', 'district must be a short string')
        area = area.strip().casefold()
        pickup_mode = data.get('pickup_mode')
        if pickup_mode is not None and (not isinstance(pickup_mode, str) or not pickup_mode.strip()):
            raise Rejected('invalid-pickup-mode', 'pickup_mode must name a staffed mode')
        raw_orders = data.get('orders', [])
        if not isinstance(raw_orders, list) or not 1 <= len(raw_orders) <= 200:
            raise Rejected('invalid-orders', 'a batch carries between 1 and 200 orders')
        orders, seen = [], set()
        for entry in raw_orders:
            order = parse_order(entry)
            if order.order_id in seen:
                raise Rejected('duplicate-order', 'order_id must be unique within a batch')
            seen.add(order.order_id)
            orders.append(order)
        return cls(batch_id, station_as_of, area,
                   pickup_mode.strip() if isinstance(pickup_mode, str) else None,
                   tuple(orders))


def parse_order(entry):
    if not isinstance(entry, dict):
        raise Rejected('invalid-order', 'each order must be an object')
    unknown = entry.keys() - {'order_id', 'household', 'fraction', 'bags', 'origin'}
    if unknown:
        raise Rejected('unknown-fields', 'unsupported order fields: ' + ', '.join(sorted(unknown)))
    order_id = identifier(entry.get('order_id'), 'order_id')
    household = entry.get('household', order_id)
    if not isinstance(household, str) or not household.strip() or len(household) > 120:
        raise Rejected('invalid-household', 'household must be a short nonblank label')
    fraction = entry.get('fraction', '')
    if not isinstance(fraction, str) or fraction.strip().casefold() not in TEXTILE_FRACTIONS:
        raise Rejected('invalid-fraction',
                       'fraction must be one of: ' + ', '.join(TEXTILE_FRACTIONS))
    bags = integer(entry.get('bags', 1), 'bags', 1, 1000)
    raw_origin = entry.get('origin')
    if not isinstance(raw_origin, (list, tuple)) or len(raw_origin) != 2:
        raise Rejected('invalid-location', 'each order origin needs two local-meter coordinates')
    origin = (finite(raw_origin[0], 'origin x', -100_000, 100_000),
              finite(raw_origin[1], 'origin y', -100_000, 100_000))
    return DiversionOrder(order_id, household.strip(), fraction.strip().casefold(), bags, origin)


def accepted_fractions(station_record):
    """站点当前行版本声明的可收衣类；缺省走普通旧衣点兜底。"""
    declared = station_record.get('accepted_textile_fractions')
    if declared is None:
        return frozenset(DEFAULT_ACCEPTED_FRACTIONS)
    values = words(declared, 'accepted_textile_fractions')
    folded = frozenset(value.casefold() for value in values)
    unknown = folded - frozenset(TEXTILE_FRACTIONS)
    if unknown:
        raise Rejected('invalid-fraction',
                       'station ' + station_record.get('id', '?') + ' declares unknown fractions: '
                       + ', '.join(sorted(unknown)))
    return folded
