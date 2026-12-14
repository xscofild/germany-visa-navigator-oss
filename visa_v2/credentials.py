"""Keep evidence and review decisions attached to a qualification, not to a global field name."""

import hashlib
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher


FIELDS = {'education_type', 'qualification_name', 'field_of_study', 'institution', 'graduate_date',
          'training_duration_years', 'study_period', 'study_country', 'ects_credits'}
LEVELS = {
    'bachelor': r'\bbachelor\b|\bb\.?\s?sc\b|\bb\.\s?a\b|\bb\.?\s?eng\b|\bбакалавр\w*\b|\blisans\b',
    'master': r'\bmaster\b|\bm\.?\s?sc\b|\bm\.\s?a\b|\bмагистр\w*\b|\byüksek lisans\b',
    'doctorate': r'\b(?:doctoral|doctorate|ph\.?\s?d|doktor\w*|доктор\w*)\b',
}
ORGANISATION_WORDS = set('the and of for der die das und für von de la et university universität universite '
                         'academy akademie state staatliche institute institut institution college school '
                         'университет академия государственный'.split())
TITLE_WORDS = ORGANISATION_WORDS | set('certificate zertifikat diploma diplom course kurs training qualification programme program '
                                      'сертификат диплом курс обучение professional vocational'.split())


def key_text(value: str) -> str:
    folded = unicodedata.normalize('NFKD', value.casefold())
    return ' '.join(re.findall(r'[^\W_]+', ''.join(ch for ch in folded if not unicodedata.combining(ch))))


def level(title: str) -> str | None:
    for name in ('doctorate', 'master', 'bachelor'):
        if re.search(LEVELS[name], title.casefold()):
            return name
    return None


def provider_keys(value: str) -> tuple[set[str], set[str]]:
    words = key_text(value).split()
    meaningful = {word for word in words if word not in ORGANISATION_WORDS and len(word) > 3}
    abbreviations = {token.casefold() for token in re.findall(r'\b[A-ZА-Я]{3,8}\b', value)}
    if len(words) >= 3:
        abbreviations.add(''.join(word[0] for word in words if word not in {'the', 'of', 'and', 'for', 'der', 'und', 'für'}))
    if len(words) == 1 and 3 <= len(words[0]) <= 8:
        abbreviations.add(words[0])
    return meaningful, abbreviations


def same_provider(first: str, second: str) -> bool:
    if not first or not second:
        return False
    if key_text(first) == key_text(second):
        return True
    words_a, short_a = provider_keys(first)
    words_b, short_b = provider_keys(second)
    if short_a & short_b:
        return True
    matches = sum(any(a == b or (min(len(a), len(b)) >= 6 and SequenceMatcher(None, a, b).ratio() >= .78)
                      for b in words_b) for a in words_a)
    return matches >= 2


def values(record, key):
    return [field['value'] for field in record['fields'] if field['key'] == key]


def date_anchor(record):
    dates = values(record, 'graduate_date')
    timelines = values(record, 'study_period')
    return dates[0] if dates else timelines[0].split('/')[1] if timelines else ''


def same_title(first, second) -> bool:
    titles_a = values(first, 'field_of_study') + values(first, 'qualification_name')
    titles_b = values(second, 'field_of_study') + values(second, 'qualification_name')
    return any(key_text(a) == key_text(b) for a in titles_a for b in titles_b)


def course_title(value: str) -> str:
    words = key_text(value).split()
    labels = {'course', 'kurs', 'курс', 'certificate', 'zertifikat', 'сертификат'}
    while words and words[0] in labels:
        words.pop(0)
    while words and words[-1] in labels:
        words.pop()
    return ' '.join(words)


def shared_subject(first, second) -> bool:
    words = []
    for record in (first, second):
        values_ = values(record, 'qualification_name') + values(record, 'field_of_study')
        words.append({word for text in values_ for word in key_text(text).split()
                      if word not in TITLE_WORDS and (len(word) >= 4 or word in {'qa', 'it'})})
    common = sum(any(a == b or (min(len(a), len(b)) >= 6 and SequenceMatcher(None, a, b).ratio() >= .78)
                     for b in words[1]) for a in words[0])
    return common >= 2


