"""Deduplication, provenance-preserving event grouping, and digest selection."""

import re
import unicodedata
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from .models import News
from .verification import _AVAILABLE, _QUALIFIER

_TOKENS = re.compile(r'[a-z]+|\d+(?:\.\d+)*|[\u3400-\u9fff]')
_NUMBER = re.compile(r'\d+(?:\.\d+)*')
_OWN_REPORTING = re.compile(r'\b(?:we independently (?:confirmed|verified)|we verified independently)\b|通过独立核实', re.I)


def title_key(title: str) -> tuple[str, ...]:
    return tuple(_TOKENS.findall(unicodedata.normalize('NFKC', title).casefold()))


def same_event(left: News, right: News) -> bool:
    if {e.article_id for e in left.evidence} & {e.article_id for e in right.evidence}:
        return True
    if abs(left.published_at - right.published_at) > timedelta(days=7):
        return False
    a, b = title_key(left.title), title_key(right.title)
    if not a or not b:
        return False
    if a == b:
        return len(a) >= 3
    if len(a) < 7 or len(b) < 7 or left.category != right.category:
        return False
    if {word for word in a if _NUMBER.fullmatch(word)} != {word for word in b if _NUMBER.fullmatch(word)}:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.88


def merge_events(existing: list[News], incoming: list[News]) -> list[News]:
    events = {item.event_id: item for item in existing}
    for item in sorted(incoming, key=lambda article: (article.published_at, article.event_id)):
        old = events.get(item.event_id) or next((entry for entry in events.values() if same_event(entry, item)), None)
        if old is None:
            events[item.event_id] = item
            continue
        events[old.event_id] = merge_news(old, item)
    return sorted(events.values(), key=lambda item: item.published_at, reverse=True)


def merge_news(old: News, new: News) -> News:
    evidence = {item.evidence_id: item for item in old.evidence}
    # Keep the first retrieval record when the cited text has not changed.
    for item in new.evidence:
        evidence.setdefault(item.evidence_id, item)
    facts = {item.fact_id: item for item in old.facts + new.facts}
    updates = [value for value in (old.updated_at, new.updated_at) if value is not None]
    primary = next((item for item in (old, new) if item.status == 'verified_primary'), old)
    event_at = primary.event_at or old.event_at or new.event_at
    status = primary.status
    material_update_at = old.material_update_at
    old_launch = any(fact.kind == 'availability' for fact in old.facts)
    new_launch = any(fact.kind == 'availability' for fact in new.facts)
    if new.updated_at and new_launch and not old_launch:
        prior_samples = {item.article_id for item in old.evidence if item.fetched_at < new.updated_at}
        if prior_samples & {item.article_id for item in new.evidence}:
            material_update_at = new.updated_at

    # Cross-check only the same narrow claim. Independent reporting cannot promote author benchmarks.
    for fact in list(facts.values()):
        if fact.kind != 'availability' or fact.status != 'verified_primary':
            continue
        original = evidence[fact.evidence_ids[0]]
        key = title_key(original.excerpt)
        for item in evidence.values():
            if (item.tier != 'A' or item.publisher == original.publisher or not _OWN_REPORTING.search(item.excerpt)
                    or not _AVAILABLE.search(item.excerpt) or _QUALIFIER.search(item.excerpt)):
                continue
            other = title_key(_OWN_REPORTING.sub('', item.excerpt))
            if (len(key) >= 8 and set(_NUMBER.findall(original.excerpt)) == set(_NUMBER.findall(item.excerpt))
                    and SequenceMatcher(None, key, other, autojunk=False).ratio() >= 0.93):
                fact = fact.model_copy(update={'status': 'corroborated', 'evidence_ids': [original.evidence_id, item.evidence_id]})
                facts[fact.fact_id] = fact
                status = 'corroborated'
                break
    if old.status == 'corroborated' and any(fact.status == 'corroborated' for fact in facts.values()):
        status = 'corroborated'

    return old.model_copy(update={
        'status': status, 'title': primary.title, 'category': primary.category,
        'published_at': min(old.published_at, new.published_at), 'event_at': event_at,
        'updated_at': max(updates, default=None), 'material_update_at': material_update_at,
        'facts': list(facts.values()), 'evidence': list(evidence.values()),
    })


def in_window(events: list[News], cutoff: datetime) -> list[News]:
    start = cutoff - timedelta(hours=24)
    selected = []
    for event in events:
        if event.status == 'unverified':
            continue
        if start <= event.published_at <= cutoff and (event.event_at is None or event.event_at >= start):
            selected.append(event)
            continue
        if event.material_update_at and start <= event.material_update_at <= cutoff:
            selected.append(event)
            continue
        official_availability = {key for fact in event.facts if fact.kind == 'availability'
                                 and fact.status in {'verified_primary', 'corroborated'} for key in fact.evidence_ids}
        first_launch = min((evidence.published_at for evidence in event.evidence if evidence.tier == 'S'
                            and evidence.evidence_id in official_availability), default=None)
        if event.published_at < start and first_launch is not None and start <= first_launch <= cutoff:
            selected.append(event)
    return selected
