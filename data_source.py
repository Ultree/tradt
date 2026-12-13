"""
A股行情数据源模块（纯标准库实现，三源自动兜底 + 本地缓存防限流）
- 实时行情：腾讯财经 qt.gtimg.cn（批量查询，5秒缓存）
- 历史日K线（前复权）：腾讯 newfqkline（主） + 东方财富 push2his（备1） + 新浪财经（备2）+ 10分钟缓存 & 磁盘兜底
- 股票搜索：东方财富 searchapi
"""

import concurrent.futures
import json
import os
import ssl
import subprocess
import time
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_DATA_ROOT = os.environ.get("TRADT_DATA_DIR") or os.path.join(BASE_DIR, "data")
KLINE_CACHE_DIR = os.path.join(_DATA_ROOT, "kline_cache")
FLOW_CACHE_DIR = os.path.join(_DATA_ROOT, "flow_cache")

_CACHE: Dict[str, Tuple[float, object]] = {}
_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
_SSL_CTX = ssl.create_default_context()
_SSL_UNVERIFIED = ssl._create_unverified_context()
_DIRECT_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    urllib.request.HTTPSHandler(context=_SSL_UNVERIFIED),
)
# macOS 11/12/13 系统自带 Python 3.9 底层为老旧 LibreSSL 2.8.3，与现代 HTTPS 站点握手会报 EOF；
# 检测到 LibreSSL 2.x 时自动优先走 macOS 原生 /usr/bin/curl（原生 TLS 1.3 栈）
_HAS_CURL = os.path.isfile("/usr/bin/curl")
_PREFER_CURL = _HAS_CURL and ("LibreSSL 2." in getattr(ssl, "OPENSSL_VERSION", ""))


def _cache_get(key: str, ttl: float):
    item = _CACHE.get(key)
    if item and (time.time() - item[0] < ttl):
        return item[1]
    return None


def _cache_set(key: str, val: object):
    _CACHE[key] = (time.time(), val)


_US_SUFFIX_MAP: Dict[str, str] = {}


def is_hk_symbol(code: str) -> bool:
    """判断是否为港股代码（5位数字，如 00700 / 01810 / 09988）"""
    s = str(code or "").strip().lower()
    if s.startswith("hk") and s[2:].isdigit() and len(s[2:]) <= 5:
        return True
    return s.isdigit() and len(s) == 5


def is_us_symbol(code: str) -> bool:
    """判断是否为美股代码（如 NVDA / AAPL / QQQ / BRK.B）"""
    s = str(code or "").strip()
    if not s:
        return False
    low = s.lower()
    if low.startswith(("sh", "sz", "bj", "hk")) and low[2:].isdigit():
        return False
    if s.isdigit():
        return False
    return any(ch.isalpha() for ch in s)


def normalize_code(raw: str) -> str:
    """规范化A股/港股/美股代码：
    - A股个股：6位数字（如 300394），沪市000开头指数保留 sh 前缀（如 sh000001）
    - 港股：5位数字（如 00700 腾讯控股）
    - 美股：大写字母代码（如 NVDA / AAPL / QQQ）
    """
    raw_str = str(raw or "").strip()
    if not raw_str:
        return ""
    low = raw_str.lower()
    if low.startswith("hk") and low[2:].isdigit():
        return low[2:].zfill(5)
    if raw_str.isdigit():
        if len(raw_str) == 5:
            return raw_str
        return raw_str.zfill(6)
    for p in ("sh", "sz", "bj"):
        if low.startswith(p) and low[len(p):].isdigit():
            digits = low[len(p):].zfill(6)
            if p == "sh" and digits.startswith("0"):
                return f"sh{digits}"
            return digits

    up = raw_str.upper()
    if up.startswith("US") and len(up) > 2 and up[2:].replace(".", "").replace("-", "").isalpha():
        up = up[2:]
    for suf in (".OQ", ".N", ".AM", ".O", ".A"):
        if up.endswith(suf):
            up = up[: -len(suf)]
            break
    cleaned = "".join(ch for ch in up if ch.isalnum() or ch in (".", "-"))
    return cleaned


def parse_symbol(raw: str) -> Tuple[str, str]:
    """返回 (交易所前缀 sh/sz/bj/hk/us, 代码)"""
    c = normalize_code(raw)
    if not c:
        return "sz", ""
    if is_hk_symbol(c):
        return "hk", c.zfill(5)
    if is_us_symbol(c):
        return "us", c
    text = str(raw or "").strip().lower()
    explicit_prefix = ""
    for p in ("sh", "sz", "bj"):
        if text.startswith(p) and text[len(p):].isdigit():
            explicit_prefix = p
            text = text[len(p):]
            break
    digits = "".join(ch for ch in text if ch.isdigit()).zfill(6)
    if explicit_prefix:
        return explicit_prefix, digits
    if digits.startswith(("6", "5", "9")):
        return "sh", digits
    if digits.startswith(("4", "8")):
        return "bj", digits
    return "sz", digits


def get_market_prefix(code: str) -> str:
    prefix, _ = parse_symbol(code)
    return prefix


def get_eastmoney_secid(code: str) -> str:
    prefix, digits = parse_symbol(code)
    market_num = "1" if prefix == "sh" else "0"
    return f"{market_num}.{digits}"


def _curl_get_bytes(url: str, timeout: float = 8.0, referer: str = "", bypass_proxy: bool = False) -> bytes:
    cmd = [
        "/usr/bin/curl",
        "-fsSL",
        "--max-time",
        str(max(3, int(round(timeout)))),
        "-A",
        _UA,
    ]
    if referer:
        cmd += ["-e", referer]
    if bypass_proxy:
        cmd += ["--noproxy", "*"]
    cmd.append(url)
    res = subprocess.run(cmd, capture_output=True, timeout=timeout + 3.0)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"curl exit {res.returncode}: {err[:140]}")
    return res.stdout


