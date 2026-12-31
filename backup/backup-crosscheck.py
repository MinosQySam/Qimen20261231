#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
crosscheck.py —— 多领域交叉验证统一框架

领域:
  qimen   —— 奇门遁甲（拆补法；转宫层 + 真实 step 推导）
  lunar   —— 农历六方法交叉验证（lunar_astro / lunar_table / taiwan_lunar_cal
             / sxtwl / lunarcal / cnlunar），实现复用 lunar_ref.py
  pillars —— 四柱干支四方交叉验证（lunar-lite / cnlunar / 自实现 / sxtwl），
             实现复用 pillars_ref.py
  jieqi   —— 节气（sxtwl 后端）

口径约定:
  - 奇门定局只使用拆补法（交节即换节气、符头定元、永不置闰）。
    旁证 tianzhi_core 固定传 method="chaibu"；超神/接气/置闰已取消。
  - 四柱年柱按农历正月初一，月柱按农历月（闰月十六起归下月），
    日柱 00:00 分界，时柱五鼠遁、早晚子时均用当日日干。

用法:
  python3 crosscheck.py qimen --self-test
  python3 crosscheck.py qimen 2026-12-26T14:30
  python3 crosscheck.py qimen scan 2024-01-01 2024-12-31 --include-ok
  python3 crosscheck.py lunar --self-test
  python3 crosscheck.py lunar scan 2024-01-01 2024-12-31
  python3 crosscheck.py lunar --mode full --include-ok
  python3 crosscheck.py pillars --self-test
  python3 crosscheck.py pillars 2024-02-10T23:30
  python3 crosscheck.py pillars scan 1949-01-01 2036-12-31 --hour 23
  python3 crosscheck.py jieqi --self-test
  python3 crosscheck.py --list-backends
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import sys
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

# ============================================================
# 常量
# ============================================================
TIANGAN = "甲乙丙丁戊己庚辛壬癸"
DIZHI = "子丑寅卯辰巳午未申酉戌亥"

RING = (1, 8, 3, 4, 9, 2, 7, 6)
RING_INDEX = {p: i for i, p in enumerate(RING)}

STAR_HOME = {1: "天蓬", 8: "天任", 3: "天冲", 4: "天辅",
             9: "天英", 2: "天芮", 7: "天柱", 6: "天心"}
GATE_HOME = {1: "休门", 8: "生门", 3: "伤门", 4: "杜门",
             9: "景门", 2: "死门", 7: "惊门", 6: "开门"}
GOD_ORDER = ("值符", "螣蛇", "太阴", "六合", "白虎", "玄武", "九地", "九天")

DEFAULT_DAY_OFFSET = 49

TERM_NAMES = ["小寒", "大寒", "立春", "雨水", "惊蛰", "春分",
              "清明", "谷雨", "立夏", "小满", "芒种", "夏至",
              "小暑", "大暑", "立秋", "处暑", "白露", "秋分",
              "寒露", "霜降", "立冬", "小雪", "大雪", "冬至"]

YANG_JU = {
    "冬至": (1, 7, 4), "惊蛰": (1, 7, 4),
    "小寒": (2, 8, 5),
    "大寒": (3, 9, 6), "春分": (3, 9, 6),
    "雨水": (9, 6, 3),
    "清明": (4, 1, 7), "立夏": (4, 1, 7),
    "立春": (8, 5, 2),
    "谷雨": (5, 2, 8), "小满": (5, 2, 8),
    "芒种": (6, 3, 9),
}
YIN_JU = {
    "夏至": (9, 3, 6), "白露": (9, 3, 6),
    "小暑": (8, 2, 5),
    "大暑": (7, 1, 4), "秋分": (7, 1, 4),
    "立秋": (2, 5, 8),
    "处暑": (1, 4, 7),
    "寒露": (6, 9, 3), "立冬": (6, 9, 3),
    "霜降": (5, 8, 2), "小雪": (5, 8, 2),
    "大雪": (4, 7, 1),
}

XUN_SHOU = ((0, "甲子", "戊"), (10, "甲戌", "己"), (20, "甲申", "庚"),
            (30, "甲午", "辛"), (40, "甲辰", "壬"), (50, "甲寅", "癸"))

DI_PAN_SYMBOLS = "戊己庚辛壬癸丁丙乙"

# 五行 / 九宫 / 星门基础表（与 tianzhi_core.data.qimen_jiugong 一致）
GAN_WUXING = {"甲": "木", "乙": "木", "丙": "火", "丁": "火",
              "戊": "土", "己": "土", "庚": "金", "辛": "金",
              "壬": "水", "癸": "水"}
ZHI_WUXING = {"子": "水", "丑": "土", "寅": "木", "卯": "木",
              "辰": "土", "巳": "火", "午": "火", "未": "土",
              "申": "金", "酉": "金", "戌": "土", "亥": "水"}
WX_SHENG = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
WX_KE = {"木": "土", "土": "水", "水": "火", "火": "金", "金": "木"}
STAR_WUXING = {"天蓬": "水", "天任": "土", "天冲": "木", "天辅": "木",
               "天英": "火", "天芮": "土", "天禽": "土", "天柱": "金",
               "天心": "金"}
DOOR_WUXING = {"休门": "水", "生门": "土", "伤门": "木", "杜门": "木",
               "景门": "火", "死门": "土", "惊门": "金", "开门": "金"}
PALACE_WUXING = {1: "水", 2: "土", 3: "木", 4: "木", 5: "土",
                 6: "金", 7: "金", 8: "土", 9: "火"}
ZHI_GONG = {"子": 1, "丑": 8, "寅": 8, "卯": 3, "辰": 4, "巳": 4,
            "午": 9, "未": 2, "申": 2, "酉": 7, "戌": 6, "亥": 6}
OPPOSITE = {1: 9, 9: 1, 2: 8, 8: 2, 3: 7, 7: 3, 4: 6, 6: 4}
# 六仪击刑：戊卯(3)、己未(2)、庚寅(8)、辛午(9)、壬辰(4)、癸巳(4)
JIXING = {"戊": 3, "己": 2, "庚": 8, "辛": 9, "壬": 4, "癸": 4}
RUMU_HOUR = {"丙戌", "壬辰", "丁丑", "癸未", "戊戌", "己丑"}
# 节气 -> 月支（月柱以“节”为界，中气不换月）
MONTH_BRANCH_BY_TERM = {
    "立春": "寅", "雨水": "寅", "惊蛰": "卯", "春分": "卯",
    "清明": "辰", "谷雨": "辰", "立夏": "巳", "小满": "巳",
    "芒种": "午", "夏至": "午", "小暑": "未", "大暑": "未",
    "立秋": "申", "处暑": "申", "白露": "酉", "秋分": "酉",
    "寒露": "戌", "霜降": "戌", "立冬": "亥", "小雪": "亥",
    "大雪": "子", "冬至": "子", "小寒": "丑", "大寒": "丑",
}

# ============================================================
# 差异类型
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
    # 四柱
    WAN_ZI_SHI = "晚子时换日口径分歧（预期）"
    CNLUNAR_SOLAR_TERM = "cnlunar节气月柱口径分歧（预期）"
    LEAP_CHECKPOINT = "闰月口径分歧（检查点）"
    YEAR_BOUNDARY = "年柱分界口径分歧"
    # 农历
    LUNAR_DISPUTE = "农历日期分歧"
    LUNAR_RANGE = "农历方法超范围/异常"

    @property
    def is_expected(self) -> bool:
        return self in (DiffType.QIMEN_PEER, DiffType.QIMEN_CENTER,
                        DiffType.WAN_ZI_SHI, DiffType.CNLUNAR_SOLAR_TERM)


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
# 干支工具
# ============================================================
def gz_from_index(idx: int) -> str:
    idx %= 60
    return TIANGAN[idx % 10] + DIZHI[idx % 12]


