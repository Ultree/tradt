"""
本地 JSON 持久化存储：自选股列表 + 个人真实交易记录
"""

import json
import os
import time
from typing import Dict, List

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("TRADT_DATA_DIR") or os.path.join(BASE_DIR, "data")
DATA_FILE = os.path.join(DATA_DIR, "user_data.json")

DEFAULT_STRATEGIES = [
    {
        "id": "strat_1",
        "name": "策略一：20日线右侧趋势",
        "template": "ma_trend",
        "ma_life": 20,
        "ma_fast": 10,
        "vol_mult": 1.2,
        "max_buy_bias": 12.0,
        "reduce_bias": 22.0,
        "require_macd": True,
        "cooldown": 5,
        "note": "放量站上20日生命线+MACD多头建仓，缩量回踩低吸，乖离过大减仓，跌破生命线清仓",
    }
]

DEFAULT_DATA = {
    "watchlist": [
        {"code": "300394", "name": "天孚通信"},
        {"code": "603986", "name": "兆易创新"},
        {"code": "688825", "name": "长鑫科技"},
        {"code": "512480", "name": "半导体ETF"},
        {"code": "515880", "name": "通信ETF"},
        {"code": "510300", "name": "沪深300ETF"},
    ],
    "trades": [],
    "positions": [],
    "alerts": [],
    "notify_enabled": True,
    "strategies": DEFAULT_STRATEGIES,
    "active_strategy_id": "strat_1",
}


def _load() -> dict:
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(DATA_FILE):
        _save(DEFAULT_DATA)
        return json.loads(json.dumps(DEFAULT_DATA))
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "watchlist" not in data:
            data["watchlist"] = DEFAULT_DATA["watchlist"]
        if "trades" not in data:
            data["trades"] = []
        if "positions" not in data:
            data["positions"] = []
        if "alerts" not in data:
            data["alerts"] = []
        if "notify_enabled" not in data:
            data["notify_enabled"] = True
        if not data.get("strategies"):
            data["strategies"] = json.loads(json.dumps(DEFAULT_STRATEGIES))
        if not data.get("active_strategy_id"):
            data["active_strategy_id"] = data["strategies"][0]["id"]
        return data
    except Exception:
        return json.loads(json.dumps(DEFAULT_DATA))


def _save(data: dict) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_watchlist() -> List[Dict[str, str]]:
    return _load()["watchlist"]


def add_to_watchlist(code: str, name: str) -> List[Dict[str, str]]:
    data = _load()
    wl = data["watchlist"]
    for item in wl:
        if item["code"] == code:
            if name and not item.get("name"):
                item["name"] = name
                _save(data)
            return wl
    wl.insert(0, {"code": code, "name": name or code})
    _save(data)
    return wl


def remove_from_watchlist(code: str) -> List[Dict[str, str]]:
    data = _load()
    data["watchlist"] = [x for x in data["watchlist"] if x["code"] != code]
    _save(data)
    return data["watchlist"]


def get_trades(code: str = "") -> List[dict]:
    trades = _load()["trades"]
    if code:
        trades = [t for t in trades if t.get("code") == code]
    trades.sort(key=lambda x: x.get("time", ""), reverse=True)
    return trades


def add_trade(code: str, date_str: str, action: str, price: float, shares: float = 0, note: str = "") -> dict:
    data = _load()
    item = {
        "id": str(int(time.time() * 1000)),
        "code": code,
        "time": date_str,
        "action": action,  # "buy" or "sell"
        "price": round(float(price), 3),
        "shares": float(shares) if shares else 0,
        "note": (note or "").strip(),
    }
    data["trades"].append(item)
    _save(data)
    return item


def delete_trade(trade_id: str) -> bool:
    data = _load()
    before = len(data["trades"])
    data["trades"] = [t for t in data["trades"] if t.get("id") != trade_id]
    _save(data)
    return len(data["trades"]) < before


def get_notify_enabled() -> bool:
    return bool(_load().get("notify_enabled", True))


def set_notify_enabled(enabled: bool) -> bool:
    data = _load()
    data["notify_enabled"] = bool(enabled)
    _save(data)
    return data["notify_enabled"]


def get_alerts() -> List[dict]:
    alerts = _load().get("alerts", [])
    alerts.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return alerts


