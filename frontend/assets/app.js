const categories = {
  models: '大模型', research: 'AI 研究', coding: 'AI 编程', agents: 'AI Agent',
  chips: 'AI 芯片', industry: 'AI 产业', policy: 'AI 政策',
};
const statusLabels = {
  verified_primary: '官方一手', corroborated: '交叉验证', reported: '媒体报道',
  preliminary: '初步研究', unverified: '未核实', ok: '正常', degraded: '部分成功',
  unavailable: '不可用', disabled: '已停用', pending: '待检查',
};
const factLabels = {
  announcement: '官方发布', availability: '官方可用性声明', publisher_report: '来源原始表述',
  author_result: '作者报告的结果', independent_result: '独立验证结果',
};
const sections = [
  ['全球 AI 大事件', ['models', 'agents']],
  ['前沿研究', ['research']],
  ['AI 编程工具', ['coding']],
  ['AI 芯片与基础设施', ['chips']],
  ['全球 AI 产业与政策', ['industry', 'policy']],
];
const localRoot = new URL('./', window.location.href);
const dataRoot = new URL('data/', localRoot);
const main = document.querySelector('main');
const dialog = document.querySelector('dialog');
const detail = document.querySelector('#article-detail');
const numbers = new Intl.NumberFormat('zh-CN');
const shanghai = 'Asia/Shanghai';
const dateFormatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: shanghai, year: 'numeric', month: 'long', day: 'numeric',
});
const timeFormatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: shanghai, year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const digestRequests = new Map();
const liveAnalyses = new Map();
let site;
let returnFocus;
let routeSequence = 0;
let archiveQuery = '';
let archiveDate = '';

function element(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value !== undefined && value !== null) node.textContent = value;
  return node;
}

function link(label, href, className) {
  const anchor = element('a', className, label);
  anchor.href = href;
  return anchor;
}

function safeExternal(value) {
  try {
    const url = new URL(value);
    if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return null;
    return url.href;
  } catch {
    return null;
  }
}

function outgoing(label, value, className) {
  const href = safeExternal(value);
  if (!href) return null;
  const anchor = link(label, href, className);
  anchor.target = '_blank';
  anchor.rel = 'noopener noreferrer';
  return anchor;
}

function dataPath(value) {
  if (typeof value !== 'string' || !value || /^(?:[\\/]|[a-z][a-z0-9+.-]*:)/i.test(value)) return null;
  try {
    const clean = value.replace(/^\.\//, '');
    const url = new URL(clean, clean.startsWith('data/') ? localRoot : dataRoot);
    if (url.origin !== localRoot.origin || !url.pathname.startsWith(dataRoot.pathname)) return null;
    return url.href;
  } catch {
    return null;
  }
}

function formattedTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? '—' : timeFormatter.format(date);
}

