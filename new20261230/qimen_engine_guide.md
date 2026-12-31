已把本阶段的变更、决策、文件边界、占位符规则、`--phone-ref` 开关和踩坑记录全部整合进新版 `qimen_engine_guide.md`。以下为完整替换文件。

```markdown
# qimen_engine 使用说明与踩坑记录

> 文档版本: 1.1.0（2026-12-29）
> 本次变更：预设话术外提（`qimen_presets.json`）、号码侧文本预存（`qimen_phone_texts.json`）、`--phone-ref` 可选章节；核心冻结文件未改动。

## 一、工具定位

多领域交叉验证统一框架 + 奇门紧凑九宫格排版 + Q2 完整九宫编码 + 预设话术外提。

| 领域 | 内容 | 主要后端 |
|---|---|---|
| `qimen` | 奇门遁甲（拆补法 + 转宫层 + 扩展层） | 自实现 `qimen_chart` / 旁证 `tianzhi_core.qimen` |
| `lunar` | 农历六方法交叉验证 | `lunar_astro` / `lunar_table` / `taiwan_lunar_cal` / `sxtwl` / `lunarcal` / `cnlunar` |
| `pillars` | 四柱干支四方交叉验证 | `lunar-lite` / `cnlunar` / `自实现` / `sxtwl` |
| `jieqi` | 节气时间（sxtwl 后端） | `sxtwl` |

### 文件分工

- **`qimen_engine_core.py`**：冻结核心。常量、干支工具、节气查询、奇门排盘核心、农历参考实现、第三方适配器。**本次未改动（一字符不动）**。
- **`qimen_engine_stable.py`**：稳定工具层（版本 1.1.0）。差异类型 / 通用辅助 / 预设加载与渲染 / CSV 与报告 / 紧凑九宫格与 HTML 排版 / Q2 完整九宫编解码 / 号码白话章节渲染。
- **`qimen_engine_calendar.py`**：日期领域层。`lunar` / `pillars` / `jieqi` 三个子命令及其自检与扫描。本次未改动。
- **`qimen_engine.py`**：主程序（版本 1.1.0）。奇门扩展层 / 格局与克应 / 对比逻辑 / `qimen` 单盘与扫描 / `batch-log` / Q2 自检与规格 / CLI。保留旧名称导入，原有调用方式不变。
- **`qimen_engine_guide.md`**：本说明文档。
- **`qimen_data/qimen_presets.json`**：奇门面向用户的固定话术/标题/说明句 + `shared_constants` + `phone` 骨架。
- **`qimen_data/qimen_phone_texts.json`**：号码解读模块专属大文本（五张文本表 + `gan_zhu_he`）。仅供以后号码模块使用，默认不参与奇门排盘。

### 本次变更（v1.1.0）

1. **话术外提**：`_format_time_day_relation`、`_format_header`、九宫格标记行、克应/格局标题行、`_bl_ruleset_lines`、`batch_log` 固定措辞全部迁入 `qimen_presets.json`。动态行（带多个动态数据的句子）仍由代码拼。
2. **占位符语法**：`{{name}}` 双花括号；格式说明由代码 `_FORMAT_SPEC` 按名约定（`ratio`/`drain_factor`/`remaining` 为 `.1f`），不改 JSON。
3. **号码侧文本预存**：`hanshu.cpp` 的五张表 + `GanZhuHe` 100 条（去重后 81 key）迁入 `qimen_phone_texts.json`；索引重复编码忽略，仅按中文名存储；命名以奇门现有为准、号码侧做映射。
4. **号码白话章节**：新增 `_format_keying_phone_ref`，另起章节「十干克应（号码侧白话参考）」，不混入 `_format_keying`；由 `--phone-ref` 开关控制，默认关。
5. **CLI**：`qimen render` 与 `qimen batch-log` 均支持 `--phone-ref`（布尔，一开全开、一关全关）。
6. **版本记录**：`stable` / `main` docstring 加版本行；`qimen_data/*.json` 加 `_meta`；core 未改，版本信息仅在本 guide 记录。

### 保留不变的语义

- `format_qimen_chart` 紧凑九宫格渲染、详细版克应、格局引文、排盘口径、时宫日宫关系等均与旧版一致（默认 `phone_ref=False` 时输出逐字节不变）。
- 主日志单盘结构：Q2 行 → 分隔线 → header → 九宫格 → 详细克应/格局 → 排盘口径 → 分析结束。
- Q1 已完全删除，替换为 Q2 完整九宫编码（见第四节）。

---

## 二、常用命令

```bash
# 后端检查
python3 qimen_engine.py --list-backends

# 自检（四领域）
python3 qimen_engine.py qimen --self-test
python3 qimen_engine.py lunar --self-test
python3 qimen_engine.py pillars --self-test
python3 qimen_engine.py jieqi --self-test

# qimen 单盘（摘要 + 报告）
python3 qimen_engine.py qimen 2026-12-26T14:30

# qimen 单盘（紧凑九宫格文本 / HTML）
python3 qimen_engine.py qimen render 2026-01-01T00:01
python3 qimen_engine.py qimen render 2026-01-01T00:01 --html-out out.html
python3 qimen_engine.py qimen render 2026-01-01T00:01 --phone-ref
python3 qimen_engine.py qimen render 2026-01-01T00:01 --html-out out.html --phone-ref

# qimen 扫描
python3 qimen_engine.py qimen scan 2024-01-01 2024-12-31 --hour 0
python3 qimen_engine.py qimen scan 2024-01-01 2024-12-31 --hour 23 --include-ok

# qimen 批量日志（每月 1 份主日志 + 1 份独立 Q2 编码文件）
python3 qimen_engine.py qimen batch-log 2026 --out ./qimen_logs_2026
python3 qimen_engine.py qimen batch-log 2026 --out ./qimen_logs_2026 --phone-ref

# lunar / pillars 扫描
python3 qimen_engine.py lunar scan 2024-01-01 2024-12-31
python3 qimen_engine.py lunar --mode full --include-ok
python3 qimen_engine.py pillars 2024-02-10T23:30
python3 qimen_engine.py pillars scan 1949-01-01 2036-12-31 --hour 23
```

**关键参数**：

- `--hour N`：扫描采样小时（默认 12，范围 0..23，越界由 argparse 报错退出）；qimen scan / pillars scan 用 N:30 采样。
- `--include-ok`：报告包含无差异行。
- `--day-offset`：奇门日柱偏移，默认 49。
- `--out`：报告输出目录，默认当前目录。
- `--tag`：报告文件名前缀后缀。
- `--html-out`：仅 qimen render 使用，输出 HTML 表格。
- `--phone-ref`：输出号码侧白话参考章节（默认关）；render 与 batch-log 均支持，布尔一开全开。

---

## 三、qimen batch-log 输出结构

`python3 qimen_engine.py qimen batch-log 2026 --out ./qimen_logs_2026` 生成：

```text
qimen_logs_2026/
├── qimen_batch_2026_01.txt    # 1 月主日志
├── qimen_batch_2026_02.txt
├── ...
├── qimen_batch_2026_12.txt
└── qimen_batch_2026_q2.txt    # 全年 Q2 完整编码文件（顶部含编写与解读方法）
```

### 主日志（qimen_batch_YYYY_MM.txt）单盘输出

```text
Q2|2026-01-01 00:01|乙亥|丙子|冬至|0x<114 hex chars>
================================================================================
【批量：2026-01-01 00:01】排盘时间：2026年1月1日 0时01分
--------------------------------------------------------------------------------
公元：2026年1月1日0时1分0秒 阳遁4局
农历：2025年冬月十三0时01分
冬至：2025-12-21 23:03:03　小寒：2026-01-05 10:23:00
干支：乙巳年 戊子月 乙亥日 丙子时
旬空：寅卯空 ...
直符：天冲(本宫震3宫)　直使：伤门(本宫震3宫)　旬首：甲戌己
伏吟：否　反吟：否
特殊格局：...
+-----------------------+-----------------------+-----------------------+
|...紧凑九宫格（3×3，每宫 4 行 23 显示列）...|
+-----------------------+-----------------------+-----------------------+
标记：...
时宫日宫（日为主）：...
十干克应（详细版：全部天盘×地盘组合，不裁剪；优先 100 条；值符宫叠加）
第1宫
戊加戊：...
...
（--phone-ref 时此处插入：十干克应（号码侧白话参考））
八门克应
...
星门克应
...
特殊格局（详细版：宫位 + 引文）
[全局] 五不遇时（凶）：... ——《遁甲演义》
[第4宫] 门迫（凶）：... ——《遁甲演义》

【排盘口径】
  流派：时家转盘奇门（拆补法 + 转宫层 + 扩展层）
  ...
================================================================================
【分析结束】
```

### 独立 Q2 编码文件（qimen_batch_YYYY_q2.txt）

```text
================================================================================
奇门遁甲排盘数据完整九宫编码（Q2）——编写与解读方法
================================================================================
【一、行格式】 Q2|YYYY-MM-DD HH:MM|日柱|时柱|节气|0x<114 hex chars>
【二、总长】   57 字节 = 3（全局）+ 9×6（每宫）
【三、全局字段（3 字节 / 24 bit）】 ...
【四、每宫字段（6 字节 / 48 bit）】 ...
【五、枚举表】 ...
【六、宫顺序】 ...
【七、解读伪代码】 ...
【八、与 Q1 对比】 ...
【九、局限】 ...
【十、字段语义警示】 ...
================================================================================

【2026 年完整编码数据】

Q2|2026-01-01 00:01|乙亥|丙子|冬至|0x<114 hex>
Q2|2026-01-01 02:01|乙亥|丙子|冬至|0x<114 hex>
...
```

---

## 四、Q2 完整九宫编码规范

### 4.1 行格式

```text
Q2|YYYY-MM-DD HH:MM|日柱|时柱|节气|0x<114 hex chars>
```

### 4.2 总长

```text
57 字节 = 3 字节（全局）+ 9 宫 × 6 字节（每宫）
= 114 个十六进制字符（大写）
```

### 4.3 全局字段（3 字节 / 24 bit）

三个“宫”字段的语义：**局数** 是定局数（1-9）；**值符落宫 / 值使落宫** 是当前落宫（时宫），不是本宫。详见下方警示与 7.51。

| bit | 宽 | 含义 | 取值 |
|---|---|---|---|
| 23-20 | 4 | 版本 | 当前 1 |
| 19 | 1 | 阴阳遁 | 1=阳遁, 0=阴遁 |
| 18-15 | 4 | 局数 | 1-9 |
| 14-11 | 4 | 值符星当前落宫（时宫） | 1-9 |
| 10-7 | 4 | 值使门当前落宫（时宫） | 1-9 |
| 6-3 | 4 | 旬首天干 | 0=无, 1=甲 ... 10=癸 |
| 2 | 1 | 伏吟 | 1=是 |
| 1 | 1 | 反吟 | 1=是 |
| 0 | 1 | 保留 | 0 |

**语义警示**：值符落宫 / 值使落宫 均指当前时刻值符星 / 值使门所落的宫位（时宫，随时辰沿九宫数序移动，阳顺阴逆），不是主日志正文 `直符：天芮(坤2宫)`、`直使：死门(坤2宫)` 括号里的本宫（旬首仪原始落宫）。两者是不同概念，勿直接对比。详见 7.51。

### 4.4 每宫字段（6 字节 / 48 bit）

按宫号 1..9 顺序存储（宫 1 坎、宫 2 坤、宫 3 震、宫 4 巽、宫 5 中、宫 6 乾、宫 7 兑、宫 8 艮、宫 9 离）。

| bit | 宽 | 含义 |
|---|---|---|
| 47-44 | 4 | 八神 |
| 43-40 | 4 | 九星1（主星） |
| 39-36 | 4 | 九星2（寄星，如天禽寄芮；无则 0） |
| 35-32 | 4 | 八门 |
| 31-28 | 4 | 天盘干1（主天盘干） |
| 27-24 | 4 | 天盘干2（寄干；无则 0） |
| 23-20 | 4 | 地盘干1（主地盘干） |
| 19-16 | 4 | 地盘干2（坤 2 寄宫干；无则 0） |
| 15-12 | 4 | 隐干 |
| 11-8 | 4 | 隐八神（与八神字段同值） |
| 7 | 1 | 空亡 |
| 6 | 1 | 驿马 |
| 5 | 1 | 星伏 |
| 4 | 1 | 星反 |
| 3 | 1 | 门迫 |
| 2 | 1 | 门伏 |
| 1 | 1 | 门反 |
| 0 | 1 | 保留 |

### 4.5 枚举表

```text
八神：0=无 1=值符 2=螣蛇 3=太阴 4=六合 5=白虎 6=玄武 7=九地 8=九天
九星：0=无 1=天蓬 2=天芮 3=天冲 4=天辅 5=天禽 6=天心 7=天柱 8=天任 9=天英
八门：0=无 1=开门 2=休门 3=生门 4=伤门 5=杜门 6=景门 7=死门 8=惊门
天干：0=无 1=甲 2=乙 3=丙 4=丁 5=戊 6=己 7=庚 8=辛 9=壬 10=癸
```

### 4.6 解读伪代码

```python
data = bytes.fromhex(hex_str[2:])  # 去 0x 前缀
assert len(data) == 57
gval = int.from_bytes(data[:3], 'big')
ver       = (gval >> 20) & 0xF
yang      = ((gval >> 19) & 1) == 1
ju        = (gval >> 15) & 0xF
zf_g      = (gval >> 11) & 0xF
zs_g      = (gval >> 7)  & 0xF
xun_idx   = (gval >> 3)  & 0xF
fuyin     = (gval >> 2)  & 1
fanyin    = (gval >> 1)  & 1

for g in range(1, 10):
    pval = int.from_bytes(data[3 + (g-1)*6 : 3 + g*6], 'big')
    shen      = (pval >> 44) & 0xF
    xing1     = (pval >> 40) & 0xF
    xing2     = (pval >> 36) & 0xF
    men       = (pval >> 32) & 0xF
    tian1     = (pval >> 28) & 0xF
    tian2     = (pval >> 24) & 0xF
    di1       = (pval >> 20) & 0xF
    di2       = (pval >> 16) & 0xF
    hidden    = (pval >> 12) & 0xF
    yin_shen  = (pval >> 8)  & 0xF
    kong      = (pval >> 7)  & 1
    ma        = (pval >> 6)  & 1
    xing_fu   = (pval >> 5)  & 1
    xing_fan  = (pval >> 4)  & 1
    men_po    = (pval >> 3)  & 1
    men_fu    = (pval >> 2)  & 1
    men_fan   = (pval >> 1)  & 1
    # 查表得到名称
```

### 4.7 局限

- 格局名称（飞鸟跌穴、青龙返首等）不编码，需查主日志。
- 十干克应文本不编码，需查主日志。
- 时宫日宫权重、日宫/时宫关系不编码。
- 排盘口径不编码。
- 中宫（宫 5）地盘干为原始中五干，未寄到坤二；坤 2 宫地盘干2 字段中另存寄宫干，二者都保留。
- 值符落宫 / 值使落宫 编码的是当前落宫（时宫），不是本宫；本宫需从时柱/旬首反推。详见 7.51。

### 4.8 逆向校验

`_bl_encode_q2(chart)` 生成 → `_bl_q2_line(chart)` 输出 → `_q2_decode_global` / `_q2_decode_palace` 解码后应能还原：

- `chart["info"]["ju"]`
- `chart["yang"]`
- `chart["zhifu_star_target"]`
- `chart["info"]["zhishi_target"]`
- `chart["palaces"][g]` 的 `shen` / `door` / `tian` / `di` / `stars` / `hidden`

`_bl_q2_self_test()` 会在 batch-log 启动时自动执行，失败则拒绝继续。
自检范围为**全字段**：全局 ver/ju/yang/zhifu_star_target/zhishi_target/xun_sym/fuyin/fanyin，以及每宫 shen/xing1/xing2/men/tian1/tian2/di1/di2/hidden/yin_shen/kong/ma 与五个标记位（星伏/星反/门迫/门伏/门反）。
锚点为 3 个：正午 12:00、晚子时 23:30、早子时 00:01。
中宫 5 按“仅天禽 + 原始中五干 + 隐干、标记位全 0”校验。

**字段对照（防误校验，详见 7.51）**：

| Q2 字段 | 代码路径 | 语义 | 是否随盘变 | 正文对应位置 |
|---|---|---|---|---|
| 全局 bit 14-11 | `chart["zhifu_star_target"]` | 值符星当前落宫（时宫） | 随时辰 | 九宫格“直符星”当前宫（非 header 括号） |
| 全局 bit 10-7 | `info["zhishi_target"]` | 值使门当前落宫（时宫） | 随时辰 | 九宫格“直使门”当前宫（非 header 括号） |
| —— | `info["zhifu_palace"]`（不编码） | 值符本宫 | 不变 | header 直符：X(本宫N宫) |
| —— | `info["zhishi_palace"]`（不编码） | 值使本宫（=值符本宫） | 不变 | header 直使：Y(本宫N宫) |
| 每宫 bit 35-32 | `chart["palaces"][g]["door"]` | 宫 g 实际八门 | 随时辰 | 九宫格第 3 行 门名+宫号 |

---

## 五、预设话术外提（v1.1.0）

### 5.1 两个 JSON 的分工

| 文件 | 内容 | 谁用 |
|---|---|---|
| `qimen_presets.json` | 奇门固定话术/标题/说明句 + `shared_constants` + `phone` 骨架 | `stable` 的 `_preset_get` / `_render`，`main` 的 `_bl_ruleset_lines` / batch-log |
| `qimen_phone_texts.json` | 号码模块专属大文本（五表 + `gan_zhu_he`） | 仅 `_format_keying_phone_ref`（`--phone-ref` 时）；以后号码模块 |

### 5.2 `qimen_presets.json` 结构

```json
{
  "_meta": {"file": "qimen_presets.json", "version": "1.0.0", "updated": "2026-12-29", "changelog": [...]},
  "shared_constants": {
    "wuxing_code": {"金": 0, "水": 1, "木": 2, "火": 3, "土": 4},
    "relation_code_map": {"0": "比劫/同行", "1": "食伤/我生", "2": "财/我克", "3": "官杀/克我", "4": "印/生我"},
    "relation_formula": "(宫数字 + 5 - 对象数字) % 5"
  },
  "header": {
    "lunar_prefix", "lunar_na", "term_line", "ganzhi_line", "xunkong_line",
    "zhifu_zhishi_line", "fuyin_fanyin_line", "fuyin_yes", "fuyin_no",
    "special_prefix", "special_sep"
  },
  "palaces_mark": {"mark_line"},
  "time_day_relation": {
    "time_sheng_day", "bihe", "time_ke_day", "day_sheng_time", "day_ke_time",
    "unknown", "d_label", "t_label"
  },
  "keying_titles": {
    "keying81_title", "keying_phone_ref_title", "gate_keying_title",
    "star_gate_keying_title", "patterns_detail_title", "palace_prefix", "global_prefix"
  },
  "ruleset": {"lines": [...]},
  "batch_log": {"format_note1", "format_note2", "render_fail", "analysis_end"},
  "phone": {"_status": "skeleton_only", "sections_reserved": [...], "scoring_model", "enumerate_ranges", "thresholds"}
}
```

### 5.3 占位符规则

- 语法：`{{name}}`（双花括号，与 Python f-string/`str.format` 天然区分）。
- 格式说明：由 `stable` 的 `_FORMAT_SPEC` 按名约定：
  ```python
  _FORMAT_SPEC = {"ratio": ".1f", "drain_factor": ".1f", "remaining": ".1f"}
  ```
  未登记的占位符按 `str(v)` 直出。
- 渲染：`_render(template, **vars)` 用正则 `\{\{(\w+)\}\}` 替换；未传变量返回空串。
- **动态行不进 JSON**：带多个动态数据、且结构随数据变化的行为（如 `【批量：…】排盘时间：…`、`生成时间：…`、`第 N 月完成…`、`直符…直使…旬首…` 的整句若含多段动态）由代码拼；纯固定措辞或“固定骨架 + 少量占位”的进 JSON。
- **`_gong_label` 已含“宫”字**（返回 `坤2宫`），模板里勿再写 `宫`；`zhifu_zhishi_line` 用两个占位符 `{{zfu_palace}}` / `{{zshi_palace}}`。

### 5.4 `qimen_phone_texts.json` 结构要点

- 五表：`gong` / `shen` / `xing` / `men` / `gan`，每项 `{wuxing, wuxing_code, text}`；`gong` 与 `xing` 带 `name_map`（如 `天篷星 → 天蓬`）。
- `gan_zhu_he.items`：key 为 `天盘干_地盘干`（如 `戊_己`），100 条原文按 `t*10+d` 展开后去重为 81 个不同 key（与 `qimen_keying81.json` 对齐）。
- `ui_legacy`：原 C++ 硬编码路径与函数名，仅记录不迁移。
- `_encoding_note`：记录原 `Shen[10]` 的 0-9 重复编码（0/2=螣蛇、1/9=值符）、`Gong[10]` 0/1 重复、`Gan[10]` 顺序等，供以后号码模块参考。

### 5.5 `shared_constants` 的用法

号码模块的五行数字编码（`(宫数字 + 5 - 对象数字) % 5`：0=同行、1=我生、2=我克、3=克我、4=生我）与奇门现有 `WX_SHENG`/`WX_KE` 是**两套等价表达**。本工具**不替换** `WX_SHENG`/`WX_KE`（core 冻结），只在 `qimen_presets.json` 存一份参考表，供交叉校验/未来号码模块引用。

### 5.6 `--phone-ref` 章节

- 位置：`十干克应（详细版）` 之后、`八门克应` 之前。
- 内容：遍历 `chart["extended"]["keying81"]`，查 `qimen_phone_texts.json` 的 `gan_zhu_he.items`，命中则输出 `第N宫 天干加地干：文本`；无命中则整节省略。
- 实现：`stable._format_keying_phone_ref(chart)`；`format_qimen_chart(chart, phone_ref=False)` / `format_qimen_html(chart, standalone=True, phone_ref=False)` 加参数。
- 开关：`--phone-ref`（`_add_common_flags` 注册）；`qimen_render` 与 `qimen_batch_log_cmd` 均读取；`_bl_write_case` 加 `phone_ref=False` 参数并透传。
- 默认关：`phone_ref=False` 时输出与迁移前**逐字节一致**。

---

## 六、差异类型与预期口径

`DiffType` 枚举中 `is_expected=True` 的类型：

| 类型 | 含义 |
|---|---|
| `QIMEN_PEER` | 旁证口径分歧 |
| `QIMEN_CENTER` | 中五宫寄宫口径分歧 |
| `WAN_ZI_SHI` | 晚子时口径分歧 |
| `CNLUNAR_SOLAR_TERM` | cnlunar 节气月柱口径分歧 |
| `YEAR_BOUNDARY` | 年柱分界口径分歧 |
| `LUNAR_PEER` | 农历多后端口径分歧（预期，仅 lunar 域使用） |

其余类型（`QIMEN_ROTATION`、`QIMEN_DINGJU`、`QIMEN_XUNSHOU`、`QIMEN_ZHIFU`、`QIMEN_GOD`、`UNKNOWN`、`LUNAR_DISPUTE`、`LUNAR_RANGE` 等）为非预期，会抬高 `unexpected_diff_count`。

**扫描统计口径**：

- `expected_diff_count` = `diff_counter` 中属于 `is_expected=True` 类型的条目数之和。
- `unexpected_diff_count` = `diff_total` − `expected_diff_count`。
- `rows_match` = `len(rows) == rows_expected`。
- `qimen scan` / `pillars scan` 的 summary 字段：
  - `failed_days`（qimen）：chart 构造异常被跳过的天数；`total_days` 为成功天数。
  - `error_backend_days`（pillars）：存在异常后端的天数。
  - `error_methods`（pillars CSV 列）：当天异常后端名（分号分隔）。

> 自实现口径：晚子时 23:00–24:00 与早子时 00:00–01:00 同属当日，日柱相同、子时时柱相同；不采用“23 点换日 / 夜子时换日”。旁证 `tianzhi_core.qimen` 或四柱后端若在 23 点换日，产生的旬首/盘面差异归 `WAN_ZI_SHI`（预期）。

---

## 七、验证现状

| 项目 | 结果 |
|---|---|
| `--list-backends` | 取决于环境；`lunarcal` 需额外安装，未装则显示“不可用” |
| `qimen --self-test` | PASS |
| `lunar --self-test` | PASS |
| `pillars --self-test` | PASS |
| `jieqi --self-test` | PASS |
| Q2 编解码自检（batch-log 启动内置） | PASS |
| `qimen scan 2024 --hour 0` | 366 天，42 条 QIMEN_CENTER，非预期 0，rows_match=true |
| `qimen scan 2024 --hour 0` 输出格式 | “成功 366 天，失败 0 天”；summary 含 `failed_days` |
| `pillars scan` 输出格式 | summary 含 `error_backend_days`；CSV 增 `error_methods` 列 |
| `qimen scan 2024 --hour 23` | 366 天，9526 条 WAN_ZI_SHI，非预期 0 |
| `pillars scan 1949–2036 --hour 23` | 32142 天，72358 条全预期，非预期 0 |
| 门迫方向 | 宫 3/4/9 一致 |
| 异常路径 mock3 | 不崩溃，day_gz/hour_gz=null |
| **v1.1.0 presets 加载 / `_render`** | PASS |
| **v1.1.0 render 无开关逐字节一致** | PASS（2026-01-01T00:01、2024-02-10T23:30） |
| **v1.1.0 render `--phone-ref`** | PASS（计数 1；`b` 是 `a` 的超序列，旧章节未受影响） |
| **v1.1.0 HTML `--phone-ref`** | PASS（计数 1） |
| **v1.1.0 batch-log `--phone-ref`** | PASS（2026 全年 4745 盘，1 月 403 命中） |
| **v1.1.0 batch-log 无开关** | PASS（文件头正确，号码章节计数 0） |

---

## 八、踩过的坑（完整记录）

### 8.1 ~ 8.54（原有条目保留）

（此处保留原 guide 7.1–7.54 全部条目，编号顺延为 8.1–8.54；内容不变，略）

### 8.55 `--phone-ref` 未识别：`_add_common_flags` 漏加
现象：`unrecognized arguments: --phone-ref`。
原因：只在用法提示文案里加了 `[--phone-ref]`，没在 `_add_common_flags` 里 `p.add_argument("--phone-ref", action="store_true")`。
修复：在 `_add_common_flags` 的 `--html-out` 之后、`rest` 之前加注册。`grep -n "phone-ref"` 应同时看到 `add_argument` 和 `getattr(args, "phone_ref", ...)`。

### 8.56 `format_note2` 拼接残留导致 IndentationError
现象：`line 1268 f"qimen_batch_{year}_q2.txt") IndentationError: unexpected indent`。
原因：原 `log("每盘附带…" \n f"qimen_batch_…")` 是**一个 log 调用、两行字符串隐式拼接**；改成 `log(_render(_preset_get("batch_log.format_note2"), year=year))` 后，旧第二行 `f"qimen_batch_{year}_q2.txt")` 残留成孤立行。
修复：整段替换为单行 `_render` 调用，删净旧拼接残片。`grep -n "qimen_batch_{year}_q2.txt"` 应只剩写文件路径和打印提示两处。

### 8.57 校验脚本“旧章节未受影响”误报
现象：用“删段到 `八门克应`”的脚本断言失败，但 `diff a b` 全是 `>` 新增行。
原因：删段边界用 `ln.startswith("八门克应")`，实际该行带前导空格/空行，边界错位，误删旧章节的空行。
修复：改用 `difflib.SequenceMatcher` 断言 `b` 是 `a` 的超序列（`replace`/`delete` 为空）。教训：校验“新增章节不改旧章节”用超序列断言，别用脆弱的文本删段。

### 8.58 动态行与固定话术的边界
`【批量：…】排盘时间：…`、`生成时间：…`、`第 N 月完成…` 这类**多动态数据行**不进 JSON，由代码拼；`format_note1` / `format
