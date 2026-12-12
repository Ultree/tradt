// A股右侧趋势看盘终端前端逻辑

const state = {
  currentCode: "300394",
  currentView: "stock",
  currentTab: "diagnosis",
  wlMarketFilter: "ALL",
  aiTab: "market",
  aiModels: [],
  aiSelectedModelFilter: "ALL",
  aiCache: { market: null, portfolio: null, stock: null, stockCode: "" },
  aiFollowups: { market: [], portfolio: [], stock: [] },
  kPeriod: "day",
  sectorDays: 1,
  hotDays: 1,
  hotSubTab: "topics",
  hotOverview: null,
  hotSelectedId: "",
  hotDetailCache: {},
  hotRelatedData: null,
  hotRelFilter: "all",
  selectedFlowDate: null,
  strategies: [],
  activeStrategyId: "strat_1",
  watchlist: [],
  positions: [],
  positionsSummary: {},
  stockData: null,
  fundFlowData: null,
  sectorFlowData: null,
  ntData: null,
  globalData: null,
  autoRefreshTimer: null,
  chart: null,
  candleSeries: null,
  volSeries: null,
  maSeries: {},
  priceLines: [],
  macdChart: null,
  macdHistSeries: null,
  macdDifSeries: null,
  macdDeaSeries: null,
  intradayChart: null,
  barMap: {},
  maMaps: { ma5: {}, ma10: {}, ma20: {}, ma60: {} },
  flowChart: null,
  sectorInChart: null,
  sectorOutChart: null,
  ntDailyChart: null,
  ntBarChart: null,
  globalBarChart: null,
};

const $ = (id) => document.getElementById(id);

function fmtPct(v) {
  if (v === null || v === undefined || isNaN(v)) return "--";
  const sign = v > 0 ? "+" : "";
  return `${sign}${Number(v).toFixed(2)}%`;
}

function colorClass(v) {
  if (v > 0) return "up";
  if (v < 0) return "down";
  return "";
}

async function apiGet(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

async function apiPost(url, data) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  return res.json();
}

async function apiDelete(url) {
  const res = await fetch(url, { method: "DELETE" });
  return res.json();
}

