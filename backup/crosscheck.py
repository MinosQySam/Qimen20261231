#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
crosscheck.py —— 多领域交叉验证统一框架（单文件合并版）

合并来源:
  - crosscheck.py（奇门拆补法 + 扩展层；lunar 六方法；pillars 四方验证）
  - pillars_ref.py（四柱后端与比较逻辑）
  - lunar_ref.py（农历六方法参考实现）

领域:
  qimen   —— 奇门遁甲（拆补法；转宫层 + 真实 step 推导）
  lunar   —— 农历六方法交叉验证（lunar_astro / lunar_table / taiwan_lunar_cal
             / sxtwl / lunarcal / cnlunar）
  pillars —— 四柱干支四方交叉验证（lunar-lite / cnlunar / 自实现 / sxtwl）
  jieqi   —— 节气（sxtwl 后端）

口径约定:
  - 奇门定局只使用拆补法（交节即换节气、符头定元、永不置闰）。
    旁证 tianzhi_core 固定传 method="chaibu"；超神/接气/置闰已取消。
  - 四柱年柱按农历正月初一，月柱按农历月（闰月十六起归下月），
    日柱 00:00 分界，时柱五鼠遁、早晚子时均用当日日干。
  - 农历六方法返回统一四元组 (农历年, 月, 日, 是否闰月)。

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
import importlib.util
import json
import os
import sys
from abc import ABC, abstractmethod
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
DEFAULT_DAY_PILLAR_OFFSET = DEFAULT_DAY_OFFSET
DEFAULT_LEAP_SWITCH_DAY = 16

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

# 五行 / 九宫 / 星门基础表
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
JIXING = {"戊": 3, "己": 2, "庚": 8, "辛": 9, "壬": 4, "癸": 4}
RUMU_HOUR = {"丙戌", "壬辰", "丁丑", "癸未", "戊戌", "己丑"}
MONTH_BRANCH_BY_TERM = {
    "立春": "寅", "雨水": "寅", "惊蛰": "卯", "春分": "卯",
    "清明": "辰", "谷雨": "辰", "立夏": "巳", "小满": "巳",
    "芒种": "午", "夏至": "午", "小暑": "未", "大暑": "未",
    "立秋": "申", "处暑": "申", "白露": "酉", "秋分": "酉",
    "寒露": "戌", "霜降": "戌", "立冬": "亥", "小雪": "亥",
    "大雪": "子", "冬至": "子", "小寒": "丑", "大寒": "丑",
}

# ============================================================
# 差异类型（统一枚举：奇门 / 四柱 / 农历共用）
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
# 干支工具（通用 + 四柱专用入口）
# ============================================================
def gz_from_index(idx: int) -> str:
    idx %= 60
    return TIANGAN[idx % 10] + DIZHI[idx % 12]


def gz_to_index(gz: str) -> int:
    for i in range(60):
        if TIANGAN[i % 10] + DIZHI[i % 12] == gz:
            return i
    raise ValueError(f"无效干支: {gz}")


