// Isolated browser tests. Synthetic articles exist only in this test server.
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.FRONTEND_TEST_MODULE || 'playwright');

const timestamp = '2026-06-02T00:17:00Z';
const date = '2026-06-02';
const article = {
  event_id: 'evt_browser', title: 'Synthetic model release for a browser test', category: 'models',
  status: 'verified_primary', published_at: timestamp, event_at: timestamp, updated_at: null,
  facts: [{ fact_id: 'fact_browser', kind: 'announcement', status: 'verified_primary', evidence_ids: ['ev_browser'] }],
  evidence: [
    { evidence_id: 'ev_browser', source_id: 'source_browser', source_name: '测试机构', tier: 'S', article_kind: 'news',
      url: 'https://example.com/test-only', fetched_at: timestamp, published_at: timestamp,
      title: 'Synthetic model release for a browser test', excerpt: 'A test fixture announces a sample research model.' },
    { evidence_id: 'ev_unsafe', source_id: 'source_unsafe', source_name: '安全测试', tier: 'A', article_kind: 'news',
      url: 'javascript:window.testExecuted=true', fetched_at: timestamp, published_at: timestamp,
      title: 'Unsafe URL smoke check', excerpt: '<img src=x onerror=window.testExecuted=true>' },
  ],
};
const report = {
  date, generated_at: timestamp, window_start: '2026-06-01T00:17:00Z', window_end: timestamp,
  model: 'deepseek-flash', version: '081700-browser', overview: [article.event_id],
  articles: [{ ...article, analysis: { title: '浏览器测试中的模型发布', summary: '测试专用中文摘要。',
    importance: '测试专用解读。', background: '测试专用背景。', category: 'models', score: 8, evidence_ids: ['ev_browser'] } }],
  observation: [{ text: '字样仅用于测试历史搜索。', event_ids: [article.event_id] }],
};
const reportPath = `data/digests/${date}.json`;
const versionPath = `data/digests/${date}/${report.version}.json`;
const source = { source_id: 'source_browser', name: '测试机构', kind: 'rss', category: 'models',
  tier: 'S', status: 'ok', collected: 1, url: 'https://example.com/feed', checked_at: timestamp, last_success_at: timestamp };
const site = {
  updated_at: timestamp, collected_at: timestamp, daily_count: 1, verified_count: 1,
  latest_digest: reportPath, articles: [article], sources: [source], usage: [],
  archive: [{ date, path: reportPath, generated_at: timestamp, count: 1, search: '浏览器测试中的模型发布 测试专用中文摘要 历史搜索',
    markdown: reportPath.replace('.json', '.md'), versions: [{ path: versionPath, markdown: versionPath.replace('.json', '.md'), generated_at: timestamp }] }],
};

async function fixtureServer() {
  const prefix = '/ai-global-daily/';
  const staticFiles = new Map([
    ['', ['index.html', 'text/html; charset=utf-8']],
    ['assets/app.js', ['assets/app.js', 'application/javascript; charset=utf-8']],
    ['assets/style.css', ['assets/style.css', 'text/css; charset=utf-8']],
    ['assets/icon.png', ['assets/icon.png', 'image/png']],
  ]);
  const fixtures = new Map([['data/site.json', site], [reportPath, report], [versionPath, report]]);
  const server = http.createServer(async (request, response) => {
    const requestPath = new URL(request.url, 'http://127.0.0.1').pathname;
    const resource = requestPath.startsWith(prefix) ? requestPath.slice(prefix.length) : null;
    if (fixtures.has(resource)) {
      response.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
      response.end(JSON.stringify(fixtures.get(resource)));
    } else if (staticFiles.has(resource)) {
      const [file, mime] = staticFiles.get(resource);
      const content = await fs.readFile(path.join(__dirname, '..', 'frontend', file));
      response.writeHead(200, { 'Content-Type': mime });
      response.end(content);
    } else {
      response.writeHead(404);
      response.end();
    }
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  return { server, url: `http://127.0.0.1:${server.address().port}${prefix}` };
}

async function checkOverflow(page) {
  const layout = await page.evaluate(() => ({
    width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth,
  }));
  assert.ok(layout.scroll <= layout.width, JSON.stringify(layout));
}

async function checkNavigation(page, url) {
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const response = await page.goto(url);
  assert.ok(response.ok(), `Unexpected response ${response.status()}`);
  await page.getByRole('heading', { name: '全球 AI 情报', exact: true }).waitFor();
  await checkOverflow(page);
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '分类浏览' }).click();
  await page.getByRole('heading', { name: '分类浏览', exact: true }).waitFor();
  await checkOverflow(page);
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '信息源' }).click();
  await page.getByRole('heading', { name: '信息源与运行状态', exact: true }).waitFor();
  await checkOverflow(page);
  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '历史日报' }).click();
  await page.getByRole('heading', { name: '历史日报', exact: true }).waitFor();
  await checkOverflow(page);
  assert.deepEqual(errors, []);
}

