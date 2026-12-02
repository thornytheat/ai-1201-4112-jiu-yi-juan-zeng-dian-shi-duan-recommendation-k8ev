from tests.fixtures_local import CatalogCase
from dataclasses import replace
from textile_drop.contracts import Rejected
from textile_drop.donation_point_reach.service import index_textile_intake, retrieve_textile_intakes
from textile_drop.collection_capacity.service import visible_textile_intakes


class TestRetrieval(CatalogCase):

    def gathered(self, **station_changes):
        plan = self.parse_station_query(**station_changes)
        return retrieve_textile_intakes(plan, self.station_edition, visible_textile_intakes(self.station_edition, plan)[0]).station_matches

    def test_query_returns_candidates_with_recall_channels(self):
        station_matches = self.gathered()
        self.assertTrue(station_matches)
        self.assertTrue(all(station_option.station_channels for station_option in station_matches))

    def test_permuting_visible_records_keeps_same_order(self):
        # TRAP-53: Result order must be invariant to source batch order.
        plan = self.parse_station_query()
        station_visible = visible_textile_intakes(self.station_edition, plan)[0]
        normal = retrieve_textile_intakes(plan, self.station_edition, station_visible)
        permuted = retrieve_textile_intakes(plan, self.station_edition, station_visible[::-1])
        self.assertEqual([(station_match.key, station_match.station_score) for station_match in normal.station_matches], [(station_match.key, station_match.station_score) for station_match in permuted.station_matches])

    def test_index_drops_invalid_index_fields_but_keeps_other_terms(self):
        source = self.first | {'textile_intake_terms': ['Abert', None, 13], 'text': 'Abert'}
        self.assertEqual(index_textile_intake(source)['abert'], 2)

    def test_out_of_catalog_supply_source_is_rejected(self):
        with self.assertRaises(Rejected) as fault:
            self.gathered(options={'donation_stream_filter': ['not-on-register']})
        self.assertEqual(fault.exception.code, 'unregistered-station-origin')

    def test_invalid_recall_capacity_cannot_silently_hide_candidates(self):
        instructions = self.parse_station_query()
        invalid = replace(self.station_edition, station_rules=self.station_edition.station_rules | {'recall_limit': 0})
        with self.assertRaises(Rejected):
            retrieve_textile_intakes(instructions, invalid, visible_textile_intakes(self.station_edition, instructions)[0])

    def test_query_with_no_hits_has_no_arbitrary_fallback_candidate(self):
        self.assertFalse(self.gathered(station_query_value='cobaltbramble'))

    def test_geography_radius_is_a_hard_boundary(self):
        self.assertFalse(self.gathered(options={'origin': [50_000, 50_000], 'radius': 40}))
