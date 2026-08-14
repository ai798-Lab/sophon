---
name: sophon
description: 深度拆解一个网站或产品,出一份能直接指导「抄什么、改什么」的报告。五维主框架(定位与人群 / 增长策略 / 商业化 / 产品与体验 / 技术与运营)+ 结论层五问。能力包括:确定性脚本静态采集、浏览器接入与登录态交接(不碰明文密码)、主流程逐帧录制与 Psych 曲线、双轴定价(人类买家 6 维 + AI agent 可读性 4 维)与付费墙实测、credits 单位经济学反推、证据与判断分离(窄分类 + 证据编号落盘)、同目标重跑的快照 diff。触发词:深度拆解、拆解产品、拆解网站、拆解标杆、竞品拆解、teardown、产品分析、体验拆解、定价拆解、付费墙、单位经济学。负触发:纯 GEO 审计(AI 引用可见性 / llms.txt)用 geo-teardown 三件套;应用商店差评挖掘用 app-review-miner;要把机会写成需求方案用 discover-spec。
---

# sophon:产品五维深度拆解

给定一个产品 URL,产出一份每条结论都挂得上证据的拆解报告。

**五维框架定死,不要增删维度。** 见 `references/teardown_framework.md`。
五维:定位与人群 · 增长策略 · 商业化 · 产品与体验 · 技术与运营侧写。
五维之上还有结论层五问(框架第 6 节),不回答等于没拆完。

一句话规矩:**看到什么就写什么,挂不上证据的话不许进报告正文。**

## 先定深度档

用户不指定时默认 **standard**,并在开工第一句话里说明选了哪档、为什么、大概多久。
用户说「快速看一眼」走 quick,说「往死里拆 / 我有付费账号」走 deep。

| 档 | 做到哪一步 | 需要什么 | 大概耗时 | 报告能下什么判断 |
|---|---|---|---|---|
| **quick** | 阶段 0 · 1 · 4 的定价页部分 · 5 的静态可判维度 | 只要网络 | 10 分钟 | 定位 · 增长打法 · 价目表结构。**不许下体验判断** |
| **standard**(默认) | 加阶段 2 · 3 主流程 · 6 | 浏览器能力 + 用户配合登录一次 | 40 到 90 分钟 | 加上首次体验 · Psych 曲线 · 付费墙位置 |
| **deep** | 全部,含付费墙实测与 credits 反推 | 加用户自有付费账号并明确授权 | 2 到 4 小时 | 全维 + 单位经济学。可下「这单赚不赚钱」的判断 |

降档是常态,不是失败:拿不到就降,报告首页写清降到哪一档、因为什么。
**不许用低档的采集写高档的结论**,这是本 skill 最容易犯也最致命的错。

### 三根轴别混

报告元信息块要同时写这三个,它们是三件事:

| 轴 | 取值 | 由什么决定 | 定义在哪 |
|---|---|---|---|
| 深度档 | quick / standard / deep | 用户想要多深 | 本文件上表 |
| 浏览器能力档 | Tier 1 到 Tier 5 | 这个会话有什么工具 | `references/browser-access.md` 1.2 |
| 证据档 | Lv1 静态 / Lv2 已登录 / Lv3 付费实测 | 实际拿到了什么登录态 | `references/teardown_framework.md` 0.4 |

典型对应:quick 通常落在 Lv1;standard 目标是 Lv2;deep 要求 Lv3。
Tier 5 环境下 standard 无法达成,直接告诉用户并降到 quick,不要假装录了流程。

---

## 工作流(七阶段,顺序执行)

### 阶段 0 · 能力探测与合规预检

**先探能力再动手,不许靠猜。** 全部见 `references/browser-access.md` 第 1 节与第 5 节。

1. 读会话工具清单,匹配 Tier 1 到 5(1.2 的能力表)。匹配到 Tier 1 要再确认一次连通性。
2. 跑合规三查(5.1):robots.txt 有没有禁止的路径 · ToS 有没有明文禁自动化 · 有没有官方 API 可以替代。
3. 探测与合规结果写进 `raw/capability.json`(字段见 browser-access 第 6 节)。

**产出**:`raw/capability.json` + 一句话告诉用户「本次在 Tier N 下工作,能做到 X,做不到 Y」。
**拿不到怎么降级**:Tier 5(只有 WebFetch)按 1.3 的表逐条把 L3/L4 维度置「未测」,
原因写「本次无浏览器能力」而不是「产品没有」。
**命中合规禁区**:按 5.3 停下来问用户,不许自行降低标准继续。

### 阶段 1 · 静态采集

```bash
python3 ~/.claude/skills/sophon/scripts/fetch_site.py <url> [输出目录]
```

不指定输出目录时默认 `./teardown-<domain>/raw/`。产物:首页与常见路径 HTML、robots.txt、
sitemap 原文与 URL 汇总、meta/OG/JSON-LD、主 CSS、`capture_summary.json`。

