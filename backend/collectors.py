"""Collect and validate public feed entries and publisher pages without an LLM."""

import asyncio
import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from hashlib import sha256
from ipaddress import ip_address
from pathlib import Path
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from zoneinfo import ZoneInfo

import feedparser
import httpx
import yaml
from bs4 import BeautifulSoup, Tag

from .models import Article, Source, SourceStatus

LOGGER = logging.getLogger(__name__)
USER_AGENT = 'AIGlobalDaily/1.0'
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_ARTICLE_ATTEMPTS = 14
SOURCE_TIMEOUT_SECONDS = 90
MAX_UPDATE_AGE = timedelta(days=14)
AI_TERMS = re.compile(
    r'\b(?:ai|llms?|genai|gpt[\w-]*|chatgpt|gemini|claude|copilot|codex|grok|qwen|deepseek|'
    r'nvidia|tpu|artificial intelligence|machine learning|deep learning|neural networks?|'
    r'large language models?|foundation models?|agents?|agentic|inference|'
    r'robot\w*|semiconductor\w*|chip\w*|data cent(?:er|re)s?)\b|'
    r'人工智能|生成式|大模型|智[能算]|算力|芯片|模型推理|机器人|混元|文心|深度求索',
    re.IGNORECASE,
)
TRACKING_PARAMS = {'fbclid', 'gclid', 'dclid', 'igshid', 'msclkid', 'msockid', 'mc_cid', 'mc_eid'}
REDIRECTS = {301, 302, 303, 307, 308}
PAYWALL_TEXT = re.compile(
    r'\b(?:available\s+only\s+(?:for|to)\s+[^.\n]{0,65}\bsubscribers?\b|'
    r'(?:this\s+(?:article|story|content)\s+is\s+)?for\s+subscribers?\s+only|'
    r'(?:subscribe|sign\s+in)\s+to\s+(?:continue\s+reading|read\s+(?:the\s+)?full\s+article)|'
    r'you(?:.ve|\s+have)\s+reached\s+(?:your\s+)?(?:free\s+)?article\s+limit)\b|'
    r'仅限.{0,12}(?:付费|订阅|会员).{0,8}(?:阅读|浏览)', re.IGNORECASE,
)


class CollectionError(Exception):
    pass


@dataclass(frozen=True)
class Candidate:
    url: str
    title: str
    published_at: datetime | None = None
    updated_at: datetime | None = None
    summary: str = ''
    public_listing_date: bool = False


@dataclass(frozen=True)
class ExtractedPage:
    title: str
    body: str
    published_at: datetime | None
    updated_at: datetime | None
    restricted: bool
    event_at: datetime | None = None


def normalize_url(url: str) -> str:
    """Remove tracking and fragments while preserving query values that identify content."""
    try:
        parts = urlsplit(url.strip())
        hostname = (parts.hostname or '').rstrip('.').encode('idna').decode('ascii').lower()
        if parts.scheme.lower() not in ('http', 'https') or not hostname or parts.username is not None:
            return ''
        if parts.port not in (None, 443 if parts.scheme == 'https' else 80):
            return ''
        if '.' not in hostname or hostname.endswith(('.local', '.localhost', '.internal')):
            return ''
        try:
            ip_address(hostname)
        except ValueError:
            pass
        else:
            return ''
        query = [
            pair for pair in parse_qsl(parts.query, keep_blank_values=True)
            if not pair[0].lower().startswith('utm_') and pair[0].lower() not in TRACKING_PARAMS
        ]
        return urlunsplit((parts.scheme.lower(), hostname, parts.path or '/', urlencode(query), ''))
    except (ValueError, UnicodeError):
        return ''


def load_sources(path: Path) -> list[Source]:
    document = yaml.safe_load(path.read_text(encoding='utf-8'))
    if not isinstance(document, dict) or not isinstance(document.get('sources'), list):
        raise ValueError('sources.yaml must contain a sources list')
    sources = [Source.model_validate(entry) for entry in document['sources']]
    if len({source.source_id for source in sources}) != len(sources):
        raise ValueError('source_id values must be unique')
    for source in sources:
        if not allowed_url(source.url, source):
            raise ValueError(f'{source.source_id}: configured URL must be on an allowed domain')
        ZoneInfo(source.timezone)
        if source.kind == 'html' and source.enabled and not source.selector:
            raise ValueError(f'{source.source_id}: HTML sources require a link selector')
        if source.path_pattern:
            re.compile(source.path_pattern)
    return sources


