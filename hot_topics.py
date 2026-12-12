"""
今日热点引擎：
1. 实时拉取免费 7×24 财经快讯（新浪财经直播主源）
2. 结合金融题材词库 + 资金雷达生成「市场热词词云」
3. 点击热词深度拆解：4 条爆火原因总结（优先 AI 提炼，无 Key 自动本地提取）+ 关联个股实时行情表 + 基本面驱动事件
4. 「与我相关」：结合用户持仓 & 自选股，按时间倒序输出直接相关与产业链催化事件，标注影响程度（偏高/一般）与方向（利好/利空/中性）
"""

import concurrent.futures
import json
import re
import ssl
import time
import urllib.request
from typing import Dict, List, Optional, Tuple

import ai_analyst
import data_source

_SSL_CTX = ssl.create_default_context()
_CACHE: Dict[str, Tuple[float, object]] = {}

# 精选金融/跨市场可交易热点题材库
HOT_THEMES: List[dict] = [
    {
        "id": "semiconductor",
        "name": "半导体",
        "keywords": ["半导体", "芯片", "晶圆", "光刻机", "封测", "EDA", "中芯国际", "北方华创", "台积电", "费城半导体", "芯片股"],
        "sector_hints": ["半导体", "电子元件"],
        "stocks": ["688981", "002371", "603986", "688012", "512480", "NVDA", "TSM"],
    },
    {
        "id": "optical_cpo",
        "name": "光模块/CPO",
        "keywords": ["光模块", "CPO", "光通信", "硅光", "800G", "1.6T", "天孚通信", "中际旭创", "新易盛", "光互联"],
        "sector_hints": ["通信设备", "光通信"],
        "stocks": ["300308", "300502", "300394", "515880", "NVDA"],
    },
    {
        "id": "ai_compute",
        "name": "AI算力",
        "keywords": ["算力", "人工智能", "大模型", "英伟达", "NVIDIA", "GPU", "服务器", "数据中心", "智算", "OpenAI", "Gemini", "DeepSeek"],
        "sector_hints": ["计算机设备", "通信设备", "软件开发"],
        "stocks": ["NVDA", "300308", "601138", "000977", "688256", "300394"],
    },
    {
        "id": "memory_chip",
        "name": "存储芯片",
        "keywords": ["存储", "DRAM", "NAND", "HBM", "闪存", "内存", "兆易创新", "长鑫", "长江存储", "美光", "海力士"],
        "sector_hints": ["半导体"],
        "stocks": ["603986", "688825", "001309", "688525", "MU"],
    },
    {
        "id": "robotics",
        "name": "人形机器人",
        "keywords": ["机器人", "人形机器人", "具身智能", "灵巧手", "减速器", "丝杠", "宇树", "Optimus", "特斯拉机器人"],
        "sector_hints": ["专用设备", "通用设备", "电机"],
        "stocks": ["002050", "688017", "601689", "300124", "TSLA"],
    },
    {
        "id": "consumer_elec",
        "name": "消费电子",
        "keywords": ["苹果", "Apple", "小米", "华为手机", "折叠屏", "AI手机", "消费电子", "果链", "眼镜", "穿戴"],
        "sector_hints": ["消费电子", "光学光电子"],
        "stocks": ["AAPL", "01810", "002475", "601138", "002241"],
    },
    {
        "id": "ev_auto",
        "name": "智能汽车",
        "keywords": ["新能源车", "电动车", "比亚迪", "特斯拉", "小米汽车", "智能驾驶", "自动驾驶", "智驾", "造车", "乘联会"],
        "sector_hints": ["汽车整车", "汽车零部件"],
        "stocks": ["002594", "TSLA", "01810", "601127", "09868"],
    },
    {
        "id": "solid_battery",
        "name": "锂电/固态电池",
        "keywords": ["固态电池", "锂电池", "宁德时代", "碳酸锂", "电解液", "正极", "负极", "动力电池", "储能电池"],
        "sector_hints": ["电池", "能源金属"],
        "stocks": ["300750", "002460", "002466", "300014"],
    },
    {
        "id": "gold_metal",
        "name": "黄金/有色",
        "keywords": ["黄金", "现货黄金", "金价", "白银", "铜价", "紫金矿业", "有色金属", "稀土", "钨", "铝"],
        "sector_hints": ["贵金属", "有色金属", "小金属"],
        "stocks": ["601899", "600547", "600489", "603993"],
    },
    {
        "id": "fed_macro",
        "name": "美联储/宏观",
        "keywords": ["美联储", "降息", "加息", "鲍威尔", "通胀", "CPI", "非农", "欧洲央行", "央行", "降准", "利率", "美债"],
        "sector_hints": ["银行", "证券"],
        "stocks": ["sh000001", "510300", "QQQ", "SPY"],
    },
    {
        "id": "broker_fin",
        "name": "券商/大金融",
        "keywords": ["券商", "证券", "中信证券", "东方财富", "银行", "保险", "并购重组", "IPO", "证监会", "资本市场"],
        "sector_hints": ["证券", "银行", "保险", "多元金融"],
        "stocks": ["300059", "600030", "601318", "600036"],
    },
    {
        "id": "internet_hk",
        "name": "港股互联网",
        "keywords": ["腾讯", "阿里巴巴", "美团", "百度", "京东", "恒生科技", "南向资金", "港股", "互联网", "字节"],
        "sector_hints": ["互联网服务", "游戏"],
        "stocks": ["00700", "09988", "03690", "01810", "513180"],
    },
    {
        "id": "aerospace",
        "name": "商业航天",
        "keywords": ["商业航天", "卫星", "星链", "火箭", "航天", "低轨卫星", "SpaceX"],
        "sector_hints": ["航天航空"],
        "stocks": ["600118", "002465", "300456", "600879"],
    },
    {
        "id": "low_altitude",
        "name": "低空经济",
        "keywords": ["低空经济", "eVTOL", "飞行汽车", "无人机", "通航", "空域"],
        "sector_hints": ["航天航空", "通用设备"],
        "stocks": ["002085", "688297", "000099", "301091"],
    },
    {
        "id": "pharma",
        "name": "创新药/医疗",
        "keywords": ["创新药", "医药", "医保", "临床", "FDA", "减肥药", "药明康德", "恒瑞医药", "生物制药"],
        "sector_hints": ["化学制药", "生物制品", "医疗服务"],
        "stocks": ["600276", "603259", "300760", "06160"],
    },
    {
        "id": "energy_oil",
        "name": "原油/能源电力",
        "keywords": ["原油", "油价", "WTI", "布伦特", "OPEC", "天然气", "煤炭", "核电", "电力", "电网", "光伏"],
        "sector_hints": ["石油行业", "煤炭行业", "电力行业", "光伏设备"],
        "stocks": ["600938", "601088", "600900", "601012"],
    },
    {
        "id": "consumer",
        "name": "大消费",
        "keywords": ["消费", "白酒", "茅台", "零售", "免税", "旅游", "餐饮", "家电", "以旧换新", "促消费"],
        "sector_hints": ["酿酒行业", "食品饮料", "家电行业"],
        "stocks": ["600519", "000858", "000333", "601888"],
    },
    {
        "id": "dividend",
        "name": "高股息/分红",
        "keywords": ["分红", "派发现金", "现金红利", "高股息", "红利", "回购", "增持"],
        "sector_hints": ["银行", "电力行业", "煤炭行业"],
        "stocks": ["601088", "600900", "601398", "510880"],
    },
]

