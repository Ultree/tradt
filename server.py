"""
A股右侧趋势看盘终端 — 本地 Web 服务（纯 Python 标准库）
运行：python3 server.py
访问：http://127.0.0.1:8765
"""

import json
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ai_analyst
import data_source
import hot_topics
import notifier
import storage
import strategy

HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8765"))
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

_SENT_SIGNALS = set()
_ALERT_EVENTS = []
_EVENTS_LOCK = threading.Lock()


def _record_event(kind: str, title: str, message: str):
    with _EVENTS_LOCK:
        _ALERT_EVENTS.insert(0, {
            "time": time.strftime("%H:%M:%S"),
            "kind": kind,
            "title": title,
            "message": message,
        })
        del _ALERT_EVENTS[30:]


def _monitor_once():
    """检查自定义价格预警 + 自选股最新交易日策略信号，满足条件时弹出 Mac 桌面通知"""
    if not storage.get_notify_enabled():
        return

    wl = storage.get_watchlist()
    alerts = [a for a in storage.get_alerts() if not a.get("triggered")]
    codes = list({item["code"] for item in wl} | {a["code"] for a in alerts})
    if not codes:
        return

    quotes = data_source.fetch_realtime_quotes(codes)

    # 1. 检查自定义价格预警
    for a in alerts:
        q = quotes.get(a["code"])
        if not q or not q.get("price"):
            continue
        p = q["price"]
        target = float(a["target_price"])
        hit = (a["direction"] == "above" and p >= target) or (a["direction"] == "below" and p <= target)
        if hit:
            storage.mark_alert_triggered(a["id"])
            dir_text = "突破" if a["direction"] == "above" else "跌破"
            name = q.get("name") or a.get("name") or a["code"]
            title = f"价格预警：{name} ({a['code']})"
            subtitle = f"现价 {p:.2f} 已{dir_text}目标价 {target:.2f}"
            msg = a.get("note") or f"涨跌幅 {q.get('change_pct', 0):+.2f}%，请及时查看K线"
            notifier.send_mac_notification(title, msg, subtitle=subtitle)
            _record_event("price", title, f"{subtitle} {msg}")

    # 2. 检查自选股最新K线是否触发策略信号（同一天同一信号仅提醒一次）
    today_str = time.strftime("%Y-%m-%d")
    for item in wl:
        c = item["code"]
        _, bars = data_source.fetch_daily_kline(c, limit=120)
        if not bars:
            continue
        q = quotes.get(c, {})
        if q.get("price", 0) > 0 and q.get("open", 0) > 0:
            qt_time = str(q.get("time", ""))
            if len(qt_time) >= 8 and qt_time[:8].isdigit():
                qt_date = f"{qt_time[:4]}-{qt_time[4:6]}-{qt_time[6:8]}"
                if bars[-1]["time"] == qt_date:
                    bars[-1]["close"] = q["price"]
                    bars[-1]["high"] = max(bars[-1]["high"], q["high"])
                    if q["low"] > 0:
                        bars[-1]["low"] = min(bars[-1]["low"], q["low"])
                    if q.get("volume", 0) > 0:
                        bars[-1]["volume"] = q["volume"]
        res = strategy.analyze_stock(bars, strategy_cfg=storage.get_active_strategy())
        sigs = res.get("signals") or []
        if not sigs:
            continue
        latest = sigs[-1]
        if latest["time"] == today_str:
            key = (c, latest["time"], latest["type"])
            if key not in _SENT_SIGNALS:
                _SENT_SIGNALS.add(key)
                name = q.get("name") or item.get("name") or c
                title = f"策略信号：{name} 触发「{latest['label']}」"
                subtitle = f"参考价 {latest['price']} ({latest['time']})"
                msg = latest.get("reason", "")
                notifier.send_mac_notification(title, msg, subtitle=subtitle)
                _record_event("signal", title, f"{subtitle} — {msg}")


def _monitor_loop():
    time.sleep(8)
    while True:
        try:
            _monitor_once()
        except Exception as e:
            print(f"[monitor] error: {e}")
        time.sleep(30)


