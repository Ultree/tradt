"""
A股多策略引擎 + 简易历史回测 + 结构化盘面诊断
支持模板：
- ma_trend : 均线右侧趋势（策略一默认）
- dual_ma  : 双均线金叉死叉
- oversold : 布林下轨超跌反弹
"""

import math
from typing import Dict, List, Optional


def _sma(values: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    window_sum = 0.0
    for i, v in enumerate(values):
        window_sum += v
        if i >= period:
            window_sum -= values[i - period]
        if i >= period - 1:
            out.append(round(window_sum / period, 4))
        else:
            out.append(None)
    return out


def _std(values: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i < period - 1:
            out.append(None)
            continue
        win = values[i - period + 1 : i + 1]
        mean = sum(win) / period
        var = sum((x - mean) ** 2 for x in win) / period
        out.append(math.sqrt(var))
    return out


def _ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi(values: List[float], period: int = 14) -> List[Optional[float]]:
    n = len(values)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out
    gains, losses = [], []
    for i in range(1, n):
        diff = values[i] - values[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
        if i >= period:
            avg_g = sum(gains[-period:]) / period
            avg_l = sum(losses[-period:]) / period
            if avg_l == 0:
                out[i] = 100.0
            else:
                rs = avg_g / avg_l
                out[i] = round(100.0 - 100.0 / (1.0 + rs), 2)
    return out


def _run_custom_code_strategy(bars: List[dict], code_str: str) -> tuple:
    """运行用户导入的 Python 自定义策略代码，返回 (signals, error_msg)"""
    n = len(bars)
    C = [b["close"] for b in bars]
    O = [b["open"] for b in bars]
    H = [b["high"] for b in bars]
    L = [b["low"] for b in bars]
    V = [b["volume"] for b in bars]

    def MA(period: int, series=None):
        return _sma(series if series is not None else C, int(period))

    def EMA(period: int, series=None):
        return _ema(series if series is not None else C, int(period))

    def RSI(period: int = 14):
        return _rsi(C, int(period))

    def MACD(fast: int = 12, slow: int = 26, sig: int = 9):
        e1 = _ema(C, fast)
        e2 = _ema(C, slow)
        dif = [a - b for a, b in zip(e1, e2)]
        dea = _ema(dif, sig)
        hist = [(a - b) * 2.0 for a, b in zip(dif, dea)]
        return dif, dea, hist

    def CROSS(a, b):
        res = [False] * n
        for idx in range(1, n):
            if a[idx] is None or b[idx] is None or a[idx - 1] is None or b[idx - 1] is None:
                continue
            res[idx] = (a[idx - 1] <= b[idx - 1]) and (a[idx] > b[idx])
        return res

    label_map = {"buy1": "建仓", "buy2": "低吸", "sell1": "减仓", "sell2": "清仓"}
    signals: List[dict] = []

    def emit(idx: int, sig_type: str, reason: str = ""):
        if not isinstance(idx, int) or idx < 0 or idx >= n:
            return
        st = sig_type if sig_type in label_map else "buy1"
        signals.append({
            "index": idx,
            "time": bars[idx]["time"],
            "type": st,
            "label": label_map[st],
            "price": round(C[idx], 2),
            "reason": str(reason or "自定义代码信号"),
        })

    safe_builtins = {
        "range": range, "len": len, "min": min, "max": max, "abs": abs,
        "round": round, "sum": sum, "enumerate": enumerate, "zip": zip,
        "float": float, "int": int, "bool": bool, "str": str, "list": list,
        "dict": dict, "tuple": tuple, "True": True, "False": False, "None": None,
    }
    env = {
        "__builtins__": safe_builtins,
        "math": math,
        "bars": bars,
        "n": n,
        "C": C, "O": O, "H": H, "L": L, "V": V,
        "MA": MA, "EMA": EMA, "RSI": RSI, "MACD": MACD, "CROSS": CROSS,
        "emit": emit,
    }

    try:
        exec(compile(code_str or "", "<custom_strategy>", "exec"), env, env)
        if callable(env.get("generate_signals")):
            env["generate_signals"](bars, emit)
        signals.sort(key=lambda x: x["index"])
        return signals, ""
    except Exception as e:
        return [], f"自定义策略代码执行报错：{e}"


def analyze_stock(
    bars: List[dict],
    vol_mult: float = 1.2,
    max_buy_bias: float = 12.0,
    reduce_bias: float = 22.0,
    cooldown: int = 5,
    strategy_cfg: Optional[dict] = None,
) -> dict:
    """按指定策略配置计算均线、MACD、买卖点、回测绩效和盘面诊断"""
    n = len(bars)
    cfg = strategy_cfg or {}
    template = cfg.get("template", "ma_trend")
    strat_name = cfg.get("name", "策略一：20日线右侧趋势")
    ma_life_p = int(cfg.get("ma_life", 20) or 20)
    ma_fast_p = int(cfg.get("ma_fast", 10) or 10)
    vol_mult = float(cfg.get("vol_mult", vol_mult) if "vol_mult" in cfg else vol_mult)
    max_buy_bias = float(cfg.get("max_buy_bias", max_buy_bias) if "max_buy_bias" in cfg else max_buy_bias)
    reduce_bias = float(cfg.get("reduce_bias", reduce_bias) if "reduce_bias" in cfg else reduce_bias)
    require_macd = bool(cfg.get("require_macd", True))
    cooldown = int(cfg.get("cooldown", cooldown) or cooldown)

    if n == 0:
        return {
            "indicators": {},
            "signals": [],
            "backtest": {},
            "diagnosis": {"status": "无数据", "summary": "暂未获取到K线数据"},
        }

    closes = [b["close"] for b in bars]
    opens = [b["open"] for b in bars]
    highs = [b["high"] for b in bars]
    lows = [b["low"] for b in bars]
    vols = [b["volume"] for b in bars]

    ma5 = _sma(closes, 5)
    ma10 = _sma(closes, 10)
    ma20 = _sma(closes, 20)
    ma60 = _sma(closes, 60)

    ma_life = _sma(closes, ma_life_p)
    ma_fast = _sma(closes, ma_fast_p)
    std_life = _std(closes, ma_life_p) if template == "oversold" else [None] * n
    vol_ma5 = _sma(vols, 5)

    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)
    dif = [round(a - b, 4) for a, b in zip(ema12, ema26)]
    dea = [round(x, 4) for x in _ema(dif, 9)]
    macd_hist = [round((a - b) * 2.0, 4) for a, b in zip(dif, dea)]

    signals: List[dict] = []
    code_error = ""

    if template == "custom_code":
        signals, code_error = _run_custom_code_strategy(bars, cfg.get("code", ""))
    else:
        last_b1 = -999
        last_b2 = -999
        last_s1 = -999
        last_s2 = -999

        for i in range(1, n):
            ml, mf = ma_life[i], ma_fast[i]
            prev_ml, prev_mf = ma_life[i - 1], ma_fast[i - 1]
            vm5 = vol_ma5[i]
            m5 = ma5[i]
            if ml is None or prev_ml is None or vm5 is None or mf is None or prev_mf is None or m5 is None:
                continue

            c, o, h, l, v = closes[i], opens[i], highs[i], lows[i], vols[i]
            prev_c, prev_v = closes[i - 1], vols[i - 1]

            macd_ok = (dif[i] >= dea[i]) if require_macd else True
            vol_up = v > vm5 * vol_mult
            bias = (c - ml) / ml * 100.0 if ml > 0 else 0.0
            rng = h - l
            up_shad = ((h - max(c, o)) > rng * 0.35) if rng > 0 else False

            b1_raw = b2_raw = s1_raw = s2_raw = False
            b1_reason = b2_reason = s1_reason = s2_reason = ""

            if template == "dual_ma":
                b1_raw = (prev_mf <= prev_ml and mf > ml) and (c > o) and vol_up and macd_ok and (bias < max_buy_bias)
                b2_raw = (mf > ml) and (c > ml) and (l <= mf * 1.02) and (c >= o) and (v < prev_v) and (bias < max_buy_bias) and (not b1_raw)
                s1_raw = (c > ml) and (bias > reduce_bias) and (c < o or up_shad)
                s2_raw = (prev_mf >= prev_ml and mf < ml)
                b1_reason = f"{ma_fast_p}日线上穿{ma_life_p}日线金叉，放量确认，乖离{bias:.1f}%"
                b2_reason = f"双均线多头排列，缩量回踩{ma_fast_p}日线({mf:.2f})企稳"
                s1_reason = f"偏离{ma_life_p}日线达{bias:.1f}%且出现滞涨/上影线"
                s2_reason = f"{ma_fast_p}日线下穿{ma_life_p}日线死叉离场"
            elif template == "oversold":
                sd = std_life[i]
                prev_sd = std_life[i - 1]
                if sd is not None and prev_sd is not None:
                    lower = ml - 2.0 * sd
                    prev_lower = prev_ml - 2.0 * prev_sd
                    upper = ml + 2.0 * sd
                    b1_raw = (prev_c <= prev_lower or lows[i - 1] <= prev_lower) and (c > o) and (c > prev_c) and macd_ok
                    b2_raw = (prev_c <= prev_ml and c > ml) and (c > o) and vol_up and (not b1_raw)
                    s1_raw = (h >= upper) and (c < o or up_shad or bias > reduce_bias)
                    s2_raw = (prev_c >= prev_ml and c < ml) and (c < o)
                    b1_reason = f"触及布林下轨({lower:.2f})后收阳超跌反弹"
                    b2_reason = f"放量收复布林中轨({ml:.2f})趋势转强"
                    s1_reason = f"触及布林上轨({upper:.2f})逢高止盈减仓"
                    s2_reason = f"阴线跌破布林中轨({ml:.2f})风控离场"
            else:
                b1_raw = (prev_c <= prev_ml and c > ml) and (c > o) and vol_up and macd_ok and (bias < max_buy_bias)
                b2_raw = (c > ml) and (m5 > ml) and (l <= mf * 1.02) and (c >= o) and (v < prev_v) and (bias < max_buy_bias) and (not b1_raw)
                s1_raw = (c > ml) and (bias > reduce_bias) and (c < o or up_shad)
                s2_raw = (prev_c >= prev_ml and c < ml)
                b1_reason = f"放量站上{ma_life_p}日生命线({ml:.2f})，乖离{bias:.1f}%"
                b2_reason = f"多头趋势缩量回踩{ma_fast_p}日线({mf:.2f})企稳"
                s1_reason = f"偏离{ma_life_p}日线达{bias:.1f}%且出现滞涨/上影线"
                s2_reason = f"收盘有效跌破{ma_life_p}日生命线({ml:.2f})"

            if b1_raw and (i - last_b1 >= cooldown):
                last_b1 = i
                signals.append({
                    "index": i,
                    "time": bars[i]["time"],
                    "type": "buy1",
                    "label": "建仓",
                    "price": round(c, 2),
                    "reason": b1_reason,
                })

            if b2_raw and (i - last_b2 >= cooldown):
                last_b2 = i
                signals.append({
                    "index": i,
                    "time": bars[i]["time"],
                    "type": "buy2",
                    "label": "低吸",
                    "price": round(c, 2),
                    "reason": b2_reason,
                })

            if s1_raw and (i - last_s1 >= cooldown):
                last_s1 = i
                signals.append({
                    "index": i,
                    "time": bars[i]["time"],
                    "type": "sell1",
                    "label": "减仓",
                    "price": round(c, 2),
                    "reason": s1_reason,
                })

            if s2_raw and (i - last_s2 >= 3):
                last_s2 = i
                signals.append({
                    "index": i,
                    "time": bars[i]["time"],
                    "type": "sell2",
                    "label": "清仓",
                    "price": round(c, 2),
                    "reason": s2_reason,
                })

    backtest = _run_backtest(bars, signals, start_idx=min(ma_life_p, max(0, n - 1)))
    diagnosis = _build_diagnosis(bars, ma5, ma10, ma_life, ma60, dif, dea, signals, ma_life_p, strat_name)
    if code_error:
        diagnosis["points"].insert(0, f"⚠️ {code_error}")

    def _series(vals):
        return [
            {"time": bars[i]["time"], "value": round(vals[i], 2)}
            for i in range(n)
            if vals[i] is not None
        ]

    return {
        "indicators": {
            "ma5": _series(ma5),
            "ma10": _series(ma10),
            "ma20": _series(ma20),
            "ma60": _series(ma60),
            "dif_series": [{"time": bars[i]["time"], "value": round(dif[i], 3)} for i in range(n)],
            "dea_series": [{"time": bars[i]["time"], "value": round(dea[i], 3)} for i in range(n)],
            "macd_series": [{"time": bars[i]["time"], "value": round(macd_hist[i], 3)} for i in range(n)],
            "dif": dif,
            "dea": dea,
            "macd": macd_hist,
        },
        "signals": signals,
        "backtest": backtest,
        "diagnosis": diagnosis,
    }


def _run_backtest(bars: List[dict], signals: List[dict], start_idx: int = 20) -> dict:
    """按建仓/低吸买入、减仓卖一半、清仓全卖的简易回测"""
    if len(bars) < max(25, start_idx + 2):
        return {
            "total_return_pct": 0.0,
            "buy_hold_pct": 0.0,
            "win_rate_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "trade_count": 0,
            "trades": [],
        }

    sig_by_idx: Dict[int, List[dict]] = {}
    for s in signals:
        sig_by_idx.setdefault(s["index"], []).append(s)

    cash = 100000.0
    shares = 0.0
    entry_cost = 0.0
    equity_curve: List[float] = []
    closed_trades: List[dict] = []

    for i, b in enumerate(bars):
        price = b["close"]
        day_sigs = sig_by_idx.get(i, [])
        for s in day_sigs:
            t = s["type"]
            if t in ("buy1", "buy2") and shares == 0 and cash > 0:
                shares = cash / price
                entry_cost = price
                cash = 0.0
                closed_trades.append({
                    "action": s["label"],
                    "time": b["time"],
                    "price": round(price, 2),
                    "pnl_pct": None,
                })
            elif t == "sell1" and shares > 0:
                sell_shares = shares * 0.5
                cash += sell_shares * price
                shares -= sell_shares
                pnl = (price - entry_cost) / entry_cost * 100.0 if entry_cost > 0 else 0.0
                closed_trades.append({
                    "action": "减仓(50%)",
                    "time": b["time"],
                    "price": round(price, 2),
                    "pnl_pct": round(pnl, 2),
                })
            elif t == "sell2" and shares > 0:
                cash += shares * price
                shares = 0.0
                pnl = (price - entry_cost) / entry_cost * 100.0 if entry_cost > 0 else 0.0
                closed_trades.append({
                    "action": "清仓",
                    "time": b["time"],
                    "price": round(price, 2),
                    "pnl_pct": round(pnl, 2),
                })

        equity_curve.append(cash + shares * price)

    final_equity = equity_curve[-1]
    total_ret = (final_equity - 100000.0) / 100000.0 * 100.0

    start_price = bars[start_idx]["close"]
    end_price = bars[-1]["close"]
    buy_hold = (end_price - start_price) / start_price * 100.0 if start_price > 0 else 0.0

    peak = equity_curve[0]
    max_dd = 0.0
    for eq in equity_curve:
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak * 100.0 if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    sell_pnls = [t["pnl_pct"] for t in closed_trades if t["pnl_pct"] is not None]
    wins = sum(1 for p in sell_pnls if p > 0)
    win_rate = (wins / len(sell_pnls) * 100.0) if sell_pnls else 0.0

    return {
        "total_return_pct": round(total_ret, 2),
        "buy_hold_pct": round(buy_hold, 2),
        "win_rate_pct": round(win_rate, 1),
        "max_drawdown_pct": round(max_dd, 2),
        "trade_count": len(sell_pnls),
        "holding": shares > 0,
        "trades": closed_trades[-12:][::-1],
    }


def _build_diagnosis(bars, ma5, ma10, ma_life, ma60, dif, dea, signals, ma_life_p: int, strat_name: str) -> dict:
    last = bars[-1]
    c = last["close"]
    m5, m10, ml, m60 = ma5[-1], ma10[-1], ma_life[-1], ma60[-1]
    macd_up = dif[-1] >= dea[-1]
    latest_sig = signals[-1] if signals else None

    if ml is None:
        return {
            "trend": "次新/数据不足",
            "trend_tag": "neutral",
            "bias20": 0.0,
            "ma20": None,
            "ma_life_period": ma_life_p,
            "ma5": m5,
            "ma10": m10,
            "ma60": m60,
            "latest_signal": latest_sig,
            "points": [f"上市交易日不足{ma_life_p}天，暂无法计算{ma_life_p}日生命线。"],
        }

    bias = round((c - ml) / ml * 100.0, 2)
    points: List[str] = [f"当前生效策略：{strat_name}（核心生命线：{ma_life_p}日均线 {ml:.2f}）。"]

    if c >= ml:
        if bias > 18:
            trend = "强势超买（防追高）"
            trend_tag = "warn"
            points.append(f"当前收盘 {c:.2f} 位于{ma_life_p}日线({ml:.2f})上方，但乖离率已达 +{bias:.1f}%，短期涨幅较大，切忌盲目重仓追高。")
        elif m5 is not None and m5 >= ml:
            trend = "右侧多头趋势"
            trend_tag = "bull"
            points.append(f"股价站稳{ma_life_p}日生命线({ml:.2f})上方，乖离率 {bias:+.1f}%，5日线({m5:.2f})在生命线上方，属于右侧多头结构。")
        else:
            trend = f"刚站上{ma_life_p}日线（观察确认）"
            trend_tag = "bull"
            points.append(f"股价刚刚收复{ma_life_p}日线({ml:.2f})，乖离率 {bias:+.1f}%，可观察后续回踩不破的确认机会。")
    else:
        trend = "空头弱势（管住手）"
        trend_tag = "bear"
        points.append(f"当前收盘 {c:.2f} 位于{ma_life_p}日生命线({ml:.2f})下方（偏离 {bias:.1f}%），按纪律不建议左侧盲目抄底，等站稳生命线再看。")

    points.append(f"MACD 当前处于{'多头(红柱/金叉)' if macd_up else '空头(绿柱/死叉)'}状态（DIF={dif[-1]:.2f}, DEA={dea[-1]:.2f}）。")

    if latest_sig:
        points.append(f"最近一次策略信号：{latest_sig['time']} 触发「{latest_sig['label']}」（参考价 {latest_sig['price']}）— {latest_sig['reason']}。")

    return {
        "trend": trend,
        "trend_tag": trend_tag,
        "bias20": bias,
        "ma20": round(ml, 2),
        "ma_life_period": ma_life_p,
        "ma5": round(m5, 2) if m5 else None,
        "ma10": round(m10, 2) if m10 else None,
        "ma60": round(m60, 2) if m60 else None,
        "macd_up": macd_up,
        "latest_signal": latest_sig,
        "points": points,
    }
