import json
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from tests.fixtures_local import CatalogCase
from textile_drop.contracts import TextileIntakeReader, DonationDropNeed, Rejected
from textile_drop.diversion_plan.contracts import DiversionBatch, accepted_fractions
from textile_drop.diversion_plan.planning import nearest_first_diversion, plan_diversion
from textile_drop.server import Credentials, make_server

AMENDMENT = json.loads((Path(__file__).resolve().parents[1] / 'sample_data' / 'diversion_amendment.json').read_text())
SAMPLE_BATCH = json.loads((Path(__file__).resolve().parents[1] / 'sample_data' / 'diversion_batch.json').read_text())


class DiversionCase(CatalogCase):
    def setUp(self):
        super().setUp()
        self.operator = TextileIntakeReader('dispatcher', ('operator',), administrator=True)
        self.portal.station_registry.publish(AMENDMENT)
        self.edition = self.portal.station_registry.station_snapshot()
        self.factory = lambda body: DonationDropNeed.from_body(body, self.operator)

    def batch(self, **changes):
        body = json.loads(json.dumps(SAMPLE_BATCH))
        body.update(changes)
        return body

    def plan(self, body=None):
        batch = DiversionBatch.from_body(body or self.batch())
        return plan_diversion(batch, self.edition, self.factory)


class TestFractionLedger(DiversionCase):
    def test_library_is_the_only_open_thick_bedding_point(self):
        # 周转暂停点虽然登记了厚被，但 stop_sale 使其不可派，实际只有图书亭能收。
        open_records = [record for record in self.edition.textile_intake_records
                        if record.get('stop_sale') is False]
        bedding = [record['id'] for record in open_records
                   if 'thick-bedding' in accepted_fractions(record)]
        self.assertEqual(bedding, ['east-station-library'])

    def test_soft_furnishings_are_not_accepted_anywhere(self):
        self.assertFalse(any('soft-furnishings' in accepted_fractions(record)
                             for record in self.edition.textile_intake_records))

    def test_unknown_fraction_on_station_is_rejected(self):
        record = self.station_record() | {'accepted_textile_fractions': ['not-a-real-fraction']}
        with self.assertRaises(Rejected) as complaint:
            accepted_fractions(record)
        self.assertEqual(complaint.exception.code, 'invalid-fraction')

    def test_default_ledger_never_accepts_thick_bedding(self):
        record = self.station_record()
        record.pop('accepted_textile_fractions', None)
        self.assertNotIn('thick-bedding', accepted_fractions(record))
        self.assertIn('everyday-clothing', accepted_fractions(record))


