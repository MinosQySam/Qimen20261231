#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qimen_engine_stable.py —— 奇门引擎 · 稳定工具层

从 qimen_engine.py 拆出的可靠部分，原则上不再修改：
  - 差异类型 / 差异记录
  - 奇门扩展层的通用辅助（五行、旺相、文本归一、数据缓存、预设渲染）
  - 报告与 CSV 输出
  - 紧凑九宫格 / HTML 排版
  - Q2 完整九宫编码与解码

本模块不依赖 qimen_engine.py；qimen_engine.py 会导入并保留旧名称。
拆分仅做代码搬迁，未改变算法与输出格式。

版本: 1.1.0（2026-12-29）  # 新增 presets 加载、_render、话术外提、_format_keying_phone_ref、phone_ref 参数
"""
from __future__ import annotations

import csv
import datetime
import html
import json
import re
import unicodedata
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

from qimen_engine_core import (
    TIANGAN, DIZHI, RING, STAR_HOME, GATE_HOME, OPPOSITE,
    TERM_NAMES, WX_KE, WX_SHENG, STAR_WUXING, PALACE_WUXING,
    DI_PAN_SYMBOLS, XUN_SHOU, _JIAZI60,
    gz_to_index, get_xun_shou, lunar_table,
)


# ============================================================
# 一、差异类型（统一枚举）
# ============================================================
class DiffType(Enum):
    CONSISTENT = "一致"
    SUSPECTED_ERROR = "疑似错误"
    UNKNOWN = "待核查"
    QIMEN_ROTATION = "转宫实现分歧"
    QIMEN_STEP = "步数推导分歧"
    QIMEN_DINGJU = "定局分歧"
    QIMEN_XUNSHOU = "旬首分歧"
    QIMEN_ZHIFU = "值符值使分歧"
    QIMEN_GOD = "八神起点分歧"
    QIMEN_PEER = "旁证口径分歧（预期）"
    QIMEN_CENTER = "中五宫寄宫口径分歧（预期）"
    WAN_ZI_SHI = "晚子时口径分歧（预期）"
    CNLUNAR_SOLAR_TERM = "cnlunar节气月柱口径分歧（预期）"
    LEAP_CHECKPOINT = "闰月口径分歧（检查点）"
    YEAR_BOUNDARY = "年柱分界口径分歧（预期）"
    LUNAR_DISPUTE = "农历日期分歧"
    LUNAR_RANGE = "农历方法超范围/异常"

    @property
    def is_expected(self) -> bool:
        return self in (DiffType.QIMEN_PEER, DiffType.QIMEN_CENTER,
                        DiffType.WAN_ZI_SHI, DiffType.CNLUNAR_SOLAR_TERM,
                        DiffType.YEAR_BOUNDARY)


@dataclass(frozen=True)
class Diff:
    domain: str
    field: str
    detail: str
    diff_type: DiffType
    meta: Optional[dict] = None

    @property
    def is_expected(self) -> bool:
        return self.diff_type.is_expected


# ============================================================
# 二、通用辅助：暗干 / 旺相 / 关系 / 数据加载
# ============================================================
def _hidden_stems(chart: dict) -> dict:
    i = chart["info"]
    hour_gz = chart["hour_gz"]
    xun_sym = i["xun_shou"][2]
    h = xun_sym if hour_gz[0] == "甲" else hour_gz[0]
    order = DI_PAN_SYMBOLS
    k = order.index(h)
    door_palace = i["zhishi_target"]
    base_di = chart["palaces"][door_palace]["di_raw"]
    used_center_fallback = (base_di == h)
    start = 5 if used_center_fallback else door_palace
    sign = 1 if chart["yang"] else -1
    out = {}
    for g in range(1, 10):
        steps = (sign * (g - start)) % 9
        out[g] = {
            "stem": order[(k + steps) % 9],
            "start_palace": start,
            "used_center_fallback": used_center_fallback,
            "rule": "值使起时干（重干起中宫）",
        }
    return {
        "rule": "值使起时干（重干起中宫）",
        "effective_hour_stem": h,
        "start_palace": start,
        "used_center_fallback": used_center_fallback,
        "detail": out,
    }


def _star_state(subject: str, env: str) -> str:
    if subject == env:
        return "相"
    if WX_SHENG[subject] == env:
        return "旺"
    if WX_SHENG[env] == subject:
        return "废"
    if WX_KE[subject] == env:
        return "休"
    return "囚"


def _element_state(subject: str, env: str) -> str:
    if subject == env:
        return "旺"
    if WX_SHENG[env] == subject:
        return "相"
    if WX_SHENG[subject] == env:
        return "休"
    if WX_KE[subject] == env:
        return "囚"
    return "死"


def _wuxing_relation(target: str, me: str) -> str:
    if target == me:
        return "比劫"
    if WX_SHENG[target] == me:
        return "印"
    if WX_SHENG[me] == target:
        return "食伤"
    if WX_KE[me] == target:
        return "财"
    if WX_KE[target] == me:
        return "官杀"
    raise ValueError(f"无效五行: {target!r}/{me!r}")


def _year_month_pillars(dt: datetime.datetime) -> tuple:
    try:
        from lunar_python import Solar
        l = Solar.fromYmdHms(dt.year, dt.month, dt.day, dt.hour, dt.minute, 0).getLunar()
        return l.getYearInGanZhiExact(), l.getMonthInGanZhiExact()
    except Exception:
        import sxtwl
        d = sxtwl.fromSolar(dt.year, dt.month, dt.day)
        yg, mg = d.getYearGZ(), d.getMonthGZ()
        return (TIANGAN[yg.tg] + DIZHI[yg.dz], TIANGAN[mg.tg] + DIZHI[mg.dz])


def _xun_yi_of_gz(gz: str) -> str:
    idx = _JIAZI60.index(gz)
    base = (idx // 10) * 10
    for i, _name, sym in XUN_SHOU:
        if i == base:
            return sym
    raise ValueError(f"无效干支: {gz}")


_T2S_NAME = str.maketrans({
    "飛": "飞", "鳥": "鸟", "風": "风", "雲": "云", "龍": "龙",
    "門": "门", "時": "时", "儀": "仪", "擊": "击", "網": "网",
    "張": "张", "竒": "奇", "熒": "荧", "歲": "岁", "陰": "阴",
    "隂": "阴", "陽": "阳", "離": "离", "對": "对", "沖": "冲",
    "輔": "辅", "開": "开", "傷": "伤", "驚": "惊", "矯": "矫",
    "宮": "宫",
})


def _t2s(s: Optional[str]) -> Optional[str]:
    return s.translate(_T2S_NAME) if isinstance(s, str) else s


def _door_key(d: Optional[str]) -> Optional[str]:
    if d is None:
        return None
    s = _t2s(d)
    return s[:-1] if s.endswith("门") else s


_QIMEN_DATA_CACHE = {}


def _qimen_data(name: str):
    if name not in _QIMEN_DATA_CACHE:
        with (Path(__file__).resolve().parent / "qimen_data" / name).open(encoding="utf-8") as f:
            _QIMEN_DATA_CACHE[name] = json.load(f)
    return _QIMEN_DATA_CACHE[name]


def _keying_relation(top_wx: str, bottom_wx: str) -> tuple:
    if top_wx == bottom_wx:
        return "比和", f"天盘干{top_wx}与地盘干{bottom_wx}比和（同五行）"
    if WX_SHENG[top_wx] == bottom_wx:
        return "生", f"天盘干{top_wx}生地盘干{bottom_wx}"
    if WX_KE[top_wx] == bottom_wx:
        return "克", f"天盘干{top_wx}克地盘干{bottom_wx}"
    if WX_SHENG[bottom_wx] == top_wx:
        return "被生", f"地盘干{bottom_wx}生天盘干{top_wx}"
    return "被克", f"地盘干{bottom_wx}克天盘干{top_wx}"


# ---- 预设话术加载与渲染 ----
_PRESET_CACHE = {}


def _presets():
    if "presets" not in _PRESET_CACHE:
        p = Path(__file__).resolve().parent / "qimen_data" / "qimen_presets.json"
        _PRESET_CACHE["presets"] = json.loads(p.read_text(encoding="utf-8"))
    return _PRESET_CACHE["presets"]


def _preset_get(path: str, default=None):
    """按 'header.xunkong_line' 点路径取字符串。"""
    cur = _presets()
    for k in path.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


# 格式说明按占位符名约定（不改 JSON）
_FORMAT_SPEC = {
    "ratio": ".1f",
    "drain_factor": ".1f",
    "remaining": ".1f",
}


def _render(template: str, **vars) -> str:
    """{{name}} → 按 FORMAT_SPEC 格式化后替换。未登记的占位符按 str() 直出。"""
    def repl(m):
        name = m.group(1)
        v = vars.get(name, "")
        spec = _FORMAT_SPEC.get(name)
        if spec and isinstance(v, (int, float)):
            return format(v, spec)
        return str(v)
    return re.sub(r"\{\{(\w+)\}\}", repl, template)


# ============================================================
# 三、奇门 CSV / 报告
# ============================================================
QIMEN_CSV_FIELDS = [
    "datetime", "day_gz", "hour_gz", "term", "term_time",
    "dun", "ju", "yuan", "xun_shou",
    "zhifu_star", "zhifu_palace", "zhishi_gate", "zhishi_palace",
    "zhishi_target", "shigan_palace", "zhifu_star_target",
    "step_star", "step_gate",
    "star_formula", "star_bubble", "gate_formula", "gate_bubble", "gods",
    "diff_count", "diffs", "anomaly_codes",
    "has_expected_diff", "has_non_expected_diff",
]


def _fmt_palace_map(m: dict) -> str:
    return ";".join(f"{p}:{m[p]}" for p in RING if p in m)


def _qimen_row(chart: dict, diffs: list) -> dict:
    i = chart["info"]
    has_expected = any(d.is_expected for d in diffs)
    has_non_expected = any(not d.is_expected for d in diffs)
    return {
        "datetime": chart["datetime"],
        "day_gz": chart["day_gz"],
        "hour_gz": chart["hour_gz"],
        "term": chart["term"],
        "term_time": chart["term_time"],
        "dun": i["dun"], "ju": i["ju"], "yuan": i["yuan"],
        "xun_shou": i["xun_shou"],
        "zhifu_star": i["zhifu_star"], "zhifu_palace": i["zhifu_palace"],
        "zhishi_gate": i["zhishi_gate"], "zhishi_palace": i["zhishi_palace"],
        "zhishi_target": i["zhishi_target"],
        "shigan_palace": i["shigan_palace"],
        "zhifu_star_target": chart["zhifu_star_target"],
        "step_star": i["step_star"], "step_gate": i["step_gate"],
        "star_formula": _fmt_palace_map(chart["star_formula"]),
        "star_bubble": _fmt_palace_map(chart["star_bubble"]),
        "gate_formula": _fmt_palace_map(chart["gate_formula"]),
        "gate_bubble": _fmt_palace_map(chart["gate_bubble"]),
        "gods": _fmt_palace_map(chart["gods"]),
        "diff_count": len(diffs),
        "diffs": ";".join(f"{d.field}:{d.diff_type.value}" for d in diffs),
        "anomaly_codes": ";".join(sorted({(d.meta or {}).get("code", "") for d in diffs} - {""})),
        "has_expected_diff": has_expected,
        "has_non_expected_diff": has_non_expected,
    }


def write_report(outdir: Path, rows: list, summary_info: dict,
                 prefix: str = "qimen", fields=None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    csv_path = outdir / f"{prefix}_diff.csv"
    sum_path = outdir / f"{prefix}_summary.txt"
    json_path = outdir / f"{prefix}_report.json"

    if rows:
        with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields or QIMEN_CSV_FIELDS)
            w.writeheader()
            w.writerows(rows)
    else:
        csv_path.write_text("", encoding="utf-8")

    with sum_path.open("w", encoding="utf-8") as f:
        f.write(f"领域: {prefix}\n" + "=" * 60 + "\n")
        for k, v in summary_info.items():
            f.write(f"{k}: {v}\n")

    with json_path.open("w", encoding="utf-8") as f:
        json.dump({"summary": summary_info, "rows": rows}, f,
                  ensure_ascii=False, indent=2, default=str)

    return {"csv": csv_path, "summary": sum_path, "json": json_path}


# ============================================================
# 四、紧凑九宫格排版
# ============================================================
GOD_ABBR = {
    "值符": "符", "螣蛇": "蛇", "太阴": "阴", "六合": "六",
    "白虎": "白", "玄武": "玄", "九地": "地", "九天": "天",
}
STAR_ABBR = {
    "天蓬": "蓬", "天任": "任", "天冲": "冲", "天辅": "辅",
    "天英": "英", "天芮": "芮", "天柱": "柱", "天心": "心",
    "天禽": "禽",
}
GONG_NAME = {1: "坎", 2: "坤", 3: "震", 4: "巽", 5: "中",
             6: "乾", 7: "兑", 8: "艮", 9: "离"}

DATA_DIR = Path(__file__).resolve().parent / "qimen_data"

CELL_WIDTH = 23
SLOT_LEFT = 13
SLOT_RIGHT = 10
MARK_WIDTH = 5

STATE_SCORE = {"旺": 4, "相": 3, "休": 2, "囚": 1, "废": 0, "死": 0}
POWER_YEAR = 1
POWER_MONTH = 2
POWER_PALACE = 3
POWER_BASE = 4
POWER_DIV = 2

KONG_FACTOR_FALSE = 0.6
KONG_FACTOR_TRUE = 0.2


def _char_w(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    ea = unicodedata.east_asian_width(ch)
    return 2 if ea in ("W", "F") else 1


def _dw_str(s: str) -> int:
    return sum(_char_w(c) for c in s)


def _safe(s: str) -> str:
    if s is None:
        return ""
    return s.replace("○", "空")


def _fit_left(s: str, width: int) -> str:
    s = _safe(s)
    w = _dw_str(s)
    if w > width:
        out, acc = [], 0
        for ch in s:
            cw = _char_w(ch)
            if acc + cw > width:
                break
            out.append(ch)
            acc += cw
        s = "".join(out)
        w = acc
    return s + " " * (width - w)


def _fit_right(s: str, width: int) -> str:
    s = _safe(s)
    w = _dw_str(s)
    if w > width:
        return _fit_left(s, width)
    return " " * (width - w) + s


def _prefix_mark(mark: str) -> str:
    if not mark:
        return " " * MARK_WIDTH
    return _fit_left(mark, MARK_WIDTH)


def _xun_kong(gz: str) -> str:
    i = _JIAZI60.index(gz)
    base = (i // 10) * 10
    return DIZHI[(base + 10) % 12] + DIZHI[(base + 11) % 12]


def _fmt_term_time(iso_str: str) -> str:
    dt = datetime.datetime.fromisoformat(iso_str)
    return f"{dt.year}-{dt.month}-{dt.day} {dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}"


def _next_term(dt: datetime.datetime, current_term: str):
    import sxtwl
    d = dt.date()
    for fwd in range(1, 40):
        cd = d + datetime.timedelta(days=fwd)
        day = sxtwl.fromSolar(cd.year, cd.month, cd.day)
        if day.hasJieQi():
            jq = day.getJieQi()
            name = TERM_NAMES[(jq + 23) % 24]
            if name != current_term:
                t = sxtwl.JD2DD(day.getJieQiJD())
                return name, datetime.datetime(
                    t.Y, t.M, t.D, int(t.h), int(t.m), int(t.s)
                )
    return None, None


def _gong_label(p: int) -> str:
    return f"{GONG_NAME.get(p, '?')}{p}宫"


def _power_states_raw(st: dict) -> int:
    y = STATE_SCORE.get(st.get("at_year", "死"), 0)
    m = STATE_SCORE.get(st.get("at_month", "死"), 0)
    g = STATE_SCORE.get(st.get("at_palace", "死"), 0)
    return (y * POWER_YEAR + m * POWER_MONTH + g * POWER_PALACE + POWER_BASE) // POWER_DIV


def _is_kong(g: int, chart: dict) -> bool:
    return g in set(chart["kong"]["gong"])


def _is_ma(g: int, chart: dict) -> bool:
    return g == chart["ma"]["gong"]


def _empty_factor(g: int, chart: dict) -> float:
    if not _is_kong(g, chart):
        return 1.0
    if _is_ma(g, chart):
        return KONG_FACTOR_FALSE

    st = chart["extended"]["strength"][g]
    has_wang = False

    for sm in st.get("stars", []):
        if any(sm.get(k) in ("旺", "相")
               for k in ("at_year", "at_month", "at_palace")):
            has_wang = True
            break

    if not has_wang and st.get("door"):
        d = st["door"]
        if any(d.get(k) in ("旺", "相")
               for k in ("at_year", "at_month", "at_palace")):
            has_wang = True

    if not has_wang:
        for stm in st.get("stems", []):
            if any(stm.get(k) in ("旺", "相")
                   for k in ("at_year", "at_month", "at_palace")):
                has_wang = True
                break

    return KONG_FACTOR_FALSE if has_wang else KONG_FACTOR_TRUE


def _adjust_power(raw: int, g: int, chart: dict) -> int:
    factor = _empty_factor(g, chart)
    if factor >= 1.0:
        return raw
    val = int(round(raw * factor))
    return max(1, val)


def _power_item(it: dict, g: int, chart: dict) -> int:
    return _adjust_power(_power_states_raw(it), g, chart)


def _center_tianqin_power(chart: dict) -> int:
    ext = chart["extended"]
    wx = STAR_WUXING["天禽"]
    st = {
        "at_year": _star_state(wx, ext["year_env"]["wuxing"]),
        "at_month": _star_state(wx, ext["month_env"]["wuxing"]),
        "at_palace": _star_state(wx, PALACE_WUXING[5]),
    }
    raw = _power_states_raw(st)
    return _adjust_power(raw, 5, chart)


def _palace_total_weight(g: int, chart: dict) -> int:
    total = 0
    st = chart["extended"]["strength"][g]
    for sm in st.get("stars", []):
        total += _power_item(sm, g, chart)
    if st.get("door"):
        total += _power_item(st["door"], g, chart)
    for stm in st.get("stems", []):
        total += _power_item(stm, g, chart)
    return max(1, total)


def _star_power_display(g: int, chart: dict) -> str:
    if g == 5:
        return f"天禽{_center_tianqin_power(chart)}"
    sms = chart["extended"]["strength"][g]["stars"]
    if not sms:
        return "　"
    by_name = {}
    hosted_qin = None
    for sm in sms:
        name = sm.get("star")
        p = _power_item(sm, g, chart)
        if sm.get("is_center_hosted") or name == "天禽":
            hosted_qin = p
        else:
            by_name[name] = p
    if hosted_qin is not None and "天芮" in by_name:
        return f"禽{hosted_qin}芮{by_name['天芮']}"
    if hosted_qin is not None:
        return f"禽{hosted_qin}"
    if by_name:
        name, p = next(iter(by_name.items()))
        return f"{name}{p}"
    return "　"


def _door_power_display(g: int, chart: dict) -> str:
    d = chart["extended"]["strength"][g].get("door")
    if not d:
        return "　"
    return f"{d['door']}{_power_item(d, g, chart)}"


def _stem_score(g: int, chart: dict, layer: str,
                hosted: bool | None = None):
    for it in chart["extended"]["strength"][g]["stems"]:
        if it.get("layer") != layer:
            continue
        if hosted is not None and bool(it.get("is_center_hosted")) != hosted:
            continue
        return _power_item(it, g, chart)
    return None


def _fmt_stem(stem: str, score) -> str:
    if not stem:
        return ""
    return f"{stem}{score}" if score is not None else stem


def _stem_display(g: int, chart: dict, kind: str) -> str:
    p = chart["palaces"][g]

    if kind == "hidden":
        hidden = chart["extended"]["hidden_stems"]["detail"][g]["stem"]
        sc = _stem_score(g, chart, "暗干")
        return _fmt_stem(hidden, sc)

    if kind == "tian":
        tian = p.get("tian") or []
        main = tian[0] if len(tian) > 0 else ""
        hosted = tian[1] if len(tian) > 1 else None
        sc_main = _stem_score(g, chart, "天盘", hosted=False)
        out = _fmt_stem(main, sc_main)
        if hosted:
            sc_h = _stem_score(g, chart, "天盘寄干", hosted=True)
            out += f"+{_fmt_stem(hosted, sc_h)}"
        return out or "　"

    if kind == "di":
        main = p.get("di_raw") or ""
        hosted = p.get("di_hosted")
        sc_main = _stem_score(g, chart, "地盘", hosted=False)
        out = _fmt_stem(main, sc_main)
        if hosted:
            sc_h = _stem_score(g, chart, "地盘寄干", hosted=True)
            out += f"+{_fmt_stem(hosted, sc_h)}"
        return out or "　"

    return ""


def _verdict_icon(v) -> str:
    if not v:
        return "平"
    s = str(v)
    if "吉" in s and "凶" in s:
        return "平"
    if "凶" in s:
        return "凶"
    if "吉" in s:
        return "吉"
    return "平"


_STAR_G = {v: k for k, v in STAR_HOME.items()}
_GATE_G = {v: k for k, v in GATE_HOME.items()}


def _patterns_by_g(chart: dict):
    by_g = {}
    special = []
    for it in chart["extended"].get("patterns", []):
        if it.get("gong") is None:
            special.append(it)
        else:
            by_g.setdefault(it["gong"], []).append(it)
    return by_g, special


def _star_mark(g: int, chart: dict) -> str:
    if g == 5:
        return ""
    p = chart["palaces"][g]
    star = p.get("star")
    if star and star in _STAR_G:
        home = _STAR_G[star]
        if home == g:
            return "星伏"
        if OPPOSITE.get(home) == g:
            return "星反"
    return ""


def _gate_mark(g: int, chart: dict) -> str:
    if g == 5:
        return ""
    by_g, _ = _patterns_by_g(chart)
    for it in by_g.get(g, []):
        if it.get("name") == "门迫":
            return "门迫"
    p = chart["palaces"][g]
    door = p.get("door")
    if door and door in _GATE_G:
        home = _GATE_G[door]
        if home == g:
            return "门伏"
        if OPPOSITE.get(home) == g:
            return "门反"
    return ""


def _palace_pattern_display(g: int, chart: dict) -> str:
    by_g, _ = _patterns_by_g(chart)
    for it in by_g.get(g, []):
        if it.get("name") == "门迫":
            continue
        icon = _verdict_icon(it.get("verdict"))
        return f"[{icon}]{it['name']}"
    return ""


def _find_stem_palace(gz: str, chart: dict) -> int:
    tg = gz[0]
    if tg == "甲":
        idx = gz_to_index(gz)
        _name, sym = get_xun_shou(idx)
        stem = sym
    else:
        stem = tg

    for g in range(1, 10):
        p = chart["palaces"][g]
        tian = p.get("tian") or []
        if stem in tian:
            return g

    for g in range(1, 10):
        p = chart["palaces"][g]
        di = p.get("di") or []
        if stem in di:
            return g

    for g in range(1, 10):
        if chart["palaces"][g].get("hidden") == stem:
            return g

    return 5


def _format_time_day_relation(chart: dict) -> str:
    g_time = _find_stem_palace(chart["hour_gz"], chart)
    g_day = _find_stem_palace(chart["day_gz"], chart)
    w_time = _palace_total_weight(g_time, chart)
    w_day = _palace_total_weight(g_day, chart)
    wx_t = PALACE_WUXING[g_time]
    wx_d = PALACE_WUXING[g_day]

    tpl = _presets()["time_day_relation"]
    d_label = _render(tpl["d_label"], d_gong=_gong_label(g_day), d_wx=wx_d)
    t_label = _render(tpl["t_label"], t_gong=_gong_label(g_time), t_wx=wx_t)

    base = dict(t_label=t_label, d_label=d_label,
                w_day=w_day, w_time=w_time,
                d_gong=_gong_label(g_day), t_gong=_gong_label(g_time),
                d_wx=wx_d, t_wx=wx_t)

    if WX_SHENG[wx_t] == wx_d:
        ratio = w_time / w_day if w_day else 0
        gain = w_time - w_day
        gain_str = f"+{gain}" if gain >= 0 else str(gain)
        return _render(tpl["time_sheng_day"],
                       **base, ratio=ratio, gain_str=gain_str, gain=gain)
    if wx_t == wx_d:
        return _render(tpl["bihe"], **base)
    if WX_KE[wx_t] == wx_d:
        return _render(tpl["time_ke_day"], **base)
    if WX_SHENG[wx_d] == wx_t:
        drain_factor = 1 + (w_time / w_day if w_day else 0)
        remaining = w_day / drain_factor if drain_factor else w_day
        return _render(tpl["day_sheng_time"], **base,
                       drain_factor=drain_factor, remaining=remaining)
    if WX_KE[wx_d] == wx_t:
        return _render(tpl["day_ke_time"], **base)
    return tpl["unknown"]


def _load_keying_json():
    f = DATA_DIR / "qimen_keying81.json"
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data.get("items", {})
    except Exception:
        return {}


def _load_keying100():
    f = DATA_DIR / "qimen_keying100.json"
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data.get("items", {})
    except Exception:
        return {}


def _format_keying(chart: dict) -> list[str]:
    ext = chart.get("extended") or {}
    original = list(ext.get("keying81", []))
    items100 = _load_keying100()
    zfy = chart["info"]["xun_shou"][2]
    zfg = chart["zhifu_star_target"]

    by_palace = {}
    for it in original:
        by_palace.setdefault(it["palace"], []).append(it)

    lines = ["", _preset_get("keying_titles.keying81_title")]
    for g in RING:
        grp = by_palace.get(g, [])
        if not grp:
            continue
        lines.append(_render(_preset_get("keying_titles.palace_prefix"), g=g))
        seen = set()
        for it in grp:
            top, bot = it["tian"], it["di"]
            e100 = items100.get(f"{top}_{bot}")
            name = (e100 or {}).get("name") or it.get("name")
            verdict = (e100 or {}).get("verdict") or it.get("verdict")
            text = (e100 or {}).get("text") or it.get("text") or ""
            sig = (top, bot, name)
            if sig in seen:
                continue
            seen.add(sig)
            line = f"{top}加{bot}：{text}"
            if g == zfg and e100:
                for ov in e100.get("overlays", []):
                    c = ov.get("when")
                    ok = (
                        (c == "tian_is_zhifu_yi" and top == zfy)
                        or (c == "di_is_zhifu_yi" and bot == zfy)
                        or (c == "tian_eq_di_eq_zhifu_yi" and top == bot == zfy)
                    )
                    if ok:
                        line += f" · {ov['label']}（{ov['verdict']}，{ov['text']}）"
            lines.append(line)
    return lines


def _format_keying_phone_ref(chart: dict) -> list[str]:
    """号码侧白话参考：仅输出命中的十干克应条目。读 qimen_phone_texts.json。"""
    f = DATA_DIR / "qimen_phone_texts.json"
    if not f.exists():
        return []
    try:
        items = json.loads(f.read_text(encoding="utf-8")).get("gan_zhu_he", {}).get("items", {})
    except Exception:
        return []
    if not items:
        return []
    lines = ["", _preset_get("keying_titles.keying_phone_ref_title")]
    hit = 0
    for it in chart.get("extended", {}).get("keying81", []):
        key = f"{it['tian']}_{it['di']}"
        e = items.get(key)
        if not e:
            continue
        hit += 1
        lines.append(f"{_render(_preset_get('keying_titles.palace_prefix'), g=it['palace'])}"
                     f" {it['tian']}加{it['di']}：{e['text']}")
    if hit == 0:
        return []
    return lines


def _format_gate_keying(chart: dict) -> list[str]:
    f = DATA_DIR / "qimen_bamen_keying.json"
    if not f.exists():
        return []
    items = json.loads(f.read_text(encoding="utf-8")).get("items", {})

    lines = ["", _preset_get("keying_titles.gate_keying_title")]
    for g in RING:
        p = chart["palaces"][g]
        door = p.get("door")
        if not door:
            continue
        lines.append(_render(_preset_get("keying_titles.palace_prefix"), g=g))
        home_door = GATE_HOME[g]
        key = f"{door}_{home_door}"
        if key in items:
            lines.append(f"{door}加{home_door}：{items[key]['text']}")
        for tm in p.get("tian_meta", []):
            key = f"{door}_{tm['stem']}"
            if key in items:
                lines.append(f"{door}加{tm['stem']}：{items[key]['text']}")
        for dm in p.get("di_meta", []):
            key = f"{door}_{dm['stem']}"
            if key in items:
                lines.append(f"{door}加{dm['stem']}：{items[key]['text']}")
    return lines


def _format_star_gate_keying(chart: dict) -> list[str]:
    f = DATA_DIR / "qimen_xingmen_keying.json"
    if not f.exists():
        return []
    items = json.loads(f.read_text(encoding="utf-8")).get("items", {})

    lines = ["", _preset_get("keying_titles.star_gate_keying_title")]
    for g in RING:
        p = chart["palaces"][g]
        star = p.get("star")
        door = p.get("door")
        if not (star and door):
            continue
        key = f"{star}_{door}"
        if key in items:
            lines.append(_render(_preset_get("keying_titles.palace_prefix"), g=g))
            verdict = items[key].get("verdict", "")
            star_s = STAR_ABBR.get(star, star)
            door_s = door[0] if door else ""
            text = items[key].get("text", "")
            lines.append(f"{star_s}加{door_s}：{text} {verdict}".rstrip())
    return lines


def _format_patterns_detail(chart: dict) -> list[str]:
    ext = chart.get("extended") or {}
    pats = ext.get("patterns") or []
    if not pats:
        return []
    lines = ["", _preset_get("keying_titles.patterns_detail_title")]
    for p in pats:
        g = p.get("gong")
        loc = (_render(_preset_get("keying_titles.palace_prefix"), g=g)
               if g else _preset_get("keying_titles.global_prefix"))
        line = f"[{loc}] {p.get('name') or ''}"
        if p.get("verdict"):
            line += f"（{p['verdict']}）"
        if p.get("quote"):
            line += f"：{p['quote']}"
        if p.get("cite"):
            line += f" ——《{p['cite']}》"
        lines.append(line)
    return lines


def _format_header(chart: dict) -> list[str]:
    dt = datetime.datetime.fromisoformat(chart["datetime"])
    i = chart["info"]
    ext = chart["extended"]

    lines = []
    lines.append(
        f"公元：{dt.year}年{dt.month}月{dt.day}日"
        f"{dt.hour}时{dt.minute}分{dt.second}秒 {i['dun']}{i['ju']}局"
    )

    try:
        ly, lm, ld, leap = lunar_table(dt.year, dt.month, dt.day)
        leap_str = "闰" if leap else ""
        lines.append(
            f"{_preset_get('header.lunar_prefix')}{ly}年{leap_str}{lm:02d}月{ld:02d}日"
            f"{dt.hour}时{dt.minute}分"
        )
    except Exception:
        lines.append(_preset_get("header.lunar_na"))

    term_name = chart["term"]
    term_time_fmt = _fmt_term_time(chart["term_time"])
    try:
        next_name, next_dt = _next_term(dt, term_name)
        next_fmt = (
            f"{next_dt.year}-{next_dt.month}-{next_dt.day} "
            f"{next_dt.hour:02d}:{next_dt.minute:02d}:{next_dt.second:02d}"
            if next_dt else "?"
        )
    except Exception:
        next_name, next_fmt = "?", "?"
    lines.append(_render(_preset_get("header.term_line"),
                         term=term_name, term_time=term_time_fmt,
                         next_term=next_name, next_time=next_fmt))

    lines.append(_render(_preset_get("header.ganzhi_line"),
                         year=ext["year_gz"], month=ext["month_gz"],
                         day=chart["day_gz"], hour=chart["hour_gz"]))

    ky = _xun_kong(ext["year_gz"])
    km = _xun_kong(ext["month_gz"])
    kd = _xun_kong(chart["day_gz"])
    kh = _xun_kong(chart["hour_gz"])
    lines.append(_render(_preset_get("header.xunkong_line"),
                         ky=ky, km=km, kd=kd, kh=kh))

    zhifu_palace = i.get("zhifu_palace")
    zhishi_palace = i.get("zhishi_palace", zhifu_palace)
    lines.append(_render(_preset_get("header.zhifu_zhishi_line"),
                         star=i["zhifu_star"],
                         zfu_palace=_gong_label(zhifu_palace),
                         gate=i["zhishi_gate"],
                         zshi_palace=_gong_label(zhishi_palace),
                         xun=i["xun_shou"]))

    ff = ext.get("fuyin_fanyin", {})
    lines.append(_render(_preset_get("header.fuyin_fanyin_line"),
                         fuyin=(_preset_get("header.fuyin_yes")
                                if ff.get("fuyin") else _preset_get("header.fuyin_no")),
                         fanyin=(_preset_get("header.fuyin_yes")
                                 if ff.get("fanyin") else _preset_get("header.fuyin_no"))))

    _, special = _patterns_by_g(chart)
    if special:
        sp = [f"{it['name']}[{_verdict_icon(it.get('verdict'))}]"
              for it in special]
        lines.append(_preset_get("header.special_prefix")
                     + _preset_get("header.special_sep").join(sp))

    return lines


def _mark_line() -> str:
    return _preset_get("palaces_mark.mark_line")


def _cell_lines(g: int, chart: dict, kong_set: set, ma_gong: int) -> list[str]:
    markers = ""
    if g in kong_set:
        markers += "空"
    if g == ma_gong:
        markers += "马"

    if g == 5:
        hidden_disp = _stem_display(5, chart, "hidden")
        star_disp = _star_power_display(5, chart)

        r1 = (_prefix_mark("")
              + _fit_left("中", SLOT_LEFT - MARK_WIDTH)
              + _fit_right(markers, SLOT_RIGHT))

        r2 = (_prefix_mark("")
              + _fit_left(star_disp, SLOT_LEFT - MARK_WIDTH)
              + _fit_right("", SLOT_RIGHT))

        r3 = (_prefix_mark("")
              + _fit_left("　", SLOT_LEFT - MARK_WIDTH)
              + _fit_right("", SLOT_RIGHT))

        left4 = _fit_left(f"{hidden_disp}中", SLOT_LEFT)
        r4 = left4 + _fit_right("", SLOT_RIGHT)

        return [r1, r2, r3, r4]

    p = chart["palaces"][g]

    hidden_disp = _stem_display(g, chart, "hidden")
    shen_full = p.get("shen") or ""
    shen_abbr = GOD_ABBR.get(shen_full, "")

    r1 = (_prefix_mark("")
          + _fit_left(shen_full, SLOT_LEFT - MARK_WIDTH)
          + _fit_right(markers, SLOT_RIGHT))

    star_mark = _star_mark(g, chart)
    star_disp = _star_power_display(g, chart)
    tian_disp = _stem_display(g, chart, "tian")
    r2 = (_prefix_mark(star_mark)
          + _fit_left(star_disp, SLOT_LEFT - MARK_WIDTH)
          + _fit_right(tian_disp, SLOT_RIGHT))

    gate_mark = _gate_mark(g, chart)
    door_disp = _door_power_display(g, chart)
    di_disp = _stem_display(g, chart, "di")
    r3 = (_prefix_mark(gate_mark)
          + _fit_left(door_disp, SLOT_LEFT - MARK_WIDTH)
          + _fit_right(di_disp, SLOT_RIGHT))

    pattern_name = _palace_pattern_display(g, chart)
    left4 = _fit_left(f"{hidden_disp}{shen_abbr}", SLOT_LEFT)
    r4 = left4 + _fit_right(pattern_name, SLOT_RIGHT)

    return [r1, r2, r3, r4]


def _format_palaces_text(chart: dict) -> list[str]:
    kong_set = set(chart["kong"]["gong"])
    ma_gong = chart["ma"]["gong"]
    layout = [[4, 9, 2], [3, 5, 7], [8, 1, 6]]
    border = "+" + "+".join(["-" * CELL_WIDTH] * 3) + "+"

    lines = [border]
    for row in layout:
        cells = [_cell_lines(g, chart, kong_set, ma_gong) for g in row]
        for s in range(4):
            lines.append("|" + "|".join(cells[c][s] for c in range(3)) + "|")
        lines.append(border)
    return lines


def format_qimen_chart(chart: dict, phone_ref: bool = False) -> str:
    lines = []
    lines.extend(_format_header(chart))
    lines.extend(_format_palaces_text(chart))
    lines.append("")
    lines.append(_mark_line())
    lines.append(_format_time_day_relation(chart))
    lines.extend(_format_keying(chart))
    if phone_ref:
        lines.extend(_format_keying_phone_ref(chart))
    lines.extend(_format_gate_keying(chart))
    lines.extend(_format_star_gate_keying(chart))
    lines.extend(_format_patterns_detail(chart))
    return "\n".join(lines)


def format_qimen_html(chart: dict, standalone: bool = True, phone_ref: bool = False) -> str:
    kong_set = set(chart["kong"]["gong"])
    ma_gong = chart["ma"]["gong"]
    layout = [[4, 9, 2], [3, 5, 7], [8, 1, 6]]

    header_html = "<br>\n".join(html.escape(x) for x in _format_header(chart))

    rows_html = []
    for row in layout:
        tds = []
        for g in row:
            cell_lines = _cell_lines(g, chart, kong_set, ma_gong)
            cell_html = "<br>".join(html.escape(x) for x in cell_lines)
            tds.append(f'<td><div class="cell">{cell_html}</div></td>')
        rows_html.append("<tr>" + "".join(tds) + "</tr>")

    section_lines = [
        _mark_line(),
        _format_time_day_relation(chart),
    ]
    section_lines.extend(_format_keying(chart))
    if phone_ref:
        section_lines.extend(_format_keying_phone_ref(chart))
    section_lines.extend(_format_gate_keying(chart))
    section_lines.extend(_format_star_gate_keying(chart))
    section_lines.extend(_format_patterns_detail(chart))
    section_html = html.escape("\n".join(section_lines))

    body = f"""
