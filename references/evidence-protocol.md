# 证据与判断分离协议（L5 + L6）

这份协议管两件事：拆解过程中每一条事实怎么落盘编号（L5），以及同一目标隔一段时间重跑怎么比对（L6）。
其他模块产出的所有结论,最终都要按本协议挂上证据编号才允许写进报告。

一句话规矩:**AI 只负责「看到了什么」,结论由规则表产出。挂不上证据的话不许出现在报告正文。**

---

## 1. 为什么必须把证据和判断分开

自动化拆解最容易失败的地方不是抓不到数据,是抓到一半就开始自由发挥,
把「首页写了 Trusted by 2000+ teams」自动升级成「它已经有 2000 家企业客户」。
一份报告只要有三条这样的句子,整份都不能用了,因为读者无法分辨哪三条是编的。

Baymard 的 UX-Ray 是目前把这件事做得最狠的公开方法论
（https://baymard.com/blog/ai-heuristic-evaluations ）。它的三个关键设计,本协议照搬:

| Baymard 的做法 | 本 skill 的落地 |
|---|---|
| 不让 AI 自由下判断,只做窄分类,选项由专家预设 2 到 10 个 | 见第 4 节窄分类清单。AI 只能输出选项之一或「无法判定」,不许自造第 11 个选项 |
| 结论由固定规则库产出,不由模型即兴生成 | 见 4.3 rubric 规则表。分类结果进规则表,规则表出结论 |
| 准确率靠与人类审计员逐条对照来验证 | 见 4.4 校准。每份报告随机抽 3 项人工复核,一致率写进索引 |

补一条 Baymard 没有的:**证据文件必须落盘,并且编号可被机械对账。**
因为拆解对象是活的网站,今天的定价页下周就变了,截图不落盘等于没证据。

### 什么时候不需要走这套

不是所有任务都值得。只想扫一眼定价页、不出报告、不打算三个月后回看的,直接看就行,
建证据目录反而是负担。本协议的门槛是:**这份产出要给别人看,或者你打算重跑第二次。**
满足任意一条就必须走全套。

---

## 2. 证据编号与落盘规范

### 2.1 目录结构

```
teardown-<domain>/
  raw/                        # fetch_site.py 的原始落盘,不编号,是证据的原料
  evidence/
    static/                   # 静态页面证据:HTML 片段、JSON-LD、CSS、meta
    journey/                  # 流程录制证据:逐帧截图、Psych 打分表
    pricing/                  # 定价与付费墙证据:定价页帧、墙的截图、FAQ 摘录
    network/                  # 网络层证据:HAR、接口响应、Lighthouse 报告
    index.json                # 机器读,diff 与对账脚本的输入
    index.md                  # 人读,由 index.json 生成
  analysis/                   # 分析产物,不是证据,但每条都要挂证据编号
    frames.md                 # L3 逐帧记录表
    psych.md                  # L3 Psych 曲线与塌陷点
    metrics.md                # L3 量化指标(TTFV 等)
    pricing-scorecard.md      # L4 双轴定价评分
    paywall-gates.md          # L4 付费墙 gate 表
    unit-economics.md         # L4 credits 单位经济学
  raw/capability.json         # L2 能力探测结果,见 browser-access.md 第 6 节
  snapshots/
    2026-08-13.json           # 见第 5 节
  report.md
```

证据四个类别定死,不要新增。分不清归哪类的按「证据是怎么拿到的」判:
静态请求进 static · 浏览器里走流程进 journey · 与钱相关的界面进 pricing · 抓包与性能进 network。
唯一需要记住的例外方向:付费墙帧虽然是在浏览器里走出来的,但它是「与钱相关的界面」,归 pricing。

`evidence/` 与 `analysis/` 的分界:能被别人重新看一眼就核对的原始材料是证据,
带了你的判断的表格与曲线是分析。分析产物删掉可以重做,证据删掉就永远补不回来了。

### 2.2 编号格式

```
E-<类别>-<两位序号>        例:E-pricing-03 · E-journey-11 · E-static-07
```

- 序号在类别内递增,从 01 起,**分配后永不复用**。删掉一条证据就让编号空着,
  否则旧报告里的引用会指到别的东西上。
- 一条证据可以有多个文件（截图 + 页面 HTML + 一段 JSON）,共享同一编号,靠文件名后缀区分。

文件命名:

