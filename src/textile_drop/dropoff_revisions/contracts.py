from dataclasses import dataclass
from hashlib import sha256

from ..contracts import Rejected, encode, identifier, integer, object_value, words


@dataclass(frozen=True)
class TextileIntakeAmendment:
    station_version: int
    operation_id: str
    upserts: tuple[dict, ...]
    withdrawals: tuple[str, ...]
    revocations: tuple[str, ...]
    station_rules: dict

    @classmethod
    def from_body(cls, station_request_body):
        station_request_body = object_value(station_request_body, 'publication')
        unknown = station_request_body.keys() - {'base', 'operation_id', 'upsert', 'remove', 'ban', 'settings'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported publication fields: ' + ', '.join(sorted(unknown)))
        textile_intake_records = station_request_body.get('upsert', [])
        if not isinstance(textile_intake_records, list) or len(textile_intake_records) > 3000:
            raise Rejected('invalid-rows', 'upsert must be a list of at most 3000 records')
        if any(not isinstance(textile_intake, dict) for textile_intake in textile_intake_records):
            raise Rejected('invalid-rows', 'each row must be an object')
        station_options = tuple(identifier(textile_intake.get('id'), 'id') for textile_intake in textile_intake_records)
        withdrawn = tuple(identifier(key, 'remove') for key in words(station_request_body.get('remove', []), 'remove'))
        banned = tuple(identifier(key, 'ban') for key in words(station_request_body.get('ban', []), 'ban'))
        all_ids = (*station_options, *withdrawn, *banned)
        if len(all_ids) != len(set(all_ids)):
            raise Rejected('overlapping-publication', 'an identifier may appear only once in an amendment')
        station_rules = object_value(station_request_body.get('settings', {}), 'settings')
        if not all_ids and not station_rules:
            raise Rejected('empty-publication', 'an amendment requires at least one change')
        if any(key.startswith('_') for key in station_rules):
            raise Rejected('invalid-settings', 'internal settings are reserved')
        for textile_intake in textile_intake_records:
            if any(key.startswith('_') for key in textile_intake):
                raise Rejected('invalid-rows', 'internal row fields are reserved')
        return cls(integer(station_request_body.get('base'), 'base'), identifier(station_request_body.get('operation_id'), 'operation_id'),
                   tuple(textile_intake_records), withdrawn, banned, station_rules)


def station_fingerprint(value):
    return sha256(encode(value).encode()).hexdigest()