_HIGH_IMPACT_KW = (
    "业绩", "财报", "预增", "扭亏", "净利", "营收", "中标", "订单", "合同", "签单",
    "涨价", "提价", "上调价格", "供不应求", "满产", "扩产",
    "政策", "国务院", "发改委", "工信部", "央行", "美联储", "降息", "降准", "关税", "制裁", "出口管制",
    "发布", "突破", "量产", "获批", "FDA", "并购", "重组", "回购", "增持", "减持", "停牌", "分红", "派发",
)

_BULL_KW = (
    "利好", "预增", "增长", "大涨", "新高", "突破", "中标", "订单", "涨价", "提价", "降息", "降准",
    "回购", "增持", "分红", "派发", "获批", "量产", "超预期", "加仓", "增加", "上调", "扶持", "支持",
)

_BEAR_KW = (
    "利空", "预减", "亏损", "大跌", "下调", "减持", "立案", "调查", "处罚", "制裁", "关税",
    "管制", "不及预期", "下滑", "违约", "风险", "警示", "终止", "退市", "推迟",
)


def _cache_get(key: str, ttl: float):
    rec = _CACHE.get(key)
    if rec and (time.time() - rec[0]) <= ttl:
        return rec[1]
    return None


def _cache_set(key: str, val: object) -> None:
    _CACHE[key] = (time.time(), val)


