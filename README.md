<h1 align="center">
  <img src="./docs/icon.png" width="68" align="absmiddle" alt="Tradt" />&nbsp;&nbsp;Tradt
</h1>

<p align="center">
  <a href="https://github.com/Ultree/tradt/stargazers"><img src="https://img.shields.io/github/stars/Ultree/tradt?style=flat&logo=github" alt="GitHub Stars" /></a>
  <a href="https://github.com/Ultree/tradt/releases"><img src="https://img.shields.io/github/v/release/Ultree/tradt?style=flat&color=2ea44f&label=release" alt="Latest Release" /></a>
  <a href="https://github.com/Ultree/tradt/releases"><img src="https://img.shields.io/github/downloads/Ultree/tradt/total?style=flat&color=4c1" alt="Downloads" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-blue?style=flat" alt="License AGPL-3.0" /></a>
  <a href="https://tradt.cc"><img src="https://img.shields.io/badge/macOS_12%2B-Apple_Silicon_%7C_Intel-3b82f6?style=flat" alt="macOS 12+" /></a>
</p>

<h3 align="center">个人投资者的 AI 看盘终端</h3>

<p align="center">
  轻量、免费、100% 本地隐私的原生 macOS 跨市场看盘与多模型 AI 投研终端。<br />
  覆盖 A股 / 港股 / 美股实时行情、多模型 AI 并发会诊、7×24 今日热点词云、资金雷达与宽基共振。
</p>

<h3 align="center">
  <a href="https://tradt.cc/downloads/Tradt-2.0.0-macOS.dmg">下载 Tradt</a>
  &nbsp;·&nbsp;
  <a href="https://tradt.cc">访问官网 tradt.cc →</a>
</h3>

<p align="center">
  <a href="https://tradt.cc">
    <img src="./docs/screenshots/shot-stock.jpg" alt="Tradt 个股看盘界面预览" width="100%" />
  </a>
</p>

---

## 下载安装（Release Assets）

| 安装包（Assets） | 适用平台 | 大小 | 下载 |
| --- | --- | --- | --- |
| **`Tradt-2.0.0-macOS.dmg`** | macOS (Apple Silicon / Intel) | 2.3 MB | **[官网直链下载 (.dmg)](https://tradt.cc/downloads/Tradt-2.0.0-macOS.dmg)** · [GitHub Release](https://github.com/Ultree/tradt/releases/download/v2.0.0/Tradt-2.0.0-macOS.dmg) |
| 全部历史版本与源码归档 | macOS / 源码运行 | - | [查看 Releases](https://github.com/Ultree/tradt/releases) |

> 下载 `.dmg` 双击打开，将 `Tradt` 拖入「应用程序」即可使用（首次打开如遇系统提示“无法验证开发者”，右键点击 `Tradt.app` → 选择「打开」，或在终端运行 `xattr -cr /Applications/Tradt.app` 即可）。

---

## 更多界面预览

### 多模型 AI 并发会诊（DeepSeek + Gemini 共识对比）
![多模型AI并发会诊](./docs/screenshots/shot-ai-analysis.jpg)

### 今日热点词云 & 4条爆火拆解
![今日热点词云与爆火拆解](./docs/screenshots/shot-hot.jpg)

### 资金雷达（行业主力资金流向）
![资金雷达](./docs/screenshots/shot-radar.jpg)

### 宽基观测（16 只核心宽基 ETF 共振）
![宽基观测](./docs/screenshots/shot-broad.jpg)

### 全球股市（20 大核心指数实时监控）
![全球股市](./docs/screenshots/shot-global.jpg)

---

## 核心特性

1. **个股看盘（A股 / 港股 / 美股）**
   - 分时图、日K / 周K（前复权）、均线（MA5/10/20/60）、联动 MACD 副图、五档盘口、持仓成本线与前高压力线。
   - 30 日资金流向（A股主力/超大单分单；港美股自动启用 Chaikin 量价估算资金流），支持点击日期双向定位 K 线。
   - 内置**仓位 & 盈亏比计算器**、个股最新资讯 + 上市公司官方公告双列展示。
2. **多策略库 & 代码策略导入**
   - 内置均线右侧趋势、双均线、布林超跌模板，支持**直接导入自定义 Python 策略代码**在线试跑与 K 线买卖点标注。
3. **资金雷达 / 宽基观测 / 全球股市**
   - **资金雷达**：行业主力净流入/净流出（支持今日 / 3日 / 5日 / 10日切换）。
   - **宽基观测**：跟踪 16 只核心宽基 ETF 每日净流入与同步共振。
   - **全球股市**：实时监控中国/港股、美洲（含费城半导体）、亚太、欧洲 20 大核心指数。
4. **今日热点 & 与我相关**
   - 基于 7×24 财经快讯与资金热度生成**交互式市场热词词云**与 TOP 10 排行。
   - 点击任意热词查看 **4 条爆火原因总结**、关联个股实时行情表与基本面驱动事件（标明影响等级 `偏高 / 一般` 与 `利好 / 利空 / 中性`）。
   - **「与我相关」**时间线自动聚合你持仓与自选股的直接快讯、产业链催化与交易所官方公告。
5. **多模型 AI 并发会诊**
   - 支持同时配置并启用多个大模型（内置 DeepSeek / Gemini / Kimi / 通义千问 / OpenAI / 硅基流动 / 本地 Ollama 快捷预设），多线程并发生成**共识条 + 独立对比卡片**，切股自动刷新。
   - 未配置任何 API Key 时，默认提供免费的本地四维规则研判。
6. **原生 macOS 桌面应用**
   - 基于原生 Swift `Cocoa + WKWebView` 封装，支持 `⌘1~⌘5` 五大看板快捷键、`⌘R` 刷新、原生磨砂玻璃桌面弹窗预警，所有数据与 API Key 仅存储在你本机 `~/Library/Application Support/Tradt/`。

---

## 快速启动

### 方式一：直接从源码运行（仅需系统自带 Python 3）

```bash
git clone https://github.com/Ultree/tradt.git
cd tradt
python3 server.py
```

浏览器访问 `http://127.0.0.1:8765` 即可使用（无需 `pip install` 任何第三方包）。

### 方式二：打包原生 macOS `.app` 与 `.dmg` 安装镜像

需要 macOS 已安装 Xcode Command Line Tools（`swiftc`）：

```bash
chmod +x macos/build_app.sh
./macos/build_app.sh
```

打包完成后产物位于：
- `dist/Tradt.app`
- `dist/Tradt-2.0.0-macOS.dmg`

---

## 隐私与安全说明

- 本仓库不包含任何个人自选股、持仓记录、API Key 或本地缓存数据。
- 所有行情与快讯均直接从公开免费数据源拉取；你在界面中填写的 AI API Key 仅保存在本机 `user_data.json` 中，不会上传至任何第三方服务器（仅在发起 AI 分析时直连你所配置的大模型官方接口）。

## 免责声明

本项目仅供行情数据可视化、策略复盘与技术研究学习使用，所有策略信号与 AI 研判内容均**不构成任何投资建议**。股市有风险，投资需谨慎。

## License

本项目采用 **[GNU Affero General Public License v3.0 (AGPL-3.0)](./LICENSE)** 开源协议。

- 个人学习、使用、修改与二次开发均免费开放；若基于本项目修改并对外分发或部署为网络服务，须遵循 AGPL-3.0 协议同步开源对应代码。
- 如需闭源商业集成或企业商业授权，请通过官网 **[tradt.cc](https://tradt.cc)** 联系作者获取商业许可。
