from datetime import UTC, datetime, timedelta

from backend.models import Article, Source
from backend.processors import in_window, merge_events, same_event
from backend.verification import verify_article

NOW = datetime(2026, 12, 2, 0, 17, tzinfo=UTC)


def article(**overrides):
    return Article(**({
        'article_id': 'alpha', 'source_id': 'sample', 'title': 'Acme announces new model version 12 for developers',
        'published_at': NOW, 'url': 'https://example.com/news', 'fetched_at': NOW,
        'body': ('Acme has announced support for a language model for developers. The API is now generally available '
                 'for use in developer accounts on the platform. Benchmark results show a 20% gain in our tests.'),
        'extraction_status': 'full',
    } | overrides))


def source(**overrides):
    return Source(**({'source_id': 'sample', 'name': 'Sample', 'kind': 'rss', 'category': 'models', 'tier': 'S',
                      'url': 'https://example.com/feed', 'publisher': 'sample', 'domains': ['example.com']} | overrides))


def test_scope_and_evidence_relationship():
    news = verify_article(article(), source())
    assert news.status == 'verified_primary'
    assert {fact.kind: fact.status for fact in news.facts} == {
        'announcement': 'verified_primary', 'availability': 'verified_primary', 'author_result': 'reported',
    }
    assert {item for fact in news.facts for item in fact.evidence_ids} == {e.evidence_id for e in news.evidence}
    assert all(e.url == 'https://example.com/news' and e.fetched_at == NOW for e in news.evidence)


def test_source_tiers_and_invalid_material():
    assert verify_article(article(), source(tier='A')).status == 'reported'
    assert verify_article(article(), source(tier='B')) is None
    assert verify_article(article(body=''), source()) is None
    assert verify_article(article(extraction_status='feed_only'), source()) is None
    assert verify_article(article(extraction_status='mismatch'), source()) is None
    assert verify_article(article(url='https://example.com.attacker.invalid/news'), source()) is None


def test_skips_subscriber_teaser_and_selects_document_evidence():
    assert verify_article(article(body='Available only for MIT Technology Review subscribers. ' + article().body),
                          source(tier='A')) is None
    prefix = 'Please read through and acknowledge the Terms & Conditions before downloading.\n'
    news = verify_article(article(body=prefix + article().body), source())
    assert news.evidence[0].excerpt.startswith('Acme has announced')


def test_preprint_and_launch_qualification():
    preprint = verify_article(article(article_kind='preprint'), source())
    assert preprint.status == 'preliminary'
    assert all(item.status == 'preliminary' for item in preprint.facts)
    assert '同行评审' in preprint.facts[0].uncertainty
    gated = verify_article(article(body='A new platform is now available in a limited beta for selected users.'), source())
    assert all(fact.kind != 'availability' for fact in gated.facts)


def test_stable_event_merging_and_version_distinction():
    first = verify_article(article(), source())
    repeat = verify_article(article(article_id='second', title=first.title + '!'), source(tier='A'))
    future = verify_article(article(article_id='third', title=first.title.replace('12', '13')), source())
    assert not same_event(first, future)
    merged = merge_events([first], [repeat, future])
    assert len(merged) == 2
    store = next(item for item in merged if item.event_id == first.event_id)
    assert store.status == 'verified_primary'
    assert {e.article_id for e in store.evidence} == {'alpha', 'second'}
    assert merge_events(merged, [first]) == merged


def test_window_distinguishes_publication_event_update():
    old = NOW - timedelta(days=2)
    news = verify_article(article(published_at=NOW - timedelta(hours=24)), source())
    reprint = verify_article(article(article_id='other', published_at=old, updated_at=NOW), source())
    old_event = verify_article(article(article_id='old', event_at=old), source())
    future = verify_article(article(article_id='future', published_at=NOW + timedelta(seconds=1)), source())
    assert in_window([news, reprint, old_event, future], NOW) == [news]


def test_same_page_can_prove_a_material_launch_update():
    published = NOW - timedelta(days=2)
    old = verify_article(article(published_at=published, fetched_at=published,
                                 body='Acme has announced a language model for developers.'), source())
    assert in_window([old], NOW) == []
    launch = verify_article(article(published_at=published, updated_at=NOW), source())
    assert in_window([launch], NOW) == []
    merged = merge_events([old], [launch])[0]
    assert merged.material_update_at == NOW
    assert in_window([merged], NOW) == [merged]
