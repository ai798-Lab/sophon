#!/usr/bin/env python3
"""交付前机械对账。在 teardown-<domain>/ 下运行：

    python3 ~/.claude/skills/sophon/scripts/preflight.py [报告文件名]

默认报告文件 report.md。做九件事，全部是确定性检查，不需要模型判断：

1. 证据编号对账（报告引用但索引没有 = 伪造；索引有但没引用 = 白抓）
2. 推断占比（同时认 [推断] 与 [推测] 两种写法）
3. 必需产物是否存在
4. 报告骨架小节是否齐
5. 窄分类必填字段是否落在报告里
6. 数字自洽（分类求和是否等于声明总数）
7. Psych 单帧分数是否越界
8. 抄改清单是否三栏
9. 破折号与斜体计数
10. 黑话闸：内部字段名与框架脚手架不许出现在报告正文

首跑的教训：这九项里当时能跑的只有第 9 项，其余要么脚本读不到文件直接抛错，
要么根本没写。一个跑不起来的闸等于没有闸，而它恰好是最便宜的那道。
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(".")
REPORT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "report.md")

fails, warns = [], []


def read(p):
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


report = read(REPORT)
if not report:
    print(f"读不到 {REPORT}，先确认在 teardown-<domain>/ 目录下运行")
    sys.exit(2)

# ---- 1 · 证据编号对账 ----
ID_RE = r"E-[a-z]+-\d{2,3}"
idx_json = ROOT / "evidence/index.json"
idx_md = ROOT / "evidence/index.md"
if idx_json.exists():
    known = {e["id"] for e in json.loads(read(idx_json))}
elif idx_md.exists():
    known = set(re.findall(ID_RE, read(idx_md)))
else:
    known = set()
    fails.append("evidence/index.json 与 index.md 都不存在，无法对账")

cited = set(re.findall(ID_RE, report))
ghost = sorted(cited - known)
unused = sorted(known - cited)
if ghost:
    fails.append(f"伪造编号（报告引用但索引没有）: {ghost}")
if unused:
    warns.append(f"未被引用的证据 {len(unused)} 条: {unused[:8]}{' …' if len(unused) > 8 else ''}")

# ---- 2 · 推断占比 ----
claims = len(re.findall(r"\[(?:E-|推断|推测)", report))
guesses = len(re.findall(r"\[(?:推断|推测)", report))
ratio = guesses / claims if claims else 0
if ratio > 0.20:
    fails.append(f"推断占比 {ratio:.0%} 超过 20%")

# ---- 3 · 必需产物 ----
REQUIRED = {
    "analysis/psych.md": "阶段 3",
    "analysis/unit-economics.md": "阶段 4",
    "analysis/paywall-gates.md": "阶段 4",
    "analysis/pricing-scorecard.md": "阶段 4（双轴定价，缺一不算做完）",
}
for rel, who in REQUIRED.items():
    if not (ROOT / rel).exists():
        fails.append(f"缺必需产物 {rel}（{who}）")

# ---- 4 · 报告骨架 ----
# 每个小节给一组等价说法：报告可以用人话写标题，不必用框架里的格子名。
# 只要这一组里命中任意一个，就算这一节写了。
SECTIONS = {
    "拆到什么程度（元信息）": ["元信息", "拆到什么程度", "这次拆到"],
    "它是什么卖给谁": ["定位与人群", "它是什么", "卖给谁", "服务谁"],
    "它靠什么获客": ["增长策略", "靠什么获客", "怎么获客", "增长"],
    "它怎么赚钱": ["商业化", "怎么赚钱", "定价", "价目"],
    "用起来什么感觉": ["产品与体验", "用起来", "体验"],
    "有没有护城河": ["护城河", "壁垒"],
    "结论问题": ["结论", "五个问题", "五问"],
    "你能抄什么": ["抄改清单", "你能抄什么", "能抄什么"],
    "没查到的与可能错的": ["证据与限制", "没查到", "可能错", "待查"],
}
missing = [name for name, alts in SECTIONS.items() if not any(a in report for a in alts)]
if missing:
    fails.append(f"报告缺小节: {missing}")

# ---- 5 · 窄分类必填字段 ----
# 同理：查的是「这件事有没有回答」，不是「有没有出现那个字段名」。
# 报告必须用人话，所以这里只认人话说法，原字段名反而被黑话闸拦掉。
FIELDS = {
    "主渠道有没有点名": (["主渠道", "主导渠道", "主要渠道", "靠什么获客"],
                  "增长章必须点名它主要靠哪条渠道，点不了就写未知并说明为什么"),
    "护城河有没有判": (["护城河", "壁垒"], "必须逐条判它有没有护城河"),
    "用户攒下了什么带不走的": (["攒下", "带不走", "带得走"],
                    "写清用户在这里积累了什么、能不能带走"),
    "换一家要付出什么": (["换一家", "迁移成本", "想换"], "写清用户想走要付出什么"),
    "最脆弱的假设": (["最脆", "最脆弱"], "结论里必须给出最脆弱的那一条假设"),
}
for name, (alts, why) in FIELDS.items():
    if not any(a in report for a in alts):
        fails.append(f"缺内容「{name}」: {why}")

# ---- 6 · 数字自洽：形如「27（8 人群页 · 5 对比页 · 8 问题页 · 6 功能页）」的构成句 ----
PART_RE = r"(\d{1,3})\s*(?:个)?\s*(?:人群页|对比页|问题页|功能与转化页|功能页)"
checked = False
for m in re.finditer(r"(\d{1,4})\s*[（(]([^）)]{6,120})[）)]", report):
    parts = [int(x) for x in re.findall(PART_RE, m.group(2))]
    if len(parts) < 3:
        continue
    checked = True
    total = int(m.group(1))
    if sum(parts) != total:
        fails.append(f"数字不自洽：声明 {total}，构成求和 {sum(parts)}（{parts}）")
if not checked:
    warns.append("未找到「总数（分类构成）」写在一处的句子，页面构成自洽性未被检查")

# ---- 7 · Psych 单帧越界 ----
psych = read(ROOT / "analysis/psych.md")
if psych:
    scores = [int(x) for x in re.findall(r"\|\s*([+-]\d+)\s*\|", psych)]
    bad = [s for s in scores if abs(s) > 3]
    if bad:
        fails.append(f"Psych 单帧分数越界（限 -3 到 +3）: {sorted(set(bad))}")
    if "注册" not in psych and "R01" not in psych:
        fails.append("Psych 曲线未覆盖进产品之前的注册段")

# ---- 8 · 抄改清单三栏 ----
mm = re.search(r"抄改清单.*?\n(\|.*?\n\|[-: |]+\n)", report, re.S)
if mm:
    cols = mm.group(1).split("\n")[0].count("|") - 1
    if cols < 3:
        fails.append(f"抄改清单只有 {cols} 栏，第三栏「你抄不了的前提条件」必填")
    if "castle" not in report and "shack" not in report:
        warns.append("抄改清单缺 castle / shack 标注")

# ---- 8.5 · 黑话闸：内部字段名与框架脚手架不许出现在报告里 ----
# 这些是分析层的格子名，给机器和 analysis/ 用的。报告是给人读的，
# 每一个都必须翻译成人话，否则报告就变成了「看上去很专业、读完不知道该干什么」。
JARGON = {
    "accrual_asset": "写「用户在这里攒下了什么带不走的东西」",
    "exit_cost": "写「想换一家要付出什么」",
    "loop_coupling": "写「这条渠道的产出会不会变成另一条渠道的燃料」",
    "channel_ownership": "写「这条渠道是自己的还是租来的」",
    "virality_type": "写「靠机制传播还是靠口碑传播」",
    "model_delta_direction": "写「上游模型变强，对它是好事还是坏事」",
    "failure_cost": "写「AI 出错的代价谁来承担」",
    "feedback_capture": "写「用户不满意时，产品收不收得到这个信号」",
    "trial_design": "写「试用是怎么设计的」",
    "source_grade": "写「这条证据来自哪里，可信度如何」",
    "natural_frequency": "写「用户本来多久用一次」",
    "七力": "直接写这七种壁垒各自成不成立，不要报框架名",
    "冰山声明": "直接写「我们只看得到它已经发布的东西」",
    "Can't vs Won't": "写「对手是做不到，还是做得到但不敢做」",
    "castle": "写「结构性的，抄它要动成本结构或渠道」",
    "shack": "写「表层的，一到三天能复制」",
    "rubric": "写「按事先定好的规则」",
    "窄分类": "写「从固定选项里选一个」",
    "量尺失效": "写「这把尺子区分不出好与更好」",
    "交接闸": "写「什么情况下必须做这一步」",
    "GATE-0": "写清是哪一步的哪一道卡口",
    "Psych": "写「体验分数」",
    "TTFV": "写「从进门到第一次拿到有用东西要多久」",
    "JTBD": "写「用户到底雇它来干什么活」",
}
hits = [(k, v) for k, v in JARGON.items() if k in report]
if hits:
    fails.append("报告出现内部黑话 " + str(len(hits)) + " 个，逐个翻译成人话：")
    for k, v in hits:
        fails.append(f"    {k} → {v}")

# ---- 9 · 破折号与斜体 ----
# 注：下面这行 pattern 里必然含有被禁字符本身，这是检测器不是违规，
# 对本文件做机械自检时把这一行排除掉。
DASH = r"——|—|–|<em>|<i>[^<>]|font-style: *italic"
QUOTE_MARK = ("原文自带", "原文", "引文", "原句", "verbatim")


def dash_hits(path):
    """逐行数，但排除四类合法情形（与全局规则「引用原文里的破折号可保留」一致）：
    围栏代码块内 · 引用块（行首 >）· 行内代码 span · 显式标注了是引文的行。
    这四类装的都是被拆产品的原文，不是我们自己写的话。"""
    hits, in_fence = 0, False
    for line in read(path).split("\n"):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or line.lstrip().startswith(">"):
            continue
        if any(k in line for k in QUOTE_MARK):
            continue
        stripped = re.sub(r"`[^`]*`", "", line)
        hits += len(re.findall(DASH, stripped))
    return hits


for p in [REPORT] + sorted(ROOT.glob("analysis/*.md")) + sorted(ROOT.glob("evidence/*.md")):
    n = dash_hits(p)
    if n:
        fails.append(f"{p} 命中破折号或斜体 {n} 处（已排除行内代码与标注为引文的行）")

# ---- GEO 交接闸 ----
robots = read(ROOT / "raw/robots.txt")
home = read(ROOT / "raw/homepage.html")
geo_trigger = ("GPTBot" in robots or "PerplexityBot" in robots or "FAQPage" in home)
if geo_trigger:
    ran = ("第三方版图" in report or "第三方" in report) and ("AI 可见度" in report or "引用实测" in report)
    handed = "已交接 geo-teardown" in report
    if not (ran or handed):
        fails.append("命中 GEO 交接闸，但报告既没跑精简三项，也没明写已交接")

# ---- 输出 ----
print(f"结论总数 {claims} · 推断 {guesses} · 占比 {ratio:.0%} · 引用编号 {len(cited)} · 索引 {len(known)}")
for w in warns:
    print("提示 ·", w)
if fails:
    print()
    for f in fails:
        print("不合格 ·", f)
    print(f"\n共 {len(fails)} 项不合格，不许交付")
    sys.exit(1)
print("十项机械对账通过")