<div class="header">{header_html}</div>

<table class="qimen-grid">
  <colgroup>
    <col style="width:33.333%"><col style="width:33.333%"><col style="width:33.333%">
  </colgroup>
  {''.join(rows_html)}
</table>

<pre class="plain">{section_html}</pre>
"""

    if not standalone:
        return body

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>奇门排盘</title>
<style>
  body {{
    margin: 24px;
    background: #fff;
    color: #111;
    font-family: "Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", sans-serif;
  }}
  .header {{
    white-space: pre-wrap;
    line-height: 1.6;
    margin-bottom: 12px;
    font-size: 15px;
  }}
  .qimen-grid {{
    table-layout: fixed;
    width: 960px;
    max-width: 100%;
    border-collapse: collapse;
    font-family: "Noto Sans Mono CJK SC", "Sarasa Mono SC",
                 "WenQuanYi Zen Hei Mono", "SimSun", monospace;
    font-size: 15px;
  }}
  .qimen-grid td {{
    border: 1px solid #222;
    padding: 6px 8px;
    vertical-align: top;
    height: 6.5em;
    overflow: hidden;
  }}
  .cell {{
    white-space: pre;
    line-height: 1.55;
  }}
  .plain {{
    margin-top: 16px;
    white-space: pre-wrap;
    font-family: "Noto Sans Mono CJK SC", "Sarasa Mono SC",
                 "WenQuanYi Zen Hei Mono", "SimSun", monospace;
    line-height: 1.55;
    font-size: 14px;
  }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


# ============================================================
# 五、Q2 完整九宫编码（完全取代 Q1）
# ============================================================
_Q2_SHEN = ["无", "值符", "螣蛇", "太阴", "六合", "白虎", "玄武", "九地", "九天"]
_Q2_XING = ["无", "天蓬", "天芮", "天冲", "天辅", "天禽", "天心", "天柱", "天任", "天英"]
_Q2_MEN  = ["无", "开门", "休门", "生门", "伤门", "杜门", "景门", "死门", "惊门"]
_Q2_GAN  = ["无", "甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]

_Q2_SHEN_IDX = {v: i for i, v in enumerate(_Q2_SHEN)}
_Q2_XING_IDX = {v: i for i, v in enumerate(_Q2_XING)}
_Q2_MEN_IDX  = {v: i for i, v in enumerate(_Q2_MEN)}
_Q2_GAN_IDX  = {v: i for i, v in enumerate(_Q2_GAN)}

_Q2_PALACE_ORDER = (1, 2, 3, 4, 5, 6, 7, 8, 9)
_Q2_TOTAL_BYTES = 57


def _q2_pack_global(chart: dict) -> int:
    """全局字段编码（24 bit = 3 字节）。"""
    i = chart["info"]
    yang = 1 if chart["yang"] else 0
    ju = i["ju"] & 0xF
    zf_g = chart["zhifu_star_target"] & 0xF
    zs_g = i["zhishi_target"] & 0xF
    xun_sym = i["xun_shou"][2] if len(i["xun_shou"]) > 2 else ""
    xun_idx = _Q2_GAN_IDX.get(xun_sym, 0) & 0xF

    ff = chart["extended"].get("fuyin_fanyin", {})
    fuyin = 1 if ff.get("fuyin") else 0
    fanyin = 1 if ff.get("fanyin") else 0

    val = 1
    val = (val << 1) | yang
    val = (val << 4) | ju
    val = (val << 4) | zf_g
    val = (val << 4) | zs_g
    val = (val << 4) | xun_idx
    val = (val << 1) | fuyin
    val = (val << 1) | fanyin
    val = (val << 1) | 0
    return val


def _q2_pack_palace(chart: dict, g: int) -> int:
    """每宫字段编码（48 bit = 6 字节）。"""
    if g == 5:
        shen_idx = 0
        xing1_idx = _Q2_XING_IDX.get("天禽", 0)
        xing2_idx = 0
        men_idx = 0
        tian1_idx = 0
        tian2_idx = 0
        di_list = chart["palaces"][5].get("di") or []
        di1 = di_list[0] if len(di_list) >= 1 else "无"
        di1_idx = _Q2_GAN_IDX.get(di1, 0)
        di2_idx = 0
        hidden = chart["extended"]["hidden_stems"]["detail"][5]["stem"]
        hidden_idx = _Q2_GAN_IDX.get(hidden, 0)
        yin_shen_idx = 0
        kong = 1 if 5 in set(chart["kong"]["gong"]) else 0
        ma = 1 if 5 == chart["ma"]["gong"] else 0
        xing_fu = 0
        xing_fan = 0
        men_po = 0
        men_fu = 0
        men_fan = 0
    else:
        p = chart["palaces"][g]

        shen = p.get("shen") or "无"
        shen_idx = _Q2_SHEN_IDX.get(shen, 0)

        stars = p.get("stars") or []
        xing1 = stars[0] if len(stars) >= 1 else "无"
        xing2 = stars[1] if len(stars) >= 2 else "无"
        xing1_idx = _Q2_XING_IDX.get(xing1, 0)
        xing2_idx = _Q2_XING_IDX.get(xing2, 0)

        door = p.get("door") or "无"
        men_idx = _Q2_MEN_IDX.get(door, 0)

        tian = p.get("tian") or []
        tian1 = tian[0] if len(tian) >= 1 else "无"
        tian2 = tian[1] if len(tian) >= 2 else "无"
        tian1_idx = _Q2_GAN_IDX.get(tian1, 0)
        tian2_idx = _Q2_GAN_IDX.get(tian2, 0)

        di = p.get("di") or []
        di1 = di[0] if len(di) >= 1 else "无"
        di2 = di[1] if len(di) >= 2 else "无"
        di1_idx = _Q2_GAN_IDX.get(di1, 0)
        di2_idx = _Q2_GAN_IDX.get(di2, 0)

        hidden = p.get("hidden") or "无"
        hidden_idx = _Q2_GAN_IDX.get(hidden, 0)

        yin_shen_idx = shen_idx

        kong_set = set(chart["kong"]["gong"])
        kong = 1 if g in kong_set else 0
        ma = 1 if g == chart["ma"]["gong"] else 0

        star_mark = _star_mark(g, chart)
        xing_fu = 1 if star_mark == "星伏" else 0
        xing_fan = 1 if star_mark == "星反" else 0

        gate_mark = _gate_mark(g, chart)
        men_po = 1 if gate_mark == "门迫" else 0
        men_fu = 1 if gate_mark == "门伏" else 0
        men_fan = 1 if gate_mark == "门反" else 0

    val = shen_idx
    val = (val << 4) | xing1_idx
    val = (val << 4) | xing2_idx
    val = (val << 4) | men_idx
    val = (val << 4) | tian1_idx
    val = (val << 4) | tian2_idx
    val = (val << 4) | di1_idx
    val = (val << 4) | di2_idx
    val = (val << 4) | hidden_idx
    val = (val << 4) | yin_shen_idx
    val = (val << 1) | kong
    val = (val << 1) | ma
    val = (val << 1) | xing_fu
    val = (val << 1) | xing_fan
    val = (val << 1) | men_po
    val = (val << 1) | men_fu
    val = (val << 1) | men_fan
    val = (val << 1) | 0
    return val


def _bl_encode_q2(chart: dict) -> bytes:
    """生成 Q2 完整九宫编码（57 字节）。"""
    buf = bytearray()
    gval = _q2_pack_global(chart)
    buf.extend(gval.to_bytes(3, "big"))
    for g in _Q2_PALACE_ORDER:
        pval = _q2_pack_palace(chart, g)
        buf.extend(pval.to_bytes(6, "big"))
    return bytes(buf)


def _bl_q2_line(chart: dict) -> str:
    dt = chart["datetime"].replace("T", " ")[:16]
    data = _bl_encode_q2(chart)
    return f"Q2|{dt}|{chart['day_gz']}|{chart['hour_gz']}|{chart['term']}|0x{data.hex().upper()}"


def _q2_decode_global(val: int) -> dict:
    ver = (val >> 20) & 0xF
    yang = (val >> 19) & 1
    ju = (val >> 15) & 0xF
    zf_g = (val >> 11) & 0xF
    zs_g = (val >> 7) & 0xF
    xun_idx = (val >> 3) & 0xF
    fuyin = (val >> 2) & 1
    fanyin = (val >> 1) & 1
    return {
        "ver": ver,
        "yang": yang == 1,
        "ju": ju,
        "zhifu_star_target": zf_g,
        "zhishi_target": zs_g,
        "xun_idx": xun_idx,
        "xun_sym": _Q2_GAN[xun_idx] if xun_idx < len(_Q2_GAN) else "",
        "fuyin": bool(fuyin),
        "fanyin": bool(fanyin),
    }


def _q2_decode_palace(val: int) -> dict:
    return {
        "shen": _Q2_SHEN[(val >> 44) & 0xF],
        "xing1": _Q2_XING[(val >> 40) & 0xF],
        "xing2": _Q2_XING[(val >> 36) & 0xF],
        "men": _Q2_MEN[(val >> 32) & 0xF],
        "tian1": _Q2_GAN[(val >> 28) & 0xF],
        "tian2": _Q2_GAN[(val >> 24) & 0xF],
        "di1": _Q2_GAN[(val >> 20) & 0xF],
        "di2": _Q2_GAN[(val >> 16) & 0xF],
        "hidden": _Q2_GAN[(val >> 12) & 0xF],
        "yin_shen": _Q2_SHEN[(val >> 8) & 0xF],
        "kong": (val >> 7) & 1,
        "ma": (val >> 6) & 1,
        "xing_fu": (val >> 5) & 1,
        "xing_fan": (val >> 4) & 1,
        "men_po": (val >> 3) & 1,
        "men_fu": (val >> 2) & 1,
        "men_fan": (val >> 1) & 1,
    }