def _strip_html(text: str) -> str:
    s = re.sub(r"<[^>]+>", "", str(text or ""))
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", s).strip()


def _extract_title_and_body(text: str) -> Tuple[str, str]:
    m = re.match(r"^【([^】]{4,80})】(.*)$", text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    short = text[:54] + ("..." if len(text) > 54 else "")
    return short, text


def _classify_event(text: str) -> dict:
    t = text or ""
    high_hits = [k for k in _HIGH_IMPACT_KW if k in t]
    impact = "偏高" if len(high_hits) >= 1 else "一般"

    bull_s = sum(1 for k in _BULL_KW if k in t)
    bear_s = sum(1 for k in _BEAR_KW if k in t)
    if bull_s > bear_s:
        sentiment = "利好"
    elif bear_s > bull_s:
        sentiment = "利空"
    else:
        sentiment = "中性"

    if any(k in t for k in ("政策", "国务院", "发改委", "工信部", "央行", "美联储", "降息", "降准", "关税", "制裁", "监管")):
        category = "政策/宏观"
    elif any(k in t for k in ("业绩", "财报", "预增", "净利", "营收", "中标", "订单", "合同")):
        category = "业绩/订单"
    elif any(k in t for k in ("涨价", "提价", "扩产", "满产", "供不应求", "价格")):
        category = "涨价/产能"
    elif any(k in t for k in ("突破", "量产", "发布", "新品", "临床", "FDA", "获批")):
        category = "技术/新品"
    elif any(k in t for k in ("回购", "增持", "减持", "分红", "派发", "并购", "重组")):
        category = "资本运作"
    else:
        category = "行业动态"

    return {
        "impact": impact,
        "sentiment": sentiment,
        "category": category,
        "is_fundamental": impact == "偏高" or category != "行业动态",
    }


def fetch_7x24_news(days: int = 1, force_refresh: bool = False) -> List[dict]:
    """拉取新浪 7×24 全球财经直播快讯"""
    days = 1 if days not in (1, 3, 7) else days
    cache_key = f"news7x24:{days}"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=150.0)
        if cached is not None:
            return cached

    pages = 2 if days == 1 else (4 if days == 3 else 6)
    cutoff_ts = time.time() - days * 86400 - 3600
    items: List[dict] = []
    seen_ids = set()

    for page in range(1, pages + 1):
        url = (
            "https://zhibo.sina.com.cn/api/zhibo/feed"
            f"?page={page}&page_size=100&zhibo_id=152&tag_id=0&type=0"
        )
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"},
            )
            with urllib.request.urlopen(req, timeout=8, context=_SSL_CTX) as resp:
                obj = json.loads(resp.read().decode("utf-8", errors="ignore"))
            rows = ((obj.get("result") or {}).get("data") or {}).get("feed", {}).get("list") or []
            if not rows:
                break
            reached_cutoff = False
            for r in rows:
                rid = str(r.get("id") or "")
                if rid in seen_ids:
                    continue
                seen_ids.add(rid)
                ctime = str(r.get("create_time") or "").strip()
                try:
                    ts = time.mktime(time.strptime(ctime, "%Y-%m-%d %H:%M:%S"))
                except Exception:
                    ts = time.time()
                if ts < cutoff_ts and len(items) >= 40:
                    reached_cutoff = True
                    break
                text = _strip_html(r.get("rich_text") or "")
                if len(text) < 10:
                    continue
                title, body = _extract_title_and_body(text)
                tags = [str(t.get("name", "")) for t in (r.get("tag") or []) if isinstance(t, dict)]
                cls = _classify_event(text)
                items.append({
                    "id": rid,
                    "time": ctime,
                    "ts": ts,
                    "title": title,
                    "text": text,
                    "summary": title if len(title) >= 12 else (body[:72] + ("..." if len(body) > 72 else "")),
                    "tags": tags,
                    "url": str(r.get("docurl") or "").strip(),
                    "impact": cls["impact"],
                    "sentiment": cls["sentiment"],
                    "category": cls["category"],
                    "is_fundamental": cls["is_fundamental"],
                })
            if reached_cutoff:
                break
        except Exception as e:
            print(f"[hot_topics] sina 7x24 page {page} failed: {e}")
            break

    items.sort(key=lambda x: x["ts"], reverse=True)
    if items:
        _cache_set(cache_key, items)
    return items