def _build_portfolio_payload() -> dict:
    raw_list = storage.get_positions()
    codes = [p["code"] for p in raw_list]
    quotes = data_source.fetch_realtime_quotes(codes) if codes else {}

    items = []
    total_value = 0.0
    total_cost = 0.0
    total_today_pnl = 0.0

    for p in raw_list:
        c = p["code"]
        q = quotes.get(c, {})
        price = float(q.get("price") or p["cost"] or 0.0)
        prev_close = float(q.get("prev_close") or price)
        shares = float(p.get("shares") or 0.0)
        cost = float(p.get("cost") or 0.0)

        mkt_val = price * shares
        cost_val = cost * shares
        pnl = mkt_val - cost_val
        pnl_pct = (pnl / cost_val * 100.0) if cost_val > 0 else 0.0
        today_pnl = (price - prev_close) * shares

        total_value += mkt_val
        total_cost += cost_val
        total_today_pnl += today_pnl

        items.append({
            "code": c,
            "name": q.get("name") or p.get("name") or c,
            "shares": shares,
            "cost": cost,
            "price": round(price, 3),
            "change_pct": float(q.get("change_pct") or 0.0),
            "market_value": round(mkt_val, 2),
            "cost_value": round(cost_val, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            "today_pnl": round(today_pnl, 2),
            "note": p.get("note", ""),
        })

    for it in items:
        it["weight_pct"] = round((it["market_value"] / total_value * 100.0), 1) if total_value > 0 else 0.0

    total_pnl = total_value - total_cost
    total_pnl_pct = (total_pnl / total_cost * 100.0) if total_cost > 0 else 0.0

    return {
        "items": items,
        "summary": {
            "total_value": round(total_value, 2),
            "total_cost": round(total_cost, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round(total_pnl_pct, 2),
            "total_today_pnl": round(total_today_pnl, 2),
            "count": len(items),
        },
    }

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # 保持终端输出简洁
        pass

    def _send_json(self, payload, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="ignore")
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def _serve_static(self, rel_path: str):
        if rel_path in ("", "/"):
            rel_path = "index.html"
        rel_path = rel_path.lstrip("/")
        full_path = os.path.normpath(os.path.join(STATIC_DIR, rel_path))
        if not full_path.startswith(STATIC_DIR) or not os.path.isfile(full_path):
            self.send_error(404, "Not Found")
            return
        ext = os.path.splitext(full_path)[1].lower()
        ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
        with open(full_path, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(content)))
        if ext in (".html", ".css", ".js") and not rel_path.startswith("vendor/"):
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/health":
            return self._send_json({"ok": True})

        if path == "/api/search":
            q = (qs.get("q") or [""])[0]
            return self._send_json({"items": data_source.search_stocks(q)})

        if path == "/api/watchlist":
            wl = storage.get_watchlist()
            codes = [item["code"] for item in wl]
            quotes = data_source.fetch_realtime_quotes(codes)
            scan = (qs.get("scan") or ["0"])[0] == "1"

            enriched = []
            for item in wl:
                c = item["code"]
                q = quotes.get(c, {})
                entry = {
                    "code": c,
                    "name": q.get("name") or item.get("name") or c,
                    "price": q.get("price", 0.0),
                    "change_pct": q.get("change_pct", 0.0),
                    "change": q.get("change", 0.0),
                    "amount_yi": q.get("amount_yi", 0.0),
                    "turnover": q.get("turnover", 0.0),
                    "trend": "",
                    "trend_tag": "neutral",
                    "bias20": None,
                    "latest_signal": None,
                }
                if scan:
                    _, bars = data_source.fetch_daily_kline(c, limit=120)
                    if bars:
                        res = strategy.analyze_stock(bars, strategy_cfg=storage.get_active_strategy())
                        diag = res["diagnosis"]
                        entry["trend"] = diag.get("trend", "")
                        entry["trend_tag"] = diag.get("trend_tag", "neutral")
                        entry["bias20"] = diag.get("bias20")
                        entry["latest_signal"] = diag.get("latest_signal")
                enriched.append(entry)
            return self._send_json({"items": enriched})

        if path.startswith("/api/stock/"):
            code = data_source.normalize_code(path.split("/api/stock/", 1)[1])
            if not code:
                return self._send_json({"error": "无效股票代码"}, status=400)

            def _qf(key: str, default: float) -> float:
                try:
                    return float((qs.get(key) or [default])[0])
                except Exception:
                    return default

            strategy_id = (qs.get("strategy_id") or [""])[0]
            strat = dict(storage.get_strategy_by_id(strategy_id))
            if "vol_mult" in qs:
                strat["vol_mult"] = _qf("vol_mult", strat["vol_mult"])
            if "max_bias" in qs:
                strat["max_buy_bias"] = _qf("max_bias", strat["max_buy_bias"])
            if "reduce_bias" in qs:
                strat["reduce_bias"] = _qf("reduce_bias", strat["reduce_bias"])
            force = (qs.get("refresh") or ["0"])[0] == "1"
            period = (qs.get("period") or ["day"])[0]
            if period not in ("day", "week"):
                period = "day"

            quotes = data_source.fetch_realtime_quotes([code])
            quote = quotes.get(code, {"code": code, "name": code, "price": 0.0, "change_pct": 0.0})
            k_name, bars = data_source.fetch_daily_kline(code, limit=320, force_refresh=force, period=period)

            if k_name and (not quote.get("name") or quote.get("name") == code):
                quote["name"] = k_name

            # 日K盘中最新实时价同步更新最后一根K线
            if period == "day" and bars and quote.get("price", 0) > 0 and quote.get("open", 0) > 0:
                qt_time = str(quote.get("time", ""))
                if len(qt_time) >= 8 and qt_time[:8].isdigit():
                    qt_date = f"{qt_time[:4]}-{qt_time[4:6]}-{qt_time[6:8]}"
                    if bars[-1]["time"] == qt_date:
                        bars[-1]["close"] = quote["price"]
                        bars[-1]["high"] = max(bars[-1]["high"], quote["high"])
                        bars[-1]["low"] = min(bars[-1]["low"], quote["low"]) if quote["low"] > 0 else bars[-1]["low"]
                        if quote.get("volume", 0) > 0:
                            bars[-1]["volume"] = quote["volume"]
                    elif qt_date > bars[-1]["time"]:
                        bars.append({
                            "time": qt_date,
                            "open": quote["open"],
                            "close": quote["price"],
                            "high": quote["high"],
                            "low": quote["low"],
                            "volume": quote.get("volume", 0),
                            "amount": quote.get("amount_yi", 0) * 1e8,
                            "change_pct": quote.get("change_pct", 0),
                            "turnover": quote.get("turnover", 0),
                        })

            analysis = strategy.analyze_stock(bars, strategy_cfg=strat)
            user_trades = storage.get_trades(code)

            return self._send_json({
                "quote": quote,
                "strategy": strat,
                "position": storage.get_position(code),
                "bars": bars,
                "indicators": analysis["indicators"],
                "signals": analysis["signals"],
                "backtest": analysis["backtest"],
                "diagnosis": analysis["diagnosis"],
                "user_trades": user_trades,
            })

        if path == "/api/positions":
            return self._send_json(_build_portfolio_payload())

        if path == "/api/strategies":
            return self._send_json({
                "active_id": storage.get_active_strategy_id(),
                "items": storage.get_strategies(),
            })

        if path == "/api/trades":
            code = data_source.normalize_code((qs.get("code") or [""])[0])
            return self._send_json({"items": storage.get_trades(code)})

        if path.startswith("/api/fundflow/"):
            code = data_source.normalize_code(path.split("/api/fundflow/", 1)[1])
            if not code:
                return self._send_json({"error": "无效股票代码"}, status=400)
            force = (qs.get("refresh") or ["0"])[0] == "1"
            return self._send_json(data_source.fetch_stock_fund_flow(code, limit=30, force_refresh=force))

        if path == "/api/sector_flow":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            try:
                days = int((qs.get("days") or ["1"])[0])
            except Exception:
                days = 1
            return self._send_json(data_source.fetch_sector_fund_flow(days=days, force_refresh=force))

        if path == "/api/national_team":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            return self._send_json(data_source.fetch_national_team_overview(force_refresh=force))

        if path == "/api/global_indices":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            return self._send_json(data_source.fetch_global_indices(force_refresh=force))

        if path == "/api/hot_topics":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            try:
                days = int((qs.get("days") or ["1"])[0])
            except Exception:
                days = 1
            return self._send_json(hot_topics.get_hot_topics_overview(days=days, force_refresh=force))

        if path == "/api/hot_topics/detail":
            topic = (qs.get("topic") or [""])[0].strip()
            force = (qs.get("refresh") or ["0"])[0] == "1"
            try:
                days = int((qs.get("days") or ["1"])[0])
            except Exception:
                days = 1
            if not topic:
                return self._send_json({"error": "请指定热点主题"}, status=400)
            return self._send_json(
                hot_topics.get_topic_detail(
                    topic,
                    days=days,
                    force_refresh=force,
                    watchlist=storage.get_watchlist(),
                    positions=storage.get_positions(),
                    ai_models=storage.get_ai_models(),
                )
            )

        if path == "/api/hot_topics/related":
            force = (qs.get("refresh") or ["0"])[0] == "1"
            try:
                days = int((qs.get("days") or ["3"])[0])
            except Exception:
                days = 3
            return self._send_json(
                hot_topics.get_related_events(
                    watchlist=storage.get_watchlist(),
                    positions=storage.get_positions(),
                    days=days,
                    force_refresh=force,
                )
            )

        if path.startswith("/api/intraday/"):
            code = data_source.normalize_code(path.split("/api/intraday/", 1)[1])
            if not code:
                return self._send_json({"error": "无效股票代码"}, status=400)
            return self._send_json(data_source.fetch_intraday_minute(code))

        if path.startswith("/api/news/"):
            code = data_source.normalize_code(path.split("/api/news/", 1)[1])
            if not code:
                return self._send_json({"items": [], "announcements": []})
            return self._send_json({
                "items": data_source.fetch_stock_news(code, limit=10),
                "announcements": data_source.fetch_stock_announcements(code, limit=10),
            })

        if path == "/api/ai/models":
            return self._send_json({"items": storage.get_ai_models_public()})

        if path == "/api/ai/config":
            cfg = storage.get_ai_config()
            k = cfg.get("api_key", "")
            masked = (f"****{k[-4:]}" if len(k) > 4 else ("****" if k else ""))
            return self._send_json({
                "base_url": cfg["base_url"],
                "model": cfg["model"],
                "has_key": bool(k),
                "api_key_masked": masked,
            })

        if path == "/api/alerts":
            with _EVENTS_LOCK:
                events = list(_ALERT_EVENTS)
            return self._send_json({
                "notify_enabled": storage.get_notify_enabled(),
                "alerts": storage.get_alerts(),
                "events": events,
            })

        return self._serve_static(path)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json()

        if path == "/api/watchlist":
            code = data_source.normalize_code(body.get("code", ""))
            name = str(body.get("name", "")).strip()
            if not code:
                return self._send_json({"error": "请输入有效的6位A股代码"}, status=400)
            if not name:
                q = data_source.fetch_realtime_quotes([code]).get(code, {})
                name = q.get("name", code)
            wl = storage.add_to_watchlist(code, name)
            return self._send_json({"items": wl})

        if path == "/api/trades":
            code = data_source.normalize_code(body.get("code", ""))
            date_str = str(body.get("time", "")).strip()
            action = str(body.get("action", "buy")).strip().lower()
            price = body.get("price")
            shares = body.get("shares", 0)
            note = body.get("note", "")
            if not code or not date_str or action not in ("buy", "sell") or not price:
                return self._send_json({"error": "请填写完整的日期、方向和成交价"}, status=400)
            item = storage.add_trade(code, date_str, action, float(price), float(shares or 0), note)
            return self._send_json({"item": item})

        if path == "/api/alerts":
            code = data_source.normalize_code(body.get("code", ""))
            name = str(body.get("name", "")).strip()
            direction = str(body.get("direction", "below")).strip().lower()
            target_price = body.get("target_price")
            note = str(body.get("note", "")).strip()
            if not code or direction not in ("above", "below") or not target_price:
                return self._send_json({"error": "请填写完整的股票代码、方向和目标价"}, status=400)
            item = storage.add_alert(code, name, direction, float(target_price), note)
            return self._send_json({"item": item})

        if path == "/api/alerts/settings":
            enabled = bool(body.get("notify_enabled", True))
            val = storage.set_notify_enabled(enabled)
            return self._send_json({"notify_enabled": val})

        if path == "/api/alerts/test":
            ok = notifier.send_mac_notification(
                title="Tradt",
                subtitle="Mac 桌面弹窗测试成功",
                message="当自选股触发建仓/清仓信号或达到目标价格时，将在这里第一时间提醒你。",
            )
            _record_event("test", "测试弹窗", "已触发 Mac 桌面原生通知")
            return self._send_json({"ok": ok})

        if path == "/api/strategies":
            item = storage.add_strategy(body, activate=bool(body.get("activate", True)))
            return self._send_json({
                "item": item,
                "active_id": storage.get_active_strategy_id(),
                "items": storage.get_strategies(),
            })

        if path == "/api/strategies/active":
            sid = str(body.get("id", "")).strip()
            active_id = storage.set_active_strategy_id(sid)
            return self._send_json({"active_id": active_id})

        if path == "/api/strategies/test_code":
            code = data_source.normalize_code(body.get("symbol", "300394")) or "300394"
            code_str = str(body.get("code", ""))
            _, bars = data_source.fetch_daily_kline(code, limit=260)
            sigs, err = strategy._run_custom_code_strategy(bars, code_str)
            if err:
                return self._send_json({"ok": False, "error": err, "count": 0})
            return self._send_json({"ok": True, "count": len(sigs), "latest": sigs[-1] if sigs else None})

        if path == "/api/ai/models":
            item = storage.add_ai_model(body)
            return self._send_json({"ok": True, "item_id": item["id"], "items": storage.get_ai_models_public()})

        if path == "/api/ai/config":
            cfg = storage.set_ai_config(
                body.get("base_url", ""),
                body.get("api_key", ""),
                body.get("model", ""),
            )
            return self._send_json({"ok": True, "model": cfg["model"], "has_key": bool(cfg["api_key"])})

        if path == "/api/feedback":
            content = str(body.get("content", "")).strip()
            contact = str(body.get("contact", "")).strip()
            symbol = str(body.get("symbol", "")).strip()
            if not content:
                return self._send_json({"error": "请输入反馈内容"}, status=400)
            # 1. 本地备份留存
            try:
                os.makedirs(storage.DATA_DIR, exist_ok=True)
                with open(os.path.join(storage.DATA_DIR, "feedbacks.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "content": content,
                        "contact": contact,
                        "symbol": symbol,
                    }, ensure_ascii=False) + "\n")
            except Exception:
                pass
            # 2. 可选远程转发（通过环境变量 TRADT_FEEDBACK_ENDPOINT 配置，不在开源代码中硬编码个人邮箱）
            delivered = False
            endpoint = os.environ.get("TRADT_FEEDBACK_ENDPOINT", "").strip()
            if endpoint:
                try:
                    payload = json.dumps({
                        "_subject": "Tradt 用户问题反馈",
                        "反馈内容": content,
                        "联系方式": contact or "未填写",
                        "当前标的": symbol or "--",
                        "版本": "Tradt v2.0.0",
                    }).encode("utf-8")
                    req = urllib.request.Request(
                        endpoint,
                        data=payload,
                        headers={
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                            "User-Agent": "Mozilla/5.0",
                        },
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=8, context=ssl.create_default_context()) as resp:
                        delivered = resp.status == 200
                except Exception as e:
                    print(f"[feedback] remote forward note: {e}")
            return self._send_json({"ok": True, "delivered": delivered})

        if path == "/api/positions":
            code = data_source.normalize_code(body.get("code", ""))
            name = str(body.get("name", "")).strip()
            shares = body.get("shares")
            cost = body.get("cost")
            note = str(body.get("note", "")).strip()
            if not code or not shares or not cost:
                return self._send_json({"error": "请填写完整的股票代码、持仓股数与成本价"}, status=400)
            if not name:
                q = data_source.fetch_realtime_quotes([code]).get(code, {})
                name = q.get("name", code)
            storage.upsert_position(code, name, float(shares), float(cost), note)
            return self._send_json(_build_portfolio_payload())

        if path == "/api/ai/analyze":
            mode = str(body.get("mode", "stock")).strip().lower()
            ai_models = storage.get_ai_models()
            req_mids = body.get("model_ids")
            if isinstance(req_mids, list) and req_mids:
                ai_models = [m for m in ai_models if m.get("id") in req_mids]
            elif body.get("model_id"):
                mid = str(body.get("model_id")).strip()
                if mid and mid != "ALL":
                    ai_models = [m for m in ai_models if m.get("id") == mid]

            if mode == "market":
                indices = data_source.fetch_realtime_quotes(["sh000001", "399001", "399006", "sh000688"])
                sec_1d = data_source.fetch_sector_fund_flow(days=1, force_refresh=False)
                sec_3d = data_source.fetch_sector_fund_flow(days=3, force_refresh=False)
                nt = data_source.fetch_national_team_overview(force_refresh=False)
                return self._send_json(ai_analyst.analyze_market_mode(ai_models, indices, sec_1d, sec_3d, nt))

            if mode == "portfolio":
                pf = _build_portfolio_payload()
                details = []
                active_strat = storage.get_active_strategy()
                for p in pf["items"]:
                    _, bars = data_source.fetch_daily_kline(p["code"], limit=120)
                    ana = strategy.analyze_stock(bars, strategy_cfg=active_strat)
                    details.append({"pos": p, "diag": ana["diagnosis"]})
                nt = data_source.fetch_national_team_overview(force_refresh=False)
                return self._send_json(ai_analyst.analyze_portfolio_mode(ai_models, pf, details, nt))

            if mode == "chat":
                code = data_source.normalize_code(body.get("code", "300394")) or "300394"
                question = str(body.get("question", "")).strip()
                quotes = data_source.fetch_realtime_quotes([code])
                quote = quotes.get(code, {"code": code, "name": code, "price": 0.0, "change_pct": 0.0})
                _, bars = data_source.fetch_daily_kline(code, limit=120)
                ana = strategy.analyze_stock(bars, strategy_cfg=storage.get_active_strategy())
                pf = _build_portfolio_payload()
                return self._send_json(ai_analyst.analyze_chat_mode(ai_models, question, quote, ana["diagnosis"], pf))

            # default: stock
            code = data_source.normalize_code(body.get("code", ""))
            if not code:
                return self._send_json({"error": "无效股票代码"}, status=400)
            quotes = data_source.fetch_realtime_quotes([code])
            quote = quotes.get(code, {"code": code, "name": code, "price": 0.0, "change_pct": 0.0})
            _, bars = data_source.fetch_daily_kline(code, limit=160)
            analysis = strategy.analyze_stock(bars, strategy_cfg=storage.get_active_strategy())
            ff = data_source.fetch_stock_fund_flow(code, limit=20)
            nt = data_source.fetch_national_team_overview(force_refresh=False)
            news = data_source.fetch_stock_news(code, limit=6)
            return self._send_json(ai_analyst.analyze_stock_mode(ai_models, quote, analysis["diagnosis"], ff, nt, news))

        return self._send_json({"error": "Not Found"}, status=404)

    def do_PUT(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json()

        if path.startswith("/api/ai/models/"):
            mid = path.split("/api/ai/models/", 1)[1].strip()
            storage.update_ai_model(mid, body)
            return self._send_json({"ok": True, "items": storage.get_ai_models_public()})

        if path.startswith("/api/strategies/"):
            sid = path.split("/api/strategies/", 1)[1].strip()
            item = storage.update_strategy(sid, body)
            return self._send_json({
                "item": item,
                "active_id": storage.get_active_strategy_id(),
                "items": storage.get_strategies(),
            })

        return self._send_json({"error": "Not Found"}, status=404)

    def do_DELETE(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path.startswith("/api/watchlist/"):
            code = data_source.normalize_code(path.split("/api/watchlist/", 1)[1])
            wl = storage.remove_from_watchlist(code)
            return self._send_json({"items": wl})

        if path.startswith("/api/positions/"):
            code = data_source.normalize_code(path.split("/api/positions/", 1)[1])
            storage.delete_position(code)
            return self._send_json(_build_portfolio_payload())

        if path.startswith("/api/trades/"):
            tid = path.split("/api/trades/", 1)[1].strip()
            ok = storage.delete_trade(tid)
            return self._send_json({"ok": ok})

        if path.startswith("/api/alerts/"):
            aid = path.split("/api/alerts/", 1)[1].strip()
            ok = storage.delete_alert(aid)
            return self._send_json({"ok": ok})

        if path.startswith("/api/ai/models/"):
            mid = path.split("/api/ai/models/", 1)[1].strip()
            ok = storage.delete_ai_model(mid)
            return self._send_json({"ok": ok, "items": storage.get_ai_models_public()})

        if path.startswith("/api/strategies/"):
            sid = path.split("/api/strategies/", 1)[1].strip()
            ok = storage.delete_strategy(sid)
            if not ok:
                return self._send_json({"error": "至少需保留 1 个策略"}, status=400)
            return self._send_json({
                "ok": True,
                "active_id": storage.get_active_strategy_id(),
                "items": storage.get_strategies(),
            })

        return self._send_json({"error": "Not Found"}, status=404)


def main():
    t = threading.Thread(target=_monitor_loop, daemon=True)
    t.start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"A股右侧趋势看盘终端已启动: http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
