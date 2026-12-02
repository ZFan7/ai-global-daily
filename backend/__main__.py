"""Command line entry points used by local development and GitHub Actions."""

import argparse
import asyncio
import os
import sys
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

from dotenv import load_dotenv

from .digests import generate
from .llm import DigestError
from .models import SHANGHAI
from .processors import merge_events
from .site import build
from .storage import load_state, save_state
from .verification import verify_article


def scheduled_cutoff(now: datetime) -> datetime:
    local = now.astimezone(SHANGHAI)
    target = datetime.combine(local.date(), time(8, 17), SHANGHAI)
    if target > local:
        target -= timedelta(days=1)
    return target.astimezone(UTC)


def collect_state(directory, state, articles, statuses, sources, now):
    catalog = {row.source_id: row for row in sources}
    previous = {row.source_id: row for row in state.sources}
    for row in statuses:
        if row.last_success_at is None and row.source_id in previous:
            row.last_success_at = previous[row.source_id].last_success_at
        if row.status == 'ok':
            row.last_success_at = row.checked_at
    state.sources = statuses
    qualified = [news for article in articles if article.source_id in catalog
                 if (news := verify_article(article, catalog[article.source_id])) is not None]
    usable = any(row.status == 'ok' for row in statuses) or bool(qualified)
    if usable:
        updated = [row for row in merge_events(state.articles, qualified)
                   if max(row.published_at, row.updated_at or row.published_at) >= now - timedelta(days=35)]
        if state.articles != updated or state.updated_at is None:
            state.updated_at = now
        state.articles = updated
        state.collected_at = now
    save_state(directory, state)
    return usable, len(qualified)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='AI Global Daily news pipeline')
    parser.add_argument('command', choices=['collect', 'audit', 'digest', 'build'])
    parser.add_argument('--scheduled', action='store_true', help='Use the latest Beijing 08:17 editorial cutoff')
    parser.add_argument('--data', type=Path, default=Path('data'))
    parser.add_argument('--config', type=Path, default=Path('config/sources.yaml'))
    parser.add_argument('--frontend', type=Path, default=Path('frontend'))
    parser.add_argument('--target', type=Path, default=Path('dist'))
    args = parser.parse_args(argv)
    load_dotenv()
    now = datetime.now(UTC)
    cutoff = scheduled_cutoff(now) if args.scheduled else now
    state = load_state(args.data) if args.command != 'audit' else None
    if args.command == 'digest':
        if state.collected_at is None or state.collected_at < now - timedelta(hours=3):
            print('最近三小时内没有成功采集，保留已发布日报。', file=sys.stderr)
            return 1
        try:
            changed = generate(args.data, state, cutoff, now)
        except (DigestError, ValueError) as exc:
            print(f'日报未更新。{exc}', file=sys.stderr)
            return 1
        print('日报已写入 JSON 和 Markdown。' if changed else '日报的有效证据无变化。')
        return 0

    from .collectors import collect, load_sources

    sources = load_sources(args.config)
    if args.command == 'build':
        build(args.frontend, args.data, args.target, state, sources, now)
        print(f'Pages 构建完成 {args.target}')
        return 0
    since = cutoff - timedelta(hours=24)
    articles, statuses = asyncio.run(collect(sources, now, since=since))
    for row in statuses:
        print(f'{row.source_id}: {row.status}; {row.collected} articles; {row.detail}')
    if args.command == 'audit':
        return 0 if any(row.status == 'ok' for row in statuses) else 1
    usable, qualified = collect_state(args.data, state, articles, statuses, sources, now)
    print(f'提取 {len(articles)} 条，通过证据门槛 {qualified} 条，活跃事件 {len(state.articles)} 条。')
    return 0 if usable else 1


if __name__ == '__main__':
    if os.name == 'nt':
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    raise SystemExit(main())