def allowed_url(url: str, source: Source) -> bool:
    clean = normalize_url(url)
    return bool(clean and urlsplit(clean).hostname in source.domains)


def clean_text(text: str) -> str:
    return ' '.join(text.split())


def parse_date(value: str | None, timezone: ZoneInfo) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    value = clean_text(value).strip()
    value = re.sub(r'^(?:Submitted on|Published on|Updated on)\s+', '', value, flags=re.IGNORECASE)
    value = value.partition(' (')[0].strip(' []')
    chinese_date = re.fullmatch(r'(\d{4})[年/](\d{1,2})[月/](\d{1,2})日?(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?', value)
    if chinese_date:
        year, month, day, hour, minute, second = (int(part or 0) for part in chinese_date.groups())
        try:
            return datetime(year, month, day, hour, minute, second, tzinfo=timezone).astimezone(UTC)
        except ValueError:
            return None
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        try:
            result = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            formats = ('%B %d, %Y', '%b %d, %Y', '%d %B %Y', '%d %b %Y', '%d %B, %Y', '%Y-%m-%d %H:%M')
            for pattern in formats:
                try:
                    result = datetime.strptime(value, pattern)
                    break
                except ValueError:
                    continue
            else:
                return None
    return result.replace(tzinfo=result.tzinfo or timezone).astimezone(UTC)


def title_words(title: str) -> list[str]:
    normalized = unicodedata.normalize('NFKC', title).casefold()
    return re.findall(r'[a-z0-9]+(?:[.-][a-z0-9]+)*|[\u3400-\u9fff]', normalized)


def titles_match(expected: str, actual: str) -> bool:
    if not expected or not actual:
        return False
    left, right = title_words(expected), title_words(actual)
    if not left or not right:
        return False
    if left == right or f' {" ".join(left)} ' in f' {" ".join(right)} ':
        return True
    left_numbers = {token for token in left if any(char.isdigit() for char in token)}
    right_numbers = {token for token in right if any(char.isdigit() for char in token)}
    if left_numbers != right_numbers:
        return False
    return len(left) >= 4 and SequenceMatcher(None, left, right, autojunk=False).ratio() >= 0.83


def structured_items(soup: BeautifulSoup):
    for script in soup.find_all('script', attrs={'type': 'application/ld+json'}, limit=30):
        try:
            payload = json.loads(script.get_text() or script.string or '')
        except (ValueError, RecursionError):
            continue
        items = payload if isinstance(payload, list) else [payload]
        for item in items[:30]:
            if not isinstance(item, dict):
                continue
            yield item
            graph = item.get('@graph')
            if isinstance(graph, list):
                yield from (entry for entry in graph[:30] if isinstance(entry, dict))


def html_metadata(soup: BeautifulSoup, *names: str) -> str | None:
    for name in names:
        tag = soup.select_one(f'meta[property="{name}"], meta[name="{name}"], meta[itemprop="{name}"]')
        if tag and isinstance(tag.get('content'), str) and tag['content'].strip():
            return tag['content']
    return None


def text_at(soup: BeautifulSoup | Tag, selector: str) -> str:
    node = soup.select_one(selector)
    return clean_text(node.get_text(' ', strip=True)) if node else ''