def day_gz_index(dt: datetime.datetime, offset: int = DEFAULT_DAY_OFFSET) -> int:
    d = dt.date()
    a = (14 - d.month) // 12
    y = d.year + 4800 - a
    m = d.month + 12 * a - 3
    jdn = (d.day + (153 * m + 2) // 5 + 365 * y + y // 4
           - y // 100 + y // 400 - 32045)
    return (jdn + offset) % 60


def hour_gz_index(dt: datetime.datetime, day_idx: int) -> int:
    day_gan = day_idx % 10
    zhi = ((dt.hour + 1) // 2) % 12
    zi_gan = (day_gan % 5) * 2
    gan = (zi_gan + zhi) % 10
    for idx in range(60):
        if idx % 10 == gan and idx % 12 == zhi:
            return idx
    raise ValueError("无法计算时柱")


# ============================================================
# 节气查询（sxtwl）
# ============================================================
def _term_from_sxtwl(jq: int) -> str:
    return TERM_NAMES[(jq + 23) % 24]


def find_prev_term(dt: datetime.datetime):
    import sxtwl
    d = dt.date()
    for back in range(0, 45):
        cur = d - datetime.timedelta(days=back)
        day = sxtwl.fromSolar(cur.year, cur.month, cur.day)
        if day.hasJieQi():
            jq = day.getJieQi()
            jd = day.getJieQiJD()
            t = sxtwl.JD2DD(jd)
            term_dt = datetime.datetime(t.Y, t.M, t.D,
                                        int(t.h), int(t.m), int(t.s))
            if term_dt <= dt:
                name = _term_from_sxtwl(jq)
                yang = name in YANG_JU
                return name, term_dt, yang
    raise RuntimeError(f"找不到 {dt} 之前最近的节气")


# ============================================================
# 奇门排盘
# ============================================================
def outer(p: int) -> int:
    return 2 if p == 5 else p


def yuan_from_day(day_idx: int) -> str:
    offset = day_idx % 5
    futou_idx = (day_idx - offset) % 60
    futou_zhi = futou_idx % 12
    if futou_zhi in (0, 6, 3, 9):
        return "上元"
    if futou_zhi in (2, 8, 5, 11):
        return "中元"
    return "下元"


def ding_ju(term_name: str, yang: bool, day_idx: int):
    yuan = yuan_from_day(day_idx)
    table = YANG_JU if yang else YIN_JU
    if term_name not in table:
        raise ValueError(f"节气 {term_name} 不在 {'阳' if yang else '阴'}遁表中")
    up, mid, low = table[term_name]
    ju = {"上元": up, "中元": mid, "下元": low}[yuan]
    return ju, yuan


def place_dipan(ju: int, yang: bool) -> dict:
    result = {}
    for i, sym in enumerate(DI_PAN_SYMBOLS):
        if yang:
            p = ((ju - 1 + i) % 9) + 1
        else:
            p = ((ju - 1 - i) % 9) + 1
        result[sym] = p
    return result


def get_xun_shou(hour_idx: int):
    base = (hour_idx // 10) * 10
    for idx, name, sym in XUN_SHOU:
        if idx == base:
            return name, sym
    raise ValueError("找不到旬首")


def tiangan_to_symbol(tg: str, xun_shou_sym: str) -> str:
    return xun_shou_sym if tg == "甲" else tg


def _ring_step(from_p: int, to_p: int, yang: bool) -> int:
    delta = (RING_INDEX[outer(to_p)] - RING_INDEX[outer(from_p)]) % 8
    if not yang:
        delta = (-delta) % 8
    return delta


def derive_steps(dt: datetime.datetime, term_name: str, yang: bool,
                 day_idx: int, hour_idx: int):
    ju, yuan = ding_ju(term_name, yang, day_idx)
    dipan = place_dipan(ju, yang)

    xun_name, xun_sym = get_xun_shou(hour_idx)
    zhifu_palace_raw = dipan[xun_sym]
    zhifu_palace = outer(zhifu_palace_raw)
    zhifu_star = STAR_HOME[zhifu_palace]
    zhishi_gate = GATE_HOME[zhifu_palace]

    hour_gz = gz_from_index(hour_idx)
    hour_tg = hour_gz[0]
    hour_sym = tiangan_to_symbol(hour_tg, xun_sym)
    shigan_palace = outer(dipan[hour_sym])
    step_star = _ring_step(zhifu_palace, shigan_palace, yang)
    # 九星刚体转盘位移（不分阴阳，值符星直落时干地盘宫）；
    # step_star 是带阴阳翻转的旧口径，仅供 rotate_by_formula/bubble 对照。
    star_shift = (RING_INDEX[shigan_palace] - RING_INDEX[zhifu_palace]) % 8

    xun_zhi = ((hour_idx // 10) * 10) % 12
    cur_zhi = hour_idx % 12
    zhi_diff = (cur_zhi - xun_zhi) % 12
    if yang:
        target_idx = (zhifu_palace_raw - 1 + zhi_diff) % 9 + 1
    else:
        target_idx = (zhifu_palace_raw - 1 - zhi_diff) % 9 + 1
    zhishi_target = outer(target_idx)
    step_gate = _ring_step(zhifu_palace, zhishi_target, yang)

    return {
        "dun": "阳遁" if yang else "阴遁",
        "ju": ju,
        "yuan": yuan,
        "xun_shou": f"{xun_name}{xun_sym}",
        # 值符落中五（旬首仪在中宫）：原宫 raw=5，显示/寄宫=坤2；
        # 此变量与“值符是否为天禽”一并留作后续宫星五行关系使用。
        "zhifu_raw_palace": zhifu_palace_raw,
        "zhifu_is_tianqin": zhifu_palace_raw == 5,
        "zhifu_star": zhifu_star,
        "zhifu_palace": zhifu_palace,
        "zhishi_gate": zhishi_gate,
        "zhishi_palace": zhifu_palace,
        "zhishi_target": zhishi_target,
        "step_star": step_star,
        "star_shift": star_shift,
        "step_gate": step_gate,
        "shigan_palace": shigan_palace,
        "dipan": dipan,
    }


def rotate_by_formula(home: dict, step: int, yang: bool) -> dict:
    out = {}
    for p in RING:
        idx = RING_INDEX[p]
        delta = step if yang else -step
        new_p = RING[(idx + delta) % 8]
        out[new_p] = home[p]
    return out


def _bubble_rotate(ring: tuple, step: int) -> tuple:
    arr = list(ring)
    n = len(arr)
    for _ in range(step % n):
        for i in range(n - 1):
            arr[i], arr[i + 1] = arr[i + 1], arr[i]
    return tuple(arr)


def rotate_by_bubble(home: dict, step: int, yang: bool) -> dict:
    eff = step if yang else (len(RING) - step % len(RING))
    rotated = _bubble_rotate(RING, eff)
    out = {}
    for i, p in enumerate(RING):
        out[rotated[i]] = home[p]
    return out


def place_gods(zhifu_star_palace: int, yang: bool) -> dict:
    out = {}
    idx0 = RING_INDEX[outer(zhifu_star_palace)]
    for i, god in enumerate(GOD_ORDER):
        if yang:
            p = RING[(idx0 + i) % 8]
        else:
            p = RING[(idx0 - i) % 8]
        out[p] = god
    return out


_JIAZI60 = tuple(gz_from_index(i) for i in range(60))
_MA_BY_HOUR_ZHI = {"申": "寅", "子": "寅", "辰": "寅", "寅": "申", "午": "申",
                   "戌": "申", "巳": "亥", "酉": "亥", "丑": "亥", "亥": "巳",
                   "卯": "巳", "未": "巳"}


def _xun_kong_and_horse(xun_gz: str, hour_gz: str):
    """旬空二支及所落宫、时支驿马及落宫。

    旁证口径（tianzhi_core/qimen/qiju.py）：
      - 空亡按“时柱旬空”，空支落宫取后天八卦宫（午→离9等）；
      - 驿马按“时支”三合局之冲（申子辰马在寅……），不用日支。
    """
    i = _JIAZI60.index(xun_gz)
    start = i % 12
    kong_zhi = DIZHI[(start + 10) % 12] + DIZHI[(start + 11) % 12]
    ma_zhi = _MA_BY_HOUR_ZHI[hour_gz[1]]
    return (
        {"zhi": kong_zhi, "gong": sorted({ZHI_GONG[z] for z in kong_zhi})},
        {"zhi": ma_zhi, "gong": ZHI_GONG[ma_zhi]},
    )


def qimen_chart(dt: datetime.datetime, day_offset: int = DEFAULT_DAY_OFFSET):
    day_idx = day_gz_index(dt, day_offset)
    hour_idx = hour_gz_index(dt, day_idx)
    term_name, term_dt, yang = find_prev_term(dt)
    info = derive_steps(dt, term_name, yang, day_idx, hour_idx)

    zhifu_star_target = RING[(RING_INDEX[info["zhifu_palace"]] + (
        info["step_star"] if yang else -info["step_star"])) % 8]

    f_star = rotate_by_formula(STAR_HOME, info["step_star"], yang)
    b_star = rotate_by_bubble(STAR_HOME, info["step_star"], yang)
    f_gate = rotate_by_formula(GATE_HOME, info["step_gate"], yang)
    b_gate = rotate_by_bubble(GATE_HOME, info["step_gate"], yang)
    gods = place_gods(zhifu_star_target, yang)

    palaces = _build_plates(info, yang, f_star, f_gate, gods)
    kong, ma = _xun_kong_and_horse(info["xun_shou"][:2], gz_from_index(hour_idx))

    chart = {
        "datetime": dt.isoformat(timespec="minutes"),
        "day_gz": gz_from_index(day_idx),
        "hour_gz": gz_from_index(hour_idx),
        "term": term_name,
        "term_time": term_dt.isoformat(timespec="seconds"),
        "yang": yang,
        "day_idx": day_idx,
        "hour_idx": hour_idx,
        "info": info,
        "zhifu_star_target": zhifu_star_target,
        "star_formula": f_star,
        "star_bubble": b_star,
        "gate_formula": f_gate,
        "gate_bubble": b_gate,
        "gods": gods,
        "palaces": palaces,
        "kong": kong,
        "ma": ma,
        # 值符为天禽（旬首仪落中五）时显式留痕；info 内另有 raw 宫位
        "zhifu_is_tianqin": info.get("zhifu_is_tianqin", False),
        "zhifu_raw_palace": info.get("zhifu_raw_palace"),
    }
    chart["extended"] = _qimen_extended(chart)
    return chart


# ------------------------------------------------------------
# 扩展层：暗干 / 旺相 / 刑墓 / 十干克应 / 格局
# ------------------------------------------------------------
def _hidden_stems(chart: dict) -> dict:
    """暗干（值使起时干法，qimen-rs `duty_door_hour_stem_with_center_fallback`）。

    口径来源：qimen-rs docs/extensions.md〈暗干〉及
    crates/qimen-core/src/extensions/placement.rs。与“门下藏干”流派不同，
    不静默混用；中五暗干不复制到坤二。
    """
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
    """九星烟波法：同=相，星生境=旺，境生星=废，星克境=休，否则=囚。"""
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
    """八门、天干一般五行法：同=旺，境生=相，我生=休，我克=囚，否则=死。"""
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
    """target 对 me 的五行关系（十神口径，与 tianzhi_core.core.wuxing 一致）。"""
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
    """年、月柱（节气口径：年以立春、月以节令精确交节时刻换月）。

    与天干地支旁证 build_chart 一致：2024-02-04 16:27 立春前仍为癸卯/乙丑。
    优先 lunar_python 精确交节；无该库时退回 sxtwl（按日换算节，边界时辰可能偏一天）。
    """
    try:
        from lunar_python import Solar
        l = Solar.fromYmdHms(dt.year, dt.month, dt.day, dt.hour, dt.minute, 0).getLunar()
        return l.getYearInGanZhiExact(), l.getMonthInGanZhiExact()
    except ImportError:
        import sxtwl
        d = sxtwl.fromSolar(dt.year, dt.month, dt.day)
        yg, mg = d.getYearGZ(), d.getMonthGZ()
        return (TIANGAN[yg.tg] + DIZHI[yg.dz], TIANGAN[mg.tg] + DIZHI[mg.dz])


def _xun_yi_of_gz(gz: str) -> str:
    """某干支所在旬所遁之六仪（甲不见于盘时以它代甲）。"""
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
    "宮": "宫", "陰": "阴",
})


def _t2s(s: Optional[str]) -> Optional[str]:
    return s.translate(_T2S_NAME) if isinstance(s, str) else s


def _door_key(d: Optional[str]) -> Optional[str]:
    """门名归一：繁转简、去“门”后缀，供与旁证/格局表比较。"""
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
    """天盘干(客/上)对地盘干(下)的五行关系描述，仅作基础说明。"""
    if top_wx == bottom_wx:
        return "比和", f"天盘干{top_wx}与地盘干{bottom_wx}比和（同五行）"
    if WX_SHENG[top_wx] == bottom_wx:
        return "生", f"天盘干{top_wx}生地盘干{bottom_wx}"
    if WX_KE[top_wx] == bottom_wx:
        return "克", f"天盘干{top_wx}克地盘干{bottom_wx}"
    if WX_SHENG[bottom_wx] == top_wx:
        return "被生", f"地盘干{bottom_wx}生天盘干{top_wx}"
    return "被克", f"地盘干{bottom_wx}克天盘干{top_wx}"


def _qimen_patterns(chart: dict, year_gz: str, month_gz: str) -> list:
    """奇门吉凶诸格（《遁甲演義》卷二），口径与旁证 tianzhi_core/qimen/geju.py 一致。

    规则表见 qimen_data/qimen_geju.json；cond 为 modeled（如何读原文的建模），
    不等同原书论述。返回 [{name, name_source, verdict, gong, cite, quote}]，
    gong=None 为整盘之格。
    """
    data = _qimen_data("qimen_geju.json")
    items = data["items"]
    special = {it["name"]: it for it in data["special"]}
    i = chart["info"]
    hour_gz, day_gz = chart["hour_gz"], chart["day_gz"]
    env = {
        "xun": i["xun_shou"][2],
        "hour": _xun_yi_of_gz(hour_gz) if hour_gz[0] == "甲" else hour_gz[0],
        "day": _xun_yi_of_gz(day_gz) if day_gz[0] == "甲" else day_gz[0],
        "month": _xun_yi_of_gz(month_gz) if month_gz[0] == "甲" else month_gz[0],
        "year": _xun_yi_of_gz(year_gz) if year_gz[0] == "甲" else year_gz[0],
        "zhishi": _door_key(i["zhishi_gate"]),
    }
    pal = chart["palaces"]

    def match(cond, p, g):
        for k, v in cond.items():
            vals = v if isinstance(v, list) else [v]
            want = set()
            for x in vals:
                if isinstance(x, str) and x.startswith("$"):
                    x = env.get(x[1:])
                if x is None:
                    continue
                if k in ("men",):
                    want.add(_door_key(x))
                elif k == "shen":
                    want.add(_t2s(x))
                else:
                    want.add(x)
            if not want:
                return False
            if k in ("tian", "di"):
                if not (want & set(p[k])):
                    return False
            elif k == "men":
                if _door_key(p["door"]) not in want:
                    return False
            elif k == "shen":
                if _t2s(p["shen"]) not in want:
                    return False
            elif k == "gong":
                if g not in want:
                    return False
        return True

    out = []

    def hit(src, gong, source_name=None):
        name = _t2s(source_name or src["name"])
        out.append({
            "name": name,
            "name_source": source_name or src["name"],
            "verdict": src.get("verdict"),
            "gong": gong,
            "cite": src["cite"],
            "quote": src["quote"],
        })

    # 一、31 个按宫判定之格（跳过中五）；variants 为同一格名的异说条件，
    # 与旁证一致：无论按本条还是异说条件命中，均记本格名与本条出处。
    for it in items:
        for g in range(1, 10):
            if g == 5:
                continue
            p = pal[g]
            if match(it["cond"], p, g) or any(
                    match(var["cond"], p, g) for var in it.get("variants", [])):
                hit(it, g)

    # 二、八种整盘/专项规则（顺序与旁证一致）
    sp = special
    if env["day"] and env["hour"]:
        hg, dg = hour_gz[0], day_gz[0]
        if (_wuxing_relation(GAN_WUXING[hg], GAN_WUXING[dg]) == "官杀"
                and (hg in "甲丙戊庚壬") == (dg in "甲丙戊庚壬")):
            hit(sp["五不遇時"], None)

    xun_head = i["xun_shou"][:2]
    # 六仪击刑：值符（时旬首）加其所刑之宫
    if chart["zhifu_star_target"] == JIXING[i["xun_shou"][2]]:
        hit(sp["六儀擊刑"], chart["zhifu_star_target"])

    # 伏吟 / 反吟：值符之星仍在本宫 / 在对冲之宫（天禽以寄宫坤2定位）
    home = i["zhifu_palace"]
    if chart["zhifu_star_target"] == home:
        hit(sp["伏吟"], None)
    elif OPPOSITE.get(home) == chart["zhifu_star_target"]:
        hit(sp["反吟"], None)

    # 门迫：门五行克宫五行（宫克门为受制，另见 door_palace_relation）
    for g in range(1, 10):
        door = pal[g]["door"]
        if door is None or g == 5:
            continue
        if _wuxing_relation(PALACE_WUXING[g], DOOR_WUXING[door]) == "财":
            hit(sp["門迫"], g)

    if hour_gz in RUMU_HOUR:
        hit(sp["時干入墓"], None)
    if hour_gz[0] == "癸":
        hit(sp["天網四張"], None)
    for g in range(1, 10):
        if g == 5:
            continue
        t = pal[g]["tian"]
        if ("乙" in t and g in (6, 7)) or ("丙" in t and g == 1):
            hit(sp["三竒受制"], g)
    return out


def _qimen_extended(chart: dict) -> dict:
    """扩展层：暗干、旺相力量（年/月/宫）、81 十干克应、刑克与格局。"""
    year_gz, month_gz = _year_month_pillars(datetime.datetime.fromisoformat(chart["datetime"]))
    hidden = _hidden_stems(chart)
    palaces = chart["palaces"]

    # 暗干挂到各宫（中五不复制到坤二）
    for g in range(1, 10):
        palaces[g]["hidden"] = hidden["detail"][g]["stem"]

    year_env = ZHI_WUXING[year_gz[1]]   # 年支五行作“年令”参照
    month_env = ZHI_WUXING[month_gz[1]]  # 节气月支五行作“月令”参照

    strength = {}
    for g in range(1, 10):
        p = palaces[g]
        gwx = PALACE_WUXING[g]
        stars_out = []
        for sm in p["star_meta"]:
            star = sm["star"]
            wx = STAR_WUXING[star]
            stars_out.append({
                **sm, "wuxing": wx,
                "at_year": _star_state(wx, year_env),
                "at_month": _star_state(wx, month_env),
                "at_palace": _star_state(wx, gwx),
            })
        door_out = None
        if p["door"] is not None:
            door = p["door"]
            wx = DOOR_WUXING[door]
            door_out = {
                "door": door, "wuxing": wx,
                "at_year": _element_state(wx, year_env),
                "at_month": _element_state(wx, month_env),
                "at_palace": _element_state(wx, gwx),
            }
        stems_out = []
        for dm in p["di_meta"]:
            wx = GAN_WUXING.get(dm["stem"], "土")  # 甲不显于盘，这里只会有九干
            stems_out.append({
                **dm, "wuxing": wx,
                "at_year": _element_state(wx, year_env),
                "at_month": _element_state(wx, month_env),
                "at_palace": _element_state(wx, gwx),
            })
        for tm in p["tian_meta"]:
            wx = GAN_WUXING[tm["stem"]]
            stems_out.append({
                **tm, "wuxing": wx,
                "at_year": _element_state(wx, year_env),
                "at_month": _element_state(wx, month_env),
                "at_palace": _element_state(wx, gwx),
            })
        hx = GAN_WUXING[hidden["detail"][g]["stem"]]
        stems_out.append({
            "stem": hidden["detail"][g]["stem"], "wuxing": hx,
            "layer": "暗干", "source_palace": None, "is_center_hosted": False,
            "at_year": _element_state(hx, year_env),
            "at_month": _element_state(hx, month_env),
            "at_palace": _element_state(hx, gwx),
        })
        strength[g] = {
            "palace_wuxing": gwx,
            "stars": stars_out,
            "door": door_out,
            "stems": stems_out,
        }

    # 81 十干克应：天盘干加地盘干；同宫多干按来源逐一配对并保留身份
    keying = []
    kedata = _qimen_data("qimen_keying81.json")
    for g in range(1, 10):
        p = palaces[g]
        for tm in p["tian_meta"]:
            for dm in p["di_meta"]:
                top, bottom = tm["stem"], dm["stem"]
                entry = kedata["items"].get(f"{top}_{bottom}")
                rel, rel_desc = _keying_relation(GAN_WUXING[top], GAN_WUXING[bottom])
                keying.append({
                    "palace": g,
                    "tian": top, "di": bottom,
                    "tian_source_palace": tm["source_palace"],
                    "di_source_palace": dm["source_palace"],
                    "tian_is_center_hosted": tm["is_center_hosted"],
                    "di_is_center_hosted": dm["is_center_hosted"],
                    "key": f"{top}_{bottom}",
                    "name": _t2s(entry["name"]) if entry else None,
                    "verdict": entry["verdict"] if entry else None,
                    "text": entry["text"] if entry else None,
                    "relation_top_to_bottom": rel,
                    "relation_desc": rel_desc,
                })
    patterns = _qimen_patterns(chart, year_gz, month_gz)

    door_palace_relation = []
    for g in range(1, 10):
        door = palaces[g]["door"]
        if door is None or g == 5:
            continue
        dwx, gwx = DOOR_WUXING[door], PALACE_WUXING[g]
        if dwx == gwx:
            rel = "比和"
        elif WX_KE[dwx] == gwx:
            rel = "门克宫（门迫）"
        elif WX_KE[gwx] == dwx:
            rel = "宫克门（受制）"
        elif WX_SHENG[gwx] == dwx:
            rel = "宫生门（和义）"
        else:
            rel = "门生宫"
        door_palace_relation.append({
            "palace": g, "door": door, "door_wuxing": dwx, "palace_wuxing": gwx,
            "relation": rel,
        })

    i = chart["info"]
    fuyin_fanyin = {
        "zhifu_star": i["zhifu_star"],
        "zhifu_home": i["zhifu_palace"],
        "zhifu_raw_palace": i.get("zhifu_raw_palace"),
        "zhifu_is_tianqin": chart.get("zhifu_is_tianqin", False),
        "zhifu_target_palace": chart["zhifu_star_target"],
        "fuyin": chart["zhifu_star_target"] == i["zhifu_palace"],
        "fanyin": OPPOSITE.get(i["zhifu_palace"]) == chart["zhifu_star_target"],
    }

    return {
        "provenance": {
            "hidden_stems": {
                "rule": "值使起时干（重干起中宫）",
                "source": "qimen-rs docs/extensions.md〈暗干〉、crates/qimen-core/src/extensions/placement.rs",
                "note": "数字九宫飞布（含中五），中五暗干不复制到坤二；与“门下藏干”流派不同，未混用。",
            },
            "strength": {
                "source": "qimen-rs docs/extensions.md〈旺衰〉、crates/qimen-core/src/extensions/strength.rs",
                "rule": "九星用烟波法；八门、天干用一般五行法，两套状态表不可互换。",
                "environment": "年=年支五行（年令），月=节气月支五行（月令），宫=所落九宫五行；非农历月/固定公历月。",
                "note": "旺相休囚废死是五行关系注记，不是综合评分，也不直接等于吉凶。",
            },
            "keying81": {
                "source": kedata["source"],
                "note": kedata["note"] + " 本输出逐条保留原表断语；同宫多干按天盘×地盘逐一配对。",
            },
            "patterns": {
                "source": "tianzhi_core data/qimen_geju.json（《遁甲演義》卷二）；rules modeled",
                "note": "cond 是对原文的建模；special 规则按旁证 tianzhi_core/qimen/geju.py 口径实现。",
            },
        },
        "year_gz": year_gz,
        "month_gz": month_gz,
        "year_env": {"branch": year_gz[1], "wuxing": year_env},
        "month_env": {"branch": month_gz[1], "wuxing": month_env},
        "hidden_stems": hidden,
        "strength": strength,
        "keying81": keying,
        "fuyin_fanyin": fuyin_fanyin,
        "door_palace_relation": door_palace_relation,
        "patterns": patterns,
    }


def _build_plates(info: dict, yang: bool, f_star: dict, f_gate: dict,
                  gods: dict) -> dict:
    """九宫四层信息：地盘干(中五寄坤二)、天盘干+九星(天禽随天芮)、八门、八神。

    每宫字段：
      di        该宫地盘干列表；坤2 = [坤2本地干, 中五干]，中五宫自身 = [中五干]
      di_raw    该宫本来的地盘干（不寄宫）
      di_hosted 坤2 寄入的中五干；其余宫为 None
      tian      天盘干列表；天芮落宫同时带天禽与中五干（同宫多干按此序）
      stars     九星列表；天芮落宫为 ["天芮", "天禽"] 形式
      star      主星（stars[0]）；中五无星
      door/shen 八门/八神；中五为空

    九星转盘为刚体旋转：值符星直落「时干在地盘之宫」，其余星按环上
    带符号位移同步转动，方向由目标位置本身决定，不按阴阳再翻转
    （八门按宫数跳飞才分阴阳）。已与旁证十样本逐宫核对一致。
    """
    dipan = info["dipan"]
    raw = {p: sym for sym, p in dipan.items()}
    di = {g: ([raw[g]] + ([raw[5]] if g == 2 else [])) for g in range(1, 10)}
    tian = {g: [] for g in range(1, 10)}
    stars = {g: [] for g in range(1, 10)}
    tian_meta = {g: [] for g in range(1, 10)}
    star_meta = {g: [] for g in range(1, 10)}

    shift = (RING_INDEX[info["shigan_palace"]] - RING_INDEX[info["zhifu_palace"]]) % 8
    for home in RING:
        to = RING[(RING_INDEX[home] + shift) % 8]
        star_meta[to].append({"star": STAR_HOME[home], "source_palace": home,
                              "is_center_hosted": False})
        tian_meta[to].append({"stem": raw[home], "source_palace": home,
                              "layer": "天盘", "is_center_hosted": False})
        stars[to].append(STAR_HOME[home])
        tian[to].append(raw[home])
        if home == 2:  # 天禽与中五干随天芮转宫
            star_meta[to].append({"star": "天禽", "source_palace": 5,
                                  "is_center_hosted": True})
            tian_meta[to].append({"stem": raw[5], "source_palace": 5,
                                  "layer": "天盘寄干", "is_center_hosted": True})
            stars[to].append("天禽")
            tian[to].append(raw[5])

    palaces = {}
    for g in range(1, 10):
        di_meta = [{"stem": raw[g], "source_palace": g, "layer": "地盘",
                    "is_center_hosted": False}]
        if g == 2:
            di_meta.append({"stem": raw[5], "source_palace": 5, "layer": "地盘寄干",
                            "is_center_hosted": True})
        palaces[g] = {
            "di": di[g],
            "di_raw": raw[g],
            "di_hosted": raw[5] if g == 2 else None,
            "di_meta": di_meta,
            "tian": tian[g],
            "tian_meta": tian_meta[g],
            "stars": stars[g],
            "star_meta": star_meta[g],
            "star": stars[g][0] if stars[g] else None,
            "door": f_gate.get(g),
            "shen": gods.get(g),
            "hidden": None,
        }
    return palaces


# ============================================================
# 奇门对比
# ============================================================
def _palace_diff(a: dict, b: dict) -> list:
    return [(p, a.get(p), b.get(p)) for p in RING if a.get(p) != b.get(p)]


def _extract_peer_ju(peer):
    """从 tianzhi-core 返回结构提取 (ju_val, mode, raw)。
    兼容单层 {"ju": 4} 与嵌套 {"ju": {"ju": 4, "mode": "拆补"}}。"""
    if not isinstance(peer, dict):
        return None, "", {"raw_type": type(peer).__name__}

    for key in ("ju", "局数"):
        v = peer.get(key)
        if v is None:
            continue
        if isinstance(v, int):
            return v, peer.get("mode", ""), peer
        if isinstance(v, dict):
            for k2 in ("ju", "局数"):
                v2 = v.get(k2)
                if isinstance(v2, int):
                    return v2, v.get("mode", peer.get("mode", "")), v
    return None, peer.get("mode", ""), peer


_DUN = {"阳": "阳遁", "阴": "阴遁", "阳遁": "阳遁", "阴遁": "阴遁"}


def _norm_door(d: Optional[str]) -> Optional[str]:
    if d is None:
        return None
    return d if d.endswith("门") else d + "门"


def _norm_god(g: Optional[str]) -> Optional[str]:
    if g is None:
        return None
    return {"直符": "值符", "腾蛇": "螣蛇"}.get(g, g)


def _call_peer(dt_iso: str):
    """旁证一律走拆补法（method="chaibu"），不再使用超神/接气/置闰。"""
    try:
        from tianzhi_core import qimen as tq
    except ImportError:
        return None
    dt = datetime.datetime.fromisoformat(dt_iso)
    try:
        return tq.qiju(dt, method="chaibu", pan_method="zhuan", names="default")
    except Exception:
        return None


def compare_qimen(chart: dict) -> list:
    """自实现(严格拆补) vs 旁证(tianzhi_core 拆补)，逐字段比整盘。

    每条差异附异常个性代码 meta["code"]，便于在 CSV 的 anomaly_codes 列
    直接聚合、回溯与逐类验证。
    """
    diffs = []

    star_diff = _palace_diff(chart["star_formula"], chart["star_bubble"])
    if star_diff:
        diffs.append(Diff("qimen", "star_rotation",
                          f"公式法≠冒泡法: {star_diff}",
                          DiffType.QIMEN_ROTATION,
                          meta={"code": "QIMEN_ROT_STAR"}))

    gate_diff = _palace_diff(chart["gate_formula"], chart["gate_bubble"])
    if gate_diff:
        diffs.append(Diff("qimen", "gate_rotation",
                          f"公式法≠冒泡法: {gate_diff}",
                          DiffType.QIMEN_ROTATION,
                          meta={"code": "QIMEN_ROT_GATE"}))

    peer = _call_peer(chart["datetime"])
    if peer is None:
        return diffs

    i = chart["info"]
    pj = peer.get("ju", {})
    p = peer.get("pan", {})

    # 定局：节气 / 元 / 遁 / 局
    term = pj.get("jieqi")
    if term is not None and term != chart["term"]:
        diffs.append(Diff("qimen", "term", f"自实现={chart['term']} 旁证={term}",
                          DiffType.QIMEN_DINGJU, meta={"code": "QIMEN_DINGJU_TERM"}))
    yuan = pj.get("yuan")
    if yuan is not None:
        yuan = yuan if yuan.endswith("元") else yuan + "元"
        if yuan != i["yuan"]:
            diffs.append(Diff("qimen", "yuan", f"自实现={i['yuan']} 旁证={yuan}",
                              DiffType.QIMEN_DINGJU, meta={"code": "QIMEN_DINGJU_YUAN"}))
    dun = _DUN.get(pj.get("dun"), pj.get("dun"))
    if dun is not None and dun != i["dun"]:
        diffs.append(Diff("qimen", "dun", f"自实现={i['dun']} 旁证={dun}",
                          DiffType.QIMEN_DINGJU, meta={"code": "QIMEN_DINGJU_DUN"}))
    if pj.get("ju") is not None and int(pj["ju"]) != int(i["ju"]):
        diffs.append(Diff("qimen", "ju",
                          f"自实现={i['ju']} 旁证={pj['ju']}（双拆补）",
                          DiffType.QIMEN_DINGJU, meta={"code": "QIMEN_DINGJU_JU"}))
    mode = pj.get("mode")
    if mode and mode != "拆补":
        diffs.append(Diff("qimen", "peer_mode", f"旁证口径不是拆补: {mode}",
                          DiffType.UNKNOWN, meta={"code": "QIMEN_PEER_MODE"}))

    # 值符星、值使门、旬首
    raw_fu = i["dipan"].get(i["xun_shou"][2])
    if p.get("zhifu") and p["zhifu"] != i["zhifu_star"]:
        # 异常个性代码 QIMEN_CENTER_ZHONG5：
        # 仅当旬首之仪确落中五宫（raw_fu == 5）、自实现寄坤取天芮/死门、
        # 旁证保留天禽直符/死门直使时，归为预期寄宫口径差；
        # 其余值符星不一致一律是待查分歧（QIMEN_ZHIFU_STAR）。
        if raw_fu == 5 and p["zhifu"] == "天禽" and p.get("zhishi") in ("死", "死门"):
            diffs.append(Diff(
                "qimen", "zhifu_star",
                f"旬首仪落中五(raw5): 自实现寄坤={i['zhifu_star']}/{i['zhishi_gate']} "
                f"旁证={p['zhifu']}/{p.get('zhishi')}",
                DiffType.QIMEN_CENTER,
                meta={"code": "QIMEN_CENTER_ZHONG5", "raw_zhifu_palace": 5}))
        else:
            diffs.append(Diff("qimen", "zhifu_star",
                              f"自实现={i['zhifu_star']} 旁证={p['zhifu']}",
                              DiffType.QIMEN_ZHIFU,
                              meta={"code": "QIMEN_ZHIFU_STAR",
                                    "raw_zhifu_palace": raw_fu}))
    zs = _norm_door(p.get("zhishi"))
    if zs and zs != i["zhishi_gate"]:
        diffs.append(Diff("qimen", "zhishi_gate",
                          f"自实现={i['zhishi_gate']} 旁证={zs}",
                          DiffType.QIMEN_ZHIFU, meta={"code": "QIMEN_ZHISHI_GATE"}))
    if p.get("xun") and p["xun"] != i["xun_shou"][:2]:
        diffs.append(Diff("qimen", "xun_shou",
                          f"自实现={i['xun_shou'][:2]} 旁证={p['xun']}",
                          DiffType.QIMEN_XUNSHOU, meta={"code": "QIMEN_XUNSHOU"}))

    # 落宫
    if p.get("zhifu_gong") is not None and p["zhifu_gong"] != chart["zhifu_star_target"]:
        diffs.append(Diff("qimen", "zhifu_star_target",
                          f"自实现={chart['zhifu_star_target']} 旁证={p['zhifu_gong']}",
                          DiffType.QIMEN_ZHIFU, meta={"code": "QIMEN_ZHIFU_GONG"}))
    if p.get("zhishi_gong") is not None and p["zhishi_gong"] != i["zhishi_target"]:
        diffs.append(Diff("qimen", "zhishi_target",
                          f"自实现={i['zhishi_target']} 旁证={p['zhishi_gong']}",
                          DiffType.QIMEN_ZHIFU, meta={"code": "QIMEN_ZHISHI_GONG"}))

    # 九星 / 八门 / 八神（外八宫逐宫）
    palaces = p.get("palaces", {})
    for g in RING:
        pv = palaces.get(g, {})
        pstar = pv.get("star")
        if pstar and pstar != chart["star_formula"].get(g):
            diffs.append(Diff("qimen", "stars",
                              f"宫{g}: 自实现={chart['star_formula'].get(g)} 旁证={pstar}",
                              DiffType.QIMEN_ROTATION,
                              meta={"code": "QIMEN_PAN_STAR", "palace": g}))
        pdoor = _norm_door(pv.get("door"))
        if pdoor and pdoor != chart["gate_formula"].get(g):
            diffs.append(Diff("qimen", "gates",
                              f"宫{g}: 自实现={chart['gate_formula'].get(g)} 旁证={pdoor}",
                              DiffType.QIMEN_ROTATION,
                              meta={"code": "QIMEN_PAN_GATE", "palace": g}))
        pgod = _norm_god(pv.get("shen"))
        if pgod and pgod != chart["gods"].get(g):
            diffs.append(Diff("qimen", "gods",
                              f"宫{g}: 自实现={chart['gods'].get(g)} 旁证={pgod}",
                              DiffType.QIMEN_GOD,
                              meta={"code": "QIMEN_PAN_GOD", "palace": g}))

    return diffs


QIMEN_CSV_FIELDS = [
    "datetime", "day_gz", "hour_gz", "term", "term_time",
    "dun", "ju", "yuan", "xun_shou",
    "zhifu_star", "zhifu_palace", "zhishi_gate", "zhishi_palace",
    "zhishi_target", "shigan_palace", "zhifu_star_target",
    "step_star", "step_gate",
    "star_formula", "star_bubble", "gate_formula", "gate_bubble", "gods",
    "diff_count", "diffs", "anomaly_codes",
]


def _fmt_palace_map(m: dict) -> str:
    return ";".join(f"{p}:{m[p]}" for p in RING if p in m)


def _qimen_row(chart: dict, diffs: list) -> dict:
    i = chart["info"]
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
    }


# ============================================================
# 报告输出
# ============================================================
def write_report(outdir: Path, rows: list, summary_info: dict,
                 prefix: str = "qimen") -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    csv_path = outdir / f"{prefix}_diff.csv"
    sum_path = outdir / f"{prefix}_summary.txt"
    json_path = outdir / f"{prefix}_report.json"

    if rows:
        with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=QIMEN_CSV_FIELDS)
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
# qimen 子命令
# ============================================================
def qimen_single(dt_str: str, args):
    dt = datetime.datetime.fromisoformat(dt_str)
    chart = qimen_chart(dt, args.day_offset)
    diffs = compare_qimen(chart)
    row = _qimen_row(chart, diffs)
    prefix = f"qimen_{args.tag or dt.strftime('%Y%m%d_%H%M')}"
    paths = write_report(Path(args.out), [row], {
        "datetime": dt.isoformat(), "diff_count": len(diffs),
    }, prefix=prefix)

    i = chart["info"]
    print(f"时间: {dt.isoformat()}")
    print(f"  节气: {chart['term']} ({chart['term_time']})")
    print(f"  {i['dun']} {i['ju']} 局 ({i['yuan']})，旬首 {i['xun_shou']}")
    print(f"  时干宫: {i['shigan_palace']}")
    print(f"  值符 {i['zhifu_star']} 原宫 {i['zhifu_palace']} → 落宫 "
          f"{chart['zhifu_star_target']}，step_star={i['step_star']}")
    print(f"  值使 {i['zhishi_gate']} 原宫 {i['zhishi_palace']} → 目标宫 "
          f"{i['zhishi_target']}，step_gate={i['step_gate']}")
    print(f"  差异: {len(diffs)} 条")
    for d in diffs:
        print(f"    - {d.field}: {d.detail} [{d.diff_type.value}]")
    for k, v in paths.items():
        print(f"  {k}: {v}")


def qimen_scan(start_str: str, end_str: str, args):
    try:
        start = datetime.date.fromisoformat(start_str)
        end = datetime.date.fromisoformat(end_str)
    except ValueError as e:
        print(f"[error] 无法解析日期: {e}", file=sys.stderr)
        sys.exit(1)

    rows = []
    total = 0
    diff_counter = Counter()
    code_counter = Counter()
    non_expected_rows = []
    d = start
    while d <= end:
        dt = datetime.datetime(d.year, d.month, d.day, args.hour, 30)
        total += 1
        try:
            chart = qimen_chart(dt, args.day_offset)
        except Exception as e:
            print(f"[warn] {dt.isoformat()}: {e}", file=sys.stderr)
            d += datetime.timedelta(days=1)
            continue
        diffs = compare_qimen(chart)
        for df in diffs:
            diff_counter[df.diff_type.value] += 1
            code = (df.meta or {}).get("code")
            if code:
                code_counter[code] += 1
        has_non_expected = any(not df.is_expected for df in diffs)
        if args.include_ok or has_non_expected:
            rows.append(_qimen_row(chart, diffs))
        if has_non_expected:
            non_expected_rows.append((dt, diffs))
        d += datetime.timedelta(days=1)

    prefix = f"qimen_scan_{args.tag or f'h{args.hour:02d}'}"
    paths = write_report(Path(args.out), rows, {
        "start": str(start), "end": str(end),
        "hour": args.hour, "total_days": total,
        "diff_counts": dict(diff_counter),
        "anomaly_code_counts": dict(code_counter),
        "include_ok": args.include_ok,
    }, prefix=prefix)

    print(f"扫描完成：{total} 天 (每日 {args.hour:02d}:30)")
    if diff_counter:
        print(f"差异统计: {dict(diff_counter)}")
    else:
        print("差异统计: 无")
    if non_expected_rows:
        print(f"非预期差异 {len(non_expected_rows)} 天：")
        for dt, diffs in non_expected_rows[:10]:
            print(f"  {dt.date()}: "
                  f"{[f'{d.field}:{d.diff_type.value}' for d in diffs]}")
    else:
        print("非预期差异: 0")
    for k, v in paths.items():
        print(f"  {k}: {v}")


def qimen_self_test(args):
    anchors = [
        datetime.datetime(2024, 2, 10, 12, 0),
        datetime.datetime(2026, 12, 26, 14, 30),
        datetime.datetime(2000, 1, 1, 12, 0),
    ]
    all_ok = True
    print("奇门自检")
    print("=" * 60)
    for dt in anchors:
        try:
            chart = qimen_chart(dt, args.day_offset)
            sf, sb = chart["star_formula"], chart["star_bubble"]
            gf, gb = chart["gate_formula"], chart["gate_bubble"]
            gods = chart["gods"]
            ok_star = len(sf) == 8 and set(sf) == set(RING)
            ok_gate = len(gf) == 8 and set(gf) == set(RING)
            ok_god = len(gods) == 8 and set(gods) == set(RING)
            ok_eq = (sf == sb and gf == gb)
            ok = ok_star and ok_gate and ok_god and ok_eq
            mark = "PASS" if ok else "FAIL"
            i = chart["info"]
            print(f"  {dt.isoformat()}: {i['dun']} {i['ju']} 局 ({i['yuan']}) "
                  f"值符={i['zhifu_star']}→{chart['zhifu_star_target']} "
                  f"step_star={i['step_star']} step_gate={i['step_gate']}")
            print(f"    [双射星{ok_star} 门{ok_gate} 神{ok_god} "
                  f"公式==冒泡{ok_eq}] {mark}")
            if not ok:
                all_ok = False
        except Exception as e:
            print(f"  {dt.isoformat()}: ERROR {type(e).__name__}: {e}")
            all_ok = False
    print(f"\n自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def cmd_qimen(args):
    if args.self_test or args.mode == "self-test":
        return qimen_self_test(args)

    rest = args.rest or []

    if rest and rest[0] == "scan":
        if len(rest) < 3:
            print("用法: qimen scan START END [--hour N] [--include-ok]",
                  file=sys.stderr)
            sys.exit(1)
        return qimen_scan(rest[1], rest[2], args)

    if len(rest) == 1:
        return qimen_single(rest[0], args)

    if args.mode == "scan":
        print("用法: qimen scan START END 或 qimen --mode scan", file=sys.stderr)
        sys.exit(1)

    print("用法:\n"
          "  qimen --self-test\n"
          "  qimen 2026-12-26T14:30\n"
          "  qimen scan 2024-01-01 2024-12-31 [--hour N] [--include-ok]",
          file=sys.stderr)
    sys.exit(1)


# ============================================================
# 通用：参考模块（lunar_ref / pillars_ref）
# ============================================================
def _load_lunar_ref():
    import lunar_ref
    return lunar_ref


def _load_pillars_ref():
    import pillars_ref
    return pillars_ref


# ============================================================
# lunar 子命令：六方法农历交叉验证
# ============================================================
LUNAR_CSV_FIELDS = ["date", "consensus", "n_agree", "n_methods", "agree_all",
                    "diff_type", "error_methods"] + ["m_" + n for n in
                    ("lunar_astro", "lunar_table", "taiwan_lunar_cal",
                     "sxtwl", "lunarcal", "cnlunar")]


def _fmt_lunar(v):
    if v is None:
        return ""
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "ERROR":
        return f"ERROR({v[1]})"
    if isinstance(v, tuple) and len(v) == 4:
        ly, lm, ld, leap = v
        return f"{ly}-{'L' if leap else ''}{lm:02d}-{ld:02d}"
    return str(v)


def _lunar_is_ok(v):
    return isinstance(v, tuple) and len(v) == 4 and v[0] != "ERROR"


def _lunar_classify(vals, ok_vals, errors_out_of_range=0):
    """判定分歧类型：
    - 已知文档口径差（分歧者仅限 lunarcal / cnlunar 且一致方 >= 4）→ 预期；
    - 仅因部分方法超出 1900-01-31..2100-12-31 支持范围而少方法 → 范围/异常；
    - 其余 → 农历日期分歧。
    """
    if len(set(ok_vals.values())) <= 1:
        return None
    cnt = Counter(ok_vals.values())
    consensus, n = cnt.most_common(1)[0]
    dissenters = {k for k, v in ok_vals.items() if v != consensus}
    if n >= 4 and dissenters <= {"lunarcal", "cnlunar"}:
        return DiffType.QIMEN_PEER
    if len(vals) < 6 and n >= 2 and dissenters <= {"cnlunar"}:
        return DiffType.LUNAR_DISPUTE if n >= 4 else DiffType.LUNAR_RANGE
    if errors_out_of_range:
        return DiffType.LUNAR_RANGE
    return DiffType.LUNAR_DISPUTE


def _lunar_gen_dates(mode):
    import datetime as _dt
    from lunar_ref import table_leap_month, table_month_days, _TABLE_OFFSET, \
        _TABLE_ANCHOR_JDN, _table_months, _jdn_to_gregorian, MIN_YEAR, MAX_YEAR
    if mode == "full":
        cur = _dt.date(1900, 1, 31); end = _dt.date(2100, 12, 31)
        while cur <= end:
            yield cur
            cur += _dt.timedelta(days=1)
    elif mode == "monthly":
        for y in range(1900, 2101):
            for m in range(1, 13):
                yield _dt.date(y, m, 1)
    elif mode == "leap":
        for y in range(1900, 2101):
            leap = table_leap_month(y)
            if not leap:
                continue
            offset = _TABLE_OFFSET[y - MIN_YEAR]
            for mm, lp, n in _table_months(y):
                if mm == leap and lp:
                    jdn1 = _TABLE_ANCHOR_JDN + offset
                    jdn2 = jdn1 + n - 1
                    for jdn in (jdn1, jdn2):
                        gy, gm, gd = _jdn_to_gregorian(jdn)
                        for delta in (-1, 0, 1):
                            yield _dt.date(gy, gm, gd) + _dt.timedelta(days=delta)
                    break
                offset += n
    else:  # sample
        for s in ((1900, 1, 31), (1900, 2, 1), (1900, 2, 28), (1984, 11, 23),
                  (2000, 1, 1), (2020, 5, 23), (2023, 1, 22), (2023, 3, 22),
                  (2023, 4, 19), (2024, 2, 10), (2025, 7, 25), (2033, 12, 22),
                  (2034, 2, 19), (2057, 9, 28), (2100, 12, 31)):
            yield _dt.date(*s)


def lunar_compare_and_write(dates, outdir, prefix, include_ok=False):
    lr = _load_lunar_ref()
    avail = lr.check_available()
    methods = [n for n, ok in avail.items() if ok]
    missing = [n for n, ok in avail.items() if not ok]
    if len(methods) < 2:
        raise RuntimeError(f"可用农历方法不足 2 个: {methods}")

    rows, disagreements = [], []
    diff_counter = Counter()
    error_counter = Counter()
    for d in dates:
        raw = {}
        for name in methods:
            try:
                raw[name] = lr.ADAPTERS[name](d.year, d.month, d.day)
            except Exception as e:
                raw[name] = ("ERROR", f"{type(e).__name__}: {e}")
        ok_vals = {k: v for k, v in raw.items() if _lunar_is_ok(v)}
        errors = [k for k, v in raw.items() if not _lunar_is_ok(v)]
        if not ok_vals:
            continue
        cnt = Counter(ok_vals.values())
        consensus, n_agree = cnt.most_common(1)[0]
        agree_all = len(cnt) == 1
        err_range = sum(1 for e in raw.values()
                        if not _lunar_is_ok(e) and ("支持范围" in str(e) or "早于 1900" in str(e) or "1900-01-31" in str(e) or "out of range" in str(e).lower() or "IndexError" in str(e)))
        dtype = _lunar_classify(raw, ok_vals, err_range)
        if dtype:
            diff_counter[dtype.value] += 1
            disagreements.append(d)
        if errors:
            error_counter.update(errors)
        row = {
            "date": d.isoformat(),
            "consensus": _fmt_lunar(consensus),
            "n_agree": n_agree,
            "n_methods": len(ok_vals),
            "agree_all": agree_all,
            "diff_type": dtype.value if dtype else "",
            "error_methods": ";".join(errors),
        }
        for name in LUNAR_CSV_FIELDS:
            if name.startswith("m_"):
                row[name] = _fmt_lunar(raw.get(name[2:]))
        rows.append(row)

    outdir.mkdir(parents=True, exist_ok=True)
    csv_path = outdir / f"{prefix}_diff.csv"
    sum_path = outdir / f"{prefix}_summary.txt"
    json_path = outdir / f"{prefix}_report.json"

    write_rows = rows if include_ok else [r for r in rows if not r["agree_all"] or r["error_methods"]]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LUNAR_CSV_FIELDS)
        w.writeheader()
        w.writerows(write_rows)

    summary = {
        "domain": prefix,
        "methods": methods,
        "missing_methods": missing,
        "total_dates": len(rows),
        "agree_all": sum(1 for r in rows if r["agree_all"]),
        "disagree": sum(1 for r in rows if not r["agree_all"]),
        "diff_counts": dict(diff_counter),
        "error_counts": dict(error_counter),
        "include_ok": include_ok,
    }
    with sum_path.open("w", encoding="utf-8") as f:
        f.write(f"领域: {prefix}\n" + "=" * 60 + "\n")
        for k, v in summary.items():
            f.write(f"{k}: {v}\n")
    with json_path.open("w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": write_rows}, f,
                  ensure_ascii=False, indent=2, default=str)
    return summary, {"csv": csv_path, "summary": sum_path, "json": json_path}


