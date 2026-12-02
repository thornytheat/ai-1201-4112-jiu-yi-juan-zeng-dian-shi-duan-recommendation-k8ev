from tests.fixtures_local import CatalogCase
from textile_drop.contracts import Rejected
from textile_drop.portal import TextileIntakeDesk


class TestReleaseLedger(CatalogCase):

    def test_publications_advance_and_retry_is_idempotent(self):
        options = {'settings': {'review_note': 'verified by steward'}}
        once = self.amend_station(**options)
        repeated = self.amend_station(**options)
        self.assertEqual(once, repeated)
        self.assertEqual(self.portal.station_registry.current_station(), 2)

    def test_operation_key_cannot_describe_two_amendments(self):
        self.amend_station(station_rules={'review_note': 'first'})
        with self.assertRaisesRegex(Rejected, r'[Oo]peration|identifier|token'):
            self.amend_station(station_rules={'review_note': 'changed'})

    def test_release_restores_previous_postings(self):
        # TRAP-54: A historical edition must pair records with its own index.
        key = self.first['id']
        cue = 'backdated-phrase'
        self.amend_station(upsert=[self.first | {'textile_intake_terms': [cue]}])
        self.assertIn(key, self.portal.station_registry.station_snapshot().postings[cue])
        self.assertNotIn(cue, self.portal.station_registry.station_snapshot(1).postings)
        restore = self.portal.station_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-postings'})
        self.assertEqual(restore['revision'], 3)
        self.assertNotIn(cue, self.portal.station_registry.station_snapshot().postings)

    def test_permanent_withdrawal_survives_rollback(self):
        key = self.first['id']
        self.amend_station(ban=[key])
        self.portal.station_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-others'})
        self.assertNotIn(key, {textile_intake['id'] for textile_intake in self.portal.station_registry.station_snapshot().textile_intake_records})
        self.assertNotIn(key, {textile_intake['id'] for textile_intake in self.portal.station_registry.station_snapshot(1).textile_intake_records})

    def test_two_writers_cannot_both_advance_same_base(self):
        from concurrent.futures import ThreadPoolExecutor

        def write(name):
            try:
                return self.amend_station(operation_id=name, station_rules={'revision_writer': name})['revision']
            except Rejected as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            station_observed = set(pool.map(write, ('publisher-a', 'publisher-b')))
        self.assertEqual(station_observed, {2, 'stale-base'})

    def test_new_process_recovers_same_release_data(self):
        self.amend_station(station_rules={'verified': True})
        station_window = TextileIntakeDesk(self.path).station_registry.station_snapshot()
        self.assertEqual(station_window.station_edition_id, 2)
        self.assertIs(station_window.station_rules['verified'], True)

    def test_bad_amendment_rolls_back_atomically(self):
        item = self.first | {'textile_intake_terms': ['removed marker']}
        with self.assertRaises(Rejected):
            self.amend_station(upsert=[item], station_rules={'donation_drop_need_aliases': {'part 420': 'no-model'}})
        self.assertEqual(self.portal.station_registry.current_station(), 1)
        self.assertNotIn('removed', self.portal.station_registry.station_snapshot().postings)
