# AI Global Daily 验收记录

## 本地检查

- 41 项 Python 回归测试通过，覆盖 RSS、网页提取、发布时间、URL 清洗、24 小时时间窗口、来源分级、证据对应、正式发布门槛、事件去重和合并，以及重叠期次去重、原文出现新上线证据后的重新入选。
- 隔离端到端测试以 HTTP Mock 覆盖采集、核查、OpenAI SDK 兼容请求、DeepSeek JSON 校验、Markdown/JSON 历史快照和静态网站构建。
- 异常测试验证无证据跳过，拦截虚构链接、外来证据 ID、虚构数字和不合规 JSON，网络失败时保留已有日报。
- Chromium 测试在 1440、390 和 320 像素视口检查布局，覆盖分类、证据跳转、键盘焦点、历史搜索、版本切换、Markdown 下载链接及数据暂不可用时的恢复。
- 工作流路由测试执行配置中的脚本，覆盖两种定时触发、三种手动模式及无效模式。`actionlint` 1.7.12 检查通过，单独排除了该版本对 GitHub 官方 `concurrency.queue` 字段的误报。[GitHub Actions 并发配置](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)

## 来源实测

- 2026 年 12 月 2 日 23:39（北京时间）全量探测了 39 个入口。25 个正常，8 个部分成功，1 个不可用，5 个停用。筛得 12 篇可匹配的原文，来自 arXiv、AMD、Google DeepMind、MIT 和 MIT Technology Review。Reuters 公共入口返回 401，AP 返回 403，Financial Times 的 RSS 可访问但抽查原文返回 403。Qwen 和 NVIDIA Research 的部分入口返回页面，静态响应缺少可从正文核实的文章链接。
- 后续补充了已核查可访问的 TechCrunch AI，单源实测得到 14 篇标题匹配、时间合规的公开原文。现有来源配置共 40 项，启用 35 项。
- 首轮本地真实采集找到来自 OpenAI、Google DeepMind、AMD、MIT、arXiv 和 MIT Technology Review 的条目。检查发现一项订阅提示被提取成正文，首轮远端发布在生成前停止。正文和证据核查均已增加订阅提示过滤和回归测试。

## 线上验收

- 2026 年 12 月 2 日的完整线上流程通过。采集、核查、去重、DeepSeek 生成、提交到默认分支及 Pages 部署全部成功。首份日报包含 6 条入选新闻和 1 条趋势观察，实时资讯 13 条。DeepSeek 共 1 次请求，输入 2,762、输出 2,442 token，共 5,204 token。[完整运行记录](https://github.com/ZFan7/ai-global-daily/actions/runs/46917159369)
- 线上首页、数据索引、日报 JSON 和 Markdown 返回 HTTP 200。在 1440、390 和 320 像素视口通过页面测试，在桌面和手机视口核对了新闻证据、原文链接、日报详情及版本导航。[GitHub Pages 网站](https://zfan7.github.io/ai-global-daily/) [首期日报](https://zfan7.github.io/ai-global-daily/#digest/2026-12-02)
- 仅采集工作流完成后，线上共有 27 条实时资讯和 40 个来源。26 个来源正常，8 个部分成功，1 个不可用，5 个停用。首份日报文件无变化，模型请求总数仍为 1。重新下载页面并通过三种视口的检查。[仅采集运行记录](https://github.com/ZFan7/ai-global-daily/actions/runs/46918190392)
- 生产触发器已配置为北京时间 07／37 分钟与每日 08:17，测试已执行两条定时路由。线上验收期间尚未观察到 GitHub 自然触发定时任务。

## 已知限制与优化方向

- 各源的公共访问策略和页面结构会改变。可依据来源页的探测状态扩充稳定的官方发布、活跃研究和独立测试来源。
- 当前只自动合并 URL 一致或标题高度相似的事件。跨语种、改写标题和长期事件需要更精确的实体与版本识别。
- 独立性能核验依赖公开实验材料及可比配置。基准、同行评审和复现状态仍需从原文核实。
- 网站按当前部署打包历史。积累多年后可以分页拆分历史索引，减少首页下载量。