class TestDiversionPlanning(DiversionCase):
    def test_thick_bedding_keeps_the_library_slot(self):
        plan = self.plan()
        placed = {row['order_id']: row['donation_station'] for row in plan['assignments']}
        self.assertEqual(placed['H1'], 'east-station-library')
        # 普通衣物户被分流到西站和集市，把图书亭袋位留给厚被。
        self.assertEqual(placed['H3'], 'station-west')
        self.assertIn(placed['H4'], {'station-west', 'station-market'})

    def test_unscheduled_household_is_listed_with_reason(self):
        plan = self.plan()
        self.assertEqual(plan['unscheduled'], [
            {'order_id': 'H7', 'household': '四栋 401 吴奶奶', 'fraction': 'soft-furnishings',
             'bags': 1, 'reason': 'fraction-not-accepted'}])

    def test_station_loads_never_exceed_published_slots(self):
        plan = self.plan()
        slots = {record['id']: int(record['remaining_bag_slots'])
                 for record in self.edition.textile_intake_records}
        for load in plan['station_loads']:
            self.assertGreaterEqual(load['remaining_bag_slots'], 0)
            self.assertEqual(load['bags_reserved'] + load['remaining_bag_slots'],
                             slots[load['donation_station']])
        # 图书亭两袋全部占满（厚被 1 + 普通衣物 1）。
        library = next(load for load in plan['station_loads']
                       if load['donation_station'] == 'east-station-library')
        self.assertEqual((library['bags_reserved'], library['remaining_bag_slots']), (2, 0))

    def test_no_station_receives_a_fraction_it_does_not_accept(self):
        plan = self.plan()
        ledger = {record['id']: accepted_fractions(record)
                  for record in self.edition.textile_intake_records}
        for row in plan['assignments']:
            self.assertIn(row['fraction'], ledger[row['donation_station']])

    def test_multi_bag_order_is_rejected_when_no_station_has_room(self):
        body = self.batch(orders=[
            {'order_id': 'B1', 'household': '大户', 'fraction': 'thick-bedding',
             'bags': 3, 'origin': [92, 22]}])
        plan = self.plan(body)
        self.assertEqual(plan['assignments'], [])
        self.assertEqual(plan['unscheduled'][0]['reason'], 'no-capacity-left')

    def test_capacity_reason_is_distinct_from_fraction_reason(self):
        body = self.batch(orders=[
            {'order_id': 'B1', 'household': '被褥大户', 'fraction': 'thick-bedding',
             'bags': 3, 'origin': [92, 22]},
            {'order_id': 'B2', 'household': '软装户', 'fraction': 'soft-furnishings',
             'bags': 1, 'origin': [100, 30]}])
        plan = self.plan(body)
        reasons = {row['order_id']: row['reason'] for row in plan['unscheduled']}
        self.assertEqual(reasons, {'B1': 'no-capacity-left', 'B2': 'fraction-not-accepted'})

    def test_nearest_first_stranding_thick_bedding_is_avoided_by_shipped_planner(self):
        body = self.batch(batch_id='contention-case', orders=[
            {'order_id': 'C1', 'household': '衣物户甲', 'fraction': 'everyday-clothing',
             'bags': 1, 'origin': [95, 25]},
            {'order_id': 'C2', 'household': '衣物户乙', 'fraction': 'everyday-clothing',
             'bags': 1, 'origin': [100, 30]},
            {'order_id': 'Q1', 'household': '厚被户', 'fraction': 'thick-bedding',
             'bags': 1, 'origin': [92, 22]}])
        batch = DiversionBatch.from_body(body)
        naive = nearest_first_diversion(batch, self.edition, self.factory)
        shipped = plan_diversion(batch, self.edition, self.factory)
        self.assertEqual(
            [row['order_id'] for row in naive['unscheduled']], ['Q1'])
        self.assertEqual(naive['unscheduled'][0]['reason'], 'no-capacity-left')
        placed = {row['order_id']: row['donation_station'] for row in shipped['assignments']}
        self.assertEqual(placed['Q1'], 'east-station-library')
        self.assertNotEqual(placed['C2'], 'east-station-library')
        self.assertEqual(shipped['unscheduled'], [])

    def test_planning_is_deterministic_across_input_permutations(self):
        body = self.batch()
        first = self.plan(body)
        shuffled = self.batch(orders=list(reversed(body['orders'])))
        second = self.plan(shuffled)
        self.assertEqual(first['assignments'], second['assignments'])
        self.assertEqual(first['unscheduled'], second['unscheduled'])

    def test_closed_stop_sale_point_never_gets_an_assignment(self):
        plan = self.plan()
        self.assertNotIn('intake-closed',
                         {row['donation_station'] for row in plan['assignments']})


