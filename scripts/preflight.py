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
SECTIONS = ["元信息", "定位与人群", "增长策略", "商业化", "产品与体验",
            "技术与运营", "结论", "抄改清单", "证据与限制"]
missing = [s for s in SECTIONS if s not in report]
if missing:
    fails.append(f"报告缺小节: {missing}")

# ---- 5 · 窄分类必填字段 ----
FIELDS = {
    ("主导",): "增长章必须点名主导循环（2.0 循环总账）",
    ("护城河",): "定位章必须给护城河判定",
    ("accrual_asset", "累积资产"): "累积资产字段未落到报告（可写在护城河小节）",
    ("exit_cost", "离开成本"): "离开成本字段未落到报告",
    ("最脆",): "结论层必须给最脆的假设",
}
for kws, why in FIELDS.items():
    if not any(k in report for k in kws):
        fails.append(f"缺字段「{kws[0]}」: {why}")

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

# ---- 9 · 破折号与斜体 ----
# 注：下面这行 pattern 里必然含有被禁字符本身，这是检测器不是违规，
# 对本文件做机械自检时把这一行排除掉。
DASH = r"——|—|–|<em>|<i>[^<>]|font-style: *italic"
for p in [REPORT] + sorted(ROOT.glob("analysis/*.md")) + sorted(ROOT.glob("evidence/*.md")):
    n = len(re.findall(DASH, read(p)))
    if n:
        fails.append(f"{p} 命中破折号或斜体 {n} 处")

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
print("九项机械对账通过")
