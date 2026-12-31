#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
crosscheck.py —— 多领域交叉验证统一框架（主文件）

核心计算（干支 / 节气 / 奇门排盘 / 农历参考实现 / 适配器）
位于 crosscheck_core.py（已冻结）。
本文件包含：差异类型、对比逻辑、扩展层、报告输出、CLI、自检。

领域:
  qimen   —— 奇门遁甲（拆补法；转宫层 + 真实 step 推导）
  lunar   —— 农历六方法交叉验证
  pillars —— 四柱干支四方交叉验证
  jieqi   —— 节气（sxtwl 后端）

用法:
  python3 crosscheck.py --list-backends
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
"""
from __future__ import annotations

import argparse
import csv
import datetime
import importlib.util
import json
import sys
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

from crosscheck_core import (
    TIANGAN, DIZHI, RING, RING_INDEX, STAR_HOME, GATE_HOME, GOD_ORDER,
    DEFAULT_DAY_OFFSET, DEFAULT_DAY_PILLAR_OFFSET, DEFAULT_LEAP_SWITCH_DAY,
    TERM_NAMES, YANG_JU, YIN_JU, XUN_SHOU, DI_PAN_SYMBOLS,
    GAN_WUXING, ZHI_WUXING, WX_SHENG, WX_KE, STAR_WUXING, DOOR_WUXING,
    PALACE_WUXING, ZHI_GONG, OPPOSITE, JIXING, RUMU_HOUR, MONTH_BRANCH_BY_TERM,
    gz_from_index, gz_to_index, day_gz_index, day_gz_from_datetime,
    hour_gz_index, hour_gz_from_day_gan,
    year_gz_from_lunar_year, month_gz_from_lunar,
    find_prev_term, outer, yuan_from_day, ding_ju, place_dipan, get_xun_shou,
    tiangan_to_symbol, _ring_step, derive_steps, rotate_by_formula,
    rotate_by_bubble, place_gods, _JIAZI60, _MA_BY_HOUR_ZHI, _xun_kong_and_horse,
    _build_plates, qimen_chart,
    ADAPTERS, LUNAR_METHODS, check_available,
    lunar_astro, lunar_table, taiwan_lunar_cal,
    method_sxtwl, method_lunarcal, method_cnlunar,
    table_leap_month, _TABLE_OFFSET, _TABLE_ANCHOR_JDN,
    _table_months, _jdn_to_gregorian,
)


# ============================================================
# 差异类型（统一枚举）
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
    WAN_ZI_SHI = "晚子时换日口径分歧（预期）"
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
# 奇门扩展层：暗干 / 旺相 / 刑墓 / 十干克应 / 格局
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

    # 门迫 = 门克宫。_wuxing_relation(target, me) 的 "财" 表示 me 克 target；
    # 这里门作 me、宫作 target，故传参为 (宫, 门)。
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


def qimen_chart_full(dt: datetime.datetime, day_offset: int = DEFAULT_DAY_OFFSET):
    """核心排盘 + 扩展层（暗干 / 旺相 / 刑墓 / 十干克应 / 格局）"""
    chart = qimen_chart(dt, day_offset)
    chart["extended"] = _qimen_extended(chart)
    return chart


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

    # ---- 晚子时级联判定 ----
    dt = datetime.datetime.fromisoformat(chart["datetime"])
    is_late_zi = (dt.hour == 23)
    xun_diff = bool(p.get("xun") and p["xun"] != i["xun_shou"][:2])
    late_zi_cascade = is_late_zi and xun_diff

    def classify(normal_type: DiffType) -> DiffType:
        return DiffType.WAN_ZI_SHI if late_zi_cascade else normal_type

    # ---- 定局 ----
    term = pj.get("jieqi")
    if term is not None and term != chart["term"]:
        diffs.append(Diff("qimen", "term", f"自实现={chart['term']} 旁证={term}",
                          classify(DiffType.QIMEN_DINGJU),
                          meta={"code": "QIMEN_DINGJU_TERM"}))
    yuan = pj.get("yuan")
    if yuan is not None:
        yuan = yuan if yuan.endswith("元") else yuan + "元"
        if yuan != i["yuan"]:
            diffs.append(Diff("qimen", "yuan", f"自实现={i['yuan']} 旁证={yuan}",
                              classify(DiffType.QIMEN_DINGJU),
                              meta={"code": "QIMEN_DINGJU_YUAN"}))
    dun = _DUN.get(pj.get("dun"), pj.get("dun"))
    if dun is not None and dun != i["dun"]:
        diffs.append(Diff("qimen", "dun", f"自实现={i['dun']} 旁证={dun}",
                          classify(DiffType.QIMEN_DINGJU),
                          meta={"code": "QIMEN_DINGJU_DUN"}))
    if pj.get("ju") is not None and int(pj["ju"]) != int(i["ju"]):
        diffs.append(Diff("qimen", "ju",
                          f"自实现={i['ju']} 旁证={pj['ju']}（双拆补）",
                          classify(DiffType.QIMEN_DINGJU),
                          meta={"code": "QIMEN_DINGJU_JU"}))
    mode = pj.get("mode")
    if mode and mode != "拆补":
        diffs.append(Diff("qimen", "peer_mode", f"旁证口径不是拆补: {mode}",
                          DiffType.UNKNOWN, meta={"code": "QIMEN_PEER_MODE"}))

    # ---- 旬首 ----
    if xun_diff:
        diffs.append(Diff("qimen", "xun_shou",
                          f"自实现={i['xun_shou'][:2]} 旁证={p['xun']}",
                          classify(DiffType.QIMEN_XUNSHOU),
                          meta={"code": "QIMEN_XUNSHOU"}))

    # ---- 值符值使（保留中五特殊分类）----
    xun_sym = i["xun_shou"][2] if len(i["xun_shou"]) > 2 else None
    raw_fu = i["dipan"].get(xun_sym) if xun_sym is not None else None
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
                              classify(DiffType.QIMEN_ZHIFU),
                              meta={"code": "QIMEN_ZHIFU_STAR",
                                    "raw_zhifu_palace": raw_fu}))
    zs = _norm_door(p.get("zhishi"))
    if zs and zs != i["zhishi_gate"]:
        diffs.append(Diff("qimen", "zhishi_gate",
                          f"自实现={i['zhishi_gate']} 旁证={zs}",
                          classify(DiffType.QIMEN_ZHIFU),
                          meta={"code": "QIMEN_ZHISHI_GATE"}))

    # ---- 落宫 ----
    if p.get("zhifu_gong") is not None and p["zhifu_gong"] != chart["zhifu_star_target"]:
        diffs.append(Diff("qimen", "zhifu_star_target",
                          f"自实现={chart['zhifu_star_target']} 旁证={p['zhifu_gong']}",
                          classify(DiffType.QIMEN_ZHIFU),
                          meta={"code": "QIMEN_ZHIFU_GONG"}))
    if p.get("zhishi_gong") is not None and p["zhishi_gong"] != i["zhishi_target"]:
        diffs.append(Diff("qimen", "zhishi_target",
                          f"自实现={i['zhishi_target']} 旁证={p['zhishi_gong']}",
                          classify(DiffType.QIMEN_ZHIFU),
                          meta={"code": "QIMEN_ZHISHI_GONG"}))

    # ---- 盘面 ----
    palaces = p.get("palaces", {})
    for g in RING:
        pv = palaces.get(g, {})
        pstar = pv.get("star")
        if pstar and pstar != chart["star_formula"].get(g):
            diffs.append(Diff("qimen", "stars",
                              f"宫{g}: 自实现={chart['star_formula'].get(g)} 旁证={pstar}",
                              classify(DiffType.QIMEN_ROTATION),
                              meta={"code": "QIMEN_PAN_STAR", "palace": g}))
        pdoor = _norm_door(pv.get("door"))
        if pdoor and pdoor != chart["gate_formula"].get(g):
            diffs.append(Diff("qimen", "gates",
                              f"宫{g}: 自实现={chart['gate_formula'].get(g)} 旁证={pdoor}",
                              classify(DiffType.QIMEN_ROTATION),
                              meta={"code": "QIMEN_PAN_GATE", "palace": g}))
        pgod = _norm_god(pv.get("shen"))
        if pgod and pgod != chart["gods"].get(g):
            diffs.append(Diff("qimen", "gods",
                              f"宫{g}: 自实现={chart['gods'].get(g)} 旁证={pgod}",
                              classify(DiffType.QIMEN_GOD),
                              meta={"code": "QIMEN_PAN_GOD", "palace": g}))

    # 晚子时级联兜底：若所有下游都被分类成 WAN_ZI_SHI 但缺显式条目
    if late_zi_cascade and not any(d.diff_type == DiffType.WAN_ZI_SHI for d in diffs):
        diffs.append(Diff("qimen", "late_zi",
                          f"晚子时换日口径分歧（旬首={i['xun_shou'][:2]} 旁证={p.get('xun')}）",
                          DiffType.WAN_ZI_SHI,
                          meta={"code": "QIMEN_WAN_ZI_SHI"}))

    return diffs


# ============================================================
# 奇门 CSV / 报告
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
# qimen 子命令
# ============================================================
def qimen_single(dt_str: str, args):
    dt = datetime.datetime.fromisoformat(dt_str)
    chart = qimen_chart_full(dt, args.day_offset)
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

    all_rows = []
    diff_rows = []
    total = 0
    diff_counter = Counter()
    code_counter = Counter()
    non_expected_rows = []
    center_by_ju = Counter()
    center_by_term = Counter()

    d = start
    while d <= end:
        dt = datetime.datetime(d.year, d.month, d.day, args.hour, 30)
        total += 1
        try:
            chart = qimen_chart_full(dt, args.day_offset)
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
            if df.diff_type == DiffType.QIMEN_CENTER:
                i = chart["info"]
                center_by_ju[f"{i['dun']}{i['ju']}局"] += 1
                center_by_term[chart["term"]] += 1
        has_non_expected = any(not df.is_expected for df in diffs)
        row = _qimen_row(chart, diffs)
        if diffs:
            diff_rows.append(row)
        if args.include_ok or diffs:
            all_rows.append(row)
        if has_non_expected:
            non_expected_rows.append((dt, diffs))
        d += datetime.timedelta(days=1)

    rows = all_rows if args.include_ok else diff_rows

    diff_total = sum(diff_counter.values())
    expected_types = {t.value for t in DiffType if t.is_expected}
    expected_diff_count = sum(
        v for k, v in diff_counter.items() if k in expected_types)
    unexpected_diff_count = diff_total - expected_diff_count
    diff_days_count = len(diff_rows)
    non_expected_days = len(non_expected_rows)
    expected_days = diff_days_count - non_expected_days
    rows_expected = total if args.include_ok else diff_days_count

    prefix = f"qimen_scan_{args.tag or f'h{args.hour:02d}'}"
    summary = {
        "start": str(start), "end": str(end),
        "hour": args.hour,
        "actual_sample_time": f"{args.hour:02d}:30",
        "total_days": total,
        "diff_counts": dict(diff_counter),
        "anomaly_code_counts": dict(code_counter),
        "diff_total": diff_total,
        "expected_diff_count": expected_diff_count,
        "unexpected_diff_count": unexpected_diff_count,
        "diff_days_count": diff_days_count,
        "expected_diff_days": expected_days,
        "non_expected_diff_days": non_expected_days,
        "rows_count": len(rows),
        "rows_expected_count": rows_expected,
        "rows_match": len(rows) == rows_expected,
        "include_ok": args.include_ok,
        "center_zhong5_by_ju": dict(center_by_ju),
        "center_zhong5_by_term": dict(center_by_term),
    }
    paths = write_report(Path(args.out), rows, summary, prefix=prefix)

    print(f"扫描完成：{total} 天 (每日 {args.hour:02d}:30)")
    print(f"报告行数：{len(rows)} (预期 {rows_expected})")
    if diff_counter:
        print(f"差异统计: {dict(diff_counter)}")
        print(f"预期差异 {expected_diff_count} 条 / 非预期 {unexpected_diff_count} 条")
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

    if rest and rest[0] == "batch-log":
        return qimen_batch_log_cmd(rest, args)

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
          "  qimen scan 2024-01-01 2024-12-31 [--hour N] [--include-ok]\n"
          "  qimen batch-log 2026 --out ./qimen_logs_2026",
          file=sys.stderr)
    sys.exit(1)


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
            offset = _TABLE_OFFSET[y - 1900]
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

    rows = []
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

    print(f"农历验证完成: {len(rows)} 个日期")
    if diff_counter:
        print(f"差异统计: {dict(diff_counter)}")
    else:
        print("差异统计: 无")
    return {"csv": csv_path, "summary": sum_path, "json": json_path}


def lunar_self_test(args):
    print("农历六方法自检")
    print("=" * 60)
    avail = check_available()
    for name in LUNAR_METHODS:
        mark = "可用" if avail.get(name) else "不可用"
        print(f"  {name:20s}: {mark}")

    anchors = [
        (datetime.date(2024, 2, 10), (2024, 1, 1, False)),
        (datetime.date(2025, 7, 25), (2025, 6, 1, True)),
        (datetime.date(2023, 3, 22), (2023, 2, 1, True)),
        (datetime.date(2000, 1, 1), (1999, 11, 25, False)),
    ]
    all_ok = True
    for date, expected in anchors:
        vals = {}
        for name in LUNAR_METHODS:
            if not avail.get(name):
                continue
            try:
                vals[name] = ADAPTERS[name](date.year, date.month, date.day)
            except Exception as e:
                vals[name] = ("ERROR", str(e))
        ok_vals = {k: v for k, v in vals.items() if _lunar_is_ok(v)}
        if not ok_vals:
            print(f"  {date}: 全部方法失败")
            all_ok = False
            continue
        cnt = Counter(ok_vals.values())
        consensus, n = cnt.most_common(1)[0]
        agree_all = len(cnt) == 1
        status = "一致" if agree_all else "多数一致"
        exp_str = _fmt_lunar(expected)
        ok = (consensus == expected)
        mark = " OK" if ok else " FAIL"
        print(f"  {date} 期望{exp_str} [{status} {n}/{len(ok_vals)}]:{mark}")
        line = "    " + "  ".join(f"{k}={_fmt_lunar(v)}" for k, v in vals.items())
        print(line)
        if not ok:
            all_ok = False

    print(f"自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def cmd_lunar(args):
    if args.self_test or args.mode == "self-test":
        return lunar_self_test(args)

    rest = args.rest or []
    if rest and rest[0] == "scan":
        if len(rest) < 3:
            print("用法: lunar scan START END", file=sys.stderr)
            sys.exit(1)
        start = datetime.date.fromisoformat(rest[1])
        end = datetime.date.fromisoformat(rest[2])
        dates = []
        cur = start
        while cur <= end:
            dates.append(cur)
            cur += datetime.timedelta(days=1)
        prefix = f"lunar_scan_{args.tag or start.strftime('%Y%m%d')}"
        return lunar_compare_and_write(dates, Path(args.out), prefix, args.include_ok)

    if args.mode:
        dates = list(_lunar_gen_dates(args.mode))
        prefix = f"lunar_{args.tag or args.mode}"
        return lunar_compare_and_write(dates, Path(args.out), prefix, args.include_ok)

    print("用法:\n"
          "  lunar --self-test\n"
          "  lunar scan START END\n"
          "  lunar --mode full|monthly|leap|sample [--include-ok]",
          file=sys.stderr)
    sys.exit(1)


# ============================================================
# pillars 子命令：四柱干支四方交叉验证
# ============================================================
def _pillars_lunar_lite(dt: datetime.datetime):
    from lunar_python import Solar
    l = Solar.fromYmdHms(dt.year, dt.month, dt.day, dt.hour, dt.minute, 0).getLunar()
    return (l.getYearInGanZhiExact(), l.getMonthInGanZhiExact(),
            l.getDayInGanZhiExact(), l.getTimeInGanZhi())


def _pillars_cnlunar(dt: datetime.datetime):
    import cnlunar
    a = cnlunar.Lunar(dt, godType='8char')
    return (getattr(a, 'year8Char', None),
            getattr(a, 'month8Char', None),
            getattr(a, 'day8Char', None),
            getattr(a, 'twohour8Char', None))


def _pillars_self_impl(dt: datetime.datetime):
    ly, lm, ld, leap = lunar_table(dt.year, dt.month, dt.day)
    year_gz = year_gz_from_lunar_year(ly)
    year_gan_idx = gz_to_index(year_gz) % 10
    month_gz = month_gz_from_lunar(year_gan_idx, lm, leap, ld, DEFAULT_LEAP_SWITCH_DAY)
    day_idx = day_gz_index(dt, DEFAULT_DAY_PILLAR_OFFSET)
    day_gz = gz_from_index(day_idx)
    hour_gz = hour_gz_from_day_gan(day_idx % 10, dt.hour)
    return (year_gz, month_gz, day_gz, hour_gz)


def _pillars_sxtwl(dt: datetime.datetime):
    import sxtwl
    d = sxtwl.fromSolar(dt.year, dt.month, dt.day)
    yg = d.getYearGZ()
    mg = d.getMonthGZ()
    dg = d.getDayGZ()
    return (TIANGAN[yg.tg] + DIZHI[yg.dz],
            TIANGAN[mg.tg] + DIZHI[mg.dz],
            TIANGAN[dg.tg] + DIZHI[dg.dz],
            None)


PILLARS_BACKENDS = [
    ("lunar-lite", _pillars_lunar_lite),
    ("cnlunar", _pillars_cnlunar),
    ("自实现", _pillars_self_impl),
    ("sxtwl", _pillars_sxtwl),
]


def pillars_self_test(args):
    print("四柱四方自检")
    print("=" * 60)
    print(f"后端: {[name for name, _ in PILLARS_BACKENDS]}")
    anchors = [
        (datetime.date(2024, 2, 10), "甲辰"),
        (datetime.date(2000, 1, 1), "戊午"),
        (datetime.date(1949, 10, 1), "甲子"),
    ]
    all_ok = True
    for date, expected in anchors:
        dt = datetime.datetime(date.year, date.month, date.day, 12, 0)
        results = {}
        for name, fn in PILLARS_BACKENDS:
            try:
                results[name] = fn(dt)
            except Exception as e:
                results[name] = ("ERROR", str(e))
        line = f"  {date}: 期望{expected}"
        parts = []
        ok = True
        for name, _ in PILLARS_BACKENDS:
            v = results[name]
            day_gz = v[2] if isinstance(v, tuple) and len(v) >= 4 else None
            parts.append(f"{name}={day_gz}")
            if day_gz != expected:
                ok = False
        line += "  " + " ".join(parts)
        print(line)
        if not ok:
            all_ok = False

    dt = datetime.datetime(2024, 2, 10, 23, 30)
    print(f"  晚子时 {dt.isoformat()}:")
    late_vals = {}
    for name, fn in PILLARS_BACKENDS:
        try:
            v = fn(dt)
            late_vals[name] = v
            print(f"    {name:10s}: day={v[2]} hour={v[3]}")
        except Exception as e:
            print(f"    {name:10s}: ERROR {e}")
    if late_vals:
        day_caliber = {k: v[2] for k, v in late_vals.items()}
        hour_caliber = {k: v[3] for k, v in late_vals.items() if v[3]}
        print(f"    晚子时日柱口径: {day_caliber}")
        print(f"    晚子时时柱口径: {hour_caliber}")
        print("    注：晚子时换日口径为『预期差异』，不计入 FAIL。"
              "如需统一口径请查看 _pillars_self_impl / _pillars_lunar_lite。")

    print(f"自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def pillars_single(dt_str: str, args):
    dt = datetime.datetime.fromisoformat(dt_str)
    print(f"时间: {dt.isoformat()}")
    results = {}
    for name, fn in PILLARS_BACKENDS:
        try:
            results[name] = fn(dt)
        except Exception as e:
            results[name] = ("ERROR", str(e))
    for name, _ in PILLARS_BACKENDS:
        v = results[name]
        if isinstance(v, tuple) and len(v) >= 4:
            print(f"  {name:10s}: 年={v[0]} 月={v[1]} 日={v[2]} 时={v[3]}")
        else:
            print(f"  {name:10s}: {v}")


def _pillars_analyze(dt, results):
    """分析四方差异。返回 [(field, detail, DiffType), ...]"""
    diffs = []
    late_zi = (dt.hour == 23)

    # 日柱
    days = {k: v[2] for k, v in results.items()
            if isinstance(v, tuple) and len(v) >= 4 and v[2]}
    if len(set(days.values())) > 1:
        if late_zi:
            # 晚子时：换日 vs 不换日口径
            diffs.append(("day_gz",
                          f"晚子时换日口径分歧: {days}",
                          DiffType.WAN_ZI_SHI))
        else:
            diffs.append(("day_gz", f"日柱不一致: {days}", DiffType.UNKNOWN))

    # 时柱：仅晚子时判定分歧
    if late_zi:
        hours = {k: v[3] for k, v in results.items()
                 if isinstance(v, tuple) and len(v) >= 4 and v[3]}
        if len(set(hours.values())) > 1:
            diffs.append(("hour_gz",
                          f"晚子时时柱口径分歧: {hours}",
                          DiffType.WAN_ZI_SHI))

    # 年柱
    years = {k: v[0] for k, v in results.items()
             if isinstance(v, tuple) and len(v) >= 4 and v[0]}
    if len(set(years.values())) > 1:
        diffs.append(("year_gz", f"年柱口径分歧: {years}", DiffType.YEAR_BOUNDARY))

    # 月柱
    months = {k: v[1] for k, v in results.items()
              if isinstance(v, tuple) and len(v) >= 4 and v[1]}
    if len(set(months.values())) > 1:
        diffs.append(("month_gz", f"月柱口径分歧: {months}", DiffType.CNLUNAR_SOLAR_TERM))

    return diffs


PILLARS_CSV_FIELDS = [
    "datetime", "year_gz", "month_gz", "day_gz", "hour_gz",
    "diff_count", "diffs", "anomaly_codes",
    "has_expected_diff", "has_non_expected_diff",
]


def _pillars_get(results, idx):
    v = results.get("自实现")
    if isinstance(v, (tuple, list)) and len(v) > idx:
        return v[idx]
    return None


def _pillars_row(dt, results, diffs):
    return {
        "datetime": dt.isoformat(),
        "year_gz": _pillars_get(results, 0),
        "month_gz": _pillars_get(results, 1),
        "day_gz": _pillars_get(results, 2),
        "hour_gz": _pillars_get(results, 3),
        "diff_count": len(diffs),
        "diffs": ";".join(f"{f}:{t.value}" for f, _, t in diffs),
        "anomaly_codes": ";".join(f"{f}:{t.name}" for f, _, t in diffs),
        "has_expected_diff": any(t.is_expected for _, _, t in diffs),
        "has_non_expected_diff": any(not t.is_expected for _, _, t in diffs),
    }


def pillars_scan(start_str: str, end_str: str, args):
    start = datetime.date.fromisoformat(start_str)
    end = datetime.date.fromisoformat(end_str)

    all_rows = []
    diff_rows = []
    total = 0
    diff_counter = Counter()
    non_expected = []
    d = start
    while d <= end:
        dt = datetime.datetime(d.year, d.month, d.day, args.hour, 30)
        total += 1
        results = {}
        for name, fn in PILLARS_BACKENDS:
            try:
                results[name] = fn(dt)
            except Exception as e:
                results[name] = ("ERROR", str(e))
        diffs = _pillars_analyze(dt, results)
        for field, detail, dtype in diffs:
            diff_counter[dtype.value] += 1
        has_non_expected = any(not t.is_expected for _, _, t in diffs)
        row = _pillars_row(dt, results, diffs)
        if diffs:
            diff_rows.append(row)
        if args.include_ok or diffs:
            all_rows.append(row)
        if has_non_expected:
            non_expected.append((dt, diffs))
        d += datetime.timedelta(days=1)

    rows = all_rows if args.include_ok else diff_rows

    diff_total = sum(diff_counter.values())
    expected_types = {t.value for t in DiffType if t.is_expected}
    expected_diff_count = sum(
        v for k, v in diff_counter.items() if k in expected_types)
    unexpected_diff_count = diff_total - expected_diff_count
    diff_days_count = len(diff_rows)
    non_expected_days = len(non_expected)
    expected_days = diff_days_count - non_expected_days
    rows_expected = total if args.include_ok else diff_days_count

    prefix = f"pillars_scan_{args.tag or f'h{args.hour:02d}'}"
    summary = {
        "start": str(start), "end": str(end),
        "hour": args.hour,
        "actual_sample_time": f"{args.hour:02d}:30",
        "total_days": total,
        "diff_counts": dict(diff_counter),
        "diff_total": diff_total,
        "expected_diff_count": expected_diff_count,
        "unexpected_diff_count": unexpected_diff_count,
        "diff_days_count": diff_days_count,
        "expected_diff_days": expected_days,
        "non_expected_diff_days": non_expected_days,
        "rows_count": len(rows),
        "rows_expected_count": rows_expected,
        "rows_match": len(rows) == rows_expected,
        "include_ok": args.include_ok,
    }
    paths = write_report(Path(args.out), rows, summary,
                         prefix=prefix, fields=PILLARS_CSV_FIELDS)

    print(f"扫描完成：{total} 天 (每日 {args.hour:02d}:30)")
    print(f"报告行数：{len(rows)} (预期 {rows_expected})")
    if diff_counter:
        print(f"差异统计: {dict(diff_counter)}")
        print(f"预期差异 {expected_diff_count} 条 / 非预期 {unexpected_diff_count} 条")
    else:
        print("差异统计: 无")
    if non_expected:
        print(f"非预期差异 {len(non_expected)} 天：")
        for dt, diffs in non_expected[:10]:
            print(f"  {dt.date()}: {[f'{f}:{t.value}' for f, _, t in diffs]}")
    else:
        print("非预期差异: 0")
    for k, v in paths.items():
        print(f"  {k}: {v}")


def cmd_pillars(args):
    if args.self_test or args.mode == "self-test":
        return pillars_self_test(args)

    rest = args.rest or []
    if rest and rest[0] == "scan":
        if len(rest) < 3:
            print("用法: pillars scan START END [--hour N]", file=sys.stderr)
            sys.exit(1)
        return pillars_scan(rest[1], rest[2], args)
    if len(rest) == 1:
        return pillars_single(rest[0], args)

    print("用法:\n"
          "  pillars --self-test\n"
          "  pillars 2024-02-10T23:30\n"
          "  pillars scan START END [--hour N]",
          file=sys.stderr)
    sys.exit(1)


# ============================================================
# jieqi 子命令
# ============================================================
def _term_time_sxtwl(year: int, term_index: int):
    """返回 year 年 TERM_NAMES[term_index] 的 datetime（sxtwl）"""
    import sxtwl
    jq = (term_index + 1) % 24
    d = datetime.date(year, 1, 1)
    for _ in range(400):
        if d.year != year:
            break
        day = sxtwl.fromSolar(d.year, d.month, d.day)
        if day.hasJieQi():
            j = day.getJieQi()
            if j == jq:
                jd = day.getJieQiJD()
                t = sxtwl.JD2DD(jd)
                return datetime.datetime(t.Y, t.M, t.D,
                                         int(t.h), int(t.m), int(t.s))
        d += datetime.timedelta(days=1)
    return None


def jieqi_self_test(args):
    print("jieqi 子命令（sxtwl 后端）")
    expected = [
        (2024, "立春", datetime.datetime(2024, 2, 4, 16, 27, 0)),
        (2024, "春分", datetime.datetime(2024, 3, 20, 11, 6, 0)),
        (2024, "夏至", datetime.datetime(2024, 6, 21, 4, 50, 0)),
        (2024, "冬至", datetime.datetime(2024, 12, 21, 17, 20, 0)),
    ]
    all_ok = True
    for year, term, exp in expected:
        idx = TERM_NAMES.index(term)
        actual = _term_time_sxtwl(year, idx)
        if actual is None:
            print(f"  {year} {term}: 未找到")
            all_ok = False
            continue
        diff_min = abs((actual - exp).total_seconds()) / 60
        ok = diff_min < 1.0
        mark = "OK" if ok else "FAIL"
        print(f"  {year} {term}: 实算={actual.strftime('%Y-%m-%d %H:%M:%S')} "
              f"期望={exp.strftime('%H:%M')} 差 {diff_min:.1f}分 {mark}")
        if not ok:
            all_ok = False
    print(f"自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def cmd_jieqi(args):
    if args.self_test or args.mode == "self-test":
        return jieqi_self_test(args)
    print("用法: jieqi --self-test", file=sys.stderr)
    sys.exit(1)


# ============================================================
# --list-backends
# ============================================================
def cmd_list_backends(args):
    print("领域: qimen, jieqi, pillars, lunar")
    sxtwl_ok = importlib.util.find_spec("sxtwl") is not None
    print(f"  sxtwl: {'可用' if sxtwl_ok else '不可用'}")
    try:
        import tianzhi_core  # noqa
        print("  tianzhi-core: 可用（奇门旁证，拆补法）")
    except ImportError:
        print("  tianzhi-core: 不可用")
    avail = check_available()
    lunar_dict = {k: ("可用" if v else "不可用") for k, v in avail.items()}
    print(f"  lunar: {lunar_dict}")
    print(f"  pillars: {[name for name, _ in PILLARS_BACKENDS]}")
    return 0


# ============================================================
# main
# ============================================================
def main():
    parser = argparse.ArgumentParser(
        prog="crosscheck.py",
        description="多领域交叉验证统一框架（核心见 crosscheck_core.py）",
    )
    parser.add_argument("domain", nargs="?", default=None,
                        choices=["qimen", "lunar", "pillars", "jieqi"])
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--self-test", action="store_true", dest="self_test")
    parser.add_argument("--mode", default=None)
    parser.add_argument("--hour", type=int, default=12)
    parser.add_argument("--include-ok", action="store_true")
    parser.add_argument("--day-offset", type=int, default=DEFAULT_DAY_OFFSET)
    parser.add_argument("--out", default=".")
    parser.add_argument("--tag", default=None)
    parser.add_argument("--list-backends", action="store_true")

    args = parser.parse_args()

    if not (0 <= args.hour <= 23):
        print(f"[error] --hour 必须在 0-23 范围内: {args.hour}",
              file=sys.stderr)
        sys.exit(2)

    if args.list_backends:
        return cmd_list_backends(args)
    if args.domain == "qimen":
        return cmd_qimen(args)
    if args.domain == "lunar":
        return cmd_lunar(args)
    if args.domain == "pillars":
        return cmd_pillars(args)
    if args.domain == "jieqi":
        return cmd_jieqi(args)

    parser.print_help()
    return 1


# ============================================================
# qimen batch-log：11+ 章节完整日志 + 紧凑九宫格 · 全年每日13点 · 按月 12 文件
# 依赖：crosscheck_core（冻结）+ qimen_data/qimen_keying100.json
#       + format_qimen.format_qimen_chart（可选，用于追加紧凑九宫格）
# ============================================================

try:
    from format_qimen import format_qimen_chart as _bl_compact_chart
except Exception:
    _bl_compact_chart = None

GONG_NAMES_FULL = {
    1: "坎一", 2: "坤二", 3: "震三", 4: "巽四", 5: "中五",
    6: "乾六", 7: "兑七", 8: "艮八", 9: "离九",
}

_BL_STAR_SHORT = {
    "天蓬": "蓬", "天任": "任", "天冲": "冲", "天辅": "辅",
    "天英": "英", "天芮": "芮", "天柱": "柱", "天心": "心", "天禽": "禽",
}


def _bl_dw(text) -> int:
    w = 0
    for ch in str(text):
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f":
            w += 2
        else:
            w += 1
    return w


def _bl_pad(s, w: int) -> str:
    s = str(s)
    cur = _bl_dw(s)
    if cur >= w:
        return s
    left = (w - cur) // 2
    right = w - cur - left
    return " " * left + s + " " * right


def _bl_fmt_layer(data: dict, cw: int = 24) -> str:
    layout = [[4, 9, 2], [3, 5, 7], [8, 1, 6]]
    labels = [["巽四", "离九", "坤二"], ["震三", "中五", "兑七"], ["艮八", "坎一", "乾六"]]
    sep = "├" + "┼".join(["─" * cw for _ in range(3)]) + "┤"
    lines = []
    for row in range(3):
        lines.append("│" + "│".join([_bl_pad(labels[row][i], cw) for i in range(3)]) + "│")
        lines.append(sep)
        cells = [_bl_pad(data.get(layout[row][col], ""), cw) for col in range(3)]
        lines.append("│" + "│".join(cells) + "│")
        if row < 2:
            lines.append(sep)
    lines.append("└" + "┴".join(["─" * cw for _ in range(3)]) + "┘")
    return "\n".join(lines)


def _bl_star_str(palace: dict) -> str:
    stars = palace.get("stars") or []
    if not stars:
        return ""
    return "+".join(_BL_STAR_SHORT.get(s, s) for s in stars)


def _bl_fmt_combined(chart: dict, kong: set, ma, zf: int, zs: int, cw: int = 24) -> str:
    layout = [[4, 9, 2], [3, 5, 7], [8, 1, 6]]
    labels = [["巽四", "离九", "坤二"], ["震三", "中五", "兑七"], ["艮八", "坎一", "乾六"]]
    palaces = chart["palaces"]
    lines = ["-" * (3 * cw + 4)]
    cell_data = {}
    for g in range(1, 10):
        if g == 5:
            cell_data[g] = [_bl_pad("中五", cw), _bl_pad("天禽", cw),
                            _bl_pad("", cw), _bl_pad("", cw), _bl_pad("", cw)]
            continue
        p = palaces[g]
        shen = p.get("shen") or ""
        marks = []
        if g in kong:
            marks.append("空")
        if ma and g == ma:
            marks.append("马")
        if g == zf and g == zs:
            marks.append("[值符值使]")
        elif g == zf:
            marks.append("[值符]")
        elif g == zs:
            marks.append("[值使]")
        if marks:
            shen = (shen + " | " + " | ".join(marks)) if shen else " | ".join(marks)
        cell_data[g] = [
            _bl_pad(shen, cw),
            _bl_pad(_bl_star_str(p), cw),
            _bl_pad(p.get("door") or "", cw),
            _bl_pad("+".join(p.get("tian") or []), cw),
            _bl_pad("+".join(p.get("di") or []), cw),
        ]
    sep = "├" + "┼".join(["─" * cw for _ in range(3)]) + "┤"
    for row in range(3):
        lines.append("│" + "│".join([_bl_pad(labels[row][i], cw) for i in range(3)]) + "│")
        lines.append(sep)
        for li in range(5):
            cells = [_bl_pad(cell_data[layout[row][col]][li], cw) for col in range(3)]
            lines.append("│" + "│".join(cells) + "│")
        if row < 2:
            lines.append(sep)
    lines.append("└" + "┴".join(["─" * cw for _ in range(3)]) + "┘")
    return "\n".join(lines)


def _bl_kong_from_gz(gz: str):
    idx = _JIAZI60.index(gz)
    start = (idx // 10) * 10
    xun_gz = _JIAZI60[start]
    sz = start % 12
    kong_zhi = DIZHI[(sz + 10) % 12] + DIZHI[(sz + 11) % 12]
    gongs = []
    for z in kong_zhi:
        g = ZHI_GONG[z]
        if g not in gongs:
            gongs.append(g)
    extra = []
    if 5 in gongs:
        gongs.remove(5)
        if 2 not in gongs:
            extra.append(2)
    return xun_gz, kong_zhi, gongs + extra, extra


def _bl_load_keying100() -> dict:
    p = Path(__file__).resolve().parent / "qimen_data" / "qimen_keying100.json"
    return json.loads(p.read_text(encoding="utf-8"))["items"]


def _bl_keying100_lines(chart: dict, keying100: dict) -> list:
    zfy = chart["info"]["xun_shou"][2]
    zfg = chart["zhifu_star_target"]
    palaces = chart["palaces"]
    lines = []
    for g in RING:
        p = palaces[g]
        ts = [m["stem"] for m in p.get("tian_meta", [])]
        ds = [m["stem"] for m in p.get("di_meta", [])]
        for top in ts:
            for bot in ds:
                keys = [f"{top}_{bot}"]
                if top == zfy:
                    keys.append(f"甲_{bot}")
                if bot == zfy:
                    keys.append(f"{top}_甲")
                seen = set()
                for k in keys:
                    e = keying100.get(k)
                    if not e or e["name"] in seen:
                        continue
                    seen.add(e["name"])
                    text = f"  {GONG_NAMES_FULL[g]}：{top}+{bot} → {e['name']}（{e['verdict']}，{e['text']}）"
                    if g == zfg:
                        ovs = []
                        for ov in e.get("overlays", []):
                            c = ov.get("when")
                            ok = (
                                (c == "tian_is_zhifu_yi" and top == zfy) or
                                (c == "di_is_zhifu_yi" and bot == zfy) or
                                (c == "tian_eq_di_eq_zhifu_yi" and top == bot == zfy)
                            )
                            if ok:
                                ovs.append(ov)
                        if ovs:
                            for ov in ovs:
                                text += f" · {ov['label']}（{ov['verdict']}，{ov['text']}）"
                            text += f" 【值符宫·叠加×{len(ovs)}】"
                    lines.append(text)
    return lines or ["  ✅ 无十干克应命中。"]


def _bl_validate(chart: dict, keying100: dict):
    sf, sb = chart["star_formula"], chart["star_bubble"]
    gf, gb = chart["gate_formula"], chart["gate_bubble"]
    gods = chart["gods"]
    checks = [
        ("九星八宫双射", len(sf) == 8 and set(sf) == set(RING)),
        ("八门八宫双射", len(gf) == 8 and set(gf) == set(RING)),
        ("八神八宫双射", len(gods) == 8 and set(gods) == set(RING)),
        ("星公式==冒泡", sf == sb),
        ("门公式==冒泡", gf == gb),
        ("十干克应100条", len(keying100) == 100),
    ]
    return all(v for _, v in checks), checks


def _bl_write_case(log, dt, chart: dict, keying100: dict,
                   label: str, include_compact: bool = True):
    i = chart["info"]
    palaces = chart["palaces"]

    log("")
    log("=" * 80)
    log(f"【{label}】排盘时间：{dt.year}年{dt.month}月{dt.day}日 "
        f"{dt.hour}时{dt.minute:02d}分")
    log("-" * 80)

    # 【一】
    log("【一、四柱干支】")
    log(f"  日柱：{chart['day_gz']}，时柱：{chart['hour_gz']}")
    log("")

    # 【二】
    log("【二、节气、阴阳遁、局数】")
    log(f"  最近节气：{chart['term']}（交节：{chart['term_time']}）")
    log(f"  三元：{i['yuan']}，局数：{i['dun']}{i['ju']}局")
    log(f"  旬首：{i['xun_shou']}")
    log("")

    # 【三】
    log("【三、地盘】")
    di_disp = {g: palaces[g].get("di_raw", "") for g in range(1, 10)}
    log(_bl_fmt_layer(di_disp, 24))
    log("")

    # 【四】双空亡 + 时支驿马
    ri_xun, ri_kz, ri_kg, ri_extra = _bl_kong_from_gz(chart["day_gz"])
    shi_kz = chart["kong"]["zhi"]
    shi_kg = chart["kong"]["gong"]
    ma_zhi = chart["ma"]["zhi"]
    ma_gong = chart["ma"]["gong"]

    log("【四、空亡与驿马】")
    log(f"  日柱旬首：{ri_xun}")
    log(f"  日柱空亡地支：{ri_kz}")
    log(f"  日柱空亡宫：{', '.join(GONG_NAMES_FULL[g] for g in ri_kg)}")
    if ri_extra:
        log(f"  日柱寄宫衍生：{', '.join(GONG_NAMES_FULL[g] for g in ri_extra)}（中五寄坤二）")
    log(f"  时柱旬首：{i['xun_shou'][:2]}")
    log(f"  时柱空亡地支：{shi_kz}")
    log(f"  时柱空亡宫：{', '.join(GONG_NAMES_FULL[g] for g in shi_kg)}")
    log(f"  驿马（时支）：{ma_zhi}（{GONG_NAMES_FULL[ma_gong]}）")
    log("")

    kong_set = set(shi_kg)

    # 【五】
    log("【五、值符值使（时柱旬首）】")
    log(f"  时柱旬首：{i['xun_shou']}")
    log(f"  值符星：{i['zhifu_star']}，值使门：{i['zhishi_gate']}")
    log(f"  值符原宫：{GONG_NAMES_FULL[i['zhifu_palace']]}（{i['zhifu_palace']}），"
        f"值符落宫：{GONG_NAMES_FULL[chart['zhifu_star_target']]}（{chart['zhifu_star_target']}）")
    log(f"  时干地盘宫：{GONG_NAMES_FULL[i['shigan_palace']]}（{i['shigan_palace']}）")
    log(f"  step_star={i['step_star']}，step_gate={i['step_gate']}")
    log("")

    # 【六】
    log("【六、九星排布】")
    xd = {g: _bl_star_str(palaces[g]) for g in range(1, 10)}
    log(_bl_fmt_layer(xd, 24))
    log("")

    # 【七】
    log("【七、天盘天干】")
    td = {g: "+".join(palaces[g].get("tian") or []) for g in range(1, 10)}
    log(_bl_fmt_layer(td, 24))
    log("")

    # 【八】
    log("【八、值使门落宫】")
    log(f"  值使门 {i['zhishi_gate']} 落宫："
        f"{GONG_NAMES_FULL[i['zhishi_target']]}（{i['zhishi_target']}）")
    log("")

    # 【九】
    log("【九、八门排布】")
    md = {g: palaces[g].get("door") or "" for g in range(1, 10)}
    log(_bl_fmt_layer(md, 24))
    log("")

    # 【十】
    log("【十、八神排布】")
    sd = {}
    for g in range(1, 10):
        shen = palaces[g].get("shen") or ""
        marks = []
        if g in kong_set:
            marks.append("空")
        if g == ma_gong:
            marks.append("马")
        if marks:
            sd[g] = (shen + " | " + " | ".join(marks)) if shen else " | ".join(marks)
        else:
            sd[g] = shen
    log(_bl_fmt_layer(sd, 24))
    log("")

    # 【十一】
    log("【十一、联合九宫格】")
    log(_bl_fmt_combined(chart, kong_set, ma_gong,
                         chart["zhifu_star_target"], i["zhishi_target"], 24))
    log("")

    # 【十二】
    log("【十二、排盘校验】")
    ok, checks = _bl_validate(chart, keying100)
    for name, passed in checks:
        log(f"  {'✅' if passed else '❌'} {name}")
    log(f"  总结果：{'PASS' if ok else 'FAIL'}")
    log("")

    # 【十三】
    log("【十三、十干克应（100条 + 值符宫叠加）】")
    for line in _bl_keying100_lines(chart, keying100):
        log(line)
    log("")

    # 【十四】
    log("【十四、特殊格局】")
    ext = chart.get("extended") or {}
    pats = ext.get("patterns") or []
    if pats:
        for p in pats:
            g = p.get("gong")
            loc = f"宫{GONG_NAMES_FULL.get(g, g)}" if g else "全局"
            log(f"  [{loc}] {p.get('name')}（{p.get('verdict') or ''}）：{p.get('quote') or ''}")
    else:
        log("  ✅ 无特殊格局命中。")
    log("")

    # 紧凑格式
    if include_compact and _bl_compact_chart is not None:
        log("=" * 80)
        log("【紧凑九宫格格式（format_qimen.py 渲染）】")
        log("-" * 80)
        try:
            log(_bl_compact_chart(chart))
        except Exception as e:
            log(f"  [紧凑格式渲染失败] {e}")
        log("")

    log("=" * 80)
    log("【分析结束】")
    log("")


def qimen_batch_log_cmd(rest, args):
    import calendar

    year = 2026
    if len(rest) >= 2:
        try:
            year = int(rest[1][:4])
        except Exception:
            pass

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    keying100 = _bl_load_keying100()
    dof = getattr(args, "day_offset", DEFAULT_DAY_OFFSET)

    total = 0
    files = []
    for month in range(1, 13):
        fn = outdir / f"qimen_batch_{year}_{month:02d}.txt"
        files.append(fn)
        dim = calendar.monthrange(year, month)[1]

        with fn.open("w", encoding="utf-8") as f:
            def log(msg=""):
                f.write(str(msg) + "\n")

            log("=" * 80)
            log(f"奇门遁甲排盘日志（批量 {year}-{month:02d}）")
            log(f"生成时间：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            log(f"步长：每日 13 点（00:01,02:01,...,22:01,23:01）")
            log("=" * 80)
            log("")

            for day in range(1, dim + 1):
                for hour in list(range(0, 23, 2)) + [23]:
                    dt = datetime.datetime(year, month, day, hour, 1)
                    chart = qimen_chart_full(dt, dof)
                    label = f"批量：{dt.strftime('%Y-%m-%d %H:%M')}"
                    _bl_write_case(log, dt, chart, keying100, label)
                    total += 1

            log("=" * 80)
            log(f"第 {month:02d} 月完成，共 {dim * 13} 个时间点")

        print(f"[完成] {fn}")

    print(f"\n批量完成：{year} 年，共 {total} 个时间点，{len(files)} 个文件")
    return 0

if __name__ == "__main__":
    sys.exit(main() or 0)