```
E-pricing-03_pricing-annual-default.png
E-pricing-03_pricing-annual-default.html
E-journey-11_paywall-hit-frame.png
```

编号前缀必写,后面跟一段小写连字符的英文描述。**不要用中文文件名**,预览与脚本处理都会出问题。

### 2.3 索引记录字段

`evidence/index.json` 是一个数组,每条证据一个对象:

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | 是 | `E-pricing-03` |
| `type` | 是 | `screenshot` / `html` / `json` / `har` / `note` |
| `url` | 是 | 抓取时的完整 URL。非网页来源（如邮件、应用内）写来源描述 |
| `captured_at` | 是 | ISO 8601 带时区,`2026-08-13T14:22:10+08:00`。日期精度不够,定价页一天内改过两次的情况真实存在 |
| `captured_by` | 是 | `fetch_site.py` / `chrome-devtools-mcp` / `playwright-mcp` / `manual` |
| `auth_state` | 是 | `anon` / `logged-in-free` / `logged-in-paid`。同一 URL 登录态不同看到的东西完全不同,不记这一栏证据等于废 |
| `viewport` | 截图必填 | `1440x900` / `390x844` |
| `summary` | 是 | 一句话,**只写看到了什么,不写这说明什么**。合格:「定价页首帧,周期切换默认停在 Annual」。不合格:「定价页默认年付,在压 ARPU」 |
| `files` | 是 | 相对 `evidence/` 的路径数组 |
| `reliability` | 是 | `direct` 页面原文直接可见 · `inferred` 由多处线索推出 · `volatile` 可能是 A/B 分桶或地域定价,不保证复现 |
| `notes` | 否 | 补充,如「用香港出口 IP 抓取」 |

示例:

```json
{
  "id": "E-pricing-03",
  "type": "screenshot",
  "url": "https://example.com/pricing",
  "captured_at": "2026-08-13T14:22:10+08:00",
  "captured_by": "chrome-devtools-mcp",
  "auth_state": "anon",
  "viewport": "1440x900",
  "summary": "定价页首帧,周期切换默认停在 Annual,Pro 档带「Most popular」标",
  "files": ["pricing/E-pricing-03_pricing-annual-default.png",
            "pricing/E-pricing-03_pricing-annual-default.html"],
  "reliability": "direct"
}
```

`index.md` 由 json 生成,不手写。两处手动维护必然漂移,漂移之后没人知道哪边是真的。

### 2.4 落盘时的三条硬要求

1. **先落盘再判断。** 顺序反过来就会出现「为了支持结论去找证据」,那是另一种编。
2. **截图要能自证 URL 与时间。** 用带地址栏的截图,或者在 `index.json` 里把 URL 与
   `captured_at` 写全。只有一张裁剪过的页面局部图,三个月后你自己也认不出它是哪一页。
3. **volatile 要标出来。** 定价页有 A/B 分桶、按地区定价、按 UTM 来源变价的都很常见。
   一条证据如果换个浏览器 profile 就可能不一样,`reliability` 写 `volatile`,
   并且在报告里引用它的结论必须写明「此价格为单次观测,可能存在分桶」。

### 2.5 不落盘的东西

| 不落 | 原因 |
|---|---|
| 自己账号的邮箱、头像、用户名 | 截图前遮挡或换成拆解专用账号。这些会跟着报告传出去 |
| HAR 里的 `Cookie` / `Authorization` / `Set-Cookie` | 导出后先删这三个头再落盘。HAR 里带会话令牌等于把账号交出去 |
| 他人的个人数据 | 社区页、评论区里出现的真实用户信息,截图时打码 |
| 付费墙后的完整受版权内容 | 只截能说明设计的关键界面,不做整本内容留存 |
| 任何支付凭证 | 不用真实支付信息实测,见 skill 的合规闸 |

---

## 3. 结论必须挂证据

### 3.1 三种标注

| 情形 | 写法 | 例 |
|---|---|---|
| 单条证据支撑 | 结论后跟编号 | Pro 档才解锁批量导出 [E-pricing-03] |
| 多条证据合成 | 编号用 · 分隔 | 免费档结果带水印且限 3 次 [E-pricing-03 · E-journey-11] |
| 没有直接证据 | 标 `[推测]` 并写一行推理链 | 它的主要获客来自程序化 SEO [推测:sitemap 里 1.2 万条 `/alternatives/*` 同构 URL,但没有流量数据佐证,E-static-02] |