def day_gz_index(dt: datetime.datetime, offset: int = DEFAULT_DAY_OFFSET) -> int:
    d = dt.date()
    a = (14 - d.month) // 12
    y = d.year + 4800 - a
    m = d.month + 12 * a - 3
    jdn = (d.day + (153 * m + 2) // 5 + 365 * y + y // 4
           - y // 100 + y // 400 - 32045)
    return (jdn + offset) % 60


def day_gz_from_datetime(dt: datetime.datetime, offset: int) -> str:
    return gz_from_index(day_gz_index(dt, offset))


def hour_gz_index(dt: datetime.datetime, day_idx: int) -> int:
    day_gan = day_idx % 10
    zhi = ((dt.hour + 1) // 2) % 12
    zi_gan = (day_gan % 5) * 2
    gan = (zi_gan + zhi) % 10
    for idx in range(60):
        if idx % 10 == gan and idx % 12 == zhi:
            return idx
    raise ValueError("无法计算时柱")


def hour_gz_from_day_gan(day_gan_idx: int, hour: int) -> str:
    zhi_idx = ((hour + 1) // 2) % 12
    zi_gan = (day_gan_idx % 5) * 2
    gan_idx = (zi_gan + zhi_idx) % 10
    return TIANGAN[gan_idx] + DIZHI[zhi_idx]


def year_gz_from_lunar_year(lunar_year: int) -> str:
    return gz_from_index((lunar_year - 4) % 60)


def month_gz_from_lunar(year_gan_idx: int, lunar_month: int,
                        is_leap: bool, lunar_day: int,
                        leap_switch_day: int) -> str:
    effective_month = lunar_month
    if is_leap and lunar_day >= leap_switch_day:
        effective_month = lunar_month + 1
    month_zhi_idx = (effective_month + 1) % 12
    first_month_gan = ((year_gan_idx % 5) * 2 + 2) % 10
    month_gan_idx = (first_month_gan + effective_month - 1) % 10
    return TIANGAN[month_gan_idx] + DIZHI[month_zhi_idx]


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
        "zhifu_is_tianqin": info.get("zhifu_is_tianqin", False),
        "zhifu_raw_palace": info.get("zhifu_raw_palace"),
    }
    chart["extended"] = _qimen_extended(chart)
    return chart


# ------------------------------------------------------------
# 扩展层：暗干 / 旺相 / 刑墓 / 十干克应 / 格局
# ------------------------------------------------------------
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
    except ImportError:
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
    "宮": "宫", "陰": "阴",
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


def _qimen_patterns(chart: dict, year_gz: str, month_gz: str) -> list:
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

    for it in items:
        for g in range(1, 10):
            if g == 5:
                continue
            p = pal[g]
            if match(it["cond"], p, g) or any(
                    match(var["cond"], p, g) for var in it.get("variants", [])):
                hit(it, g)

    sp = special
    if env["day"] and env["hour"]:
        hg, dg = hour_gz[0], day_gz[0]
        if (_wuxing_relation(GAN_WUXING[hg], GAN_WUXING[dg]) == "官杀"
                and (hg in "甲丙戊庚壬") == (dg in "甲丙戊庚壬")):
            hit(sp["五不遇時"], None)

    if chart["zhifu_star_target"] == JIXING[i["xun_shou"][2]]:
        hit(sp["六儀擊刑"], chart["zhifu_star_target"])

    home = i["zhifu_palace"]
    if chart["zhifu_star_target"] == home:
        hit(sp["伏吟"], None)
    elif OPPOSITE.get(home) == chart["zhifu_star_target"]:
        hit(sp["反吟"], None)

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
    year_gz, month_gz = _year_month_pillars(datetime.datetime.fromisoformat(chart["datetime"]))
    hidden = _hidden_stems(chart)
    palaces = chart["palaces"]

    for g in range(1, 10):
        palaces[g]["hidden"] = hidden["detail"][g]["stem"]

    year_env = ZHI_WUXING[year_gz[1]]
    month_env = ZHI_WUXING[month_gz[1]]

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
            wx = GAN_WUXING.get(dm["stem"], "土")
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
        if home == 2:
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

    raw_fu = i["dipan"].get(i["xun_shou"][2])
    if p.get("zhifu") and p["zhifu"] != i["zhifu_star"]:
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

    if p.get("zhifu_gong") is not None and p["zhifu_gong"] != chart["zhifu_star_target"]:
        diffs.append(Diff("qimen", "zhifu_star_target",
                          f"自实现={chart['zhifu_star_target']} 旁证={p['zhifu_gong']}",
                          DiffType.QIMEN_ZHIFU, meta={"code": "QIMEN_ZHIFU_GONG"}))
    if p.get("zhishi_gong") is not None and p["zhishi_gong"] != i["zhishi_target"]:
        diffs.append(Diff("qimen", "zhishi_target",
                          f"自实现={i['zhishi_target']} 旁证={p['zhishi_gong']}",
                          DiffType.QIMEN_ZHIFU, meta={"code": "QIMEN_ZHISHI_GONG"}))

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
# 农历参考实现（原 lunar_ref.py）
# ============================================================
_lunarcal_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lunarcal")
if os.path.isdir(_lunarcal_root) and _lunarcal_root not in sys.path:
    sys.path.insert(0, _lunarcal_root)

PI = 3.141592653589793238462643383279502884
DEG = PI / 180.0
ARCSEC = 1.0 / 3600.0
AXIS_JD = 2451545.0
AXIS_JDN = 2451545
MOON_K0_JD = 2451550.09766
MIN_YEAR, MAX_YEAR = 1900, 2100

# 3. LUNAR_ASTRO —— 天文实算（VSOP87 + Meeus 朔 + 无中气置闰）
_VSOP_L = (
    (  # L0
    (175347045.673,0.0,0.0),(3341656.456,4.66925680417,6283.0758499914),
    (34894.275,4.62610241759,12566.1516999828),(3417.571,2.82886579606,3.523118349),
    (3497.056,2.74411800971,5753.3848848968),(3135.896,3.62767041758,77713.7714681205),
    (2676.218,4.41808351397,7860.4193924392),(2342.687,6.13516237631,3930.2096962196),
    (1273.166,2.03709655772,529.6909650946),(1324.292,0.74246356352,11506.7697697936),
    (901.855,2.04505443513,26.2983197998),(1199.167,1.10962944315,1577.3435424478),
    (857.223,3.50849156957,398.1490034082),(779.786,1.17882652114,5223.6939198022),
    (990.25,5.23268129594,5884.9268465832),(753.141,2.53339053818,5507.5532386674),
    (505.264,4.58292563052,18849.2275499742),(492.379,4.20506639861,775.522611324),
    (356.655,2.91954116867,0.0673103028),(284.125,1.89869034186,796.2980068164),
    (242.81,0.34481140906,5486.777843175),(317.087,5.84901952218,11790.6290886588),
    (271.039,0.31488607649,10977.078804699),(206.16,4.80646606059,2544.3144198834),
    (205.385,1.86947813692,5573.1428014331),(202.261,2.45767795458,6069.7767545534),
    (126.184,1.0830263021,20.7753954924),(155.516,0.83306073807,213.299095438),
    (115.132,0.64544911683,0.9803210682),(102.851,0.63599846727,4694.0029547076),
    (101.724,4.26679821365,7.1135470008),(99.206,6.20992940258,2146.1654164752),
    (132.212,3.41118275555,2942.4634232916),(97.607,0.6810127227,155.4203994342),
    (85.128,1.29870743025,6275.9623029906),(74.651,1.75508916159,5088.6288397668),
    (84.711,3.67080093025,71430.69561812909),(73.547,4.67926565481,801.8209311238),
    (73.874,3.50319443167,3154.6870848956),(78.756,3.03698313141,12036.4607348882),
    (79.637,1.807913307,17260.1546546904),(56.963,2.78430398043,6286.5989683404),
    (61.148,1.81839811024,7084.8967811152),(69.627,0.83297596966,9437.762934887),
    (56.116,4.38694880779,14143.4952424306),(62.449,3.97763880587,8827.3902698748),
    (51.145,0.28306864501,5856.4776591154),(55.577,3.47006009062,6279.5527316424),
    (41.036,5.36817351402,8429.2412664666),(51.605,1.33282746983,1748.016413067),
    (51.992,0.18914945834,12139.5535091068),(49.0,0.48735065033,1194.4470102246),
    (39.2,6.16832995016,10447.3878396044),(35.566,1.77597314691,6812.766815086),
    (36.77,6.04133859347,10213.285546211),(36.596,2.56955238628,1059.3819301892),
    (33.291,0.59309499459,17789.845619785),(35.954,1.70876111898,2352.8661537718),
    (30.047,2.73975123935,1349.8674096588),(23.663,0.48473567763,8031.0922630584),
    (23.574,2.06527720049,3340.6124266998),(21.089,4.14825464101,951.7184062506),
    (24.738,0.21484762138,3.5904286518),(25.352,3.16470953405,4690.4798363586),
    (21.419,1.42563735525,16730.4636895958),(21.891,5.55594302562,553.5694028424),
    (17.481,4.56052900359,135.0650800354),(19.925,5.22208471269,12168.0026965746),
    (19.86,5.77470167653,6309.3741697912),(20.3,0.37133792946,283.8593188652),
    (14.421,4.19315332546,242.728603974),(16.225,5.98837722564,11769.8536931664),
    (15.077,4.19567181073,6256.7775301916),(18.888,5.38626880969,149854.4001348079),
    (14.346,3.72355084422,38.0276726358),(17.898,2.21490735647,13367.9726311066),
    (12.054,2.62229588349,955.5997416086),(11.287,0.17739328092,4164.311989613),
    (13.971,4.40138139996,6681.2248533996),(13.621,1.88934471407,7632.9432596502),
    (12.503,1.13052412208,5.5229243074),(10.498,5.35909518669,1592.5960136328),
    (9.803,0.99947478995,11371.7046897582),(9.22,4.57138609781,4292.3308329504),
    (10.327,6.19982566125,6438.4962494256),(12.003,1.003514567,632.7837393132),
    (10.827,0.32734520222,103.0927742186),(8.356,4.53902685948,25132.3033999656),
    (10.005,6.0291496328,5746.271337896),(8.409,3.29946744189,7234.794256242),
    (8.006,5.82145271907,28.4491874678),(10.523,0.93871805506,11926.2544136688),
    (7.686,3.12142363172,7238.6755916),(9.378,2.62414241032,5760.4984318976),
    (8.127,6.11228001785,4732.0306273434),(9.232,0.48343968736,522.5774180938),
    (9.802,5.24413991147,27511.4678735372),(7.871,0.99590177926,5643.1785636774),
    (8.123,6.2705301365,426.598190876),(9.048,5.33686335897,6386.16862421),
    (8.62,4.16538210888,7058.5984613154),(6.297,4.71724819317,6836.6452528338),
    (7.575,3.97382858911,11499.6562227928),(7.756,2.95729056763,23013.5395395872),
    (7.314,0.60652505806,11513.8833167944),(6.534,5.79072926033,18073.7049386502),
    (7.188,3.99831508699,74.7815985673),(7.346,4.38582365437,316.3918696566),
    (5.413,5.39199024641,419.4846438752),(5.127,2.36062848786,10973.55568635),
    (7.056,0.32258441903,263.0839233728),(6.625,3.66475158672,17298.1823273262),
    (4.938,5.73672165674,9917.6968745098),(5.547,2.45152597661,12352.8526045448),
    (4.471,2.06385999536,7079.3738568078),(4.348,4.4234217548,5216.5803728014),
    (4.488,3.6528503715,206.1855484372),(4.02,0.83995823171,20.3553193988),
    (5.188,4.06503864016,6208.2942514241),(5.307,0.38217636096,31441.6775697568),
    (4.497,3.27230796845,11015.1064773348),(4.132,0.92128915753,3738.761430108),
    (4.215,1.90601120623,245.8316462294),(3.701,5.03069397926,536.8045120954),
    (3.865,1.82634360607,11856.2186514245),(3.652,1.01838584934,16200.7727245012),
    (3.39,0.97785123922,8635.9420037632),(3.737,2.95380107829,3128.3887650958),
    (3.507,3.71291946325,6290.1893969922),(3.086,3.64646921512,10.6366653498),
    (3.397,1.10590684017,14712.317116458),(3.334,0.83684924911,6496.3749454294),
    (2.805,2.58504514144,14314.1681130498),(3.388,3.20185096055,5120.6011455836),
    (3.252,3.47859752062,6133.5126528568),(2.553,3.94869034189,1990.745017041),
    (2.621,3.85639359951,266.6070417218),(2.955,3.39692949667,9225.539273283),
    (2.395,1.16131956403,10984.1923516998),(3.161,1.32798718453,10873.9860304804),
    (2.361,4.27212906992,6040.3472460174),(2.343,3.576898605,10969.9652576982),
    (2.019,0.81393923319,170.6728706192),(2.003,0.38091017375,6172.869528772),
    (2.381,0.10581361289,7.046236698),(1.949,4.86892513469,36.0278666774),
    (1.924,5.5946054986,6282.0955289232),(1.949,1.07002512703,5230.807466803),
    (1.887,3.74365662683,23.8784377478),(1.883,1.90364058477,15.252471185),
    (1.816,3.68083868442,15110.4661198662),(1.701,4.4110589538,110.2063212194),
    (1.774,0.48747535361,1551.045222648),(1.596,3.98332956992,13916.0191096416),
    (1.664,4.41939715469,8662.240323563),(1.476,0.93271367331,2379.1644735716),
    (1.81,0.49112137707,1.4844727083),(1.346,1.51574702235,4136.9104335162),
    (1.528,5.61835711404,6127.6554505572),(1.431,4.51153808594,20426.571092422),
    (1.242,4.46665769933,17256.6315363414),(1.205,1.86912144659,4590.910180489),
    (1.192,2.74227166898,12569.6748183318),(1.39,5.42894648983,143571.32428481648),
    (1.473,1.70479245805,11712.9553182308),(1.362,2.61069503292,6062.6632075526),
    (1.148,6.0300180054,3634.6210245184),(1.198,5.15294130422,10177.2576795336),
    (1.266,0.11421493643,18422.62935909819),(1.411,1.09908857534,3496.032826134),
    (1.349,2.99805109633,17654.7805397496),(1.311,1.60942984879,5481.2549188676),
    (1.079,6.20304501787,3.2863574178),(1.181,1.20653776978,131.5419616864),
    (1.254,5.45103277798,6076.8903015542),(1.035,2.32142722747,7342.4577801806),
    (1.117,0.38838354256,949.1756089698),(1.171,3.39635049962,12562.6285816338),
    (1.121,0.72627490378,220.4126424388),(1.024,2.19378315386,11403.676995575),
    (1.096,6.17377835617,5436.9930152402),(1.068,4.64200173735,43232.3066584156),
    ),
    (  # L1
    (628331966747.491,0.0,0.0),(206058.863,2.67823455584,6283.0758499914),
    (4303.43,2.63512650414,12566.1516999828),(425.264,1.59046980729,3.523118349),
    (108.977,2.96618001993,1577.3435424478),(93.478,2.59212835365,18849.2275499742),
    (119.261,5.79557487799,26.2983197998),(72.122,1.13846158196,529.6909650946),
    (67.768,1.87472304791,398.1490034082),(67.327,4.40918235168,5507.5532386674),
    (59.027,2.8879703846,5223.6939198022),(55.976,2.17471680261,155.4203994342),
    (45.407,0.39803079805,796.2980068164),(36.369,0.46624739835,775.522611324),
    (28.958,2.64707383882,7.1135470008),(19.097,1.84628332577,5486.777843175),
    (20.844,5.34138275149,0.9803210682),(18.508,4.96855124577,213.299095438),
    (16.233,0.03216483047,2544.3144198834),(17.293,2.99116864949,6275.9623029906),
    (15.832,1.43049285325,2146.1654164752),(14.615,1.20532366323,10977.078804699),
    (11.877,3.25804815607,5088.6288397668),(11.514,2.07502418155,4694.0029547076),
    (9.721,4.23925472239,1349.8674096588),(9.969,1.30262991097,6286.5989683404),
    (9.452,2.69957062864,242.728603974),(12.461,2.83432285512,1748.016413067),
    (11.808,5.2737979048,1194.4470102246),(8.577,5.64475868067,951.7184062506),
    (10.641,0.76614199202,553.5694028424),(7.576,5.30062664886,2352.8661537718),
    (5.834,1.76649917904,1059.3819301892),(6.385,2.65033984967,9437.762934887),
    (5.223,5.66135767624,71430.69561812909),(5.305,0.90857521574,3154.6870848956),
    (6.101,4.66632584188,4690.4798363586),(4.33,0.24102555403,6812.766815086),
    (5.041,1.42490103709,6438.4962494256),(4.259,0.77355900599,10447.3878396044),
    (5.198,1.85353197345,801.8209311238),(3.744,2.00119516488,8031.0922630584),
    (3.558,2.42901552681,14143.4952424306),(3.372,3.86210700128,1592.5960136328),
    (3.374,0.88776219727,12036.4607348882),(3.175,3.18785710594,4705.7323075436),
    (3.221,0.61599835472,8429.2412664666),(4.132,5.23992859705,7084.8967811152),
    (2.97,6.07026318493,4292.3308329504),(2.9,2.32464208411,20.3553193988),
    (3.504,4.79975694359,6279.5527316424),(2.95,1.43108874817,5746.271337896),
    (2.697,4.80368225199,7234.794256242),(2.531,6.22290682655,6836.6452528338),
    (2.745,0.93466065396,5760.4984318976),(3.25,3.39954640038,7632.9432596502),
    (2.277,5.00277837672,17789.845619785),(2.075,3.95534978634,10213.285546211),
    (2.061,2.22411683077,5856.4776591154),(2.252,5.67166499885,11499.6562227928),
    (2.148,5.20184578235,11513.8833167944),(1.886,0.53198320577,3340.6124266998),
    (1.875,4.73511970207,83996.84731811189),(2.06,2.54987293999,25132.3033999656),
    (1.794,1.47435409831,4164.311989613),(1.778,3.02473091781,5.5229243074),
    (2.029,0.90960209983,6256.7775301916),(2.075,2.26767270157,522.5774180938),
    (1.772,3.02622802353,5753.3848848968),(1.569,6.12410242782,5216.5803728014),
    (1.59,4.63713748247,3.2863574178),(1.542,4.20004448567,13367.9726311066),
    (1.427,1.19088061711,3894.1818295422),(1.375,3.09301252193,135.0650800354),
    (1.359,4.24532506641,426.598190876),(1.34,5.76511818622,6040.3472460174),
    (1.284,3.08524663344,5643.1785636774),(1.25,3.07748157144,11926.2544136688),
    (1.551,3.07665451458,6681.2248533996),(1.268,2.09196018331,6290.1893969922),
    (1.144,3.24444699514,12168.0026965746),(1.248,3.44504937285,536.8045120954),
    (1.118,2.31829670425,16730.4636895958),(1.105,5.31966001019,23.8784377478),
    (1.051,3.75015946014,7860.4193924392),(1.025,2.44688534235,1990.745017041),
    (1.11,3.90096793825,11506.7697697936),
    ),
    (  # L2
    (52918.87,0.0,0.0),(8719.837,1.07209665242,6283.0758499914),
    (309.125,0.86728818832,12566.1516999828),(27.339,0.05297871691,3.523118349),
    (16.334,5.18826691036,26.2983197998),(15.752,3.6845788943,155.4203994342),
    (9.541,0.75742297675,18849.2275499742),(8.937,2.05705419118,77713.7714681205),
    (6.952,0.8267330541,775.522611324),(5.064,4.66284525271,1577.3435424478),
    (4.061,1.03057162962,7.1135470008),(3.463,5.14074632811,796.2980068164),
    (3.169,6.05291851171,5507.5532386674),(3.02,1.19246506441,242.728603974),
    (2.886,6.11652627155,529.6909650946),(3.81,3.4405080349,5573.1428014331),
    (2.714,0.30637881025,398.1490034082),(2.371,4.38118838167,5223.6939198022),
    (2.538,2.27992810679,553.5694028424),(2.079,3.75435330484,0.9803210682),
    (1.675,0.90216407959,951.7184062506),(1.534,5.75900462759,1349.8674096588),
    (1.224,2.97328088405,2146.1654164752),(1.449,4.3641591397,1748.016413067),
    (1.341,3.72061130861,1194.4470102246),(1.254,2.94846826628,6438.4962494256),
    (1.103,1.27104454479,161000.6857376741),(1.044,0.60409577691,3154.6870848956),
    ),
    (  # L3
    (289.226,5.84384198723,6283.0758499914),(34.955,0.0,0.0),
    (16.819,5.48766912348,12566.1516999828),(2.962,5.19577265202,155.4203994342),
    (1.288,4.72200252235,3.523118349),
    ),
    (  # L4
    (114.084,3.14159265359,0.0),(7.717,4.13446589358,6283.0758499914),
    ),
    (),  # L5
)

_VSOP_R = (
    ((100013988.799,0.0,0.0),(1670699.626,3.09846350771,6283.0758499914),
     (13956.023,3.0552460962,12566.1516999828),(3083.72,5.19846674381,77713.7714681205),
     (1628.461,1.17387749012,5753.3848848968),(1575.568,2.84685245825,7860.4193924392)),
    ((103018.608,1.10748969588,6283.0758499914),(1721.238,1.06442301418,12566.1516999828)),
    ((4359.385,5.78455133738,6283.0758499914),),
    (), (), (),
)

_NUT = (
    (0,0,0,0,1,-171996.0,-174.2),(-2,0,0,2,2,-13187.0,-1.6),(0,0,0,2,2,-2274.0,-0.2),
    (0,0,0,0,2,2062.0,0.2),(0,1,0,0,0,1426.0,-3.4),(0,0,1,0,0,712.0,0.1),
    (-2,1,0,2,2,-517.0,1.2),(0,0,0,2,1,-386.0,-0.4),(0,0,1,2,2,-301.0,0.0),
    (-2,-1,0,2,2,217.0,-0.5),(-2,0,1,0,0,-158.0,0.0),(-2,0,0,2,1,129.0,0.1),
    (0,0,-1,2,2,123.0,0.0),(2,0,0,0,0,63.0,0.0),(0,0,1,0,1,63.0,0.1),
    (2,0,-1,2,2,-59.0,0.0),(0,0,-1,0,1,-58.0,-0.1),(0,0,1,2,1,-51.0,0.0),
    (-2,0,2,0,0,48.0,0.0),(0,0,-2,2,1,46.0,0.0),(2,0,0,2,2,-38.0,0.0),
    (0,0,2,2,2,-31.0,0.0),(0,0,2,0,0,29.0,0.0),(-2,0,1,2,2,29.0,0.0),
    (0,0,0,2,0,26.0,0.0),(-2,0,0,2,0,-22.0,0.0),(0,0,-1,2,1,21.0,0.0),
    (0,2,0,0,0,17.0,-0.1),(2,0,-1,0,1,16.0,0.0),(-2,2,0,2,2,-16.0,0.1),
    (0,1,0,0,1,-15.0,0.0),(-2,0,1,0,1,-13.0,0.0),(0,-1,0,0,1,-12.0,0.0),
    (0,0,2,-2,0,11.0,0.0),(2,0,-1,2,1,-10.0,0.0),(2,0,1,2,2,-8.0,0.0),
    (0,1,0,2,2,7.0,0.0),(-2,1,1,0,0,-7.0,0.0),(0,-1,0,2,2,-7.0,0.0),
    (2,0,0,2,1,-7.0,0.0),(2,0,1,0,0,6.0,0.0),(-2,0,2,2,2,6.0,0.0),
    (-2,0,1,2,1,6.0,0.0),(2,0,-2,0,1,-6.0,0.0),(2,0,0,0,1,-6.0,0.0),
    (0,-1,1,0,0,5.0,0.0),(-2,-1,0,2,1,-5.0,0.0),(-2,0,0,0,1,-5.0,0.0),
    (0,0,2,2,1,-5.0,0.0),(-2,0,2,0,1,4.0,0.0),(-2,1,0,2,1,4.0,0.0),
    (0,0,1,-2,0,4.0,0.0),(-1,0,1,0,0,-4.0,0.0),(-2,1,0,0,0,-4.0,0.0),
    (1,0,0,0,0,-4.0,0.0),(0,0,1,2,0,3.0,0.0),(0,0,-2,2,2,-3.0,0.0),
    (-1,-1,1,0,0,-3.0,0.0),(0,1,1,0,0,-3.0,0.0),(0,-1,1,2,2,-3.0,0.0),
    (2,-1,-1,2,2,-3.0,0.0),(0,0,3,2,2,-3.0,0.0),(2,-1,0,2,2,-3.0,0.0),
)


def _floor(x):
    i = int(x)
    return i if i <= x else i - 1


def _fmod(x, y):
    return x - _floor(x / y) * y


def _sincos(x):
    q = _floor(x / (PI / 2.0) + 0.5)
    r = x - q * (PI / 2.0)
    r2 = r * r
    s = r * (1.0 + r2 * (-1.0 / 6.0 + r2 * (1.0 / 120.0 + r2 * (-1.0 / 5040.0 +
        r2 * (1.0 / 362880.0 + r2 * (-1.0 / 39916800.0 + r2 * (1.0 / 6227020800.0 +
        r2 * (-1.0 / 1307674368000.0 + r2 * (1.0 / 355687428096000.0 -
        r2 / 121645100408832000.0)))))))))
    c = 1.0 + r2 * (-1.0 / 2.0 + r2 * (1.0 / 24.0 + r2 * (-1.0 / 720.0 +
        r2 * (1.0 / 40320.0 + r2 * (-1.0 / 3628800.0 + r2 * (1.0 / 479001600.0 +
        r2 * (-1.0 / 87178291200.0 + r2 / 20922789888000.0)))))))
    q &= 3
    if q == 0: return s, c
    if q == 1: return c, -s
    if q == 2: return -s, -c
    return -c, s


def _sin(x): return _sincos(x)[0]
def _cos(x): return _sincos(x)[1]


def _julian_day(y, m, d):
    if m <= 2:
        y -= 1; m += 12
    a = _floor(y / 100.0)
    b = 2 - a + _floor(a / 4.0)
    return _floor(365.25 * (y + 4716)) + _floor(30.6001 * (m + 1)) + d + b - 1524.5


def _jd_to_ymd(jd):
    z = int(_floor(jd + 0.5))
    f = jd + 0.5 - z
    alpha = int((z - 1867216.25) / 36524.25)
    a = z + 1 + alpha - alpha // 4
    b = a + 1524
    c = int((b - 122.1) / 365.25)
    d_ = int(365.25 * c)
    e = int((b - d_) / 30.6001)
    day = b - d_ - int(30.6001 * e) + f
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    return year, month, day


def _delta_t(year):
    if year < 1800.0:
        u = (year - 1820.0) / 100.0; return -20.0 + 32.0 * u * u
    if year < 1860.0:
        t = year - 1800.0
        return (13.72 - 0.332447 * t + 0.0068612 * t ** 2 + 0.0041116 * t ** 3
                - 0.00037436 * t ** 4 + 0.0000121272 * t ** 5
                - 0.0000001699 * t ** 6 + 0.000000000875 * t ** 7)
    if year < 1900.0:
        t = year - 1860.0
        return (7.62 + 0.5737 * t - 0.251754 * t ** 2 + 0.01680668 * t ** 3
                - 0.0004473624 * t ** 4 + t ** 5 / 233174.0)
    if year < 1920.0:
        t = year - 1900.0
        return -2.79 + 1.494119 * t - 0.0598939 * t * t + 0.0061966 * t ** 3 - 0.000197 * t ** 4
    if year < 1941.0:
        t = year - 1920.0
        return 21.20 + 0.84493 * t - 0.076100 * t * t + 0.0020936 * t ** 3
    if year < 1961.0:
        t = year - 1950.0
        return 29.07 + 0.407 * t - t * t / 233.0 + t ** 3 / 2547.0
    if year < 1986.0:
        t = year - 1975.0
        return 45.45 + 1.067 * t - t * t / 260.0 - t ** 3 / 718.0
    if year < 2005.0:
        t = year - 2000.0
        return (63.86 + 0.3345 * t - 0.060374 * t ** 2 + 0.0017275 * t ** 3
                + 0.000651814 * t ** 4 + 0.00002373599 * t ** 5)
    if year < 2050.0:
        t = year - 2000.0
        return 62.92 + 0.32217 * t + 0.005589 * t * t
    if year < 2150.0:
        return -20.0 + 32.0 * ((year - 1820.0) / 100.0) ** 2 - 0.5628 * (2150.0 - year)
    u = (year - 1820.0) / 100.0; return -20.0 + 32.0 * u * u


def _vsop(levels, tau):
    tot = 0.0
    for terms in reversed(levels):
        s = 0.0
        for a, b, c in terms:
            s += a * _cos(b + c * tau)
        tot = tot * tau + s
    return tot * 1e-8


def _sun_apparent_longitude(jde):
    tau = (jde - AXIS_JD) / 365250.0
    T = tau * 10.0
    L = _vsop(_VSOP_L, tau)
    R = _vsop(_VSOP_R, tau)
    d = 297.85036 + T * (445267.111480 + T * (-0.0019142 + T / 189474.0))
    m = 357.52772 + T * (35999.050340 + T * (-0.0001603 - T / 300000.0))
    mp = 134.96298 + T * (477198.867398 + T * (0.0086972 + T / 56250.0))
    f = 93.27191 + T * (483202.017538 + T * (-0.0036825 + T / 327270.0))
    om = 125.04452 + T * (-1934.136261 + T * (0.0020708 + T / 450000.0))
    dpsi = 0.0
    for i0, i1, i2, i3, i4, c0, c1 in _NUT:
        dpsi += (c0 + c1 * T) * _sin((i0 * d + i1 * m + i2 * mp + i3 * f + i4 * om) * DEG)
    dpsi *= 1e-4
    lam = L + PI
    lam = lam / DEG + (-0.09033 + dpsi - 20.4898 / R) * ARCSEC
    return _fmod(lam, 360.0)


def _solar_term_jde(year, target_deg):
    jd = _julian_day(year, 1, 1.0) - 0.5
    T0 = (jd - AXIS_JD) / 36525.0
    lmean = 280.46646 + 36000.76983 * T0 + 0.0003032 * T0 * T0
    jd += _fmod(target_deg - lmean, 360.0) / 0.98564736
    for _ in range(30):
        lam = _sun_apparent_longitude(jd)
        diff = _fmod(lam - target_deg + 180.0, 360.0) - 180.0
        if abs(diff) < 1e-9:
            break
        jd -= diff / 0.98564736
    return jd


def _new_moon_jde(k):
    T = k / 1236.85
    T2 = T * T; T3 = T2 * T; T4 = T3 * T
    jde = (MOON_K0_JD + 29.530588861 * k + 0.00015437 * T2
           - 0.000000150 * T3 + 0.00000000073 * T4)
    E = 1.0 - 0.002516 * T - 0.0000074 * T2
    E2 = E * E
    M = 2.5534 + 29.10535670 * k - 0.0000014 * T2 - 0.00000011 * T3
    Mp = 201.5643 + 385.81693528 * k + 0.0107582 * T2 + 0.00001238 * T3 - 0.000000058 * T4
    F = 160.7108 + 390.67050284 * k - 0.0016118 * T2 - 0.00000227 * T3 + 0.000000011 * T4
    Om = 124.7746 - 1.56375588 * k + 0.0020672 * T2 + 0.00000215 * T3
    corr = (
        -0.40720 * _sin(Mp * DEG) + 0.17241 * E * _sin(M * DEG)
        + 0.01608 * _sin(2 * Mp * DEG) + 0.01039 * _sin(2 * F * DEG)
        + 0.00739 * E * _sin((Mp - M) * DEG) - 0.00514 * E * _sin((Mp + M) * DEG)
        + 0.00208 * E2 * _sin(2 * M * DEG) - 0.00111 * _sin((Mp - 2 * F) * DEG)
        - 0.00057 * _sin((Mp + 2 * F) * DEG) + 0.00056 * E * _sin((2 * Mp + M) * DEG)
        - 0.00042 * _sin(3 * Mp * DEG) + 0.00042 * E * _sin((M + 2 * F) * DEG)
        + 0.00038 * E * _sin((M - 2 * F) * DEG) - 0.00024 * E * _sin((2 * Mp - M) * DEG)
        - 0.00017 * _sin(Om * DEG) - 0.00007 * _sin((Mp + 2 * M) * DEG)
        + 0.00004 * _sin((2 * Mp - 2 * F) * DEG) + 0.00004 * _sin(3 * M * DEG)
        + 0.00003 * _sin((Mp + M - 2 * F) * DEG) + 0.00003 * _sin((2 * Mp + 2 * F) * DEG)
        - 0.00003 * _sin((Mp + M + 2 * F) * DEG) + 0.00003 * _sin((Mp - M + 2 * F) * DEG)
        - 0.00002 * _sin((Mp - M - 2 * F) * DEG) - 0.00002 * _sin((3 * Mp + M) * DEG)
        + 0.00002 * _sin(4 * Mp * DEG)
    )
    A = (
        299.77 + 0.107408 * k - 0.009173 * T2, 251.88 + 0.016321 * k,
        251.83 + 26.651886 * k, 349.42 + 36.412478 * k, 84.66 + 18.206239 * k,
        141.74 + 53.303771 * k, 207.14 + 2.453732 * k, 154.84 + 7.306860 * k,
        34.52 + 27.261239 * k, 207.19 + 0.121824 * k, 291.34 + 1.844379 * k,
        161.72 + 24.198154 * k, 239.56 + 25.513099 * k, 331.55 + 3.592518 * k,
    )
    ACOEF = (0.000325, 0.000165, 0.000164, 0.000126, 0.000110, 0.000062, 0.000060,
             0.000056, 0.000047, 0.000042, 0.000040, 0.000037, 0.000035, 0.000023)
    for ai, ci in zip(A, ACOEF):
        corr += ci * _sin(ai * DEG)
    return jde + corr


_BJ_LOCAL = 116.0 / 15.0 + 25.0 / 60.0 / 15.0
_STD_TZ = 8.0
_TZ_SWITCH_JD = 2425613.5
_HIST_MONTH_FIX = {-1159: 1}
_moon_cache = {}
_term_cache = {}
_sui_cache = {}
ZHONGQI = (0.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0, 210.0, 240.0, 270.0, 300.0, 330.0)


def _day_of(jde):
    year = 2000.0 + (jde - AXIS_JD) / 365.25
    dt_ = _delta_t(year)
    jd_ut = jde - dt_ / 86400.0
    tz = _STD_TZ if jd_ut >= _TZ_SWITCH_JD else _BJ_LOCAL
    return int(_floor(jd_ut + tz / 24.0 + 0.5))


def _month_start(k):
    if k not in _moon_cache:
        _moon_cache[k] = _day_of(_new_moon_jde(k)) + _HIST_MONTH_FIX.get(k, 0)
    return _moon_cache[k]


def _term_day(year, target_deg):
    key = (year, target_deg)
    if key not in _term_cache:
        _term_cache[key] = _day_of(_solar_term_jde(year, target_deg))
    return _term_cache[key]


def _month_index(day):
    k = int((day - 2451550) / 29.530588861)
    while _month_start(k + 1) <= day:
        k += 1
    while _month_start(k) > day:
        k -= 1
    return k


def _sui_info(ys):
    if ys in _sui_cache:
        return _sui_cache[ys]
    Zk = _month_index(_term_day(ys, 270.0))
    Zk2 = _month_index(_term_day(ys + 1, 270.0))
    count = Zk2 - Zk
    L = None
    if count == 13:
        for m in range(1, 13):
            idx = Zk + m
            a = _month_start(idx); b = _month_start(idx + 1)
            y = _jd_to_ymd(a - 0.5)[0]
            has = False
            for yy in (y - 1, y, y + 1):
                for tg in ZHONGQI:
                    d = _term_day(yy, tg)
                    if a <= d < b:
                        has = True; break
                if has: break
            if not has:
                L = m; break
    _sui_cache[ys] = (Zk, Zk2, count, L)
    return _sui_cache[ys]


def _lunar_raw(jdn):
    k = _month_index(jdn)
    a = _month_start(k); b = _month_start(k + 1)
    lday = jdn - a + 1
    y = _jd_to_ymd(a - 0.5)[0]
    ys = y if k >= _month_index(_term_day(y, 270.0)) else y - 1
    Zk, Zk2, count, L = _sui_info(ys)
    n = k - Zk
    if count == 12 or n < L:
        mnum = ((n + 10) % 12) + 1; leap = False
    elif n == L:
        mnum = ((L - 1 + 10) % 12) + 1; leap = True
    else:
        mnum = ((n - 1 + 10) % 12) + 1; leap = False
    zy = 3 if L == 1 else 2
    lyear = ys + (1 if n >= zy else 0)
    return lyear, mnum, lday, leap, b - a


def lunar_astro(y, m, d):
    if not (MIN_YEAR <= y <= MAX_YEAR):
        raise ValueError("支持范围 %d-%d" % (MIN_YEAR, MAX_YEAR))
    jdn = int(_julian_day(y, m, d) + 0.5)
    ly, lm, ld, leap, _ = _lunar_raw(jdn)
    return (ly, lm, ld, leap)


# =========================================================================
# 4. LUNAR_TABLE —— 查表版（1900-2100）
# =========================================================================
_YEAR = (
    0x1096D,0x004AE,0x00A57,0x0AA4D,0x00D26,0x00D95,0x08D55,0x0056A,
    0x009AD,0x0495D,0x004AE,0x0D49B,0x00A4D,0x00D25,0x0BAA5,0x00B54,
    0x00D6A,0x052DA,0x0095B,0x0E937,0x00497,0x00A4B,0x0B64B,0x006A5,
    0x006D4,0x095B5,0x002B6,0x00957,0x0492F,0x00497,0x0CC96,0x00D4A,
    0x00EA5,0x0ADA9,0x005AD,0x002B6,0x0726E,0x0092E,0x0F92D,0x00C95,
    0x00D4A,0x0DB4A,0x00B55,0x0056A,0x0955B,0x0025D,0x0092D,0x0592B,
    0x00A95,0x0F695,0x006CA,0x00B55,0x0AAB5,0x004DA,0x00A5B,0x06A57,
    0x0052B,0x1152A,0x00E95,0x006AA,0x0D5AA,0x00AB5,0x004B6,0x094AE,
    0x00A57,0x00526,0x07D26,0x00D95,0x0EB55,0x0056A,0x0096D,0x0A95D,
    0x004AD,0x00A4D,0x09A4D,0x00D25,0x11AA5,0x00B54,0x00B6A,0x0D2DA,
    0x0095B,0x0049B,0x09497,0x00A4B,0x1564B,0x006A5,0x006D4,0x0D5B4,
    0x00AB6,0x00957,0x0A92F,0x00497,0x0064B,0x06D4A,0x00EA5,0x10D65,
    0x005AC,0x00AB6,0x0B26D,0x0092E,0x00C96,0x09A95,0x00D4A,0x00DA5,
    0x04B55,0x0056A,0x0F55B,0x0025D,0x0092D,0x0B92B,0x00A95,0x00B4A,
    0x096AA,0x00AD5,0x12AB5,0x004BA,0x00A5B,0x0CA57,0x0052B,0x00A93,
    0x08E95,0x006AA,0x00AD5,0x049B5,0x004B6,0x0D4AE,0x00A4E,0x00D26,
    0x0BD26,0x00D53,0x005AA,0x06D6A,0x0096D,0x1695D,0x004AD,0x00A4D,
    0x0DA4B,0x00D25,0x00D52,0x0BB54,0x00B5A,0x0056D,0x0495B,0x0049B,
    0x0F497,0x00A4B,0x00AA5,0x0B6A5,0x006D2,0x00ADA,0x06AB6,0x00937,
    0x1092F,0x00497,0x0064B,0x0CD4A,0x00EA5,0x006AA,0x0956C,0x00AAE,
    0x0092E,0x0792E,0x00C96,0x0FA95,0x00D4A,0x00DA5,0x0AB55,0x0056A,
    0x00A6D,0x08A5D,0x0052D,0x1152B,0x00A95,0x00B4A,0x0D6AA,0x00AD5,
    0x0055A,0x094BA,0x00A5B,0x0052B,0x07527,0x00693,0x0EE53,0x006AA,
    0x00AD5,0x0A9B5,0x004B6,0x00A57,0x08A4E,0x00D16,0x11D26,0x00D52,
    0x00DAA,0x0CD6A,0x0056D,0x004AE,0x0949D,0x00A2D,0x00D15,0x05B25,
    0x00D52,
)
_TABLE_ANCHOR_JDN = 2415051  # 1900-01-31 = 农历 1900 年正月初一


def _table_year_info(y):
    if not (MIN_YEAR <= y <= MAX_YEAR):
        raise ValueError("农历年份超出数据范围 %d..%d: %r" % (MIN_YEAR, MAX_YEAR, y))
    return _YEAR[y - MIN_YEAR]


def table_leap_month(y):
    return _table_year_info(y) >> 13


def table_month_days(y, m, is_leap=False):
    info = _table_year_info(y)
    leap = info >> 13
    total = 13 if leap else 12
    if is_leap:
        if leap != m:
            raise ValueError("%d 年没有闰 %d 月" % (y, m))
        idx = leap + 1
    else:
        if not 1 <= m <= 12:
            raise ValueError("month out of range: %r" % (m,))
        idx = m + (1 if leap and m > leap else 0)
    return 30 if (info >> (total - idx)) & 1 else 29


def _table_months(y):
    leap = table_leap_month(y)
    out = []
    for m in range(1, 13):
        out.append((m, False, table_month_days(y, m)))
        if leap == m:
            out.append((m, True, table_month_days(y, m, True)))
    return out


def _table_days_of_year(y):
    return sum(d for _, _, d in _table_months(y))


_TABLE_OFFSET = []
_o = 0
for _y in range(MIN_YEAR, MAX_YEAR + 1):
    _TABLE_OFFSET.append(_o)
    _o += _table_days_of_year(_y)
_TABLE_TOTAL = _o


def _gregorian_to_jdn(y, m, d):
    if m == 2:
        n = 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28
    elif m in (4, 6, 9, 11):
        n = 30
    else:
        n = 31
    if not 1 <= d <= n:
        raise ValueError("day out of range: %r-%r-%r" % (y, m, d))
    a = (14 - m) // 12
    yy = y + 4800 - a
    mm = m + 12 * a - 3
    return d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - yy // 100 + yy // 400 - 32045


def _jdn_to_gregorian(jdn):
    a = jdn + 32044
    b = (4 * a + 3) // 146097
    c = a - 146097 * b // 4
    d = (4 * c + 3) // 1461
    e = c - 1461 * d // 4
    m = (5 * e + 2) // 153
    day = e - (153 * m + 2) // 5 + 1
    month = m + 3 - 12 * (m // 10)
    year = 100 * b + d - 4800 + m // 10
    return year, month, day


def lunar_table(y, m, d):
    jdn = _gregorian_to_jdn(y, m, d)
    offset = jdn - _TABLE_ANCHOR_JDN
    if offset < 0:
        raise ValueError("早于 1900-01-31")
    if offset >= _TABLE_TOTAL:
        raise ValueError("晚于 2101-01-28")
    lo, hi = 0, len(_TABLE_OFFSET) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _TABLE_OFFSET[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    ly = MIN_YEAR + lo
    offset -= _TABLE_OFFSET[lo]
    for mm, lp, n in _table_months(ly):
        if offset < n:
            return (ly, mm, offset + 1, lp)
        offset -= n
    raise AssertionError("unreachable")


# 5. TAIWAN_LUNAR —— taiwan-lunar-cal 等价实现（逐月遍历）
def _tw_year_months(year):
    info = _YEAR[year - MIN_YEAR]
    leap = info >> 13
    total = 13 if leap else 12
    months = []
    for m in range(1, 13):
        idx = m + (1 if leap and m > leap else 0)
        days = 30 if (info >> (total - idx)) & 1 else 29
        months.append((m, False, days))
        if leap == m:
            idx_after = m + 1
            days_leap = 30 if (info >> (total - idx_after)) & 1 else 29
            months.append((m, True, days_leap))
    return months


def taiwan_lunar_cal(y, m, d):
    jdn = _gregorian_to_jdn(y, m, d)
    offset = jdn - _TABLE_ANCHOR_JDN
    if offset < 0:
        raise ValueError("早于 1900-01-31（taiwan-lunar-cal 支持范围）")
    year = MIN_YEAR
    while year <= MAX_YEAR:
        months = _tw_year_months(year)
        year_days = sum(days for _, _, days in months)
        if offset < year_days:
            break
        offset -= year_days
        year += 1
    if year > MAX_YEAR:
        raise ValueError("超出 2100 年（taiwan-lunar-cal 支持范围）")
    for mnum, is_leap, days in _tw_year_months(year):
        if offset < days:
            return (year, mnum, offset + 1, is_leap)
        offset -= days
    raise AssertionError("unreachable")


# 6. 第三方适配器
def method_sxtwl(y, m, d):
    import sxtwl
    day = sxtwl.fromSolar(y, m, d)
    return (day.getLunarYear(), day.getLunarMonth(), day.getLunarDay(),
            bool(day.isLunarLeap()))


def method_lunarcal(y, m, d):
    from lunarcal import solar_to_lunar
    r = solar_to_lunar(y, m, d)
    if hasattr(r, "as_dict"):
        x = r.as_dict()
        return (x["lunar_year"], x["lunar_month"], x["lunar_day"],
                bool(x["is_leap"]))
    return (r.lunar_year, r.lunar_month, r.lunar_day, bool(r.is_leap))


def method_cnlunar(y, m, d):
    import cnlunar
    a = cnlunar.Lunar(datetime.datetime(y, m, d), godType='8char')
    leap = getattr(a, 'isLunarLeapMonth', None)
    if leap is None:
        leap = getattr(a, 'isLunarLeap', None)
    if leap is None:
        leap = False
    ly = getattr(a, 'lunarYear', None)
    lm = getattr(a, 'lunarMonth', None)
    ld = getattr(a, 'lunarDay', None)
    if ly is None or lm is None or ld is None:
        raise ValueError("cnlunar 字段名不匹配")
    return (int(ly), int(lm), int(ld), bool(leap))


ADAPTERS = {
    "lunar_astro":      lambda y, m, d: lunar_astro(y, m, d),
    "lunar_table":      lambda y, m, d: lunar_table(y, m, d),
    "taiwan_lunar_cal": lambda y, m, d: taiwan_lunar_cal(y, m, d),
    "sxtwl":            method_sxtwl,
    "lunarcal":         method_lunarcal,
    "cnlunar":          method_cnlunar,
}

LUNAR_METHODS = tuple(ADAPTERS.keys())


def check_available():
    avail = {}
    for name in ADAPTERS:
        if name in ("lunar_astro", "lunar_table", "taiwan_lunar_cal"):
            avail[name] = True
        elif name == "lunarcal":
            try:
                import lunarcal  # noqa
                avail[name] = True
            except ImportError:
                avail[name] = False
        else:
            avail[name] = importlib.util.find_spec(name) is not None
    return avail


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
    if mode == "full":
        cur = datetime.date(1900, 1, 31); end = datetime.date(2100, 12, 31)
        while cur <= end:
            yield cur
            cur += datetime.timedelta(days=1)
    elif mode == "monthly":
        for y in range(1900, 2101):
            for m in range(1, 13):
                yield datetime.date(y, m, 1)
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
                            yield datetime.date(gy, gm, gd) + datetime.timedelta(days=delta)
                    break
                offset += n
    else:  # sample
        for s in ((1900, 1, 31), (1900, 2, 1), (1900, 2, 28), (1984, 11, 23),
                  (2000, 1, 1), (2020, 5, 23), (2023, 1, 22), (2023, 3, 22),
                  (2023, 4, 19), (2024, 2, 10), (2025, 7, 25), (2033, 12, 22),
                  (2034, 2, 19), (2057, 9, 28), (2100, 12, 31)):
            yield datetime.date(*s)


def lunar_compare_and_write(dates, outdir, prefix, include_ok=False):
    avail = check_available()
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
                raw[name] = ADAPTERS[name](d.year, d.month, d.day)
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
    print("农历六方法自检")
    print("=" * 60)
    avail = check_available()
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
                v = ADAPTERS[name](y, m, d)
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
# 四柱参考实现（原 pillars_ref.py）
# ============================================================
@dataclass(frozen=True)
class PillarRecord:
    year: Optional[str] = None
    month: Optional[str] = None
    day: Optional[str] = None
    hour: Optional[str] = None
    backend: str = ""
    error: Optional[str] = None
    lunar_year: Optional[int] = None
    lunar_month: Optional[int] = None
    lunar_day: Optional[int] = None
    is_leap: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None


def _extract_lunar(ld):
    ly = getattr(ld, "year", None) or getattr(ld, "lunar_year", None)
    lm = getattr(ld, "month", None) or getattr(ld, "lunar_month", None)
    lday = getattr(ld, "day", None) or getattr(ld, "lunar_day", None)
    leap = False
    for name in ("is_leap", "is_leap_month", "leap", "isLeap", "isLunarLeap"):
        if hasattr(ld, name):
            leap = bool(getattr(ld, name))
            break
    return ly, lm, lday, leap


class PillarBackend(ABC):
    name: str = ""

    @abstractmethod
    def compute(self, dt: datetime.datetime) -> PillarRecord:
        ...


class LunarLiteBackend(PillarBackend):
    name = "lunar-lite"

    def __init__(self):
        from lunar_lite import four_pillars_from_solar_date, time_index
        self._fp = four_pillars_from_solar_date
        self._ti = time_index

    def compute(self, dt):
        try:
            p = self._fp(dt.date(), self._ti(dt.hour, dt.minute),
                         year_divide="normal", month_divide="normal")
            return PillarRecord(
                year=str(p.yearly), month=str(p.monthly),
                day=str(p.daily), hour=str(p.hourly),
                backend=self.name,
            )
        except Exception as e:
            return PillarRecord(backend=self.name,
                                error=f"{type(e).__name__}: {e}")


class CnlunarBackend(PillarBackend):
    name = "cnlunar"

    def __init__(self):
        import cnlunar
        self._cn = cnlunar

    def compute(self, dt):
        try:
            a = self._cn.Lunar(dt, godType="8char")
            return PillarRecord(
                year=a.year8Char, month=a.month8Char,
                day=a.day8Char, hour=a.twohour8Char,
                backend=self.name,
                is_leap=bool(a.isLunarLeapMonth),
            )
        except Exception as e:
            return PillarRecord(backend=self.name,
                                error=f"{type(e).__name__}: {e}")


class SxtwlBackend(PillarBackend):
    name = "sxtwl"

    def __init__(self):
        import sxtwl
        self._sxtwl = sxtwl

    def compute(self, dt):
        try:
            day = self._sxtwl.fromSolar(dt.year, dt.month, dt.day)
            gz = day.getDayGZ()
            tg_i, dz_i = int(gz.tg), int(gz.dz)
            day_gz = TIANGAN[tg_i] + DIZHI[dz_i]
            return PillarRecord(
                day=day_gz,
                backend=self.name,
                lunar_year=day.getLunarYear(),
                lunar_month=day.getLunarMonth(),
                lunar_day=day.getLunarDay(),
                is_leap=bool(day.isLunarLeap()),
            )
        except Exception as e:
            return PillarRecord(backend=self.name,
                                error=f"{type(e).__name__}: {e}")


class ScratchBackend(PillarBackend):
    name = "自实现"

    def __init__(self, day_offset: int, leap_switch_day: int):
        from lunar_lite import solar_to_lunar
        self._s2l = solar_to_lunar
        self._day_offset = day_offset
        self._leap_switch_day = leap_switch_day

    def compute(self, dt):
        try:
            ld = self._s2l(dt.date())
            ly, lm, lday, leap = _extract_lunar(ld)
            if ly is None or lm is None or lday is None:
                return PillarRecord(backend=self.name,
                                    error="无法解析 LunarDate 属性")
            year_gz = year_gz_from_lunar_year(ly)
            year_gan_idx = TIANGAN.index(year_gz[0])
            month_gz = month_gz_from_lunar(
                year_gan_idx, lm, leap, lday, self._leap_switch_day)
            day_gz = day_gz_from_datetime(dt, self._day_offset)
            day_gan_idx = TIANGAN.index(day_gz[0])
            hour_gz = hour_gz_from_day_gan(day_gan_idx, dt.hour)
            return PillarRecord(
                year=year_gz, month=month_gz,
                day=day_gz, hour=hour_gz,
                backend=self.name,
                lunar_year=ly, lunar_month=lm, lunar_day=lday,
                is_leap=leap,
            )
        except Exception as e:
            return PillarRecord(backend=self.name,
                                error=f"{type(e).__name__}: {e}")


_BACKENDS: dict = {}


def setup_backends(day_offset: int, leap_switch_day: int):
    global _BACKENDS
    _BACKENDS = {}
    for key, cls, args in (
        ("lunar-lite", LunarLiteBackend, ()),
        ("cnlunar", CnlunarBackend, ()),
        ("自实现", ScratchBackend, (day_offset, leap_switch_day)),
        ("sxtwl", SxtwlBackend, ()),
    ):
        try:
            _BACKENDS[key] = cls(*args)
        except Exception as e:
            print(f"[warn] {key} 不可用: {e}", file=sys.stderr)
    return list(_BACKENDS.keys())


def active_backends():
    return _BACKENDS


def compare_pillars(records: dict):
    diffs = []

    lunar_vals = {}
    for name in ("lunar-lite", "自实现"):
        r = records.get(name)
        if r and r.ok and r.month:
            lunar_vals[name] = r.month
    if len(lunar_vals) > 1 and len(set(lunar_vals.values())) > 1:
        diffs.append(("month", f"农历月口径内部不一致: {lunar_vals}", None))

    cn = records.get("cnlunar")
    if cn and cn.ok and cn.month:
        lunar_set = set(lunar_vals.values())
        if lunar_set and cn.month not in lunar_set:
            diffs.append((
                "month",
                f"cnlunar节气月={cn.month}; 农历月={lunar_vals}",
                DiffType.CNLUNAR_SOLAR_TERM,
            ))

    day_vals = {}
    for name in ("lunar-lite", "cnlunar", "自实现", "sxtwl"):
        r = records.get(name)
        if r and r.ok and r.day:
            day_vals[name] = r.day
    if len(day_vals) > 1 and len(set(day_vals.values())) > 1:
        diffs.append(("day", f"{day_vals}", None))

    for pname in ("year", "hour"):
        vals = {}
        for name in ("lunar-lite", "cnlunar", "自实现"):
            r = records.get(name)
            if r and r.ok:
                v = getattr(r, pname)
                if v:
                    vals[name] = v
        if len(vals) > 1 and len(set(vals.values())) > 1:
            diffs.append((pname, f"{vals}", None))

    return diffs


def classify_diff(dt, pillar, detail, cn_lunar_leap, override=None):
    if override is not None:
        return override
    if dt.hour == 23 and pillar in ("day", "hour"):
        return DiffType.WAN_ZI_SHI
    if pillar == "month" and cn_lunar_leap:
        return DiffType.LEAP_CHECKPOINT
    if pillar == "year":
        if dt.month == 1 or (dt.month == 2 and dt.day <= 20):
            return DiffType.YEAR_BOUNDARY
    if pillar in ("day", "hour"):
        return DiffType.SUSPECTED_ERROR
    return DiffType.UNKNOWN


PILLARS_ANCHORS = [
    (datetime.datetime(2024, 2, 10, 12, 0), "甲辰"),
    (datetime.datetime(2000, 1, 1, 12, 0), "戊午"),
    (datetime.datetime(1949, 10, 1, 12, 0), "甲子"),
]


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


def _pillars_record_row(dt, records, diffs):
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
    setup_backends(DEFAULT_DAY_OFFSET, DEFAULT_LEAP_SWITCH_DAY)
    backends = active_backends()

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
        raw = compare_pillars(records)
        diffs = [Diff("pillars", p, det, classify_diff(dt, p, det, cn_leap, ov))
                 for p, det, ov in raw]
        for d in diffs:
            (expected_counts if d.is_expected else non_expected_counts)[d.diff_type.value] += 1
            code_counts[_pillars_code(d)] += 1
        if include_ok or diffs:
            rows.append(_pillars_record_row(dt, records, diffs))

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
    setup_backends(DEFAULT_DAY_OFFSET, DEFAULT_LEAP_SWITCH_DAY)
    print("四柱四方自检")
    print("=" * 60)
    print("后端:", list(active_backends().keys()))
    all_ok = True
    for dt, expected in PILLARS_ANCHORS:
        parts = []
        for name, b in active_backends().items():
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
    for name, b in active_backends().items():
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
# jieqi 子命令
# ============================================================
def cmd_jieqi(args):
    print("jieqi 子命令（sxtwl 后端）")
    if args.self_test or args.mode == "self-test":
        known = {
            2024: [("立春", datetime.datetime(2024, 2, 4, 16, 27)),
                   ("春分", datetime.datetime(2024, 3, 20, 11, 6)),
                   ("夏至", datetime.datetime(2024, 6, 21, 4, 50)),
                   ("冬至", datetime.datetime(2024, 12, 21, 17, 20))],
        }
        ok = True
        for year, checks in known.items():
            for term, expected in checks:
                probe = expected + datetime.timedelta(seconds=60)
                name, term_dt, _ = find_prev_term(probe)
                diff_min = abs((term_dt - expected).total_seconds()) / 60
                mark = "OK" if diff_min < 2 else "FAIL"
                if diff_min >= 2:
                    ok = False
                print(f"  {year} {term}: "
                      f"实算={term_dt.strftime('%Y-%m-%d %H:%M:%S')} "
                      f"期望={expected.strftime('%H:%M')} "
                      f"差 {diff_min:.1f}分 {mark}")
        print(f"自检结果: {'PASS' if ok else 'FAIL'}")
        return
    print("用法: python3 crosscheck.py jieqi --self-test")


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
            print("  lunar:", {k: ('可用' if v else '缺失') for k, v in check_available().items()})
        except Exception as e:
            print("  lunar: 不可用", e)
        try:
            setup_backends(DEFAULT_DAY_OFFSET, DEFAULT_LEAP_SWITCH_DAY)
            print("  pillars:", list(active_backends().keys()))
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
