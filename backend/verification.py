"""Turn retrieved material into narrowly scoped, traceable claims."""

import re
from hashlib import sha256
from urllib.parse import urlsplit

from .models import Article, Evidence, Fact, News, Source

_SPACE = re.compile(r'\s+')
_SENTENCE = re.compile(r'(?<=[.!?])\s+|(?<=[。！？])\s*')
_AVAILABLE = re.compile(
    r'\b(?:is|are) now (?:generally |publicly )?available\b|\bnow generally available\b|现已(?:正式)?上线|已正式发布|现已开放',
    re.I,
)
_QUALIFIER = re.compile(r'\b(?:not|if|soon|preview|beta|limited|select|some|rolling out|coming)\b|预览|内测|逐步|即将|部分|尚未', re.I)
_RESULT = re.compile(r'\b(?:benchmark|outperform|our results|experiments|we show|we find|accuracy|throughput)\b|评测|基准|实验表明|吞吐', re.I)


def identifier(prefix: str, value: str) -> str:
    return f'{prefix}_{sha256(value.encode()).hexdigest()[:20]}'


def assert_source_url(url: str, domains: list[str]) -> bool:
    try:
        parsed = urlsplit(url)
        return bool(
            parsed.scheme in ('https', 'http') and parsed.hostname and
            not parsed.username and not parsed.password and
            parsed.port in (None, 80, 443) and
            any(parsed.hostname == domain or parsed.hostname.endswith(f'.{domain}') for domain in domains)
        )
    except ValueError:
        return False


def verify_article(article: Article, source: Source) -> News | None:
    if (not source.enabled or source.tier == 'B' or source.source_id != article.source_id
            or article.extraction_status != 'full' or not assert_source_url(article.url, source.domains)):
        return None

    sentences = [s.strip() for s in _SENTENCE.split(_SPACE.sub(' ', article.body).strip()) if len(s.strip()) >= 40]
    if not sentences:
        return None
    evidence: list[Evidence] = []
    facts: list[Fact] = []
    preprint = article.article_kind == 'preprint'
    status = 'preliminary' if preprint else 'verified_primary' if source.tier == 'S' else 'reported'

    def add(kind, sentence: str, claim_status, uncertainty: str):
        excerpt = sentence[:280].rstrip()
        evidence_id = identifier('ev', f'{article.article_id}\n{excerpt}')
        if not any(item.evidence_id == evidence_id for item in evidence):
            evidence.append(Evidence(
                evidence_id=evidence_id, article_id=article.article_id, source_id=source.source_id,
                url=article.url, fetched_at=article.fetched_at, published_at=article.published_at, title=article.title,
                source_name=source.name, tier=source.tier, publisher=source.publisher,
                article_kind=article.article_kind, extraction_status=article.extraction_status, excerpt=excerpt,
            ))
        facts.append(Fact(
            fact_id=identifier('fact', f'{kind}\n{evidence_id}'), kind=kind, status=claim_status,
            evidence_ids=[evidence_id], uncertainty=uncertainty,
        ))

    if preprint:
        add('publisher_report', sentences[0], status, '预印本。同行评审和独立复现尚未核实。')
    elif source.tier == 'S':
        uncertainty = '核实的是机构发布及其表述，性能与行业影响需要另行验证。'
        if article.article_kind == 'research':
            uncertainty = '已找到研究机构的公开发布。同行评审状态和独立复现尚未核实。'
        add('announcement', sentences[0], status, uncertainty)
    else:
        add('publisher_report', sentences[0], status, '可靠媒体报道，正文所述事实仍需独立核实。')

    if source.tier == 'S' and not preprint:
        available = next((s for s in sentences[:16] if len(s) <= 280 and _AVAILABLE.search(s)
                          and not _QUALIFIER.search(s)), None)
        if available:
            add('availability', available, status, '已核实官方上线表述。地区、账户、价格和实际可用性以产品文档为准。')

    if source.tier == 'S':
        result = next((s for s in sentences[:24] if len(s) <= 280 and _RESULT.search(s)), None)
        if result:
            add('author_result', result, 'preliminary' if preprint else 'reported',
                '来源报告的结果，独立测试、复现和可比性尚未核实。')

    return News(
        event_id=identifier('evt', article.article_id), title=article.title, category=source.category, status=status,
        published_at=article.published_at, event_at=article.event_at, updated_at=article.updated_at,
        facts=facts, evidence=evidence,
    )