`[推测]` 不是免死金牌,它必须满足两条:推理链写出来（从哪条事实推到哪个结论）· 引用它所依赖的那条事实的编号。
只写「[推测] 它增长很快」这种,直接删。

### 3.2 两条硬规则

1. **一条结论挂不上任何证据 = 删掉,或降级成 `[推测]` 并补推理链。** 没有第三种处理。
2. **`[推测]` 条数不得超过报告结论总数的 20%。** 超了不是标注问题,是采集没做够,
   回到 L1 到 L4 补数据,不是回到这里改标注。

### 3.3 交付前机械对账

不靠眼睛检查。把下面这段粘进终端跑,它做三件事:
报告里引用了但索引里不存在的编号（编造）· 索引里存在但报告没用上的证据（白抓了,提示可删）· `[推测]` 占比。

```bash
python3 - <<'PY'
import json, re, sys, pathlib
root = pathlib.Path(".")                      # 在 teardown-<domain>/ 下运行
report = (root / "report.md").read_text(encoding="utf-8")
index  = json.loads((root / "evidence/index.json").read_text(encoding="utf-8"))

known = {e["id"] for e in index}
cited = set(re.findall(r"E-(?:static|journey|pricing|network)-\d{2}", report))
claims = len(re.findall(r"\[(?:E-|推测)", report))
guesses = len(re.findall(r"\[推测", report))

ghost = sorted(cited - known)
unused = sorted(known - cited)
ratio = guesses / claims if claims else 0

print(f"结论总数 {claims} · 推测 {guesses} · 占比 {ratio:.0%}")
if ghost:  print("编造编号（报告引用但索引没有）:", ghost)
if unused: print("未被引用的证据:", unused)
if ghost or ratio > 0.20:
    print("不合格,不许交付"); sys.exit(1)
print("对账通过")
PY
```

再跑一遍全局的破折号与斜体自检（pattern 见全局 CLAUDE.md）,计数为 0 才交付。

---

## 4. 窄分类清单

### 4.1 调用规范

给 AI 的输入永远是「证据文件 + 这一项的固定选项」,输出永远是结构化的三件套:

```json
{
  "item": "paywall_type",
  "choice": "额度墙",
  "evidence": ["E-journey-11", "E-pricing-03"],
  "quote": "You've used 3 of 3 free generations this month"
}
```

- `choice` 只能是本清单预设的选项之一,或 `无法判定`。
- 选 `无法判定` 时,`quote` 位置改写「缺什么证据才能判」,这条会自动进人工输入位。
- **不要让 AI 写理由散文。** 理由就是 `quote`,原文摘录,一句以内。
- 全部分类结果落盘为 `evidence/classification.json`,报告第 2 章直接渲染成表。

### 4.2 判定项与选项

#### A 组 · 注册与 onboarding

| 判定项 | 固定选项 | 判定依据（看到什么算哪一类） |
|---|---|---|
| `signup_gate` 注册门槛 | 无需注册可试 / 邮箱注册 / 邮箱加验证码 / 强制 SSO / 强制信用卡 | 从首页主 CTA 点进去,拿到第一个完整结果之前系统要你交什么。能出完整结果且全程没弹窗 = 无需注册可试;要填卡号才进产品 = 强制信用卡 |
| `onboarding_form` onboarding 形式 | 无 / 单页提示 / 分步 wizard / 交互式产品导览 / 强制新手任务 | 首次登录后到自由使用之间的界面。可一键跳过的浮层算单页提示;不完成不放行算强制新手任务 |
| `empty_state` 空状态设计 | 空白 / 提示文字 / 样例数据预填 / 引导任务 | 第一次进主工作区、还没有任何数据时屏幕上有什么。已经有一条假数据可直接跑 = 样例数据预填;有勾选清单 = 引导任务 |
| `ttfv_band` 首次价值时间 | 小于 1 分钟 / 1 到 3 分钟 / 3 到 10 分钟 / 大于 10 分钟 / 未达成 | 从落地页首次点击主 CTA,到屏幕上出现用户会认为有用的第一个产出,按录制帧时间戳算墙钟时间。中途要等邮箱验证码的时间计入 |
| `activation_steps` 到激活的步数 | 1 到 2 步 / 3 到 5 步 / 6 到 9 步 / 10 步以上 | 一步 = 一次需要用户决策或输入的交互。纯等待、纯滚动不计 |

#### B 组 · 付费墙