function formattedDate(value) {
  if (!value) return '—';
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00+08:00` : value);
  return Number.isNaN(date.valueOf()) ? '—' : dateFormatter.format(date);
}

function time(value, className) {
  if (formattedTime(value) === '—') return element('span', className, '—');
  const node = element('time', className, formattedTime(value));
  node.dateTime = value;
  return node;
}

function badge(status) {
  return element('span', `badge ${Object.hasOwn(statusLabels, status) ? status : 'pending'}`, statusLabels[status] || statusLabels.pending);
}

function empty(title, description) {
  const box = element('div', 'empty-state');
  box.append(element('h3', '', title));
  if (description) box.append(element('p', '', description));
  return box;
}

function pageHead(title, subtitle) {
  const header = element('header', 'page-head');
  header.append(element('h1', '', title));
  if (subtitle) header.append(element('p', '', subtitle));
  return header;
}

function panel(title, extra, className) {
  const section = element('section', ['panel', className].filter(Boolean).join(' '));
  const header = element('div', 'section-head');
  header.append(element('h2', '', title));
  if (extra) header.append(extra);
  section.append(header);
  return section;
}

async function json(url) {
  const response = await fetch(url, { cache: 'no-cache', credentials: 'same-origin' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function digestAt(path) {
  const url = dataPath(path);
  if (!url) return Promise.reject(new Error('Invalid digest path'));
  if (!digestRequests.has(url)) {
    digestRequests.set(url, json(url).catch((error) => {
      digestRequests.delete(url);
      throw error;
    }));
  }
  return digestRequests.get(url);
}

function articleHeading(article) {
  return article.analysis?.title || article.title;
}

function analysisText(value) {
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.map(analysisText).filter(Boolean).join(' ');
  if (value && typeof value === 'object') return value.text || '';
  return '';
}

function articleCategory(article) {
  return article.analysis?.category || article.category;
}

function button(label, className, onClick) {
  const node = element('button', className, label);
  node.type = 'button';
  node.addEventListener('click', onClick);
  return node;
}

function articleCard(article) {
  const item = element('li', 'article-item');
  const open = button('', 'article-open', () => openArticle(article));
  const labels = element('span', 'article-labels');
  labels.append(badge(article.status), element('span', 'meta', categories[articleCategory(article)] || 'AI 资讯'));
  const summary = analysisText(article.analysis?.summary);
  const source = article.evidence?.[0]?.source_name;
  const metadata = [source, formattedTime(article.published_at)].filter(Boolean).join(' · ');
  open.append(labels, element('span', 'article-title', articleHeading(article)));
  if (summary) open.append(element('span', 'article-summary', summary));
  if (metadata) open.append(element('span', 'meta', metadata));
  item.append(open);
  return item;
}

function articleList(articles, emptyTitle = '暂无符合条件的资讯') {
  if (!articles.length) return empty(emptyTitle);
  const list = element('ul', 'article-list');
  for (const article of articles) list.append(articleCard(article));
  return list;
}

function overview(digest) {
  const articles = new Map(digest.articles.map((article) => [article.event_id, article]));
  const selected = digest.overview.map((id) => articles.get(id)).filter(Boolean);
  if (!selected.length) return empty('本期没有精选速览');
  const list = element('ol', 'overview-list');
  for (const article of selected) {
    const item = element('li');
    const entry = button('', '', () => openArticle(article));
    const summary = analysisText(article.analysis?.summary);
    entry.append(element('span', 'article-title', articleHeading(article)));
    if (summary) entry.append(element('span', 'article-summary', summary));
    item.append(entry);
    list.append(item);
  }
  return list;
}

function categoryGrid(selected, includeAll = false) {
  const counts = Object.fromEntries(Object.keys(categories).map((key) => [key, 0]));
  for (const article of site.articles) if (Object.hasOwn(counts, article.category)) counts[article.category] += 1;
  const list = element('ul', 'category-grid');
  const items = includeAll ? [['all', '全部'], ...Object.entries(categories)] : Object.entries(categories);
  for (const [key, label] of items) {
    const item = element('li');
    const anchor = link(label, `#category/${key}`);
    if (key === selected) anchor.setAttribute('aria-current', 'page');
    const count = key === 'all' ? site.articles.length : counts[key];
    anchor.append(element('span', '', numbers.format(count)));
    item.append(anchor);
    list.append(item);
  }
  return list;
}

function statistics() {
  const group = element('div', 'stats');
  const verified = site.verified_count;
  const values = [
    ['今日新闻', site.collected_at ? numbers.format(site.daily_count) : '—', ''],
    ['已核查新闻', site.collected_at ? numbers.format(verified) : '—', 'is-signal'],
    ['最后成功更新时间', formattedTime(site.updated_at || site.collected_at), 'is-date'],
  ];
  for (const [label, value, modifier] of values) {
    const stat = element('div', 'stat');
    stat.append(element('span', 'stat-label', label), element('span', `stat-number ${modifier}`, value));
    group.append(stat);
  }
  return group;
}

