# MCU 1~4 层板硬件 AI 开发工作流（Skills）

面向 **STM32F103 / STM32F407 及国产单片机（GD32 / CH32 / CW32 等）** 的 **1~4 层板硬件设计 Agent Skills**，结合 **嘉立创 EDA 专业版（JLCEDA Pro / EasyEDA Pro）** 与 **立创基础库 / 4 层免费打样工艺**，通过 **5 道强制门禁** 规范 AI 辅助完成从方案架构、器件选型、原理图绘制、网表核对、PCB 规则审查到投板发布的全流程。

> **双入口定位**：同时支持 **「核心板 + 外挂模块合板集成」**（软件已调通 → 集成整板）与 **「从零整板正向设计」**，适用于 **Codex / Antigravity / Claude Code** 等兼容 Agent Skills 标准的 AI 工具。

---

## 为什么做这套工作流？

只给 AI 接上嘉立创 API/CLI（"手和眼"）是不够的。没有工程约束时，AI 很容易出现**凭记忆编造立创料号、画完原理图忘绑 PCB 封装、忽略 F407 `VCAP` 电容、Type-C `CC1/CC2` 并联共用下拉电阻、合板时多个模块电源 LDO/I2C 上拉冲突**等典型低级硬件事故。

本仓库采用**上下两层解耦架构**：

```text
┌──────────────────────────────────────────────────────────────────────┐
│ 上层：本仓库硬件工程规范 Skills（“大脑 + 5 道工程门禁”）             │
│  hw-mcu-workflow → hw-sourcing-and-schematic → hw-4layer-pcb-rules   │
│                  → pcb-revision-release                              │
│  （按需联动嵌入式软件/手册技能：mcu-datasheet-extractor 等）          │
└──────────────────────────────────┬───────────────────────────────────┘
                                   ▼ 调用
┌──────────────────────────────────────────────────────────────────────┐
│ 下层：嘉立创官方执行技能（独立安装，不混入本仓库源码）                 │
│  easyeda/easyeda-cli-skill（控制本地嘉立创 EDA 专业版客户端）         │
└──────────────────────────────────┬───────────────────────────────────┘
                                   ▼ 驱动
                     嘉立创 EDA 专业版（v4.1.118+）
```

---

## 5 道强制门禁总览

| 门禁 | 阶段 | 核心负责 Skill | 强制放行标准（Gate Criteria） |
| :--- | :--- | :--- | :--- |
| **Gate 1** | 架构、电源树与引脚表冻结 | `hw-mcu-workflow` | 区分合板/整板模式；供电域与电流余量清晰、无引脚复用冲突、合板模式 100% 兼容已有固件、工程师确认冻结 |
| **Gate 2** | 选型、降额与子电路复核 | `hw-sourcing-and-schematic` | 优先立创基础库优选料；**严禁编造 `Cxxxxx` 编号**；无缺失封装占位件；电容耐压/电源电流/电阻功率降额达标 |
| **Gate 3** | 嘉立创原理图与网表核对 | `hw-sourcing-and-schematic` + `easyeda-cli` | 按功能分页、统一网络名、100% 绑定真实立创封装；ERC 致命错误 = 0；导出网表与 Gate 1 引脚表逐脚 100% 一致 |
| **Gate 4** | 2~4 层 PCB 规则与布局审查 | `hw-4layer-pcb-rules` + `easyeda-cli` | 满足嘉立创安全工艺规则；退耦/晶振/DC-DC/ESD 关键回路审查通过；复杂走线由工程师精修后实现 DRC = 0、飞线 = 0 |
| **Gate 5** | 投板打样 / SMT 发布门禁 | `pcb-revision-release` + `easyeda-cli` | 原理图-PCB 同步、100% 封装与料号/DNP 标记核对、丝印版本号与极性完整、Gerber/BOM/CPL 一致归档 |

---

## 仓库目录与技能清单

```text
mcu-hw-workflow-skills/
├── README.md
├── LICENSE (MIT)
├── install.ps1                         # Windows 一键安装脚本
├── install.sh                          # macOS / Linux / Git Bash 一键安装脚本
└── skills/
    ├── hw-mcu-workflow/                # 总控编排 + 双入口门禁
    │   ├── SKILL.md
    │   └── references/
    │       └── module-integration-checklist.md  # 核心板+模块合板去重核查表（防倒灌/合并LDO/合并I2C上拉等）
    ├── hw-sourcing-and-schematic/      # Gate 2 & Gate 3：选型、标准子电路、原理图与网表校验
    │   ├── SKILL.md
    │   └── references/
    │       ├── preferred-parts-jlc.md           # 已核实的嘉立创常用基础库料号 + 工业基准型号清单
    │       └── standard-subcircuits.md          # 基于 ST AN2586/AN4488 等官方手册的标准子电路规范
    ├── hw-4layer-pcb-rules/            # Gate 4：嘉立创 2~4 层工艺、叠层与关键回路审查
    │   ├── SKILL.md
    │   └── references/
    │       └── jlc-2-4layer-rules.md            # 免费打样约束、JLC04161H-7628/3313 叠层与安全 DRC 参数
    └── pcb-revision-release/           # Gate 5：投板/SMT 前放行检查与生产文件包归档
        └── SKILL.md
```