| 判定项 | 固定选项 | 判定依据 |
|---|---|---|
| `paywall_type` 付费墙类型 | 硬墙 / 软墙 / 时间墙 / 额度墙 / 无墙 | 硬墙:不付费拿不到任何结果。软墙:结果已生成但被截断、打码、加水印、只给前 N 条。时间墙:X 天后失效。额度墙:按次数或 credits 卡。无墙:核心功能长期免费,靠别的变现 |
| `paywall_timing` 触发时机 | 注册前 / 注册后首屏 / 首个结果生成前 / 首个结果生成后 / 第 N 次使用 | 以 journey 录制里付费提示首次出现的那一帧为准。生成前弹 = 生成前,让你看到结果再弹 = 生成后（这两者转化逻辑完全不同,不许混） |
| `paywall_copy_frame` 墙的话术框架 | 强调解锁功能 / 强调额度用尽 / 强调限时优惠 / 强调他人已在用 / 无话术只有按钮 | 墙上的主标题文案。多种并存时取字号最大那句 |
| `downgrade_path` 取消路径 | 产品内自助取消 / 需发邮件或工单 / 未提及 | 定价 FAQ、条款页、账户设置三处任一处写明即可。三处都没有 = 未提及,不许猜 |

#### C 组 · 定价（对齐 Kyle Poyar 双轴拆解的人类买家轴,https://www.growthunhinged.com/p/claude-skills-gtm-and-pricing ）

| 判定项 | 固定选项 | 判定依据 |
|---|---|---|
| `default_period` 定价页默认周期 | 月付 / 年付 / 无切换 | **不点任何按钮时首帧的 toggle 状态**,以截图为准。不要读 HTML 里的 `default` 属性,常被 JS 覆盖 |
| `plan_count` 档位数量 | 1 / 2 / 3 / 4 / 5 及以上 | 免费档计入,Enterprise 计入,加购包不计入 |
| `price_visibility` 价格可见性 | 全部标价 / 部分标价高档转销售 / 全部转销售 | 定价页上是否有具体数字 |
| `metering` 计量单位 | 席位 / 用量 credits / 混合 / 不限量 | 决定档位价格的那个变量是什么 |
| `credit_transparency` credits 透明度 | 明示 1 credit 等于什么 / 只给总数不解释 / 未提及 credits | 有没有一句话把 credit 换算成用户能理解的动作（如「1 credit = 1 张图」）。AI 原生产品毛利普遍 50 到 60%,远低于传统 SaaS 的 80 到 90%,credits 定义模糊往往是在给成本波动留缓冲（https://www.solvimon.com/blog/ai-credit-pricing-models-how-tokens-credits-hybrid-billing-work ） |
| `trial_design` 试用设计 | 无试用 / 免费档长期可用 / 限时试用不要卡 / 限时试用要卡 | 以定价页与 FAQ 原文为准,不以营销页宣传语为准 |
| `anchor_trick` 锚定技巧 | 无 / 划线原价 / 推荐档高亮 / 诱饵档 / 多种并用 | 诱饵档判定:存在一个价格接近高档但权益明显更差的档位 |
| `refund_policy` 退款政策 | 明示 N 天无理由 / 明示不退 / 未提及 | 条款页与定价 FAQ |
| `top_trust_signal` 最强信任信号 | 无 / 客户 logo 墙 / 具名评价带头像职位 / 第三方评分带链接 / 合规徽章 | 单选,按这个顺序取最强的一个。匿名好评不算具名评价 |

#### D 组 · AI agent 可读性（Poyar 的第二轴,直接决定 LLM 能不能替用户比价）

| 判定项 | 固定选项 | 判定依据 |
|---|---|---|
| `price_in_text` 价格在不在 HTML 文本 | 纯文本可见 / 需 JS 渲染后可见 / 需交互才出现 / 图片内 | 用 `curl` 拉原始 HTML,能 grep 到价格数字 = 纯文本可见。要点 toggle 才出现 = 需交互 |
| `faq_extractable` FAQ 可否抽取 | 结构化可抽 / 纯文本可读 / 需展开交互 / 无 FAQ | 有 FAQPage schema 或标准 `<details>` = 结构化可抽 |
| `limits_in_words` 每档限额有无文字描述 | 每档都有 / 部分有 / 全无 | 「500 credits」不算,「500 credits, 约等于 500 张图」才算有文字描述 |
| `offer_schema` 结构化数据 | 有 Product 加 Offer / 只有 Product / 只有 Organization 或 FAQ / 无 | 读 JSON-LD |
| `paste_test` paste test 结果 | 全部答对 / 部分答对 / 答错或答不上 | 把定价页 URL 丢给一个联网 LLM,问「有哪些套餐,各多少钱」。对照真实定价页核。**这一项的证据必须落盘为 `E-network-XX` 的问答记录**,不然无法复核 |