function showHome(sequence) {
  const currentDate = formattedDate(new Date().toISOString());
  const hero = element('section', 'hero');
  const graphic = element('div', 'hero-graphic');
  graphic.setAttribute('aria-hidden', 'true');
  graphic.append(element('div', 'orb'), element('div', 'orbit'));
  const content = element('div', 'hero-content');
  const actions = element('div', 'hero-actions');
  const latest = site.archive[0];
  if (latest) actions.append(link('阅读最新日报', `#digest/${encodeURIComponent(latest.date)}`, 'button button-primary'));
  actions.append(link('浏览实时资讯', '#category/all', latest ? 'button' : 'button button-primary'));
  content.append(element('div', 'eyebrow', `${currentDate} · 北京时间`), element('h1', '', '全球 AI 情报'),
    element('p', '', '跟踪模型、研究、开发工具与全球 AI 政策。每条可读资讯均附原始来源和核查状态。'), actions);
  hero.append(graphic, content);

  const dashboard = element('div', 'dashboard');
  const stream = element('div', 'dashboard-main');
  const sidebar = element('aside', 'side-stack');
  const featured = panel('今日精选', null, 'featured-panel');
  const quick = panel('今日 AI 速览', null, 'overview-panel');
  const featuredContent = element('div');
  const quickContent = element('div');
  featured.append(featuredContent);
  quick.append(quickContent);
  const recent = panel('最新资讯', link('浏览全部资讯', '#category/all'), 'latest-panel');
  recent.append(articleList(site.articles.slice(0, 10), '暂无已通过核查的资讯'));
  const category = panel('按主题查看', null, 'categories-panel');
  category.append(categoryGrid());
  stream.append(featured, recent);
  sidebar.append(quick, category);
  dashboard.append(stream, sidebar);
  main.replaceChildren(hero, statistics(), dashboard);

  const digestPath = site.latest_digest || latest?.path;
  if (!digestPath) {
    featuredContent.append(empty('等待首份正式日报', '今日精选会在日报生成后显示。'));
    quickContent.append(empty('暂无正式速览'));
    return;
  }
  featuredContent.append(empty('正在加载当期精选'));
  quickContent.append(empty('正在加载速览'));
  digestAt(digestPath).then((digest) => {
    if (sequence !== routeSequence) return;
    const selected = digest.overview.map((id) => digest.articles.find((article) => article.event_id === id)).filter(Boolean);
    const date = formattedDate(digest.date);
    const isToday = date === currentDate;
    featured.querySelector('h2').textContent = isToday ? '今日精选' : '最近一期精选';
    quick.querySelector('h2').textContent = isToday ? '今日 AI 速览' : '最近一期 AI 速览';
    featured.querySelector('.section-head').append(link(date, `#digest/${encodeURIComponent(digest.date)}`));
    quick.querySelector('.section-head').append(element('span', 'meta', date));
    featuredContent.replaceChildren(articleList(selected.length ? selected.slice(0, 3) : digest.articles.slice(0, 3), '本期没有入选新闻'));
    quickContent.replaceChildren(overview(digest));
  }).catch(() => {
    if (sequence !== routeSequence) return;
    featuredContent.replaceChildren(empty('近期日报暂未加载', '仍可查看下方最新资讯。'));
    quickContent.replaceChildren(empty('暂无可读速览'));
  });
}

function showCategory(key) {
  const selected = Object.hasOwn(categories, key) ? key : 'all';
  const items = site.articles.filter((article) => selected === 'all' || selected === article.category);
  const nav = element('nav', 'category-nav');
  nav.setAttribute('aria-label', '新闻分类');
  nav.append(categoryGrid(selected, true));
  const feed = panel(selected === 'all' ? '全部资讯' : categories[selected], element('span', 'meta', `${numbers.format(items.length)} 条`));
  feed.append(articleList(items));
  main.replaceChildren(pageHead('分类浏览'), nav, feed);
}

function field(label, control, className) {
  const wrapper = element('label', `field ${className || ''}`);
  wrapper.append(element('span', '', label), control);
  return wrapper;
}

