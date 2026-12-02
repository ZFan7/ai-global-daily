"""Generate and archive a Chinese issue from qualified evidence."""

import json
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from .llm import compose, event_fingerprint, model_name, prepare_events
from .models import SHANGHAI
from .processors import in_window
from .storage import State, Usage, atomic_write, save_state, write_json

CATEGORIES = {
    'models': '大模型', 'research': '前沿研究', 'coding': 'AI 编程工具', 'agents': 'AI Agent',
    'chips': 'AI 芯片与基础设施', 'industry': 'AI 产业', 'policy': 'AI 政策',
}
STATUSES = {'verified_primary': '官方一手', 'corroborated': '交叉验证', 'reported': '媒体报道',
            'preliminary': '初步研究', 'unverified': '未核实'}
KINDS = {'announcement': '机构发布', 'availability': '上线表述', 'publisher_report': '来源报道',
         'author_result': '来源自报结果', 'independent_result': '独立结果'}


def markdown_text(value: str) -> str:
    value = ' '.join(value.split()).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return value.translate(str.maketrans({character: '\\' + character for character in '\\`*_{}[]()#+!|'}))


def format_time(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M 北京时间')


def markdown(digest: dict) -> str:
    articles = {row['event_id']: row for row in digest['articles']}
    lines = [f"# AI Global Daily · {digest['date']}", '',
             f"采集窗口 {format_time(digest['window_start'])} 至 {format_time(digest['window_end'])}", '',
             f"生成于 {format_time(digest['generated_at'])} · 版本 `{digest['version']}`", '', '## 今日 AI 速览', '']
    for key in digest['overview']:
        analysis = articles[key]['analysis']
        lines.append(f"- **{markdown_text(analysis['title'])}** · {markdown_text(analysis['summary'])}")
    if not digest['overview']:
        lines.append('当前窗口没有符合发布条件的资讯。')
    sections = [
        ('全球 AI 大事件', {'models', 'agents'}), ('前沿研究', {'research'}), ('AI 编程工具', {'coding'}),
        ('AI 芯片与基础设施', {'chips'}), ('全球 AI 产业与政策', {'industry', 'policy'}),
    ]
    for name, categories in sections:
        lines.extend(['', f'## {name}', ''])
        selected = [row for row in articles.values() if row['analysis']['category'] in categories]
        if not selected:
            lines.append('暂无入选资讯。')
        for row in selected:
            analysis = row['analysis']
            lines.extend([f"### {markdown_text(analysis['title'])}", '',
                          f"{STATUSES[row['status']]} · 发布于 {format_time(row['published_at'])}", ''])
            if row['event_at']:
                lines.extend([f"事件时间 {format_time(row['event_at'])}", ''])
            lines.extend([markdown_text(analysis['summary']), '', f"背景 · {markdown_text(analysis['background'])}", '',
                          f"关注原因（分析） · {markdown_text(analysis['importance'])}", '',
                          '证据与核查边界', ''])
            for fact in row['facts']:
                refs = '、'.join(f"`{key}`" for key in fact['evidence_ids'])
                lines.append(f"- {KINDS[fact['kind']]} · {STATUSES[fact['status']]} · {refs}。{fact['uncertainty']}")
            lines.extend(['', '来源及原文摘录', ''])
            for item in row['evidence']:
                lines.append(f"- `{item['evidence_id']}` [{markdown_text(item['source_name'])} · {item['tier']}](<{item['url']}>)"
                             f" · {markdown_text(item['excerpt'])}")
            lines.append('')
    lines.extend(['', '## 今日观察', '', '以下为模型分析。', ''])
    for note in digest['observation']:
        titles = '、'.join(markdown_text(articles[key]['analysis']['title']) for key in note['event_ids'])
        lines.append(f"- {markdown_text(note['text'])}（参照 {titles}）")
    if not digest['observation']:
        lines.append('本期暂无趋势分析。')
    return '\n'.join(lines).rstrip() + '\n'


def exclude_repeats(events, directory: Path, day: str, cutoff: datetime):
    earlier = sorted((path for path in (directory / 'digests').glob('????-??-??.json') if path.stem < day),
                     reverse=True)[:7]
    published = {}
    for file in earlier:
        digest = json.loads(file.read_text(encoding='utf-8'))
        for row in digest['articles']:
            published.setdefault(row['event_id'], row)

    result = []
    start = cutoff - timedelta(hours=24)
    for event in events:
        previous = published.get(event.event_id)
        if previous is None:
            result.append(event)
            continue
        confirmed_launch = {'verified_primary', 'corroborated'}
        if any(fact['kind'] == 'availability' and fact['status'] in confirmed_launch for fact in previous['facts']):
            continue
        availability_refs = {key for fact in event.facts if fact.kind == 'availability' and fact.status in confirmed_launch
                             for key in fact.evidence_ids}
        new_launch = any(item.evidence_id in availability_refs and item.tier == 'S' and start <= item.published_at <= cutoff
                         for item in event.evidence)
        if new_launch or (event.material_update_at and start <= event.material_update_at <= cutoff):
            result.append(event)
    return result


def generate(directory: Path, state: State, cutoff: datetime, now: datetime, *, client=None) -> bool:
    model = model_name()
    day = cutoff.astimezone(SHANGHAI).date().isoformat()
    events = exclude_repeats(in_window(state.articles, cutoff), directory, day, cutoff)
    selected, _, _ = prepare_events(events, model, state.analysis_cache)
    fingerprint = sha256('\n'.join([model, day, *sorted(event_fingerprint(event, model)
                                                          for event in selected.values())]).encode()).hexdigest()
    latest = directory / 'digests' / f'{day}.json'
    if latest.is_file() and json.loads(latest.read_text(encoding='utf-8'))['fingerprint'] == fingerprint:
        return False
    if latest.is_file() and not selected:
        return False
    usage_day = now.astimezone(SHANGHAI).date()
    usage = state.usage.setdefault(usage_day.isoformat(), Usage(date=usage_day))
    items, overview, observation = compose(events, model, state.analysis_cache, usage,
                                           lambda: save_state(directory, state), client=client)
    rows = [event.model_dump(mode='json') | {'analysis': analysis.model_dump(mode='json')} for event, analysis in items]
    digest = {
        'date': day, 'generated_at': now.isoformat(), 'window_start': (cutoff - timedelta(hours=24)).isoformat(),
        'window_end': cutoff.isoformat(), 'model': model if rows else None, 'fingerprint': fingerprint,
        'overview': overview, 'articles': rows, 'observation': [item.model_dump(mode='json') for item in observation],
    }
    version = now.astimezone(SHANGHAI).strftime('%H%M%S') + '-' + fingerprint[:12]
    digest['version'] = version
    version_path = directory / 'digests' / day / f'{version}.json'
    report = markdown(digest)
    atomic_write(version_path.with_suffix('.md'), report)
    write_json(version_path, digest)
    atomic_write(latest.with_suffix('.md'), report)
    write_json(latest, digest)
    state.analysis_cache = dict(list(state.analysis_cache.items())[-300:])
    save_state(directory, state)
    return True
