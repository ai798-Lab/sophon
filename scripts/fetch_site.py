#!/usr/bin/env python3
"""确定性采集脚本:给定站点 URL,抓取拆解所需的原始素材并落盘。

用法:
    python3 fetch_site.py <url> [output_dir]

只用 python3 标准库。单项失败不中断,全部结果写入 capture_summary.json。
产物目录结构:
    <output_dir>/
      homepage.html          首页
      pages/<slug>.html      常见路径页(pricing / blog / tools / ...)
      robots.txt
      sitemaps/<n>.xml       抓到的 sitemap 原文
      sitemap_urls.txt       所有 sitemap URL 汇总(每行一个)
      css/<n>.css            首页引用的主 CSS 文件
      capture_summary.json   采集摘要(结构化数据 + 统计 + 错误记录)
"""

import gzip
import io
import json
import re
import sys
import time
from html import unescape
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from pathlib import Path

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")
TIMEOUT = 25
RATE_LIMIT_SECONDS = 1.0   # 请求限速,别打爆别人服务器
MAX_CHILD_SITEMAPS = 20    # sitemap index 最多下钻的子 sitemap 数
MAX_CSS_FILES = 3

COMMON_PATHS = [
    "/pricing", "/plans", "/tools", "/free-tools", "/blog",
    "/features", "/about", "/about-us", "/affiliate", "/affiliates",
    "/affiliate-program", "/integrations", "/changelog", "/customers",
    "/case-studies", "/alternatives",
]

SOCIAL_PATTERNS = {
    "x_twitter": r"https?://(?:www\.)?(?:twitter\.com|x\.com)/[A-Za-z0-9_]+",
    "youtube": r"https?://(?:www\.)?youtube\.com/[@\w/-]+",
    "linkedin": r"https?://(?:www\.)?linkedin\.com/(?:company|in)/[\w-]+",
    "tiktok": r"https?://(?:www\.)?tiktok\.com/@[\w.-]+",
    "instagram": r"https?://(?:www\.)?instagram\.com/[\w.-]+",
    "facebook": r"https?://(?:www\.)?facebook\.com/[\w.-]+",
    "github": r"https?://(?:www\.)?github\.com/[\w-]+",
    "discord": r"https?://(?:www\.)?discord\.(?:gg|com)/[\w-]+",
}

_last_request_at = 0.0


