#!/usr/bin/env python3
"""确定性定价页分析脚本:抽价格 / 判周期 / 数档位 / 查 AI 可读性 / 扫信任信号 / 猜默认选中。

配合 L4 商业化深拆使用。本脚本只做「可被规则确定的抽取」,不做判断,不猜测。
抽不到的一律写 unknown 或进 manual_inputs(人工输入位),绝不编造。

用法:
    python3 analyze_pricing.py <url 或 pricing.html 路径> [--out result.json]

输出约定:
    JSON  -> --out 指定的文件;未指定则打到 stdout(可直接重定向)
    摘要  -> 一律打到 stderr,不污染 JSON
    所以 `python3 analyze_pricing.py <url> > pricing.json` 是安全的。

只用 python3 标准库(urllib / re / json / html / argparse)。单项失败不中断,记进 errors。

两个已知边界,别当成脚本 bug:
    1. 只看静态 HTML。定价页若靠 JS 渲染,金额与默认选中态都可能抓不到。
       征兆是 notes 里出现「疑似 JS 渲染」。此时走 L2 用真实浏览器导出渲染后 HTML,
       存成本地文件再喂给本脚本。
    2. 双轴定价的轴一(人类买家 6 维)靠人读,本脚本只覆盖轴二(AI agent 可读性 4 维)。
       paste test 也必须人工做,见 manual_inputs。
       方法论出处 https://www.growthunhinged.com/p/claude-skills-gtm-and-pricing
"""

import argparse
import gzip
import io
import json
import re
import sys
import time
from html import unescape
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")
TIMEOUT = 25
RATE_LIMIT_SECONDS = 1.0    # 请求限速,别打爆别人服务器
RETRIES = 1                 # 失败重试次数
CONTEXT_PAD = 60            # 金额前后各取多少字符做上下文
MAX_CONTEXTS = 3            # 同一金额最多留几条上下文
CYCLE_WINDOW = 60           # 判周期时在金额附近看多远
TOGGLE_WINDOW = 300         # 判默认选中时在周期词附近看多远(原始 HTML)
JS_RENDER_HINT_CHARS = 800  # 可见文本少于这个量就提示疑似 JS 渲染

CURRENCY_CODES = ("USD CNY RMB EUR GBP JPY AUD CAD INR HKD SGD "
                  "KRW BRL CHF SEK MXN TWD NZD PLN TRY AED SAR").split()

SYMBOL_MAP = {
    "$": "USD", "US$": "USD", "CA$": "CAD", "AU$": "AUD", "A$": "AUD",
    "NZ$": "NZD", "HK$": "HKD", "SG$": "SGD", "S$": "SGD", "NT$": "TWD",
    "R$": "BRL", "€": "EUR", "£": "GBP", "₹": "INR", "₩": "KRW",
    "¥": "CNY_OR_JPY",  # ¥ 中日共用,后面按页面语言线索再定
}

# 金额抽取,四种写法各一条,后面统一去重叠
PRICE_PATTERNS = [
    re.compile(r"(?P<cur>(?:US|CA|AU|NZ|HK|SG|NT|A|S|R)?[$¥€£₹₩])\s?"
               r"(?P<num>\d[\d.,]*)"),
    re.compile(r"(?P<num>\d[\d.,]*)\s?(?P<cur>[€£¥₹])"),
    re.compile(r"\b(?P<cur>" + "|".join(CURRENCY_CODES) + r")\b\s?(?P<num>\d[\d.,]*)"),
    re.compile(r"(?P<num>\d[\d.,]*)\s?\b(?P<cur>" + "|".join(CURRENCY_CODES) + r")\b"),
    re.compile(r"(?P<num>\d[\d.,]*)\s?(?P<cur>元)"),
]