class TestDiversionDesk(DiversionCase):
    def issue(self, body=None):
        return self.portal.divert(body or self.batch(), self.operator)

    def test_retry_returns_the_same_receipt_and_reserves_once(self):
        first = self.issue()
        second = self.issue()
        self.assertEqual(first, second)
        stored = self.portal.station_registry.document
        with stored.locked() as book:
            self.assertEqual(len(book['batches']), 1)

    def test_same_batch_id_with_different_orders_conflicts(self):
        self.issue()
        changed = self.batch(orders=[self.batch()['orders'][0]])
        with self.assertRaises(Rejected) as complaint:
            self.issue(changed)
        self.assertEqual(complaint.exception.status, 409)

    def test_concurrent_retries_share_one_persisted_plan(self):
        body = self.batch()
        with ThreadPoolExecutor(max_workers=4) as workers:
            replies = list(workers.map(lambda _: self.portal.divert(body, self.operator), range(4)))
        self.assertEqual(len({reply['receipt'] for reply in replies}), 1)
        with self.portal.station_registry.document.locked() as book:
            self.assertEqual(len(book['batches']), 1)

    def test_two_batches_share_station_slots(self):
        first = self.issue()
        library_after_first = next(load for load in first['station_loads']
                                   if load['donation_station'] == 'east-station-library')
        self.assertEqual(library_after_first['remaining_bag_slots'], 0)
        # 第二批再派厚被：图书亭空位已被上一批占满，只能无容量未排上。
        follow_up = self.batch(batch_id='evening-community-run-2', orders=[
            {'order_id': 'N1', 'household': '后来的厚被户', 'fraction': 'thick-bedding',
             'bags': 1, 'origin': [92, 22]}])
        second = self.portal.divert(follow_up, self.operator)
        self.assertEqual(second['unscheduled'][0]['reason'], 'no-capacity-left')
        with self.portal.station_registry.document.locked() as book:
            self.assertEqual(set(book['batches']),
                             {'evening-community-run-1', 'evening-community-run-2'})

    def test_two_batches_accumulate_reservations_independently(self):
        first = self.issue()
        west_after_first = next(load for load in first['station_loads']
                                 if load['donation_station'] == 'station-west')
        self.assertEqual(west_after_first['remaining_bag_slots'], 0)
        second_body = self.batch(batch_id='evening-community-run-3', orders=[
            {'order_id': 'M1', 'household': '后来的鞋户', 'fraction': 'footwear',
             'bags': 1, 'origin': [135, 55]}])
        second = self.portal.divert(second_body, self.operator)
        # 西站已被第一批占满，鞋户改去集市。
        self.assertEqual(second['assignments'][0]['donation_station'], 'station-market')

    def test_concurrent_distinct_batches_never_over_reserve_a_station(self):
        bodies = []
        for index in (1, 2):
            bodies.append(self.batch(batch_id=f'parallel-{index}'))
        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(
                lambda body: self.portal.divert(body, self.operator), bodies))
        library = sum(1 for result in results for row in result['assignments']
                      if row['donation_station'] == 'east-station-library')
        self.assertLessEqual(library, 2)
        # 第二批的厚被户因图书亭已被第一批占满而无位可去。
        second = next(result for result in results if result['batch_id'] == 'parallel-2')
        self.assertEqual(second['unscheduled'][0]['reason'], 'no-capacity-left')
        # 跨批继承空位后，载荷对账不得出现负数或超占。
        for result in results:
            for load in result['station_loads']:
                self.assertGreaterEqual(load['remaining_bag_slots'], 0)
                self.assertGreaterEqual(load['bags_reserved'], 0)

    def test_invalid_fraction_is_a_validation_error(self):
        bad = self.batch(orders=[{
            'order_id': 'X1', 'household': '错单', 'fraction': 'mattress',
            'bags': 1, 'origin': [90, 20]}])
        with self.assertRaises(Rejected) as complaint:
            self.issue(bad)
        self.assertEqual(complaint.exception.code, 'invalid-fraction')

    def test_duplicate_order_ids_are_rejected(self):
        orders = self.batch()['orders']
        bad = self.batch(orders=orders + [dict(orders[0])])
        with self.assertRaises(Rejected) as complaint:
            self.issue(bad)
        self.assertEqual(complaint.exception.code, 'duplicate-order')


class TestDiversionHttp(DiversionCase):
    def setUp(self):
        super().setUp()
        authority = Credentials('dispatcher-key', ())
        self.http = make_server(self.portal, credentials=authority)
        thread = Thread(target=self.http.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'

    def call(self, path, data=None, credential=None):
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        if credential:
            headers['Authorization'] = 'Bearer ' + credential
        payload = None if data is None else json.dumps(data).encode()
        request = Request(self.origin + path, data=payload, headers=headers)
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response)

    def test_diversion_route_is_registered_and_operator_protected(self):
        status, routes = self.call('/routes')
        self.assertIn('/api/textiles/diversions', routes['routes']['POST'])
        status, denied = self.call('/api/textiles/diversions', self.batch())
        self.assertEqual((status, denied['error']), (403, 'operator-required'))

    def test_http_retry_is_idempotent(self):
        status, first = self.call('/api/textiles/diversions', self.batch(), 'dispatcher-key')
        self.assertEqual(status, 200)
        status, second = self.call('/api/textiles/diversions', self.batch(), 'dispatcher-key')
        self.assertEqual(first, second)

    def test_malformed_batch_returns_structured_error(self):
        connection = HTTPConnection('127.0.0.1', self.http.server_port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('POST', '/api/textiles/diversions', b'{"batch_id": 1}',
                           headers={'Content-Type': 'application/json',
                                    'Authorization': 'Bearer dispatcher-key'})
        response = connection.getresponse()
        self.assertEqual(response.status, 422)
        self.assertEqual(json.load(response)['error'], 'invalid-identifier')
