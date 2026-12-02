"""Publish an allowlisted static projection, never runtime files or credentials."""

import json
from datetime import datetime, timedelta
from pathlib import Path

from .digests import markdown
from .models import SHANGHAI, Source
from .storage import State, atomic_write, write_json


def build(frontend: Path, directory: Path, target: Path, state: State, sources: list[Source], now: datetime) -> None:
    for file in frontend.rglob('*'):
        if not file.is_file() or any(part.startswith('.') for part in file.relative_to(frontend).parts):
            continue
        if file.suffix not in {'.html', '.css', '.js', '.svg', '.png', '.webp', '.ico', '.woff2'}:
            continue
        out = target / file.relative_to(frontend)
        if file.suffix in {'.html', '.css', '.js', '.svg'}:
            atomic_write(out, file.read_text(encoding='utf-8'))
        else:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(file.read_bytes())
    if not (target / 'index.html').is_file():
        raise RuntimeError('前端缺少 index.html。')
    atomic_write(target / '.nojekyll', '')

    def publish(file: Path) -> dict:
        relative = file.relative_to(directory).as_posix()
        digest = json.loads(file.read_text(encoding='utf-8'))
        output = target / 'data' / relative
        write_json(output, digest)
        atomic_write(output.with_suffix('.md'), markdown(digest))
        return {'path': f'data/{relative}', 'markdown': f'data/{relative[:-5]}.md', 'generated_at': digest['generated_at']}

    archive = []
    for file in sorted((directory / 'digests').glob('????-??-??.json'), reverse=True):
        digest = json.loads(file.read_text(encoding='utf-8'))
        record = publish(file)
        versions = [publish(path) for path in sorted(file.with_suffix('').glob('*.json'), reverse=True)]
        search_parts = [' '.join(row['analysis'][key] for key in ('title', 'summary', 'background', 'importance'))
                        for row in digest['articles']]
        search_parts.extend(note['text'] for note in digest['observation'])
        archive.append(record | {'date': digest['date'], 'count': len(digest['articles']),
                                 'search': ' '.join(search_parts), 'versions': versions})
    source_health = {row.source_id: row.model_dump(mode='json') for row in state.sources}
    today = now.astimezone(SHANGHAI).date()
    day_events = [event for event in state.articles if event.published_at.astimezone(SHANGHAI).date() == today]
    latest_articles = [row.model_dump(mode='json') for row in state.articles
                       if row.published_at >= now - timedelta(days=7)][:140]
    write_json(target / 'data/site.json', {
        'updated_at': state.updated_at.isoformat() if state.updated_at else None,
        'collected_at': state.collected_at.isoformat() if state.collected_at else None,
        'daily_count': len(day_events),
        'verified_count': sum(event.status in {'verified_primary', 'corroborated'} for event in day_events),
        'articles': latest_articles, 'latest_digest': archive[0]['path'] if archive else None, 'archive': archive,
        'sources': [source.model_dump(mode='json') | source_health.get(source.source_id, {}) for source in sources],
        'usage': [state.usage[day].model_dump(mode='json') for day in sorted(state.usage, reverse=True)[:30]],
    })