### 4.3 rubric:分类结果怎么变成结论

分类填完之后,结论从下表查出来,不由模型即兴生成。规则不够用就往表里加规则,
**不要绕过表直接写结论**。每条结论继承触发它的那些分类项的证据编号。

| 触发条件 | 产出结论 |
|---|---|
| `signup_gate` = 强制信用卡 且 `ttfv_band` 大于 10 分钟 | 漏斗前置摩擦过高。免费流量到激活的损耗大概率是首要瓶颈 |
| `paywall_timing` = 首个结果生成后 且 `paywall_type` = 软墙 | 典型「先给爽感再收钱」结构。已验证有效,属可直接抄的设计 |
| `paywall_type` = 硬墙 且 `top_trust_signal` = 无 | 转化风险高。要用户在零信任状态下先付钱 |
| `empty_state` = 空白 且 `onboarding_form` = 无 | 新用户第一屏无引导。指望自解释,只在极简单产品上成立 |
| `metering` = 用量 credits 且 `credit_transparency` = 只给总数不解释 | 单位经济学不透明。买家无法预算,同时厂商保留了调整成本的空间 |
| `default_period` = 年付 且 `anchor_trick` 含划线原价 | 在优化现金流与 LTV,不是在优化注册转化率 |
| `price_in_text` 非纯文本可见 或 `offer_schema` = 无 | AI 比价场景里不可见。这是 2026 年的真实流量漏损,不是理论问题 |
| `paste_test` = 答错或答不上 且 `price_visibility` = 全部标价 | 价格公开但机器读不到,属纯技术性失分,修复成本最低,优先抄改清单右栏 |
| `plan_count` 大于等于 4 且 `metering` = 混合 | 认知负荷高。档位多加计量混合,买家需要算才能选 |

### 4.4 校准:怎么知道分类是不是在瞎填

Baymard 靠人类审计员逐条对照。我们的低成本版本:

1. 每份报告完成后,从 `classification.json` 里**随机抽 3 项**,人工打开对应证据文件核对。
2. 结果写进 `evidence/index.json` 顶层的 `audit` 字段:抽了哪三项 · 各是否一致 · 复核人 · 时间。
3. 出现不一致时,**改的是选项定义,不是那一次的答案**。
   把「看到什么算哪一类」那一列改到不会再歧义为止,并在本文件里更新。
4. 同一判定项累计出现两次不一致,该项降级为人工输入位,不再交给 AI 判,直到定义重写。

这一步很容易被跳过,跳过的代价是三个月后你无法回答「这个 skill 的准确率是多少」。

---

## 5. 快照 diff（L6）

### 5.1 为什么

单次拆解只能回答「它现在长什么样」,回答不了「它在往哪走」。而后者才是能指导决策的部分:
一个产品涨价、砍免费档、突然铺 2000 个落地页,都是它内部数据得出的结论泄漏到外面。
你看不到它的后台,但能看到它的动作。**竞品拆解的复利在时间序列上,不在单次快照上。**

### 5.2 快照文件

位置与命名:`teardown-<domain>/snapshots/YYYY-MM-DD.json`,一天一个,同日重跑覆盖。

| 字段 | 取值来源 | 类型 |
|---|---|---|
| `meta.captured_at` | 运行时间 | ISO 8601 |
| `meta.auth_state` | 本次采集登录态 | enum |
| `meta.snapshot_version` | 本协议版本号 | int,字段表改了就加一 |
| `hero.h1` / `hero.sub` / `hero.cta` | 首屏 H1、副标题、主按钮文案与链接 | string |
| `pricing.plans[]` | 定价页 | `{name, monthly, annual, currency, limits_text}` |
| `pricing.plan_count` | 同上 | int |
| `pricing.default_period` | 定价页首帧 | enum |
| `pricing.free_tier` | 定价页 | `none` / `limited` / `trial_only` |
| `sitemap.total_urls` | `capture_summary.json` | int |
| `sitemap.prefix_top10` | 同上 | `{前缀: 数量}` |
| `changelog.latest` | `/changelog` 或 `/whats-new` 或 `/releases` | `{date, title}` |
| `social.followers` | 各平台主页 | `{平台: 数字或 null}` |
| `classification` | `classification.json` 全量 | object |