def _match_theme_news(theme: dict, news: List[dict]) -> List[dict]:
    kws = theme["keywords"]
    return [n for n in news if any(k.lower() in n["text"].lower() for k in kws)]


def get_hot_topics_overview(days: int = 1, force_refresh: bool = False) -> dict:
    """生成今日/近N日市场热词词云与热度排行"""
    days = 1 if days not in (1, 3, 7) else days
    news = fetch_7x24_news(days=days, force_refresh=force_refresh)

    # 结合资金雷达数据做热度共振加成
    sec_days = 1 if days == 1 else (3 if days == 3 else 5)
    sec_map: Dict[str, dict] = {}
    try:
        sec_data = data_source.fetch_sector_fund_flow(days=sec_days, force_refresh=False)
        for row in (sec_data.get("inflow") or []) + (sec_data.get("outflow") or []):
            sec_map[row.get("name", "")] = row
    except Exception:
        pass

    words = []
    for th in HOT_THEMES:
        matched = _match_theme_news(th, news)
        n_cnt = len(matched)
        high_cnt = sum(1 for m in matched if m["impact"] == "偏高")
        bull_cnt = sum(1 for m in matched if m["sentiment"] == "利好")
        bear_cnt = sum(1 for m in matched if m["sentiment"] == "利空")

        # 行业资金加成
        sec_yi = 0.0
        sec_pct = 0.0
        for hint in th.get("sector_hints", []):
            for sname, srow in sec_map.items():
                if hint in sname or sname in hint:
                    sec_yi += float(srow.get("main_yi") or 0.0)
                    sec_pct = max(sec_pct, float(srow.get("change_pct") or 0.0))
                    break

        raw_score = n_cnt * 10.0 + high_cnt * 14.0 + max(0.0, sec_yi) * 1.4
        if n_cnt == 0 and abs(sec_yi) < 1.0:
            continue

        if bull_cnt > bear_cnt or sec_yi > 3.0:
            mood = "bull"
        elif bear_cnt > bull_cnt + 1 or sec_yi < -8.0:
            mood = "bear"
        else:
            mood = "neutral"

        words.append({
            "id": th["id"],
            "name": th["name"],
            "raw_score": raw_score,
            "news_count": n_cnt,
            "high_count": high_cnt,
            "main_yi": round(sec_yi, 2),
            "change_pct": round(sec_pct, 2),
            "mood": mood,
            "latest_title": matched[0]["title"] if matched else "",
        })

    words.sort(key=lambda x: x["raw_score"], reverse=True)
    max_s = max((w["raw_score"] for w in words), default=1.0) or 1.0
    for w in words:
        w["heat"] = min(99, max(42, int(round(42 + (w["raw_score"] / max_s) * 56))))
        w.pop("raw_score", None)

    return {
        "days": days,
        "total_news": len(news),
        "updated_at": time.strftime("%H:%M:%S"),
        "words": words,
    }


