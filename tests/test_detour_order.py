from tests.fixtures_local import CatalogCase
from textile_drop.contracts import TextileIntakeMatch
from textile_drop.donation_point_reach.service import retrieve_textile_intakes
from textile_drop.collection_capacity.service import screen_textile_intakes, visible_textile_intakes
from textile_drop.visit_observations.service import context_for_textile_intakes
from textile_drop.detour_order.service import order_station_matches
from textile_drop.visit_observations.contracts import TextileIntakeContext


class TestLiveSelection(CatalogCase):

    def ordered(self, **station_changes):
        instructions = self.parse_station_query(**station_changes)
        station_visible = visible_textile_intakes(self.station_edition, instructions)[0]
        station_matches = retrieve_textile_intakes(instructions, self.station_edition, station_visible)
        station_eligible = screen_textile_intakes(station_matches.station_matches, instructions, self.station_edition.station_rules)
        quoted = context_for_textile_intakes(station_eligible.station_eligible, instructions, self.station_edition, None)
        return order_station_matches(quoted, instructions, self.station_edition.station_rules)

    def test_default_order_is_nonempty_and_unique(self):
        selected = self.ordered()
        self.assertTrue(selected.found)
        self.assertEqual(len(selected.found), len({station_match.key for station_match in selected.found}))

    def test_irrelevant_numeric_outlier_does_not_propagate(self):
        # TRAP-32: Invalid floating-point scores cannot enter ordering or JSON.
        station_matches = TextileIntakeContext((TextileIntakeMatch(self.station_record(), float('nan')),), {})
        station_outcome = order_station_matches(station_matches, self.parse_station_query(), self.station_edition.station_rules)
        self.assertFalse(station_outcome.found)
        self.assertEqual(station_outcome.holds['invalid-relevance'], 1)

    def test_empty_candidates_preserve_route_metadata(self):
        state = TextileIntakeContext((), {}, {'variant': 'control'})
        station_result = order_station_matches(state, self.parse_station_query(), self.station_edition.station_rules)
        self.assertEqual(station_result.route, {'variant': 'control'})
        self.assertFalse(station_result.found)

    def test_request_floor_can_disqualify_results(self):
        state = self.ordered(options={'minimum_relevance': 100_000})
        self.assertFalse(state.found)
        self.assertIn('insufficient-relevance', state.holds)

    def test_output_order_is_stable_across_identical_requests(self):
        original = self.ordered()
        another = self.ordered()
        self.assertEqual([station_match.key for station_match in original.found], [station_match.key for station_match in another.found])

    def test_selected_items_are_traceable_to_scored_candidates(self):
        selected = self.ordered()
        for station_result in selected.found:
            self.assertIsInstance(station_result.station_signals['recommend_priority_score'], float)
            self.assertGreater(station_result.textile_intake['_revision'], 0)

    def test_preference_changes_actual_business_selection(self):
        station_changes = {'minutes_available': 1}
        self.assertIn('visit-travel-budget', self.ordered(options=station_changes).holds)
