# MCU 1~4 层板硬件 AI 开发工作流（V2.0 全 AI 零外包闭环版）

专为 **懂软件与需求、但不擅长硬件细节与手工拉线** 的嵌入式开发者打造：面向 **STM32F103 / STM32F407 及国产单片机（GD32 / CH32 / CW32 等）** 的 **1~4 层板**，结合 **嘉立创 EDA 专业版（JLCEDA Pro / EasyEDA Pro）**、**FreeRouting 自动布线**、**立创基础库 & 4 层免费打样工艺** 与 **零依赖 Python 确定性校验脚本**，实现从需求到可下单 Gerber 的 **全 AI 闭环**。

> **双入口 & 双端共用**：同时支持 **「核心板 + 外挂模块合板集成」**（软件已调通 → 集成整板）与 **「从零整板正向设计」**；兼容 **Codex / Antigravity / Claude Code**。

---

## 核心设计理念：用“软件单测思维”兜底硬件

只给 AI 接上嘉立创 API/CLI（"手和眼"）是不够的。不懂硬件的人靠肉眼审电路极易翻车；V2.0 把业内高星硬件工作流的精华落地成了 4 层防护：

1. **4 层整层铺地降维**：优先采用嘉立创 4 层板（`Top 信号 / In1 整层 GND / In2 电源 / Bottom 信号`），用完整地平面解决 2 层板回流绕死结的难题，大幅提升自动布线成功率与抗干扰能力。
2. **结构化强制账本**：Gate 1~4 强制产出 `pinout-lock.csv`、`sourcing-lock.csv`、`layout-review.md`，不准 AI 一句“已检查没问题”糊弄过关。
3. **确定性 Python 脚本硬验错（Harness）**：
   - `check_bom.py`：除检查重复位号、缺封装、耐压越界与同值阻容未合并外，强制做**非空检查**、**`Qty` 与位号个数核对**，并区分 **`ERROR`（硬阻断）** 与 **`CRITICAL_WARN`（关键警告放行条件）**；同时明确**料号真实性与实时库存必须经嘉立创实际器件库核对（`SourceVerified=Yes`）**；
   - `diff_netlist.py`：强制做**非空检查（防空网表假 PASS）**、**器件与引脚覆盖范围检查（支持 `--bom` 联查防漏放元件）** 以及与 `pinout-lock.csv` 的逐脚比对。
4. **AI 功能岛自动布局 + 算法自动布线 + 截屏看图复核**：
   - 优先 4 层板整层铺地降维；同时针对 **≤ 10×10cm 简单 2 层小板** 单独提供《2 层小板专项规范》（底层地连续性、电源与关键线先布锁定、换层 `≤2mm` 伴随回流地孔、布不通时 6 步调整与切 4 层止损策略）；
   - AI 负责按量化几何规则做「功能岛」布局与铺地；
   - 复杂绕线交给专业无碰撞引擎 **FreeRouting（DSN/SES）** 或嘉立创内置多规则自动布线，避免大模型盲猜走线坐标；
   - 跑通 DRC=0、飞线=0 后，通过 `easyeda-cli` 截取 2D/3D 图做多模态视觉检查，再输出小白也能照着点选的《嘉立创下单参数确认单》。

---

## 5 道强制门禁总览

