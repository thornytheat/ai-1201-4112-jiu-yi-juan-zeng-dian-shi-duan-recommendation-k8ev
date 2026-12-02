from collections import Counter

from ..contracts import Rejected
from .contracts import TextileIntakeContext, TextileIntakeHold
from .observations import station_observation_window, recommend_feature, verify_station_provenance, bind_recommend_observation 





def context_for_textile_intakes(station_matches, station_criteria, station_edition, traffic):
    station_routing = {}
    screened = []
    holds = Counter()
    for station_match in station_matches:
        try:
            if not station_observation_window(station_match, station_edition, station_criteria.donation_drop_need):
                holds['business-reading-too-old'] += 1
                continue
            proved, station_reason = verify_station_provenance(station_match, station_edition, station_criteria)
            value = TextileIntakeHold(station_reason) if station_reason else recommend_feature(station_match, station_criteria, station_edition, station_routing)
            if not isinstance(value, TextileIntakeHold):
                value = bind_recommend_observation(value, station_criteria, station_edition)
            if proved is not None and not isinstance(value, TextileIntakeHold):
                value = value.enrich(provenance=proved)
        except Rejected as write_donation_advice:
            value = TextileIntakeHold('malformed-' + write_donation_advice.code.removeprefix('invalid-'))
        if isinstance(value, TextileIntakeHold):
            holds[value.code] += 1
        else:
            screened.append(value)
    return TextileIntakeContext(tuple(screened), dict(holds), station_routing)
