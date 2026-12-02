from ..contracts import Rejected, identifier, integer, object_value
from .contracts import TextileIntakeAmendment, station_fingerprint
from .index_storage import CatalogFile, lookup_station_release, read_station_release


def replay(book, name, digest):
    station_match = book['amendments'].get(name)
    if station_match is None:
        return None
    if station_match['digest'] != digest:
        raise Rejected('operation-id-in-use', 'This operation identifier describes another change', 409)
    return station_match['result']


def require_current(book, proposed):
    if book['head'] != proposed:
        raise Rejected('stale-base', 'Re-read the current version before submitting an amendment', 409)


def record_station_release(book, station_number, parent, station_operation, digest, chapter, measures):
    book['releases'][str(station_number)] = chapter
    book['head'] = station_number
    station_entry = {'revision': station_number, 'parent': parent, **measures}
    book['amendments'][station_operation] = {'digest': digest, 'result': station_entry}
    return station_entry


class TextileIntakeRegister:
    def __init__(self, path, station_tokenizer, *, retire_textile_intake_withdrawals=False, validate=None):
        self.document = CatalogFile(path)
        self.station_term_extractor = station_tokenizer
        self.validate = validate
        self.retire_on_remove = retire_textile_intake_withdrawals

    def current_station(self):
        with self.document.locked() as book:
            return book['head']

    def station_snapshot(self, station_edition_id=None):
        with self.document.locked() as book:
            return read_station_release(book, book['head'] if station_edition_id is None else station_edition_id, self.station_term_extractor)

    def publish(self, station_request_body):
        update = TextileIntakeAmendment.from_body(station_request_body)
        signature = station_fingerprint({'append': station_request_body})
        with self.document.locked(amend_station=True) as book:
            saved = replay(book, update.operation_id, signature)
            if saved is not None:
                return saved
            require_current(book, update.station_version)
            next_station_version = book['head'] + 1
            prior_station_entry = lookup_station_release(book, update.station_version)
            rules = {**prior_station_entry['rules'], **update.station_rules}
            if self.validate is not None:
                self.validate(rules)
            forbidden = set(book['retired'])
            if any(station_record['id'] in forbidden for station_record in update.upserts):
                raise Rejected('record-revoked', 'A retired object identifier cannot be reused', 409)
            overlay = {station_record['id']: dict(station_record, _revision=next_station_version) for station_record in update.upserts}
            changed = {**prior_station_entry['records'], **overlay}
            book['latest'].update(overlay)
            for key in update.withdrawals + update.revocations:
                changed.pop(key, None)
            retired = set(update.revocations)
            if self.retire_on_remove:
                retired.update(update.withdrawals)
            book['retired'] = sorted(forbidden | retired)
            chapter = {'records': changed, 'rules': rules}
            audit = {'upserted': len(overlay), 'withdrawn': len(update.withdrawals), 'retired': len(retired)}
            return record_station_release(book, next_station_version, update.station_version, update.operation_id, signature, chapter, audit)

    def rollback(self, station_request_body):
        update = object_value(station_request_body, 'rollback')
        if set(update) != {'to', 'base', 'operation_id'}:
            raise Rejected('invalid-rollback', 'Specify the live and requested revisions and an operation token')
        station_token = identifier(update['operation_id'], 'operation_id')
        expected_station_version = integer(update['base'], 'base')
        destination = integer(update['to'], 'to', 1)
        signature = station_fingerprint({'restore': update})
        with self.document.locked(amend_station=True) as book:
            prior_station_entry = replay(book, station_token, signature)
            if prior_station_entry is not None:
                return prior_station_entry
            require_current(book, expected_station_version)
            if destination >= expected_station_version:
                raise Rejected('invalid-rollback', 'Destination must be an older published version')
            chapter = lookup_station_release(book, destination)
            return record_station_release(book, expected_station_version + 1, destination, station_token, signature, chapter, {'rollback_from': expected_station_version})

    def decide(self, donation_drop_need, station_request_body, evaluate_station):
        station_stamp = station_fingerprint(station_request_body)
        station_principal = donation_drop_need.actor.owner_key
        with self.document.locked(amend_station=True) as book:
            original = book['receipts'].get(donation_drop_need.station_token)
            station_head_version = book['head']
            if not station_head_version:
                raise Rejected('catalog-empty', 'Initial catalog publication required', 503)
            station_chosen = station_head_version if donation_drop_need.station_edition_id is None else donation_drop_need.station_edition_id
            if original:
                if (original['principal'], original['stamp'], original['against']) != (station_principal, station_stamp, station_head_version):
                    raise Rejected('decision-id-in-use', 'This identifier already belongs to a different decision', 409)
                return original['result']
            prior_station_receipt = book['receipts'].get(donation_drop_need.previous) if donation_drop_need.previous else None
            earlier = prior_station_receipt['result'] if prior_station_receipt and prior_station_receipt['principal'] == station_principal else None
            station_response = evaluate_station(read_station_release(book, station_chosen, self.station_term_extractor), None, earlier)
            book['receipts'][donation_drop_need.station_token] = {'principal': station_principal, 'stamp': station_stamp, 'against': station_head_version, 'result': station_response}
            return station_response