def extract_page(html: str, timezone: ZoneInfo, expected: str = '') -> ExtractedPage:
    soup = BeautifulSoup(html, 'html.parser')
    heading = text_at(soup, 'main h1, article h1, h1')
    heading = re.sub(r'^(?:Title|标题):\s*', '', heading)
    metadata_title = html_metadata(soup, 'citation_title', 'og:title', 'twitter:title')
    data = next((item for item in structured_items(soup) if isinstance(item.get('headline'), str) and (
        (not expected or titles_match(expected, item['headline'])) and
        (not heading or titles_match(item['headline'], heading) or titles_match(heading, item['headline']))
    )), {})
    labels = [x for x in (heading, metadata_title, data.get('headline'), text_at(soup, 'title')) if x]
    title = next((label for label in labels if titles_match(expected, label)), labels[0] if labels else '')
    event_at = next((instant for item in structured_items(soup)
        if item.get('@type') in ('Event', 'https://schema.org/Event')
        and isinstance(item.get('name'), str)
        and (titles_match(item['name'], title) or titles_match(title, item['name']))
        and str(item.get('eventStatus', '')).rsplit('/', 1)[-1] not in {'EventCancelled', 'EventPostponed', 'EventRescheduled'}
        if (instant := parse_date(item.get('startDate'), timezone)) is not None
    ), None)

    content = next((node for selector in (
        'blockquote.abstract', '[itemprop="articleBody"]', '.release-main-section', 'article', 'main', '#content',
    ) if (node := soup.select_one(selector)) is not None), None)
    if content is None:
        content = soup.body
    restricted = any(
        str(item.get('isAccessibleForFree', '')).casefold() == 'false'
        for item in structured_items(soup)
    ) or soup.select_one('[data-paywall="true"], [data-testid="paywall"], #paywall, .paywall-active, .paywall-overlay') is not None
    if soup.select_one('form#challenge-form, #cf-challenge-running, [data-cf-challenge]'):
        restricted = True

    published = parse_date(data.get('datePublished'), timezone) or parse_date(html_metadata(
        soup, 'article:published_time', 'og:published_time', 'citation_date', 'citation_publication_date',
        'datePublished', 'publishdate', 'pubdate', 'DC.date.issued', 'date',
    ), timezone)
    updated = parse_date(data.get('dateModified'), timezone) or parse_date(html_metadata(
        soup, 'article:modified_time', 'og:updated_time', 'dateModified', 'last-modified',
    ), timezone)
    timestamp = soup.select_one('[itemprop="datePublished"], time.published, time.entry-date, .dateline')
    if not timestamp and content is not None:
        timestamp = content.select_one('time[datetime], relative-time[datetime], .dateline, .publish-time, .date')
    if timestamp and published is None:
        published = parse_date(timestamp.get('datetime') or timestamp.get('content') or timestamp.get_text(), timezone)

    if content is None or restricted:
        return ExtractedPage(title, '', published, updated, restricted)
    for element in content.select('script, style, nav, header, footer, aside, form, noscript, [hidden], [aria-hidden="true"]'):
        if element.parent:
            element.decompose()
    paragraphs = content.select('p, li, blockquote')
    sections = [clean_text(node.get_text(' ', strip=True)) for node in paragraphs if not node.find(['p', 'li', 'blockquote'])]
    body = '\n'.join(dict.fromkeys(section for section in sections if len(section) >= 22))
    if not body:
        body = clean_text(content.get_text(' ', strip=True))
    body = re.sub(r'^Abstract:\s*', '', body)
    if PAYWALL_TEXT.search(body) or PAYWALL_TEXT.search(clean_text(content.get_text(' ', strip=True))[:6000]):
        return ExtractedPage(title, '', published, updated, True)
    return ExtractedPage(title, body[:16000], published, updated, restricted, event_at)