| 门禁 | 阶段 | 核心 Skill / 脚本 | 强制放行标准（Gate Criteria） |
| :--- | :--- | :--- | :--- |
| **Gate 1** | 架构、电源树与引脚表冻结 | `hw-mcu-workflow` | 区分合板/整板模式；产出电源树、冻结引脚表 `pinout-lock.csv`、合板去重清单与《白话确认单》；工程师确认冻结 |
| **Gate 2** | 量化选型、降额与 BOM 脚本验收 | `hw-sourcing-and-schematic`<br>`scripts/check_bom.py` | 优先立创基础库；**严禁编造 `Cxxxxx`**；产出 `sourcing-lock.csv` 且 **`check_bom.py` 退出码 = `0`** |
| **Gate 3** | 嘉立创原理图、网表比对与交叉审图 | `hw-sourcing-and-schematic`<br>`scripts/diff_netlist.py` + `easyeda-cli` | 分页绘制、100% 绑定真实封装；ERC = `0`；**`diff_netlist.py` 退出码 = `0`**（100% 匹配）；建议执行**双模型交叉审图（Codex ↔ Antigravity）** |
| **Gate 4** | 4 层铺地、自动布局布线与视觉验收 | `hw-4layer-pcb-rules` + `easyeda-cli`<br>(+ FreeRouting DSN/SES) | 4 层整层 GND；功能岛自动布局 + 算法自动布线；循环修复至 **DRC = `0`、飞线 = `0`**；截屏 2D/3D 视觉复核并落盘 `layout-review.md` |
| **Gate 5** | 投板打样 / SMT 发布放行 | `pcb-revision-release` + `easyeda-cli` | 原理图-PCB 同步、重跑 `check_bom.py`、丝印版本号与极性齐全、导出制造四件套 + **《嘉立创下单参数确认单》** |

---

## 仓库目录与技能清单

```text
mcu-hw-workflow-skills/
├── README.md
├── LICENSE (MIT)
├── install.ps1                                  # Windows 一键安装脚本
├── install.sh                                   # macOS / Linux / Git Bash 一键安装脚本
└── skills/
    ├── hw-mcu-workflow/                         # 总控编排 + 双入口门禁 + 白话确认单 + 双模型交叉审图 SOP
    │   ├── SKILL.md
    │   └── references/
    │       └── module-integration-checklist.md  # 核心板+模块合板去重核查表（防倒灌/合并LDO/合并I2C上拉等）
    ├── hw-sourcing-and-schematic/               # Gate 2 & Gate 3：选型细则、子电路、原理图与脚本验错
    │   ├── SKILL.md
    │   ├── references/
    │   │   ├── preferred-parts-jlc.md           # 已核实的嘉立创常用基础库料号 + 工业基准型号清单
    │   │   ├── selection-design-rules.md        # LDO vs Buck 阈值、3.3V 直驱 MOS、电感/偏压与 SMT 省钱约束
    │   │   └── standard-subcircuits.md          # 基于 ST AN2586/AN4488 等官方手册的标准子电路规范
    │   └── scripts/
    │       ├── check_bom.py                     # 零依赖 BOM 校验脚本（位号/封装/C号/耐压降额/SMT换料警告）
    │       └── diff_netlist.py                  # 零依赖网表逐脚比对脚本（CSV/JSON/文本网表 vs pinout-lock.csv）
    ├── hw-4layer-pcb-rules/                     # Gate 4：2~4 层全自动布局布线闭环（4层规则不动 + 2层小板专项）
    │   ├── SKILL.md
    │   └── references/
    │       ├── 2layer-small-board-guidelines.md # ≤10×10cm 简单2层板（底层地连续/关键线先布/换层回流/布不通调整）
    │       ├── jlc-2-4layer-rules.md            # 免费打样约束、JLC04161H-7628/3313 叠层与安全 DRC 参数
    │       └── routing-guidelines.md            # 功能岛几何红线、过孔载流并联数表、USB/SPI/CAN/485/ADC 规则
    └── pcb-revision-release/                    # Gate 5：投板前终检、生产文件打包与嘉立创下单参数确认单
        └── SKILL.md
```

---

## 快速安装

### 1. 前置要求
- **嘉立创 EDA 专业版桌面客户端**：建议 **`v4.1.118` 及以上**（支持 CLI 与 Source API；推荐在扩展市场安装 **FreeRouting** 扩展以配合全自动布线）；
- **Python 3**（用于运行 `check_bom.py` 和 `diff_netlist.py`，零第三方库依赖）；
- **Codex / Antigravity / Claude Code** 任意一种兼容 Agent Skills 的客户端。

### 2. Windows PowerShell 一键安装

