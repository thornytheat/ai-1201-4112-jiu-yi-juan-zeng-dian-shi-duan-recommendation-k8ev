from dataclasses import replace
from pathlib import Path

from .contracts import DonationDropNeed, decode
from .dropoff_revisions.service import TextileIntakeRegister
from .textile_fractions.service import parse_station_query, review_recommend_dictionary
from .donation_point_reach.service import index_textile_intake, retrieve_textile_intakes
from .collection_capacity.service import screen_textile_intakes, visible_textile_intakes 
from .visit_observations.service import context_for_textile_intakes 
from .detour_order.service import order_station_matches
from .donation_advice.service import write_donation_advice
from .diversion_plan.service import DiversionDesk

TITLE = '旧衣捐赠点时段推荐'
PACKAGE = 'textile_drop'
STATION_LOOKUP = '/api/textiles/dropoffs'
DIVERSION_LOOKUP = '/api/textiles/diversions'
STATION_EXPOSURE_ENABLED = False


class TextileIntakeDesk:
    def __init__(self, path):
        self.station_registry = TextileIntakeRegister(path, index_textile_intake, retire_textile_intake_withdrawals=False, validate=check_station_publication)
        self.diversion_desk = DiversionDesk(self.station_registry, index_textile_intake)

    def health(self):
        station_edition_id = self.station_registry.current_station()
        return {'service': PACKAGE, 'status': 'ready' if station_edition_id else 'waiting-for-catalog', 'release': station_edition_id}

    def seed(self, path):
        bundle = decode(Path(path).read_text(encoding='utf-8'))
        return self.station_registry.publish(bundle['initial'])

    def search(self, station_request_body, actor):
        donation_drop_need = DonationDropNeed.from_body(station_request_body, actor)

        def evaluate_station(station_edition, traffic, prior_station_receipt):
            station_query = parse_station_query(donation_drop_need, station_edition.station_rules)

            station_visible, station_exclusions = visible_textile_intakes(station_edition, station_query)
            pool = retrieve_textile_intakes(station_query, station_edition, station_visible)
            station_eligible_pool = screen_textile_intakes(pool.station_matches, station_query, station_edition.station_rules)
            if station_exclusions:
                station_eligible_pool = replace(station_eligible_pool, station_rejections=station_eligible_pool.station_rejections | station_exclusions)
            contextual = context_for_textile_intakes(station_eligible_pool.station_eligible, station_query, station_edition, traffic)
            selected = order_station_matches(contextual, station_query, station_edition.station_rules)
            return write_donation_advice(station_edition, station_query, pool, station_eligible_pool, contextual, selected)

        return self.station_registry.decide(donation_drop_need, station_request_body, evaluate_station)

    def divert(self, batch_body, actor):
        return self.diversion_desk.issue(batch_body, actor)


def check_station_publication(station_rules):
    review_recommend_dictionary(station_rules)