function showArchive() {
  const listPanel = panel('日报档案');
  const toolbar = element('div', 'toolbar');
  const search = element('input');
  search.type = 'search';
  search.placeholder = '标题、摘要、观察或日期';
  search.value = archiveQuery;
  const date = element('input');
  date.type = 'date';
  date.value = archiveDate;
  const result = element('p', 'meta filter-result');
  result.setAttribute('role', 'status');
  const list = element('div');
  const reset = button('清除筛选', 'button', () => {
    search.value = '';
    date.value = '';
    refresh();
    search.focus();
  });
  toolbar.append(field('关键词', search, 'field-search'), field('按日期', date, 'field-date'), reset);
  listPanel.append(toolbar, result, list);
  const refresh = () => {
    archiveQuery = search.value;
    archiveDate = date.value;
    const terms = archiveQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const records = site.archive.filter((entry) => {
      const searchable = `${entry.date} ${Array.isArray(entry.search) ? entry.search.join(' ') : entry.search || ''}`.toLowerCase();
      return (!archiveDate || entry.date === archiveDate) && terms.every((term) => searchable.includes(term));
    });
    reset.hidden = !archiveQuery && !archiveDate;
    result.textContent = `${numbers.format(records.length)} 期日报`;
    if (!records.length) {
      list.replaceChildren(site.archive.length ? empty('没有找到匹配的日报', '可以换个关键词或清除日期筛选。') : empty('历史档案尚无日报'));
      return;
    }
    const entries = element('ul', 'date-list');
    for (const entry of records) {
      const row = element('li');
      const dateLink = link(formattedDate(entry.date), `#digest/${encodeURIComponent(entry.date)}`);
      const versionCount = Array.isArray(entry.versions) ? entry.versions.length : 0;
      row.append(dateLink, element('span', 'meta', `${numbers.format(entry.count)} 条资讯${versionCount ? ` · ${versionCount} 个版本` : ''}`));
      entries.append(row);
    }
    list.replaceChildren(entries);
  };
  search.addEventListener('input', refresh);
  date.addEventListener('input', refresh);
  refresh();
  main.replaceChildren(pageHead('历史日报', '按日期回顾每期报道与证据。'), listPanel);
}

function digestRoute(date, version) {
  return `#digest/${encodeURIComponent(date)}${version ? `/${encodeURIComponent(version)}` : ''}`;
}

function versionId(record) {
  return record.path.split('/').at(-1).replace(/\.json$/, '');
}

async function showDigest(date, version, sequence) {
  const archive = site.archive.find((entry) => entry.date === date);
  const back = link('返回历史日报', '#archive', 'button');
  if (!archive) {
    main.replaceChildren(pageHead('日报未找到'), back);
    return;
  }
  const versions = archive.versions || [];
  const selected = version ? versions.find((entry) => versionId(entry) === version) : archive;
  const hero = pageHead(`${formattedDate(date)} AI 日报`);
  const tools = element('div', 'digest-tools');
  tools.append(back);
  if (versions.length) {
    const picker = element('select');
    const latest = element('option', '', '最新版本');
    latest.value = '';
    picker.append(latest);
    versions.forEach((entry) => {
      const option = element('option', '', `存档于 ${formattedTime(entry.generated_at)}`);
      option.value = versionId(entry);
      picker.append(option);
    });
    picker.value = version || '';
    picker.addEventListener('change', () => { window.location.hash = digestRoute(date, picker.value); });
    tools.append(field('历史版本', picker));
  }
  const markdown = dataPath(selected?.markdown);
  if (markdown) {
    const download = link('下载 Markdown', markdown, 'button');
    download.download = '';
    tools.append(download);
  }
  const content = element('div', 'digest-pages');
  content.append(empty('正在读取日报'));
  main.replaceChildren(hero, tools, content);

  try {
    const digest = await digestAt(selected?.path);
    if (sequence !== routeSequence) return;
    const metadata = [
      `生成于 ${formattedTime(digest.generated_at)}`,
      digest.window_start && digest.window_end ? `覆盖 ${formattedTime(digest.window_start)} 至 ${formattedTime(digest.window_end)}` : '',
      digest.model || '',
    ];
    hero.append(element('p', '', metadata.filter(Boolean).join(' · ')));
    const whole = [panel('今日 AI 速览')];
    whole[0].append(overview(digest));
    for (const [title, sectionCategories] of sections) {
      const section = panel(title);
      const articles = digest.articles.filter((article) => sectionCategories.includes(articleCategory(article)));
      section.append(articleList(articles, '本期无入选资讯'));
      whole.push(section);
    }
    const observations = panel('今日观察', element('span', 'badge preliminary', 'DeepSeek 分析'));
    const analysis = digest.observation || [];
    if (!analysis.length) observations.append(empty('本期无趋势观察'));
    for (const note of analysis) {
      const row = element('div', 'observation');
      row.append(element('p', '', analysisText(note)));
      const references = element('div', 'references');
      for (const id of note.event_ids || []) {
        const article = digest.articles.find((item) => item.event_id === id);
        if (article) references.append(button(articleHeading(article), 'button', () => openArticle(article)));
      }
      if (references.childElementCount) row.append(references);
      observations.append(row);
    }
    whole.push(observations);
    content.replaceChildren(...whole);
  } catch {
    if (sequence !== routeSequence) return;
    const failure = empty('这份日报暂时无法读取');
    failure.append(button('重试', 'button', () => showDigest(date, version, sequence)));
    content.replaceChildren(failure);
  }
}