async function checkFixtures(page, url) {
  await page.goto(url);
  const selection = page.getByRole('button', { name: /浏览器测试中的模型发布/ }).first();
  await selection.click();
  const dialog = page.getByRole('dialog');
  await dialog.waitFor();
  assert.equal(await dialog.getByRole('link', { name: '打开原始来源' }).getAttribute('href'), 'https://example.com/test-only');
  assert.equal(await dialog.locator('a[href^="javascript:"]').count(), 0);
  assert.equal(await dialog.locator('img').count(), 0);
  assert.equal(await dialog.getByText('<img src=x onerror=window.testExecuted=true>', { exact: true }).count(), 1);
  const evidence = dialog.getByRole('button', { name: '证据 1 · 测试机构' }).first();
  await evidence.click();
  assert.equal(await page.evaluate(() => document.activeElement.id), 'article-evidence-0');
  await checkOverflow(page);
  await page.getByRole('button', { name: '关闭新闻详情' }).click();
  await dialog.waitFor({ state: 'hidden' });
  assert.ok(await selection.evaluate((node) => document.activeElement === node));

  await page.getByRole('button', { name: /Synthetic model release for a browser test/ }).click();
  await dialog.getByText('测试专用中文摘要。', { exact: true }).waitFor();
  await page.getByRole('button', { name: '关闭新闻详情' }).click();
  await dialog.waitFor({ state: 'hidden' });

  await page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '历史日报' }).click();
  const search = page.getByRole('searchbox', { name: '关键词' });
  await search.fill('未找到');
  await page.getByText('没有找到匹配的日报', { exact: true }).waitFor();
  await search.fill('历史搜索');
  await page.getByRole('link', { name: '2026年6月2日' }).click();
  await page.getByRole('heading', { name: '今日观察', exact: true }).waitFor();
  await page.getByRole('combobox', { name: '历史版本' }).selectOption(report.version);
  await page.getByRole('heading', { name: '今日观察', exact: true }).waitFor();
  assert.ok(page.url().endsWith(`/${report.version}`));
  assert.ok((await page.getByRole('link', { name: '下载 Markdown' }).getAttribute('href')).endsWith(versionPath.replace('.json', '.md')));
  await checkOverflow(page);
}

async function run() {
  const deployed = process.env.FRONTEND_BASE_URL;
  const fixture = deployed ? null : await fixtureServer();
  const url = deployed || fixture.url;
  const executablePath = process.env.FRONTEND_CHROMIUM || undefined;
  const browser = await chromium.launch({ executablePath });
  try {
    for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }, { width: 320, height: 640 }]) {
      const page = await browser.newPage({ viewport, isMobile: viewport.width < 500, hasTouch: viewport.width < 500 });
      await checkNavigation(page, url);
      if (fixture) await checkFixtures(page, url);
      if (process.env.FRONTEND_CAPTURE_DIR) {
        await page.goto(url);
        await page.getByRole('heading', { name: '全球 AI 情报', exact: true }).waitFor();
        const folder = process.env.FRONTEND_CAPTURE_DIR;
        await fs.mkdir(folder, { recursive: true });
        await page.screenshot({ path: path.join(folder, `homepage-${viewport.width}.png`), fullPage: true });
      }
      await page.close();
      console.log(`PASS ${viewport.width}px ${deployed ? 'deployed' : 'isolated'}`);
    }
    if (fixture) {
      const page = await browser.newPage();
      await page.route('**/data/site.json', (route) => route.fulfill({ status: 503, body: 'Test unavailable' }));
      await page.goto(url);
      await page.getByText('资讯暂时无法读取', { exact: true }).waitFor();
      await page.unroute('**/data/site.json');
      await page.getByRole('button', { name: '重新加载' }).click();
      await page.getByRole('heading', { name: '最新资讯', exact: true }).waitFor();
      await page.close();
      console.log('PASS temporary data failure and recovery');
    }
  } finally {
    await browser.close();
    fixture?.server.close();
  }
}

run().catch((error) => {
  console.error(error);
  process.exit(1);
});