def _http_get_bytes(url: str, timeout: float = 8.0, referer: str = "", retries: int = 2) -> bytes:
    global _PREFER_CURL
    headers = {"User-Agent": _UA, "Connection": "close"}
    if referer:
        headers["Referer"] = referer
    last_err = None
    for attempt in range(retries):
        if _PREFER_CURL and _HAS_CURL:
            try:
                return _curl_get_bytes(url, timeout=timeout, referer=referer, bypass_proxy=False)
            except Exception as e:
                last_err = e
                try:
                    return _curl_get_bytes(url, timeout=timeout, referer=referer, bypass_proxy=True)
                except Exception as e2:
                    last_err = e2
        else:
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
                    return resp.read()
            except Exception as e:
                last_err = e
                if _HAS_CURL:
                    try:
                        data = _curl_get_bytes(url, timeout=timeout, referer=referer, bypass_proxy=False)
                        if "EOF occurred" in str(e) or "SSLError" in str(e) or "CERTIFICATE" in str(e):
                            _PREFER_CURL = True
                        return data
                    except Exception:
                        try:
                            return _curl_get_bytes(url, timeout=timeout, referer=referer, bypass_proxy=True)
                        except Exception as e3:
                            last_err = e3
                else:
                    try:
                        with _DIRECT_OPENER.open(req, timeout=timeout) as resp:
                            return resp.read()
                    except Exception as e2:
                        last_err = e2
        if attempt + 1 < retries:
            time.sleep(0.3)
    raise last_err


def fetch_realtime_quotes(codes: List[str]) -> Dict[str, dict]:
    """批量拉取腾讯实时行情（5秒缓存）"""
    clean_codes = [normalize_code(c) for c in codes if normalize_code(c)]
    if not clean_codes:
        return {}

    cache_key = "qt:" + ",".join(sorted(clean_codes))
    cached = _cache_get(cache_key, ttl=5.0)
    if cached is not None:
        return cached

    qt_symbols = []
    sym_to_key: Dict[str, str] = {}
    for c in clean_codes:
        prefix, digits = parse_symbol(c)
        full_sym = f"{prefix}{digits}"
        qt_symbols.append(full_sym)
        sym_to_key[full_sym.lower()] = c
    url = "https://qt.gtimg.cn/q=" + ",".join(qt_symbols)
    result: Dict[str, dict] = {}

    try:
        raw = _http_get_bytes(url, timeout=6.0).decode("gbk", errors="ignore")
        for line in raw.strip().splitlines():
            if "=" not in line or '"' not in line:
                continue
            lhs, rest = line.split("=", 1)
            full_sym = lhs.replace("v_", "").strip().lower()
            body = rest.split('"', 1)[1].rsplit('"', 1)[0]
            parts = body.split("~")
            if len(parts) < 46:
                continue
            code = sym_to_key.get(full_sym) or normalize_code(parts[2])
            if not code:
                continue
            is_us = is_us_symbol(code)
            is_hk = is_hk_symbol(code)
            if is_us and parts[2]:
                _US_SUFFIX_MAP[code] = f"us{parts[2].strip()}"

            def _f(idx: int, default: float = 0.0) -> float:
                try:
                    v = parts[idx]
                    return float(v) if v != "" else default
                except (IndexError, ValueError):
                    return default

            no_ob = is_us or is_hk
            bids = [] if no_ob else [
                {"label": f"买{i+1}", "price": _f(9 + i * 2), "vol": int(_f(10 + i * 2))}
                for i in range(5)
            ]
            asks = [] if no_ob else [
                {"label": f"卖{i+1}", "price": _f(19 + i * 2), "vol": int(_f(20 + i * 2))}
                for i in range(5)
            ]
            sum_bid = sum(x["vol"] for x in bids)
            sum_ask = sum(x["vol"] for x in asks)
            weibi = round((sum_bid - sum_ask) / (sum_bid + sum_ask) * 100.0, 2) if (sum_bid + sum_ask) > 0 else 0.0
            amt_raw = _f(37)
            amount_yi = round(amt_raw / 1e8, 2) if (is_us or is_hk) else round(amt_raw / 10000.0, 2)
            mkt_tag = "US" if is_us else ("HK" if is_hk else "CN")
            currency = "$" if is_us else ("HK$" if is_hk else "¥")

            result[code] = {
                "code": code,
                "name": parts[1].strip(),
                "market": mkt_tag,
                "currency": currency,
                "price": _f(3),
                "prev_close": _f(4),
                "open": _f(5),
                "high": _f(33),
                "low": _f(34),
                "change": _f(31),
                "change_pct": _f(32),
                "volume": _f(6),
                "outer_vol": 0 if no_ob else int(_f(7)),
                "inner_vol": 0 if no_ob else int(_f(8)),
                "bids": bids,
                "asks": list(reversed(asks)),
                "weibi": weibi,
                "amount_yi": amount_yi,
                "turnover": _f(38),
                "pe_ttm": _f(39),
                "mkt_cap": round(_f(45), 2),
                "float_cap": round(_f(44), 2),
                "time": parts[30] if len(parts) > 30 else "",
            }
        if result:
            _cache_set(cache_key, result)
    except Exception as e:
        print(f"[data_source] fetch_realtime_quotes error: {e}")

    return result


def _fetch_kline_tencent(code: str, limit: int = 320, period: str = "day") -> Tuple[str, List[dict]]:
    """腾讯财经前复权日K/周K（主源，稳定不易限流）"""
    prefix, digits = parse_symbol(code)
    sym = f"{prefix}{digits}"
    p_key = "week" if period == "week" else "day"
    url = f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={sym},{p_key},,,{limit},qfq"
    raw = _http_get_bytes(url, timeout=8.0).decode("utf-8", errors="ignore")
    data = (json.loads(raw).get("data") or {}).get(sym) or {}
    rows = data.get(f"qfq{p_key}") or data.get(p_key) or []
    name = ""
    qt_info = (data.get("qt") or {}).get(sym)
    if isinstance(qt_info, list) and len(qt_info) > 1:
        name = str(qt_info[1]).strip()

    bars: List[dict] = []
    prev_c: Optional[float] = None
    for r in rows:
        if len(r) < 6:
            continue
        o, c, h, l, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
        pct = round((c - prev_c) / prev_c * 100.0, 2) if prev_c else 0.0
        prev_c = c
        turnover = 0.0
        amount = 0.0
        try:
            if len(r) > 7 and r[7] != "":
                turnover = float(r[7])
            if len(r) > 8 and r[8] != "":
                amount = float(r[8]) * 10000.0
        except Exception:
            pass
        bars.append({
            "time": str(r[0]),
            "open": o,
            "close": c,
            "high": h,
            "low": l,
            "volume": v,
            "amount": amount,
            "change_pct": pct,
            "turnover": turnover,
        })
    return name, bars