# 周期关键词。顺序即优先级(同距离时靠前的赢)
CYCLE_PATTERNS = [
    ("lifetime", re.compile(r"lifetime|life-time|终身|永久|买断制", re.I)),
    ("one_time", re.compile(r"one[\s-]?time|one[\s-]?off|pay\s?once|single\s+payment"
                            r"|一次性|单次|买断", re.I)),
    ("yearly", re.compile(r"(?<![a-z])(?:year(?:ly)?|annual(?:ly)?|/\s?yr|per\s+year)"
                          r"(?![a-z])|每年|按年|年付|年度|包年|/年", re.I)),
    ("monthly", re.compile(r"(?<![a-z])(?:month(?:ly)?|/\s?mo|per\s+month)(?![a-z])"
                           r"|每月|按月|月付|月度|包月|/月", re.I)),
    ("weekly", re.compile(r"(?<![a-z])(?:week(?:ly)?|/\s?wk|per\s+week)(?![a-z])"
                          r"|每周|周付", re.I)),
    ("usage", re.compile(r"per\s+(?:seat|user|credit|request|token|1k|1,000|message)"
                         r"|按量|按次|每千", re.I)),
]

# 档位名。英文用字母边界防误伤(Pro 不会命中 Professional),中文直接子串
TIER_PATTERNS_EN = [
    "Free", "Trial", "Starter", "Basic", "Lite", "Hobby", "Personal",
    "Individual", "Standard", "Essential", "Essentials", "Plus", "Pro",
    "Professional", "Premium", "Advanced", "Growth", "Team", "Teams",
    "Business", "Scale", "Enterprise", "Ultimate", "Unlimited", "Custom",
]
TIER_PATTERNS_CN = [
    "免费版", "免费", "基础版", "入门版", "标准版", "进阶版", "专业版",
    "高级版", "旗舰版", "团队版", "企业版", "定制版",
]
# 同义 / 复数归一,避免同一档被数两次
TIER_CANONICAL = {
    "Teams": "Team", "Professional": "Pro", "Essentials": "Essential",
    "Individual": "Personal", "免费": "免费版",
}

# 限额描述(AI 可读性第四维):数字紧挨着额度单位才算数
LIMIT_UNIT_PATTERN = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s?(?:k|K|万)?\s?"
    r"(credits?|requests?|seats?|users?|tokens?|messages?|queries|generations?"
    r"|projects?|workspaces?|GB|TB|MB|minutes?|hours?|words?|images?"
    r"|次|条|个席位|席位|额度|积分|点数|人)(?![a-zA-Z])")

TRUST_PATTERNS = {
    "退款保证": re.compile(r"money[\s-]?back|refund(?:able|s|ed)?|guarantee[ds]?"
                       r"|无理由退款|退款保证|全额退款|退款", re.I),
    "免信用卡": re.compile(r"no\s+credit\s+card(?:\s+required)?|免信用卡|无需信用卡"
                       r"|不需要信用卡", re.I),
    "随时取消": re.compile(r"cancel\s+any\s?time|随时取消|随时退订", re.I),
    "安全合规": re.compile(r"SOC\s?2|SOC2|ISO\s?27001|GDPR|HIPAA|CCPA|PCI[\s-]?DSS"
                       r"|等保|隐私政策|数据合规", re.I),
    "客户背书文案": re.compile(r"trusted\s+by|used\s+by|loved\s+by|powering\s+\d"
                         r"|join\s+\d[\d,+]*\s|已服务|信赖|客户遍布", re.I),
    "评价区块": re.compile(r"testimonial|what\s+(?:our\s+)?(?:customers|users)\s+say"
                       r"|customer\s+stor(?:y|ies)|G2|Capterra|Trustpilot"
                       r"|用户评价|客户评价|好评", re.I),
}
LOGO_IMG_PATTERN = re.compile(
    r"<img\b[^>]*(?:src|alt|class)\s*=\s*[\"'][^\"']*"
    r"(logo|customer|client|brand|partner|trusted)[^\"']*[\"'][^>]*>", re.I)