def _generate_4_reasons(topic_name: str, matched_news: List[dict], ai_models: List[dict], days: int, force_refresh: bool) -> Tuple[List[dict], str]:
    """生成 4 条爆火原因总结：优先用用户已启用的第一个大模型（缓存25分钟），无 Key 自动本地提取"""
    cache_key = f"reasons:{topic_name}:{days}"
    if not force_refresh:
        cached = _cache_get(cache_key, ttl=1500.0)
        if cached is not None:
            return cached

    # 本地兜底提取 4 条关键信息
    fund_items = [m for m in matched_news if m["is_fundamental"]] or matched_news
    local_reasons = []
    for idx, m in enumerate(fund_items[:4], 1):
        local_reasons.append({
            "tag": f"{m['category']} · {m['impact']}影响",
            "title": m["title"][:36],
            "detail": m["text"][:110] + ("..." if len(m["text"]) > 110 else ""),
            "sentiment": m["sentiment"],
        })
    while len(local_reasons) < 4 and len(matched_news) > len(local_reasons):
        m = matched_news[len(local_reasons)]
        local_reasons.append({
            "tag": m["category"],
            "title": m["title"][:36],
            "detail": m["text"][:110],
            "sentiment": m["sentiment"],
        })
    if not local_reasons:
        local_reasons = [{
            "tag": "提示",
            "title": f"近期关于「{topic_name}」的公开快讯较少",
            "detail": "可切换「近3日」或「近7日」扩大时间范围查看历史驱动事件。",
            "sentiment": "中性",
        }]

    active_models = ai_analyst._normalize_models(ai_models)
    if active_models and matched_news:
        sample_txt = "\n".join(f"- [{m['time'][5:16]}] ({m['impact']}/{m['sentiment']}) {m['text'][:160]}" for m in matched_news[:14])
        prompt = f"""你是资深金融与股市投研分析师。请严格基于以下近期真实财经快讯，总结「{topic_name}」近期受市场关注/走强的 4 个关键原因（聚焦基本面、政策、业绩、涨价、订单或技术突破，不要编造快讯里没有的数据）。
请只返回纯 JSON 数组（不要加 markdown 代码块），包含 4 个对象，每个对象字段为：
{{"tag":"简短分类如政策催化/涨价周期/业绩订单/技术突破","title":"12字以内小标题","detail":"55字以内精炼分析","sentiment":"利好或利空或中性"}}

【近期真实快讯】
{sample_txt}"""
        try:
            text, model_name, err, _ = ai_analyst._call_llm(active_models[0], prompt)
            if text:
                cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
                m_arr = re.search(r"\[[\s\S]*\]", cleaned)
                if m_arr:
                    arr = json.loads(m_arr.group(0))
                    if isinstance(arr, list) and arr:
                        parsed = []
                        for it in arr[:4]:
                            if isinstance(it, dict) and (it.get("title") or it.get("detail")):
                                parsed.append({
                                    "tag": str(it.get("tag") or "核心逻辑")[:14],
                                    "title": str(it.get("title") or "关键信息")[:30],
                                    "detail": str(it.get("detail") or "")[:120],
                                    "sentiment": str(it.get("sentiment") or "中性"),
                                })
                        if parsed:
                            res = (parsed, f"AI 提炼 ({active_models[0]['name']})")
                            _cache_set(cache_key, res)
                            return res
        except Exception as e:
            print(f"[hot_topics] AI 4-reasons failed: {e}")

    return local_reasons, "快讯要点提炼"


def get_topic_detail(
    topic_id_or_name: str,
    days: int = 1,
    force_refresh: bool = False,
    watchlist: Optional[List[dict]] = None,
    positions: Optional[List[dict]] = None,
    ai_models: Optional[List[dict]] = None,
) -> dict:
    """获取单个热词的完整拆解：4条原因 + 关联个股实时表 + 基本面驱动事件"""
    days = 1 if days not in (1, 3, 7) else days
    news = fetch_7x24_news(days=days, force_refresh=False)

    theme = None
    for th in HOT_THEMES:
        if th["id"] == topic_id_or_name or th["name"] == topic_id_or_name:
            theme = th
            break
    if not theme:
        theme = {
            "id": topic_id_or_name,
            "name": topic_id_or_name,
            "keywords": [topic_id_or_name],
            "sector_hints": [],
            "stocks": [],
        }

    matched = _match_theme_news(theme, news)
    reasons, source_label = _generate_4_reasons(theme["name"], matched, ai_models or [], days, force_refresh)

    # 汇总关联个股：把用户持仓/自选中属于本热点的标的一起纳入并置顶标注
    pos_codes = {p["code"] for p in (positions or [])}
    wl_codes = {w["code"] for w in (watchlist or [])}

    stock_codes: List[str] = []
    for c in theme.get("stocks", []):
        nc = data_source.normalize_code(c)
        if nc and nc not in stock_codes:
            stock_codes.append(nc)

    # 用户持仓/自选若匹配该题材关键词，也自动加进表格
    for item in (positions or []) + (watchlist or []):
        code = item.get("code", "")
        name = item.get("name", "")
        if code in stock_codes:
            continue
        if any(k.lower() in name.lower() or name[:2] in k for k in theme["keywords"] if len(name) >= 2):
            stock_codes.insert(0, code)

    quotes = data_source.fetch_realtime_quotes(stock_codes) if stock_codes else {}
    stock_rows = []
    for code in stock_codes:
        q = quotes.get(code, {})
        if not q.get("price"):
            continue
        role = "持仓" if code in pos_codes else ("自选" if code in wl_codes else "")
        stock_rows.append({
            "code": code,
            "name": q.get("name") or code,
            "price": q.get("price", 0.0),
            "change_pct": q.get("change_pct", 0.0),
            "amount_yi": q.get("amount_yi", 0.0),
            "turnover": q.get("turnover", 0.0),
            "role": role,
            "market": "US" if data_source.is_us_symbol(code) else ("HK" if data_source.is_hk_symbol(code) else "CN"),
        })

    # 用户持仓/自选排前面，其余按涨跌幅排序
    stock_rows.sort(key=lambda x: (0 if x["role"] == "持仓" else (1 if x["role"] == "自选" else 2), -x["change_pct"]))

    # 基本面驱动事件（优先偏高影响，按时间倒序）
    events = [
        {
            "time": m["time"][5:16],
            "title": m["title"],
            "summary": m["text"][:150] + ("..." if len(m["text"]) > 150 else ""),
            "impact": m["impact"],
            "sentiment": m["sentiment"],
            "category": m["category"],
            "url": m["url"],
        }
        for m in matched[:20]
    ]

    return {
        "id": theme["id"],
        "name": theme["name"],
        "days": days,
        "news_count": len(matched),
        "high_count": sum(1 for m in matched if m["impact"] == "偏高"),
        "reason_source": source_label,
        "reasons": reasons,
        "stocks": stock_rows,
        "events": events,
    }


