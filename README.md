# AI Global Daily

AI Global Daily 每天以北京时间 08:17 为编辑截点，汇总最近 24 小时的全球 AI 资讯。网站提供中文日报、带证据的新闻详情、分类、历史搜索和来源运行状态。

- [阅读网站](https://zfan7.github.io/ai-global-daily/)
- [查看自动化运行](https://github.com/ZFan7/ai-global-daily/actions/workflows/publish.yml)
- [验收记录](docs/acceptance.md)

## 阅读与核查

新闻条目同时保留原始标题、来源、发布时间、可识别的事件时间和证据摘录。模型撰写的中文摘要与分析附证据 ID。网站把新闻事实、来源表述和趋势分析分别显示。

| 标签 | 收录依据 |
| --- | --- |
| 官方一手 | 找到了与条目匹配的一手资料。标签覆盖发布及证据直接支持的表述。 |
| 交叉验证 | 有独立编辑来源对同一狭义声明作出明确核实。 |
| 媒体报道 | 可靠媒体公开报道，当前证据缺少独立验证。 |
| 初步研究 | 预印本或初步结果，同行评审、独立复现和实际效果另行核查。 |
| 未核实 | 正式新闻和日报排除该状态。社区渠道仅用于发现线索。 |

作者报告的基准结果和上线条件单独显示。遇到来源不可访问、标题不匹配、缺少发布时间或无可引用正文时，采集程序跳过条目。网站在信息源页显示最近一次检查和状态。程序只访问允许公开采集的页面，遵循 robots.txt 和已配置的主机范围。

## 自动运行

GitHub Actions 在北京时间每小时第 07 分钟和第 37 分钟采集，在 08:17 先采集再生成正式日报。定时任务可能由 GitHub 延迟调度，首页显示最后成功更新时间。任务使用同一个并发队列，从默认分支读取最近持久化状态。运行结果和旧版日报随默认分支保留。

若需重新运行，在 [Actions](https://github.com/ZFan7/ai-global-daily/actions/workflows/publish.yml) 选择 **Run workflow**。`collect` 仅采集，`digest` 用最近成功的采集结果生成，`full` 先采集再生成。手动日报使用触发时段的最近 24 小时。采集或模型失败时，工作流继续部署可用数据，并在执行记录中报告失败。

## DeepSeek 配置

在 [GitHub Actions Secrets](https://github.com/ZFan7/ai-global-daily/settings/secrets/actions/new) 创建 `DEEPSEEK_API_KEY`。默认模型为 `deepseek-flash`，API 地址为 `https://api.deepseek.com`。如果以后确认需要更换模型，可将仓库变量 `DEEPSEEK_MODEL` 设为 `deepseek-v4-pro`。

采集无需模型。日报仅传入已通过规则核查的条目和证据摘录。默认一天最多两次 API 请求，单次调用包含最多 15 个事件，每次最多输出 6,200 token。同一事件的有效分析按证据指纹缓存。模型请求和 token 统计显示在信息源页，价格以官方页面为准。[DeepSeek 模型和价格](https://api-docs.deepseek.com/quick_start/pricing/)

## 项目结构

| 路径 | 内容 |
| --- | --- |
| `config/sources.yaml` | 渠道名称、等级、类型、分类、白名单域名和配置状态 |
| `backend/` | 采集、证据核查、事件归并、DeepSeek、状态存储和 Pages 构建 |
| `data/state.json` | 可持久化事件、证据、来源状态、分析缓存和用量 |
| `data/digests/` | 正式日报的 JSON、Markdown 和历史版本 |
| `frontend/` | 中文静态网站 |
| `.github/workflows/publish.yml` | 采集、生成、持久化和发布 |
| `tests/` | Python 回归测试和隔离的端到端数据测试 |
| `scripts/frontend-smoke.cjs` | Playwright 桌面、移动端和部署路径验收 |

技术维护可用 Python 3.13 安装 `requirements-dev.txt`，再运行以下命令。只有 `digest` 在有合格事件时需要 DeepSeek 密钥，本地可通过忽略的 `.env` 注入。所有模拟输入只存在于测试临时目录。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
python -m backend audit
python -m backend collect
python -m backend digest
python -m backend build
python -m http.server 8080 --directory dist
```

Pages 发布目录只包含静态文件、公开新闻所需的证据摘录、日报和相关元数据。完整正文只在采集进程内用于提取。状态、历史版本、源代码及公开摘录可在仓库查阅。

## 当前核查边界

自动规则偏向保守，跨语言改写的标题可能无法归为同一事件。没有明确独立测试材料时，性能结论留在来源自报范畴。结构、证据 ID、数值和链接校验无法判定每句中文分析的语义是否完全等同于原文。对研究结论和关键数字，可直接打开详情中引用的原文核查。
