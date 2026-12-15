"""轻量级 User-Agent 解析器（规则法）。

为了不引入第三方 UA 库，这里用一组有序正则规则把 UA 字符串解析为
浏览器、操作系统、设备类型与是否爬虫四类信息。规则按"先特殊后一般"
排序：爬虫规则最先匹配，其次是微信/QQ 等内嵌浏览器，最后才是通用浏览器。
"""
from __future__ import annotations

import re
from typing import Dict

# (正则, 浏览器名, 版本提取组)
_BROWSER_RULES = [
    (r"(MicroMessenger)/([\d.]+)", "WeChat"),
    (r"(QQBrowser)/([\d.]+)", "QQBrowser"),
    (r"Edg(?:e|A|iOS)?/([\d.]+)", "Edge"),
    (r"OPR/([\d.]+)", "Opera"),
    (r"Firefox/([\d.]+)", "Firefox"),
    (r"Chrome/([\d.]+)", "Chrome"),
    (r"Version/([\d.]+).*Safari", "Safari"),
    (r"MSIE ([\d.]+)", "IE"),
]

_OS_RULES = [
    (r"Windows NT 10\.0", "Windows 10/11"),
    (r"Windows NT 6\.3", "Windows 8.1"),
    (r"Windows NT 6\.1", "Windows 7"),
    (r"Windows", "Windows"),
    (r"iPhone OS ([\d_]+)", "iOS"),
    (r"iPad; CPU OS ([\d_]+)", "iPadOS"),
    (r"Android ([\d.]+)", "Android"),
    (r"Mac OS X", "macOS"),
    (r"Ubuntu", "Ubuntu"),
    (r"Linux", "Linux"),
]

_BOT_PATTERNS = [
    "bot", "spider", "crawler", "slurp", "bingpreview", "facebookexternalhit",
    "python-requests", "curl", "wget", "scrapy", "headlesschrome", "semrush",
    "ahrefs", "bytespider", "yandex",
]


def _search(rules, ua: str):
    for rule in rules:
        pattern = rule[0]
        m = re.search(pattern, ua, flags=re.I)
        if m:
            version = ""
            if len(rule) > 1 and m.groups():
                version = m.group(1).replace("_", ".")
            return rule[-1] if len(rule) == 2 else rule[1], version
    return None, ""


def parse_ua(ua: str) -> Dict[str, str]:
    """解析单个 UA 字符串，返回 browser/os/device/is_bot 字典。"""
    ua = (ua or "").strip()
    lowered = ua.lower()
    is_bot = any(token in lowered for token in _BOT_PATTERNS)

    if is_bot:
        if "baiduspider" in lowered:
            name = "Baiduspider"
        elif "googlebot" in lowered:
            name = "Googlebot"
        elif "bingbot" in lowered:
            name = "bingbot"
        elif "ahrefs" in lowered:
            name = "AhrefsBot"
        elif "semrush" in lowered:
            name = "SemrushBot"
        elif "bytespider" in lowered:
            name = "Bytespider"
        else:
            name = "OtherBot"
        return {"browser": name, "os": "Other", "device": "Bot", "is_bot": "1"}

    browser, version = _search(_BROWSER_RULES, ua)
    os_name, os_version = _search(_OS_RULES, ua)

    if not browser:
        browser = "Other"
    if not os_name:
        os_name = "Other"

    if "iPad" in ua:
        device = "平板"
    elif "Mobile" in ua or "Android" in ua or "iPhone" in ua:
        device = "移动端"
    elif "Windows" in ua or "Macintosh" in ua or "X11" in ua:
        device = "桌面端"
    else:
        device = "其他"

    browser_label = f"{browser} {version.split('.')[0]}" if version else browser
    os_label = os_name
    if os_version and os_name == "Android":
        os_label = f"Android {os_version.split('.')[0]}"
    if os_version and os_name in ("iOS", "iPadOS"):
        os_label = f"{os_name} {os_version.split('.')[0]}"

    return {
        "browser": browser_label,
        "os": os_label,
        "device": device,
        "is_bot": "0",
    }


if __name__ == "__main__":  # pragma: no cover
    samples = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (compatible; Baiduspider/2.0; +http://www.baidu.com/search/spider.html)",
    ]
    for s in samples:
        print(parse_ua(s))