def _fetch_kline_eastmoney(code: str, limit: int = 320) -> Tuple[str, List[dict]]:
    """东方财富前复权日K（备用源1）"""
    secid = get_eastmoney_secid(code)
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={secid}"
        "&fields1=f1,f2,f3,f4,f5,f6"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61"
        f"&klt=101&fqt=1&end=20500101&lmt={limit}"
    )
    raw = _http_get_bytes(url, timeout=6.0, referer="https://quote.eastmoney.com/").decode("utf-8", errors="ignore")
    data = json.loads(raw).get("data") or {}
    name = data.get("name") or ""
    klines_raw = data.get("klines") or []
    bars: List[dict] = []
    for row in klines_raw:
        p = row.split(",")
        if len(p) < 7:
            continue
        bars.append({
            "time": p[0],
            "open": float(p[1]),
            "close": float(p[2]),
            "high": float(p[3]),
            "low": float(p[4]),
            "volume": float(p[5]),
            "amount": float(p[6]),
            "change_pct": float(p[8]) if len(p) > 8 else 0.0,
            "turnover": float(p[10]) if len(p) > 10 else 0.0,
        })
    return name, bars


def _fetch_kline_sina(code: str, limit: int = 320) -> Tuple[str, List[dict]]:
    """新浪财经日K（备用源2）"""
    prefix, digits = parse_symbol(code)
    sym = f"{prefix}{digits}"
    url = (
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"CN_MarketData.getKLineData?symbol={sym}&scale=240&ma=no&datalen={limit}"
    )
    raw = _http_get_bytes(url, timeout=6.0, referer="https://finance.sina.com.cn/").decode("utf-8", errors="ignore")
    rows = json.loads(raw) or []
    bars: List[dict] = []
    prev_c: Optional[float] = None
    for r in rows:
        o, c, h, l = float(r["open"]), float(r["close"]), float(r["high"]), float(r["low"])
        v_hand = float(r.get("volume", 0)) / 100.0
        pct = round((c - prev_c) / prev_c * 100.0, 2) if prev_c else 0.0
        prev_c = c
        bars.append({
            "time": str(r["day"])[:10],
            "open": o,
            "close": c,
            "high": h,
            "low": l,
            "volume": v_hand,
            "amount": 0.0,
            "change_pct": pct,
            "turnover": 0.0,
        })
    return "", bars


def _save_disk_kline(code: str, name: str, bars: List[dict]) -> None:
    try:
        os.makedirs(KLINE_CACHE_DIR, exist_ok=True)
        path = os.path.join(KLINE_CACHE_DIR, f"{code}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "name": name, "bars": bars}, f, ensure_ascii=False)
    except Exception:
        pass


def _load_disk_kline(code: str, max_age: float = 86400.0) -> Tuple[str, List[dict]]:
    try:
        path = os.path.join(KLINE_CACHE_DIR, f"{code}.json")
        if not os.path.isfile(path):
            return "", []
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if time.time() - float(obj.get("ts", 0)) <= max_age:
            return obj.get("name", ""), obj.get("bars", [])
    except Exception:
        pass
    return "", []


def _resolve_us_kline_sym(code: str) -> str:
    if code in _US_SUFFIX_MAP:
        return _US_SUFFIX_MAP[code]
    fetch_realtime_quotes([code])
    return _US_SUFFIX_MAP.get(code, f"us{code}.OQ")


def _fetch_kline_us_tencent(code: str, limit: int = 320, period: str = "day") -> Tuple[str, List[dict]]:
    """腾讯财经美股前复权日K/周K"""
    p_key = "week" if period == "week" else "day"
    primary = _resolve_us_kline_sym(code)
    candidates = [primary] + [f"us{code}{s}" for s in (".OQ", ".N", ".AM") if f"us{code}{s}" != primary]
    for sym in candidates:
        url = f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/usfqkline/get?param={sym},{p_key},,,{limit},qfq"
        try:
            raw = _http_get_bytes(url, timeout=8.0).decode("utf-8", errors="ignore")
            data = (json.loads(raw).get("data") or {}).get(sym) or {}
            rows = data.get(f"qfq{p_key}") or data.get(p_key) or []
            if not rows:
                continue
            _US_SUFFIX_MAP[code] = sym
            name = ""
            qt_info = (data.get("qt") or {}).get(sym)
            if isinstance(qt_info, list) and len(qt_info) > 1:
                name = str(qt_info[1]).strip()
            bars: List[dict] = []
            prev_c: Optional[float] = None
            for r in rows:
                if len(r) < 6:
                    continue
                o, c, h, l, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
                pct = round((c - prev_c) / prev_c * 100.0, 2) if prev_c else 0.0
                prev_c = c
                bars.append({
                    "time": str(r[0])[:10],
                    "open": o,
                    "close": c,
                    "high": h,
                    "low": l,
                    "volume": v,
                    "amount": 0.0,
                    "change_pct": pct,
                    "turnover": 0.0,
                })
            return name, bars
        except Exception as e:
            print(f"[data_source] us kline {sym} failed: {e}")
    return "", []


def fetch_daily_kline(code: str, limit: int = 320, force_refresh: bool = False, period: str = "day") -> Tuple[str, List[dict]]:
    """拉取A股/美股日K或周K线（前复权）"""
    c = normalize_code(code)
    p_key = "week" if period == "week" else "day"
    cache_key = f"kline:{c}:{p_key}:{limit}"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=600.0)
        if cached is not None:
            return cached[0], [dict(b) for b in cached[1]]

    name, bars = "", []
    if is_us_symbol(c):
        name, bars = _fetch_kline_us_tencent(c, limit=min(limit, 320), period=p_key)
    elif is_hk_symbol(c) or p_key == "week":
        try:
            name, bars = _fetch_kline_tencent(c, limit=min(limit, 320 if p_key == "day" else 220), period=p_key)
        except Exception as e:
            print(f"[data_source] tencent {p_key} kline failed for {c}: {e}")
    else:
        for label, fn in (
            ("tencent", _fetch_kline_tencent),
            ("eastmoney", _fetch_kline_eastmoney),
            ("sina", _fetch_kline_sina),
        ):
            try:
                name, bars = fn(c, limit=limit)
                if bars:
                    break
            except Exception as e:
                print(f"[data_source] {label} kline failed for {c}: {e}")

    if bars:
        _cache_set(cache_key, (name, bars))
        if p_key == "day":
            _save_disk_kline(c, name, bars)
        return name, [dict(b) for b in bars]

    if p_key == "day":
        d_name, d_bars = _load_disk_kline(c)
        if d_bars:
            return d_name, [dict(b) for b in d_bars]
    return "", []