# 默认选中的痕迹。命中一条算一票
TOGGLE_SIGNALS = [
    ("checked 属性", re.compile(r"(?<![-\w])checked(?![-\w])")),
    ("aria-pressed=true", re.compile(r"aria-pressed\s*=\s*[\"']true[\"']", re.I)),
    ("aria-checked=true", re.compile(r"aria-checked\s*=\s*[\"']true[\"']", re.I)),
    ("aria-selected=true", re.compile(r"aria-selected\s*=\s*[\"']true[\"']", re.I)),
    ("data-state=checked/active",
     re.compile(r"data-state\s*=\s*[\"'](?:checked|active|on|selected)[\"']", re.I)),
    ("data-active=true", re.compile(r"data-(?:active|selected)\s*=\s*[\"']true[\"']",
                                    re.I)),
    ("class 含 active/selected",
     re.compile(r"class\s*=\s*[\"'][^\"']*(?<![-\w])"
                r"(?:active|selected|is-active|is-selected|current|on)"
                r"(?![-\w])[^\"']*[\"']", re.I)),
    ("defaultValue 指向周期",
     re.compile(r"default(?:Value|Checked|Selected)\s*[=:]\s*[\"'{]?"
                r"\s*(?:true|year|annual|month)", re.I)),
]
ANNUAL_DISCOUNT_PATTERN = re.compile(
    r"save\s+(?:up\s+to\s+)?\d+\s?%|\d+\s?%\s+off|\d+\s+months?\s+free"
    r"|2\s+months?\s+free|省\s?\d+|立省|直降|折扣|优惠\s?\d+", re.I)

# 反爬拦截页的特征。抓到 200 但内容是这些,说明拿到的不是定价页
BLOCK_HINT_PATTERN = re.compile(
    r"just a moment|checking your browser|cf-browser-verification|cf_chl"
    r"|enable\s+javascript|verify\s+you\s+are\s+human|access\s+denied"
    r"|请开启\s?javascript|人机验证|安全验证", re.I)

CYCLE_TOKEN_PATTERNS = {
    "monthly": re.compile(r"(?<![a-z])month(?:ly)?(?![a-z])|/\s?mo(?![a-z])"
                          r"|每月|月付|按月|包月", re.I),
    "yearly": re.compile(r"(?<![a-z])(?:year(?:ly)?|annual(?:ly)?)(?![a-z])"
                         r"|/\s?yr(?![a-z])|每年|年付|按年|包年", re.I),
}

_last_request_at = 0.0


# ---------- 采集 ----------

def fetch(url):
    """限速抓取,返回解码后的 HTML 文本。异常上抛给调用方记录。"""
    global _last_request_at
    last_err = None
    for attempt in range(RETRIES + 1):
        wait = RATE_LIMIT_SECONDS - (time.time() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        try:
            req = Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
            })
            with urlopen(req, timeout=TIMEOUT) as resp:
                data = resp.read()
                _last_request_at = time.time()
                if (resp.headers.get("Content-Encoding") == "gzip"
                        or data[:2] == b"\x1f\x8b"):
                    try:
                        data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
                    except OSError:
                        pass
                return data.decode("utf-8", errors="replace"), resp.geturl()
        except Exception as e:  # noqa: BLE001 单项失败不中断
            last_err = e
            _last_request_at = time.time()
            if attempt < RETRIES:
                time.sleep(2)
    raise last_err


def load_source(target, result):
    """target 可以是 URL,也可以是已落盘的 HTML 文件路径。"""
    p = Path(target).expanduser()
    if p.exists() and p.is_file():
        result["source"] = {"type": "file", "path": str(p.resolve())}
        return p.read_text(encoding="utf-8", errors="replace")

    url = target if target.startswith("http") else "https://" + target
    html, final_url = fetch(url)
    result["source"] = {
        "type": "url", "requested": url, "final_url": final_url,
        "redirected": urlparse(final_url).path.rstrip("/")
                      != urlparse(url).path.rstrip("/"),
        "bytes": len(html.encode()),
    }
    return html


# ---------- 文本处理 ----------