def add_alert(code: str, name: str, direction: str, target_price: float, note: str = "") -> dict:
    data = _load()
    item = {
        "id": str(int(time.time() * 1000)),
        "code": code,
        "name": name or code,
        "direction": direction,  # "above" or "below"
        "target_price": round(float(target_price), 3),
        "note": (note or "").strip(),
        "triggered": False,
        "triggered_at": "",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    data["alerts"].append(item)
    _save(data)
    return item


def mark_alert_triggered(alert_id: str) -> None:
    data = _load()
    for a in data.get("alerts", []):
        if a.get("id") == alert_id:
            a["triggered"] = True
            a["triggered_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            break
    _save(data)


def delete_alert(alert_id: str) -> bool:
    data = _load()
    before = len(data.get("alerts", []))
    data["alerts"] = [a for a in data.get("alerts", []) if a.get("id") != alert_id]
    _save(data)
    return len(data["alerts"]) < before


def get_strategies() -> List[dict]:
    return _load()["strategies"]


def get_active_strategy_id() -> str:
    data = _load()
    active_id = data.get("active_strategy_id", "")
    ids = [s["id"] for s in data["strategies"]]
    return active_id if active_id in ids else ids[0]


def get_active_strategy() -> dict:
    data = _load()
    active_id = get_active_strategy_id()
    for s in data["strategies"]:
        if s["id"] == active_id:
            return s
    return data["strategies"][0]


def get_strategy_by_id(sid: str) -> dict:
    if not sid:
        return get_active_strategy()
    for s in get_strategies():
        if s["id"] == sid:
            return s
    return get_active_strategy()


def set_active_strategy_id(sid: str) -> str:
    data = _load()
    for s in data["strategies"]:
        if s["id"] == sid:
            data["active_strategy_id"] = sid
            _save(data)
            return sid
    return data["active_strategy_id"]


def _sanitize_strategy(cfg: dict, existing_id: str = "") -> dict:
    tpl = str(cfg.get("template", "ma_trend")).strip()
    if tpl not in ("ma_trend", "dual_ma", "oversold", "custom_code"):
        tpl = "ma_trend"
    return {
        "id": existing_id or f"strat_{int(time.time() * 1000)}",
        "name": str(cfg.get("name", "")).strip() or "未命名策略",
        "template": tpl,
        "ma_life": max(5, min(120, int(cfg.get("ma_life", 20) or 20))),
        "ma_fast": max(3, min(60, int(cfg.get("ma_fast", 10) or 10))),
        "vol_mult": max(0.3, min(5.0, float(cfg.get("vol_mult", 1.2) or 1.2))),
        "max_buy_bias": max(2.0, min(50.0, float(cfg.get("max_buy_bias", 12.0) or 12.0))),
        "reduce_bias": max(5.0, min(80.0, float(cfg.get("reduce_bias", 22.0) or 22.0))),
        "require_macd": bool(cfg.get("require_macd", True)),
        "cooldown": max(1, min(30, int(cfg.get("cooldown", 5) or 5))),
        "note": str(cfg.get("note", "")).strip(),
        "code": str(cfg.get("code", "")),
    }


def add_strategy(cfg: dict, activate: bool = True) -> dict:
    data = _load()
    item = _sanitize_strategy(cfg)
    data["strategies"].append(item)
    if activate:
        data["active_strategy_id"] = item["id"]
    _save(data)
    return item


def update_strategy(sid: str, cfg: dict) -> dict:
    data = _load()
    updated = None
    for idx, s in enumerate(data["strategies"]):
        if s["id"] == sid:
            updated = _sanitize_strategy(cfg, existing_id=sid)
            data["strategies"][idx] = updated
            break
    if updated:
        _save(data)
    return updated or get_active_strategy()


def delete_strategy(sid: str) -> bool:
    data = _load()
    if len(data["strategies"]) <= 1:
        return False
    before = len(data["strategies"])
    data["strategies"] = [s for s in data["strategies"] if s["id"] != sid]
    if len(data["strategies"]) < before:
        if data.get("active_strategy_id") == sid:
            data["active_strategy_id"] = data["strategies"][0]["id"]
        _save(data)
        return True
    return False


def get_ai_config() -> dict:
    data = _load()
    cfg = data.get("ai_config") or {}
    return {
        "base_url": str(cfg.get("base_url", "https://api.deepseek.com/v1")).strip(),
        "api_key": str(cfg.get("api_key", "")).strip(),
        "model": str(cfg.get("model", "deepseek-chat")).strip(),
    }


def set_ai_config(base_url: str, api_key: str, model: str) -> dict:
    data = _load()
    cur = get_ai_config()
    new_key = api_key.strip() if api_key and not api_key.startswith("****") else cur.get("api_key", "")
    data["ai_config"] = {
        "base_url": (base_url or cur["base_url"]).strip(),
        "api_key": new_key,
        "model": (model or cur["model"]).strip(),
    }
    _save(data)
    return data["ai_config"]


def _ensure_ai_models(data: dict) -> List[dict]:
    models = data.get("ai_models")
    if isinstance(models, list):
        return models
    models = []
    # 自动迁移旧版单模型配置
    legacy = data.get("ai_config") or {}
    if str(legacy.get("api_key", "")).strip():
        models.append({
            "id": "model_legacy",
            "name": str(legacy.get("model") or "默认模型").strip(),
            "base_url": str(legacy.get("base_url") or "https://api.deepseek.com/v1").strip(),
            "model": str(legacy.get("model") or "deepseek-chat").strip(),
            "api_key": str(legacy.get("api_key") or "").strip(),
            "enabled": True,
        })
        data["ai_models"] = models
        _save(data)
    return models


def get_ai_models() -> List[dict]:
    data = _load()
    return _ensure_ai_models(data)


def get_ai_models_public() -> List[dict]:
    res = []
    for m in get_ai_models():
        key = str(m.get("api_key") or "").strip()
        masked = ("****" + key[-4:]) if len(key) >= 4 else ("****" if key else "")
        res.append({
            "id": m["id"],
            "name": m.get("name") or m.get("model") or "未命名模型",
            "base_url": m.get("base_url") or "",
            "model": m.get("model") or "",
            "api_key_masked": masked,
            "has_key": bool(key),
            "enabled": bool(m.get("enabled", True)),
        })
    return res


def add_ai_model(cfg: dict) -> dict:
    data = _load()
    models = _ensure_ai_models(data)
    model_name = str(cfg.get("model") or "").strip() or "deepseek-chat"
    item = {
        "id": f"m_{int(time.time() * 1000)}",
        "name": str(cfg.get("name") or "").strip() or model_name,
        "base_url": str(cfg.get("base_url") or "https://api.deepseek.com/v1").strip(),
        "model": model_name,
        "api_key": str(cfg.get("api_key") or "").strip(),
        "enabled": bool(cfg.get("enabled", True)),
    }
    models.append(item)
    data["ai_models"] = models
    _save(data)
    return item


def update_ai_model(mid: str, cfg: dict) -> dict:
    data = _load()
    models = _ensure_ai_models(data)
    updated = None
    for idx, m in enumerate(models):
        if m.get("id") == mid:
            raw_key = str(cfg.get("api_key", "")).strip()
            keep_key = m.get("api_key", "")
            new_key = keep_key if (not raw_key or raw_key.startswith("****")) else raw_key
            model_name = str(cfg.get("model", m.get("model", ""))).strip() or m.get("model", "")
            updated = {
                "id": mid,
                "name": str(cfg.get("name", m.get("name", ""))).strip() or model_name,
                "base_url": str(cfg.get("base_url", m.get("base_url", ""))).strip() or m.get("base_url", ""),
                "model": model_name,
                "api_key": new_key,
                "enabled": bool(cfg.get("enabled", m.get("enabled", True))),
            }
            models[idx] = updated
            break
    if updated:
        data["ai_models"] = models
        _save(data)
    return updated or {}


def delete_ai_model(mid: str) -> bool:
    data = _load()
    models = _ensure_ai_models(data)
    before = len(models)
    data["ai_models"] = [m for m in models if m.get("id") != mid]
    if len(data["ai_models"]) < before:
        _save(data)
        return True
    return False


def get_positions() -> List[dict]:
    return _load().get("positions", [])


def get_position(code: str) -> dict:
    for p in get_positions():
        if p.get("code") == code:
            return p
    return {}


def upsert_position(code: str, name: str, shares: float, cost: float, note: str = "") -> dict:
    data = _load()
    positions = data.get("positions", [])
    item = {
        "code": code,
        "name": (name or code).strip(),
        "shares": round(float(shares), 2),
        "cost": round(float(cost), 3),
        "note": (note or "").strip(),
        "updated_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    replaced = False
    for i, p in enumerate(positions):
        if p.get("code") == code:
            positions[i] = item
            replaced = True
            break
    if not replaced:
        positions.insert(0, item)
    data["positions"] = positions
    _save(data)
    return item


def delete_position(code: str) -> bool:
    data = _load()
    before = len(data.get("positions", []))
    data["positions"] = [p for p in data.get("positions", []) if p.get("code") != code]
    _save(data)
    return len(data["positions"]) < before