def same_credential(first, second) -> bool:
    categories = {first['category'], second['category']}
    if 'incomplete' in categories and len(categories) > 1:
        return False
    if len(categories) > 1 and 'education' not in categories:
        return False
    levels = [{level(item) for item in values(record, 'qualification_name')} - {None} for record in (first, second)]
    if all(levels) and levels[0].isdisjoint(levels[1]):
        return False
    provider = any(same_provider(a, b) for a in values(first, 'institution') for b in values(second, 'institution'))
    date_a, date_b = date_anchor(first), date_anchor(second)
    same_year = bool(date_a and date_b and date_a[:4] == date_b[:4])
    exact_title = same_title(first, second)
    periods = [set(values(record, 'study_period')) for record in (first, second)]
    same_period = bool(periods[0] & periods[1])
    precise_date = min(len(date_a), len(date_b)) >= 7 and (date_a.startswith(date_b) or date_b.startswith(date_a))
    if len(categories) > 1:
        # A generic document title adds evidence to a named program only when the provider and study match.
        return provider and (same_period or (not date_a or not date_b or same_year) and (exact_title or shared_subject(first, second)))
    if categories == {'course'}:
        titles = [{name for value in values(record, 'qualification_name') if (name := course_title(value))}
                  for record in (first, second)]
        return provider and bool(titles[0] & titles[1]) and (same_period or not date_a or not date_b or same_year)
    if first['document_id'] == second['document_id']:
        return provider and exact_title and (same_period or date_a == date_b)
    if first['official'] and second['official']:
        return provider and ((exact_title and (not date_a or not date_b or same_year))
                             or (precise_date and bool(levels[0] & levels[1])))
    if first['category'] == 'academic':
        return ((provider and exact_title and (not date_a or not date_b or same_year))
                or (same_year and not all(periods) and (provider or (bool(levels[0] & levels[1]) and exact_title)))
                or (same_period and provider))
    return provider and (same_period or (exact_title and (not date_a or not date_b or same_year)))


def merge_credentials(observations, decisions, labels, evidence):
    """Group only unambiguous matches. Never join two existing credentials through a weak third match."""
    clusters = []
    for row in sorted(observations, key=lambda item: (not item['official'], item['document_id'])):
        matches = [cluster for cluster in clusters if all(same_credential(row, member) for member in cluster)]
        if len(matches) == 1:
            matches[0].append(row)
        else:
            clusters.append([row])
    entries, conflicts = [], []
    for cluster in clusters:
        category = next((row['category'] for row in cluster if row['category'] != 'education'), 'education')
        ids = [row['id'] for row in cluster]
        identity = ids[0]
        choices = {decisions[identifier] for identifier in ids if decisions.get(identifier) in {'confirmed', 'rejected'}}
        status = decisions.get(identity, next(iter(choices)) if len(choices) == 1 else 'pending')
        fields = defaultdict(list)
        sources = []
        for row in cluster:
            for item in row['fields']:
                key, value = item['key'], item['value']
                source = evidence(row['document_id'], row['name'], item)
                if source not in sources:
                    sources.append(source)
                if value not in [part[0] for part in fields[key]]:
                    fields[key].append((value, row['official']))
        chosen, basis = {}, {}
        for key, variants in fields.items():
            preferred = [value for value, official in variants if official] or [value for value, _ in variants]
            if key == 'graduate_date':
                most_precise = max(preferred, key=len)
                if any(not most_precise.startswith(value) for value in preferred):
                    conflicts.append({'key': key, 'label': labels[key], 'candidate_ids': [identity]})
                    continue
                chosen[key] = most_precise
            elif key in {'training_duration_years', 'ects_credits'} and len(preferred) > 1:
                conflicts.append({'key': key, 'label': labels[key], 'candidate_ids': [identity]})
            else:
                chosen[key] = preferred[0]
            if key in chosen:
                basis[key] = 'record' if any(value == chosen[key] and official for value, official in variants) else 'claim'
        if category in {'academic', 'vocational'}:
            chosen['education_type'] = category
            basis['education_type'] = 'record' if any(row['official'] and row['category'] == category for row in cluster) else 'claim'
        else:
            chosen.pop('education_type', None)
            basis.pop('education_type', None)
        entries.append({'id': identity, 'category': category, 'status': status,
                        'label': chosen.get('qualification_name') or chosen.get('institution') or 'Квалификация',
                        'fields': chosen, 'field_basis': basis, 'evidence': sources,
                        'formally_documented': any(row['official'] and row['category'] == category for row in cluster)})
    return entries, conflicts


def observation_id(document_id, category, fields):
    values_by_key = {item['key']: item['value'] for item in fields}
    identity = '|'.join(str(part) for part in (document_id, category, values_by_key.get('qualification_name'),
                                              values_by_key.get('institution'), values_by_key.get('study_period')))
    return hashlib.sha256(identity.encode()).hexdigest()[:24]