def to_visible_text(html):
    """去脚本 / 样式 / 注释 / 标签,得到近似「渲染后可见文本」,空白压成单空格。"""
    t = re.sub(r"(?is)<(script|style|noscript|template|svg)\b.*?</\1\s*>", " ", html)
    t = re.sub(r"(?s)<!--.*?-->", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = unescape(t).replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", t).strip()


def snippet(text, start, end, pad=CONTEXT_PAD):
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    s = text[a:b].strip()
    return ("…" if a > 0 else "") + s + ("…" if b < len(text) else "")


def parse_amount(raw):
    """把 1,299.00 / 1.299,00 / 12,50 之类统一成 float。判不出来返回 None。"""
    s = raw.strip().strip(".,")
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", s):
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v < 1e9 else None


def resolve_yen(text):
    """¥ 中日共用。按页面语言线索定,定不了就保留 CNY_OR_JPY,不猜。"""
    if re.search(r"元|人民币|微信支付|支付宝|简体中文", text):
        return "CNY"
    if re.search(r"円|日本|税込|クレジット", text):
        return "JPY"
    return "CNY_OR_JPY"


# ---------- 1. 价格抽取 ----------

def extract_prices(text):
    """跑完全部金额正则,再按位置去重叠,返回 [(start, end, currency, amount, raw)]。"""
    hits = []
    for pat in PRICE_PATTERNS:
        for m in pat.finditer(text):
            cur_raw = m.group("cur")
            amount = parse_amount(m.group("num"))
            if amount is None:
                continue
            cur = SYMBOL_MAP.get(cur_raw)
            if cur is None:
                cur = "CNY" if cur_raw == "元" else cur_raw.upper()
            if cur == "RMB":
                cur = "CNY"
            if cur == "CNY_OR_JPY":
                cur = resolve_yen(text)
            hits.append((m.start(), m.end(), cur, amount, m.group(0).strip()))

    # 同一处被多条正则命中时,留起点最早且跨度最长的那条
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0])))
    kept, cursor = [], -1
    for h in hits:
        if h[0] >= cursor:
            kept.append(h)
            cursor = h[1]
    return kept


def cycle_of(text, start, end):
    """在金额附近找周期词,取距离最近的。找不到返回 (unknown, None)。"""
    a = max(0, start - CYCLE_WINDOW)
    b = min(len(text), end + CYCLE_WINDOW)
    window = text[a:b]
    rel = start - a
    best = None
    for name, pat in CYCLE_PATTERNS:
        for m in pat.finditer(window):
            dist = 0 if m.start() <= rel <= m.end() else \
                min(abs(m.start() - rel), abs(m.end() - rel))
            if best is None or dist < best[0]:
                best = (dist, name, m.group(0).strip())
    return (best[1], best[2]) if best else ("unknown", None)


def build_price_report(text):
    hits = extract_prices(text)
    grouped = {}
    for start, end, cur, amount, raw in hits:
        cyc, evid = cycle_of(text, start, end)
        key = (cur, amount)
        g = grouped.setdefault(key, {
            "currency": cur, "amount": amount, "raw_forms": [],
            "occurrences": 0, "cycle_votes": {}, "cycle_evidence": [],
            "contexts": [],
        })
        g["occurrences"] += 1
        if raw not in g["raw_forms"]:
            g["raw_forms"].append(raw)
        g["cycle_votes"][cyc] = g["cycle_votes"].get(cyc, 0) + 1
        if evid and evid not in g["cycle_evidence"]:
            g["cycle_evidence"].append(evid)
        if len(g["contexts"]) < MAX_CONTEXTS:
            g["contexts"].append(snippet(text, start, end))

    items = []
    for g in grouped.values():
        votes = g["cycle_votes"]
        # 多数票定周期;unknown 只在没有任何有效票时才当结果
        real = {k: v for k, v in votes.items() if k != "unknown"}
        pool = real or votes
        g["cycle"] = max(sorted(pool.items()), key=lambda kv: kv[1])[0]
        items.append(g)
    items.sort(key=lambda x: (x["currency"], x["amount"]))
    return items


# ---------- 2. 周期识别(页面级) ----------

def build_cycle_report(text, price_items):
    keyword_hits = {}
    for name, pat in CYCLE_PATTERNS:
        found = pat.findall(text)
        if found:
            keyword_hits[name] = len(found)

    by_cycle = {}
    for it in price_items:
        by_cycle.setdefault(it["cycle"], []).append(
            f"{it['currency']} {it['amount']:g}")
    return {
        "keyword_hits": keyword_hits,
        "prices_by_cycle": {k: sorted(set(v)) for k, v in sorted(by_cycle.items())},
        "note": "周期靠金额附近 60 字符内最近的关键词判定。"
                "同一区块同时写月价年价时可能串档,拿 L3 截图核对。",
    }