def fetch(url):
    """限速抓取,返回 (bytes, final_url, content_type)。异常上抛给调用方记录。"""
    global _last_request_at
    wait = RATE_LIMIT_SECONDS - (time.time() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    req = Request(url, headers={"User-Agent": UA, "Accept": "*/*",
                                "Accept-Language": "en-US,en;q=0.9"})
    with urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read()
        _last_request_at = time.time()
        ctype = resp.headers.get("Content-Type", "")
        if resp.headers.get("Content-Encoding") == "gzip" or data[:2] == b"\x1f\x8b":
            try:
                data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
            except OSError:
                pass
        return data, resp.geturl(), ctype


def fetch_text(url):
    data, final_url, ctype = fetch(url)
    return data.decode("utf-8", errors="replace"), final_url, ctype


def slugify(path):
    s = re.sub(r"[^a-zA-Z0-9]+", "-", path).strip("-")
    return s or "root"


def extract_meta(html):
    """从 HTML 提取 title / meta / OG / canonical / JSON-LD。"""
    out = {}
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    out["title"] = unescape(m.group(1).strip()) if m else None

    metas = {}
    for tag in re.findall(r"<meta\s[^>]+>", html, re.I):
        name_m = re.search(r"(?:name|property)\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
        content_m = re.search(r"content\s*=\s*[\"']([^\"']*)[\"']", tag, re.I)
        if name_m and content_m:
            key = name_m.group(1).lower()
            if key in metas:
                continue
            metas[key] = unescape(content_m.group(1))
    out["meta_description"] = metas.get("description")
    out["meta_robots"] = metas.get("robots")
    out["og"] = {k: v for k, v in metas.items() if k.startswith("og:")}
    out["twitter_card"] = {k: v for k, v in metas.items() if k.startswith("twitter:")}

    m = re.search(r"<link[^>]+rel=[\"']canonical[\"'][^>]*href=[\"']([^\"']+)[\"']",
                  html, re.I) or \
        re.search(r"<link[^>]+href=[\"']([^\"']+)[\"'][^>]*rel=[\"']canonical[\"']",
                  html, re.I)
    out["canonical"] = m.group(1) if m else None

    jsonld = []
    for block in re.findall(
            r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
            html, re.S | re.I):
        try:
            jsonld.append(json.loads(block.strip()))
        except json.JSONDecodeError:
            jsonld.append({"_parse_error": True, "_raw_head": block.strip()[:500]})
    out["json_ld"] = jsonld
    return out


def extract_social_links(html):
    found = {}
    for name, pat in SOCIAL_PATTERNS.items():
        hits = sorted(set(re.findall(pat, html)))
        # 过滤分享类 URL(intent / sharer)
        hits = [h for h in hits if "intent" not in h and "sharer" not in h
                and "/share" not in h]
        if hits:
            found[name] = hits[:5]
    return found


def extract_internal_links(html, base_url):
    host = urlparse(base_url).netloc
    links = set()
    for href in re.findall(r"<a\s[^>]*href=[\"']([^\"'#]+)[\"']", html, re.I):
        full = urljoin(base_url, href)
        p = urlparse(full)
        if p.netloc == host and p.scheme in ("http", "https"):
            links.add(p.path or "/")
    return sorted(links)


def extract_css_urls(html, base_url):
    urls = []
    for tag in re.findall(r"<link\s[^>]+>", html, re.I):
        if not re.search(r"rel=[\"']stylesheet[\"']", tag, re.I):
            continue
        m = re.search(r"href=[\"']([^\"']+)[\"']", tag, re.I)
        if m:
            urls.append(urljoin(base_url, m.group(1)))
    seen, out = set(), []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def collect_sitemaps(base_url, robots_text, out_dir, summary):
    """从 robots.txt 或默认路径找 sitemap,递归下钻 index,汇总 URL 并统计。"""
    sm_urls = []
    if robots_text:
        sm_urls = re.findall(r"(?im)^sitemap:\s*(\S+)", robots_text)
    if not sm_urls:
        sm_urls = [urljoin(base_url, "/sitemap.xml")]

    sm_dir = out_dir / "sitemaps"
    sm_dir.mkdir(exist_ok=True)
    all_urls, fetched, queue = [], [], list(sm_urls)
    n = 0
    while queue and len(fetched) < 1 + MAX_CHILD_SITEMAPS:
        sm = queue.pop(0)
        try:
            text, _, _ = fetch_text(sm)
        except Exception as e:
            summary["errors"].append(f"sitemap {sm}: {e}")
            continue
        n += 1
        (sm_dir / f"{n:02d}-{slugify(urlparse(sm).path)}.xml").write_text(
            text, encoding="utf-8")
        fetched.append(sm)
        locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", text)
        if "<sitemapindex" in text:
            queue.extend(locs)
        else:
            all_urls.extend(unescape(u) for u in locs)

    (out_dir / "sitemap_urls.txt").write_text("\n".join(all_urls), encoding="utf-8")

    prefix_counts = {}
    for u in all_urls:
        path = urlparse(u).path
        seg = path.strip("/").split("/")[0] if path.strip("/") else "(homepage)"
        prefix_counts[seg] = prefix_counts.get(seg, 0) + 1
    top = dict(sorted(prefix_counts.items(), key=lambda x: -x[1])[:30])
    summary["sitemap"] = {
        "sitemap_files_fetched": fetched,
        "total_urls": len(all_urls),
        "path_prefix_distribution_top30": top,
    }


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        print("用法: python3 fetch_site.py <url> [输出目录]")
        sys.exit(0 if len(sys.argv) > 1 else 1)
    url = sys.argv[1]
    if not url.startswith("http"):
        url = "https://" + url
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    domain = parsed.netloc.replace("www.", "")

    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else \
        Path.cwd() / f"teardown-{domain}" / "raw"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "pages").mkdir(exist_ok=True)
    (out_dir / "css").mkdir(exist_ok=True)

    summary = {"target": base, "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "output_dir": str(out_dir), "errors": []}

    # 1. 首页
    homepage_html = ""
    try:
        homepage_html, final_url, _ = fetch_text(base + "/")
        (out_dir / "homepage.html").write_text(homepage_html, encoding="utf-8")
        summary["homepage"] = {"final_url": final_url,
                               "bytes": len(homepage_html.encode())}
    except Exception as e:
        summary["errors"].append(f"homepage: {e}")

    # 2. 首页结构化数据 / 社媒 / 内链
    if homepage_html:
        try:
            summary["homepage_meta"] = extract_meta(homepage_html)
        except Exception as e:
            summary["errors"].append(f"meta extract: {e}")
        try:
            summary["social_links"] = extract_social_links(homepage_html)
        except Exception as e:
            summary["errors"].append(f"social extract: {e}")
        try:
            summary["homepage_internal_links"] = \
                extract_internal_links(homepage_html, base)
        except Exception as e:
            summary["errors"].append(f"links extract: {e}")

    # 3. 常见路径
    pages = {}
    for path in COMMON_PATHS:
        try:
            text, final_url, ctype = fetch_text(base + path)
            if "html" not in ctype and "<html" not in text[:2000].lower():
                pages[path] = {"status": "skipped_non_html", "content_type": ctype}
                continue
            fname = f"{slugify(path)}.html"
            (out_dir / "pages" / fname).write_text(text, encoding="utf-8")
            redirected = urlparse(final_url).path.rstrip("/") != path.rstrip("/")
            pages[path] = {"status": "saved", "file": f"pages/{fname}",
                           "final_url": final_url, "redirected": redirected,
                           "bytes": len(text.encode())}
        except Exception as e:
            pages[path] = {"status": "failed", "error": str(e)}
    summary["common_paths"] = pages

    # 4. robots.txt
    robots_text = ""
    try:
        robots_text, _, _ = fetch_text(base + "/robots.txt")
        (out_dir / "robots.txt").write_text(robots_text, encoding="utf-8")
        summary["robots"] = {"bytes": len(robots_text.encode())}
    except Exception as e:
        summary["errors"].append(f"robots.txt: {e}")

    # 5. sitemap 及规模统计
    try:
        collect_sitemaps(base, robots_text, out_dir, summary)
    except Exception as e:
        summary["errors"].append(f"sitemap collection: {e}")

    # 6. 主 CSS
    css_report = []
    if homepage_html:
        try:
            for i, css_url in enumerate(
                    extract_css_urls(homepage_html, base)[:MAX_CSS_FILES], 1):
                try:
                    text, _, _ = fetch_text(css_url)
                    fname = f"{i:02d}.css"
                    (out_dir / "css" / fname).write_text(text, encoding="utf-8")
                    css_report.append({"url": css_url, "file": f"css/{fname}",
                                       "bytes": len(text.encode())})
                except Exception as e:
                    css_report.append({"url": css_url, "error": str(e)})
        except Exception as e:
            summary["errors"].append(f"css extract: {e}")
    summary["css_files"] = css_report

    out = out_dir / "capture_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"采集完成: {out}")
    print(f"  首页: {'OK' if homepage_html else 'FAILED'}")
    print(f"  常见路径: {sum(1 for p in pages.values() if p.get('status') == 'saved')}"
          f"/{len(COMMON_PATHS)} 保存")
    print(f"  sitemap URL 总数: {summary.get('sitemap', {}).get('total_urls', 0)}")
    print(f"  CSS: {len([c for c in css_report if 'file' in c])} 个")
    if summary["errors"]:
        print(f"  错误 {len(summary['errors'])} 条(不中断,详见 summary)")


if __name__ == "__main__":
    main()