def lunar_self_test(args):
    lr = _load_lunar_ref()
    print("农历六方法自检")
    print("=" * 60)
    avail = lr.check_available()
    for name, ok in avail.items():
        print(f"  {name:20s}: {'可用' if ok else '缺失'}")
    if not any(avail.values()):
        print("自检结果: FAIL")
        return False
    anchors = [
        ((2024, 2, 10), (2024, 1, 1, False)),
        ((2025, 7, 25), (2025, 6, 1, True)),
        ((2023, 3, 22), (2023, 2, 1, True)),
        ((2000, 1, 1), (1999, 11, 25, False)),
    ]
    all_ok = True
    for (y, m, d), expected in anchors:
        vals = {}
        line = []
        for name, ok in avail.items():
            if not ok:
                continue
            try:
                v = lr.ADAPTERS[name](y, m, d)
                vals[name] = v
                line.append(f"{name}={_fmt_lunar(v)}")
            except Exception as e:
                line.append(f"{name}=ERROR({type(e).__name__})")
        consensus, n = Counter(vals.values()).most_common(1)[0] if vals else (None, 0)
        strict_ok = all(v == expected for v in vals.values())
        agree_ok = consensus == expected and n >= 4
        if not agree_ok:
            all_ok = False
        tag = "一致" if strict_ok else ("多数一致" if agree_ok else "不符")
        print(f"  {y}-{m:02d}-{d:02d} 期望{_fmt_lunar(expected)} [{tag} {n}/{len(vals)}]:")
        print("    " + "  ".join(line))
    print(f"\n自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def cmd_lunar(args):
    rest = args.rest or []
    if args.self_test or args.mode == "self-test":
        ok = lunar_self_test(args)
        raise SystemExit(0 if ok else 1)

    if rest and rest[0] == "scan":
        if len(rest) < 3:
            print("用法: lunar scan START END [--include-ok]", file=sys.stderr)
            sys.exit(1)
        start = datetime.date.fromisoformat(rest[1])
        end = datetime.date.fromisoformat(rest[2])
        dates = []
        cur = start
        while cur <= end:
            dates.append(cur)
            cur += datetime.timedelta(days=1)
        mode = "range"
    elif rest:
        dates = [datetime.date.fromisoformat(x) for x in rest]
        mode = "dates"
    else:
        mode = args.mode or "sample"
        dates = list(_lunar_gen_dates(mode))

    prefix = f"lunar_{args.tag or mode}"
    summary, paths = lunar_compare_and_write(dates, Path(args.out), prefix,
                                             include_ok=args.include_ok)
    print(f"农历六方法对比（{mode}）：{summary['total_dates']} 天，"
          f"完全一致 {summary['agree_all']}，分歧 {summary['disagree']}")
    for k, v in summary["diff_counts"].items():
        print(f"  {k}: {v}")
    for k, v in paths.items():
        print(f"  {k}: {v}")
    return 0


# ============================================================
# pillars 子命令：四方交叉验证
# ============================================================
PILLARS_CSV_FIELDS = [
    "datetime", "cnlunar_year", "cnlunar_month", "cnlunar_day", "cnlunar_hour",
    "cnlunar_leap", "scratch_year", "scratch_month", "scratch_day", "scratch_hour",
    "scratch_lunar", "sxtwl_day_gz", "sxtwl_lunar",
    "diff_pillars", "diff_type", "diff_detail", "anomaly_codes",
]


PILLARS_ANOMALY_CODES = {
    ("month", "CNLUNAR_SOLAR_TERM"): "PILLARS_CN_MONTH_SOLAR",
    ("day", "WAN_ZI_SHI"): "PILLARS_WANZI_DAY",
    ("hour", "WAN_ZI_SHI"): "PILLARS_WANZI_HOUR",
    ("year", "YEAR_BOUNDARY"): "PILLARS_YEAR_BOUNDARY",
    ("month", "LEAP_CHECKPOINT"): "PILLARS_LEAP_MONTH",
    ("day", "SUSPECTED_ERROR"): "PILLARS_DAY_ERROR",
    ("hour", "SUSPECTED_ERROR"): "PILLARS_HOUR_ERROR",
    ("year", "UNKNOWN"): "PILLARS_YEAR_UNKNOWN",
    ("month", "UNKNOWN"): "PILLARS_MONTH_UNKNOWN",
    ("day", "UNKNOWN"): "PILLARS_DAY_UNKNOWN",
    ("hour", "UNKNOWN"): "PILLARS_HOUR_UNKNOWN",
}


def _pillars_code(d):
    return PILLARS_ANOMALY_CODES.get(
        (d.field, d.diff_type.name), f"PILLARS_{d.field.upper()}_{d.diff_type.name}")


def _pillars_record_row(pr, dt, records, diffs):
    cn = records.get("cnlunar")
    sc = records.get("自实现")
    sx = records.get("sxtwl")
    def g(r, f):
        return getattr(r, f) if r is not None and r.ok and getattr(r, f) else ""
    def fmt_lunar(r):
        if r is None or not r.ok or r.lunar_year is None:
            return ""
        return f"{r.lunar_year}-{r.lunar_month}-{r.lunar_day}{'闰' if r.is_leap else ''}"
    return {
        "datetime": dt.isoformat(timespec="minutes"),
        "cnlunar_year": g(cn, "year"), "cnlunar_month": g(cn, "month"),
        "cnlunar_day": g(cn, "day"), "cnlunar_hour": g(cn, "hour"),
        "cnlunar_leap": bool(cn.is_leap) if cn is not None and cn.ok else "",
        "scratch_year": g(sc, "year"), "scratch_month": g(sc, "month"),
        "scratch_day": g(sc, "day"), "scratch_hour": g(sc, "hour"),
        "scratch_lunar": fmt_lunar(sc),
        "sxtwl_day_gz": g(sx, "day"), "sxtwl_lunar": fmt_lunar(sx),
        "diff_pillars": ";".join(d.field for d in diffs),
        "diff_type": ";".join(d.diff_type.value for d in diffs),
        "diff_detail": ";".join(d.detail for d in diffs),
        "anomaly_codes": ";".join(_pillars_code(d) for d in diffs),
    }


def _pillars_run(dts, outdir, prefix, include_ok=False):
    pr = _load_pillars_ref()
    pr.setup_backends(DEFAULT_DAY_OFFSET, pr.DEFAULT_LEAP_SWITCH_DAY)
    backends = pr.active_backends()

    expected_counts = Counter()
    non_expected_counts = Counter()
    code_counts = Counter()
    total = 0
    rows = []
    for dt in dts:
        total += 1
        records = {name: b.compute(dt) for name, b in backends.items()}
        cn = records.get("cnlunar")
        cn_leap = bool(cn.is_leap) if cn and cn.ok else False
        raw = pr.compare_pillars(records)
        diffs = [Diff("pillars", p, det, pr.classify_diff(dt, p, det, cn_leap, ov))
                 for p, det, ov in raw]
        for d in diffs:
            (expected_counts if d.is_expected else non_expected_counts)[d.diff_type.value] += 1
            code_counts[_pillars_code(d)] += 1
        has_non_expected = any(not d.is_expected for d in diffs)
        if include_ok or diffs:
            rows.append(_pillars_record_row(pr, dt, records, diffs))

    outdir.mkdir(parents=True, exist_ok=True)
    csv_path = outdir / f"{prefix}_diff.csv"
    sum_path = outdir / f"{prefix}_summary.txt"
    json_path = outdir / f"{prefix}_report.json"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=PILLARS_CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    summary = {
        "domain": prefix,
        "backends": list(backends),
        "total_days": total,
        "expected_counts": dict(expected_counts),
        "non_expected_counts": dict(non_expected_counts),
        "anomaly_code_counts": dict(code_counts),
        "include_ok": include_ok,
    }
    with sum_path.open("w", encoding="utf-8") as f:
        f.write(f"领域: {prefix}\n" + "=" * 60 + "\n")
        for k, v in summary.items():
            f.write(f"{k}: {v}\n")
    with json_path.open("w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": rows}, f,
                  ensure_ascii=False, indent=2, default=str)
    return summary, {"csv": csv_path, "summary": sum_path, "json": json_path}


