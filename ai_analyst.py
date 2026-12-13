"""
AI 投研助手引擎（支持 4 种模式：AI大盘分析 / AI持仓体检 / AI诊当前股 / 自由追问）
支持多模型并发会诊（DeepSeek / Gemini / Kimi / 通义千问 / OpenAI / 硅基流动 / 本地 Ollama）
纯标准库实现，无外部 Key 时自动输出本地结构化四维研判
"""

import concurrent.futures
import json
import os
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from typing import List, Tuple, Union

_SSL_CTX = ssl.create_default_context()
_SSL_UNVERIFIED = ssl._create_unverified_context()
_HAS_CURL = os.path.isfile("/usr/bin/curl")
_PREFER_CURL = _HAS_CURL and ("LibreSSL 2." in getattr(ssl, "OPENSSL_VERSION", ""))


class _SimpleResp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _curl_post(url: str, payload: bytes, headers: dict, timeout: float = 28.0) -> _SimpleResp:
    cmd = [
        "/usr/bin/curl",
        "-sS",
        "-X",
        "POST",
        "--max-time",
        str(max(5, int(round(timeout)))),
        "-w",
        "\n%{http_code}",
        "--data-binary",
        "@-",
    ]
    for k, v in (headers or {}).items():
        cmd += ["-H", f"{k}: {v}"]
    cmd.append(url)
    res = subprocess.run(cmd, input=payload, capture_output=True, timeout=timeout + 3.0)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="ignore").strip()
        raise RuntimeError(f"curl exit {res.returncode}: {err[:160]}")
    out = res.stdout
    idx = out.rfind(b"\n")
    if idx != -1:
        body = out[:idx]
        code_str = out[idx + 1:].decode("utf-8", errors="ignore").strip()
        code = int(code_str) if code_str.isdigit() else 200
    else:
        body, code = out, 200
    if code >= 400:
        detail = ""
        try:
            err_obj = json.loads(body.decode("utf-8", errors="ignore"))
            detail = (err_obj.get("error") or {}).get("message") or body.decode("utf-8", errors="ignore")[:160]
        except Exception:
            detail = body.decode("utf-8", errors="ignore")[:160]
        raise RuntimeError(f"HTTP {code}: {detail}")
    return _SimpleResp(body)


def _urlopen_resilient(req: urllib.request.Request, timeout: float = 28.0):
    global _PREFER_CURL
    if _PREFER_CURL and _HAS_CURL:
        return _curl_post(req.full_url, req.data or b"", dict(req.header_items()), timeout=timeout)
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX)
    except urllib.error.URLError as e:
        if _HAS_CURL and ("EOF occurred" in str(e) or "CERTIFICATE" in str(e) or isinstance(getattr(e, "reason", None), ssl.SSLError)):
            _PREFER_CURL = True
            return _curl_post(req.full_url, req.data or b"", dict(req.header_items()), timeout=timeout)
        if "CERTIFICATE_VERIFY_FAILED" in str(e) or isinstance(getattr(e, "reason", None), ssl.SSLError):
            return urllib.request.urlopen(req, timeout=timeout, context=_SSL_UNVERIFIED)
        raise


def _is_local_url(url: str) -> bool:
    u = (url or "").lower()
    return "127.0.0.1" in u or "localhost" in u


def _infer_stance(text: str) -> Tuple[str, str]:
    """根据模型输出内容推断观点倾向，返回 (标签文字, 样式tag: bull/bear/neutral)"""
    t = text or ""
    bull_kw = ("看多", "偏多", "多头", "持股待涨", "右侧机会", "逢低关注", "分批建仓", "企稳回升", "积极", "主升")
    bear_kw = ("看空", "偏空", "空头", "清仓", "止损", "回避", "风险较大", "破位", "减仓为主", "离场")
    caution_kw = ("观望", "谨慎", "震荡", "不追高", "等待", "中性", "轻仓试错", "分批止盈")

    b_score = sum(1 for k in bull_kw if k in t)
    s_score = sum(1 for k in bear_kw if k in t)
    c_score = sum(1 for k in caution_kw if k in t)

    if b_score >= s_score + 1 and b_score >= c_score:
        return "偏多", "bull"
    if s_score >= b_score + 1 and s_score >= 1:
        return "偏空防守", "bear"
    return "谨慎观望", "neutral"


