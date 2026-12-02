from tempfile import TemporaryDirectory
import json
from pathlib import Path
from unittest import TestCase

from textile_drop.contracts import TextileIntakeReader, DonationDropNeed
from textile_drop.portal import TextileIntakeDesk
from textile_drop.textile_fractions.service import parse_station_query

SAMPLE = Path(__file__).resolve().parents[1] / 'sample_data' / 'field_catalog.json'


class CatalogCase(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.state'
        self.portal = TextileIntakeDesk(self.path)
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.request = self.sample['request']
        self.station_as_of = self.request['at']
        self.reader = TextileIntakeReader('default-reader', ('public',))
        self.portal.seed(SAMPLE)
        self.station_edition = self.portal.station_registry.station_snapshot()
        self.first = self.sample['initial']['upsert'][0]

    def station_request_body(self, **station_changes):
        original = dict(self.request)
        for external, internal in (('query', 'station_query_value'), ('at', 'station_as_of'), ('revision', 'station_edition_id')):
            if internal in station_changes:
                station_changes[external] = station_changes.pop(internal)
        if 'options' in station_changes:
            station_changes['options'] = original['options'] | station_changes['options']
        return original | station_changes

    def parse_station_query(self, **station_changes):
        return parse_station_query(DonationDropNeed.from_body(self.station_request_body(**station_changes), self.reader), self.station_edition.station_rules)

    def perform(self, **station_changes):
        return self.portal.search(self.station_request_body(**station_changes), self.reader)

    def amend_station(self, station_edition_id=1, **station_changes):
        if 'station_rules' in station_changes:
            station_changes['settings'] = station_changes.pop('station_rules')
        return self.portal.station_registry.publish({'base': station_edition_id, 'operation_id': f'change-{station_edition_id}'} | station_changes)

    def station_record(self, station_position=0):
        key = self.sample['initial']['upsert'][station_position]['id']
        return next(textile_intake for textile_intake in self.station_edition.textile_intake_records if textile_intake['id'] == key)