脚本容错,单项失败不中断。跑完**先读 `capture_summary.json` 的 `errors` 数组**再决定补哪些。

补抓用 WebFetch / WebSearch:博客栏目与代表文、免费工具页矩阵、社媒账号、
TrustMRR 收入档案(`trustmrr.com/startup/<slug>`,务必核对档案更新时间,冻结或过期要标注)、
Chrome 商店与集成目录、创始人与融资公开信息。同域请求之间留间隔,礼貌抓取。

**产出**:`raw/` 原料 + 挑出值得编号的部分进 `evidence/static/`。
**拿不到怎么降级**:落盘 HTML 是空壳(纯 CSR 站点)时,静态层只能拿到 meta 与 sitemap,
其余全部推到阶段 2 用浏览器取渲染后 DOM。**不要拿源码 HTML 硬判**,会得出「这站没有定价」这种错结论。

### 阶段 2 · 浏览器接入与登录

见 `references/browser-access.md` 第 2 到 4 节。

- 路 A 继承登录态(2.1):Tier 1,或带持久化 profile 的 Tier 3/4。成本零。
- 路 B 人工交接(2.2):**agent 停下,用户自己登录,检测到成功再继续。** 这是人工介入点,见下。
- 持久化(第 3 节):登录一次要能复用,否则每轮重跑都要打扰用户。
- 安全边界(第 4 节)写死,任何情况不许绕过。

**产出**:更新 `raw/capability.json` 的 `auth` 段。
**拿不到怎么降级**:用户放弃登录(2.3 超时),报告停在 Lv1,阶段 3 整章不输出。

### 阶段 3 · 流程录制

见 `references/journey-recording.md`。录四条流程:
J 主流程(落地页到首个 aha)· P 付费墙流程 · F 核心功能流程 · X 退出流程(可选,只看不点)。

逐帧记八个字段(第 3 节),摩擦点从 F1 到 F7 的固定枚举里选,不许自造。
Psych 曲线按 4.1 的评分参照表打分,塌陷点由 4.3 的规则产出,不靠感觉。
量化指标(第 5 节):TTFV 首次价值时间 · 到激活的步数 · 各步等待时长。

**产出**:截图进 `evidence/journey/`(付费墙帧归 `evidence/pricing/`),
`analysis/frames.md` · `analysis/psych.md` · `analysis/metrics.md`。

**落盘纪律(2026-08-14 首次实跑补入)**:多数浏览器 MCP 的截图只回到会话上下文,
**不会写成文件**。这种情况下截图一关掉会话就没了,流程层证据将无法复核。
所以每拍一帧,当场做两件事,不许攒到最后:

1. 把该帧的 DOM 文本(`get_page_text` 或 `read_page` 的输出)写进
   `evidence/journey/<帧号>-<短名>.txt`。这是能落盘的部分,也是可复核的部分。
2. 把八个字段当场写进 `analysis/frames.md`,不靠事后回忆截图。

`evidence/index.md` 里这些帧的「来源」栏必须写「会话内浏览器观测」,
不许伪装成落盘证据。报告的限制一节要点名:流程层可复核性弱于静态层。
**拿不到怎么降级**:见该文件第 7 节。没有浏览器能力就整章标缺失,
**不要用官网的演示视频或营销截图冒充实测**,那是造假不是降级。

### 阶段 4 · 商业化深拆

先跑确定性脚本,再做需要判断的部分:

```bash
python3 ~/.claude/skills/sophon/scripts/analyze_pricing.py <定价页URL或本地html> [--out out.json]
```

脚本给的是硬事实:金额与币种 · 计费周期 · 档位数与档位名 · 默认周期猜测 ·
AI 可读性 4 项检查 · 信任信号计数。**脚本判不出来的会明写 `unknown`,不要替它猜。**

然后按 `references/monetization-deep.md` 做三块:

1. 双轴定价(第一节):人类买家 6 维 + AI agent 可读性 4 维,各 0/1/2 分,含 paste test。
2. 付费墙实测(第二节):gate 弹在第几步 · 硬墙还是软墙 · 话术主诉求 · 有无降级挽留。
3. credits 单位经济学反推(第三节):四个公式 + 参照线 + 假设登记。

**产出**:`analysis/pricing-scorecard.md` · `analysis/paywall-gates.md` · `analysis/unit-economics.md`。
**拿不到怎么降级**:第 2 块需要 Lv2 起,第 3 块的实测消耗需要 Lv3。
quick 档只做脚本输出 + 定价页文字层,付费墙一栏写「页面声称,未实测」。

### 阶段 5 · 五维分析

逐条过 `references/teardown_framework.md` 第 1 到 5 节的清单。**顺序有讲究**:
先把所有窄分类字段填完(0.3),再写专家追问。反过来就会拿判断去倒推证据。