async function apiPut(url, data) {
  const res = await fetch(url, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  return res.json();
}

// 初始化 K 线图表
function initChart() {
  const container = $("chartContainer");
  if (!window.LightweightCharts) {
    container.innerHTML = '<div style="padding:24px;color:#94a3b8;">正在加载图表组件，请稍候刷新页面...</div>';
    return;
  }

  const chart = LightweightCharts.createChart(container, {
    layout: {
      background: { type: "solid", color: "#0b0f17" },
      textColor: "#94a3b8",
      fontSize: 11,
    },
    grid: {
      vertLines: { color: "rgba(34, 48, 71, 0.35)" },
      horzLines: { color: "rgba(34, 48, 71, 0.35)" },
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal,
    },
    rightPriceScale: {
      borderColor: "#223047",
      scaleMargins: { top: 0.08, bottom: 0.24 },
    },
    timeScale: {
      borderColor: "#223047",
      timeVisible: false,
      rightOffset: 8,
    },
  });

  // A股红涨绿跌
  const candleSeries = chart.addCandlestickSeries({
    upColor: "#ef4444",
    downColor: "#10b981",
    borderUpColor: "#ef4444",
    borderDownColor: "#10b981",
    wickUpColor: "#ef4444",
    wickDownColor: "#10b981",
  });

  const volSeries = chart.addHistogramSeries({
    priceFormat: { type: "volume" },
    priceScaleId: "",
  });
  volSeries.priceScale().applyOptions({
    scaleMargins: { top: 0.82, bottom: 0 },
  });

  const ma5 = chart.addLineSeries({ color: "#9ca3af", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
  const ma10 = chart.addLineSeries({ color: "#f59e0b", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
  const ma20 = chart.addLineSeries({ color: "#e879f9", lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
  const ma60 = chart.addLineSeries({ color: "#14b8a6", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });

  state.chart = chart;
  state.candleSeries = candleSeries;
  state.volSeries = volSeries;
  state.maSeries = { ma5, ma10, ma20, ma60 };

  chart.subscribeCrosshairMove((param) => {
    if (!param || !param.time) {
      updateLegend(null);
      return;
    }
    const t = typeof param.time === "string" ? param.time : "";
    updateLegend(t);
    // 反向联动：K线悬停时，下方资金流向图同步高亮同一天
    if (state.currentTab === "fundflow" && state.flowChart && state.fundFlowData?.items?.length) {
      const idx = state.fundFlowData.items.findIndex((x) => x.time === t);
      if (idx >= 0) {
        state.flowChart.dispatchAction({ type: "showTip", seriesIndex: 0, dataIndex: idx });
      }
    }
  });

  const ro = new ResizeObserver(() => {
    chart.applyOptions({
      width: container.clientWidth,
      height: container.clientHeight,
    });
  });
  ro.observe(container);

  // 初始化 MACD 副图并与主K线时间轴联动
  const macdDom = $("macdContainer");
  if (macdDom) {
    const mChart = LightweightCharts.createChart(macdDom, {
      layout: {
        background: { type: "solid", color: "#0b0f17" },
        textColor: "#94a3b8",
        fontSize: 10,
      },
      grid: {
        vertLines: { color: "rgba(34, 48, 71, 0.28)" },
        horzLines: { color: "rgba(34, 48, 71, 0.28)" },
      },
      rightPriceScale: { borderColor: "#223047" },
      timeScale: { borderColor: "#223047", visible: false, rightOffset: 8 },
    });
    const hist = mChart.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false });
    const dif = mChart.addLineSeries({ color: "#f59e0b", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
    const dea = mChart.addLineSeries({ color: "#38bdf8", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });

    state.macdChart = mChart;
    state.macdHistSeries = hist;
    state.macdDifSeries = dif;
    state.macdDeaSeries = dea;

    let syncing = false;
    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      mChart.timeScale().setVisibleLogicalRange(range);
      syncing = false;
    });
    mChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      chart.timeScale().setVisibleLogicalRange(range);
      syncing = false;
    });

    new ResizeObserver(() => {
      mChart.applyOptions({ width: macdDom.clientWidth, height: macdDom.clientHeight });
    }).observe(macdDom);
  }
}

function updateLegend(timeStr) {
  const bars = state.stockData?.bars || [];
  if (!bars.length) return;
  const bar = timeStr && state.barMap[timeStr] ? state.barMap[timeStr] : bars[bars.length - 1];
  const t = bar.time;
  const m5 = state.maMaps.ma5[t];
  const m10 = state.maMaps.ma10[t];
  const m20 = state.maMaps.ma20[t];
  const m60 = state.maMaps.ma60[t];
  const cls = colorClass(bar.change_pct);

  $("chartLegend").innerHTML = `
    <span class="leg-item">${t}</span>
    <span class="leg-item">开 ${bar.open.toFixed(2)}</span>
    <span class="leg-item">高 ${bar.high.toFixed(2)}</span>
    <span class="leg-item">低 ${bar.low.toFixed(2)}</span>
    <span class="leg-item ${cls}">收 ${bar.close.toFixed(2)} (${fmtPct(bar.change_pct)})</span>
    <span class="leg-ma5">MA5: ${m5 ? m5.toFixed(2) : "--"}</span>
    <span class="leg-ma10">MA10: ${m10 ? m10.toFixed(2) : "--"}</span>
    <span class="leg-ma20">MA20: ${m20 ? m20.toFixed(2) : "--"}</span>
    <span class="leg-ma60">MA60: ${m60 ? m60.toFixed(2) : "--"}</span>
  `;
}

// 渲染 K 线、均线、成交量、策略买卖点 & 我的买卖点
function renderChart() {
  if (!state.chart || !state.stockData) return;
  const { bars, indicators, signals, user_trades } = state.stockData;

  state.barMap = {};
  const candleData = [];
  const volData = [];

  for (const b of bars) {
    state.barMap[b.time] = b;
    candleData.push({
      time: b.time,
      open: b.open,
      high: b.high,
      low: b.low,
      close: b.close,
    });
    const isUp = b.close >= b.open;
    volData.push({
      time: b.time,
      value: b.volume,
      color: isUp ? "rgba(239, 68, 68, 0.45)" : "rgba(16, 185, 129, 0.45)",
    });
  }

  state.candleSeries.setData(candleData);
  state.volSeries.setData(volData);

  const showMa = $("showMaToggle").checked;
  for (const key of ["ma5", "ma10", "ma20", "ma60"]) {
    const arr = indicators[key] || [];
    state.maMaps[key] = {};
    arr.forEach((pt) => (state.maMaps[key][pt.time] = pt.value));
    state.maSeries[key].setData(showMa ? arr : []);
  }

  // 合并标记：策略信号 + 我的真实买卖记录
  const markers = [];

  if ($("showStrategyToggle").checked) {
    for (const s of signals || []) {
      const isBuy = s.type === "buy1" || s.type === "buy2";
      const colorMap = {
        buy1: "#ef4444",
        buy2: "#f59e0b",
        sell1: "#3b82f6",
        sell2: "#10b981",
      };
      markers.push({
        time: s.time,
        position: isBuy ? "belowBar" : "aboveBar",
        color: colorMap[s.type] || "#94a3b8",
        shape: isBuy ? "arrowUp" : "arrowDown",
        text: `${s.label} ${s.price}`,
      });
    }
  }

  if ($("showUserTradesToggle").checked) {
    for (const t of user_trades || []) {
      if (!state.barMap[t.time]) continue;
      const isBuy = t.action === "buy";
      markers.push({
        time: t.time,
        position: isBuy ? "belowBar" : "aboveBar",
        color: isBuy ? "#facc15" : "#c084fc",
        shape: "circle",
        text: `我${isBuy ? "买" : "卖"} ${t.price}`,
      });
    }
  }

  if (state.selectedFlowDate && state.barMap[state.selectedFlowDate]) {
    markers.push({
      time: state.selectedFlowDate,
      position: "aboveBar",
      color: "#38bdf8",
      shape: "arrowDown",
      text: `定位 ${state.selectedFlowDate.slice(5)}`,
    });
  }

  markers.sort((a, b) => (a.time < b.time ? -1 : a.time > b.time ? 1 : 0));
  state.candleSeries.setMarkers(markers);

  // 清除旧的价格参考线并绘制「我的持仓成本线」+「60日压力/支撑线」
  for (const pl of state.priceLines) {
    try {
      state.candleSeries.removePriceLine(pl);
    } catch (_) {}
  }
  state.priceLines = [];

  if ($("showLinesToggle")?.checked && bars.length) {
    const latestClose = bars[bars.length - 1].close;
    const win = bars.slice(-60);
    const high60 = Math.max(...win.map((b) => b.high));
    const low60 = Math.min(...win.map((b) => b.low));

    state.priceLines.push(
      state.candleSeries.createPriceLine({
        price: high60,
        color: "rgba(239, 68, 68, 0.55)",
        lineWidth: 1,
        lineStyle: LightweightCharts.LineStyle.Dotted,
        axisLabelVisible: true,
        title: `60期压力 ${high60.toFixed(2)}`,
      })
    );
    state.priceLines.push(
      state.candleSeries.createPriceLine({
        price: low60,
        color: "rgba(16, 185, 129, 0.55)",
        lineWidth: 1,
        lineStyle: LightweightCharts.LineStyle.Dotted,
        axisLabelVisible: true,
        title: `60期支撑 ${low60.toFixed(2)}`,
      })
    );

    let avgCost = 0;
    const held = state.stockData?.position;
    if (held && Number(held.cost) > 0) {
      avgCost = Number(held.cost);
    } else {
      const buys = (user_trades || []).filter((t) => t.action === "buy" && Number(t.price) > 0);
      if (buys.length) {
        let totalShares = 0;
        let totalCost = 0;
        buys.forEach((t) => {
          const sh = Number(t.shares) > 0 ? Number(t.shares) : 100;
          totalShares += sh;
          totalCost += Number(t.price) * sh;
        });
        avgCost = totalCost / totalShares;
      }
    }
    if (avgCost > 0) {
      const pnlPct = ((latestClose - avgCost) / avgCost) * 100;
      state.priceLines.push(
        state.candleSeries.createPriceLine({
          price: avgCost,
          color: "#facc15",
          lineWidth: 1,
          lineStyle: LightweightCharts.LineStyle.Dashed,
          axisLabelVisible: true,
          title: `我的成本 ${avgCost.toFixed(2)} (${pnlPct >= 0 ? "+" : ""}${pnlPct.toFixed(1)}%)`,
        })
      );
    }
  }

  // 渲染 MACD 副图
  const showMacd = $("showMacdToggle")?.checked && state.kPeriod !== "intraday";
  $("macdWrapper").classList.toggle("hidden", !showMacd);
  if (showMacd && state.macdChart && indicators.macd_series) {
    state.macdHistSeries.setData(
      indicators.macd_series.map((x) => ({
        time: x.time,
        value: x.value,
        color: x.value >= 0 ? "rgba(239, 68, 68, 0.72)" : "rgba(16, 185, 129, 0.72)",
      }))
    );
    state.macdDifSeries.setData(indicators.dif_series || []);
    state.macdDeaSeries.setData(indicators.dea_series || []);
  }

  // 默认显示最近 110 个交易日，便于看清近期形态
  if (!state.selectedFlowDate) {
    if (bars.length > 110) {
      const range = { from: bars.length - 110, to: bars.length + 5 };
      state.chart.timeScale().setVisibleLogicalRange(range);
      if (state.macdChart) state.macdChart.timeScale().setVisibleLogicalRange(range);
    } else {
      state.chart.timeScale().fitContent();
      if (state.macdChart) state.macdChart.timeScale().fitContent();
    }
  }

  updateLegend(state.selectedFlowDate || null);
}

// 点击资金流向某一天 -> 自动定位并高亮上方K线 + 切换右侧当日资金结构
function focusDateOnKline(dateStr) {
  if (!dateStr || !state.stockData?.bars?.length) return;
  state.selectedFlowDate = dateStr;

  const bars = state.stockData.bars;
  const idx = bars.findIndex((b) => b.time === dateStr);
  if (idx >= 0 && state.chart && state.candleSeries) {
    // 刷新标记以显示蓝色「定位」箭头
    renderChart();
    const half = 28;
    const from = Math.max(0, idx - half);
    const to = Math.min(bars.length + 5, idx + half);
    state.chart.timeScale().setVisibleLogicalRange({ from, to });
    if (typeof state.chart.setCrosshairPosition === "function") {
      state.chart.setCrosshairPosition(bars[idx].close, bars[idx].time, state.candleSeries);
    }
    updateLegend(dateStr);
  }

  // 同步更新右侧资金结构与柱子高亮
  renderFundFlow();
}

// 渲染顶部报价、诊断、回测和个人交易表
function renderStockDetails() {
  const data = state.stockData;
  if (!data) return;
  const { quote, diagnosis, backtest, signals, user_trades, bars } = data;

  $("stockName").textContent = quote.name || quote.code;
  $("stockCode").textContent = quote.code;

  const badge = $("trendBadge");
  badge.textContent = diagnosis.trend || "观察中";
  badge.className = `trend-badge ${diagnosis.trend_tag || "neutral"}`;

  const price = quote.price || (bars.length ? bars[bars.length - 1].close : 0);
  const pct = quote.change_pct || 0;
  const chg = quote.change || 0;
  const cls = colorClass(pct);
  const isUs = quote.market === "US";
  const isHk = quote.market === "HK";
  const cur = isUs ? "$" : (isHk ? "HK$" : "");
  const capUnit = isUs ? "亿美元" : (isHk ? "亿港元" : "亿");

  $("stockPrice").textContent = price ? `${cur}${price.toFixed(2)}` : "--";
  $("stockPrice").className = `big-price ${cls}`;
  $("stockChange").textContent = `${chg > 0 ? "+" : ""}${chg.toFixed(2)} (${fmtPct(pct)})`;
  $("stockChange").className = `change-text ${cls}`;
  $("quoteTime").textContent = quote.time ? `行情时间 ${quote.time}` : "";

  $("mOpen").textContent = quote.open ? `${cur}${quote.open.toFixed(2)}` : "--";
  $("mHigh").textContent = quote.high ? `${cur}${quote.high.toFixed(2)}` : "--";
  $("mLow").textContent = quote.low ? `${cur}${quote.low.toFixed(2)}` : "--";
  $("mAmount").textContent = quote.amount_yi ? `${quote.amount_yi}${capUnit}` : "--";
  $("mTurnover").textContent = quote.turnover ? `${quote.turnover}%` : "--";
  $("mPe").textContent = quote.pe_ttm ? quote.pe_ttm.toFixed(1) : "--";
  $("mCap").textContent = quote.mkt_cap ? `${quote.mkt_cap.toFixed(1)}${capUnit}` : "--";

  renderOrderbook(quote);

  // 诊断面板
  $("dMa20").textContent = diagnosis.ma20 ? diagnosis.ma20.toFixed(2) : "--";
  const b20 = diagnosis.bias20;
  $("dBias20").textContent = b20 !== undefined && b20 !== null ? fmtPct(b20) : "--";
  $("dBias20").className = `kpi-val ${colorClass(b20)}`;
  $("dMa510").textContent = `${diagnosis.ma5 || "--"} / ${diagnosis.ma10 || "--"}`;
  $("dMacd").textContent = diagnosis.macd_up ? "多头 (金叉/红柱)" : "空头 (死叉/绿柱)";
  $("dMacd").className = `kpi-val ${diagnosis.macd_up ? "up" : "down"}`;

  $("diagPoints").innerHTML = (diagnosis.points || [])
    .map((p) => `<li>${p}</li>`)
    .join("");

  // 回测面板
  $("btReturn").textContent = fmtPct(backtest.total_return_pct);
  $("btReturn").className = `kpi-val ${colorClass(backtest.total_return_pct)}`;
  $("btHold").textContent = fmtPct(backtest.buy_hold_pct);
  $("btHold").className = `kpi-val ${colorClass(backtest.buy_hold_pct)}`;
  $("btWinRate").textContent = `${backtest.win_rate_pct ?? 0}%`;
  $("btMaxDd").textContent = `-${backtest.max_drawdown_pct ?? 0}%`;
  $("btCount").textContent = `${backtest.trade_count ?? 0} 次`;

  const recentSignals = [...(signals || [])].reverse().slice(0, 20);
  $("signalsTableBody").innerHTML = recentSignals.length
    ? recentSignals
        .map(
          (s) => `
        <tr>
          <td>${s.time}</td>
          <td><span class="sig-pill sig-${s.type}">${s.label}</span></td>
          <td>${s.price.toFixed(2)}</td>
          <td class="muted">${s.reason}</td>
        </tr>`
        )
        .join("")
    : '<tr><td colspan="4" class="muted">近期暂无策略信号</td></tr>';

  // 我的真实交易记录表
  $("userTradesTableBody").innerHTML = (user_trades || []).length
    ? user_trades
        .map(
          (t) => `
        <tr>
          <td>${t.time}</td>
          <td class="${t.action === "buy" ? "up" : "down"}">${t.action === "buy" ? "买入" : "卖出"}</td>
          <td>${Number(t.price).toFixed(2)}</td>
          <td>${t.shares || "--"}</td>
          <td class="muted">${t.note || "--"}</td>
          <td><button class="btn btn-ghost btn-xs" onclick="deleteUserTrade('${t.id}')">删除</button></td>
        </tr>`
        )
        .join("")
    : '<tr><td colspan="6" class="muted">还没有记录，可在上方添加你的买入/卖出价，会自动标到K线上对比复盘。</td></tr>';

  // 默认填好交易日期为最新K线日期
  if (bars.length && !$("tradeDate").value) {
    $("tradeDate").value = bars[bars.length - 1].time;
  }
  const alertLbl = $("alertCurrentLabel");
  if (alertLbl) {
    alertLbl.textContent = `${quote.name || quote.code} (${quote.code})`;
  }
}

async function loadAlerts() {
  try {
    const res = await apiGet("/api/alerts");
    $("notifyToggle").checked = Boolean(res.notify_enabled);
    const alerts = res.alerts || [];
    $("alertsTableBody").innerHTML = alerts.length
      ? alerts
          .map(
            (a) => `
          <tr>
            <td><strong>${a.name}</strong> <span class="muted">${a.code}</span></td>
            <td class="${a.direction === "above" ? "up" : "down"}">${a.direction === "above" ? "突破 ≥" : "跌破 ≤"} ${Number(a.target_price).toFixed(2)}</td>
            <td class="muted">${a.note || "--"}</td>
            <td>${a.triggered ? `<span class="sig-pill sig-buy2">已触发 ${a.triggered_at.slice(5)}</span>` : '<span class="sig-pill sig-sell1">监控中</span>'}</td>
            <td><button class="btn btn-ghost btn-xs" onclick="deleteAlert('${a.id}')">删除</button></td>
          </tr>`
          )
          .join("")
      : '<tr><td colspan="5" class="muted">暂无自定义价格预警（但后台仍会自动监测自选股当日的建仓/低吸/减仓/清仓策略信号并弹窗）。</td></tr>';
  } catch (e) {
    console.error("loadAlerts failed:", e);
  }
}

window.deleteAlert = async function (id) {
  await apiDelete(`/api/alerts/${id}`);
  await loadAlerts();
};

function renderOrderbook(q) {
  const panel = $("orderbookPanel");
  if (!panel) return;
  const asks = q.asks || [];
  const bids = q.bids || [];
  const prev = q.prev_close || q.price || 0;
  const maxVol = Math.max(...asks.map((x) => x.vol), ...bids.map((x) => x.vol), 1);

  const wb = q.weibi ?? 0;
  $("obWeibi").textContent = `委比 ${wb > 0 ? "+" : ""}${wb.toFixed(1)}%`;
  $("obWeibi").className = colorClass(wb);

  const mkRows = (list, side) =>
    list
      .map((r) => {
        const w = Math.max(4, Math.round((r.vol / maxVol) * 100));
        const pCls = r.price > 0 ? colorClass(r.price - prev) : "muted";
        return `
          <div class="ob-row">
            <div class="ob-depth ${side}" style="width:${w}%"></div>
            <span class="muted">${r.label}</span>
            <span class="${pCls}" style="font-weight:600;">${r.price > 0 ? r.price.toFixed(2) : "--"}</span>
            <span class="muted">${r.vol || 0}</span>
          </div>`;
      })
      .join("");

  const emptyObMsg = q.market === "US" ? "美股暂不提供五档盘口" : (q.market === "HK" ? "港股暂不提供五档盘口" : "指数无五档挂单");
  $("obAsks").innerHTML = asks.length ? mkRows(asks, "ask") : `<div class="muted" style="font-size:11px;padding:6px 0;">${emptyObMsg}</div>`;
  $("obBids").innerHTML = bids.length ? mkRows(bids, "bid") : "";

  const mid = $("obMidPrice");
  mid.textContent = q.price ? q.price.toFixed(2) : "--";
  mid.className = `ob-mid ${colorClass(q.change_pct)}`;

  const outV = q.outer_vol || 0;
  const inV = q.inner_vol || 0;
  const fmtHand = (v) => (v >= 10000 ? `${(v / 10000).toFixed(1)}万` : `${v}`);
  $("obOuter").textContent = fmtHand(outV);
  $("obInner").textContent = fmtHand(inV);
  const ratio = outV + inV > 0 ? Math.round((outV / (outV + inV)) * 100) : 50;
  $("obOuterBar").style.width = `${ratio}%`;
}

function updateCalcResult() {
  const cap = parseFloat($("calcCapital").value) || 0;
  const riskPct = parseFloat($("calcRiskPct").value) || 0;
  const entry = parseFloat($("calcEntry").value) || 0;
  const stop = parseFloat($("calcStop").value) || 0;
  const target = parseFloat($("calcTarget").value) || 0;
  localStorage.setItem("tradt_calc_cap", String(cap));
  localStorage.setItem("tradt_calc_risk", String(riskPct));

  const box = $("calcResultBox");
  if (entry <= 0 || stop <= 0 || entry <= stop) {
    box.innerHTML = '<div class="calc-verdict down">请确保「计划买入价」大于「止损防守价」，才能计算合理的仓位与止损风险。</div>';
    return;
  }

  const maxLossBudget = cap * (riskPct / 100.0);
  const lossPerShare = entry - stop;
  const stopPct = (lossPerShare / entry) * 100.0;
  const rawShares = Math.floor(maxLossBudget / lossPerShare / 100) * 100;
  const maxAffordShares = Math.floor(cap / entry / 100) * 100;
  const suggestShares = Math.max(0, Math.min(rawShares, maxAffordShares));
  const investAmt = suggestShares * entry;
  const posRatio = cap > 0 ? (investAmt / cap) * 100.0 : 0;
  const actualLoss = suggestShares * lossPerShare;

  const gainPerShare = Math.max(0, target - entry);
  const rr = lossPerShare > 0 ? gainPerShare / lossPerShare : 0;
  const potentialProfit = suggestShares * gainPerShare;

  let verdict = "";
  let rrCls = "";
  if (rr >= 2.0) {
    rrCls = "up";
    verdict = `✅ 盈亏比 <b>${rr.toFixed(2)} : 1</b>（优秀），按 ${riskPct}% 单笔风控上限，最多买 <b>${suggestShares} 股</b>（占总资金 ${posRatio.toFixed(1)}%）。`;
  } else if (rr >= 1.2) {
    rrCls = "";
    verdict = `⚠️ 盈亏比 <b>${rr.toFixed(2)} : 1</b>（中等），建议轻仓分批或等回踩更靠近止损位（${stop.toFixed(2)}）再动手。`;
  } else {
    rrCls = "down";
    verdict = `❌ 盈亏比仅 <b>${rr.toFixed(2)} : 1</b>（不划算，潜在亏损大于收益），建议放弃追高，耐心等回踩。`;
  }

  box.innerHTML = `
    <div>
      <div class="calc-metric-label">建议最多买入</div>
      <div class="calc-metric-val">${suggestShares} 股 <span class="muted" style="font-size:12px;">(${posRatio.toFixed(1)}%仓位)</span></div>
    </div>
    <div>
      <div class="calc-metric-label">当前盈亏比</div>
      <div class="calc-metric-val ${rrCls}">${rr.toFixed(2)} : 1</div>
    </div>
    <div>
      <div class="calc-metric-label">预计投入金额</div>
      <div class="calc-metric-val">${investAmt >= 10000 ? (investAmt / 10000).toFixed(2) + "万" : investAmt.toFixed(0) + "元"}</div>
    </div>
    <div>
      <div class="calc-metric-label">触发止损最大亏损 (-${stopPct.toFixed(1)}%)</div>
      <div class="calc-metric-val down">-${actualLoss.toFixed(0)}元 <span class="muted" style="font-size:11px;">/ 目标赚 +${potentialProfit.toFixed(0)}元</span></div>
    </div>
    <div class="calc-verdict">${verdict}</div>
  `;
}

async function loadStock(code, forceRefresh = false, useToolbarOverride = false) {
  const stockChanged = state.currentCode !== code;
  if (stockChanged) {
    state.selectedFlowDate = null;
    state.aiCache.stock = null;
    state.aiCache.stockCode = "";
    state.aiFollowups.stock = [];
    loadStockNews(code);
  }
  state.currentCode = code;
  renderWatchlist();
  renderPositions();
  if (stockChanged && !$("aiDrawer").classList.contains("hidden") && state.aiTab === "stock") {
    switchAiTab("stock", true);
  }

  const kPeriod = state.kPeriod === "week" ? "week" : "day";
  const url = `/api/stock/${code}?strategy_id=${encodeURIComponent(state.activeStrategyId)}&period=${kPeriod}&refresh=${forceRefresh ? 1 : 0}`;

  try {
    const data = await apiGet(url);
    state.stockData = data;
    renderStockDetails();
    if (state.kPeriod === "intraday") {
      await loadIntraday(code);
    } else {
      $("chartContainer").classList.remove("hidden");
      $("chartLegend").classList.remove("hidden");
      $("intradayContainer").classList.add("hidden");
      renderChart();
    }
    if (state.currentTab === "fundflow") {
      loadFundFlow(code, false);
    }
  } catch (err) {
    console.error("loadStock failed:", err);
  }
}

async function loadIntraday(code) {
  $("chartContainer").classList.add("hidden");
  $("chartLegend").classList.add("hidden");
  $("macdWrapper").classList.add("hidden");
  $("intradayContainer").classList.remove("hidden");

  try {
    const data = await apiGet(`/api/intraday/${code}`);
    const pts = data.points || [];
    const dom = $("intradayContainer");
    if (!pts.length || !window.echarts) {
      dom.innerHTML = '<div style="padding:24px;color:#94a3b8;">暂无今日分时数据</div>';
      return;
    }
    if (!state.intradayChart) {
      state.intradayChart = echarts.init(dom);
      new ResizeObserver(() => state.intradayChart && state.intradayChart.resize()).observe(dom);
    }
    const prev = data.prev_close || pts[0].price;
    const times = pts.map((p) => p.time);
    const prices = pts.map((p) => p.price);
    const avgs = pts.map((p) => p.avg);
    const vols = pts.map((p, i) => {
      const prevP = i > 0 ? pts[i - 1].price : prev;
      return {
        value: p.volume,
        itemStyle: { color: p.price >= prevP ? "rgba(239,68,68,0.65)" : "rgba(16,185,129,0.65)" },
      };
    });

    state.intradayChart.setOption({
      backgroundColor: "#0b0f17",
      tooltip: {
        trigger: "axis",
        appendToBody: true,
        confine: true,
        extraCssText: "z-index: 9999; pointer-events: none;",
        backgroundColor: "#1a2436",
        borderColor: "#33486b",
        textStyle: { color: "#e5e7eb", fontSize: 11 },
        formatter: (params) => {
          const i = params[0].dataIndex;
          const p = pts[i];
          const pct = prev > 0 ? ((p.price - prev) / prev) * 100 : 0;
          return `
            <div style="font-weight:600;margin-bottom:3px;">${data.date} ${p.time}</div>
            <div>现价：<b>${p.price.toFixed(2)}</b> (${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%)</div>
            <div>分时均价：${p.avg.toFixed(2)}</div>
            <div>分钟成交：${p.volume} 手</div>
          `;
        },
      },
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      grid: [
        { left: 56, right: 56, top: 18, height: "64%" },
        { left: 56, right: 56, top: "76%", height: "16%" },
      ],
      xAxis: [
        { type: "category", data: times, boundaryGap: false, axisLine: { lineStyle: { color: "#223047" } }, axisLabel: { show: false } },
        { type: "category", gridIndex: 1, data: times, boundaryGap: false, axisLine: { lineStyle: { color: "#223047" } }, axisLabel: { color: "#94a3b8", fontSize: 10 } },
      ],
      yAxis: [
        {
          scale: true,
          splitLine: { lineStyle: { color: "rgba(34,48,71,0.35)" } },
          axisLabel: { color: "#94a3b8", fontSize: 10 },
        },
        {
          scale: true,
          gridIndex: 1,
          splitNumber: 2,
          splitLine: { show: false },
          axisLabel: { show: false },
        },
      ],
      series: [
        {
          name: "价格",
          type: "line",
          data: prices,
          symbol: "none",
          lineStyle: { color: "#60a5fa", width: 1.6 },
          areaStyle: { color: "rgba(59,130,246,0.12)" },
          markLine: prev
            ? {
                silent: true,
                symbol: "none",
                lineStyle: { color: "#64748b", type: "dashed", width: 1 },
                label: { formatter: `昨收 ${prev.toFixed(2)}`, color: "#94a3b8", fontSize: 10 },
                data: [{ yAxis: prev }],
              }
            : undefined,
        },
        {
          name: "均价",
          type: "line",
          data: avgs,
          symbol: "none",
          lineStyle: { color: "#f59e0b", width: 1.2 },
        },
        {
          name: "成交量",
          type: "bar",
          xAxisIndex: 1,
          yAxisIndex: 1,
          data: vols,
        },
      ],
    });
    state.intradayChart.resize();
  } catch (e) {
    console.error("loadIntraday failed:", e);
  }
}

async function loadStockNews(code) {
  try {
    const res = await apiGet(`/api/news/${code}`);
    const items = res.items || [];
    const anns = res.announcements || [];
    $("stockNewsList").innerHTML = items.length
      ? items
          .map(
            (n) => `
          <a class="news-item" href="${n.url || "#"}" target="_blank" rel="noopener">
            <span>${n.title}</span>
            <span class="news-meta">${n.source} · ${(n.time || "").slice(5, 16)}</span>
          </a>`
          )
          .join("")
      : '<div class="muted" style="font-size:12px;">暂无最新财经资讯</div>';

    $("stockAnnList").innerHTML = anns.length
      ? anns
          .map(
            (a) => `
          <a class="news-item" href="${a.url || "#"}" target="_blank" rel="noopener">
            <span>${a.title}</span>
            <span class="news-meta">${a.source} · ${a.time || ""}</span>
          </a>`
          )
          .join("")
      : '<div class="muted" style="font-size:12px;">暂无上市公司官方公告（指数或部分ETF无公司公告）</div>';
  } catch (e) {
    console.error("loadStockNews failed:", e);
  }
}

const TEMPLATE_LABELS = {
  ma_trend: "均线右侧趋势",
  dual_ma: "双均线金叉死叉",
  oversold: "布林下轨超跌反弹",
  custom_code: "自定义代码策略",
};

const SAMPLE_CUSTOM_CODE = `# 示例：RSI超跌反弹 + 5日线上穿10日线止盈
rsi = RSI(14)
ma5, ma10 = MA(5), MA(10)
up_cross = CROSS(ma5, ma10)
dn_cross = CROSS(ma10, ma5)
for i in range(15, n):
    if rsi[i] is not None and rsi[i] < 28 and C[i] > O[i]:
        emit(i, 'buy1', f'RSI={rsi[i]}超跌收阳')
    elif up_cross[i] and C[i] > O[i]:
        emit(i, 'buy2', '5日线上穿10日线')
    elif rsi[i] is not None and rsi[i] > 78 and C[i] < O[i]:
        emit(i, 'sell1', f'RSI={rsi[i]}超买减仓')
    elif dn_cross[i]:
        emit(i, 'sell2', '5日线下穿10日线清仓')`;

function toggleStratTemplateUI() {
  const isCode = $("stratTemplate").value === "custom_code";
  $("stratParamFields").classList.toggle("hidden", isCode);
  $("stratReqMacdWrap").classList.toggle("hidden", isCode);
  $("stratCodeFields").classList.toggle("hidden", !isCode);
  const btn = $("quickImportStratBtn");
  if (btn) btn.textContent = isCode ? "返回参数新建" : "导入策略";
}

async function loadStrategies() {
  try {
    const res = await apiGet("/api/strategies");
    state.strategies = res.items || [];
    state.activeStrategyId = res.active_id || (state.strategies[0]?.id || "strat_1");
    renderStrategies();
  } catch (e) {
    console.error("loadStrategies failed:", e);
  }
}

function renderStrategies() {
  const sel = $("strategySelect");
  sel.innerHTML = state.strategies
    .map((s) => `<option value="${s.id}" ${s.id === state.activeStrategyId ? "selected" : ""}>${s.name}</option>`)
    .join("");

  $("strategyList").innerHTML = state.strategies
    .map((s) => {
      const isAct = s.id === state.activeStrategyId;
      const tpl = TEMPLATE_LABELS[s.template] || s.template;
      const canDel = state.strategies.length > 1;
      const specsHtml =
        s.template === "custom_code"
          ? `
            <div class="strat-card-specs">
              <div>类型：<strong>Python 代码</strong></div>
              <div>代码行数：${(s.code || "").split("\n").filter(Boolean).length} 行</div>
            </div>`
          : `
            <div class="strat-card-specs">
              <div>模板：${tpl}</div>
              <div>生命线：${s.ma_life}日 / 快线 ${s.ma_fast}日</div>
              <div>放量：${s.vol_mult}x · 乖离 ${s.max_buy_bias}%/${s.reduce_bias}%</div>
              <div>MACD多头：${s.require_macd ? "开启" : "关闭"}</div>
            </div>`;
      const bottomBtns = [
        isAct ? "" : `<button class="btn btn-primary btn-xs" onclick="activateStrategy('${s.id}')">使用</button>`,
        canDel ? `<button class="btn btn-ghost btn-xs" onclick="deleteStrategyItem('${s.id}')">删除</button>` : "",
      ]
        .filter(Boolean)
        .join("");

      return `
        <div class="strat-card ${isAct ? "active" : ""}">
          <div>
            <div class="strat-card-head">
              <div class="strat-card-title">
                <span>${s.name}</span>
                ${isAct ? '<span class="sig-pill sig-sell1">使用中</span>' : ""}
              </div>
              <button class="btn btn-ghost btn-xs" onclick="editStrategy('${s.id}')">编辑</button>
            </div>
            ${specsHtml}
            ${s.note ? `<div class="strat-card-meta">${s.note}</div>` : ""}
          </div>
          ${bottomBtns ? `<div class="strat-card-actions">${bottomBtns}</div>` : ""}
        </div>
      `;
    })
    .join("");
}

window.activateStrategy = async function (sid) {
  state.activeStrategyId = sid;
  await apiPost("/api/strategies/active", { id: sid });
  renderStrategies();
  await loadStock(state.currentCode, false, false);
};

window.editStrategy = function (sid) {
  const s = state.strategies.find((x) => x.id === sid);
  if (!s) return;
  $("stratEditId").value = s.id;
  $("stratFormTitle").textContent = `编辑：${s.name}`;
  $("stratCancelEditBtn").classList.remove("hidden");
  $("stratSubmitBtn").textContent = "保存修改";
  $("stratName").value = s.name;
  $("stratTemplate").value = s.template;
  $("stratMaLife").value = s.ma_life;
  $("stratMaFast").value = s.ma_fast;
  $("stratVolMult").value = s.vol_mult;
  $("stratMaxBias").value = s.max_buy_bias;
  $("stratReduceBias").value = s.reduce_bias;
  $("stratCooldown").value = s.cooldown;
  $("stratReqMacd").checked = Boolean(s.require_macd);
  $("stratNote").value = s.note || "";
  $("stratCode").value = s.code || "";
  $("codeTestResult").textContent = "";
  toggleStratTemplateUI();
};

function resetStrategyForm() {
  $("stratEditId").value = "";
  $("stratFormTitle").textContent = "新建策略";
  $("stratCancelEditBtn").classList.add("hidden");
  $("stratSubmitBtn").textContent = "保存并启用";
  $("stratName").value = "";
  $("stratTemplate").value = "ma_trend";
  $("stratMaLife").value = 20;
  $("stratMaFast").value = 10;
  $("stratVolMult").value = 1.2;
  $("stratMaxBias").value = 12;
  $("stratReduceBias").value = 22;
  $("stratCooldown").value = 5;
  $("stratReqMacd").checked = true;
  $("stratNote").value = "";
  $("stratCode").value = "";
  $("codeTestResult").textContent = "";
  toggleStratTemplateUI();
}

window.deleteStrategyItem = async function (sid) {
  const res = await apiDelete(`/api/strategies/${sid}`);
  if (res.error) {
    alert(res.error);
    return;
  }
  await loadStrategies();
  await loadStock(state.currentCode, false, false);
};

function fmtWan(wan, currency = "") {
  if (wan === null || wan === undefined || isNaN(wan)) return "--";
  const sign = wan > 0 ? "+" : "";
  const unitSuffix = currency === "USD" ? "美元" : currency === "HKD" ? "港元" : "";
  if (Math.abs(wan) >= 10000) {
    return `${sign}${(wan / 10000).toFixed(2)}亿${unitSuffix}`;
  }
  return `${sign}${Number(wan).toFixed(0)}万${unitSuffix}`;
}

async function loadFundFlow(code, forceRefresh = false) {
  try {
    const data = await apiGet(`/api/fundflow/${code}?refresh=${forceRefresh ? 1 : 0}`);
    state.fundFlowData = data;
    renderFundFlow();
  } catch (err) {
    console.error("loadFundFlow failed:", err);
  }
}

function renderFundFlow() {
  const data = state.fundFlowData;
  if (!data || !data.items || !data.items.length) {
    $("flowSum5").textContent = "--";
    $("flowSum20").textContent = "--";
    $("flowLatestDate").textContent = "暂无资金流向数据（ETF或次新股可能无分单数据）";
    $("flowStructBars").innerHTML = '<div class="muted" style="padding:12px 0;">该标的暂无主力/超大单分单资金数据</div>';
    if (state.flowChart) state.flowChart.clear();
    return;
  }

  const cur = data.currency || "";
  const isEst = Boolean(data.estimated);
  const fWan = (v) => fmtWan(v, cur);

  $("flowSum5").textContent = fWan(data.sum5_wan);
  $("flowSum5").className = colorClass(data.sum5_wan);
  $("flowSum20").textContent = fWan(data.sum20_wan);
  $("flowSum20").className = colorClass(data.sum20_wan);

  // 图1：近30日主力/量价估算净流入柱状图 + 累计净流入折线
  if (window.echarts) {
    const dom = $("fundFlowChart");
    if (!state.flowChart) {
      state.flowChart = echarts.init(dom);
      new ResizeObserver(() => state.flowChart && state.flowChart.resize()).observe(dom);
    }
    const dates = data.items.map((x) => x.time.slice(5));
    const mains = data.items.map((x) => {
      const isSelected = state.selectedFlowDate === x.time;
      return {
        value: x.main,
        itemStyle: {
          color: x.main >= 0 ? "#ef4444" : "#10b981",
          borderColor: isSelected ? "#38bdf8" : "transparent",
          borderWidth: isSelected ? 2 : 0,
        },
      };
    });
    const cums = data.items.map((x) => x.cum_main);

    state.flowChart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        appendToBody: true,
        confine: true,
        extraCssText: "z-index: 9999; pointer-events: none;",
        backgroundColor: "#1a2436",
        borderColor: "#33486b",
        textStyle: { color: "#e5e7eb", fontSize: 11 },
        formatter: (params) => {
          const idx = params[0].dataIndex;
          const it = data.items[idx];
          if (isEst) {
            return `
              <div style="font-weight:600;margin-bottom:4px;">${it.time} (涨跌 ${fmtPct(it.change_pct)}) · 点击定位K线</div>
              <div>量价估算净流：<b>${fWan(it.main)}</b> (强度 ${fmtPct(it.main_pct)})</div>
              <div>估算主动买盘：${fWan(it.super)} | 估算卖盘：${fWan(it.large)}</div>
              <div>当日估算成交额：${fWan(it.turnover_wan || it.mid)}</div>
              <div>区间累计净流：<b>${fWan(it.cum_main)}</b></div>
            `;
          }
          return `
            <div style="font-weight:600;margin-bottom:4px;">${it.time} (涨跌 ${fmtPct(it.change_pct)}) · 点击定位K线</div>
            <div>主力净流入：<b>${fWan(it.main)}</b> (${fmtPct(it.main_pct)})</div>
            <div>超大单：${fWan(it.super)} | 大单：${fWan(it.large)}</div>
            <div>中单：${fWan(it.mid)} | 小单：${fWan(it.small)}</div>
            <div>区间累计主力：<b>${fWan(it.cum_main)}</b></div>
          `;
        },
      },
      grid: { left: 60, right: 62, top: 14, bottom: 22 },
      xAxis: {
        type: "category",
        data: dates,
        axisLine: { lineStyle: { color: "#334155" } },
        axisLabel: { color: "#94a3b8", fontSize: 10 },
      },
      yAxis: [
        {
          type: "value",
          splitLine: { lineStyle: { color: "rgba(51,65,85,0.35)" } },
          axisLabel: { color: "#94a3b8", fontSize: 10, formatter: (v) => fmtWan(v) },
        },
        {
          type: "value",
          splitLine: { show: false },
          axisLabel: { color: "#f59e0b", fontSize: 10, formatter: (v) => fmtWan(v) },
        },
      ],
      series: [
        { name: isEst ? "量价估算净流" : "主力净流入", type: "bar", data: mains, barMaxWidth: 16 },
        {
          name: isEst ? "累计估算净流" : "累计主力",
          type: "line",
          yAxisIndex: 1,
          data: cums,
          smooth: true,
          symbol: "none",
          lineStyle: { color: "#f59e0b", width: 2 },
        },
      ],
    });

    // 点击柱子或点击该日期所在列空白处，均可定位到上方K线
    state.flowChart.getZr().off("click");
    state.flowChart.getZr().on("click", (params) => {
      const pt = [params.offsetX, params.offsetY];
      if (state.flowChart.containPixel("grid", pt)) {
        const coord = state.flowChart.convertFromPixel({ seriesIndex: 0 }, pt);
        const idx = Array.isArray(coord) ? Math.round(coord[0]) : -1;
        if (idx >= 0 && idx < data.items.length) {
          focusDateOnKline(data.items[idx].time);
        }
      }
    });
    state.flowChart.resize();
  }

  // 图2：选中日期（默认最新交易日）的资金结构对比
  const selectedItem =
    (state.selectedFlowDate && data.items.find((x) => x.time === state.selectedFlowDate)) || data.latest;
  const lat = selectedItem;
  const isLatest = lat.time === data.latest.time;
  const tagTxt = isEst ? `量价估算 CMF ${fmtPct(lat.main_pct)}` : `主力 ${fmtPct(lat.main_pct)}`;
  $("flowLatestDate").innerHTML = `${lat.time}（${tagTxt}）${
    isLatest ? "" : ' <button class="btn btn-ghost btn-xs" style="margin-left:4px;" onclick="resetFlowFocus()">回最新</button>'
  }`;
  const rows = isEst
    ? [
        { label: "估算主动买盘", val: lat.super, pct: lat.super_pct },
        { label: "估算主动卖盘", val: lat.large, pct: -lat.large_pct },
        { label: "当日估算净流", val: lat.main, pct: lat.main_pct },
      ]
    : [
        { label: "超大单", val: lat.super, pct: lat.super_pct },
        { label: "大单", val: lat.large, pct: lat.large_pct },
        { label: "中单", val: lat.mid, pct: lat.mid_pct },
        { label: "小单", val: lat.small, pct: lat.small_pct },
      ];
  const maxAbs = Math.max(...rows.map((r) => Math.abs(r.val)), 1);

  $("flowStructBars").innerHTML = rows
    .map((r) => {
      const cls = r.val >= 0 ? "up" : "down";
      const width = Math.max(4, Math.round((Math.abs(r.val) / maxAbs) * 100));
      return `
        <div class="struct-row">
          <div class="struct-meta">
            <span>${r.label}</span>
            <span class="${cls}"><strong>${fWan(r.val)}</strong> <span class="muted">(${fmtPct(r.pct)})</span></span>
          </div>
          <div class="struct-track">
            <div class="struct-fill ${cls}" style="width:${width}%"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

async function loadSectorFlow(forceRefresh = false, days = state.sectorDays) {
  state.sectorDays = days;
  document.querySelectorAll(".period-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.days) === days));

  const btn = $("refreshSectorBtn");
  btn.textContent = days === 1 ? "加载中..." : `计算${days}日数据...`;
  btn.disabled = true;
  try {
    const data = await apiGet(`/api/sector_flow?days=${days}&refresh=${forceRefresh ? 1 : 0}`);
    state.sectorFlowData = data;
    renderSectorFlow();
  } catch (err) {
    console.error("loadSectorFlow failed:", err);
  } finally {
    btn.textContent = "刷新资金";
    btn.disabled = false;
  }
}

function renderSectorFlow() {
  const data = state.sectorFlowData;
  if (!data) return;
  const label = data.days === 1 ? "今日" : `近${data.days}日`;
  $("inflowTitle").textContent = `${label}主力净流入 TOP 15 行业`;
  $("outflowTitle").textContent = `${label}主力净流出 TOP 12 行业`;
  $("sectorUpdatedAt").textContent = `周期：${label} · 更新时间 ${data.updated_at || "--"} · 数据来源：新浪行业资金流`;

  const renderTable = (elId, list) => {
    $(elId).innerHTML = (list || [])
      .map(
        (s) => `
        <tr>
          <td><strong>${s.name}</strong></td>
          <td class="${colorClass(s.change_pct)}">${fmtPct(s.change_pct)}</td>
          <td class="${colorClass(s.main_yi)}"><strong>${s.main_yi > 0 ? "+" : ""}${s.main_yi.toFixed(2)}亿</strong></td>
          <td class="muted">${s.inflow_days || "--"}</td>
          <td class="muted">${s.leader || "--"}</td>
        </tr>`
      )
      .join("");
  };

  renderTable("sectorInflowBody", data.inflow);
  renderTable("sectorOutflowBody", data.outflow);

  if (window.echarts) {
    const drawBar = (domId, chartKey, list, color) => {
      const dom = $(domId);
      if (!state[chartKey]) {
        state[chartKey] = echarts.init(dom);
        new ResizeObserver(() => state[chartKey] && state[chartKey].resize()).observe(dom);
      }
      const top10 = (list || []).slice(0, 10).reverse();
      state[chartKey].setOption({
        backgroundColor: "transparent",
        tooltip: {
          trigger: "axis",
          appendToBody: true,
          confine: true,
          extraCssText: "z-index: 9999; pointer-events: none;",
          axisPointer: { type: "shadow" },
          backgroundColor: "#1a2436",
          borderColor: "#33486b",
          textStyle: { color: "#e5e7eb", fontSize: 11 },
        },
        grid: { left: 76, right: 44, top: 8, bottom: 20 },
        xAxis: {
          type: "value",
          splitLine: { lineStyle: { color: "rgba(51,65,85,0.35)" } },
          axisLabel: { color: "#94a3b8", fontSize: 10, formatter: "{value}亿" },
        },
        yAxis: {
          type: "category",
          data: top10.map((x) => x.name),
          axisLine: { lineStyle: { color: "#334155" } },
          axisLabel: { color: "#e5e7eb", fontSize: 11 },
        },
        series: [
          {
            type: "bar",
            data: top10.map((x) => x.main_yi),
            itemStyle: { color, borderRadius: [0, 4, 4, 0] },
            barMaxWidth: 16,
          },
        ],
      });
      state[chartKey].resize();
    };

    drawBar("sectorInflowChart", "sectorInChart", data.inflow, "#ef4444");
    drawBar("sectorOutflowChart", "sectorOutChart", data.outflow, "#10b981");
  }
}

function fmtYi(v) {
  if (v === null || v === undefined || isNaN(v)) return "--";
  const sign = v > 0 ? "+" : "";
  return `${sign}${Number(v).toFixed(2)}亿`;
}

async function loadNationalTeam(forceRefresh = false) {
  const btn = $("refreshNtBtn");
  btn.textContent = "加载中...";
  btn.disabled = true;
  try {
    const data = await apiGet(`/api/national_team?refresh=${forceRefresh ? 1 : 0}`);
    state.ntData = data;
    renderNationalTeam();
  } catch (err) {
    console.error("loadNationalTeam failed:", err);
  } finally {
    btn.textContent = "刷新宽基数据";
    btn.disabled = false;
  }
}

function renderNationalTeam() {
  const data = state.ntData;
  if (!data) return;

  const badge = $("ntResonanceBadge");
  badge.textContent = data.resonance_text || "观察中";
  badge.className = `trend-badge ${data.resonance_tag || "neutral"}`;
  $("ntUpdatedAt").textContent = `最新资金日 ${data.latest_date || "--"} · 更新时间 ${data.updated_at || "--"} · 多只宽基同步放量净流入可作护盘共振参考`;

  $("ntLatestNet").textContent = fmtYi(data.latest_net_yi);
  $("ntLatestNet").className = `kpi-val ${colorClass(data.latest_net_yi)}`;
  $("ntInflowCnt").textContent = `${data.inflow_count} / ${data.total_count} 只`;
  $("ntInflowCnt").className = `kpi-val ${data.inflow_count >= 9 ? "up" : data.inflow_count <= 5 ? "down" : ""}`;
  $("ntSum5").textContent = fmtYi(data.sum5_yi);
  $("ntSum5").className = `kpi-val ${colorClass(data.sum5_yi)}`;
  $("ntSum20").textContent = fmtYi(data.sum20_yi);
  $("ntSum20").className = `kpi-val ${colorClass(data.sum20_yi)}`;
  $("ntTotalAmt").textContent = `${Number(data.total_amount_yi || 0).toFixed(1)}亿`;

  $("ntTableBody").innerHTML = (data.etfs || [])
    .map(
      (e) => `
      <tr class="nt-row-clickable" onclick="selectStock('${e.code}')">
        <td><strong>${e.name}</strong> <span class="muted">${e.code}</span></td>
        <td><span class="code-badge">${e.index}</span></td>
        <td class="${colorClass(e.change_pct)}">${e.price ? e.price.toFixed(3) : "--"}</td>
        <td class="${colorClass(e.change_pct)}">${fmtPct(e.change_pct)}</td>
        <td>${e.amount_yi.toFixed(2)}亿</td>
        <td class="${colorClass(e.latest_net_yi)}"><strong>${fmtYi(e.latest_net_yi)}</strong></td>
        <td class="${colorClass(e.sum5_yi)}">${fmtYi(e.sum5_yi)}</td>
        <td class="${colorClass(e.sum20_yi)}">${fmtYi(e.sum20_yi)}</td>
      </tr>`
    )
    .join("");

  if (window.echarts) {
    // 左图：近20日16只宽基合计主力净流入柱状图 + 累计曲线
    const dDom = $("ntDailyChart");
    if (!state.ntDailyChart) {
      state.ntDailyChart = echarts.init(dDom);
      new ResizeObserver(() => state.ntDailyChart && state.ntDailyChart.resize()).observe(dDom);
    }
    const daily = data.daily || [];
    state.ntDailyChart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        appendToBody: true,
        confine: true,
        extraCssText: "z-index: 9999; pointer-events: none;",
        backgroundColor: "#1a2436",
        borderColor: "#33486b",
        textStyle: { color: "#e5e7eb", fontSize: 11 },
        formatter: (params) => {
          const it = daily[params[0].dataIndex];
          return `
            <div style="font-weight:600;margin-bottom:4px;">${it.time}</div>
            <div>16只合计主力净流入：<b>${fmtYi(it.net_yi)}</b></div>
            <div>同步净流入只数：<b>${it.inflow_count} / ${it.total_count} 只</b></div>
            <div>20日累计净流入：<b>${fmtYi(it.cum_yi)}</b></div>
          `;
        },
      },
      grid: { left: 52, right: 54, top: 18, bottom: 24 },
      xAxis: {
        type: "category",
        data: daily.map((x) => x.time.slice(5)),
        axisLine: { lineStyle: { color: "#334155" } },
        axisLabel: { color: "#94a3b8", fontSize: 10 },
      },
      yAxis: [
        {
          type: "value",
          splitLine: { lineStyle: { color: "rgba(51,65,85,0.35)" } },
          axisLabel: { color: "#94a3b8", fontSize: 10, formatter: "{value}亿" },
        },
        {
          type: "value",
          splitLine: { show: false },
          axisLabel: { color: "#f59e0b", fontSize: 10, formatter: "{value}亿" },
        },
      ],
      series: [
        {
          name: "日净流入",
          type: "bar",
          barMaxWidth: 18,
          data: daily.map((x) => ({
            value: x.net_yi,
            itemStyle: { color: x.net_yi >= 0 ? "#ef4444" : "#10b981", borderRadius: [2, 2, 0, 0] },
          })),
        },
        {
          name: "累计净流入",
          type: "line",
          yAxisIndex: 1,
          smooth: true,
          symbol: "circle",
          symbolSize: 4,
          lineStyle: { color: "#f59e0b", width: 2 },
          itemStyle: { color: "#f59e0b" },
          data: daily.map((x) => x.cum_yi),
        },
      ],
    });
    state.ntDailyChart.resize();

    // 右图：16只宽基最新日净流入横向条状图
    const bDom = $("ntBarChart");
    if (!state.ntBarChart) {
      state.ntBarChart = echarts.init(bDom);
      new ResizeObserver(() => state.ntBarChart && state.ntBarChart.resize()).observe(bDom);
    }
    const sortedEtfs = [...(data.etfs || [])].reverse();
    state.ntBarChart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        appendToBody: true,
        confine: true,
        extraCssText: "z-index: 9999; pointer-events: none;",
        axisPointer: { type: "shadow" },
        backgroundColor: "#1a2436",
        borderColor: "#33486b",
        textStyle: { color: "#e5e7eb", fontSize: 11 },
      },
      grid: { left: 112, right: 44, top: 8, bottom: 20 },
      xAxis: {
        type: "value",
        splitLine: { lineStyle: { color: "rgba(51,65,85,0.35)" } },
        axisLabel: { color: "#94a3b8", fontSize: 10, formatter: "{value}亿" },
      },
      yAxis: {
        type: "category",
        data: sortedEtfs.map((x) => x.name.replace("ETF", "")),
        axisLine: { lineStyle: { color: "#334155" } },
        axisLabel: { color: "#e5e7eb", fontSize: 10 },
      },
      series: [
        {
          name: "最新日净流入(亿)",
          type: "bar",
          barMaxWidth: 12,
          data: sortedEtfs.map((x) => ({
            value: x.latest_net_yi,
            itemStyle: { color: x.latest_net_yi >= 0 ? "#ef4444" : "#10b981", borderRadius: 2 },
          })),
        },
      ],
    });
    state.ntBarChart.resize();
  }
}

async function loadGlobalIndices(forceRefresh = false) {
  const btn = $("refreshGlobalBtn");
  btn.textContent = "刷新中...";
  btn.disabled = true;
  try {
    const data = await apiGet(`/api/global_indices?refresh=${forceRefresh ? 1 : 0}`);
    state.globalData = data;
    renderGlobalIndices();
  } catch (e) {
    console.error("loadGlobalIndices failed:", e);
  } finally {
    btn.textContent = "刷新全球行情";
    btn.disabled = false;
  }
}

function renderGlobalIndices() {
  const data = state.globalData;
  if (!data) return;

  const badge = $("globalTempBadge");
  const up = data.up_count || 0;
  const dn = data.down_count || 0;
  if (up > dn + 2) {
    badge.textContent = `全球偏暖 · ${up}涨 / ${dn}跌`;
    badge.className = "trend-badge bull";
  } else if (dn > up + 2) {
    badge.textContent = `全球偏弱 · ${up}涨 / ${dn}跌`;
    badge.className = "trend-badge bear";
  } else {
    badge.textContent = `全球分化 · ${up}涨 / ${dn}跌`;
    badge.className = "trend-badge neutral";
  }
  $("globalUpdatedAt").textContent = `更新时间 ${data.updated_at || "--"} · 点击A股核心指数可直达K线`;

  const renderRows = (elId, list) => {
    $(elId).innerHTML = (list || [])
      .map((x) => {
        const cls = colorClass(x.change_pct);
        const clickAttr = x.clickable ? `onclick="selectStock('${x.symbol}')"` : "";
        const clickCls = x.clickable ? "clickable" : "";
        const clickHint = x.clickable ? '<span class="muted" style="font-size:10px;">K线 ›</span>' : "";
        return `
          <div class="global-idx-row ${clickCls}" ${clickAttr}>
            <div class="global-idx-name"><span>${x.name}</span>${clickHint}</div>
            <div class="global-idx-price ${cls}">${x.price ? x.price.toFixed(2) : "--"}</div>
            <div class="global-idx-chg ${cls}">${x.change > 0 ? "+" : ""}${x.change.toFixed(2)} (${fmtPct(x.change_pct)})</div>
          </div>`;
      })
      .join("");
  };

  const g = data.groups || {};
  renderRows("globalChinaGrid", g.china);
  renderRows("globalAmericasGrid", g.americas);
  renderRows("globalApacGrid", g.apac);
  renderRows("globalEuropeGrid", g.europe);

  if (window.echarts) {
    const dom = $("globalBarChart");
    if (!state.globalBarChart) {
      state.globalBarChart = echarts.init(dom);
      new ResizeObserver(() => state.globalBarChart && state.globalBarChart.resize()).observe(dom);
    }
    // 按市场分组顺序排列（中国/港股 -> 美洲 -> 亚太 -> 欧洲），同一市场紧挨在一起
    const ordered = [
      ...(g.china || []).map((x) => ({ ...x, mkt: "中国/港股" })),
      ...(g.americas || []).map((x) => ({ ...x, mkt: "美洲" })),
      ...(g.apac || []).map((x) => ({ ...x, mkt: "亚太" })),
      ...(g.europe || []).map((x) => ({ ...x, mkt: "欧洲" })),
    ];
    state.globalBarChart.setOption({
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        appendToBody: true,
        confine: true,
        extraCssText: "z-index: 9999; pointer-events: none;",
        axisPointer: { type: "shadow" },
        backgroundColor: "#1a2436",
        borderColor: "#33486b",
        textStyle: { color: "#e5e7eb", fontSize: 11 },
        formatter: (params) => {
          const it = ordered[params[0].dataIndex];
          return `<b>${it.name}</b> <span style="color:#94a3b8;">(${it.mkt})</span><br/>点位：${it.price.toFixed(2)}<br/>涨跌：${fmtPct(it.change_pct)}`;
        },
      },
      grid: { left: 46, right: 20, top: 14, bottom: 52 },
      xAxis: {
        type: "category",
        data: ordered.map((x) => x.name),
        axisLine: { lineStyle: { color: "#334155" } },
        axisLabel: { color: "#cbd5e1", fontSize: 10, rotate: 28, interval: 0 },
      },
      yAxis: {
        type: "value",
        splitLine: { lineStyle: { color: "rgba(51,65,85,0.35)" } },
        axisLabel: { color: "#94a3b8", fontSize: 10, formatter: "{value}%" },
      },
      series: [
        {
          type: "bar",
          barMaxWidth: 24,
          data: ordered.map((x) => ({
            value: x.change_pct,
            itemStyle: {
              color: x.change_pct >= 0 ? "#ef4444" : "#10b981",
              borderRadius: x.change_pct >= 0 ? [3, 3, 0, 0] : [0, 0, 3, 3],
            },
          })),
        },
      ],
    });
    state.globalBarChart.resize();
  }
}

async function loadWatchlist(scan = false) {
  const btn = $("scanBtn");
  const txt = btn ? btn.querySelector(".sync-text") : null;
  if (scan && btn) {
    btn.classList.add("loading");
    btn.disabled = true;
    if (txt) txt.textContent = "正在刷新并扫描...";
  }
  try {
    const data = await apiGet(`/api/watchlist?scan=${scan ? 1 : 0}`);
    state.watchlist = data.items || [];
    renderWatchlist();
  } catch (err) {
    console.error("loadWatchlist failed:", err);
  } finally {
    if (scan && btn) {
      btn.classList.remove("loading");
      btn.disabled = false;
      if (txt) txt.textContent = "刷新行情/信号";
    }
  }
}

function detectMarket(code) {
  const c = String(code || "").trim();
  if (/^\d{5}$/.test(c)) return "HK";
  if (/^[A-Za-z]/.test(c) && !/^(sh|sz|bj)\d{6}$/i.test(c)) return "US";
  return "CN";
}

function renderWatchlist() {
  $("watchlistCount").textContent = `${state.watchlist.length}`;
  const filter = state.wlMarketFilter || "ALL";
  const filtered = state.watchlist.filter((item) => filter === "ALL" || detectMarket(item.code) === filter);

  if (!filtered.length) {
    const labelMap = { CN: "A股", HK: "港股", US: "美股" };
    $("watchlistContainer").innerHTML = `<div class="muted" style="padding:14px 6px;font-size:12px;">当前「${labelMap[filter] || "自选"}」分组暂无股票，可在上方搜索添加。</div>`;
    return;
  }

  $("watchlistContainer").innerHTML = filtered
    .map((item) => {
      const cls = colorClass(item.change_pct);
      const isActive = item.code === state.currentCode;
      const sig = item.latest_signal;
      const mkt = detectMarket(item.code);
      const cur = mkt === "US" ? "$" : (mkt === "HK" ? "HK$" : "");
      const mktBadge =
        mkt === "US"
          ? '<span class="sig-pill sig-sell1" style="margin-left:4px;font-size:9px;padding:0 4px;">US</span>'
          : mkt === "HK"
          ? '<span class="sig-pill sig-buy2" style="margin-left:4px;font-size:9px;padding:0 4px;">HK</span>'
          : "";
      const amtUnit = mkt === "US" ? "亿美元" : (mkt === "HK" ? "亿港元" : "亿");
      const trendHtml = item.trend
        ? `<span class="trend-badge ${item.trend_tag}" style="font-size:10px;padding:1px 6px;">${item.trend.slice(0, 6)}</span>`
        : `<span class="muted">${item.amount_yi ? item.amount_yi + amtUnit : ""}</span>`;
      const sigHtml = sig
        ? `<span class="muted">${sig.time.slice(5)} ${sig.label}</span>`
        : `<span class="${cls}">${fmtPct(item.change_pct)}</span>`;

      return `
        <div class="wl-card ${isActive ? "active" : ""}"
             onclick="selectStock('${item.code}')"
             oncontextmenu="openWlMenu(event, '${item.code}', '${item.name}')">
          <div class="wl-top">
            <div>
              <span class="wl-name">${item.name}</span>
              <span class="wl-code">${item.code}</span>${mktBadge}
            </div>
            <span class="wl-price ${cls}">${item.price ? cur + item.price.toFixed(2) : "--"}</span>
          </div>
          <div class="wl-bottom">
            ${trendHtml}
            ${sigHtml}
          </div>
        </div>
      `;
    })
    .join("");
}

let ctxTargetCode = "";
let ctxTargetType = "watchlist";
window.openWlMenu = function (e, code, name) {
  e.preventDefault();
  ctxTargetType = "watchlist";
  ctxTargetCode = code;
  const menu = $("wlContextMenu");
  $("wlCtxRemove").textContent = `删除自选：${name}`;
  menu.style.left = `${Math.min(e.clientX, window.innerWidth - 160)}px`;
  menu.style.top = `${Math.min(e.clientY, window.innerHeight - 50)}px`;
  menu.classList.remove("hidden");
};

window.openPosMenu = function (e, code, name) {
  e.preventDefault();
  ctxTargetType = "position";
  ctxTargetCode = code;
  const menu = $("wlContextMenu");
  $("wlCtxRemove").textContent = `删除持仓：${name}`;
  menu.style.left = `${Math.min(e.clientX, window.innerWidth - 160)}px`;
  menu.style.top = `${Math.min(e.clientY, window.innerHeight - 50)}px`;
  menu.classList.remove("hidden");
};

window.resetFlowFocus = function () {
  state.selectedFlowDate = null;
  renderChart();
  renderFundFlow();
};

window.selectStock = function (code) {
  if (state.currentView !== "stock") {
    switchTopView("stock");
  }
  loadStock(code, false);
};

function switchTopView(viewName) {
  state.currentView = viewName;
  document.querySelectorAll(".top-tab").forEach((b) => b.classList.toggle("active", b.dataset.view === viewName));
  document.querySelectorAll(".main-view").forEach((v) => v.classList.toggle("active", v.id === `view-${viewName}`));
  if (viewName === "market") {
    if (!state.sectorFlowData) loadSectorFlow(false);
    setTimeout(() => {
      if (state.sectorInChart) state.sectorInChart.resize();
      if (state.sectorOutChart) state.sectorOutChart.resize();
    }, 50);
  }
  if (viewName === "national") {
    if (!state.ntData) loadNationalTeam(false);
    setTimeout(() => {
      if (state.ntDailyChart) state.ntDailyChart.resize();
      if (state.ntBarChart) state.ntBarChart.resize();
    }, 50);
  }
  if (viewName === "global") {
    if (!state.globalData) loadGlobalIndices(false);
    setTimeout(() => {
      if (state.globalBarChart) state.globalBarChart.resize();
    }, 50);
  }
  if (viewName === "hot") {
    if (!state.hotOverview) loadHotOverview(false, state.hotDays);
    if (!state.hotRelatedData) loadHotRelated(false, Math.max(3, state.hotDays));
  }
}

async function loadHotOverview(forceRefresh = false, days = state.hotDays) {
  state.hotDays = days;
  document.querySelectorAll(".hot-days-btn").forEach((b) => b.classList.toggle("active", Number(b.dataset.hdays) === days));
  const btn = $("refreshHotBtn");
  if (btn) btn.textContent = "加载中...";
  try {
    const data = await apiGet(`/api/hot_topics?days=${days}&refresh=${forceRefresh ? 1 : 0}`);
    state.hotOverview = data;
    renderHotOverview();
    const words = data.words || [];
    if (words.length) {
      const targetId = words.some((w) => w.id === state.hotSelectedId) ? state.hotSelectedId : words[0].id;
      loadHotDetail(targetId, forceRefresh);
    }
  } catch (e) {
    console.error("loadHotOverview failed:", e);
  } finally {
    if (btn) btn.textContent = "刷新热点";
  }
}

function renderHotOverview() {
  const data = state.hotOverview;
  if (!data) return;
  const words = data.words || [];
  const dLabel = data.days === 1 ? "今日" : `近${data.days}日`;
  $("hotMetaInfo").textContent = `${dLabel}已聚合 ${data.total_news || 0} 条 7×24 财经快讯 · 更新于 ${data.updated_at || "--"}`;

  if (!words.length) {
    $("hotWordCloud").innerHTML = '<div class="muted" style="font-size:12px;">暂无热点数据，请切换「近3日」或点击刷新。</div>';
    $("hotTopList").innerHTML = "";
    return;
  }

  // 生成视觉词云（按热度映射字号 13px ~ 24px）
  const maxH = Math.max(...words.map((w) => w.heat), 80);
  const minH = Math.min(...words.map((w) => w.heat), 40);
  const span = Math.max(1, maxH - minH);

  // 轻微交错排序让词云更自然（大词居中、中小词环绕）
  const ordered = [];
  words.forEach((w, i) => {
    if (i % 2 === 0) ordered.push(w);
    else ordered.unshift(w);
  });

  $("hotWordCloud").innerHTML = ordered
    .map((w) => {
      const ratio = (w.heat - minH) / span;
      const fs = Math.round(13 + ratio * 10);
      const isAct = w.id === state.hotSelectedId;
      return `
        <button type="button"
                class="hot-word-chip ${w.mood || "neutral"} ${isAct ? "active" : ""}"
                style="font-size:${fs}px;"
                onclick="selectHotTopic('${w.id}')"
                title="${w.name}：${w.news_count}条快讯（${w.high_count}条偏高影响）">
          <span>${w.name}</span>
          <span class="hot-word-score">${w.heat}</span>
        </button>`;
    })
    .join("");

  $("hotTopList").innerHTML = words
    .slice(0, 10)
    .map(
      (w, idx) => `
      <div class="hot-top-row ${w.id === state.hotSelectedId ? "active" : ""}" onclick="selectHotTopic('${w.id}')">
        <div style="display:flex;align-items:center;gap:8px;min-width:0;">
          <span class="${idx < 3 ? "up" : "muted"}" style="font-weight:700;width:16px;">${idx + 1}</span>
          <strong style="white-space:nowrap;">${w.name}</strong>
          <span class="muted" style="font-size:11px;">${w.news_count}条快讯</span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-shrink:0;">
          ${w.main_yi ? `<span class="${colorClass(w.main_yi)}" style="font-size:11px;">${w.main_yi > 0 ? "+" : ""}${w.main_yi}亿</span>` : ""}
          <span class="hot-pill ${w.mood === "bull" ? "sent-bull" : w.mood === "bear" ? "sent-bear" : "sent-neutral"}">热度 ${w.heat}</span>
        </div>
      </div>`
    )
    .join("");
}

window.selectHotTopic = function (topicId) {
  state.hotSelectedId = topicId;
  renderHotOverview();
  loadHotDetail(topicId, false);
};

async function loadHotDetail(topicId, forceRefresh = false) {
  state.hotSelectedId = topicId;
  renderHotOverview();
  const cacheKey = `${topicId}:${state.hotDays}`;
  if (!forceRefresh && state.hotDetailCache[cacheKey]) {
    renderHotDetail(state.hotDetailCache[cacheKey]);
    return;
  }
  $("hotDetailTitle").textContent = "正在拆解热点逻辑...";
  $("hotReasonsGrid").innerHTML = '<div class="muted" style="font-size:12px;grid-column:span 2;padding:10px 0;">正在提炼 4 条关键爆火原因与关联个股行情...</div>';
  $("hotStocksBody").innerHTML = "";
  $("hotEventsList").innerHTML = "";
  try {
    const detail = await apiGet(
      `/api/hot_topics/detail?topic=${encodeURIComponent(topicId)}&days=${state.hotDays}&refresh=${forceRefresh ? 1 : 0}`
    );
    state.hotDetailCache[cacheKey] = detail;
    renderHotDetail(detail);
  } catch (e) {
    $("hotReasonsGrid").innerHTML = `<div class="down" style="font-size:12px;grid-column:span 2;">加载失败：${e.message}</div>`;
  }
}

function renderHotDetail(d) {
  if (!d) return;
  $("hotDetailTitle").textContent = d.name || "--";
  $("hotDetailBadge").textContent = `${d.news_count || 0} 条快讯 · ${d.high_count || 0} 条偏高影响`;
  $("hotReasonSource").textContent = d.reason_source || "";

  const reasons = d.reasons || [];
  $("hotReasonsGrid").innerHTML = reasons.length
    ? reasons
        .map((r, i) => {
          const sCls = r.sentiment === "利好" ? "sent-bull" : r.sentiment === "利空" ? "sent-bear" : "sent-neutral";
          const cardCls = r.sentiment === "利好" ? "is-bull" : r.sentiment === "利空" ? "is-bear" : "is-neutral";
          return `
            <div class="hot-reason-card ${cardCls}">
              <div class="hot-reason-head">
                <span class="muted" style="font-size:10.5px;">${i + 1}. ${r.tag || "关键逻辑"}</span>
                <span class="hot-pill ${sCls}">${r.sentiment || "中性"}</span>
              </div>
              <div class="hot-reason-title">${r.title || ""}</div>
              <div class="hot-reason-detail">${r.detail || ""}</div>
            </div>`;
        })
        .join("")
    : '<div class="muted" style="font-size:12px;grid-column:span 2;">暂无关键总结</div>';

  const stocks = d.stocks || [];
  $("hotStocksBody").innerHTML = stocks.length
    ? stocks
        .map((s) => {
          const cls = colorClass(s.change_pct);
          const cur = s.market === "US" ? "$" : s.market === "HK" ? "HK$" : "";
          const roleTag =
            s.role === "持仓"
              ? '<span class="hot-pill impact-high" style="margin-left:5px;">持仓</span>'
              : s.role === "自选"
              ? '<span class="hot-pill sent-neutral" style="margin-left:5px;">自选</span>'
              : "";
          return `
            <tr style="cursor:pointer;" onclick="selectStock('${s.code}')">
              <td><strong>${s.name}</strong> <span class="muted">${s.code}</span>${roleTag}</td>
              <td class="${cls}"><strong>${cur}${Number(s.price || 0).toFixed(2)}</strong></td>
              <td class="${cls}"><strong>${fmtPct(s.change_pct)}</strong></td>
              <td>${s.amount_yi ? s.amount_yi + "亿" : "--"}</td>
              <td>${s.turnover ? s.turnover.toFixed(2) + "%" : "--"}</td>
            </tr>`;
        })
        .join("")
    : '<tr><td colspan="5" class="muted">暂无关联个股实时行情</td></tr>';

  const events = d.events || [];
  $("hotEventsList").innerHTML = events.length
    ? events
        .map((ev) => {
          const impCls = ev.impact === "偏高" ? "impact-high" : "impact-normal";
          const sentCls = ev.sentiment === "利好" ? "sent-bull" : ev.sentiment === "利空" ? "sent-bear" : "sent-neutral";
          const titleHtml = ev.url
            ? `<a class="hot-event-title" href="${ev.url}" target="_blank" rel="noopener">${ev.title} ↗</a>`
            : `<div class="hot-event-title">${ev.title}</div>`;
          const impCardCls =
            ev.impact === "偏高"
              ? ev.sentiment === "利好"
                ? "high-impact high-bull"
                : ev.sentiment === "利空"
                ? "high-impact high-bear"
                : "high-impact"
              : "";
          return `
            <div class="hot-event-card ${impCardCls}">
              <div class="hot-event-meta">
                <span class="muted">${ev.time}</span>
                <span class="hot-pill ${impCls}">影响：${ev.impact}</span>
                <span class="hot-pill ${sentCls}">${ev.sentiment}</span>
                <span class="muted">${ev.category}</span>
              </div>
              ${titleHtml}
              <div class="hot-event-summary">${ev.summary}</div>
            </div>`;
        })
        .join("")
    : '<div class="muted" style="font-size:12px;padding:8px 0;">该周期内暂无更多相关快讯</div>';
}

async function loadHotRelated(forceRefresh = false, days = state.hotDays) {
  try {
    const data = await apiGet(`/api/hot_topics/related?days=${days}&refresh=${forceRefresh ? 1 : 0}`);
    state.hotRelatedData = data;
    if ($("hotRelatedBadge")) $("hotRelatedBadge").textContent = `${data.total || 0}`;
    renderHotRelated();
  } catch (e) {
    console.error("loadHotRelated failed:", e);
  }
}

function renderHotRelated() {
  const data = state.hotRelatedData;
  const box = $("hotRelatedTimeline");
  if (!box) return;
  if (!data || !data.items || !data.items.length) {
    box.innerHTML =
      '<div class="market-card"><div class="muted" style="font-size:12px;">当前周期内暂无与你的持仓或自选股直接相关的驱动事件，可切换「近3日」或「近7日」查看。</div></div>';
    return;
  }

  let items = data.items;
  if (state.hotRelFilter === "position") {
    items = items.filter((x) => x.has_position);
  } else if (state.hotRelFilter === "high") {
    items = items.filter((x) => x.impact === "偏高");
  }

  $("hotRelatedSummary").textContent = `共匹配 ${data.total} 条与你相关事件（其中偏高影响 ${data.high_count} 条）· 当前显示 ${items.length} 条`;

  if (!items.length) {
    box.innerHTML = '<div class="market-card"><div class="muted" style="font-size:12px;">当前筛选条件下暂无匹配事件。</div></div>';
    return;
  }

  box.innerHTML = items
    .map((ev) => {
      const impCls = ev.impact === "偏高" ? "impact-high" : "impact-normal";
      const sentCls = ev.sentiment === "利好" ? "sent-bull" : ev.sentiment === "利空" ? "sent-bear" : "sent-neutral";
      const titleHtml = ev.url
        ? `<a class="hot-event-title" href="${ev.url}" target="_blank" rel="noopener">${ev.title} ↗</a>`
        : `<div class="hot-event-title">${ev.title}</div>`;
      const stockTags = (ev.related_stocks || [])
        .map(
          (st) => `
          <span class="hot-stock-tag ${st.role === "持仓" ? "is-pos" : ""}" onclick="selectStock('${st.code}')">
            <strong>${st.name}</strong>
            <span>${st.role}</span>
            <span style="opacity:0.75;font-size:10px;">· ${st.reason}</span>
          </span>`
        )
        .join("");
      const impCardCls =
        ev.impact === "偏高"
          ? ev.sentiment === "利好"
            ? "high-impact high-bull"
            : ev.sentiment === "利空"
            ? "high-impact high-bear"
            : "high-impact"
          : "";
      return `
        <div class="hot-event-card ${impCardCls}">
          <div class="hot-event-meta">
            <span class="muted"><strong>${ev.time}</strong></span>
            <span class="hot-pill ${impCls}">影响：${ev.impact}</span>
            <span class="hot-pill ${sentCls}">${ev.sentiment}</span>
            <span class="hot-pill sent-neutral">${ev.match_type}</span>
            <span class="muted">${ev.category}</span>
          </div>
          ${titleHtml}
          <div class="hot-event-summary">${ev.summary}</div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:4px;">${stockTags}</div>
        </div>`;
    })
    .join("");
}

window.removeStock = async function (code) {
  await apiDelete(`/api/watchlist/${code}`);
  await loadWatchlist(false);
};

async function loadPositions() {
  try {
    const res = await apiGet("/api/positions");
    state.positions = res.items || [];
    state.positionsSummary = res.summary || {};
    renderPositions();
  } catch (e) {
    console.error("loadPositions failed:", e);
  }
}

function fmtMoney(v) {
  if (v === null || v === undefined || isNaN(v)) return "--";
  const sign = v > 0 ? "+" : "";
  if (Math.abs(v) >= 10000) return `${sign}${(v / 10000).toFixed(2)}万`;
  return `${sign}${Number(v).toFixed(0)}元`;
}

function renderPositions() {
  const items = state.positions || [];
  const s = state.positionsSummary || {};
  const cntEl = $("positionsCount");
  if (cntEl) cntEl.textContent = `${items.length}`;

  if ($("posTotalVal")) {
    const tv = s.total_value || 0;
    $("posTotalVal").textContent = tv >= 10000 ? `${(tv / 10000).toFixed(2)}万` : `${tv.toFixed(0)}元`;
    $("posTotalPnl").textContent = items.length ? `${fmtMoney(s.total_pnl)} (${fmtPct(s.total_pnl_pct)})` : "--";
    $("posTotalPnl").className = colorClass(s.total_pnl);
    $("posTodayPnl").textContent = items.length ? fmtMoney(s.total_today_pnl) : "--";
    $("posTodayPnl").className = colorClass(s.total_today_pnl);
  }

  const box = $("positionsContainer");
  if (!box) return;
  if (!items.length) {
    box.innerHTML = '<div class="muted" style="padding:14px 6px;font-size:12px;line-height:1.6;">还没有录入持仓。<br/>点上方「+ 录入/修改持仓」添加后，K线会自动显示金色成本线，AI 也可一键体检。</div>';
    return;
  }

  box.innerHTML = items
    .map((p) => {
      const isAct = p.code === state.currentCode;
      const pCls = colorClass(p.pnl);
      const dCls = colorClass(p.change_pct);
      return `
        <div class="wl-card ${isAct ? "active" : ""}"
             onclick="selectStock('${p.code}')"
             oncontextmenu="openPosMenu(event, '${p.code}', '${p.name}')">
          <div class="wl-top">
            <div>
              <span class="wl-name">${p.name}</span>
              <span class="wl-code">${p.code}</span>
            </div>
            <span class="wl-price ${dCls}">${p.price ? p.price.toFixed(2) : "--"}</span>
          </div>
          <div class="pos-card-sub">
            <span>成本 ${p.cost.toFixed(2)} · ${p.shares}股</span>
            <span class="${pCls}"><strong>${fmtPct(p.pnl_pct)}</strong></span>
          </div>
          <div class="pos-card-ops">
            <span class="${pCls}">${fmtMoney(p.pnl)} <span class="muted">· 占比${p.weight_pct}%</span></span>
            <div style="display:flex;gap:4px;">
              <button class="btn btn-ghost btn-xs" onclick="event.stopPropagation(); openEditPosition('${p.code}')">改</button>
              <button class="btn btn-ghost btn-xs" onclick="event.stopPropagation(); deletePositionItem('${p.code}')">清</button>
            </div>
          </div>
        </div>
      `;
    })
    .join("");
}

window.openEditPosition = function (code) {
  const p = state.positions.find((x) => x.code === code);
  if (!p) return;
  $("posModalTitle").textContent = `修改持仓 · ${p.name}`;
  $("posCode").value = p.code;
  $("posName").value = p.name;
  $("posShares").value = p.shares;
  $("posCost").value = p.cost;
  $("posNote").value = p.note || "";
  $("positionModal").classList.remove("hidden");
};

window.deletePositionItem = async function (code) {
  await apiDelete(`/api/positions/${code}`);
  await loadPositions();
  if (state.currentCode === code) {
    await loadStock(state.currentCode, false);
  }
};

function renderAiVisual(mode, vis) {
  const box = $("aiVisualArea");
  if (!vis) {
    box.innerHTML = "";
    return;
  }

  if (mode === "market") {
    const idxs = vis.indices || [];
    const idxHtml = idxs.length
      ? `<div class="ai-idx-grid">${idxs
          .map(
            (x) => `
          <div class="ai-idx-card" onclick="selectStock('${x.code}')">
            <div class="ai-idx-name">${x.name}</div>
            <div class="ai-idx-price ${colorClass(x.change_pct)}">${x.price.toFixed(2)}</div>
            <div class="ai-idx-pct ${colorClass(x.change_pct)}">${fmtPct(x.change_pct)}</div>
          </div>`
          )
          .join("")}</div>`
      : "";

    const topIn = vis.top_inflow || [];
    const maxIn = Math.max(...topIn.map((x) => Math.abs(x.main_yi)), 1);
    const barHtml = topIn.length
      ? `
      <div class="ai-vis-card">
        <div class="ai-vis-title">
          <span>今日资金雷达 · 吸金 TOP 5 行业</span>
          <span class="muted" style="font-size:10px;">主力净流入</span>
        </div>
        <div class="ai-bar-list">
          ${topIn
            .map((x) => {
              const w = Math.max(8, Math.round((Math.abs(x.main_yi) / maxIn) * 100));
              return `
              <div class="ai-bar-row">
                <div class="ai-bar-meta">
                  <span><strong>${x.name}</strong> <span class="${colorClass(x.change_pct)}">${fmtPct(x.change_pct)}</span></span>
                  <span class="up"><strong>+${x.main_yi.toFixed(2)}亿</strong></span>
                </div>
                <div class="ai-bar-track"><div class="ai-bar-fill" style="width:${w}%"></div></div>
              </div>`;
            })
            .join("")}
        </div>
      </div>`
      : "";

    const ntPct = Math.round(((vis.nt_cnt || 0) / (vis.nt_total || 16)) * 100);
    const ntHtml = `
      <div class="ai-vis-card">
        <div class="ai-vis-title">
          <span>汪汪队 16 只宽基共振</span>
          <span class="trend-badge ${vis.nt_tag || "neutral"}" style="font-size:10px;">${vis.nt_text || "--"}</span>
        </div>
        <div class="ai-bar-meta" style="margin-bottom:5px;">
          <span class="muted">同步净流入 ${vis.nt_cnt || 0} / ${vis.nt_total || 16} 只</span>
          <span class="${colorClass(vis.nt_5d)}">近5日 ${fmtYi(vis.nt_5d)}</span>
        </div>
        <div class="ai-bar-track"><div class="ai-bar-fill blue" style="width:${ntPct}%"></div></div>
      </div>`;

    box.innerHTML = idxHtml + barHtml + ntHtml;
    return;
  }

  if (mode === "portfolio") {
    const s = vis.summary || {};
    const rows = vis.rows || [];
    const tv = s.total_value || 0;
    const sumHtml = `
      <div class="ai-idx-grid">
        <div class="ai-idx-card">
          <div class="ai-idx-name">总持仓市值</div>
          <div class="ai-idx-price">${tv >= 10000 ? (tv / 10000).toFixed(2) + "万" : tv.toFixed(0) + "元"}</div>
          <div class="ai-idx-pct muted">共 ${s.count || 0} 只标的</div>
        </div>
        <div class="ai-idx-card">
          <div class="ai-idx-name">累计浮盈亏</div>
          <div class="ai-idx-price ${colorClass(s.total_pnl)}">${fmtPct(s.total_pnl_pct)}</div>
          <div class="ai-idx-pct ${colorClass(s.total_pnl)}">${fmtMoney(s.total_pnl)} · 今日 ${fmtMoney(s.total_today_pnl)}</div>
        </div>
      </div>`;

    const barsHtml = rows.length
      ? `
      <div class="ai-vis-card">
        <div class="ai-vis-title"><span>持仓仓位占比 & 风控状态</span></div>
        <div class="ai-bar-list">
          ${rows
            .map(
              (r) => `
            <div class="ai-bar-row" style="cursor:pointer;" onclick="selectStock('${r.code}')">
              <div class="ai-bar-meta">
                <span><strong>${r.name}</strong> <span class="muted">${r.weight_pct}%</span></span>
                <span class="${colorClass(r.pnl_pct)}"><strong>${fmtPct(r.pnl_pct)}</strong> · 乖离${r.bias20 >= 0 ? "+" : ""}${r.bias20}%</span>
              </div>
              <div class="ai-bar-track"><div class="ai-bar-fill blue" style="width:${Math.max(6, Math.round(r.weight_pct))}%"></div></div>
            </div>`
            )
            .join("")}
        </div>
      </div>`
      : "";
    box.innerHTML = sumHtml + barsHtml;
    return;
  }

  if (mode === "stock") {
    box.innerHTML = `
      <div class="ai-idx-grid">
        <div class="ai-idx-card">
          <div class="ai-idx-name">${vis.name} (${vis.code})</div>
          <div class="ai-idx-price ${colorClass(vis.change_pct)}">${Number(vis.price || 0).toFixed(2)}</div>
          <div class="ai-idx-pct ${colorClass(vis.change_pct)}">${fmtPct(vis.change_pct)}</div>
        </div>
        <div class="ai-idx-card">
          <div class="ai-idx-name">生命线乖离 · 5日主力</div>
          <div class="ai-idx-price ${colorClass(vis.bias20)}">${vis.bias20 >= 0 ? "+" : ""}${Number(vis.bias20 || 0).toFixed(1)}%</div>
          <div class="ai-idx-pct ${colorClass(vis.sum5_val)}">5日资金 ${vis.sum5_str || "--"}</div>
        </div>
      </div>`;
  }
}

function formatAiPlainHtml(text) {
  let s = String(text || "");
  // 先转义 HTML 防止注入
  s = s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  // 去掉代码块围栏和水平分割线
  s = s.replace(/```[\w-]*\n?/g, "").replace(/^\s*[-*_]{3,}\s*$/gm, "");
  // 标题 ### 转为加粗小节
  s = s.replace(/^\s*#{1,6}\s*(.+)$/gm, "<strong>$1</strong>");
  // 引用符号 > 清理
  s = s.replace(/^\s*&gt;\s?/gm, "");
  // 无序列表 * / - 转为简洁圆点
  s = s.replace(/^\s*[\*\-]\s+/gm, "• ");
  // 行内 **粗体** 和 __粗体__ 转为加粗（不露星号）
  s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/__(.+?)__/g, "<strong>$1</strong>");
  // 行内 *斜体* / `代码` 去掉符号
  s = s.replace(/`([^`]+)`/g, "$1");
  s = s.replace(/(^|[^\w])\*([^*\n]+)\*([^\w]|$)/g, "$1$2$3");
  // 清理残余孤立星号和多余空行
  s = s.replace(/\*\*/g, "").replace(/\n{3,}/g, "\n\n").trim();
  return s;
}

function renderAiFollowups(mode) {
  const list = state.aiFollowups[mode] || [];
  $("aiFollowupArea").innerHTML = list
    .map((m) =>
      m.role === "user"
        ? `<div class="ai-msg user"><div class="ai-msg-body">${formatAiPlainHtml(m.body)}</div></div>`
        : `<div class="ai-msg"><div class="ai-msg-head"><span>${m.title}</span><span class="muted">${m.time}</span></div><div class="ai-msg-body">${formatAiPlainHtml(m.body)}</div></div>`
    )
    .join("");
}

const AI_PRESETS = {
  deepseek: { name: "DeepSeek", base_url: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  gemini: { name: "Gemini", base_url: "https://generativelanguage.googleapis.com/v1beta", model: "gemini-3.5-flash" },
  kimi: { name: "Kimi", base_url: "https://api.moonshot.cn/v1", model: "moonshot-v1-8k" },
  qwen: { name: "通义千问", base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", model: "qwen-plus" },
  openai: { name: "OpenAI", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  siliconflow: { name: "硅基流动", base_url: "https://api.siliconflow.cn/v1", model: "deepseek-ai/DeepSeek-V3" },
  ollama: { name: "本地 Ollama", base_url: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b" },
};

async function loadAiModels() {
  try {
    const res = await apiGet("/api/ai/models");
    state.aiModels = res.items || [];
    updateAiModelsUI();
  } catch (e) {
    console.error("loadAiModels failed:", e);
  }
}

function updateAiModelsUI() {
  const models = state.aiModels || [];
  const active = models.filter((m) => m.enabled && (m.has_key || (m.base_url || "").includes("127.0.0.1") || (m.base_url || "").includes("localhost")));
  const badge = $("aiModelCountBadge");
  if (badge) {
    if (!active.length) {
      badge.textContent = "本地引擎";
    } else if (active.length === 1) {
      badge.textContent = active[0].name;
    } else {
      badge.textContent = `${active.length} 模型会诊`;
    }
  }
  const sel = $("aiChatModelSelect");
  if (sel) {
    const prev = sel.value || "ALL";
    sel.innerHTML =
      `<option value="ALL">${active.length > 1 ? `全部 (${active.length})` : "全部模型"}</option>` +
      active.map((m) => `<option value="${m.id}">${m.name}</option>`).join("");
    if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
  }
  renderAiModelsModal();
}

function renderAiModelsModal() {
  const box = $("aiModelsList");
  if (!box) return;
  const models = state.aiModels || [];
  if (!models.length) {
    box.innerHTML =
      '<div class="muted" style="font-size:12px;padding:8px 2px;">还没有添加外部大模型，当前默认使用免费「本地四维研判」。下方点击预设可一键添加多个模型参与会诊。</div>';
    return;
  }
  box.innerHTML = models
    .map(
      (m) => `
      <div class="ai-model-row ${m.enabled ? "" : "disabled"}">
        <div class="ai-model-row-left">
          <input type="checkbox" ${m.enabled ? "checked" : ""} onchange="toggleAiModelEnabled('${m.id}', this.checked)" title="启用参与多模型会诊" />
          <div class="ai-model-row-info">
            <div class="ai-model-row-name">
              <span>${m.name}</span>
              <span class="muted" style="font-weight:400;font-size:11px;">${m.model}</span>
              ${m.has_key ? '<span class="sig-pill sig-sell1" style="font-size:9px;padding:0 5px;">已配Key</span>' : '<span class="muted" style="font-size:10px;">无Key</span>'}
            </div>
            <div class="ai-model-row-meta">${m.base_url}</div>
          </div>
        </div>
        <div style="display:flex;gap:4px;flex-shrink:0;">
          <button type="button" class="btn btn-ghost btn-xs" onclick="editAiModel('${m.id}')">编辑</button>
          <button type="button" class="btn btn-ghost btn-xs" onclick="deleteAiModelItem('${m.id}')">删除</button>
        </div>
      </div>`
    )
    .join("");
}

function resetAiModelForm() {
  $("aiEditId").value = "";
  $("aiFormTitle").textContent = "添加新模型";
  $("aiCancelEditBtn").classList.add("hidden");
  $("aiSaveModelBtn").textContent = "添加模型";
  $("aiDisplayName").value = "";
  $("aiModel").value = "";
  $("aiBaseUrl").value = "";
  $("aiApiKey").value = "";
  $("aiEnabled").checked = true;
}

window.editAiModel = function (mid) {
  const m = (state.aiModels || []).find((x) => x.id === mid);
  if (!m) return;
  $("aiEditId").value = m.id;
  $("aiFormTitle").textContent = `编辑模型：${m.name}`;
  $("aiCancelEditBtn").classList.remove("hidden");
  $("aiSaveModelBtn").textContent = "保存修改";
  $("aiDisplayName").value = m.name || "";
  $("aiModel").value = m.model || "";
  $("aiBaseUrl").value = m.base_url || "";
  $("aiApiKey").value = m.api_key_masked || "";
  $("aiEnabled").checked = Boolean(m.enabled);
};

window.toggleAiModelEnabled = async function (mid, enabled) {
  const res = await apiPut(`/api/ai/models/${mid}`, { enabled });
  state.aiModels = res.items || [];
  updateAiModelsUI();
};

window.deleteAiModelItem = async function (mid) {
  const res = await apiDelete(`/api/ai/models/${mid}`);
  state.aiModels = res.items || [];
  if ($("aiEditId").value === mid) resetAiModelForm();
  updateAiModelsUI();
};

window.setAiModelFilter = function (fid) {
  state.aiSelectedModelFilter = fid || "ALL";
  renderAiPanel(state.aiTab || "market");
};

function renderAiPanel(mode) {
  state.aiTab = mode;
  document.querySelectorAll(".ai-action-btn").forEach((b) => b.classList.toggle("active", b.dataset.aimode === mode));
  const cached = state.aiCache[mode];
  if (!cached) {
    $("aiVisualArea").innerHTML = "";
    $("aiSummaryArea").innerHTML = '<div class="ai-msg"><div class="ai-msg-body muted">正在生成分析...</div></div>';
    renderAiFollowups(mode);
    return;
  }
  renderAiVisual(mode, cached.visual);

  const results = Array.isArray(cached.results) && cached.results.length
    ? cached.results
    : [{ id: "single", name: cached.title || "AI 总结", model: cached.model || "", ok: true, report: cached.report || "", stance: "", stance_tag: "neutral", elapsed_ms: 0 }];

  const summaryBox = $("aiSummaryArea");
  summaryBox.innerHTML = "";

  // 多模型时：顶部展示共识条 + 模型快捷筛选胶囊
  let filterId = state.aiSelectedModelFilter || "ALL";
  if (filterId !== "ALL" && !results.some((r) => r.id === filterId)) {
    filterId = "ALL";
    state.aiSelectedModelFilter = "ALL";
  }

  if (results.length > 1) {
    const bullCnt = results.filter((r) => r.ok && r.stance_tag === "bull").length;
    const bearCnt = results.filter((r) => r.ok && r.stance_tag === "bear").length;
    const neuCnt = results.filter((r) => r.ok && r.stance_tag === "neutral").length;
    const consensusTxt = `偏多 ${bullCnt} · 观望 ${neuCnt} · 偏空 ${bearCnt}`;

    const cBox = document.createElement("div");
    cBox.className = "ai-consensus-box";
    cBox.innerHTML = `
      <div class="ai-consensus-head">
        <span>✦ 多模型会诊共识 (${results.length} 个模型)</span>
        <span>${consensusTxt}</span>
      </div>
      <div class="ai-consensus-pills">
        <button type="button" class="ai-stance-pill ${filterId === "ALL" ? "active" : ""}" onclick="setAiModelFilter('ALL')">全部对比</button>
        ${results
          .map(
            (r) => `
          <button type="button" class="ai-stance-pill ${filterId === r.id ? "active" : ""}" onclick="setAiModelFilter('${r.id}')">
            <span class="ai-stance-dot ${r.stance_tag || "neutral"}"></span>
            <span>${r.name}</span>
            ${r.stance ? `<span class="muted" style="font-size:10px;">${r.stance}</span>` : ""}
          </button>`
          )
          .join("")}
      </div>`;
    summaryBox.appendChild(cBox);
  }

  const visible = filterId === "ALL" ? results : results.filter((r) => r.id === filterId);
  for (const r of visible) {
    const card = document.createElement("div");
    card.className = "ai-msg";
    const secStr = r.elapsed_ms ? `${(r.elapsed_ms / 1000).toFixed(1)}s` : (cached.time || "");
    const stanceHtml = r.stance ? `<span class="ai-model-tag ${r.stance_tag || "neutral"}">${r.stance}</span>` : "";
    card.innerHTML = `
      <div class="ai-msg-head">
        <span style="display:flex;align-items:center;gap:6px;">
          <span>✦ ${r.name || cached.title || "AI 总结"}</span>
          ${stanceHtml}
        </span>
        <span class="muted">${secStr}</span>
      </div>
      <div class="ai-msg-body ${r.ok ? "" : "down"}"></div>`;
    card.querySelector(".ai-msg-body").innerHTML = formatAiPlainHtml(r.report || "");
    summaryBox.appendChild(card);
  }

  renderAiFollowups(mode);
}

let aiReqSeq = 0;
async function switchAiTab(mode, forceRefresh = false) {
  state.aiTab = mode;
  document.querySelectorAll(".ai-action-btn").forEach((b) => b.classList.toggle("active", b.dataset.aimode === mode));

  const targetCode = state.currentCode;
  const needStockRefresh = mode === "stock" && state.aiCache.stockCode !== targetCode;
  if (!forceRefresh && state.aiCache[mode] && !needStockRefresh) {
    renderAiPanel(mode);
    return;
  }

  const reqId = ++aiReqSeq;
  const btns = document.querySelectorAll(".ai-action-btn");
  const refBtn = $("refreshAiTabBtn");
  btns.forEach((b) => (b.disabled = true));
  if (refBtn) {
    refBtn.disabled = true;
    refBtn.textContent = "分析中...";
  }
  $("aiVisualArea").innerHTML = "";
  $("aiSummaryArea").innerHTML = `<div class="ai-msg"><div class="ai-msg-body muted">正在分析 ${mode === "stock" ? targetCode : "最新行情与持仓"}...</div></div>`;
  renderAiFollowups(mode);

  try {
    const res = await apiPost("/api/ai/analyze", { mode, code: targetCode });
    if (reqId !== aiReqSeq) return;
    res.time = new Date().toTimeString().slice(0, 5);
    state.aiCache[mode] = res;
    if (mode === "stock") state.aiCache.stockCode = targetCode;
    if (state.aiTab === mode) renderAiPanel(mode);
  } catch (e) {
    if (reqId !== aiReqSeq) return;
    $("aiSummaryArea").innerHTML = `<div class="ai-msg"><div class="ai-msg-body down">分析失败：${e.message}</div></div>`;
  } finally {
    if (reqId === aiReqSeq) {
      btns.forEach((b) => (b.disabled = false));
      if (refBtn) {
        refBtn.disabled = false;
        refBtn.textContent = "刷新";
      }
    }
  }
}

window.deleteUserTrade = async function (id) {
  await apiDelete(`/api/trades/${id}`);
  await loadStock(state.currentCode, false);
};

// 搜索股票
let searchTimer = null;
function bindSearch() {
  const input = $("searchInput");
  const dropdown = $("searchDropdown");

  input.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const q = input.value.trim();
    if (!q) {
      dropdown.classList.add("hidden");
      return;
    }
    searchTimer = setTimeout(async () => {
      try {
        const res = await apiGet(`/api/search?q=${encodeURIComponent(q)}`);
        const items = res.items || [];
        if (!items.length) {
          dropdown.innerHTML = '<div class="search-item muted">未找到匹配的A股或ETF</div>';
        } else {
          dropdown.innerHTML = items
            .map(
              (it) => `
              <div class="search-item" data-code="${it.code}" data-name="${it.name}">
                <div>
                  <strong>${it.name}</strong>
                  <span class="search-item-meta">${it.code} · ${it.type}</span>
                </div>
                <span class="btn btn-primary btn-xs">+ 自选</span>
              </div>`
            )
            .join("");
        }
        dropdown.classList.remove("hidden");
      } catch (e) {
        console.error(e);
      }
    }, 220);
  });

  dropdown.addEventListener("click", async (e) => {
    const row = e.target.closest(".search-item");
    if (!row || !row.dataset.code) return;
    const code = row.dataset.code;
    const name = row.dataset.name;
    dropdown.classList.add("hidden");
    input.value = "";
    await apiPost("/api/watchlist", { code, name });
    // 如果当前筛选分组不包含刚添加的股票，自动切到「全部」让用户立刻看到
    const addedMkt = detectMarket(code);
    if (state.wlMarketFilter !== "ALL" && state.wlMarketFilter !== addedMkt) {
      state.wlMarketFilter = "ALL";
      document.querySelectorAll(".wl-mkt-btn").forEach((b) => b.classList.toggle("active", b.dataset.mkt === "ALL"));
    }
    await loadWatchlist(false);
    await loadStock(code, false);
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-box")) {
      dropdown.classList.add("hidden");
    }
    if (!e.target.closest("#wlContextMenu")) {
      $("wlContextMenu").classList.add("hidden");
    }
  });

  $("wlCtxRemove").addEventListener("click", async () => {
    $("wlContextMenu").classList.add("hidden");
    if (ctxTargetCode) {
      if (ctxTargetType === "position") {
        await deletePositionItem(ctxTargetCode);
      } else {
        await removeStock(ctxTargetCode);
      }
      ctxTargetCode = "";
    }
  });
}

function bindEvents() {
  $("scanBtn").addEventListener("click", async () => {
    const btn = $("scanBtn");
    const txt = btn.querySelector(".sync-text");
    btn.classList.add("loading");
    btn.disabled = true;
    if (txt) txt.textContent = "正在刷新并扫描...";
    try {
      await Promise.all([loadWatchlist(true), loadPositions()]);
    } finally {
      btn.classList.remove("loading");
      btn.disabled = false;
      if (txt) txt.textContent = "刷新行情/信号";
    }
  });
  $("refreshStockBtn").addEventListener("click", () => loadStock(state.currentCode, true, false));

  // 工具条策略下拉快速切换
  $("strategySelect").addEventListener("change", () => {
    activateStrategy($("strategySelect").value);
  });

  $("stratCancelEditBtn").addEventListener("click", resetStrategyForm);
  $("stratTemplate").addEventListener("change", toggleStratTemplateUI);
  $("quickImportStratBtn").addEventListener("click", () => {
    const isCode = $("stratTemplate").value === "custom_code";
    if (isCode) {
      $("stratTemplate").value = "ma_trend";
      $("quickImportStratBtn").textContent = "导入策略";
    } else {
      $("stratTemplate").value = "custom_code";
      $("quickImportStratBtn").textContent = "返回参数新建";
      setTimeout(() => $("stratCode").focus(), 30);
    }
    toggleStratTemplateUI();
  });
  $("fillSampleCodeBtn").addEventListener("click", () => {
    $("stratCode").value = SAMPLE_CUSTOM_CODE;
    if (!$("stratName").value.trim()) {
      $("stratName").value = "策略二：RSI超跌代码策略";
    }
  });
  $("testCodeBtn").addEventListener("click", async () => {
    const out = $("codeTestResult");
    out.textContent = "正在当前股票上试跑代码...";
    out.className = "muted";
    const res = await apiPost("/api/strategies/test_code", {
      symbol: state.currentCode,
      code: $("stratCode").value,
    });
    if (res.ok) {
      const lat = res.latest ? `（最新：${res.latest.time} ${res.latest.label}）` : "";
      out.textContent = `测试通过：在 ${state.currentCode} 上共生成 ${res.count} 个买卖信号 ${lat}`;
      out.className = "up";
    } else {
      out.textContent = res.error || "代码执行失败";
      out.className = "down";
    }
  });

  $("strategyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const editId = $("stratEditId").value.trim();
    const payload = {
      name: $("stratName").value.trim(),
      template: $("stratTemplate").value,
      ma_life: parseInt($("stratMaLife").value, 10) || 20,
      ma_fast: parseInt($("stratMaFast").value, 10) || 10,
      vol_mult: parseFloat($("stratVolMult").value) || 1.2,
      max_buy_bias: parseFloat($("stratMaxBias").value) || 12,
      reduce_bias: parseFloat($("stratReduceBias").value) || 22,
      cooldown: parseInt($("stratCooldown").value, 10) || 5,
      require_macd: $("stratReqMacd").checked,
      note: $("stratNote").value.trim(),
      code: $("stratCode").value,
      activate: true,
    };
    if (editId) {
      await apiPut(`/api/strategies/${editId}`, payload);
    } else {
      await apiPost("/api/strategies", payload);
    }
    resetStrategyForm();
    await loadStrategies();
    await loadStock(state.currentCode, false, false);
  });

  ["showStrategyToggle", "showUserTradesToggle", "showMaToggle", "showMacdToggle", "showLinesToggle"].forEach((id) => {
    const el = $(id);
    if (el) el.addEventListener("change", () => renderChart());
  });

  // 五档盘口显示开关
  const obToggle = $("showOrderbookToggle");
  if (obToggle) {
    const applyOb = (show) => {
      $("orderbookPanel").classList.toggle("hidden", !show);
      setTimeout(() => {
        if (state.intradayChart) state.intradayChart.resize();
      }, 60);
    };
    const savedOb = localStorage.getItem("tradt_show_ob");
    if (savedOb === "0") {
      obToggle.checked = false;
      applyOb(false);
    }
    obToggle.addEventListener("change", () => {
      localStorage.setItem("tradt_show_ob", obToggle.checked ? "1" : "0");
      applyOb(obToggle.checked);
    });
  }

  // 仓位 & 盈亏比计算器弹窗
  $("openCalcBtn").addEventListener("click", () => {
    const d = state.stockData || {};
    const q = d.quote || {};
    const diag = d.diagnosis || {};
    const bars = d.bars || [];
    const price = q.price || (bars.length ? bars[bars.length - 1].close : 0);
    const ma20 = diag.ma20 || 0;
    const win = bars.slice(-60);
    const high60 = win.length ? Math.max(...win.map((b) => b.high)) : 0;

    $("calcTitle").textContent = `仓位 & 盈亏比计算器 · ${q.name || state.currentCode}`;
    $("calcCapital").value = localStorage.getItem("tradt_calc_cap") || "200000";
    $("calcRiskPct").value = localStorage.getItem("tradt_calc_risk") || "2";
    $("calcEntry").value = price ? price.toFixed(2) : "";
    const defStop = ma20 > 0 && ma20 < price ? ma20 : price * 0.93;
    $("calcStop").value = defStop ? defStop.toFixed(2) : "";
    const defTarget = high60 > price * 1.03 ? high60 : price * 1.18;
    $("calcTarget").value = defTarget ? defTarget.toFixed(2) : "";
    $("calcModal").classList.remove("hidden");
    updateCalcResult();
  });
  $("closeCalcBtn").addEventListener("click", () => $("calcModal").classList.add("hidden"));
  ["calcCapital", "calcRiskPct", "calcEntry", "calcStop", "calcTarget"].forEach((id) => {
    $(id).addEventListener("input", updateCalcResult);
  });

  // 分时 / 日K / 周K 周期切换
  document.querySelectorAll(".k-period-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = btn.dataset.kperiod;
      state.kPeriod = p;
      document.querySelectorAll(".k-period-btn").forEach((b) => b.classList.toggle("active", b.dataset.kperiod === p));
      if (p === "intraday") {
        loadIntraday(state.currentCode);
      } else {
        loadStock(state.currentCode, false, false);
      }
    });
  });

  // 左侧 自选 / 持仓 模式切换
  document.querySelectorAll(".sb-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const t = btn.dataset.sbtab;
      document.querySelectorAll(".sb-tab").forEach((b) => b.classList.toggle("active", b.dataset.sbtab === t));
      document.querySelectorAll(".sb-panel").forEach((p) => p.classList.toggle("active", p.id === `sb-${t}`));
      if (t === "positions") loadPositions();
    });
  });

  // 我的自选 市场筛选（全部 / A股 / 港股 / 美股）
  document.querySelectorAll(".wl-mkt-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.wlMarketFilter = btn.dataset.mkt;
      document.querySelectorAll(".wl-mkt-btn").forEach((b) => b.classList.toggle("active", b.dataset.mkt === state.wlMarketFilter));
      renderWatchlist();
    });
  });

  // 录入/修改持仓弹窗
  $("openAddPosBtn").addEventListener("click", () => {
    const q = state.stockData?.quote || {};
    const curPos = state.positions.find((x) => x.code === state.currentCode);
    $("posModalTitle").textContent = curPos ? `修改持仓 · ${curPos.name}` : "录入持仓";
    $("posCode").value = curPos ? curPos.code : state.currentCode;
    $("posName").value = curPos ? curPos.name : (q.name || "");
    $("posShares").value = curPos ? curPos.shares : "";
    $("posCost").value = curPos ? curPos.cost : (q.price ? q.price.toFixed(2) : "");
    $("posNote").value = curPos ? curPos.note : "";
    $("positionModal").classList.remove("hidden");
  });
  $("closePosModalBtn").addEventListener("click", () => $("positionModal").classList.add("hidden"));
  $("positionForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await apiPost("/api/positions", {
      code: $("posCode").value.trim(),
      name: $("posName").value.trim(),
      shares: parseFloat($("posShares").value),
      cost: parseFloat($("posCost").value),
      note: $("posNote").value.trim(),
    });
    if (res.error) {
      alert(res.error);
      return;
    }
    $("positionModal").classList.add("hidden");
    await loadPositions();
    await loadStock(state.currentCode, false);
  });

  // 右侧 AI 分析大竖条抽屉开关
  const setAiDrawerOpen = (open) => {
    const shell = document.querySelector(".app-shell");
    shell.classList.toggle("ai-open", open);
    $("aiDrawer").classList.toggle("hidden", !open);
    setTimeout(() => {
      if (state.flowChart) state.flowChart.resize();
      if (state.intradayChart) state.intradayChart.resize();
      if (state.sectorInChart) state.sectorInChart.resize();
      if (state.sectorOutChart) state.sectorOutChart.resize();
      if (state.ntDailyChart) state.ntDailyChart.resize();
      if (state.ntBarChart) state.ntBarChart.resize();
    }, 220);
  };
  $("toggleAiDrawerBtn").addEventListener("click", () => {
    const isOpen = !$("aiDrawer").classList.contains("hidden");
    setAiDrawerOpen(!isOpen);
    if (!isOpen) {
      switchAiTab(state.aiTab || "market", false);
    }
  });
  $("closeAiDrawerBtn").addEventListener("click", () => setAiDrawerOpen(false));
  $("refreshAiTabBtn").addEventListener("click", () => switchAiTab(state.aiTab || "market", true));

  // AI 三个独立专题 Tab（大盘 / 持仓 / 当前股）
  document.querySelectorAll(".ai-action-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchAiTab(btn.dataset.aimode, false));
  });

  $("aiChatForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("aiChatInput");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    const tab = state.aiTab || "market";
    state.aiFollowups[tab].push({ role: "user", body: q });
    renderAiFollowups(tab);
    $("aiFeed").scrollTop = $("aiFeed").scrollHeight;

    try {
      const targetModelId = $("aiChatModelSelect")?.value || "ALL";
      const res = await apiPost("/api/ai/analyze", {
        mode: "chat",
        code: state.currentCode,
        question: q,
        model_id: targetModelId,
      });
      const nowT = new Date().toTimeString().slice(0, 5);
      const items = Array.isArray(res.results) && res.results.length
        ? res.results
        : [{ name: res.title || "AI 回复", report: res.report || "暂无回复" }];
      for (const it of items) {
        state.aiFollowups[tab].push({
          role: "assistant",
          title: it.name || res.title || "AI 回复",
          time: nowT,
          body: it.report || "暂无回复",
        });
      }
      renderAiFollowups(tab);
      $("aiFeed").scrollTop = $("aiFeed").scrollHeight;
    } catch (err) {
      state.aiFollowups[tab].push({
        role: "assistant",
        title: "请求失败",
        time: new Date().toTimeString().slice(0, 5),
        body: err.message,
      });
      renderAiFollowups(tab);
    }
  });

  $("openAiCfgBtn").addEventListener("click", async () => {
    resetAiModelForm();
    await loadAiModels();
    $("aiConfigModal").classList.remove("hidden");
  });

  $("closeAiCfgBtn").addEventListener("click", () => $("aiConfigModal").classList.add("hidden"));
  $("aiCancelEditBtn").addEventListener("click", resetAiModelForm);

  document.querySelectorAll(".ai-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = AI_PRESETS[btn.dataset.preset];
      if (!p) return;
      $("aiDisplayName").value = p.name;
      $("aiBaseUrl").value = p.base_url;
      $("aiModel").value = p.model;
      $("aiApiKey").focus();
    });
  });

  // 帮助菜单弹窗（问题反馈 / 版本更新 / 关于）
  $("closeFeedbackBtn").addEventListener("click", () => $("feedbackModal").classList.add("hidden"));
  $("closeUpdateBtn").addEventListener("click", () => $("updateModal").classList.add("hidden"));
  $("closeAboutBtn").addEventListener("click", () => $("aboutModal").classList.add("hidden"));

  $("feedbackForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const content = $("fbBody").value.trim();
    if (!content) return;
    const contact = $("fbContact").value.trim();
    const status = $("fbStatus");
    const subject = encodeURIComponent("[Tradt 问题反馈]");
    const lines = [
      content,
      "",
      "---",
      contact ? `联系方式: ${contact}` : "",
      `应用版本: Tradt v2.0.0`,
      `当前标的: ${state.currentCode || "--"}`,
    ].filter(Boolean);
    const body = encodeURIComponent(lines.join("\n"));
    const fbEmail = window.TRADT_FEEDBACK_EMAIL || "";
    if (fbEmail) {
      window.location.href = `mailto:${fbEmail}?subject=${subject}&body=${body}`;
      status.textContent = "已打开本机邮箱，请在邮件窗口点击发送即可";
    } else {
      const issueUrl = `https://github.com/Ultree0/tradt/issues/new?title=${subject}&body=${body}`;
      window.open(issueUrl, "_blank", "noopener");
      status.textContent = "已打开 GitHub Issues 反馈页面，提交即可";
    }
    status.className = "up";
    $("fbBody").value = "";
    $("fbContact").value = "";
    setTimeout(() => {
      $("feedbackModal").classList.add("hidden");
      status.textContent = "";
      status.className = "muted";
    }, 1500);
  });

  $("aiConfigForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const editId = $("aiEditId").value.trim();
    const payload = {
      name: $("aiDisplayName").value.trim(),
      base_url: $("aiBaseUrl").value.trim(),
      model: $("aiModel").value.trim(),
      api_key: $("aiApiKey").value.trim(),
      enabled: $("aiEnabled").checked,
    };
    const res = editId
      ? await apiPut(`/api/ai/models/${editId}`, payload)
      : await apiPost("/api/ai/models", payload);
    state.aiModels = res.items || [];
    resetAiModelForm();
    updateAiModelsUI();
  });

  // 顶部一级视图切换（个股看盘 / 资金雷达）
  document.querySelectorAll(".top-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTopView(btn.dataset.view));
  });

  // 左侧栏折叠/展开按钮（展开时在Logo右侧，收起后在顶部「个股看盘」左侧显示展开键）
  const applySidebarState = (collapsed) => {
    const shell = document.querySelector(".app-shell");
    shell.classList.toggle("sidebar-collapsed", collapsed);
    setTimeout(() => {
      if (state.flowChart) state.flowChart.resize();
      if (state.sectorInChart) state.sectorInChart.resize();
      if (state.sectorOutChart) state.sectorOutChart.resize();
    }, 220);
  };
  applySidebarState(localStorage.getItem("tradt_sidebar_collapsed") === "1");
  $("collapseSidebarBtn").addEventListener("click", () => {
    localStorage.setItem("tradt_sidebar_collapsed", "1");
    applySidebarState(true);
  });
  $("expandSidebarBtn").addEventListener("click", () => {
    localStorage.setItem("tradt_sidebar_collapsed", "0");
    applySidebarState(false);
  });

  $("refreshFlowBtn").addEventListener("click", () => loadFundFlow(state.currentCode, true));
  $("refreshSectorBtn").addEventListener("click", () => loadSectorFlow(true, state.sectorDays));
  $("refreshNtBtn").addEventListener("click", () => loadNationalTeam(true));
  $("refreshGlobalBtn").addEventListener("click", () => loadGlobalIndices(true));
  $("refreshHotBtn").addEventListener("click", () => {
    loadHotOverview(true, state.hotDays);
    loadHotRelated(true, state.hotDays);
  });
  $("reanalyzeHotBtn").addEventListener("click", () => {
    if (state.hotSelectedId) loadHotDetail(state.hotSelectedId, true);
  });
  document.querySelectorAll(".hot-sub-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sub = btn.dataset.hotsub;
      state.hotSubTab = sub;
      document.querySelectorAll(".hot-sub-tab").forEach((b) => b.classList.toggle("active", b.dataset.hotsub === sub));
      $("hotSubTopics").classList.toggle("active", sub === "topics");
      $("hotSubRelated").classList.toggle("active", sub === "related");
      if (sub === "related" && !state.hotRelatedData) {
        loadHotRelated(false, state.hotDays);
      }
    });
  });
  document.querySelectorAll(".hot-days-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const d = Number(btn.dataset.hdays);
      loadHotOverview(false, d);
      loadHotRelated(false, d);
    });
  });
  document.querySelectorAll(".hot-rel-filter").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.hotRelFilter = btn.dataset.rfilter;
      document.querySelectorAll(".hot-rel-filter").forEach((b) => b.classList.toggle("active", b.dataset.rfilter === state.hotRelFilter));
      renderHotRelated();
    });
  });
  $("refreshNewsBtn").addEventListener("click", () => loadStockNews(state.currentCode));
  document.querySelectorAll(".period-btn").forEach((btn) => {
    btn.addEventListener("click", () => loadSectorFlow(false, Number(btn.dataset.days)));
  });

  // 底部面板展开/还原
  $("expandBottomBtn").addEventListener("click", () => {
    const panel = $("bottomPanel");
    const expanded = panel.classList.toggle("expanded");
    $("expandBottomBtn").textContent = expanded ? "还原高度" : "展开半屏";
    setTimeout(() => {
      if (state.flowChart) state.flowChart.resize();
    }, 220);
  });

  // Tab 切换
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      state.currentTab = btn.dataset.tab;
      $(`tab-${btn.dataset.tab}`).classList.add("active");
      if (state.currentTab === "fundflow") {
        loadFundFlow(state.currentCode, false);
      }
    });
  });

  // 提交我的买卖记录
  $("tradeForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      code: state.currentCode,
      time: $("tradeDate").value,
      action: $("tradeAction").value,
      price: parseFloat($("tradePrice").value),
      shares: parseFloat($("tradeShares").value || "0"),
      note: $("tradeNote").value,
    };
    await apiPost("/api/trades", payload);
    $("tradePrice").value = "";
    $("tradeNote").value = "";
    await loadStock(state.currentCode, false);
  });

  // Mac 桌面弹窗开关 & 测试弹窗 & 添加价格预警
  $("notifyToggle").addEventListener("change", async () => {
    await apiPost("/api/alerts/settings", { notify_enabled: $("notifyToggle").checked });
  });

  $("testNotifyBtn").addEventListener("click", async () => {
    const btn = $("testNotifyBtn");
    btn.textContent = "已发送";
    await apiPost("/api/alerts/test", {});
    setTimeout(() => {
      btn.textContent = "测试弹窗";
    }, 1500);
  });

  $("alertForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = state.stockData?.quote || {};
    await apiPost("/api/alerts", {
      code: state.currentCode,
      name: q.name || state.currentCode,
      direction: $("alertDirection").value,
      target_price: parseFloat($("alertPrice").value),
      note: $("alertNote").value,
    });
    $("alertPrice").value = "";
    $("alertNote").value = "";
    await loadAlerts();
  });

  // 15秒自动刷新（仅刷新实时报价与今日K线最新价，不重复拉取历史K线防限流）
  const resetTimer = () => {
    if (state.autoRefreshTimer) clearInterval(state.autoRefreshTimer);
    if ($("autoRefreshToggle").checked) {
      state.autoRefreshTimer = setInterval(() => {
        loadWatchlist(false);
        loadPositions();
        loadStock(state.currentCode, false);
        loadAlerts();
      }, 15000);
    }
  };
  $("autoRefreshToggle").addEventListener("change", resetTimer);
  resetTimer();
}