def fetch_intraday_minute(code: str) -> dict:
    """拉取今日分时图数据（价格线 + 分时均价线VWAP + 分钟成交量）"""
    c = normalize_code(code)
    cache_key = f"intraday:{c}"
    cached = _cache_get(cache_key, ttl=10.0)
    if cached is not None:
        return cached

    if is_us_symbol(c):
        sym = _resolve_us_kline_sym(c)
    else:
        prefix, digits = parse_symbol(c)
        sym = f"{prefix}{digits}"
    url = f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/minute/query?code={sym}"
    points: List[dict] = []
    prev_close = 0.0
    trade_date = ""

    try:
        raw = _http_get_bytes(url, timeout=6.0).decode("utf-8", errors="ignore")
        sym_data = (json.loads(raw).get("data") or {}).get(sym) or {}
        qt = (sym_data.get("qt") or {}).get(sym) or []
        if isinstance(qt, list) and len(qt) > 4:
            try:
                prev_close = float(qt[4])
            except Exception:
                prev_close = 0.0

        min_obj = sym_data.get("data") or {}
        trade_date = str(min_obj.get("date", ""))
        rows = min_obj.get("data") or []
        prev_cum_vol = 0.0
        for row in rows:
            parts = str(row).split()
            if len(parts) < 4:
                continue
            hhmm = parts[0]
            hhmm_fmt = f"{hhmm[:2]}:{hhmm[2:4]}" if len(hhmm) >= 4 else hhmm
            price = float(parts[1])
            cum_vol = float(parts[2])   # 手
            cum_amt = float(parts[3])   # 元
            vol_delta = max(0.0, cum_vol - prev_cum_vol)
            prev_cum_vol = cum_vol
            # 指数成交量单位不同，均价若明显偏离则回退为价格
            avg_price = round(cum_amt / (cum_vol * 100.0), 3) if cum_vol > 0 else price
            if avg_price <= 0 or abs(avg_price - price) / max(price, 0.001) > 0.25:
                avg_price = price
            points.append({
                "time": hhmm_fmt,
                "price": price,
                "avg": avg_price,
                "volume": round(vol_delta, 1),
            })
    except Exception as e:
        print(f"[data_source] fetch_intraday_minute error for {c}: {e}")

    res = {
        "code": c,
        "date": trade_date,
        "prev_close": prev_close,
        "points": points,
    }
    if points:
        _cache_set(cache_key, res)
    return res


def fetch_stock_news(code: str, limit: int = 8) -> List[dict]:
    """拉取个股最新新闻与资讯（5分钟缓存）"""
    c = normalize_code(code)
    if is_us_symbol(c) or is_hk_symbol(c):
        return []
    cache_key = f"news:{c}:{limit}"
    cached = _cache_get(cache_key, ttl=300.0)
    if cached is not None:
        return cached

    secid = get_eastmoney_secid(c)
    url = (
        "https://np-listapi.eastmoney.com/comm/wap/getListInfo"
        f"?cb=&client=wap&type=1&mTypeAndCode={secid}&pageSize={limit}&pageIndex=1"
    )
    items: List[dict] = []
    try:
        raw = _http_get_bytes(url, timeout=6.0, referer="https://wap.eastmoney.com/").decode("utf-8", errors="ignore")
        rows = (json.loads(raw).get("data") or {}).get("list") or []
        for r in rows:
            title = str(r.get("Art_Title", "")).strip()
            if not title:
                continue
            items.append({
                "title": title,
                "time": str(r.get("Art_ShowTime", "")).strip(),
                "source": str(r.get("Art_MediaName", "")).strip() or "财经资讯",
                "url": str(r.get("Art_Url", "")).strip(),
            })
        if items:
            _cache_set(cache_key, items)
    except Exception as e:
        print(f"[data_source] fetch_stock_news error for {c}: {e}")
    return items


def fetch_stock_announcements(code: str, limit: int = 10) -> List[dict]:
    """拉取上市公司官方公告（交易所披露，5分钟缓存）"""
    c = normalize_code(code)
    if is_us_symbol(c) or is_hk_symbol(c):
        return []
    _, digits = parse_symbol(c)
    if not digits:
        return []
    cache_key = f"ann:{digits}:{limit}"
    cached = _cache_get(cache_key, ttl=300.0)
    if cached is not None:
        return cached

    url = (
        "https://np-anotice-stock.eastmoney.com/api/security/ann"
        f"?sr=-1&page_size={limit}&page_index=1&ann_type=A&client_source=web&stock_list={digits}"
    )
    items: List[dict] = []
    try:
        raw = _http_get_bytes(url, timeout=6.0, referer="https://data.eastmoney.com/").decode("utf-8", errors="ignore")
        rows = (json.loads(raw).get("data") or {}).get("list") or []
        for r in rows:
            title = str(r.get("title", "")).strip()
            art_code = str(r.get("art_code", "")).strip()
            if not title:
                continue
            cols = r.get("columns") or []
            col_name = str(cols[0].get("column_name", "")) if cols and isinstance(cols[0], dict) else "官方公告"
            items.append({
                "title": title,
                "time": str(r.get("notice_date", ""))[:10],
                "source": col_name or "官方公告",
                "url": f"https://data.eastmoney.com/notices/detail/{digits}/{art_code}.html" if art_code else "",
            })
        if items:
            _cache_set(cache_key, items)
    except Exception as e:
        print(f"[data_source] fetch_stock_announcements error for {digits}: {e}")
    return items


