# MCU 1~4 层板硬件 AI 开发工作流（V2.2 全 AI 零外包闭环版）

> **面向谁**：懂软件与产品需求、但不擅长硬件细节与手工 PCB 布线的嵌入式开发者。  
> **覆盖范围**：基于 **STM32F103 / STM32F407 及国产单片机（GD32 / CH32 / CW32 等）** 的 **1~4 层控制板与外设集成板**。  
> **适配客户端**：**Codex**、**Antigravity**（一处安装双端共用）、**Claude Code** 等兼容 Agent Skills 标准的工具，下层直连 **嘉立创 EDA 专业版（JLCEDA Pro）**。

---

## 一、这套工作流解决什么痛点？

光给 AI 接上嘉立创官方 `easyeda-cli-skill`（只有“手和眼”）远远不够——没有工程门禁与确定性脚本兜底，AI 很容易犯**凭记忆编造 `Cxxxxx` 料号、原理图漏绑 PCB 封装、漏掉 F407 `VCAP` 电容、Type-C `CC1/CC2` 错并联、合板时多路 LDO 互灌、自动布线只打 1 颗电源过孔**等低级致命错误。

本项目提供一套**“软件单元测试思维”驱动的 5 门禁硬件闭环**：

```text
【入口分流】
  ├─ 模式 A：核心板 + 外挂模块合板（软件已调通 → 自动去重 LDO/I2C上拉/防倒灌 → 集成整板）
  └─ 模式 B：从零整板正向设计（需求 → 电源树 → MCU 手册查证 → 引脚规划）
        │
        ▼  Gate 1：冻结引脚表 pinout-lock.csv + 电源树 + 白话确认单
        ▼  Gate 2：立创基础库优选料 + 标准子电路 → sourcing-lock.csv → [check_bom.py]
        ▼  Gate 3：嘉立创分页原理图 + 真实封装 → 原生 Protel2/JSON 网表 → [diff_netlist.py] + 双模型互审
        ▼  Gate 4：层数分流（4层整层铺地 / ≤10×10cm 2层防碎地）→ 功能岛布局 → FreeRouting 自动布线
                   → 原生 DRC=0 & 飞线=0 → [check_pcb_basics.py] + 2D/3D 截屏复核 → layout-review.md
        ▼  Gate 5：原理图-PCB 同步 → Gerber/BOM/CPL 打包 + 《嘉立创下单参数确认单》→ 用户看 3D 下单
```

---

## 二、为什么只写这 3 个脚本？（务实工具分工边界）

我们坚持**不堆叠高误报、容易随 EDA 内部接口变动而失效的“玩具脚本”**，把确定性脚本、嘉立创原生引擎与多模态视觉看图拆在各自最擅长的边界上：

| 检验 / 操作项 | 采用方案 | 为什么这样做？ |
| :--- | :--- | :--- |
| **BOM 完整性、耐压降额、SMT 成本** | **`check_bom.py`**（确定性脚本） | 零误报抓重复位号、缺封装、`Qty` 不符、耐压不足、`6.3V` 误用 `5V` 轨、同值阻容未合并；区分 `ERROR`（硬阻断）与 `CRITICAL_WARN`（放行条件）并支持 `SourceVerified` 核对标记 |
| **原理图网表逐脚 & 全覆盖核对** | **`diff_netlist.py`**（确定性脚本） | 直接吃进 **嘉立创原生 Protel2 网表 / 嵌套 JSON / CSV / KiCad 网表**；防空网表假 PASS，支持 `--bom` 联查防止原理图漏放元件 |
| **退耦/VCAP 距离 & 电源过孔载流** | **`check_pcb_basics.py`**（确定性脚本） | 纯坐标与孔径/电流数学判定，100% 精准揪出退耦电容远离芯片与“单过孔保险丝” |
| **2D 间距、短路、开路、飞线统计** | **嘉立创 EDA 原生 DRC** | EDA 内核自带，最权威，不重复造轮子 |
| **3D 机械干涉、2 层底层碎地、功能岛布局** | **AI 功能岛规划 + 分层/3D 截屏看图** | 强行写通用排布与铜皮切割多边形算法既重又易误报；AI 分区摆放 + FreeRouting 自动绕线 + `easyeda-cli` 截分层图与 3D 图视觉复核，实战效果远胜脆弱脚本 |

---

## 三、5 道强制门禁与关键放行规则