# ---------- 3. 档位识别 ----------

def build_tier_report(text, price_items):
    found = {}
    for name in TIER_PATTERNS_EN:
        pat = re.compile(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])")
        n = len(pat.findall(text))
        if n:
            canon = TIER_CANONICAL.get(name, name)
            found[canon] = found.get(canon, 0) + n
    for name in TIER_PATTERNS_CN:
        n = text.count(name)
        if n:
            canon = TIER_CANONICAL.get(name, name)
            found[canon] = found.get(canon, 0) + n

    contact_sales = bool(re.search(
        r"contact\s+(?:us|sales)|talk\s+to\s+sales|get\s+a\s+quote"
        r"|联系销售|联系我们获取报价|定制报价", text, re.I))

    names = sorted(found, key=lambda k: (-found[k], k))
    n_tiers = len(names)
    # 用「月付价格档数」交叉验证,对不上就降置信度,不硬凑
    monthly_prices = {it["amount"] for it in price_items if it["cycle"] == "monthly"}
    m = len(monthly_prices)
    if n_tiers >= 2 and m and abs(m - n_tiers) <= 1:
        conf = "high"
    elif n_tiers >= 2:
        conf = "medium"
    else:
        conf = "low"

    return {
        "names_found": names,
        "mention_counts": {k: found[k] for k in names},
        "count_estimate": n_tiers,
        "confidence": conf,
        "has_contact_sales_tier": contact_sales,
        "cross_check": {"distinct_monthly_prices": m, "tier_names": n_tiers},
        "note": "档位名靠词表命中,页面导航或正文里出现同名词会虚高。"
                "confidence 非 high 时以截图为准。",
    }


# ---------- 4. AI 可读性(双轴之轴二) ----------

def walk_jsonld(node, types, flags):
    if isinstance(node, dict):
        t = node.get("@type")
        for v in ([t] if isinstance(t, str) else (t or [])):
            if isinstance(v, str):
                types.add(v)
        for key in ("price", "priceCurrency", "offers", "priceSpecification"):
            if key in node:
                flags.add(key)
        for v in node.values():
            walk_jsonld(v, types, flags)
    elif isinstance(node, list):
        for v in node:
            walk_jsonld(v, types, flags)