def _stock_aliases(code: str, name: str) -> List[str]:
    aliases = []
    n = str(name or "").strip()
    if n:
        aliases.append(n)
        # 去掉港股 -W/-SW 等后缀和常见后缀
        clean = re.sub(r"(-SW|-W|-B|股份|科技|集团|控股|电子|通信|创新)$", "", n).strip()
        if len(clean) >= 2 and clean != n:
            aliases.append(clean)
    alias_map = {
        "NVDA": ["英伟达", "NVIDIA", "NVDA"],
        "AAPL": ["苹果", "Apple", "iPhone"],
        "TSLA": ["特斯拉", "Tesla"],
        "01810": ["小米", "小米集团", "小米汽车"],
        "00700": ["腾讯", "腾讯控股"],
        "09988": ["阿里巴巴", "阿里"],
        "300394": ["天孚通信", "天孚"],
        "300308": ["中际旭创", "旭创"],
        "300502": ["新易盛"],
        "603986": ["兆易创新", "兆易"],
        "688825": ["长鑫科技", "长鑫"],
    }
    for a in alias_map.get(code, []):
        if a not in aliases:
            aliases.append(a)
    return aliases


def get_related_events(
    watchlist: List[dict],
    positions: List[dict],
    days: int = 3,
    force_refresh: bool = False,
) -> dict:
    """「与我相关」：结合用户持仓与自选股，按时间倒序返回直接相关 & 产业链高影响事件"""
    days = 1 if days not in (1, 3, 7) else days
    news = fetch_7x24_news(days=days, force_refresh=force_refresh)

    pos_map = {p["code"]: p.get("name") or p["code"] for p in (positions or [])}
    wl_map = {w["code"]: w.get("name") or w["code"] for w in (watchlist or [])}

    my_stocks: List[dict] = []
    seen = set()
    for code, name in list(pos_map.items()) + list(wl_map.items()):
        if code in seen:
            continue
        seen.add(code)
        role = "持仓" if code in pos_map else "自选"
        # 找出该股归属的题材（用于产业链催化匹配）
        belong_themes = []
        aliases = _stock_aliases(code, name)
        for th in HOT_THEMES:
            if code in th["stocks"] or any(a.lower() in [k.lower() for k in th["keywords"]] for a in aliases):
                belong_themes.append(th)
        my_stocks.append({
            "code": code,
            "name": name,
            "role": role,
            "aliases": aliases,
            "themes": belong_themes,
        })

    timeline = []
    for n in news:
        text_low = n["text"].lower()
        direct_hits = []
        chain_hits = []

        for st in my_stocks:
            if any(a.lower() in text_low for a in st["aliases"] if len(a) >= 2):
                direct_hits.append({"code": st["code"], "name": st["name"], "role": st["role"], "reason": "直接提及"})
            elif n["impact"] == "偏高":
                for th in st["themes"]:
                    if any(k.lower() in text_low for k in th["keywords"]):
                        chain_hits.append({"code": st["code"], "name": st["name"], "role": st["role"], "reason": f"{th['name']}产业链"})
                        break

        if not direct_hits and not chain_hits:
            continue

        # 去重合并关联股票，持仓优先
        related = []
        rseen = set()
        for h in direct_hits + chain_hits:
            if h["code"] not in rseen:
                rseen.add(h["code"])
                related.append(h)
        related.sort(key=lambda x: 0 if x["role"] == "持仓" else 1)

        match_type = "直接相关" if direct_hits else "产业链催化"
        has_pos = any(x["role"] == "持仓" for x in related)
        # 直接提及持仓股默认提升关注度
        impact = n["impact"]
        if direct_hits and has_pos and n["is_fundamental"]:
            impact = "偏高"

        timeline.append({
            "time": n["time"][5:16],
            "ts": n["ts"],
            "title": n["title"],
            "summary": n["text"][:160] + ("..." if len(n["text"]) > 160 else ""),
            "impact": impact,
            "sentiment": n["sentiment"],
            "category": n["category"],
            "match_type": match_type,
            "has_position": has_pos,
            "related_stocks": related[:4],
            "url": n["url"],
        })

    # 补充拉取用户持仓 & 自选股的专属官方公告与个股资讯（并发，保证「与我相关」始终丰富精准）
    seen_titles = {x["title"] for x in timeline}

    def _fetch_one_stock_events(st: dict) -> List[dict]:
        out = []
        code = st["code"]
        if data_source.is_us_symbol(code) or data_source.is_hk_symbol(code):
            return out
        try:
            anns = data_source.fetch_stock_announcements(code, limit=4)
            for a in anns:
                title = a.get("title", "").strip()
                if not title:
                    continue
                cls = _classify_event(title)
                t_str = a.get("time", "")
                try:
                    ts = time.mktime(time.strptime(t_str[:10], "%Y-%m-%d")) + 54000
                except Exception:
                    ts = time.time() - 86400
                out.append({
                    "time": t_str[5:10] + " 公告" if len(t_str) >= 10 else t_str,
                    "ts": ts,
                    "title": title,
                    "summary": f"【{a.get('source', '官方公告')}】{title}",
                    "impact": "偏高" if (cls["impact"] == "偏高" or st["role"] == "持仓") else "一般",
                    "sentiment": cls["sentiment"],
                    "category": a.get("source") or cls["category"],
                    "match_type": "官方公告",
                    "has_position": st["role"] == "持仓",
                    "related_stocks": [{"code": code, "name": st["name"], "role": st["role"], "reason": "交易所披露"}],
                    "url": a.get("url", ""),
                })
        except Exception:
            pass
        try:
            snews = data_source.fetch_stock_news(code, limit=4)
            for sn in snews:
                title = sn.get("title", "").strip()
                if not title:
                    continue
                cls = _classify_event(title)
                t_str = sn.get("time", "")
                try:
                    ts = time.mktime(time.strptime(t_str[:16], "%Y-%m-%d %H:%M"))
                except Exception:
                    ts = time.time() - 43200
                out.append({
                    "time": t_str[5:16] if len(t_str) >= 16 else t_str,
                    "ts": ts,
                    "title": title,
                    "summary": f"【{sn.get('source', '财经资讯')}】{title}",
                    "impact": cls["impact"],
                    "sentiment": cls["sentiment"],
                    "category": cls["category"],
                    "match_type": "个股资讯",
                    "has_position": st["role"] == "持仓",
                    "related_stocks": [{"code": code, "name": st["name"], "role": st["role"], "reason": "个股相关"}],
                    "url": sn.get("url", ""),
                })
        except Exception:
            pass
        return out

    targets = [st for st in my_stocks if not data_source.is_us_symbol(st["code"]) and not data_source.is_hk_symbol(st["code"])][:8]
    if targets:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(targets))) as pool:
            for ev_list in pool.map(_fetch_one_stock_events, targets):
                for ev in ev_list:
                    if ev["title"] not in seen_titles:
                        seen_titles.add(ev["title"])
                        timeline.append(ev)

    timeline.sort(key=lambda x: x.get("ts", 0), reverse=True)
    for x in timeline:
        x.pop("ts", None)

    return {
        "days": days,
        "updated_at": time.strftime("%H:%M:%S"),
        "total": len(timeline),
        "high_count": sum(1 for x in timeline if x["impact"] == "偏高"),
        "items": timeline[:60],
    }