function sourceState(source) {
  return source.status || (source.enabled === false ? 'disabled' : 'pending');
}

function usagePanel() {
  const section = panel('DeepSeek API 使用量');
  if (!site.usage.length) {
    section.append(empty('暂无公开用量记录'));
  } else {
    const list = element('div', 'usage-list');
    const metrics = [['requests', '请求'], ['prompt_tokens', '输入 token'], ['completion_tokens', '输出 token'], ['total_tokens', '总 token']];
    const entries = [...site.usage].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 14);
    for (const entry of entries) {
      const row = element('dl', 'usage-row');
      row.append(element('dt', '', formattedDate(entry.date)));
      for (const [key, label] of metrics) {
        const cell = element('dd');
        cell.append(element('span', '', label), element('span', '', numbers.format(entry[key] || 0)));
        row.append(cell);
      }
      list.append(row);
    }
    section.append(list);
  }
  section.append(outgoing('DeepSeek 官方定价', 'https://api-docs.deepseek.com/quick_start/pricing/', 'meta'));
  return section;
}

function showSources() {
  const sources = panel('来源目录');
  const filters = element('div', 'toolbar');
  const selector = element('select');
  for (const [key, label] of [['all', '全部状态'], ['ok', '正常'], ['degraded', '部分成功'], ['unavailable', '不可用'], ['disabled', '已停用'], ['pending', '待检查']]) {
    const option = element('option', '', label);
    option.value = key;
    selector.append(option);
  }
  const result = element('span', 'meta');
  result.setAttribute('role', 'status');
  filters.append(field('运行状态', selector, 'field-date'), result);
  const sourceList = element('div');
  sources.append(filters, sourceList);

  const refresh = () => {
    const items = site.sources.filter((source) => selector.value === 'all' || sourceState(source) === selector.value);
    result.textContent = `${numbers.format(items.length)} 个来源`;
    if (!items.length) {
      sourceList.replaceChildren(empty('没有匹配的来源'));
      return;
    }
    const grid = element('ul', 'source-grid');
    for (const source of items) {
      const item = element('li', 'source-card');
      const labels = element('div', 'article-labels');
      labels.append(badge(sourceState(source)), element('span', 'badge', `${source.tier} 级`));
      const category = categories[source.category] || 'AI 资讯';
      labels.append(element('span', 'meta', category));
      const lastSuccess = element('p', 'meta');
      lastSuccess.append('最近成功采集 ', time(source.last_success_at));
      const checked = element('p', 'meta');
      checked.append('最近检查 ', time(source.checked_at));
      item.append(labels, element('h3', '', source.name), lastSuccess, checked);
      if (source.detail) item.append(element('p', 'meta', source.detail));
      if (source.note && source.note !== source.detail) item.append(element('p', 'meta', source.note));
      const anchor = outgoing('打开信息源', source.url, 'source-link');
      if (anchor) item.append(anchor);
      grid.append(item);
    }
    sourceList.replaceChildren(grid);
  };

  selector.addEventListener('change', refresh);
  refresh();
  const body = element('div', 'digest-pages');
  body.append(sources, usagePanel());
  main.replaceChildren(pageHead('信息源与运行状态', 'S 级为官方一手资料，A 级为审核过的可靠媒体，B 级供线索发现。'), body);
}

function detailBlock(title) {
  const section = element('section', 'detail-block');
  section.append(element('h3', '', title));
  return section;
}

function evidenceReferences(ids, evidenceById) {
  const refs = element('div', 'references');
  for (const id of new Set(Array.isArray(ids) ? ids : [])) {
    if (!evidenceById.has(id)) continue;
    const evidence = evidenceById.get(id);
    const targetId = evidence.domId;
    const node = button(evidence.label, 'button', () => {
      const target = document.getElementById(targetId);
      target?.scrollIntoView({ block: 'center' });
      target?.focus({ preventScroll: true });
    });
    refs.append(node);
  }
  return refs;
}