def build_ai_readability(html, text, price_items, result):
    checks = {}

    # 维度一:价格在不在纯文本里
    text_prices = [it for it in price_items]
    raw_only = len(extract_prices(html)) - len(extract_prices(text))
    checks["价格在纯文本中"] = {
        "pass": bool(text_prices),
        "evidence": (f"去标签后命中 {len(text_prices)} 个去重金额,"
                     f"示例 {', '.join(i['raw_forms'][0] for i in text_prices[:3])}"
                     if text_prices else
                     f"去标签后 0 个金额;原始 HTML 里另有约 {max(raw_only, 0)} 处金额样式"
                     f"字符串,说明价格可能只存在于属性 / 脚本 / 图片中"),
    }

    # 维度二:JSON-LD 有没有 Product / Offer
    types, flags, parse_errors = set(), set(), 0
    for block in re.findall(
            r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            html, re.S | re.I):
        try:
            walk_jsonld(json.loads(block.strip()), types, flags)
        except json.JSONDecodeError:
            parse_errors += 1
    if parse_errors:
        result["errors"].append(f"json-ld 解析失败 {parse_errors} 块")
    hit_types = sorted(t for t in types
                       if t in ("Product", "Offer", "AggregateOffer",
                                "SoftwareApplication", "Service", "PriceSpecification"))
    has_offer = any(t in ("Product", "Offer", "AggregateOffer") for t in hit_types)
    checks["JSON-LD 含 Product/Offer"] = {
        "pass": has_offer,
        "evidence": (f"命中类型 {hit_types};含价格字段 {sorted(flags) or '无'}"
                     if types else "页面没有 application/ld+json 块"),
    }

    # 维度三:FAQ 结构
    faq_ways = []
    if re.search(r"[\"']FAQPage[\"']", html):
        faq_ways.append("FAQPage schema")
    n_details = len(re.findall(r"<details\b", html, re.I))
    if n_details:
        faq_ways.append(f"details/summary 折叠块 {n_details} 个")
    if re.search(r"(?:frequently\s+asked|FAQ|常见问题|常见疑问|问答)", text, re.I):
        faq_ways.append("FAQ 标题文案")
    checks["FAQ 可抽取"] = {
        "pass": bool(faq_ways),
        "evidence": " · ".join(faq_ways) if faq_ways else "未见 FAQ schema / 折叠块 / FAQ 标题",
    }

    # 维度四:每档限额有没有文字描述
    limits = [snippet(text, m.start(), m.end(), 25)
              for m in LIMIT_UNIT_PATTERN.finditer(text)]
    checks["限额有文字描述"] = {
        "pass": len(limits) >= 2,
        "evidence": (f"命中 {len(limits)} 处「数字 + 额度单位」,示例 "
                     + " | ".join(limits[:3])) if limits else
                    "未见「数字 + credits/seats/GB/次数」这类可被机器读出的限额描述",
    }

    passed = sum(1 for c in checks.values() if c["pass"])
    return {
        "score": f"{passed}/4",
        "passed": passed,
        "checks": checks,
        "method": "Kyle Poyar 双轴定价之轴二(AI agent 可读性)"
                  " https://www.growthunhinged.com/p/claude-skills-gtm-and-pricing",
    }


# ---------- 5. 信任信号 ----------

def build_trust_report(html, text):
    out = {}
    for label, pat in TRUST_PATTERNS.items():
        ms = list(pat.finditer(text))
        out[label] = {
            "hits": len(ms),
            "evidence": [snippet(text, m.start(), m.end(), 40) for m in ms[:3]],
        }
    logos = LOGO_IMG_PATTERN.findall(html)
    out["客户 logo 图片"] = {
        "hits": len(logos),
        "evidence": [f"img 标签 src/alt/class 命中 {k}" for k in sorted(set(logos))[:3]],
        "note": "只数了带 logo/customer/client/brand 字样的 img。"
                "用 CSS 背景图或雪碧图铺 logo 墙的站会漏数,以截图为准。",
    }
    return out


# ---------- 6. 默认选中检测 ----------

