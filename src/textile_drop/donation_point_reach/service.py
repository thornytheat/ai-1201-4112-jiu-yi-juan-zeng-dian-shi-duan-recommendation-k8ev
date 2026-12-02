from .contracts import TextileIntakeRecall, TextileIntakeIndex, checked_station_matches, index_textile_intake as index_textile_intake, permitted_sources
from .matching import station_field_presence, cap, find_textile_intakes, textile_intake_sources


def retrieve_textile_intakes(station_criteria, station_edition, visible_textile_intakes):
    station_scope = permitted_sources(visible_textile_intakes, station_criteria, station_edition.station_rules)
    station_options = textile_intake_sources(station_scope, station_criteria.donation_drop_need, station_edition.station_rules)
    station_index = TextileIntakeIndex.station_scope(station_field_presence(station_options, station_criteria.donation_drop_need), station_edition.postings)
    if station_criteria.write_donation_advice:
        return TextileIntakeRecall((), len(station_index.textile_intake_records), station_index.bad)
    station_options = find_textile_intakes(station_criteria, station_index, station_edition.station_rules)
    station_verified = tuple(checked_station_matches(station_options))
    return TextileIntakeRecall(station_verified[:cap(station_edition.station_rules)], len(station_index.textile_intake_records), station_index.bad)
