# AI Global Daily 验收记录

## 本地检查

- Python 回归覆盖 RSS、网页提取、发布时间、URL 清洗、24 小时窗口、来源分级、证据对应、正式发布门槛、事件去重和合并。
- 隔离端到端测试以 HTTP Mock 覆盖采集、核查、OpenAI SDK 兼容请求、DeepSeek JSON 校验、Markdown/JSON 历史快照和静态网站构建。
- 异常测试验证无证据跳过，拦截虚构链接、外来证据 ID、虚构数字和不合规 JSON，网络失败时保留已有日报。

## 线上验收

- [自动化运行记录](https://github.com/ZFan7/ai-global-daily/actions/workflows/publish.yml)
- [GitHub Pages 网站](https://zfan7.github.io/ai-global-daily/)

## 已知限制与优化方向

- 各源的公共访问策略和页面结构会改变。可依据来源页的探测状态扩充稳定的官方发布、活跃研究和独立测试来源。
- 当前只自动合并 URL 一致或标题高度相似的事件。跨语种、改写标题和长期事件需要更精确的实体与版本识别。
- 独立性能核验依赖公开实验材料及可比配置。基准、同行评审和复现状态仍需从原文核实。
- 网站按当前部署打包历史。积累多年后可以分页拆分历史索引，减少首页下载量。