```powershell
git clone https://github.com/Tsaiguohua/mcu-hw-workflow-skills.git
cd mcu-hw-workflow-skills

# 安装到 Codex 默认目录（~/.codex/skills），同时拉取嘉立创官方 easyeda-cli-skill
.\install.ps1 -Target codex -WithEasyEdaCli
```

> **Antigravity 与 Codex 双端共用配置**：
> 在 `~/.gemini/config/skills.json` 中挂载 `~/.codex/skills`，即可一处安装、双端共用并方便执行“双模型交叉审图”：
> ```json
> {
>   "entries": [
>     {
>       "path": "~/.codex/skills"
>     }
>   ]
> }
> ```

### 3. macOS / Linux / Git Bash 安装

```bash
git clone https://github.com/Tsaiguohua/mcu-hw-workflow-skills.git
cd mcu-hw-workflow-skills
chmod +x install.sh

./install.sh --target codex --with-easyeda-cli
```

---

## 独立校验脚本用法（Harness）

```bash
# 1. Gate 2 / Gate 5：校验 sourcing-lock.csv（支持 --strict --require-verified 与 --json）
python skills/hw-sourcing-and-schematic/scripts/check_bom.py path/to/sourcing-lock.csv --strict --require-verified

# 2. Gate 3：非空、覆盖范围及逐脚比对（可联合 --bom 查漏放器件）
python skills/hw-sourcing-and-schematic/scripts/diff_netlist.py \
  --expected path/to/pinout-lock.csv \
  --actual path/to/exported_netlist.csv \
  --bom path/to/sourcing-lock.csv \
  --min-coverage 80
```

---

## 实战用法示例

### 场景 A：核心板 + 外挂模块合板（软件已调通 → 全 AI 集成打板）
> “调用 `hw-mcu-workflow`，我手头有一套调通的 STM32F407ZGT6 核心板固件（目录在 `./firmware`），外挂了 OLED、RS485 和电机驱动模块。我不懂硬件和布线，请按模式 A 全 AI 闭环推进，先走到 Gate 1 给出合板去重清单和《白话红线自检单》让我确认。”

### 场景 B：从零整板设计（4 层免费板全自动闭环）
> “调用 `hw-mcu-workflow`，用模式 B 设计一块 4 层 STM32F103C8T6 采集板：Type-C 5V 供电、CH340C 串口、SWD 接口、1 路 CAN（SN65HVD230）、2 个按键和状态灯。严格按 Gate 1 ~ Gate 5 推进，每个门禁跑通校验脚本后用白话跟我汇报。”

---

## 人机分工与重要免责声明

1. **全 AI 闭环的能力边界**：通过 4 层整层铺地 + FreeRouting 自动布线 + 脚本硬校验 + 3D 截屏复核，本工作流能够覆盖绝大多数常规 1~4 层单片机控制与模组合板项目；但对于**超高速数字接口（如 DDR/以太网百兆千兆高密）、射频天线调谐、大功率强电安规**，仍需专业硬件审查。
2. **最终下单由人把关**：投板或 SMT 下单前，请务必在嘉立创下单助手中查看「Gerber 预览 / 3D 视图」并确认实时库存与价格后再付款。

---

## 配套项目与致谢

- **软件侧嵌入式工作流（推荐搭配使用）**：[Tsaiguohua/mcu-ai-workflow-skills](https://github.com/Tsaiguohua/mcu-ai-workflow-skills)
- **嘉立创官方客户端驱动 Skill**：[easyeda/easyeda-cli-skill](https://github.com/easyeda/easyeda-cli-skill)（本仓库仅通过安装脚本引导从官方仓库拉取，不包含其源码）
- 规范思路吸收自社区开源优秀项目（`Keitark/pcba-design-skills`、`daishuge/pcb-skill`、`IxTechCrypto/kicad-skills`、`ChengminLi/AI-PCB-layout`）及 ST 官方应用笔记 **AN2586** / **AN4488**。

---

## License

[MIT License](./LICENSE)