| 门禁 | 阶段 | 负责 Skill / 脚本 | 核心强制放行条件 |
| :--- | :--- | :--- | :--- |
| **Gate 1** | 架构、电源树与引脚冻结 | `hw-mcu-workflow` | 明确模式 A/B；产出电源树、`pinout-lock.csv`（`Ref,Pin,Net`）、合板去重清单；经工程师确认 |
| **Gate 2** | 选型、降额与 BOM 验收 | `hw-sourcing-and-schematic`<br>`scripts/check_bom.py` | 优先复用立创基础库；**严禁编造 `Cxxxxx`**（所有非 DNP 料号必须经嘉立创实际器件库核实真实封装与实时库存，`SourceVerified=Yes`）；`check_bom.py` 退出码 = `0`，`CRITICAL_WARN` 须经明确同意才可放行 |
| **Gate 3** | 原理图绘制与网表校验 | `hw-sourcing-and-schematic`<br>`scripts/diff_netlist.py` + `easyeda-cli` | 分页绘制、100% 绑定真实封装；ERC = `0`；`diff_netlist.py` 联合 `--bom` 退出码 = `0`（非空、器件全覆盖、`0` 漏接/错接）；推荐执行**双模型交叉审图** |
| **Gate 4** | 2~4 层自动布局布线 | `hw-4layer-pcb-rules`<br>`scripts/check_pcb_basics.py` + `easyeda-cli` | **4 层板**（整层 GND + `JLC04161H-7628/3313`）或 **≤10×10cm 2 层小板**（Bottom 保连续地 + 关键线先布锁定 + 换层伴随回流地孔 + 6 步布不通止损）；FreeRouting / 内置自动布线至 **DRC=0 & 飞线=0**；通过 `check_pcb_basics.py` 与截屏复核，落盘 `layout-review.md` |
| **Gate 5** | 投板 / SMT 发布放行 | `pcb-revision-release` + `easyeda-cli` | 原理图-PCB 同步；终检 `check_bom.py`；核查丝印版本号/1脚点/极性/DNP；输出 Gerber + BOM + CPL + **《嘉立创下单参数确认单》** |

---

## 四、仓库结构与内置资源

```text
mcu-hw-workflow-skills/
├── README.md
├── LICENSE (MIT)
├── install.ps1                                  # Windows PowerShell 一键安装脚本
├── install.sh                                   # macOS / Linux / Git Bash 一键安装脚本
└── skills/
    ├── hw-mcu-workflow/                         # 总控编排：双入口、5 门禁、白话红线自检单、交叉审图 SOP
    │   ├── SKILL.md
    │   └── references/
    │       └── module-integration-checklist.md  # 核心板+模块合板去重核查表（LDO/上拉/防倒灌/BOOT/SWD）
    ├── hw-sourcing-and-schematic/               # Gate 2 & Gate 3：选型、标准子电路、原理图与脚本验错
    │   ├── SKILL.md
    │   ├── references/
    │   │   ├── preferred-parts-jlc.md           # 已核实的嘉立创常用基础库 Cxxxxx 料号 + 工业基准型号
    │   │   ├── selection-design-rules.md        # LDO vs Buck 阈值、3.3V 直驱 MOS、电感/MLCC 偏压、SMT 省钱原则
    │   │   └── standard-subcircuits.md          # 基于 ST AN2586/AN4488 等官方手册的标准子电路（F407 VCAP/Type-C/CH340C/CAN/485）
    │   └── scripts/
    │       ├── check_bom.py                     # 零依赖 BOM 校验（非空/Qty核对/降额/三级警告/SourceVerified 门禁）
    │       └── diff_netlist.py                  # 零依赖网表比对（支持 Protel2/嵌套JSON/CSV/KiCad + --bom 覆盖联查）
    ├── hw-4layer-pcb-rules/                     # Gate 4：2~4 层自动布局布线闭环 + 轻量坐标过孔校验
    │   ├── SKILL.md
    │   ├── references/
    │   │   ├── jlc-2-4layer-rules.md            # 嘉立创 2/4 层免费打样约束、JLC04161H-7628/3313 叠层与安全 DRC
    │   │   ├── routing-guidelines.md            # 量化几何红线、过孔载流表、USB/SPI/SDIO/FSMC/CAN/485/ADC 规则
    │   │   └── 2layer-small-board-guidelines.md # ≤10×10cm 2 层小板（底层地连续/关键线先布/换层回流/6步调通策略）
    │   └── scripts/
    │       └── check_pcb_basics.py              # 零依赖 PCB 核查（退耦/VCAP 距离 + 电源过孔并联载流）
    └── pcb-revision-release/                    # Gate 5：投板终检、四件套归档与《嘉立创下单参数确认单》
        └── SKILL.md
```

---

## 五、快速安装与双端共用