def search_stocks(query: str) -> List[dict]:
    """按代码/名称/拼音搜索A股及ETF"""
    q = (query or "").strip()
    if not q:
        return []
    cache_key = f"search:{q}"
    cached = _cache_get(cache_key, ttl=120.0)
    if cached is not None:
        return cached

    encoded = urllib.parse.quote(q)
    url = (
        "https://searchapi.eastmoney.com/api/suggest/get"
        f"?input={encoded}&type=14&token=D43BF722C8E33BDC906FB84D85E326E8&count=12"
    )
    items: List[dict] = []
    try:
        raw = _http_get_bytes(url, timeout=6.0, referer="https://quote.eastmoney.com/").decode("utf-8", errors="ignore")
        rows = (json.loads(raw).get("QuotationCodeTable") or {}).get("Data") or []
        for r in rows:
            mkt = str(r.get("MktNum", ""))
            code = str(r.get("Code", "")).strip()
            sec_type = str(r.get("SecurityTypeName", ""))
            if mkt in ("0", "1") and len(code) == 6 and code.isdigit():
                full_code = f"sh{code}" if (mkt == "1" and code.startswith("0")) else code
                items.append({
                    "code": full_code,
                    "name": r.get("Name", ""),
                    "type": sec_type,
                })
            elif mkt == "116" and len(code) == 5 and code.isdigit():
                items.append({
                    "code": code,
                    "name": r.get("Name", ""),
                    "type": "港股",
                })
            elif mkt in ("105", "106", "107") and code:
                items.append({
                    "code": code.upper(),
                    "name": r.get("Name", ""),
                    "type": "美股",
                })
        _cache_set(cache_key, items)
    except Exception as e:
        print(f"[data_source] search_stocks error: {e}")

    return items


def _fetch_stock_flow_sina(code: str, limit: int = 30) -> List[dict]:
    """新浪财经个股历史资金流向（主源：含超大单/大单/中单/小单，稳定不限流）"""
    prefix, digits = parse_symbol(code)
    sym = f"{prefix}{digits}"
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"MoneyFlow.ssl_qsfx_lscjfb?page=1&num={limit}&sort=opendate&asc=0&daima={sym}"
    )
    raw = _http_get_bytes(url, timeout=8.0, referer="https://vip.stock.finance.sina.com.cn/").decode("utf-8", errors="ignore")
    rows = json.loads(raw) or []
    rows.reverse()  # 按日期升序
    items: List[dict] = []
    cum_main = 0.0
    for r in rows:
        def _f(k: str) -> float:
            try:
                return float(r.get(k) or 0)
            except (TypeError, ValueError):
                return 0.0

        super_wan = round(_f("r0_net") / 10000.0, 2)
        large_wan = round(_f("r1_net") / 10000.0, 2)
        mid_wan = round(_f("r2_net") / 10000.0, 2)
        small_wan = round(_f("r3_net") / 10000.0, 2)
        main_wan = round(super_wan + large_wan, 2)
        total_amt = _f("r0") + _f("r1") + _f("r2") + _f("r3")
        denom = total_amt / 10000.0 if total_amt > 0 else 0.0

        def _pct(wan_val: float) -> float:
            return round(wan_val / denom * 100.0, 2) if denom > 0 else 0.0

        cum_main = round(cum_main + main_wan, 2)
        items.append({
            "time": str(r.get("opendate", ""))[:10],
            "main": main_wan,
            "small": small_wan,
            "mid": mid_wan,
            "large": large_wan,
            "super": super_wan,
            "main_pct": _pct(main_wan),
            "small_pct": _pct(small_wan),
            "mid_pct": _pct(mid_wan),
            "large_pct": _pct(large_wan),
            "super_pct": _pct(super_wan),
            "close": round(_f("trade"), 2),
            "change_pct": round(_f("changeratio") * 100.0, 2),
            "cum_main": cum_main,
        })
    return items


def _fetch_stock_flow_eastmoney(code: str, limit: int = 30) -> Tuple[str, List[dict]]:
    secid = get_eastmoney_secid(code)
    url = (
        "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
        f"?lmt={limit}&klt=101&secid={secid}"
        "&fields1=f1,f2,f3,f7"
        "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"
    )
    raw = _http_get_bytes(url, timeout=6.0, referer="https://data.eastmoney.com/", retries=1).decode("utf-8", errors="ignore")
    data = json.loads(raw).get("data") or {}
    name = data.get("name") or ""
    items: List[dict] = []
    cum_main = 0.0
    for row in data.get("klines") or []:
        p = row.split(",")
        if len(p) < 13:
            continue
        main_wan = round(float(p[1]) / 10000.0, 2)
        small_wan = round(float(p[2]) / 10000.0, 2)
        mid_wan = round(float(p[3]) / 10000.0, 2)
        large_wan = round(float(p[4]) / 10000.0, 2)
        super_wan = round(float(p[5]) / 10000.0, 2)
        cum_main = round(cum_main + main_wan, 2)
        items.append({
            "time": p[0],
            "main": main_wan,
            "small": small_wan,
            "mid": mid_wan,
            "large": large_wan,
            "super": super_wan,
            "main_pct": float(p[6]),
            "small_pct": float(p[7]),
            "mid_pct": float(p[8]),
            "large_pct": float(p[9]),
            "super_pct": float(p[10]),
            "close": float(p[11]),
            "change_pct": float(p[12]),
            "cum_main": cum_main,
        })
    return name, items


def _build_estimated_fund_flow(code: str, limit: int = 30) -> dict:
    """港股/美股近N日量价估算资金流（Chaikin Money Flow / 主动净额模型）"""
    c = normalize_code(code)
    currency = "USD" if is_us_symbol(c) else "HKD"
    name, bars = fetch_daily_kline(c, limit=max(limit + 5, 40), period="day")
    if not bars:
        return {"code": c, "name": name, "estimated": True, "currency": currency, "items": [], "latest": None, "sum5_wan": 0.0, "sum20_wan": 0.0}

    recent = bars[-limit:]
    items: List[dict] = []
    cum_main = 0.0
    for b in recent:
        o = float(b.get("open") or 0.0)
        h = float(b.get("high") or 0.0)
        l = float(b.get("low") or 0.0)
        cl = float(b.get("close") or 0.0)
        vol = float(b.get("volume") or 0.0)
        if cl <= 0 or vol <= 0:
            continue
        typical = (h + l + cl) / 3.0 if (h > 0 and l > 0) else cl
        turnover_wan = round((vol * typical) / 10000.0, 2)
        if h > l:
            mfm = ((cl - l) - (h - cl)) / (h - l)
        else:
            mfm = 0.5 if cl >= o else -0.5
        mfm = max(-1.0, min(1.0, mfm))
        main_wan = round(turnover_wan * mfm, 2)
        buy_wan = round(turnover_wan * (1.0 + mfm) / 2.0, 2)
        sell_wan = round(-turnover_wan * (1.0 - mfm) / 2.0, 2)
        cum_main = round(cum_main + main_wan, 2)
        items.append({
            "time": b["time"],
            "main": main_wan,
            "super": buy_wan,
            "large": sell_wan,
            "mid": turnover_wan,
            "small": 0.0,
            "main_pct": round(mfm * 100.0, 2),
            "super_pct": round((1.0 + mfm) * 50.0, 2),
            "large_pct": round((1.0 - mfm) * 50.0, 2),
            "mid_pct": 100.0,
            "small_pct": 0.0,
            "close": round(cl, 2),
            "change_pct": round(float(b.get("change_pct") or 0.0), 2),
            "cum_main": cum_main,
            "turnover_wan": turnover_wan,
        })

    if not items:
        return {"code": c, "name": name, "estimated": True, "currency": currency, "items": [], "latest": None, "sum5_wan": 0.0, "sum20_wan": 0.0}

    sum5 = round(sum(x["main"] for x in items[-5:]), 2)
    sum20 = round(sum(x["main"] for x in items[-20:]), 2)
    return {
        "code": c,
        "name": name,
        "estimated": True,
        "currency": currency,
        "items": items,
        "latest": items[-1],
        "sum5_wan": sum5,
        "sum20_wan": sum20,
    }