function detailFacts(title, facts, evidenceById) {
  const region = detailBlock(title);
  if (!facts.length) {
    region.append(element('p', 'muted', '暂无该类陈述。'));
    return region;
  }
  const list = element('ul', 'fact-list');
  for (const fact of facts) {
    const item = element('li');
    const label = element('div', 'article-labels');
    label.append(element('strong', '', factLabels[fact.kind] || '来源陈述'), badge(fact.status));
    item.append(label);
    if (fact.text) item.append(element('p', '', fact.text));
    for (const id of fact.evidence_ids) {
      const evidence = evidenceById.get(id);
      if (evidence?.excerpt) item.append(element('blockquote', '', evidence.excerpt));
    }
    if (fact.uncertainty) item.append(element('p', 'meta', fact.uncertainty));
    const refs = evidenceReferences(fact.evidence_ids, evidenceById);
    if (refs.childElementCount) item.append(refs);
    list.append(item);
  }
  region.append(list);
  return region;
}

function openArticle(article) {
  const existing = liveAnalyses.get(article.event_id);
  if (!article.analysis && existing) {
    const available = new Set(article.evidence.map((entry) => entry.evidence_id));
    if (existing.evidence_ids.every((id) => available.has(id))) article = { ...article, analysis: existing };
  }
  returnFocus = document.activeElement;
  const caption = element('div', 'article-labels');
  caption.append(badge(article.status), element('span', 'meta', categories[articleCategory(article)] || 'AI 资讯'));
  const title = element('h2', '', articleHeading(article));
  title.id = 'article-title';
  const metadata = element('div', 'detail-meta-list');
  const publication = element('p', 'meta');
  publication.append('发布时间 ', time(article.published_at));
  metadata.append(publication);
  if (article.event_at) {
    const occurred = element('p', 'meta');
    occurred.append('事件时间 ', time(article.event_at));
    metadata.append(occurred);
  }
  if (article.updated_at) {
    const update = element('p', 'meta');
    update.append('来源更新时间 ', time(article.updated_at));
    metadata.append(update);
  }

  const articleEvidence = article.evidence || [];
  const sourcesByArticle = new Map();
  const evidenceById = new Map();
  articleEvidence.forEach((entry, index) => {
    if (!sourcesByArticle.has(entry.url)) sourcesByArticle.set(entry.url, entry);
    evidenceById.set(entry.evidence_id, { ...entry, domId: `article-evidence-${index}`, label: `证据 ${index + 1} · ${entry.source_name}` });
  });
  const original = articleEvidence.find((item) => item.tier === 'S') || articleEvidence[0];
  const originalURL = original ? outgoing('打开原始来源', original.url, 'button') : null;
  const actions = element('div', 'references');
  if (originalURL) actions.append(originalURL);
  const columns = [caption, title, metadata];
  if (article.analysis?.title && article.title !== article.analysis.title) {
    columns.push(element('p', 'meta', `原文标题 ${article.title}`));
  }
  if (actions.childElementCount) columns.push(actions);

  if (article.analysis) {
    const explanation = [['中文摘要', article.analysis.summary], ['事件背景', article.analysis.background], ['值得关注的原因', article.analysis.importance]];
    for (const [label, value] of explanation) {
      const text = analysisText(value);
      if (!text) continue;
      const block = detailBlock(label);
      block.append(element('p', '', text));
      if (label !== '中文摘要') block.append(element('p', 'meta', 'DeepSeek 分析'));
      const refs = evidenceReferences(value?.evidence_ids || article.analysis.evidence_ids, evidenceById);
      if (refs.childElementCount) block.append(refs);
      columns.push(block);
    }
  } else {
    const pending = detailBlock('中文分析');
    pending.append(element('p', 'muted', '该资讯当前收录于实时资讯。入选正式日报后会附上中文分析。'));
    columns.push(pending);
  }

  const facts = article.facts || [];
  const established = new Set(['verified_primary', 'corroborated']);
  const confirmed = facts.filter((fact) => established.has(fact.status));
  const pending = facts.filter((fact) => !established.has(fact.status));
  columns.push(detailFacts('已确认事实', confirmed, evidenceById), detailFacts('待核实与局限性', pending, evidenceById));

  const evidencePanel = detailBlock('原始证据');
  const evidenceList = element('ul', 'evidence-list');
  for (const entry of evidenceById.values()) {
    const item = element('li');
    item.id = entry.domId;
    item.tabIndex = -1;
    const anchor = outgoing(entry.label, entry.url);
    item.append(anchor || element('strong', '', entry.label));
    const evidenceMetadata = element('p', 'meta');
    evidenceMetadata.append(`${entry.tier} 级 · 发布 `, time(entry.published_at), ' · 获取 ', time(entry.fetched_at));
    if (entry.article_kind === 'preprint') evidenceMetadata.append(' · 预印本');
    item.append(evidenceMetadata);
    if (entry.excerpt) item.append(element('blockquote', '', entry.excerpt));
    evidenceList.append(item);
  }
  evidencePanel.append(evidenceList);
  columns.push(evidencePanel);

  const additional = detailBlock('其他来源与相关报道');
  for (const item of sourcesByArticle.values()) {
    if (item.url === original?.url) continue;
    const anchor = outgoing(`${item.source_name} · ${item.title}`, item.url);
    if (anchor) additional.append(anchor);
  }
  if (additional.childElementCount === 1) additional.append(element('p', 'muted', '本条暂无其他报道记录。'));
  columns.push(additional);
  detail.replaceChildren(...columns);
  dialog.showModal();
  dialog.scrollTop = 0;
  document.body.classList.add('dialog-open');
}