### 1. 环境前置
- **嘉立创 EDA 专业版桌面客户端**：推荐 **`v4.1.118` 及以上**（支持完整 CLI 与 Source API；建议在扩展市场安装 **FreeRouting** 扩展）；
- **Python 3**（运行 3 个校验脚本，零第三方库依赖）；
- **Codex** / **Antigravity** / **Claude Code** 任一客户端。

### 2. 一键安装

**Windows (PowerShell):**
```powershell
git clone https://github.com/Tsaiguohua/mcu-hw-workflow-skills.git
cd mcu-hw-workflow-skills

# 安装 4 个硬件 Skill 到 ~/.codex/skills，并从官方仓库拉取 easyeda-cli-skill
.\install.ps1 -Target codex -WithEasyEdaCli
```

**macOS / Linux / Git Bash:**
```bash
git clone https://github.com/Tsaiguohua/mcu-hw-workflow-skills.git
cd mcu-hw-workflow-skills
chmod +x install.sh

./install.sh --target codex --with-easyeda-cli
```
*(可用 `--target claude`、`--target agents` 或 `--dir <自定义目录>` 安装到其他客户端。)*

### 3. Antigravity + Codex 一份配置双端共用（还能互相交叉审图）
在 `~/.gemini/config/skills.json` 中添加 `~/.codex/skills` 即可让 Antigravity 自动加载同一份技能目录：
```json
{
  "entries": [
    {
      "path": "~/.codex/skills"
    }
  ]
}
```

---

## 六、3 个校验脚本命令行参考（可独立作为 CI / Harness 使用）

```bash
# 1. BOM 非空、降额、料号核实与 SMT 成本校验（Gate 2 / Gate 5）
python skills/hw-sourcing-and-schematic/scripts/check_bom.py sourcing-lock.csv --strict --require-verified

# 2. 网表非空、覆盖范围与逐脚比对（Gate 3，原生支持嘉立创 Protel2 / 嵌套 JSON / CSV）
python skills/hw-sourcing-and-schematic/scripts/diff_netlist.py \
  --expected pinout-lock.csv \
  --actual exported_netlist.net \
  --bom sourcing-lock.csv \
  --min-coverage 80

# 3. 退耦电容距离与电源过孔并联载流校验（Gate 4，先用 --print-schema 查看输入格式）
python skills/hw-4layer-pcb-rules/scripts/check_pcb_basics.py --print-schema
python skills/hw-4layer-pcb-rules/scripts/check_pcb_basics.py pcb-metrics.json
```

---

## 七、实战开跑 Prompt 示例

### 示例 1：核心板 + 模块合板集成（模式 A）
> “调用 `hw-mcu-workflow`，我手头有一套调通的 STM32F407ZGT6 工程（在 `./firmware`），外挂了 OLED、RS485 和电机驱动模块。我不懂硬件和手工布线，请按模式 A 全 AI 闭环推进：先走 Gate 1 帮我提取固件引脚、输出合板去重清单和《白话红线自检单》让我确认。”

### 示例 2：4 层免费板从零设计（模式 B）
> “调用 `hw-mcu-workflow`，用模式 B 设计一块 4 层 STM32F103C8T6 采集板：Type-C 5V 供电、CH340C 串口、SWD 下载、1 路 CAN（SN65HVD230）、2 个按键和状态灯。严格按 Gate 1~5 推进，每个门禁跑完 Python 脚本后用白话汇报。”

### 示例 3：≤ 10×10cm 2 层简单小板
> “调用 `hw-4layer-pcb-rules`，按 `2layer-small-board-guidelines.md` 把当前简单采集小板做成 2 层板：重点保住 Bottom 层地连续性、先锁电源干线与晶振退耦、跑 FreeRouting 后再用 `check_pcb_basics.py` 和分层截屏核查。”

---

## 八、配套项目、版权边界与免责声明

- **软件侧嵌入式工作流**：[Tsaiguohua/mcu-ai-workflow-skills](https://github.com/Tsaiguohua/mcu-ai-workflow-skills)（与本仓库 Gate 1 深度联动：`mcu-datasheet-extractor`、`schematic-interface-analyzer`、`product-requirement-organizer` 等）。
- **嘉立创官方客户端驱动 Skill**：[easyeda/easyeda-cli-skill](https://github.com/easyeda/easyeda-cli-skill)（本仓库仅通过安装脚本按需从官方仓库拉取，不包含任何官方源码）。
- **免责声明**：本工作流能通过门禁与脚本拦截绝大多数低级设计失误，但对超高速数字接口（DDR/千兆网）、射频调谐与强电安规仍需专业硬件审查；**打样或 SMT 下单前请务必人工核实立创商城实时库存并在下单助手查看 3D 预览**。

## License

[MIT License](./LICENSE)
