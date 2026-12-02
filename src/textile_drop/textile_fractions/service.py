from ..contracts import Rejected
from .contracts import DonationDropNeedQuery, allow_required_terms, read_donation_drop_need, review_areas, start
from .formulation import apply, dictionary


def review_recommend_dictionary(station_rules):
    dictionary(station_rules)
    review_areas(station_rules)
    allow_required_terms(frozenset(), station_rules)


def parse_station_query(donation_drop_need, station_rules):
    station_draft, required = start(donation_drop_need, station_rules)
    apply(station_draft, donation_drop_need, station_rules)
    allowed = review_areas(station_rules)
    allow_required_terms(required, station_rules)
    if station_draft.station_area and allowed and station_draft.station_area not in allowed:
        raise Rejected('unknown-area', f'{station_draft.station_area} is outside published coverage')
    if not station_draft.station_terms and not station_draft.write_donation_advice:
        raise Rejected('empty-terms', 'query contains no searchable terms')
    unique_terms = tuple(dict.fromkeys(station_draft.station_terms))
    if len(unique_terms) > 48:
        raise Rejected('too-many-terms', 'at most 48 distinct search terms are allowed')
    return DonationDropNeedQuery(donation_drop_need, unique_terms, station_draft.station_area, station_draft.station_minimum, required,
                       tuple(station_draft.station_changes), station_draft.endpoints, station_draft.followup, station_draft.write_donation_advice, read_donation_drop_need(donation_drop_need.options))