function route(moveFocus = false) {
  if (!site) return;
  const sequence = ++routeSequence;
  const parts = window.location.hash.slice(1).split('/');
  let routeName = parts[0];
  let item, version;
  try {
    item = decodeURIComponent(parts[1] || '');
    version = decodeURIComponent(parts[2] || '');
  } catch {
    routeName = 'home';
  }
  if (dialog.open) dialog.close();
  if (routeName === 'archive') showArchive();
  else if (routeName === 'sources') showSources();
  else if (routeName === 'digest') showDigest(item, version, sequence);
  else if (routeName === 'category') showCategory(item);
  else {
    routeName = 'home';
    showHome(sequence);
  }
  for (const anchor of document.querySelectorAll('[data-nav]')) {
    if (anchor.dataset.nav === (routeName === 'digest' ? 'archive' : routeName)) anchor.setAttribute('aria-current', 'page');
    else anchor.removeAttribute('aria-current');
  }
  const title = main.querySelector('h1')?.textContent;
  document.title = title ? `${title} · AI Global Daily` : 'AI Global Daily';
  if (moveFocus) {
    window.scrollTo(0, 0);
    main.focus({ preventScroll: true });
  }
}

async function loadSite() {
  try {
    const result = await json(new URL('site.json', dataRoot));
    if (!result || typeof result !== 'object') throw new Error('Invalid site index');
    site = {
      ...result,
      articles: Array.isArray(result.articles) ? result.articles : [],
      sources: Array.isArray(result.sources) ? result.sources : [],
      archive: Array.isArray(result.archive) ? [...result.archive].sort((a, b) => b.date.localeCompare(a.date)) : [],
      usage: Array.isArray(result.usage) ? result.usage : [],
    };
    const latest = site.latest_digest || site.archive[0]?.path;
    liveAnalyses.clear();
    if (latest) {
      digestAt(latest).then((digest) => {
        for (const article of digest.articles ?? []) {
          if (article.analysis?.evidence_ids?.length) liveAnalyses.set(article.event_id, article.analysis);
        }
      }).catch(() => {});
    }
    route();
  } catch {
    const failure = empty('资讯暂时无法读取', '网页仍可访问。请稍后重试。');
    failure.append(button('重新加载', 'button', loadSite));
    main.replaceChildren(pageHead('全球 AI 情报'), failure);
  }
}

document.querySelector('.close-button').addEventListener('click', () => dialog.close());
document.querySelector('.skip-link').addEventListener('click', (event) => {
  event.preventDefault();
  main.focus();
});
dialog.addEventListener('close', () => {
  document.body.classList.remove('dialog-open');
  if (returnFocus instanceof HTMLElement && returnFocus.isConnected) returnFocus.focus();
});
window.addEventListener('hashchange', () => route(true));
loadSite();