**抓不到的字段写 `null`,绝对不要写 0 或空字符串。**
`null` 是「本次没采到」,0 是「真的归零了」,混了之后 diff 会稳定地报假变化,
几轮之后你就不再相信这张变更表了。

### 5.3 diff 规则

1. 与上一份快照逐字段比,只输出有变化的字段。
2. `null` 对任何值:不算变化,记为「本次未采集」,单独列在表尾。
3. 数值字段同时给绝对变化与百分比（价格 `$19 → $29 · +$10 · +53%`）。
4. 数组字段（`plans` / `prefix_top10`）给「新增」与「消失」两栏,不给整体替换。
5. **价格与档位类的变化,先复抓一次再采信。** A/B 分桶、地域定价、UTM 变价会制造假变化。
   两次一致才写进变更表;不一致的标 `volatile` 并在报告里写明观测到分桶。
6. 每一条写进变更表的变化,都要有本轮的新证据编号,不能只引用上一轮的。

### 5.4 输出:变更表

| 字段 | 上次（2026-05-13） | 这次（2026-08-13） | 变化含义 | 证据 |
|---|---|---|---|---|
| `pricing.plans[Pro].monthly` | $19 | $29 · +53% | 往上游客户走,或成本压不住 | E-pricing-07 |
| `pricing.plan_count` | 3 | 4 | 新增夹层档,原分层没分动 | E-pricing-08 |
| `sitemap.total_urls` | 1,240 | 9,870 · +696% | 上了程序化 SEO | E-static-05 |
| `hero.h1` | 变了就贴原文两句 | | 定位漂移或换人群 | E-static-04 |

变化含义一栏不许写「价格上涨了」这种复述。写不出含义的,含义栏写「未知」,不要凑。

### 5.5 追问:它在赌什么

变更表出完,逐条过这几问。这一步是 diff 的价值所在,只列变化不追问等于白跑。

- 涨价:它赌现有用户不流失。说明留存数据好,还是说明在主动筛掉低价值用户?
- 加档位:说明原来的分层没分动。是 ARPU 卡住,还是新增了一类买家?
- 免费档收紧:AI 原生产品毛利 50 到 60%,免费档是刚性成本。是成本压不住,还是免费用户不转化?
- 首屏文案换:换的是人群,还是换的是同一人群的说法?对照 `classification` 里其他项有没有跟着变。
- 批量新增落地页:押注程序化 SEO。看新增 URL 的前缀模式,它在打谁的品牌词?
- changelog 停更超过 30 天:重心转移、团队变动,还是增长停滞?
- **反向问一次**:上次判断的「护城河」这轮有没有被它自己放弃?被放弃的护城河说明当初判错了,回去改 rubric。

### 5.6 重跑节奏与保留策略

| 对象 | 建议间隔 | 理由 |
|---|---|---|
| 定价与付费墙 | 30 天 | 改动不频繁,但每次都是强信号 |
| sitemap 与落地页 | 30 天 | 程序化 SEO 的铺量以月为单位可见 |
| changelog | 7 天 | 停更本身是信号,粒度要细 |
| 完整 journey 录制 | 90 天或改版后 | 成本最高,不值得月跑。首页首屏 diff 出变化时提前触发 |

保留策略:

- `snapshots/*.json` **永不删除**,它是时间序列本体,体积也小。
- `evidence/` 里的截图占空间,可只保留最近 3 轮 + 所有被现行报告引用过的编号。
- 删证据文件时不删 `index.json` 里的记录,把 `files` 置空并加 `notes: "文件已清理"`,编号仍然占位。

---

## 6. 报告模板骨架

固定十三节,顺序不改。第 3 到 7 节按 `references/teardown_framework.md` 的五维,一维一节,不增不删。