def fetch_stock_fund_flow(code: str, limit: int = 30, force_refresh: bool = False) -> dict:
    """拉取个股近N日主力/超大单/大单/中单/小单资金流向（A股分单；港美股自动量价估算CMF）"""
    c = normalize_code(code)
    if is_us_symbol(c) or is_hk_symbol(c):
        return _build_estimated_fund_flow(c, limit=limit)
    cache_key = f"fflow:{c}:{limit}"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=180.0)
        if cached is not None:
            return cached

    items: List[dict] = []
    name = ""
    try:
        items = _fetch_stock_flow_sina(c, limit=limit)
    except Exception as e:
        print(f"[data_source] sina fund flow failed for {c}: {e}")

    if not items:
        try:
            name, items = _fetch_stock_flow_eastmoney(c, limit=limit)
        except Exception as e:
            print(f"[data_source] eastmoney fund flow failed for {c}: {e}")

    if items:
        sum5 = round(sum(x["main"] for x in items[-5:]), 2)
        sum20 = round(sum(x["main"] for x in items[-20:]), 2)
        res = {
            "code": c,
            "name": name,
            "items": items,
            "latest": items[-1],
            "sum5_wan": sum5,
            "sum20_wan": sum20,
        }
        _cache_set(cache_key, res)
        try:
            os.makedirs(FLOW_CACHE_DIR, exist_ok=True)
            with open(os.path.join(FLOW_CACHE_DIR, f"{c}.json"), "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False)
        except Exception:
            pass
        return res

    try:
        path = os.path.join(FLOW_CACHE_DIR, f"{c}.json")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {"code": c, "name": name, "items": [], "latest": None, "sum5_wan": 0.0, "sum20_wan": 0.0}


def _fetch_all_sectors_today() -> List[dict]:
    """拉取新浪全部行业板块今日实时资金流"""
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        "MoneyFlow.ssl_bkzj_bk?page=1&num=60&sort=netamount&asc=0&fenlei=0"
    )
    raw = _http_get_bytes(url, timeout=8.0, referer="https://vip.stock.finance.sina.com.cn/").decode("utf-8", errors="ignore")
    rows = json.loads(raw) or []
    out = []
    for r in rows:
        def _f(k: str) -> float:
            try:
                return float(r.get(k) or 0)
            except (TypeError, ValueError):
                return 0.0
        out.append({
            "code": str(r.get("category", "")),
            "name": str(r.get("name", "")),
            "change_pct": round(_f("avg_changeratio") * 100.0, 2),
            "main_yi": round(_f("netamount") / 1e8, 2),
            "main_pct": round(_f("ratioamount") * 100.0, 2),
            "leader": str(r.get("ts_name", "")),
        })
    return out


def _fetch_one_sector_hist(cat_code: str, limit: int = 10) -> List[dict]:
    url = (
        "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        f"MoneyFlow.ssl_bkzj_zjlrqs?page=1&num={limit}&sort=opendate&asc=0&bankuai=0/{cat_code}"
    )
    raw = _http_get_bytes(url, timeout=6.0, referer="https://vip.stock.finance.sina.com.cn/", retries=2).decode("utf-8", errors="ignore")
    rows = json.loads(raw) or []
    res = []
    for r in rows:
        def _f(k: str) -> float:
            try:
                return float(r.get(k) or 0)
            except (TypeError, ValueError):
                return 0.0
        res.append({
            "date": str(r.get("opendate", ""))[:10],
            "net_yi": _f("netamount") / 1e8,
            "chg_pct": _f("avg_changeratio") * 100.0,
        })
    return res


def _get_sectors_hist_map(codes: List[str], force_refresh: bool = False) -> Dict[str, List[dict]]:
    cache_key = "sectors_hist_10d"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=900.0)
        if cached is not None:
            return cached

    hist_map: Dict[str, List[dict]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        fut_to_code = {ex.submit(_fetch_one_sector_hist, c, 10): c for c in codes if c}
        for fut in concurrent.futures.as_completed(fut_to_code):
            c = fut_to_code[fut]
            try:
                hist_map[c] = fut.result()
            except Exception:
                hist_map[c] = []

    if any(hist_map.values()):
        _cache_set(cache_key, hist_map)
        try:
            os.makedirs(FLOW_CACHE_DIR, exist_ok=True)
            with open(os.path.join(FLOW_CACHE_DIR, "sectors_hist.json"), "w", encoding="utf-8") as f:
                json.dump({"ts": time.time(), "data": hist_map}, f, ensure_ascii=False)
        except Exception:
            pass
        return hist_map

    try:
        path = os.path.join(FLOW_CACHE_DIR, "sectors_hist.json")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f).get("data", {})
    except Exception:
        pass
    return {}


