from hashlib import sha256

from ..contracts import encode
from .contracts import DonationAdviceCounts, FALLBACK, READY, SUBJECT_FIELD, verify_station_items
from .receipt import station_release_consistency, format_donation_advice, plan_dropoff_report, document_station_evidence, handoff_note, reconcile_reasons


def write_donation_advice(station_edition, station_query, station_options, screened, station_context, station_selection):
    station_docket = format_donation_advice(station_selection, station_query, station_edition)
    verify_station_items(station_docket.items, SUBJECT_FIELD)
    document_station_evidence(station_docket.items, station_selection.found)
    station_counts = DonationAdviceCounts(station_options.indexed, len(station_options.station_matches), len(screened.station_eligible),
                      len(station_context.station_matches), len(station_docket.items))
    station_response = {'state': READY if station_docket.items else FALLBACK, 'items': station_docket.items,
                'release': station_edition.station_edition_id, 'live_release': station_edition.station_head_version, 'at': station_query.donation_drop_need.station_as_of,
                'request_id': station_query.donation_drop_need.station_token, 'matched_terms': list(station_query.station_terms), 'rewrites': list(station_query.station_changes),
                'station_processing_counts': station_counts.as_dict(), 'reasons': reconcile_reasons(station_options, screened, station_context, station_selection),
                'notes': list(station_selection.notes)} | station_docket.extra | plan_dropoff_report(station_docket, station_selection, station_query, station_edition)
    if station_query.write_donation_advice:
        station_response['notes'].append(station_query.write_donation_advice)
    if not station_docket.items and not station_response['reasons'] and not station_query.write_donation_advice:
        station_response['reasons']['no-match'] = 1
    action = handoff_note(station_edition, station_query, station_docket.items, station_response['reasons'])
    if action:
        station_response['handoff'] = action
    station_response.update(station_release_consistency(station_docket.items, station_edition.station_edition_id))
    station_receipt_body = {field: value for field, value in station_response.items() if field != 'request_id'}
    station_response['receipt'] = sha256(encode(station_receipt_body).encode()).hexdigest()[:24]
    return station_response
