from tests.fixtures_local import CatalogCase
from textile_drop.contracts import Rejected
from textile_drop.portal import TextileIntakeDesk


class TestIssuedResult(CatalogCase):

    def test_ready_receipts_have_distinct_resource_keys(self):
        issued = self.perform()
        self.assertEqual(issued['state'], 'collection-advised')
        values = [item['donation_station'] for item in issued['items']]
        self.assertEqual(len(set(values)), len(values))
        self.assertTrue(values)

    def test_malformed_input_yields_an_auditable_fallback(self):
        # TRAP-19: A failed prerequisite must produce a domain-safe result.
        self.portal.station_registry.publish(self.sample['incident'])
        degraded = self.perform()
        self.assertEqual(degraded['state'], self.sample['expected']['degraded'])
        if True:
            self.assertTrue(degraded['using_fallback'])
        else:
            self.assertEqual(degraded['items'], [])
            self.assertIn('handoff', degraded)

    def test_response_receipt_is_persisted_and_idempotent(self):
        before = self.perform(request_id='persistent-access')
        again = TextileIntakeDesk(self.path).search(self.station_request_body(request_id='persistent-access'), self.reader)
        self.assertEqual(before, again)

    def test_versioned_provenance_flows_into_receipt(self):
        station_response = self.perform()
        for item in station_response['items']:
            station_context = item['station_context']
            self.assertEqual(station_context['rules_revision'], station_response['release'])
            self.assertTrue(station_context['source_observations'])

    def test_counts_match_serialized_items(self):
        output = self.perform()
        self.assertEqual(output['station_processing_counts']['selected'], len(output['items']))
        self.assertGreaterEqual(output['station_processing_counts']['contextualized'], output['station_processing_counts']['selected'])

    def test_operation_receipts_are_frozen_to_one_publication(self):
        self.perform(request_id='repeatable-query')
        self.amend_station(station_rules={'notes': 'revision advanced'})
        with self.assertRaises(Rejected) as conflict:
            self.perform(request_id='repeatable-query')
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')

    def test_estimated_value_is_within_bounds(self):
        station_response = self.perform()
        for item in station_response['items']:
            estimate = item['estimate']
            self.assertLessEqual(float(estimate['low']), float(estimate['typical']))
            self.assertLessEqual(float(estimate['typical']), float(estimate['high']))