每条结论必须带四种标注之一(框架 0.1):`[E-<类别>-NN]` · `[推断]` · `[人工输入位]` · `[未知]`。
没有标注的句子不许出现在结论部分。

分类项与 rubric 见 `references/evidence-protocol.md` 第 4 节,
证据编号与落盘规范见同文件第 2 节。

**产出**:`evidence/classification.json` · `evidence/index.json`。
**拿不到怎么降级**:窄分类选 `无法判定` 时,`quote` 位置改写「缺什么证据才能判」,自动进人工输入位。

### 阶段 6 · 输出报告

报告骨架固定十三节,见 `references/evidence-protocol.md` 第 6 节。
第 3 到 7 节按五维一维一节,第 8 节回答结论层五问。

交付前必须跑完三样,任何一样不过就不许交:

1. **证据对账脚本**(evidence-protocol 3.3):查编造的编号、没用上的证据、`[推断]` 占比。
   编造编号非空,或 `[推断]` 超过结论总数 20%,判不合格。
2. **反假大空红旗**(teardown_framework 第 7 节)十二条逐条过,命中就回炉。
3. **破折号与斜体机械自检**,pattern 见全局 CLAUDE.md「交付前机械自检」,计数必须为 0。

第二次拆同一个目标时,先做快照 diff(evidence-protocol 第 5 节),
报告第 9 节放变更表 + 「它在赌什么」的追问。

**产出**:`report.md` + `evidence/index.md`。
按全局偏好,给用户 review 的报告另出一份 HTML 视图并当场起服务打开。

---

## 人工介入点(必须停下来问用户的地方)

| 时机 | 停下来做什么 | 不问的后果 |
|---|---|---|
| 阶段 0 合规三查命中禁区 | 报出命中的是哪条,问继续还是改走官方 API | 拿到的证据可能根本不能用 |
| 阶段 2 需要登录 | 说清要登哪个域名、为什么、会做什么,然后停下等用户自己登 | 越界,且可能碰到明文密码 |
| 阶段 2 建议装 MCP(Tier 3) | 给出命令,**由用户执行**,agent 不改用户配置 | 擅自改配置 |
| 阶段 3 录制前 | 确认用「拆解专用账号」而不是主号 | 主号被卷进竞品营销序列,且永久失去新用户视角 |
| 阶段 4 走到支付页 | 记录后停下,**绝不提交支付** | 触发真实扣款 |
| 阶段 4 deep 档要付费实测 | 明确要到用户的授权,授权范围写进报告元信息 | 花别人的钱 |

登录相关一律走两条路之一:连用户已登录的浏览器,或人工交接。
**永不接触明文密码,永不批量注册,永不绕验证码,永不做压力测试。**

## 注意

- **macOS 没有 GNU `timeout`。** shell 里不要写 `timeout N cmd`,会静默 command not found
  导致整条命令没执行。要限时用 Bash 工具自带的 timeout 参数(毫秒)。
- **限速。** 同域请求留间隔,遵守 robots 的 crawl-delay(browser-access 5.2)。
  拆解是观察,不是压测。
- **证据不许编。** 数字必须有出处,不许拿行业平均值冒充该产品数据,
  不许把营销页文案(「Trusted by 2000+ teams」)升级成事实(「已有 2000 家企业客户」)。
- **只在目标域名的标签页操作。** 不读其他标签页,不碰邮箱、银行、公司内部系统。
- **HAR 落盘前删掉 `Cookie` / `Authorization` / `Set-Cookie` 三个头**,
  否则等于把账号交出去(evidence-protocol 2.5)。
- **volatile 要标。** 定价页 A/B 分桶、地区定价很常见,单次观测的价格要写明「可能存在分桶」。
- 中文文件名在预览里会白屏,证据文件名一律小写英文加连字符。

## 文件索引

| 文件 | 管什么 |
|---|---|
| `references/teardown_framework.md` | 五维主框架 · 结论层五问 · 四种标注 · 反假大空红旗 |
| `references/browser-access.md` | 能力探测五层 · 登录交接 · 持久化 · 安全边界 · 合规闸 |
| `references/journey-recording.md` | 四条流程录制 · 逐帧规范 · Psych 曲线 · TTFV 等指标 |
| `references/monetization-deep.md` | 双轴定价 · 付费墙实测 · credits 单位经济学 |
| `references/evidence-protocol.md` | 证据编号与落盘 · 窄分类清单 · 快照 diff · 报告骨架 |
| `references/prompts.md` | 轻量兜底 prompt 模板,脚本跑不通时用 |
| `scripts/fetch_site.py` | 阶段 1 静态采集 |
| `scripts/analyze_pricing.py` | 阶段 4 定价页确定性分析 |