def _call_llm(ai_cfg: dict, prompt: str) -> tuple:
    """返回 (text, model_name, err_msg, elapsed_ms)"""
    api_key = (ai_cfg.get("api_key") or "").strip()
    base_url = (ai_cfg.get("base_url") or "https://api.deepseek.com/v1").strip().rstrip("/")
    model = (ai_cfg.get("model") or "deepseek-chat").strip()
    if not api_key and not _is_local_url(base_url):
        return "", model, "", 0

    t0 = time.time()
    try:
        is_google_native = (
            "generativelanguage.googleapis.com" in base_url
            or "aiplatform.googleapis.com" in base_url
            or (model.lower().startswith("gemini") and (api_key.startswith("AIza") or api_key.startswith("AQ.")))
        )
        if is_google_native:
            payload = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}]}).encode("utf-8")
            g_headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            }
            if "aiplatform.googleapis.com" in base_url:
                urls = [f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"]
            else:
                urls = [f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"]
                if api_key.startswith("AQ."):
                    urls.append(f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent")
            last_err = None
            for g_url in urls:
                try:
                    req = urllib.request.Request(g_url, data=payload, headers=g_headers, method="POST")
                    with _urlopen_resilient(req, timeout=28) as resp:
                        obj = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    text = obj["candidates"][0]["content"]["parts"][0]["text"].strip()
                    return text, model, "", int((time.time() - t0) * 1000)
                except urllib.error.HTTPError as he:
                    last_err = he
                    if he.code == 401 and g_url != urls[-1]:
                        continue
                    raise
            if last_err:
                raise last_err

        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = json.dumps({
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
        }).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        with _urlopen_resilient(req, timeout=28) as resp:
            obj = json.loads(resp.read().decode("utf-8", errors="ignore"))
        text = obj["choices"][0]["message"]["content"].strip()
        return text, model, "", int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")
            err_obj = json.loads(err_body)
            detail = (err_obj.get("error") or {}).get("message") or err_body[:160]
        except Exception:
            pass
        msg = f"HTTP {e.code}: {detail}" if detail else str(e)
        return "", model, msg, int((time.time() - t0) * 1000)
    except Exception as e:
        return "", model, str(e), int((time.time() - t0) * 1000)


def _normalize_models(ai_models: Union[List[dict], dict, None]) -> List[dict]:
    if not ai_models:
        return []
    if isinstance(ai_models, dict):
        items = [ai_models]
    else:
        items = list(ai_models)
    active = []
    for idx, m in enumerate(items):
        if not m.get("enabled", True):
            continue
        key = str(m.get("api_key") or "").strip()
        base = str(m.get("base_url") or "").strip()
        if not key and not _is_local_url(base):
            continue
        active.append({
            "id": m.get("id") or f"m_{idx}",
            "name": m.get("name") or m.get("model") or f"模型{idx + 1}",
            "base_url": base or "https://api.deepseek.com/v1",
            "model": m.get("model") or "deepseek-chat",
            "api_key": key,
        })
    return active


def _run_multi_models(ai_models: Union[List[dict], dict, None], prompt: str) -> List[dict]:
    active = _normalize_models(ai_models)
    if not active:
        return []

    def _one(m: dict) -> dict:
        text, model_name, err, ms = _call_llm(m, prompt)
        if text:
            stance, stance_tag = _infer_stance(text)
            return {
                "id": m["id"],
                "name": m["name"],
                "model": model_name,
                "ok": True,
                "report": text,
                "error": "",
                "stance": stance,
                "stance_tag": stance_tag,
                "elapsed_ms": ms,
            }
        return {
            "id": m["id"],
            "name": m["name"],
            "model": model_name,
            "ok": False,
            "report": f"调用失败：{err or '未返回内容'}",
            "error": err or "empty",
            "stance": "调用失败",
            "stance_tag": "neutral",
            "elapsed_ms": ms,
        }

    if len(active) == 1:
        return [_one(active[0])]

    results_map = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(active))) as pool:
        futs = {pool.submit(_one, m): m["id"] for m in active}
        for fut in concurrent.futures.as_completed(futs):
            mid = futs[fut]
            try:
                results_map[mid] = fut.result()
            except Exception as e:
                results_map[mid] = {
                    "id": mid,
                    "name": mid,
                    "model": "",
                    "ok": False,
                    "report": f"调用异常：{e}",
                    "error": str(e),
                    "stance": "调用失败",
                    "stance_tag": "neutral",
                    "elapsed_ms": 0,
                }
    return [results_map[m["id"]] for m in active if m["id"] in results_map]


def _pack_response(title: str, local_title: str, local_report: str, results: List[dict], visual: dict = None) -> dict:
    if results:
        ok_items = [r for r in results if r["ok"]]
        if ok_items:
            first = ok_items[0]
            return {
                "mode": "multi_llm" if len(results) > 1 else "llm",
                "model": first["model"],
                "title": title,
                "report": first["report"],
                "results": results,
                "visual": visual,
            }
        # 全部模型均调用失败，附带本地研判兜底
        fallback_item = {
            "id": "local_fallback",
            "name": "本地四维引擎（兜底）",
            "model": "RuleEngine",
            "ok": True,
            "report": local_report,
            "error": "",
            "stance": _infer_stance(local_report)[0],
            "stance_tag": _infer_stance(local_report)[1],
            "elapsed_ms": 0,
        }
        return {
            "mode": "fallback",
            "title": local_title,
            "report": local_report,
            "results": results + [fallback_item],
            "visual": visual,
        }

    st, st_tag = _infer_stance(local_report)
    return {
        "mode": "local",
        "title": local_title,
        "report": local_report,
        "results": [{
            "id": "local",
            "name": "本地四维研判（免费）",
            "model": "RuleEngine",
            "ok": True,
            "report": local_report,
            "error": "",
            "stance": st,
            "stance_tag": st_tag,
            "elapsed_ms": 0,
        }],
        "visual": visual,
    }


def analyze_stock_mode(ai_models, quote: dict, diagnosis: dict, fund_flow: dict, nt: dict, news: List[dict]) -> dict:
    name = quote.get("name") or quote.get("code", "")
    price = quote.get("price", 0.0)
    pct = quote.get("change_pct", 0.0)
    trend = diagnosis.get("trend", "观察中")
    ma20 = diagnosis.get("ma20")
    bias = diagnosis.get("bias20", 0.0)
    macd_txt = "多头（金叉/红柱）" if diagnosis.get("macd_up") else "空头（死叉/绿柱）"

    sum5 = (fund_flow or {}).get("sum5_wan", 0.0)
    sum20 = (fund_flow or {}).get("sum20_wan", 0.0)
    f5_str = f"{sum5/10000:+.2f}亿" if abs(sum5) >= 10000 else f"{sum5:+.0f}万"
    f20_str = f"{sum20/10000:+.2f}亿" if abs(sum20) >= 10000 else f"{sum20:+.0f}万"

    local_lines = [
        f"【个股四维诊股 · {name} ({quote.get('code')})】",
        f"1. 技术结构：现价 {price:.2f}（{pct:+.2f}%），处于「{trend}」；生命线 {ma20 or '--'}，乖离率 {bias:+.1f}%，MACD {macd_txt}。",
        f"2. 主力资金：近5日主力净流入 {f5_str}，近20日累计 {f20_str}。"
        + ("资金呈持续净流入，筹码承接较好。" if sum5 > 0 else "近5日主力偏流出，需防冲高回落。"),
        f"3. 大盘温度（汪汪队16只宽基）：「{nt.get('resonance_text', '观察中')}」（同步净流入 {nt.get('inflow_count', 0)}/16 只，近5日合计 {nt.get('sum5_yi', 0):+.1f}亿）。",
    ]
    if news:
        local_lines.append("4. 最新资讯：" + "；".join(n["title"] for n in news[:3]) + "。")
    if bias > 18:
        local_lines.append("纪律参考：短线乖离偏大，切忌追高，等缩量回踩均线企稳再看。")
    elif diagnosis.get("trend_tag") == "bull":
        local_lines.append(f"纪律参考：右侧多头区间，以生命线（{ma20}）作为防守底线。")
    else:
        local_lines.append(f"纪律参考：位于生命线（{ma20}）下方偏弱区间，管住手不左侧盲目抄底。")
    local_report = "\n".join(local_lines)

    news_text = "\n".join(f"- [{n['time']}] {n['title']}" for n in (news or [])[:5]) or "暂无"
    prompt = f"""你是严谨克制的跨市场股票投研助手，请结合以下数据用简洁分点（250字内）点评当前趋势、资金配合度、关键防守位与风控纪律，并明确给出「偏多 / 谨慎观望 / 偏空防守」之一的态度（不承诺收益）：
【标的】{name} ({quote.get('code')}) 现价{price}({pct:+.2f}%) 成交额{quote.get('amount_yi')}亿 换手{quote.get('turnover')}%
【技术】{trend} 生命线{ma20} 乖离{bias:+.1f}% MACD={macd_txt}
【资金】近5日{f5_str} 近20日{f20_str}
【汪汪队16只宽基】{nt.get('resonance_text','')} 同步净流入{nt.get('inflow_count',0)}/16只 5日合计{nt.get('sum5_yi',0):+.1f}亿
【资讯】\n{news_text}"""

    visual = {
        "name": name,
        "code": quote.get("code", ""),
        "price": price,
        "change_pct": pct,
        "trend": trend,
        "trend_tag": diagnosis.get("trend_tag", "neutral"),
        "ma20": ma20,
        "bias20": bias,
        "sum5_str": f5_str,
        "sum5_val": sum5,
        "sum20_str": f20_str,
        "macd_up": bool(diagnosis.get("macd_up")),
        "nt_text": nt.get("resonance_text", ""),
        "nt_cnt": nt.get("inflow_count", 0),
    }

    results = _run_multi_models(ai_models, prompt)
    return _pack_response(f"AI 诊股 · {name}", f"个股研判 · {name}", local_report, results, visual)


def analyze_market_mode(ai_models, indices: dict, sector_today: dict, sector_3d: dict, nt: dict) -> dict:
    idx_cards = []
    idx_lines = []
    for sym, label in (("sh000001", "上证指数"), ("399001", "深证成指"), ("399006", "创业板指"), ("sh000688", "科创50")):
        q = indices.get(sym, {})
        if q.get("price"):
            idx_lines.append(f"{label} {q['price']:.2f} ({q.get('change_pct', 0):+.2f}%)")
            idx_cards.append({
                "code": sym,
                "name": label,
                "price": round(float(q["price"]), 2),
                "change_pct": round(float(q.get("change_pct", 0)), 2),
            })

    in_1d_list = (sector_today.get("inflow") or [])[:5]
    in_3d_list = (sector_3d.get("inflow") or [])[:5]
    out_1d_list = (sector_today.get("outflow") or [])[:4]

    in_1d = ", ".join(f"{x['name']}({x['main_yi']:+.1f}亿)" for x in in_1d_list) or "暂无"
    out_1d = ", ".join(f"{x['name']}({x['main_yi']:+.1f}亿)" for x in out_1d_list) or "暂无"
    in_3d = ", ".join(f"{x['name']}({x['main_yi']:+.1f}亿,{x.get('inflow_days','')})" for x in in_3d_list) or "暂无"

    local_lines = [
        f"• 今日主线方向：{in_1d}；流出较多：{out_1d}。",
        f"• 近3日持续吸金：{in_3d}。",
        f"• 汪汪队16只宽基：「{nt.get('resonance_text', '观察中')}」（同步净流入 {nt.get('inflow_count', 0)}/16 只，最新日 {nt.get('latest_net_yi', 0):+.2f}亿，近5日累计 {nt.get('sum5_yi', 0):+.1f}亿）。",
        "• 操作节奏建议：优先在「近3日持续吸金主线」中找刚站稳生命线或缩量回踩的龙头，避开主力连续流出板块，严格控仓。",
    ]
    local_report = "\n".join(local_lines)

    visual = {
        "indices": idx_cards,
        "top_inflow": [{"name": x["name"], "main_yi": x["main_yi"], "change_pct": x["change_pct"]} for x in in_1d_list],
        "top_inflow_3d": [{"name": x["name"], "main_yi": x["main_yi"], "inflow_days": x.get("inflow_days", "")} for x in in_3d_list],
        "nt_text": nt.get("resonance_text", "观察中"),
        "nt_tag": nt.get("resonance_tag", "neutral"),
        "nt_cnt": nt.get("inflow_count", 0),
        "nt_total": nt.get("total_count", 16),
        "nt_5d": nt.get("sum5_yi", 0.0),
    }

    prompt = f"""你是专业的A股策略分析师，请根据今日大盘指数、行业资金轮动与国家队16只宽基数据，用简洁分点（240字内）总结：1) 市场情绪与风险温度（明确给出偏多/谨慎观望/偏空防守之一）；2) 真正的资金主线在哪里、哪些方向在退潮；3) 盘中/明日仓位与操作节奏建议：
【核心指数】{'; '.join(idx_lines)}
【今日行业净流入前5】{in_1d}
【今日行业净流出前4】{out_1d}
【近3日行业净流入前5】{in_3d}
【汪汪队16只宽基】{nt.get('resonance_text','')}，最新日{nt.get('latest_net_yi',0):+.2f}亿，同步净流入{nt.get('inflow_count',0)}/16只，近5日{nt.get('sum5_yi',0):+.1f}亿"""

    results = _run_multi_models(ai_models, prompt)
    return _pack_response("AI 大盘分析", "大盘全景研判", local_report, results, visual)


def analyze_portfolio_mode(ai_models, portfolio: dict, details: List[dict], nt: dict) -> dict:
    items = portfolio.get("items") or []
    summary = portfolio.get("summary") or {}
    if not items:
        empty_msg = "你还没有录入任何持仓股票。\n请先在左侧栏切到「我的持仓」，点击「+ 录入/修改持仓」填上你的股票、股数和成本价，再来一键做 AI 持仓体检！"
        return _pack_response("AI 持仓体检", "AI 持仓体检", empty_msg, [], {"summary": summary, "rows": []})

    lines = []
    prompt_rows = []
    vis_rows = []
    for d in details:
        p = d["pos"]
        diag = d["diag"]
        bias = diag.get("bias20", 0.0)
        if bias > 18:
            warn = "乖离偏大，防追高/分批止盈"
            tag = "warn"
        elif diag.get("trend_tag") == "bear":
            warn = "生命线下方，注意风控防守"
            tag = "bear"
        else:
            warn = "右侧多头，按生命线持仓"
            tag = "bull"
        line = (
            f"• {p['name']}({p['code']})：仓位 {p['weight_pct']:.1f}%，浮盈 {p['pnl_pct']:+.2f}%（{p['pnl']:+.0f}元），生命线乖离 {bias:+.1f}% — {warn}"
        )
        lines.append(line)
        prompt_rows.append(line)
        vis_rows.append({
            "code": p["code"],
            "name": p["name"],
            "weight_pct": p["weight_pct"],
            "pnl_pct": p["pnl_pct"],
            "pnl": p["pnl"],
            "bias20": bias,
            "tag": tag,
            "warn": warn,
        })

    max_w = max((x.get("weight_pct", 0) for x in items), default=0)
    if max_w >= 45 and len(items) > 1:
        lines.append(f"• 集中度提醒：最大单票占比 {max_w:.1f}%，波动会放大，拉高时可适度降集中度。")
    lines.append(f"• 大盘温度（汪汪队16只宽基）：{nt.get('resonance_text', '观察中')}（5日合计 {nt.get('sum5_yi', 0):+.1f}亿）。")
    local_report = "\n".join(lines)
    visual = {"summary": summary, "rows": vis_rows}

    prompt = f"""你是严谨的持仓风控顾问，请对以下用户真实持仓做一次简洁体检（260字内），逐只给出持有/减仓止盈/严格防守建议，并评价整体仓位集中度（明确给出偏多/谨慎观望/偏空防守之一）：
【总账户】市值{summary.get('total_value',0):.0f}元，累计盈亏{summary.get('total_pnl',0):+.0f}元({summary.get('total_pnl_pct',0):+.2f}%)，今日盈亏{summary.get('total_today_pnl',0):+.0f}元
【大盘温度】汪汪队16只宽基：{nt.get('resonance_text','')}，近5日{nt.get('sum5_yi',0):+.1f}亿
【持仓明细】
""" + "\n".join(prompt_rows)

    results = _run_multi_models(ai_models, prompt)
    return _pack_response("AI 持仓体检", "持仓体检报告", local_report, results, visual)


def analyze_chat_mode(ai_models, question: str, quote: dict, diagnosis: dict, portfolio: dict) -> dict:
    q_txt = (question or "").strip()
    if not q_txt:
        return {"mode": "local", "title": "AI 回复", "report": "请输入你想咨询的问题。", "results": []}

    pos_brief = ", ".join(
        f"{p['name']}(成本{p['cost']},现价{p['price']},浮盈{p['pnl_pct']:+.1f}%)"
        for p in (portfolio.get("items") or [])[:8]
    ) or "暂无持仓"

    prompt = f"""你是股票交易与风控助手。结合用户当前正在看的股票和持仓上下文，直接、务实、简洁回答用户问题（280字内，不承诺收益）：
【当前查看股票】{quote.get('name')}({quote.get('code')}) 现价{quote.get('price')}({quote.get('change_pct',0):+.2f}%)，趋势：{diagnosis.get('trend')}，生命线：{diagnosis.get('ma20')}，乖离率：{diagnosis.get('bias20')}%
【用户当前持仓】{pos_brief}
【用户提问】{q_txt}"""

    results = _run_multi_models(ai_models, prompt)
    if results:
        first_ok = next((r for r in results if r["ok"]), results[0])
        return {
            "mode": "multi_llm" if len(results) > 1 else "llm",
            "title": "AI 助手回复",
            "report": first_ok["report"],
            "results": results,
        }

    msg = f"收到你的问题：「{q_txt}」\n自由多轮问答需要至少启用一个大模型。请点击本栏右上角「模型设置」，添加 DeepSeek / Gemini / Kimi / 通义千问等模型并勾选启用，即可单模型或多模型同时对话！"
    return {
        "mode": "local",
        "title": "未配置大模型",
        "report": msg,
        "results": [{
            "id": "local",
            "name": "提示",
            "model": "",
            "ok": True,
            "report": msg,
            "error": "",
            "stance": "",
            "stance_tag": "neutral",
            "elapsed_ms": 0,
        }],
    }
