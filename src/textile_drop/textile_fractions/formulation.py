import re
import unicodedata

from ..contracts import Rejected, words
from .contracts import Token

_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f]+|[-’'./][^\W_]+)*", re.UNICODE)


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def lex(text):
    return tuple(Token(fold(match.group()), match.start(), match.end())
                 for match in _WORD.finditer(text))


def station_tokens(text):
    return tuple(station_token.text for station_token in lex(text))


def station_span(tokens, original, selected, replacement):
    left, right = tokens[0].start, tokens[-1].end
    return {'span': [left, right], 'before': original[left:right],
            'after': ' '.join(replacement), 'rule': selected}


def dictionary(station_rules):
    entries = station_rules.get('donation_drop_need_aliases', {})
    if not isinstance(entries, dict) or len(entries) > 1000:
        raise Rejected('invalid-dictionary', 'aliases must be a bounded map')
    station_cleaned_aliases = {}
    for source, station_target in entries.items():
        if not isinstance(station_target, str) or len(source) > 120 or len(station_target) > 120:
            raise Rejected('invalid-dictionary', 'each alias and expansion must be short text')
        original, replacement = station_tokens(source), station_tokens(station_target)
        if not original or not replacement or (original in station_cleaned_aliases and station_cleaned_aliases[original] != replacement):
            raise Rejected('invalid-dictionary', 'normalized alias keys must be nonempty and unambiguous')
        if any(any(ch.isdigit() for ch in word) for word in original) and not set(original) <= set(replacement):
            raise Rejected('protected-model-code', 'numeric identifiers must be preserved by alias expansion')
        station_cleaned_aliases[original] = replacement
    return station_cleaned_aliases


def expand(text, station_dictionary):
    tokens = lex(text)
    station_terms = tuple(station_token.text for station_token in tokens)
    station_maximum_terms = max(map(len, station_dictionary), default=0)
    station_result, station_changes = [], []
    offset = 0
    while offset < len(tokens):
        for station_width in range(min(station_maximum_terms, len(tokens) - offset), 0, -1):
            phrase = station_terms[offset:offset + station_width]
            if phrase in station_dictionary:
                expansion = station_dictionary[phrase]
                station_result.extend(expansion)
                station_changes.append(station_span(tokens[offset:offset + station_width], text, 'published-alias', expansion))
                offset += station_width
                break
        else:
            station_result.append(station_terms[offset])
            offset += 1
    return tuple(station_result), station_changes


def exact_limits(text, station_terms, markers):
    tokens = lex(text)
    query_model = {station_token.text for station_token in tokens if any(char.isdigit() for char in station_token.text)}
    if not query_model <= set(station_terms):
        raise Rejected('model-not-preserved', 'query rewriting lost a model identifier')
    groups = {fold(value) for value in markers}
    if groups and len(query_model & groups) > 1:
        raise Rejected('ambiguous-model', 'choose a single requested model')
    return query_model


from .contracts import AREA


def apply(station_draft, donation_drop_need, station_rules):
    marker = re.compile(r'(?<!\S)' + re.escape(AREA) + r':(?:"([^"]+)"|([^\s"]+))', re.I)
    station_matches_in_scope = list(marker.finditer(station_draft.text))
    areas = {fold(match[1] or match[2]).strip() for match in station_matches_in_scope}
    if len(areas) > 1 or (AREA in donation_drop_need.options and areas - {station_draft.station_area}):
        raise Rejected('conflicting-area', f'{AREA} values disagree')
    blanked = list(station_draft.text)
    for match in station_matches_in_scope:
        blanked[match.start():match.end()] = ' ' * len(match.group())
    if areas:
        station_draft.station_area = areas.pop()
    station_draft.station_terms, station_draft.station_changes = expand(''.join(blanked), dictionary(station_rules))
    leftovers = AREA + ':'
    if re.search(r'(?<!\S)' + re.escape(leftovers), ''.join(blanked), re.I):
        raise Rejected('invalid-facet', f'{AREA} requires a value')
    predicates = donation_drop_need.options.get('donation_drop_need_additional_terms', [])
    for word in words(predicates, 'donation_drop_need_additional_terms'):
        added = station_tokens(word)
        if len(added) != 1:
            raise Rejected('compound-include-term', 'each include_terms item must name one term')
        station_draft.station_terms += added