class PublicFetcher:
    """Bounded requests with explicit redirect allowlists and cached robots checks."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.slots = asyncio.Semaphore(12)
        self.host_slots: dict[str, asyncio.Semaphore] = {}
        self.robots: dict[str, asyncio.Task] = {}
        self.host_delay: dict[str, float] = {}
        self.not_before: dict[str, float] = {}

    async def request(self, url: str) -> httpx.Response:
        host = urlsplit(url).hostname or ''
        if host.endswith('.arxiv.org'):
            host = 'arxiv.org'
        host_slot = self.host_slots.setdefault(host, asyncio.Semaphore(1))
        clock = asyncio.get_running_loop()
        for index in range(2):
            try:
                async with host_slot:
                    await asyncio.sleep(max(0, self.not_before.get(host, 0) - clock.time()))
                    async with self.slots, self.client.stream(
                        'GET', url, headers={'User-Agent': USER_AGENT}, follow_redirects=False,
                    ) as response:
                        delay = max(self.host_delay.get(host, 0), 3 if host == 'arxiv.org' else 0.25)
                        self.not_before[host] = clock.time() + delay
                        if response.status_code in (500, 502, 503, 504) and index == 0 and 'retry-after' not in response.headers:
                            pass
                        elif response.status_code != 200:
                            return response
                        else:
                            body = bytearray()
                            async for chunk in response.aiter_bytes():
                                body.extend(chunk)
                                if len(body) > MAX_RESPONSE_BYTES:
                                    raise CollectionError('response exceeds the size limit')
                            headers = httpx.Headers(response.headers)
                            headers.pop('content-encoding', None)
                            headers.pop('content-length', None)
                            return httpx.Response(200, headers=headers, content=bytes(body), request=response.request)
            except httpx.RequestError as exc:
                if index:
                    raise CollectionError(f'request failed ({type(exc).__name__})') from exc
            await asyncio.sleep(0.5)
        raise CollectionError('request failed')

    async def robots_for(self, origin: str) -> RobotFileParser:
        url = f'{origin}/robots.txt'
        parser = RobotFileParser(url)
        for _ in range(3):
            response = await self.request(url)
            if response.status_code not in REDIRECTS:
                break
            url = urljoin(url, response.headers.get('location', ''))
            if not url.startswith(f'{origin}/'):
                raise CollectionError('robots.txt redirects off origin')
        if response.status_code == 200:
            if 'html' in response.headers.get('content-type', ''):
                raise CollectionError('robots.txt returned HTML')
            parser.parse(response.text.splitlines())
        elif response.status_code in (404, 410):
            parser.allow_all = True
        else:
            raise CollectionError(f'robots.txt HTTP {response.status_code}')
        return parser

    async def get(self, url: str, source: Source) -> tuple[str, httpx.Response]:
        for _ in range(5):
            if not allowed_url(url, source):
                raise CollectionError('URL outside source allowlist')
            url = normalize_url(url)
            parts = urlsplit(url)
            origin = f'{parts.scheme}://{parts.netloc}'
            if origin not in self.robots:
                self.robots[origin] = asyncio.create_task(self.robots_for(origin))
            robots = await asyncio.shield(self.robots[origin])
            if not robots.can_fetch(USER_AGENT, url):
                raise CollectionError('path disallowed by robots.txt')
            host = parts.hostname or ''
            group = 'arxiv.org' if host.endswith('.arxiv.org') else host
            self.host_delay[group] = max(self.host_delay.get(group, 0), robots.crawl_delay(USER_AGENT) or 0)
            response = await self.request(url)
            if response.status_code not in REDIRECTS:
                if response.status_code != 200:
                    raise CollectionError(f'HTTP {response.status_code}')
                return url, response
            url = urljoin(url, response.headers.get('location', ''))
        raise CollectionError('redirect limit exceeded')


def feed_candidates(data: bytes, url: str, timezone: ZoneInfo) -> list[Candidate]:
    feed = feedparser.parse(data)
    if not feed.version or (feed.bozo and not feed.entries):
        raise CollectionError('response is not valid RSS or Atom')
    candidates = []
    for entry in feed.entries[:300]:
        link, title = entry.get('link'), entry.get('title')
        if not link or not title:
            continue
        summary = entry.get('summary', '')[:8000]
        arxiv_announcement = dict.get(entry, 'arxiv_announce_type')
        if arxiv_announcement and arxiv_announcement != 'new':
            continue
        # FeedParser's compatibility aliases can substitute published for updated
        # and vice versa. Read the explicit fields to keep the two dates distinct.
        candidates.append(Candidate(
            urljoin(url, link), feed_text(title),
            parse_date(dict.get(entry, 'published') or dict.get(entry, 'created'), timezone),
            parse_date(dict.get(entry, 'updated'), timezone), feed_text(summary), arxiv_announcement == 'new',
        ))
    return candidates


def feed_text(value: str) -> str:
    return clean_text(
        BeautifulSoup(value, 'html.parser').get_text(' ', strip=True) if '<' in value else unescape(value)
    )


def html_candidates(html: str, url: str, source: Source, timezone: ZoneInfo) -> list[Candidate]:
    soup = BeautifulSoup(html, 'html.parser')
    if source.selector is None:
        raise CollectionError('HTML source has no link selector')
    candidates: dict[str, Candidate] = {}
    for tag in soup.select(source.selector, limit=400):
        if tag.name != 'a' or not tag.get('href'):
            continue
        link = normalize_url(urljoin(url, tag['href']))
        if not link or link == normalize_url(url):
            continue
        heading = text_at(tag, 'h1, h2, h3, h4, h5, h6')
        text = clean_text(tag.get_text(' ', strip=True))
        list_title = heading or text or tag.get('aria-label') or ''
        list_title = re.sub(r'^Read\s+', '', list_title)
        stamp = tag.select_one('time[datetime]')
        published = parse_date(stamp.get('datetime') if stamp else list_title, timezone)
        if not heading and (published or list_title.casefold() in {'read more', 'learn more', 'featured'}):
            list_title = ''
        prev = candidates.get(link)
        if prev:
            list_title = heading or prev.title or list_title
            published = prev.published_at or published
        candidates[link] = Candidate(link, list_title, published_at=published)
    if not candidates:
        raise CollectionError('listing contains no matching links')
    return list(candidates.values())


def json_candidates(response: httpx.Response, url: str, timezone: ZoneInfo) -> list[Candidate]:
    try:
        entries = response.json()
    except ValueError as exc:
        raise CollectionError('invalid JSON listing') from exc
    if not isinstance(entries, list):
        raise CollectionError('expected a public JSON array of articles or GitHub releases')
    candidates = []
    for item in entries[:100]:
        if not isinstance(item, dict):
            continue
        link, title = item.get('html_url') or item.get('url'), item.get('name') or item.get('title')
        if isinstance(link, str) and isinstance(title, str):
            candidates.append(Candidate(
                urljoin(url, link), clean_text(title), parse_date(item.get('published_at'), timezone),
                parse_date(item.get('updated_at'), timezone),
            ))
    return candidates


def valid_window(instant: datetime | None, since: datetime, now: datetime) -> bool:
    return instant is not None and since <= instant <= now


async def fetch_article(
    candidate: Candidate, source: Source, fetcher: PublicFetcher, timezone: ZoneInfo, since: datetime, now: datetime,
) -> Article | None:
    url, response = await fetcher.get(candidate.url, source)
    if source.path_pattern and not re.search(source.path_pattern, urlsplit(url).path):
        raise CollectionError('article redirected outside the configured path')
    content_type = response.headers.get('content-type', '').lower()
    if 'html' not in content_type and not response.text.lstrip().startswith(('<!DOCTYPE html', '<html')):
        raise CollectionError('article endpoint did not return HTML')
    page = extract_page(response.text, timezone, candidate.title)
    if page.restricted:
        raise CollectionError('article restricted by publisher')
    if source.kind != 'html' and not titles_match(candidate.title, page.title):
        raise CollectionError('article title does not match the listing')
    if source.kind == 'html' and not titles_match(candidate.title, page.title):
        # Listing cards may append an excerpt and a date to the actual article heading.
        if not titles_match(page.title, candidate.title):
            raise CollectionError('article title does not match the listing')
    if len(page.title) < 4 or len(page.body) < 55:
        raise CollectionError('article body or headline could not be extracted')

    published = page.published_at or candidate.published_at
    if candidate.public_listing_date and candidate.published_at:
        # arXiv's first announcement is the public posting; the abstract's
        # dateline records the prior submission and is not a publication date.
        published = candidate.published_at
    elif page.published_at and candidate.published_at:
        site_date = page.published_at.astimezone(timezone)
        feed_date = candidate.published_at.astimezone(timezone)
        if not any((site_date.hour, site_date.minute, site_date.second)) and site_date.date() == feed_date.date():
            published = candidate.published_at
    updated = page.updated_at or candidate.updated_at
    if published is None or published > now:
        return None
    if not valid_window(published, since, now) and not (
        published >= since - MAX_UPDATE_AGE and valid_window(updated, since, now) and updated > published
    ):
        return None
    if updated is not None and (updated <= published or updated > now):
        updated = None
    if source.ai_filter and not AI_TERMS.search(f'{page.title} {page.body[:1800]}'):
        return None
    return Article(
        article_id='art_' + sha256(url.encode('utf-8')).hexdigest()[:24], source_id=source.source_id,
        title=page.title, published_at=published, updated_at=updated, url=url, fetched_at=now,
        body=page.body, extraction_status='full', article_kind=source.article_kind,
        event_at=page.event_at if page.event_at and page.event_at <= now else None,
    )


async def collect_source(
    source: Source, fetcher: PublicFetcher, since: datetime, now: datetime,
) -> tuple[list[Article], SourceStatus]:
    status_fields = {'source_id': source.source_id, 'checked_at': now}
    if not source.enabled:
        return [], SourceStatus(**status_fields, status='disabled', detail=source.note)
    timezone = ZoneInfo(source.timezone)
    deadline = asyncio.get_running_loop().time() + SOURCE_TIMEOUT_SECONDS
    try:
        async with asyncio.timeout_at(deadline):
            url, response = await fetcher.get(source.url, source)
        if source.kind == 'html':
            entries = html_candidates(response.text, url, source, timezone)
        elif source.kind == 'json':
            entries = json_candidates(response, url, timezone)
        else:
            entries = feed_candidates(response.content, url, timezone)
    except CollectionError as exc:
        return [], SourceStatus(**status_fields, status='unavailable', detail=str(exc))
    except TimeoutError:
        return [], SourceStatus(**status_fields, status='unavailable', detail='source time limit reached')

    seen = set()
    selected = []
    for entry in entries:
        link = normalize_url(entry.url)
        if not link or link in seen or not allowed_url(link, source):
            continue
        seen.add(link)
        if source.link_prefix and not link.startswith(source.link_prefix):
            continue
        if source.path_pattern and not re.search(source.path_pattern, urlsplit(link).path):
            continue
        if entry.published_at and not valid_window(entry.published_at, since, now) and not valid_window(entry.updated_at, since, now):
            continue
        if source.ai_filter and source.kind != 'html' and not AI_TERMS.search(f'{entry.title} {entry.summary[:1800]}'):
            continue
        selected.append(entry)
        if len(selected) >= (5 if source.article_kind == 'preprint' else MAX_ARTICLE_ATTEMPTS):
            break

    articles = []
    failures = {}
    for entry in selected:
        try:
            async with asyncio.timeout_at(deadline):
                article = await fetch_article(entry, source, fetcher, timezone, since, now)
        except TimeoutError:
            failures['source time limit reached'] = 1
            break
        except CollectionError as exc:
            reason = str(exc)
            failures[reason] = failures.get(reason, 0) + 1
            continue
        if article:
            articles.append(article)
    detail = '；'.join(f'{reason} ×{count}' for reason, count in sorted(failures.items()))
    if failures:
        LOGGER.info('%s: %s', source.source_id, detail)
    return articles, SourceStatus(
        **status_fields, status='degraded' if failures else 'ok', detail=detail,
        collected=len(articles), last_success_at=now,
    )


async def collect(
    sources: list[Source], now: datetime, *, client: httpx.AsyncClient | None = None, since: datetime | None = None,
) -> tuple[list[Article], list[SourceStatus]]:
    if now.tzinfo is None or (since is not None and since.tzinfo is None):
        raise ValueError('collection window must use timezone-aware datetimes')
    cutoff = since or now - timedelta(hours=24)
    if cutoff > now:
        raise ValueError('collection start cannot be after the end')
    if client is None:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5)) as owned_client:
            return await collect(sources, now, client=owned_client, since=cutoff)
    fetcher = PublicFetcher(client)
    results = await asyncio.gather(*(collect_source(source, fetcher, cutoff, now) for source in sources))
    return [article for articles, _ in results for article in articles], [status for _, status in results]