def pillars_self_test(args):
    pr = _load_pillars_ref()
    pr.setup_backends(DEFAULT_DAY_OFFSET, pr.DEFAULT_LEAP_SWITCH_DAY)
    print("四柱四方自检")
    print("=" * 60)
    print("后端:", list(pr.active_backends().keys()))
    all_ok = True
    for dt, expected in pr.PILLARS_ANCHORS:
        parts = []
        for name, b in pr.active_backends().items():
            r = b.compute(dt)
            if r.error or not r.day:
                parts.append(f"{name}=ERR")
                all_ok = False
            else:
                parts.append(f"{name}={r.day}")
                if r.day != expected:
                    all_ok = False
        print(f"  {dt.date()}: 期望{expected}  " + " ".join(parts))
    dt_wan = datetime.datetime(2024, 2, 10, 23, 30)
    print(f"  晚子时 {dt_wan.isoformat()}:")
    for name, b in pr.active_backends().items():
        r = b.compute(dt_wan)
        print(f"    {name:10s}: day={r.day if r.ok else 'ERR'} hour={r.hour}")
    print(f"\n自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def cmd_pillars(args):
    rest = args.rest or []
    if args.self_test:
        ok = pillars_self_test(args)
        raise SystemExit(0 if ok else 1)

    if rest and rest[0] == "scan":
        if len(rest) < 3:
            print("用法: pillars scan START END [--hour N] [--include-ok]", file=sys.stderr)
            sys.exit(1)
        start = datetime.date.fromisoformat(rest[1])
        end = datetime.date.fromisoformat(rest[2])
        dts = []
        cur = start
        while cur <= end:
            dts.append(datetime.datetime(cur.year, cur.month, cur.day, args.hour, 30))
            cur += datetime.timedelta(days=1)
        prefix = f"pillars_scan_{args.tag or f'h{args.hour:02d}'}"
        mode = f"scan {start}~{end} {args.hour:02d}:30"
    elif rest:
        dts = []
        for s in rest:
            if "T" in s:
                dts.append(datetime.datetime.fromisoformat(s))
            else:
                dts.append(datetime.datetime.fromisoformat(s + "T12:30:00"))
        prefix = f"pillars_{args.tag or dts[0].strftime('%Y%m%d')}"
        mode = "single"
    else:
        print("用法: pillars DATE... | pillars scan START END [--hour N] | pillars --self-test",
              file=sys.stderr)
        sys.exit(1)

    summary, paths = _pillars_run(dts, Path(args.out), prefix,
                                  include_ok=args.include_ok)
    print(f"四柱四方对比（{mode}）：{summary['total_days']} 个时刻")
    print(f"预期差异: {summary['expected_counts'] or '无'}")
    print(f"非预期差异: {summary['non_expected_counts'] or '无'}")
    for k, v in paths.items():
        print(f"  {k}: {v}")
    return 0


# ============================================================
# CLI
# ============================================================
def build_parser():
    ap = argparse.ArgumentParser(description="多领域交叉验证统一框架")
    ap.add_argument("--list-backends", action="store_true")
    sub = ap.add_subparsers(dest="domain")

    q = sub.add_parser("qimen", help="奇门遁甲排盘与验证")
    q.add_argument("rest", nargs="*")
    q.add_argument("--self-test", action="store_true")
    q.add_argument("--mode", choices=["single", "scan", "self-test"], default=None)
    q.add_argument("--hour", type=int, default=12)
    q.add_argument("--out", default=".")
    q.add_argument("--tag", default=None)
    q.add_argument("--include-ok", action="store_true")
    q.add_argument("--day-offset", type=int, default=DEFAULT_DAY_OFFSET)

    j = sub.add_parser("jieqi", help="节气交叉验证")
    j.add_argument("rest", nargs="*")
    j.add_argument("--self-test", action="store_true")
    j.add_argument("--mode", choices=["self-test", "full"], default=None)
    j.add_argument("--out", default=".")
    j.add_argument("--tag", default=None)

    p = sub.add_parser("pillars", help="四柱干支四方交叉验证")
    p.add_argument("rest", nargs="*")
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--hour", type=int, default=12)
    p.add_argument("--out", default=".")
    p.add_argument("--tag", default=None)
    p.add_argument("--include-ok", action="store_true")
    p.add_argument("--day-offset", type=int, default=DEFAULT_DAY_OFFSET)

    l = sub.add_parser("lunar", help="农历六方法交叉验证")
    l.add_argument("rest", nargs="*")
    l.add_argument("--self-test", action="store_true")
    l.add_argument("--mode", choices=["sample", "leap", "monthly", "full", "self-test"],
                   default="sample")
    l.add_argument("--out", default=".")
    l.add_argument("--tag", default=None)
    l.add_argument("--include-ok", action="store_true")

    return ap


def main():
    ap = build_parser()
    args = ap.parse_args()

    if args.list_backends:
        print("领域: qimen, jieqi, pillars, lunar")
        try:
            import sxtwl  # noqa
            print("  sxtwl: 可用")
        except ImportError:
            print("  sxtwl: 不可用")
        try:
            from tianzhi_core import qimen as _tq  # noqa
            print("  tianzhi-core: 可用（奇门旁证，拆补法）")
        except ImportError:
            print("  tianzhi-core: 不可用（奇门旁证跳过）")
        try:
            import lunar_ref
            print("  lunar:", {k: ('可用' if v else '缺失') for k, v in lunar_ref.check_available().items()})
        except Exception as e:
            print("  lunar: 不可用", e)
        try:
            import pillars_ref
            pillars_ref.setup_backends(DEFAULT_DAY_OFFSET, pillars_ref.DEFAULT_LEAP_SWITCH_DAY)
            print("  pillars:", list(pillars_ref.active_backends().keys()))
        except Exception as e:
            print("  pillars: 不可用", e)
        return

    if args.domain == "qimen":
        return cmd_qimen(args)
    if args.domain == "jieqi":
        return cmd_jieqi(args)
    if args.domain == "pillars":
        return cmd_pillars(args)
    if args.domain == "lunar":
        return cmd_lunar(args)

    ap.print_help()


if __name__ == "__main__":
    main()
