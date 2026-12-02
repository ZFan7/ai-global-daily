from datetime import UTC, date
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

SHANGHAI = ZoneInfo('Asia/Shanghai')
Category = Literal['models', 'research', 'coding', 'agents', 'chips', 'industry', 'policy']
Tier = Literal['S', 'A', 'B']
ArticleKind = Literal['news', 'preprint', 'research', 'changelog']
Verification = Literal['verified_primary', 'corroborated', 'reported', 'preliminary', 'unverified']
Extraction = Literal['full', 'feed_only', 'failed', 'mismatch']
ClaimKind = Literal['announcement', 'availability', 'publisher_report', 'author_result', 'independent_result']


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Source(Record):
    source_id: str
    name: str
    kind: Literal['rss', 'atom', 'html', 'json']
    category: Category
    tier: Tier
    url: str
    publisher: str
    domains: list[str]
    enabled: bool = True
    note: str = ''
    timezone: str = 'UTC'
    selector: str | None = None
    link_prefix: str | None = None
    path_pattern: str | None = None
    ai_filter: bool = False
    updated_at: date | None = None
    language: str = 'en'
    article_kind: ArticleKind = 'news'


class SourceStatus(Record):
    source_id: str
    checked_at: AwareDatetime
    status: Literal['ok', 'degraded', 'unavailable', 'disabled']
    detail: str = ''
    collected: int = 0
    last_success_at: AwareDatetime | None = None


class Article(Record):
    article_id: str
    source_id: str
    title: str
    published_at: AwareDatetime
    url: str
    fetched_at: AwareDatetime
    body: str = Field(max_length=16000, repr=False, exclude=True)
    extraction_status: Extraction
    event_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None
    related_urls: list[str] = Field(default_factory=list)
    article_kind: ArticleKind = 'news'


class Evidence(Record):
    evidence_id: str
    article_id: str
    source_id: str
    url: str
    fetched_at: AwareDatetime
    published_at: AwareDatetime
    title: str
    source_name: str
    tier: Tier
    publisher: str
    article_kind: ArticleKind
    extraction_status: Extraction
    excerpt: str = Field(min_length=1, max_length=280)


class Fact(Record):
    fact_id: str
    kind: ClaimKind
    status: Verification
    evidence_ids: list[str] = Field(min_length=1)
    uncertainty: str = ''


class News(Record):
    event_id: str
    title: str
    category: Category
    status: Verification
    published_at: AwareDatetime
    event_at: AwareDatetime | None = None
    updated_at: AwareDatetime | None = None
    material_update_at: AwareDatetime | None = None
    facts: list[Fact] = Field(min_length=1)
    evidence: list[Evidence] = Field(min_length=1)
