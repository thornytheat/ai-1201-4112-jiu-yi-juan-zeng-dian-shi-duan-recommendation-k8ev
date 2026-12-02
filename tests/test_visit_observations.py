from tests.fixtures_local import CatalogCase
from dataclasses import replace
from textile_drop.contracts import TextileIntakeMatch, Rejected
from textile_drop.visit_observations.observations import recommend_feature, verify_station_provenance, bind_recommend_observation


class TestOperationalSignals(CatalogCase):

    def run_feature(self, textile_intake=None, station_signals=None, **options):
        original = self.station_record() if textile_intake is None else textile_intake
        return recommend_feature(TextileIntakeMatch(original, 1.0, ('text',), station_signals or {}), self.parse_station_query(**options), self.station_edition,
                       {'variant': original.get('variant', 'control'), 'reason': 'assigned'})

    def test_invalid_source_clock_is_excluded(self):
        # TRAP-42: An arrival or observation after the request cannot affect serving.
        station_stamp = {'publisher': 'local-steward', 'recorded_at': self.station_as_of+1, 'batch': 2}
        item = TextileIntakeMatch(self.station_record() | {'recommend_published_signal': station_stamp}, 1.0)
        station_record, station_blocked = verify_station_provenance(item, self.station_edition, self.parse_station_query())
        self.assertIsNone(station_record)
        self.assertEqual(station_blocked, 'signal-provenance-from-future')

    def test_future_business_reading_cannot_inflate_current_measurement(self):
        raw = self.station_record() | {'plan_dropoff_updated_at': self.station_as_of + 50}
        station_selection = bind_recommend_observation(TextileIntakeMatch(raw, 1.0), self.parse_station_query(), self.station_edition)
        self.assertIsNone(station_selection.station_signals['mean_bag_allowance_kg'])

    def test_operational_observation_binds_row_and_rule_versions(self):
        measured = bind_recommend_observation(TextileIntakeMatch(self.station_record(), 1.0), self.parse_station_query(), self.station_edition)
        self.assertEqual(measured.station_signals['textile_intake_evidence'][0]['release'], 1)
        self.assertEqual(measured.station_signals['textile_intake_evidence'][0]['batch'], 'readings-1')
        self.assertIsNotNone(measured.station_signals['mean_bag_allowance_kg'])

    def test_optional_publisher_policy_fails_closed(self):
        policy = replace(self.station_edition, station_rules=self.station_edition.station_rules | {'require_provenance': True})
        _, station_reason = verify_station_provenance(TextileIntakeMatch(self.station_record(), 1.0), policy, self.parse_station_query())
        self.assertEqual(station_reason, 'signal-provenance-missing')

    def test_invalid_numeric_observation_is_rejected(self):
        malformed = self.station_record() | {'remaining_bag_slots': 'broken units'}
        with self.assertRaises(Rejected):
            bind_recommend_observation(TextileIntakeMatch(malformed, 1.0), self.parse_station_query(), self.station_edition)

    def test_old_schema_is_converted_and_future_record_is_ignored(self):
        reading = self.run_feature()
        value = self.station_record()['samples'][0]['value']
        self.assertEqual(reading.station_signals['recommend_observed_value'], value / 2)
        self.assertEqual(reading.station_signals['sample_at'], self.station_as_of-240)
        self.assertIn('future-or-stale-observation', reading.station_signals['feature_issues'])

    def test_unknown_schema_uses_declared_fallback(self):
        saved = self.station_record()['samples'][0] | {'schema': 49}
        station_result = self.run_feature(textile_intake=self.station_record() | {'samples': [saved]})
        self.assertEqual(station_result.station_signals['recommend_observation_mode'], 'catalog-fallback')
        self.assertEqual(station_result.station_signals['recommend_observed_value'], self.station_edition.station_rules['fallback_feature'])
