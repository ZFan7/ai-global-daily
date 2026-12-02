import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from openai import OpenAI

from backend.__main__ import collect_state, scheduled_cutoff
from backend.digests import generate
from backend.llm import DigestError
from backend.models import SourceStatus
from backend.site import build
from backend.storage import State, load_state
from backend.verification import verify_article
from test_verification import NOW, article, source


def fake_completion(payload):
    return {'id': 'mock-response', 'object': 'chat.completion', 'created': 0, 'model': 'deepseek-flash',
            'choices': [{'index': 0, 'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': payload}}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 30, 'total_tokens': 130}}


def valid_response(event):
    row = {'event_id': event.event_id, 'title': '模型发布', 'summary': '开发平台公告称已公布模型支持。',
           'background': '语言模型可用于开发工作。', 'importance': '值得开发者关注。', 'score': 7,
           'category': 'models', 'evidence_ids': [event.evidence[0].evidence_id]}
    return {'analyses': [row], 'overview': [event.event_id],
            'observation': [{'text': '开发者工具值得继续观察。', 'event_ids': [event.event_id]}]}


def mock_client(respond):
    return OpenAI(api_key='fixture-key', base_url='https://api.deepseek.com', max_retries=0,
                  http_client=httpx.Client(transport=httpx.MockTransport(respond)))


def test_collector_to_published_site(tmp_path):
    from backend.collectors import collect

    fixture_source = source()
    feed = '<rss version="2.0"><channel><title>Sample</title><item>' \
           f'<title>{article().title}</title><link>https://example.com/news</link>' \
           '<pubDate>Wed, 02 Dec 2026 00:10:00 GMT</pubDate></item></channel></rss>'
    page = f'<html><head><title>{article().title}</title></head><body><article><h1>{article().title}</h1>' \
           f'<time datetime="2026-12-02T00:10:00Z"></time><p>{article().body}</p>' \
           '<p>Developer accounts can access the platform, and the provider lists details in its documentation.</p>' \
           '</article></body></html>'

    def news_http(request):
        if request.url.path == '/robots.txt':
            return httpx.Response(404)
        return httpx.Response(200, text=feed if request.url.path == '/feed' else page,
                              headers={'content-type': 'application/rss+xml' if request.url.path == '/feed' else 'text/html'})

    async def gather():
        async with httpx.AsyncClient(transport=httpx.MockTransport(news_http)) as network:
            return await collect([fixture_source], NOW, client=network)

    articles, statuses = asyncio.run(gather())
    directory = tmp_path / 'data'
    state = State()
    assert collect_state(directory, state, articles, statuses, [fixture_source], NOW) == (True, 1)
    event = state.articles[0]

    def model_http(request):
        data = json.loads(request.content)
        assert request.url.path.endswith('/chat/completions')
        assert data['model'] == 'deepseek-flash'
        assert data['response_format'] == {'type': 'json_object'}
        assert data['thinking'] == {'type': 'disabled'}
        assert 'https://example.com' not in request.content.decode()
        return httpx.Response(200, json=fake_completion(json.dumps(valid_response(event))))

    with mock_client(model_http) as client:
        assert generate(directory, state, NOW, NOW, client=client)
        assert not generate(directory, state, NOW, NOW, client=client)
    assert load_state(directory).usage['2026-12-02'].total_tokens == 130

    frontend = tmp_path / 'frontend'
    frontend.mkdir()
    (frontend / 'index.html').write_text('<!doctype html><title>Fixture site</title>', encoding='utf-8')
    (frontend / '.env').write_text('secret fixture', encoding='utf-8')
    destination = tmp_path / 'repo-prefix'
    build(frontend, directory, destination, load_state(directory), [fixture_source], NOW)
    site = json.loads((destination / 'data/site.json').read_text(encoding='utf-8'))
    assert not (destination / '.env').exists() and not (destination / 'data/state.json').exists()
    digest = json.loads((destination / site['latest_digest']).read_text(encoding='utf-8'))
    assert digest['overview'] == [event.event_id]
    assert digest['articles'][0]['evidence'][0]['url'] == 'https://example.com/news'
    assert (destination / site['archive'][0]['versions'][0]['markdown']).exists()
    assert article().body not in (directory / 'state.json').read_text(encoding='utf-8')