def fetch_sector_fund_flow(days: int = 1, force_refresh: bool = False) -> dict:
    """拉取行业板块 今日 / 3日 / 5日 / 10日 主力资金净流入与净流出排行"""
    d = days if days in (1, 3, 5, 10) else 1
    cache_key = f"sector_flow_rank:{d}"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=120.0)
        if cached is not None:
            return cached

    today_list: List[dict] = []
    try:
        today_list = _fetch_all_sectors_today()
    except Exception as e:
        print(f"[data_source] sina sector_flow today failed: {e}")

    if not today_list:
        return {"days": d, "updated_at": time.strftime("%H:%M:%S"), "inflow": [], "outflow": []}

    today_str = time.strftime("%Y-%m-%d")

    if d == 1:
        rows = [
            {**x, "inflow_days": "1/1天" if x["main_yi"] > 0 else "0/1天"}
            for x in today_list
        ]
    else:
        hist_map = _get_sectors_hist_map([x["code"] for x in today_list], force_refresh=force_refresh)
        rows = []
        for x in today_list:
            hist = hist_map.get(x["code"], [])
            # 如果历史记录里还没有今天，把今日实时拼在最前面
            combined = []
            if not hist or hist[0]["date"] != today_str:
                combined.append({"date": today_str, "net_yi": x["main_yi"], "chg_pct": x["change_pct"]})
            for h in hist:
                if len(combined) >= d:
                    break
                if combined and h["date"] == combined[0]["date"]:
                    continue
                combined.append(h)

            window = combined[:d]
            total_yi = round(sum(w["net_yi"] for w in window), 2)
            # 近似区间累计涨跌幅
            cum_factor = 1.0
            for w in window:
                cum_factor *= (1.0 + w["chg_pct"] / 100.0)
            cum_chg = round((cum_factor - 1.0) * 100.0, 2)
            pos_days = sum(1 for w in window if w["net_yi"] > 0)
            rows.append({
                "code": x["code"],
                "name": x["name"],
                "change_pct": cum_chg,
                "main_yi": total_yi,
                "main_pct": x["main_pct"],
                "leader": x["leader"],
                "inflow_days": f"{pos_days}/{len(window)}天",
            })

    inflow = sorted([x for x in rows if x["main_yi"] > 0], key=lambda x: x["main_yi"], reverse=True)[:15]
    outflow = sorted([x for x in rows if x["main_yi"] < 0], key=lambda x: x["main_yi"])[:12]

    res = {
        "days": d,
        "updated_at": time.strftime("%H:%M:%S"),
        "inflow": inflow,
        "outflow": outflow,
    }
    _cache_set(cache_key, res)
    return res


NATIONAL_TEAM_ETFS = [
    {"code": "510300", "name": "沪深300ETF华泰柏瑞", "index": "沪深300"},
    {"code": "510310", "name": "沪深300ETF易方达", "index": "沪深300"},
    {"code": "510330", "name": "沪深300ETF华夏", "index": "沪深300"},
    {"code": "159919", "name": "沪深300ETF嘉实", "index": "沪深300"},
    {"code": "510360", "name": "沪深300ETF广发", "index": "沪深300"},
    {"code": "510050", "name": "上证50ETF华夏", "index": "上证50"},
    {"code": "510180", "name": "上证180ETF华安", "index": "上证180"},
    {"code": "510500", "name": "中证500ETF南方", "index": "中证500"},
    {"code": "512100", "name": "中证1000ETF南方", "index": "中证1000"},
    {"code": "159845", "name": "中证1000ETF华夏", "index": "中证1000"},
    {"code": "560010", "name": "中证1000ETF广发", "index": "中证1000"},
    {"code": "159629", "name": "中证1000ETF富国", "index": "中证1000"},
    {"code": "159915", "name": "创业板ETF易方达", "index": "创业板指"},
    {"code": "159901", "name": "深证100ETF易方达", "index": "深证100"},
    {"code": "588000", "name": "科创50ETF华夏", "index": "科创50"},
    {"code": "588080", "name": "科创板50ETF易方达", "index": "科创50"},
]