async function boot() {
  initChart();
  bindSearch();
  bindEvents();
  await loadStrategies();
  loadAiModels();
  await loadWatchlist(true);
  await loadPositions();
  await loadStock(state.currentCode, false);
  loadStockNews(state.currentCode);
  await loadAlerts();
}

// 供 macOS 顶部菜单栏原生快捷键与菜单项直接调用
window.tradtMenuAction = function (action) {
  switch (action) {
    case "view_stock":
      switchTopView("stock");
      break;
    case "view_market":
      switchTopView("market");
      break;
    case "view_national":
      switchTopView("national");
      break;
    case "view_global":
      switchTopView("global");
      break;
    case "view_hot":
      switchTopView("hot");
      break;
    case "open_feedback":
      $("feedbackModal")?.classList.remove("hidden");
      break;
    case "open_update":
      $("updateModal")?.classList.remove("hidden");
      break;
    case "open_about":
      $("aboutModal")?.classList.remove("hidden");
      break;
    case "period_intraday":
    case "period_day":
    case "period_week": {
      const p = action.replace("period_", "");
      switchTopView("stock");
      const btn = document.querySelector(`.k-period-btn[data-kperiod="${p}"]`);
      if (btn) btn.click();
      break;
    }
    case "toggle_sidebar": {
      const collapsed = document.querySelector(".app-shell").classList.contains("sidebar-collapsed");
      const btn = collapsed ? $("expandSidebarBtn") : $("collapseSidebarBtn");
      if (btn) btn.click();
      break;
    }
    case "toggle_ai":
      $("toggleAiDrawerBtn")?.click();
      break;
    case "toggle_orderbook": {
      const el = $("showOrderbookToggle");
      if (el) {
        el.checked = !el.checked;
        el.dispatchEvent(new Event("change"));
      }
      break;
    }
    case "toggle_macd": {
      const el = $("showMacdToggle");
      if (el) {
        el.checked = !el.checked;
        el.dispatchEvent(new Event("change"));
      }
      break;
    }
    case "toggle_bottom":
      $("expandBottomBtn")?.click();
      break;
    case "scan_watchlist":
      $("scanBtn")?.click();
      break;
    case "refresh_all":
      loadWatchlist(false);
      loadPositions();
      loadStock(state.currentCode, true, false);
      break;
    case "sb_watchlist":
      document.querySelector('.sb-tab[data-sbtab="watchlist"]')?.click();
      break;
    case "sb_positions":
      document.querySelector('.sb-tab[data-sbtab="positions"]')?.click();
      break;
    case "open_add_pos":
      document.querySelector('.sb-tab[data-sbtab="positions"]')?.click();
      $("openAddPosBtn")?.click();
      break;
    case "open_calc":
      switchTopView("stock");
      $("openCalcBtn")?.click();
      break;
    case "open_ai_cfg":
      $("openAiCfgBtn")?.click();
      break;
    case "test_notify":
      $("testNotifyBtn")?.click();
      break;
    case "ai_market":
    case "ai_portfolio":
    case "ai_stock": {
      const mode = action.replace("ai_", "");
      if ($("aiDrawer").classList.contains("hidden")) {
        $("toggleAiDrawerBtn")?.click();
      }
      switchAiTab(mode, false);
      break;
    }
    default:
      if (action && action.startsWith("tab_")) {
        const t = action.replace("tab_", "");
        switchTopView("stock");
        document.querySelector(`.tab[data-tab="${t}"]`)?.click();
      }
      break;
  }
};

boot();