@pytest.mark.parametrize('violation', ['malformed', 'url', 'invalid_ref', 'unknown_field', 'number'])
def test_rejects_model_violations_with_single_retry(tmp_path, violation):
    event = verify_article(article(), source())
    state = State(articles=[event], collected_at=NOW)
    rows = valid_response(event)
    row = rows['analyses'][0]
    if violation == 'url':
        row['summary'] = '请参阅 https://made-up.invalid 页面。'
    elif violation == 'invalid_ref':
        row['evidence_ids'] = ['ev_madeup']
    elif violation == 'unknown_field':
        row['url'] = 'https://example.com/made-up'
    elif violation == 'number':
        row['summary'] = '官方宣布高达 999% 的提升。'
    content = '{' if violation == 'malformed' else json.dumps(rows)
    with mock_client(lambda request: httpx.Response(200, json=fake_completion(content))) as client:
        with pytest.raises(DigestError):
            generate(tmp_path, state, NOW, NOW, client=client)
    assert not (tmp_path / 'digests').exists()
    assert load_state(tmp_path).usage['2026-12-02'].requests == 2


def test_network_failure_and_no_new_digest_preserve_existing(tmp_path, monkeypatch):
    event = verify_article(article(), source())
    state = State(articles=[event], collected_at=NOW)
    with mock_client(lambda request: httpx.Response(200, json=fake_completion(json.dumps(valid_response(event))))) as client:
        assert generate(tmp_path, state, NOW, NOW, client=client)
    original_path = tmp_path / 'digests/2026-12-02.json'
    original = original_path.read_bytes()
    next_now = NOW + timedelta(days=1)
    new = verify_article(article(published_at=next_now, article_id='second', title='Different news today'), source())
    state.articles = [new]
    monkeypatch.setattr('backend.llm.sleep', lambda _: None)

    def fail(request):
        raise httpx.ConnectError('fixture network failure', request=request)

    with mock_client(fail) as client:
        with pytest.raises(DigestError, match='超时'):
            generate(tmp_path, state, next_now, next_now, client=client)
    assert original_path.read_bytes() == original
    assert not (tmp_path / 'digests/2026-12-03.json').exists()


def test_independently_rejects_bad_event_without_losing_safe_results(tmp_path):
    event = verify_article(article(), source())
    other = verify_article(article(article_id='different', title='A separate language model'), source())
    rows = valid_response(event)
    fake = valid_response(other)['analyses'][0]
    fake['evidence_ids'] = rows['analyses'][0]['evidence_ids']
    rows['analyses'].append(fake)
    rows['overview'].append(other.event_id)
    state = State(articles=[event, other], collected_at=NOW)
    with mock_client(lambda request: httpx.Response(200, json=fake_completion(json.dumps(rows)))) as client:
        assert generate(tmp_path, state, NOW, NOW, client=client)
    digest = json.loads((tmp_path / 'digests/2026-12-02.json').read_text(encoding='utf-8'))
    assert [row['event_id'] for row in digest['articles']] == digest['overview'] == [event.event_id]
    assert load_state(tmp_path).usage['2026-12-02'].requests == 1


def test_overlapping_issue_does_not_repeat_same_event(tmp_path):
    event = verify_article(article(), source())
    state = State(articles=[event], collected_at=NOW)
    with mock_client(lambda request: httpx.Response(200, json=fake_completion(json.dumps(valid_response(event))))) as client:
        assert generate(tmp_path, state, NOW, NOW, client=client)
    following = NOW + timedelta(hours=17)
    with mock_client(lambda request: pytest.fail('A repeat should not be sent back to the API')) as client:
        assert generate(tmp_path, state, following, following, client=client)
    assert json.loads((tmp_path / 'digests/2026-12-03.json').read_text(encoding='utf-8'))['articles'] == []


def test_unqualified_input_cannot_reach_model(tmp_path):
    state = State()
    result = collect_state(tmp_path, state, [article(extraction_status='feed_only')], [
        SourceStatus(source_id='sample', checked_at=NOW, status='ok'),
    ], [source()], NOW)
    assert result == (True, 0)
    with mock_client(lambda request: pytest.fail('No API request should be sent')) as client:
        assert generate(tmp_path, state, NOW, NOW, client=client)
    assert json.loads((tmp_path / 'digests/2026-12-02.json').read_text(encoding='utf-8'))['articles'] == []


def test_schedule_cutoff_uses_shanghai_day():
    assert scheduled_cutoff(NOW + timedelta(minutes=50)) == NOW
    assert scheduled_cutoff(NOW - timedelta(minutes=1)) == NOW - timedelta(days=1)
