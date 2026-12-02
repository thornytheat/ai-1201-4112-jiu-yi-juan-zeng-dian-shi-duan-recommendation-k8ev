from hashlib import sha256

from ..contracts import Rejected, DonationDropNeed, TextileIntakeReader, encode
from ..dropoff_revisions.index_storage import read_station_release
from .contracts import DiversionBatch
from .planning import plan_diversion


def batch_fingerprint(batch: DiversionBatch):
    payload = {
        'at': batch.station_as_of,
        'district': batch.area,
        'pickup_mode': batch.pickup_mode,
        'orders': [
            {'order_id': order.order_id, 'household': order.household, 'fraction': order.fraction,
             'bags': order.bags, 'origin': list(order.origin)}
            for order in batch.orders
        ],
    }
    return sha256(encode(payload).encode()).hexdigest()


class DiversionDesk:
    """分流清单台账：同一批次重试返回同一份单，绝不重复占位。"""

    def __init__(self, registry, tokenizer):
        self.registry = registry
        self.tokenizer = tokenizer

    def issue(self, body, actor: TextileIntakeReader):
        if not actor.administrator:
            raise Rejected('operator-required', 'Issuing a diversion list requires operator access', 403)
        batch = DiversionBatch.from_body(body)
        signature = batch_fingerprint(batch)

        def need_factory(request_body):
            return DonationDropNeed.from_body(request_body, actor)

        with self.registry.document.locked(amend_station=True) as book:
            head = book['head']
            if not head:
                raise Rejected('catalog-empty', 'Initial catalog publication required', 503)
            ledgers = book.setdefault('batches', {})
            saved = ledgers.get(batch.batch_id)
            if saved is not None:
                if saved['principal'] != actor.owner_key:
                    raise Rejected('batch-id-in-use', 'This batch identifier belongs to another caller', 409)
                if saved['stamp'] != signature:
                    raise Rejected('batch-id-in-use',
                                   'The same batch_id was retried with different orders', 409)
                return saved['result']
            edition = read_station_release(book, head, self.tokenizer)
            plan = plan_diversion(batch, edition, need_factory, self.remaining_slots(book))
            result = self.receipt(batch, plan, head)
            ledgers[batch.batch_id] = {'principal': actor.owner_key, 'stamp': signature,
                                       'against': head, 'result': result,
                                       'loads': plan['station_loads']}
            return result

    @staticmethod
    def remaining_slots(book):
        """汇总此前各批次已占用袋位，得到当前各站点的共享空位。"""
        totals = {}
        for ledger in book.get('batches', {}).values():
            for load in ledger['loads']:
                totals[load['donation_station']] = load['remaining_bag_slots']
        return totals

    @staticmethod
    def receipt(batch, plan, release):
        document = {
            'state': 'diversion-planned',
            'batch_id': batch.batch_id,
            'release': release,
            'at': batch.station_as_of,
            'district': batch.area,
            'orders_total': len(batch.orders),
            'assigned_total': len(plan['assignments']),
            'unscheduled_total': len(plan['unscheduled']),
            'assignments': plan['assignments'],
            'unscheduled': plan['unscheduled'],
            'station_loads': plan['station_loads'],
        }
        document['receipt'] = sha256(
            encode({key: value for key, value in document.items() if key != 'receipt'}).encode()
        ).hexdigest()[:24]
        return document
