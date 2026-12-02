from tests.fixtures_local import CatalogCase
from textile_drop.collection_capacity.conditions import check_station_eligibility


class TestEligibility(CatalogCase):

    def evaluate_station(self, station_record=None, **station_changes):
        return check_station_eligibility(self.station_record() if station_record is None else station_record, self.parse_station_query(**station_changes), self.station_edition.station_rules)

    def test_effective_window_uses_exclusive_end(self):
        end = self.station_record()['textile_intake_live_until']
        self.assertEqual(self.evaluate_station(station_as_of=end).code, 'outside-effective-window')

    def test_missing_operational_state_never_defaults_open(self):
        broken = dict(self.station_record())
        del broken['intake_state']
        self.assertEqual(self.evaluate_station(broken).code, 'malformed-state')

    def test_malformed_dates_are_masked_independently(self):
        # TRAP-44: The broken record cannot poison or pass the eligible set.
        station_match = self.station_record() | {'textile_intake_live_from': 'late'}
        self.assertEqual(self.evaluate_station(station_match).code, 'malformed-integer')
        self.assertTrue(self.evaluate_station().usable)

    def test_unexpected_area_does_not_pass(self):
        notice = self.station_record() | {'area': 'unserved'}
        self.assertEqual(self.evaluate_station(notice).code, 'out-of-area')

    def test_operator_hold_expires_at_upper_boundary(self):
        station_active = {'code': 'close-for-review', 'from': self.station_as_of-1, 'until': self.station_as_of+50}
        item = self.station_record() | {'textile_intake_holds': [station_active]}
        self.assertEqual(self.evaluate_station(item).code, 'operator-hold')
        self.assertTrue(self.evaluate_station(item, station_as_of=self.station_as_of+50).usable)

    def test_missing_required_clearance_is_visible_as_a_hold(self):
        station_query_value = self.parse_station_query()
        rule = self.station_edition.station_rules | {'clearance_version': 8}
        self.assertEqual(check_station_eligibility(self.station_record(), station_query_value, rule).code, 'clearance-version-unavailable')

    def test_domain_operational_rule(self):
        self.assertEqual(self.evaluate_station(self.station_record() | {'stop_sale': True}).code, 'stop-sale')