def build_default_selection(html):
    # 先标出所有周期词的位置,再让每个「选中痕迹」只投给距离最近的那一个。
    # 不能用窗口内全投:月付年付按钮通常挨在一起,窗口重叠会让两边同时得票。
    tokens = []
    for cycle, tok in CYCLE_TOKEN_PATTERNS.items():
        for tm in tok.finditer(html):
            tokens.append(((tm.start() + tm.end()) // 2, cycle, tm.group(0).strip()))

    counts = {"monthly": 0, "yearly": 0}
    evidence = {"monthly": [], "yearly": []}
    ambiguous = 0

    for label, sig in TOGGLE_SIGNALS:
        for sm in sig.finditer(html):
            if not tokens:
                break
            mid = (sm.start() + sm.end()) // 2
            dist, cycle, tok_text = min(
                ((abs(mid - pos), cyc, txt) for pos, cyc, txt in tokens),
                key=lambda x: x[0])
            if dist > TOGGLE_WINDOW:
                continue
            # 两个周期词离得一样近就弃票,宁可 unknown 也不瞎判
            if any(abs(mid - pos) == dist and cyc != cycle
                   for pos, cyc, _ in tokens):
                ambiguous += 1
                continue
            counts[cycle] += 1
            if len(evidence[cycle]) < 3:
                evidence[cycle].append({
                    "signal": label,
                    "nearest_token": tok_text,
                    "distance_chars": dist,
                    "near": re.sub(r"\s+", " ",
                                   html[max(0, sm.start() - 60):
                                        sm.end() + 60]).strip()[:160],
                })

    hi = max(counts, key=lambda k: counts[k])
    lo = "yearly" if hi == "monthly" else "monthly"
    if counts[hi] == 0 or counts[hi] == counts[lo]:
        default_cycle, conf = "unknown", "unknown"
    elif counts[hi] >= 2 and counts[hi] >= counts[lo] * 2:
        default_cycle, conf = hi, "high"
    else:
        default_cycle, conf = hi, "low"

    discounts = sorted({re.sub(r"\s+", " ", m.group(0)).strip()
                        for m in ANNUAL_DISCOUNT_PATTERN.finditer(html)})[:5]
    return {
        "default_cycle": default_cycle,
        "confidence": conf,
        "signal_counts": counts,
        "ambiguous_signals": ambiguous,
        "evidence": evidence,
        "annual_discount_hints": discounts,
        "note": "只看静态 HTML 的属性痕迹。默认态若由 JS 在客户端设置,这里必然测不准。"
                "结论以 L2 浏览器实拍的定价页首屏截图为准,拿不到就填 unknown。",
    }


# ---------- 组装 ----------

def analyze(target):
    result = {
        "analyzed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": {"type": "unknown", "input": target},
        "errors": [],
        "notes": [],
    }
    try:
        html = load_source(target, result)
    except Exception as e:  # noqa: BLE001 抓不到也要出一份带 errors 的 JSON
        result["errors"].append(f"load source: {e}")
        code = getattr(e, "code", None)
        if code in (401, 403, 429, 503):
            result["notes"].append(
                f"HTTP {code},站点挡掉了普通请求(Cloudflare 之类)。"
                "别加重试别换 UA 硬闯,走 L2 用你已登录的真实浏览器打开定价页,"
                "另存渲染后 HTML,再把文件路径喂给本脚本。")
        else:
            result["notes"].append(
                "没拿到页面内容,以下字段全部为空。"
                "换 L2 浏览器导出渲染后 HTML 存本地,再把文件路径喂给本脚本。")
        return result

    text = to_visible_text(html)
    result["source"]["visible_text_chars"] = len(text)
    if BLOCK_HINT_PATTERN.search(text[:3000]):
        result["notes"].append(
            "页面文本命中反爬拦截页特征(人机验证 / 请开启 JavaScript 之类),"
            "拿到的很可能不是定价页本身。下面所有字段按未知处理,改走 L2 浏览器。")
    if len(text) < JS_RENDER_HINT_CHARS:
        result["notes"].append(
            f"可见文本仅 {len(text)} 字符,疑似 JS 渲染,或页面本身极简。"
            "定价信息若确实缺失,走 L2 用真实浏览器导出渲染后 HTML,存成文件再跑一次。")

    # 价格先算,后面几步(周期分布 / 档位交叉验证 / AI 可读性)都要用
    price_items = []
    try:
        price_items = build_price_report(text)
    except Exception as e:  # noqa: BLE001
        result["errors"].append(f"price extract: {e}")
    result["prices"] = {"count": len(price_items), "items": price_items}

    for key, fn in (
        ("billing_cycles", lambda: build_cycle_report(text, price_items)),
        ("tiers", lambda: build_tier_report(text, price_items)),
        ("ai_readability", lambda: build_ai_readability(html, text, price_items, result)),
        ("trust_signals", lambda: build_trust_report(html, text)),
        ("default_selection", lambda: build_default_selection(html)),
    ):
        try:
            result[key] = fn()
        except Exception as e:  # noqa: BLE001 单项失败不中断
            result[key] = {"error": str(e)}
            result["errors"].append(f"{key}: {e}")

    result["manual_inputs"] = [
        {"item": "paste test",
         "how": "把这个定价页 URL 丢给一个联网 LLM,问「有哪些套餐,分别多少钱」。"
                "答不全或答错,就是 AI 可读性的真实 gap,比本脚本的四项检查更狠。",
         "value": "未填"},
        {"item": "付费墙实测触发点",
         "how": "L3 流程录制里走到被拦下的那一步,记「第几步 / 做了什么动作 / 拦截文案」。",
         "value": "未填"},
        {"item": "credits 单位经济学",
         "how": "1 credit 换算到多少次调用,再对模型 API 报价估成本,算 credit-to-cost ratio。"
                "AI 原生产品毛利常在 50 到 60%,传统 SaaS 80 到 90%,"
                "对不上说明定价页藏了限速或降级。页面基本不写,只能靠文档 + 实测。",
         "value": "未填"},
        {"item": "人类买家 6 维打分",
         "how": "价值主张清晰度 / 套餐差异 / 认知负荷 / 信任信号 / 定价心理 / 透明度,"
                "各 1 到 5 分,由人看截图打,脚本不代劳。",
         "value": "未填"},
    ]
    return result


# ---------- 摘要打印(stderr) ----------

def print_summary(r, stream=sys.stderr):
    w = lambda s="": print(s, file=stream)  # noqa: E731
    src = r.get("source", {})
    w(f"定价页分析 · {src.get('final_url') or src.get('path') or src.get('input')}")

    prices = r.get("prices", {})
    items = prices.get("items", [])
    w(f"  金额: {prices.get('count', 0)} 个(去重后)")
    for it in items[:8]:
        cyc = it.get("cycle", "unknown")
        w(f"    {it['currency']} {it['amount']:g}  周期={cyc}"
          f"  出现 {it['occurrences']} 次  {it['raw_forms'][0]}")
    if len(items) > 8:
        w(f"    …另有 {len(items) - 8} 个,见 JSON")

    cyc = r.get("billing_cycles", {})
    if cyc.get("keyword_hits"):
        w("  周期关键词: " + " · ".join(f"{k} {v}"
                                   for k, v in cyc["keyword_hits"].items()))

    t = r.get("tiers", {})
    if t.get("names_found"):
        w(f"  档位: {' · '.join(t['names_found'])}"
          f"  (估计 {t['count_estimate']} 档,置信度 {t['confidence']})")
    elif t:
        w("  档位: 未命中已知档位名")
    if t.get("has_contact_sales_tier"):
        w("    含「联系销售」型档位(无标价)")

    d = r.get("default_selection", {})
    if d:
        w(f"  默认周期: {d.get('default_cycle', 'unknown')}"
          f" (置信度 {d.get('confidence', 'unknown')},"
          f" 票数 月 {d.get('signal_counts', {}).get('monthly', 0)}"
          f" / 年 {d.get('signal_counts', {}).get('yearly', 0)})")
        if d.get("annual_discount_hints"):
            w("    年付折扣话术: " + " · ".join(d["annual_discount_hints"][:3]))

    ai = r.get("ai_readability", {})
    if ai.get("checks"):
        w(f"  AI 可读性: {ai['score']}")
        for name, c in ai["checks"].items():
            w(f"    [{'pass' if c['pass'] else 'fail'}] {name}: {c['evidence'][:110]}")

    trust = r.get("trust_signals", {})
    if trust:
        w("  信任信号: " + " · ".join(f"{k} {v.get('hits', 0)}"
                                  for k, v in trust.items()))

    if r.get("manual_inputs"):
        w(f"  人工输入位: {len(r['manual_inputs'])} 条待填(paste test / 付费墙 / "
          f"credits 经济学 / 6 维打分)")
    for n in r.get("notes", []):
        w(f"  注意: {n}")
    if r.get("errors"):
        w(f"  错误 {len(r['errors'])} 条(不中断,详见 JSON errors 字段)")


def main():
    ap = argparse.ArgumentParser(
        description="定价页确定性分析:抽价格 / 判周期 / 数档位 / 查 AI 可读性 / "
                    "扫信任信号 / 猜默认选中")
    ap.add_argument("target", help="定价页 URL,或已落盘的 pricing.html 文件路径")
    ap.add_argument("--out", help="JSON 输出文件路径;不给就打到 stdout")
    args = ap.parse_args()

    result = analyze(args.target)
    payload = json.dumps(result, ensure_ascii=False, indent=2)

    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload, encoding="utf-8")
        print(f"JSON 已写入 {out}", file=sys.stderr)
    else:
        print(payload)

    print_summary(result)
    sys.exit(0)


if __name__ == "__main__":
    main()