def fetch_national_team_overview(force_refresh: bool = False) -> dict:
    """拉取16只国家队重仓宽基ETF的实时报价、近20日主力资金流及多只同步共振统计"""
    cache_key = "national_team_overview"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=300.0)
        if cached is not None:
            return cached

    codes = [e["code"] for e in NATIONAL_TEAM_ETFS]
    quotes = fetch_realtime_quotes(codes)

    flow_map: Dict[str, List[dict]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        fut_to_code = {ex.submit(_fetch_stock_flow_sina, c, 20): c for c in codes}
        for fut in concurrent.futures.as_completed(fut_to_code):
            c = fut_to_code[fut]
            try:
                flow_map[c] = fut.result()
            except Exception:
                flow_map[c] = []

    # 按日期聚合 16 只宽基的合计净流入(亿元)及同步净流入只数
    date_agg: Dict[str, dict] = {}
    etf_rows: List[dict] = []
    total_amount_yi = 0.0

    for meta in NATIONAL_TEAM_ETFS:
        c = meta["code"]
        q = quotes.get(c, {})
        items = flow_map.get(c, [])
        amt_yi = float(q.get("amount_yi", 0.0) or 0.0)
        total_amount_yi += amt_yi

        latest_main_yi = round(items[-1]["main"] / 10000.0, 2) if items else 0.0
        sum5_yi = round(sum(x["main"] for x in items[-5:]) / 10000.0, 2) if items else 0.0
        sum20_yi = round(sum(x["main"] for x in items[-20:]) / 10000.0, 2) if items else 0.0
        latest_date = items[-1]["time"] if items else ""

        for x in items:
            d = x["time"]
            if d not in date_agg:
                date_agg[d] = {"time": d, "net_yi": 0.0, "inflow_count": 0, "total_count": 0}
            val_yi = x["main"] / 10000.0
            date_agg[d]["net_yi"] += val_yi
            date_agg[d]["total_count"] += 1
            if val_yi > 0:
                date_agg[d]["inflow_count"] += 1

        etf_rows.append({
            "code": c,
            "name": q.get("name") or meta["name"],
            "index": meta["index"],
            "price": q.get("price", 0.0),
            "change_pct": q.get("change_pct", 0.0),
            "amount_yi": round(amt_yi, 2),
            "latest_date": latest_date,
            "latest_net_yi": latest_main_yi,
            "sum5_yi": sum5_yi,
            "sum20_yi": sum20_yi,
        })

    daily_series = []
    cum_yi = 0.0
    for d in sorted(date_agg.keys()):
        row = date_agg[d]
        net = round(row["net_yi"], 2)
        cum_yi = round(cum_yi + net, 2)
        daily_series.append({
            "time": d,
            "net_yi": net,
            "cum_yi": cum_yi,
            "inflow_count": row["inflow_count"],
            "total_count": row["total_count"],
        })

    etf_rows.sort(key=lambda x: x["latest_net_yi"], reverse=True)
    latest_day = daily_series[-1] if daily_series else {"time": "", "net_yi": 0.0, "inflow_count": 0, "total_count": 16}
    sum5_total = round(sum(x["net_yi"] for x in daily_series[-5:]), 2)
    sum20_total = round(sum(x["net_yi"] for x in daily_series[-20:]), 2)

    inflow_cnt = latest_day["inflow_count"]
    if inflow_cnt >= 11 and latest_day["net_yi"] > 10:
        resonance_text = "强共振买入（疑似托底/入场）"
        resonance_tag = "bull"
    elif inflow_cnt >= 9 and latest_day["net_yi"] > 0:
        resonance_text = "偏多共振（多数宽基净流入）"
        resonance_tag = "bull"
    elif inflow_cnt <= 5 and latest_day["net_yi"] < -10:
        resonance_text = "共振净流出（注意控仓防回调）"
        resonance_tag = "bear"
    else:
        resonance_text = "分化震荡（无明显统一方向）"
        resonance_tag = "neutral"

    res = {
        "updated_at": time.strftime("%H:%M:%S"),
        "latest_date": latest_day["time"],
        "latest_net_yi": latest_day["net_yi"],
        "sum5_yi": sum5_total,
        "sum20_yi": sum20_total,
        "inflow_count": inflow_cnt,
        "total_count": len(NATIONAL_TEAM_ETFS),
        "total_amount_yi": round(total_amount_yi, 2),
        "resonance_text": resonance_text,
        "resonance_tag": resonance_tag,
        "daily": daily_series,
        "etfs": etf_rows,
    }
    if daily_series:
        _cache_set(cache_key, res)
    return res


def fetch_global_indices(force_refresh: bool = False) -> dict:
    """拉取全球核心股市指数实时行情（中国/港股、美洲、亚太、欧洲，30秒缓存）"""
    cache_key = "global_indices"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=30.0)
        if cached is not None:
            return cached

    # 1. A股核心指数走腾讯（支持点击跳转K线）
    cn_meta = [
        ("sh000001", "上证指数"),
        ("399001", "深证成指"),
        ("399006", "创业板指"),
        ("sh000688", "科创50"),
    ]
    cn_quotes = fetch_realtime_quotes([c for c, _ in cn_meta])
    china_list = []
    for sym, label in cn_meta:
        q = cn_quotes.get(sym, {})
        china_list.append({
            "symbol": sym,
            "clickable": True,
            "name": label,
            "region": "中国/港股",
            "price": round(float(q.get("price") or 0), 2),
            "change": round(float(q.get("change") or 0), 2),
            "change_pct": round(float(q.get("change_pct") or 0), 2),
        })

    # 2. 港股 + 美洲 + 亚太 + 欧洲走新浪财经公开接口
    sina_specs = [
        ("rt_hkHSI", "恒生指数", "china", "hk"),
        ("rt_hkHSTECH", "恒生科技", "china", "hk"),
        ("gb_ixic", "纳斯达克", "americas", "gb"),
        ("gb_dji", "道琼斯", "americas", "gb"),
        ("gb_inx", "标普500", "americas", "gb"),
        ("gb_sox", "费城半导体(SOX)", "americas", "gb"),
        ("b_NKY", "日经225", "apac", "b"),
        ("b_KOSPI", "韩国KOSPI", "apac", "b"),
        ("b_AS51", "澳洲标普200", "apac", "b"),
        ("b_SENSEX", "印度孟买30", "apac", "b"),
        ("b_FSSTI", "新加坡海峡时报", "apac", "b"),
        ("b_DAX", "德国DAX", "europe", "b"),
        ("b_UKX", "英国富时100", "europe", "b"),
        ("b_CAC", "法国CAC40", "europe", "b"),
        ("b_SX5E", "欧洲斯托克50", "europe", "b"),
        ("b_AEX", "荷兰AEX", "europe", "b"),
    ]

    groups = {
        "china": china_list,
        "americas": [],
        "apac": [],
        "europe": [],
    }

    try:
        syms = ",".join(s[0] for s in sina_specs)
        url = f"https://hq.sinajs.cn/list={syms}"
        raw = _http_get_bytes(url, timeout=6.0, referer="https://finance.sina.com.cn/").decode("gbk", errors="ignore")
        line_map = {}
        for line in raw.strip().splitlines():
            if "=" not in line or '"' not in line:
                continue
            lhs = line.split("=", 1)[0].replace("var hq_str_", "").strip()
            body = line.split('"', 1)[1].rsplit('"', 1)[0]
            if body:
                line_map[lhs] = body.split(",")

        def _f(arr, idx) -> float:
            try:
                return float(arr[idx])
            except Exception:
                return 0.0

        for code, label, grp, kind in sina_specs:
            p = line_map.get(code)
            if not p:
                continue
            if kind == "hk":
                price, chg, pct = _f(p, 6), _f(p, 7), _f(p, 8)
            elif kind == "gb":
                price, chg, pct = _f(p, 1), _f(p, 4), _f(p, 2)
            else:
                price, chg, pct = _f(p, 1), _f(p, 2), _f(p, 3)
            if price <= 0:
                continue
            groups[grp].append({
                "symbol": code,
                "clickable": False,
                "name": label,
                "price": round(price, 2),
                "change": round(chg, 2),
                "change_pct": round(pct, 2),
            })
    except Exception as e:
        print(f"[data_source] fetch_global_indices error: {e}")

    all_items = groups["china"] + groups["americas"] + groups["apac"] + groups["europe"]
    up_cnt = sum(1 for x in all_items if x["change_pct"] > 0)
    down_cnt = sum(1 for x in all_items if x["change_pct"] < 0)

    res = {
        "updated_at": time.strftime("%H:%M:%S"),
        "up_count": up_cnt,
        "down_count": down_cnt,
        "total_count": len(all_items),
        "groups": groups,
        "all": all_items,
    }
    if all_items:
        _cache_set(cache_key, res)
    return res