---

## 快速安装

### 1. 前置要求
- **嘉立创 EDA 专业版（JLCEDA Pro / EasyEDA Pro）桌面客户端**：建议使用 **`v4.1.118` 及以上版本**（支持完整 CLI 与 Source API）；
- 支持 Agent Skills 标准的客户端：**Codex**、**Antigravity** 或 **Claude Code**。

### 2. Windows PowerShell 一键安装

```powershell
git clone https://github.com/Tsaiguohua/mcu-hw-workflow-skills.git
cd mcu-hw-workflow-skills

# 安装到 Codex 默认目录（~/.codex/skills），同时拉取嘉立创官方 easyeda-cli-skill
.\install.ps1 -Target codex -WithEasyEdaCli
```

> **Antigravity 与 Codex 双端共用配置**：
> 在 `~/.gemini/config/skills.json` 中挂载 `~/.codex/skills`，即可一处安装、双端同步生效：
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

# 可选 --target: codex（默认） | claude | agents，或 --dir 指定自定义目录
./install.sh --target codex --with-easyeda-cli
```

---

## 实战用法示例

### 场景 A：核心板 + 外挂模块合板（软件已调通 → 集成整板）
> “调用 `hw-mcu-workflow`，我手头有一套调通的 STM32F407ZGT6 核心板固件（目录在 `./firmware`），外挂了 OLED、RS485 和电机驱动模块。请先按模式 A 走 Gate 1 和 Gate 2：提取固件引脚配置，列出合板去重清单、电源树和立创优选 BOM，让我确认后再画原理图。”

### 场景 B：从零整板正向设计（4 层板控制板）
> “调用 `hw-mcu-workflow`，用模式 B 设计一块 4 层 STM32F103C8T6 传感器采集板：Type-C 5V 供电、CH340C 串口、SWD 接口、1 路 CAN（SN65HVD230）、2 个按键和状态灯。请严格按 Gate 1 → Gate 2 → Gate 3 分阶段推进，每个门禁停下来让我核对。”

### 场景 C：投板前最终检查
> “调用 `pcb-revision-release`，按 Gate 5 帮我检查当前嘉立创 EDA 工程是否具备投板打样条件，核对 DRC、封装绑定、丝印极性与版本号，并检查 Gerber / BOM / CPL 导出一致性。”

---

## 人机分工与重要免责声明

1. **AI 做初稿与把关，工程师做决策与复核**：
   - 本工作流能够帮你堵住绝大部分原理图低级错误、封装遗漏、合板电源/上拉冲突与工艺参数误设；
   - **但复杂关键 PCB 走线（如高速差分、晶振包地、DC-DC 功率回路铺铜）仍建议由工程师人工精修**；
   - **投板或 SMT 下单前，请务必人工核实立创商城实时库存、最新 `Cxxxxx` 料号与 3D 机械干涉**。
2. **物料号边界**：`preferred-parts-jlc.md` 中带 `Cxxxxx` 的条目为常见基础/高现货基准料，其余推荐型号均要求 AI 在立创库实时检索确认后再写入 BOM，禁止盲信或编造料号。

---

## 配套项目与致谢

- **软件侧嵌入式工作流（推荐搭配使用）**：[Tsaiguohua/mcu-ai-workflow-skills](https://github.com/Tsaiguohua/mcu-ai-workflow-skills)（涵盖 `mcu-datasheet-extractor`、`schematic-interface-analyzer`、`product-requirement-organizer`、`firmware-dev-executor` 等，与本仓库 Gate 1 深度联动）。
- **嘉立创官方客户端驱动 Skill**：[easyeda/easyeda-cli-skill](https://github.com/easyeda/easyeda-cli-skill)（本仓库仅通过安装脚本引导从官方仓库拉取，不包含其源码）。
- 硬件标准子电路参考了 ST 官方应用笔记 **AN2586**（STM32F10xxx hardware development）、**AN4488**（STM32F4xxxx hardware development）及各芯片官方数据手册。

---

## License

[MIT License](./LICENSE)