| # | 章节 | 必含内容 |
|---|---|---|
| 0 | 元信息块 | 目标 URL · 拆解日期 · 深度档（quick / standard / deep）· 证据档（Lv1 / Lv2 / Lv3）· 浏览器能力档（Tier 1 到 5）· 账号状态（anon / 免费 / 付费）· 证据总数 · `[推断]` 占比 · 上次拆解日期 |
| 1 | 一句话概览 | 做什么 · 给谁 · 收入规模若可知。三句以内,每句挂证据 |
| 2 | 事实速览表 | 窄分类结果（见第 4 节）全量渲染成表:判定项 · 结论选项 · 证据编号。读者 30 秒看完全部客观事实,不含任何判断 |
| 3 | 定位与人群 | 五维之一。目标人群 · 替代品 · 价值主张 · 案例墙构成 |
| 4 | 增长策略 | 五维之二（SEO · 社媒 · 裂变）。sitemap 规模与 URL 模式必须给数字 |
| 5 | 商业化深拆 | 五维之三。双轴定价（人类买家 6 维 + AI 可读性 4 维,含 paste test 结果）· 付费墙实测（类型 · 时机 · 话术）· credits 单位经济学。三份 `analysis/` 产物在此汇总 |
| 6 | 产品与体验 | 五维之四。核心工作流输入输出 · 首次体验 Psych 曲线（TTFV · 到激活步数 · 塌陷点定位,方法出处 https://growth.design/case-studies ）· 状态与错误处理 · 功能清单区分付费点与引流品 |
| 7 | 技术与运营侧写 | 五维之五。技术栈线索 · 团队规模推断 · 更新节奏 · 最像护城河的一项并写明推理依据 |
| 8 | 结论层五问 | 逐条回答 teardown_framework 第 6 节的五个问题。答成「需进一步研究」的不得超过一个 |
| 9 | 快照 diff | 首次拆解时写「基线已建立,下次重跑 YYYY-MM-DD」。第二次起放 5.4 变更表 + 5.5 追问的回答 |
| 10 | 抄改清单 | 见下,两栏 |
| 11 | 人工输入位与未知 | 每条写清:缺什么 · 为什么拿不到 · **怎么才能拿到**（哪个页面、什么账号、什么工具）。不写第三项的条目视为无效 |
| 12 | 证据索引 | 链接到 `evidence/index.md`,附本轮对账脚本的输出 |

### 引用方式

正文里每条结论后面直接跟方括号编号,不用脚注,不用尾注。多条用 · 分隔。
表格里单开一列「证据」。整份报告不出现没有编号也没有 `[推测]` 标记的判断句。

### 第 10 节 · 抄改清单两栏

左栏（直接抄）:

| 直接抄的设计 | 为什么有效 | 抄的成本 | 证据 |
|---|---|---|---|
| | 挂到 rubric 里的哪条规则,或哪个 Psych 上扬点 | 小时 / 天 / 周 三档 | E-pricing-03 |

右栏（瑕疵与改法）:

| 它的问题 | 我的改法 | 改了能拿到什么 | 证据 |
|---|---|---|---|
| | 具体到做什么,不写「优化体验」 | 对应哪个漏斗环节 | E-journey-11 |

各 5 到 8 条。**两栏的每一条都必须有证据编号,一条都不许是 `[推测]`。**
抄改清单是要落到自己产品上的行动项,建立在推测上的行动项就是浪费自己的时间。

### 交付前自检（机械,不靠眼睛）

1. 跑 3.3 的对账脚本,退出码为 0。
2. `[推测]` 占比小于等于 20%。
3. 第 9 节每条人工输入位都写了「怎么才能拿到」。
4. `classification.json` 里没有本文件第 4.2 节之外的自造选项。
5. 破折号与斜体 grep 计数为 0（pattern 见全局 CLAUDE.md）。引用外部原文自带的破折号可保留,需在交付说明里点名。

---

## 7. 与其他模块的接口

| 上游 | 交给本协议什么 |
|---|---|
| L1 静态采集 `scripts/fetch_site.py` | `raw/` 原料与 `capture_summary.json`,由人或 agent 挑出值得编号的部分进 `evidence/static/` |
| L2 浏览器接入 | 登录态信息,写进每条证据的 `auth_state` |
| L3 流程录制 | 逐帧截图进 `evidence/journey/`,Psych 打分表作为一条 `note` 类证据 |
| L4 商业化深拆 | 定价与付费墙帧进 `evidence/pricing/`,paste test 问答记录进 `evidence/network/` |

| 下游 | 本协议给出什么 |
|---|---|
| 报告生成 | 第 6 节骨架 · 引用规范 · 自检清单 |
| 下一轮重跑 | `snapshots/` 时间序列与第 5 节 diff 规则 |
