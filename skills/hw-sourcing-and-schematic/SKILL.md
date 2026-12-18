---
name: hw-sourcing-and-schematic
description: 负责 1~4 层板单片机硬件的量化选型、立创基础库优选料复用、正规标准子电路设计、嘉立创 EDA 原理图分页绘制、真实封装绑定，并通过强制账本 sourcing-lock.csv 与 Python 自动校验脚本（check_bom.py / diff_netlist.py）严控 Gate 2 与 Gate 3 放行质量。当需要生成或审核 BOM、核查选型降额、搭建 STM32/国产 MCU 最小系统、或在嘉立创 EDA 专业版绘制定稿原理图并做网表比对时使用。
---

# 元器件选型、脚本校验与嘉立创原理图规范（Gate 2 & Gate 3）

本技能承接 `hw-mcu-workflow` 冻结的 Gate 1（`pinout-lock.csv` 与电源树），负责用**量化选型规则 + 结构化账本 + 确定性 Python 脚本**守住 Gate 2 与 Gate 3，不依赖人眼肉眼兜底。

---

## 一、Gate 2：量化选型、降额与 BOM 脚本验收

### 选型铁律（5 条）
1. **优选料库优先 + 控制贴片成本**：优先选用 [preferred-parts-jlc.md](./references/preferred-parts-jlc.md) 中已核实过的立创基础库/通用料号；**同类同参数阻容在整块板上必须统一使用同一个 `Cxxxxx` 编号**，避免混用多个扩展库料号白交嘉立创 SMT 换料费。
2. **量化选型边界**：电源 LDO vs Buck 切换阈值、3.3V 直驱 MOSFET、功率电感计算、常用 Flash/EEPROM/电机驱动及国产 MCU 替代核对，必须严格遵守 [selection-design-rules.md](./references/selection-design-rules.md)。
3. **严禁编造立创编号**：凡未收录在 `preferred-parts-jlc.md` 表 1~5 的器件，必须先通过嘉立创 EDA 器件库/立创商城检索确认**真实型号、封装、实时库存、基础/扩展库分类与 `Cxxxxx` 编号**，严禁凭记忆猜写。
4. **标准子电路必须合规**：电源、MCU 最小系统（含 F407 `VCAP`）、Type-C（`CC1/CC2` 独立 5.1kΩ）、SWD、CH340C、CAN/485 必须对照 [standard-subcircuits.md](./references/standard-subcircuits.md) 核查。
5. **强制落盘 `sourcing-lock.csv`**：禁止仅在对话里口头列一张表格。必须输出标准 CSV 文件，包含列：
   `Designator,Value,MPN,Package,LCSC,LibraryType,Qty,MaxWorkVoltageV,RatedVoltageV,SourceVerified,VerifySource,DNP,Notes`
   - **`SourceVerified`（`Yes`/`No`）与 `VerifySource`（`JLCEDA_Lib`/`LCSC_Web`/`PreferredParts`）**：**料号真实性双轨原则**——静态脚本只验格式、位号与耐压降额，**不能证明料号真实有效或当前有货**；所有非 DNP 料号必须在嘉立创 EDA 实际器件库（`easyeda-cli` 或客户端器件库面板）核查真实封装与实时库存后，才允许标为 `Yes`。

### Gate 2 自动脚本强验收与分级放行条件
产出 `sourcing-lock.csv` 后，**必须**运行本技能自带的零依赖校验脚本：

```bash
python <skill-dir>/scripts/check_bom.py sourcing-lock.csv
# 严格门禁（将 CRITICAL_WARN 一并阻断，或要求全料号已核实）：
# python <skill-dir>/scripts/check_bom.py sourcing-lock.csv --strict --require-verified
```

- **`ERROR`（硬阻断，退出码 `1`，绝对禁止放行）**：空文件/0 行有效非 DNP 器件、位号重复、缺封装、非 DNP 缺/非法 `C` 号、`Qty` 缺失或与展开位号数不等、电容耐压 `< 1.5 × 工作电压` 或 `≤ 6.3V` 电容误用于 `≥ 4.5V` 轨。
- **`CRITICAL_WARN`（关键警告，不可静默跳过）**：包括“未通过 `SourceVerified=Yes` 核实真实器件库”“电容缺少耐压参数”“缺失基础/扩展库属性”等。**放行条件**：AI 必须逐条列出原因、风险和补救动作并经工程师显式同意（或补全核实后重跑 `--strict --require-verified` 通过）才允许进入 Gate 3。
- **`WARN`（一般成本/优化提示）**：同值阻容未合并料号、扩展库种类偏多（> 8 种）、DNP 提示等。

---

## 二、Gate 3：嘉立创原理图绘制与网表脚本逐脚比对

### 原理图规范
1. **按功能分页/分框**：`01_Power`、`02_MCU_Core`、`03_Debug_USB`、`04_Interfaces`（或 `05_Peripherals`）。
2. **统一网络命名**：电源轨全工程一致命名（`+5V`、`VBUS`、`+3V3`、`VDDA`、`GND`、`GNDA`）；差分对带 `_DP`/`_DM` 或 `_H`/`_L`；低有效信号带 `_N` 或 `N` 前缀（如 `NRST`、`SPI1_CS_N`）；刻意悬空引脚必须放置 No Connect (`X`)。
3. **100% 绑定真实封装与料号**：通过 `easyeda-cli` 放置器件时，必须关联嘉立创器件库真实器件与 `sourcing-lock.csv` 一一对应，不允许出现无封装纯符号。

### Gate 3 强制验收（ERC + 非空/覆盖/逐脚比对 + 交叉审图）
1. **ERC 检查**：运行嘉立创 ERC，**致命错误 = `0`**。
2. **网表自动非空、覆盖范围与逐脚比对（核心兜底）**：
   - 使用 `easyeda-cli` 导出当前原理图网表；
   - 运行本技能自带的 `diff_netlist.py`，建议联合 `--bom sourcing-lock.csv` 同步检查器件覆盖范围（防止只挑几个引脚对比就假通过，或 BOM 中买了器件却漏放在原理图上）：

```bash
python <skill-dir>/scripts/diff_netlist.py \
  --expected pinout-lock.csv \
  --actual exported_netlist.csv \
  --bom sourcing-lock.csv \
  --min-coverage 80
```

   - **非空与覆盖防线**：若 `pinout-lock.csv` 或导出网表有效连接引脚数为 `0`、或存在预期器件/BOM 器件完全未出现在网表中、或低于 `--min-coverage`，脚本直接返回退出码 `1`；若预期引脚覆盖实际网表不足 30%，触发 `CRITICAL_WARN` 必须说明原因并经工程师确认；
   - **原生适配嘉立创格式**：支持实际网表为 **嘉立创 Protel2 文本网表（`[...]`/`(...)`/`U1-1`）**、**嘉立创嵌套 JSON（`value.nets[].pins[]`）**、CSV（`Ref,Pin,Net`）或 KiCad 网表，无需大模型手工转格式；存在任何 `MISSING`（漏接）或 `MISMATCH`（错接）即阻断，**必须修复并重跑直到退出码为 `0`**。
3. **双模型交叉审图**：把 `sourcing-lock.csv`、网表比对结果和原理图截屏交给另一独立审图提示检查，消除隐性逻辑问题后再进入 Gate 4。
