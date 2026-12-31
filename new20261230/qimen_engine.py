#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qimen_engine.py —— 奇门引擎 · 主程序

本文件只保留需要继续维护的奇门主流程：
  奇门扩展层 / 格局与克应 / 奇门对比 / qimen 单盘与扫描 /
  batch-log 与 Q2 自检 / CLI 入口。

已拆出的稳定与领域代码：
  - qimen_engine_core.py     冻结核心（干支、节气、排盘、农历参考）
  - qimen_engine_stable.py   稳定工具层（差异、报告、排版、HTML、Q2 编解码）
  - qimen_engine_calendar.py 日期领域层（lunar / pillars / jieqi）

用法保持不变，仍从本文件执行：
  python3 qimen_engine.py qimen --self-test
  python3 qimen_engine.py qimen render 2026-01-01T00:01
  python3 qimen_engine.py lunar --self-test
  python3 qimen_engine.py pillars --self-test
  python3 qimen_engine.py jieqi --self-test

本次变更（2026-12）：
  - 清理已迁出的无用 import（csv/html/importlib.util/math/unicodedata/
    dataclass/Enum）
  - _qimen_patterns：variant 命中改用 variant 的 verdict/quote/cite，
    name 仍取 base（变体通常无单独名称）
  - _qimen_patterns：天网四张 / 三奇受制 标注“简化口径”，保持保守判定
  - _bl_q2_self_test：扩展为全字段往返校验（3 个锚点：正午 / 晚子时 / 早子时）
  - qimen_scan：total 改为“成功天数”，新增 failed_days 汇总
  - qimen_batch_log_cmd：年份严格校验（必须 4 位数字），非法则返回 1
  - CLI --hour：用自定义 type 校验 0..23
  - _bl_ruleset_lines：克应措辞改为“若数据表存在则查表”
"""
from __future__ import annotations

import argparse
import calendar
import datetime
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

from qimen_engine_core import (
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

from qimen_engine_stable import (DiffType, Diff, _hidden_stems, _star_state,
    _element_state, _wuxing_relation, _year_month_pillars, _xun_yi_of_gz,
    _T2S_NAME, _t2s, _door_key, _QIMEN_DATA_CACHE, _qimen_data,
    _presets, _preset_get, _render,
    _keying_relation, QIMEN_CSV_FIELDS, _fmt_palace_map, _qimen_row,
    write_report, GOD_ABBR, STAR_ABBR, GONG_NAME, DATA_DIR, CELL_WIDTH,
    SLOT_LEFT, SLOT_RIGHT, MARK_WIDTH, STATE_SCORE, POWER_YEAR, POWER_MONTH,
    POWER_PALACE, POWER_BASE, POWER_DIV, KONG_FACTOR_FALSE, KONG_FACTOR_TRUE,
    _char_w, _dw_str, _safe, _fit_left, _fit_right, _prefix_mark, _xun_kong,
    _fmt_term_time, _next_term, _gong_label, _power_states_raw, _is_kong,
    _is_ma, _empty_factor, _adjust_power, _power_item, _center_tianqin_power,
    _palace_total_weight, _star_power_display, _door_power_display,
    _stem_score, _fmt_stem, _stem_display, _verdict_icon, _STAR_G, _GATE_G,
    _patterns_by_g, _star_mark, _gate_mark, _palace_pattern_display,
    _find_stem_palace, _format_time_day_relation, _load_keying_json,
    _load_keying100, _format_keying, _format_gate_keying,
    _format_star_gate_keying, _format_patterns_detail, _format_header,
    _cell_lines, _format_palaces_text, format_qimen_chart, format_qimen_html,
    _Q2_SHEN, _Q2_XING, _Q2_MEN, _Q2_GAN, _Q2_SHEN_IDX, _Q2_XING_IDX,
    _Q2_MEN_IDX, _Q2_GAN_IDX, _Q2_PALACE_ORDER, _Q2_TOTAL_BYTES,
    _q2_pack_global, _q2_pack_palace, _bl_encode_q2, _bl_q2_line,
    _q2_decode_global, _q2_decode_palace,)
from qimen_engine_calendar import (LUNAR_CSV_FIELDS, _fmt_lunar, _lunar_is_ok,
    _lunar_classify, _lunar_gen_dates, lunar_compare_and_write,
    lunar_self_test, cmd_lunar, _pillars_lunar_lite, _pillars_cnlunar,
    _pillars_self_impl, _pillars_sxtwl, PILLARS_BACKENDS, pillars_self_test,
    pillars_single, _pillars_analyze, PILLARS_CSV_FIELDS, _pillars_get,
    _pillars_row, pillars_scan, cmd_pillars, _term_time_sxtwl, jieqi_self_test,
    cmd_jieqi,)


# ============================================================
# 一、奇门扩展层：暗干 / 旺相 / 刑墓 / 十干克应 / 格局
# ============================================================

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

    # variant 命中时使用 variant 的 verdict/quote/cite，
    # name 仍取 base（变体通常无单独名称）
    for it in items:
        for g in range(1, 10):
            if g == 5:
                continue
            p = pal[g]
            if match(it["cond"], p, g):
                hit(it, g)
            else:
                for var in it.get("variants", []):
                    if match(var["cond"], p, g):
                        hit(var, g, source_name=it["name"])
                        break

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

    # 简化口径（保守判定）：时干为癸即判天网四张。
    # 完整引文另含“天上六癸所加”等条件，未在本实现中展开；
    # 如需精确对齐引文，见 qimen_geju.json 全表。
    if hour_gz[0] == "癸":
        hit(sp["天網四張"], None)

    # 简化口径（保守判定）：乙落乾/兑(6/7)、丙落坎(1) 即判三奇受制。
    # 引文含门/壬癸庚辛条件，未在本实现中展开；丁奇未纳入。
    # 详见 qimen_geju.json 全表。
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
                "source": "qimen-rs docs/extensions.md〈暗干〉",
                "note": "数字九宫飞布（含中五），中五暗干不复制到坤二。",
            },
            "strength": {
                "source": "qimen-rs docs/extensions.md〈旺衰〉",
                "rule": "九星用烟波法；八门、天干用一般五行法。",
                "environment": "年=年支五行；月=节气月支五行；宫=所落九宫五行。",
            },
            "keying81": {
                "source": kedata["source"],
                "note": kedata["note"],
            },
            "patterns": {
                "source": "tianzhi_core data/qimen_geju.json（《遁甲演義》卷二）",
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
# 二、奇门对比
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

    dt = datetime.datetime.fromisoformat(chart["datetime"])
    is_late_zi = (dt.hour == 23)
    xun_diff = bool(p.get("xun") and p["xun"] != i["xun_shou"][:2])
    late_zi_cascade = is_late_zi and xun_diff

    def classify(normal_type: DiffType) -> DiffType:
        return DiffType.WAN_ZI_SHI if late_zi_cascade else normal_type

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

    if xun_diff:
        diffs.append(Diff("qimen", "xun_shou",
                          f"自实现={i['xun_shou'][:2]} 旁证={p['xun']}",
                          classify(DiffType.QIMEN_XUNSHOU),
                          meta={"code": "QIMEN_XUNSHOU"}))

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

    if late_zi_cascade and not any(d.diff_type == DiffType.WAN_ZI_SHI for d in diffs):
        diffs.append(Diff("qimen", "late_zi",
                          f"晚子时口径分歧（自实现不换日；旬首={i['xun_shou'][:2]} 旁证={p.get('xun')}）",
                          DiffType.WAN_ZI_SHI,
                          meta={"code": "QIMEN_WAN_ZI_SHI"}))

    return diffs


# ============================================================
# 三、qimen 单盘 / 扫描 / render 子命令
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

def qimen_render(dt_str: str, args):
    dt = datetime.datetime.fromisoformat(dt_str)
    chart = qimen_chart_full(dt, args.day_offset)
    phone_ref = bool(getattr(args, "phone_ref", False))
    if args.html_out:
        Path(args.html_out).write_text(
            format_qimen_html(chart, phone_ref=phone_ref), encoding="utf-8")
        print(f"HTML 已写入: {args.html_out}")
    else:
        print(format_qimen_chart(chart, phone_ref=phone_ref))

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
    failed_days = 0
    diff_counter = Counter()
    code_counter = Counter()
    non_expected_rows = []
    center_by_ju = Counter()
    center_by_term = Counter()

    d = start
    while d <= end:
        dt = datetime.datetime(d.year, d.month, d.day, args.hour, 30)
        try:
            chart = qimen_chart_full(dt, args.day_offset)
        except Exception as e:
            print(f"[warn] {dt.isoformat()}: {e}", file=sys.stderr)
            failed_days += 1
            d += datetime.timedelta(days=1)
            continue
        total += 1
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
        "failed_days": failed_days,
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

    print(f"扫描完成：成功 {total} 天，失败 {failed_days} 天 (每日 {args.hour:02d}:30)")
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

    if rest and rest[0] == "render":
        if len(rest) < 2:
            print("用法: qimen render DT [--html-out out.html] [--phone-ref]", file=sys.stderr)
            sys.exit(1)
        return qimen_render(rest[1], args)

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
          "  qimen render 2026-01-01T00:01 [--html-out out.html] [--phone-ref]\n"
          "  qimen batch-log 2026 --out ./qimen_logs_2026 [--phone-ref]",
          file=sys.stderr)
    sys.exit(1)


# ============================================================
# 四、qimen batch-log：紧凑九宫格 + Q2 完整九宫编码
# ============================================================
GONG_NAMES_FULL = {
    1: "坎一", 2: "坤二", 3: "震三", 4: "巽四", 5: "中五",
    6: "乾六", 7: "兑七", 8: "艮八", 9: "离九",
}

_BL_STAR_SHORT = {
    "天蓬": "蓬", "天任": "任", "天冲": "冲", "天辅": "辅",
    "天英": "英", "天芮": "芮", "天柱": "柱", "天心": "心", "天禽": "禽",
}


# ---- 旧版辅助函数：保留供参考，当前不调用 ----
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


# ============================================================
# Q2 编解码自检与规格（编解码实现已移至 qimen_engine_stable.py）
# ============================================================
def _bl_q2_self_test() -> tuple:
    """用固定锚点验证 Q2 编解码可逆（全字段）。返回 (ok, msg)。

    锚点：正午 / 晚子时 / 早子时，覆盖不同日柱、时柱、旬首与空马组合。
    校验范围：
      全局：ver / ju / yang / zhifu_star_target / zhishi_target /
            xun_sym / fuyin / fanyin
      每宫：shen / xing1 / xing2 / men / tian1 / tian2 / di1 / di2 /
            hidden / yin_shen / kong / ma /
            xing_fu / xing_fan / men_po / men_fu / men_fan
      中宫 5 按“仅天禽 + 原始中五干 + 隐干”校验；标记位均为 0。
    """
    anchors = [
        datetime.datetime(2024, 2, 10, 12, 0),
        datetime.datetime(2024, 2, 10, 23, 30),
        datetime.datetime(2024, 2, 10, 0, 1),
    ]
    for dt in anchors:
        chart = qimen_chart_full(dt)
        data = _bl_encode_q2(chart)
        if len(data) != _Q2_TOTAL_BYTES:
            return False, f"长度异常: {len(data)}"
        gval = int.from_bytes(data[:3], "big")
        g = _q2_decode_global(gval)
        if g["ver"] != 1:
            return False, f"版本号异常: {g['ver']}"
        if g["ju"] != chart["info"]["ju"]:
            return False, "局数不一致"
        if g["yang"] != chart["yang"]:
            return False, "阴阳不一致"
        if g["zhifu_star_target"] != chart["zhifu_star_target"]:
            return False, "值符宫不一致"
        if g["zhishi_target"] != chart["info"]["zhishi_target"]:
            return False, "值使宫不一致"
        xun_sym = chart["info"]["xun_shou"][2] if len(chart["info"]["xun_shou"]) > 2 else ""
        if g["xun_sym"] != xun_sym:
            return False, f"旬首不一致: {g['xun_sym']} vs {xun_sym}"
        ff = chart["extended"].get("fuyin_fanyin", {})
        if g["fuyin"] != bool(ff.get("fuyin")):
            return False, "伏吟不一致"
        if g["fanyin"] != bool(ff.get("fanyin")):
            return False, "反吟不一致"

        kong_set = set(chart["kong"]["gong"])
        ma_gong = chart["ma"]["gong"]
        for i, g_no in enumerate(_Q2_PALACE_ORDER):
            pval = int.from_bytes(data[3 + i * 6:3 + (i + 1) * 6], "big")
            p = _q2_decode_palace(pval)
            orig = chart["palaces"][g_no]

            if p["kong"] != (1 if g_no in kong_set else 0):
                return False, f"宫{g_no} 空位不一致"
            if p["ma"] != (1 if g_no == ma_gong else 0):
                return False, f"宫{g_no} 马位不一致"

            if g_no == 5:
                if p["shen"] != "无":
                    return False, "宫5 八神应为无"
                if p["xing1"] != "天禽":
                    return False, "宫5 九星应为天禽"
                if p["men"] != "无":
                    return False, "宫5 八门应为无"
                if p["xing_fu"] or p["xing_fan"] or p["men_po"] or p["men_fu"] or p["men_fan"]:
                    return False, "宫5 标记位应为 0"
                di5 = chart["palaces"][5].get("di") or []
                di1 = di5[0] if di5 else "无"
                if p["di1"] != di1:
                    return False, f"宫5 地盘干1不一致: {p['di1']} vs {di1}"
                hidden5 = chart["extended"]["hidden_stems"]["detail"][5]["stem"]
                if p["hidden"] != hidden5:
                    return False, f"宫5 隐干不一致: {p['hidden']} vs {hidden5}"
            else:
                if p["shen"] != (orig.get("shen") or "无"):
                    return False, f"宫{g_no} 八神不一致"
                if p["men"] != (orig.get("door") or "无"):
                    return False, f"宫{g_no} 八门不一致"
                stars = orig.get("stars") or []
                x1 = stars[0] if len(stars) >= 1 else "无"
                x2 = stars[1] if len(stars) >= 2 else "无"
                if p["xing1"] != x1:
                    return False, f"宫{g_no} 九星1不一致"
                if p["xing2"] != x2:
                    return False, f"宫{g_no} 九星2不一致"
                tian = orig.get("tian") or []
                t1 = tian[0] if len(tian) >= 1 else "无"
                t2 = tian[1] if len(tian) >= 2 else "无"
                if p["tian1"] != t1:
                    return False, f"宫{g_no} 天盘干1不一致"
                if p["tian2"] != t2:
                    return False, f"宫{g_no} 天盘干2不一致"
                di = orig.get("di") or []
                d1 = di[0] if len(di) >= 1 else "无"
                d2 = di[1] if len(di) >= 2 else "无"
                if p["di1"] != d1:
                    return False, f"宫{g_no} 地盘干1不一致"
                if p["di2"] != d2:
                    return False, f"宫{g_no} 地盘干2不一致"
                hidden = orig.get("hidden") or "无"
                if p["hidden"] != hidden:
                    return False, f"宫{g_no} 隐干不一致"
                if p["yin_shen"] != p["shen"]:
                    return False, f"宫{g_no} 隐八神≠八神"
                star_mark = _star_mark(g_no, chart)
                if p["xing_fu"] != (1 if star_mark == "星伏" else 0):
                    return False, f"宫{g_no} 星伏不一致"
                if p["xing_fan"] != (1 if star_mark == "星反" else 0):
                    return False, f"宫{g_no} 星反不一致"
                gate_mark = _gate_mark(g_no, chart)
                if p["men_po"] != (1 if gate_mark == "门迫" else 0):
                    return False, f"宫{g_no} 门迫不一致"
                if p["men_fu"] != (1 if gate_mark == "门伏" else 0):
                    return False, f"宫{g_no} 门伏不一致"
                if p["men_fan"] != (1 if gate_mark == "门反" else 0):
                    return False, f"宫{g_no} 门反不一致"
    return True, "OK"


_BL_Q2_SPEC = """================================================================================
奇门遁甲排盘数据完整九宫编码（Q2）——编写与解读方法
================================================================================

【一、行格式】
  Q2|YYYY-MM-DD HH:MM|日柱|时柱|节气|0x<114 hex chars>

【二、总长】
  57 字节 = 3 字节（全局）+ 9 宫 × 6 字节（每宫）
  114 个十六进制字符（大写）

【三、全局字段（3 字节 / 24 bit）】
  bit 23-20（4 位）版本号（当前 1）
  bit 19   （1 位）阴阳遁（1=阳遁, 0=阴遁）
  bit 18-15（4 位）局数（1-9）
  bit 14-11（4 位）值符星当前落宫（1-9；随时辰移动，非本宫）
  bit 10-7 （4 位）值使门当前落宫（1-9；=时宫，非本宫）
  bit 6-3  （4 位）旬首天干（0=无 1=甲 ... 10=癸）
  bit 2    （1 位）伏吟（1=是）
  bit 1    （1 位）反吟（1=是）
  bit 0    （1 位）保留（0）

【四、每宫字段（6 字节 / 48 bit，按宫号 1-9 依次存储）】
  bit 47-44（4 位）八神
  bit 43-40（4 位）九星1（主星）
  bit 39-36（4 位）九星2（寄星，如天禽寄芮；无则 0）
  bit 35-32（4 位）八门
  bit 31-28（4 位）天盘干1（主天盘干）
  bit 27-24（4 位）天盘干2（寄干；无则 0）
  bit 23-20（4 位）地盘干1（主地盘干）
  bit 19-16（4 位）地盘干2（坤 2 寄宫干；无则 0）
  bit 15-12（4 位）隐干
  bit 11-8 （4 位）隐八神（与八神字段同值）
  bit 7    （1 位）空亡
  bit 6    （1 位）驿马
  bit 5    （1 位）星伏
  bit 4    （1 位）星反
  bit 3    （1 位）门迫
  bit 2    （1 位）门伏
  bit 1    （1 位）门反
  bit 0    （1 位）保留（0）

【五、枚举表】
  八神：0=无 1=值符 2=螣蛇 3=太阴 4=六合 5=白虎 6=玄武 7=九地 8=九天
  九星：0=无 1=天蓬 2=天芮 3=天冲 4=天辅 5=天禽 6=天心 7=天柱 8=天任 9=天英
  八门：0=无 1=开门 2=休门 3=生门 4=伤门 5=杜门 6=景门 7=死门 8=惊门
  天干：0=无 1=甲 2=乙 3=丙 4=丁 5=戊 6=己 7=庚 8=辛 9=壬 10=癸

【六、宫顺序】
  按宫号 1..9 顺序依次存储（宫 1 坎、宫 2 坤、宫 3 震、宫 4 巽、
  宫 5 中、宫 6 乾、宫 7 兑、宫 8 艮、宫 9 离）。

【七、解读伪代码】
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

【八、与 Q1 对比】
  Q1：32 bit 参数摘要（只存规则参数，不存盘面）。
  Q2：57 字节完整九宫（含全部固定字段 + 标记位），可完整还原盘面。
  Q2 完全取代 Q1。

【九、局限】
  - 格局名称（飞鸟跌穴、青龙返首等）不编码，需查主日志。
  - 十干克应文本不编码，需查主日志。
  - 时宫日宫权重、日宫/时宫关系不编码。
  - 排盘口径不编码。
  - 中宫（宫 5）地盘干为原始中五干，未寄到坤二；坤 2 宫地盘干2
    字段中会另存寄宫干，二者都保留。

【十、字段语义警示（防误校验）】
  - 本编码的“值符落宫 / 值使落宫”均指**当前时刻值符星 / 值使门所落的宫位**
    （随时辰沿九宫数序移动），**不是**值符星 / 值使门的“本宫”。
  - 主日志正文中 `直符：天芮(坤2宫)`、`直使：死门(坤2宫)` 括号里的宫号
    是**本宫**（旬首仪原始落宫），不随时辰移动。
  - 两者语义不同，**请勿直接对比**；若要核对 Q2 的“值使落宫”字段，
    应从九宫格中取“直使门名 + 当前所在宫号”来比，而不是正文里的
    `直使：(X宫)`。
================================================================================
"""


def _bl_ruleset_lines() -> list[str]:
    return list(_presets()["ruleset"]["lines"])

def _bl_write_case(log, dt, chart: dict, keying100: dict,
                   label: str, include_compact: bool = True, phone_ref: bool = False):
    """批量日志单盘输出：Q2 行 + 紧凑九宫格（format_qimen_chart）+ 排盘口径。"""
    log("")
    log(_bl_q2_line(chart))
    log("=" * 80)
    log(f"【{label}】排盘时间：{dt.year}年{dt.month}月{dt.day}日 "
        f"{dt.hour}时{dt.minute:02d}分")
    log("-" * 80)
    try:
        log(format_qimen_chart(chart, phone_ref=phone_ref))
    except Exception as e:
        log(_render(_preset_get("batch_log.render_fail"), err=e))
    log("")
    for line in _bl_ruleset_lines():
        log(line)
    log("")
    log("=" * 80)
    log(_preset_get("batch_log.analysis_end"))
    log("")


def qimen_batch_log_cmd(rest, args):
    year = 2026
    if len(rest) >= 2:
        ys = rest[1].strip()
        if not (len(ys) == 4 and ys.isdigit()):
            print(f"[error] 年份必须是 4 位数字: {ys!r}", file=sys.stderr)
            return 1
        year = int(ys)

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    keying100 = {}
    try:
        keying100 = _bl_load_keying100()
    except Exception:
        pass
    dof = getattr(args, "day_offset", DEFAULT_DAY_OFFSET)
    phone_ref = bool(getattr(args, "phone_ref", False))

    # Q2 编码自检（多锚点全字段，失败则拒绝继续）
    ok_q2, msg_q2 = _bl_q2_self_test()
    if not ok_q2:
        print(f"[error] Q2 编解码自检失败：{msg_q2}", file=sys.stderr)
        return 1

    total = 0
    files = []
    q2_by_month = {}

    q2_only = bool(getattr(args, "q2_only", False))

    for month in range(1, 13):
        fn = outdir / f"qimen_batch_{year}_{month:02d}.txt"
        if not q2_only:
            files.append(fn)
        dim = calendar.monthrange(year, month)[1]
        q2_lines = []

        if q2_only:
            for day in range(1, dim + 1):
                for hour in list(range(0, 23, 2)) + [23]:
                    dt = datetime.datetime(year, month, day, hour, 1)
                    chart = qimen_chart_full(dt, dof)
                    q2_lines.append(_bl_q2_line(chart))
                    total += 1
        else:
            with fn.open("w", encoding="utf-8") as f:
                def log(msg=""):
                    f.write(str(msg) + "\n")
                ...  # 原样保留
                for day in range(1, dim + 1):
                    for hour in list(range(0, 23, 2)) + [23]:
                        dt = datetime.datetime(year, month, day, hour, 1)
                        chart = qimen_chart_full(dt, dof)
                        label = f"批量：{dt.strftime('%Y-%m-%d %H:%M')}"
                        _bl_write_case(log, dt, chart, keying100, label,
                                       phone_ref=phone_ref)
                        q2_lines.append(_bl_q2_line(chart))
                        total += 1
                log("=" * 80)
                log(f"第 {month:02d} 月完成，共 {dim * 13} 个时间点")
            print(f"[完成] {fn}")

        q2_by_month[month] = q2_lines
        print(f"[完成] {fn}")						

    # ---- 独立完整编码文件 ----
    q2_fn = outdir / f"qimen_batch_{year}_q2.txt"
    with q2_fn.open("w", encoding="utf-8") as f:
        f.write(_BL_Q2_SPEC)
        f.write(f"\n【{year} 年完整编码数据】\n\n")
        for month in range(1, 13):
            for line in q2_by_month[month]:
                f.write(line + "\n")
            f.write("\n")

    print(f"[完成] {q2_fn}")
    print(f"\n批量完成：{year} 年，共 {total} 个时间点")
    print(f"日志文件：{len(files)} 个（qimen_batch_{year}_01..12.txt）")
    print(f"完整编码文件：1 个（qimen_batch_{year}_q2.txt）")
    return 0


# ============================================================
# 五、CLI 入口
# ============================================================
def _hour_type(s: str) -> int:
    """argparse type：小时必须为 0..23 的整数。"""
    try:
        v = int(s)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(f"不是整数: {s!r}")
    if not (0 <= v <= 23):
        raise argparse.ArgumentTypeError(f"必须在 0..23 之间，收到 {v}")
    return v


def _add_common_flags(p):
    p.add_argument("--self-test", action="store_true",
                   help="运行自检")
    p.add_argument("--mode", default=None,
                   help="模式（scan / self-test 等）")
    p.add_argument("--hour", type=_hour_type, default=12,
                   help="扫描采样小时（默认 12，采样 N:30，范围 0..23）")
    p.add_argument("--include-ok", action="store_true",
                   help="报告包含无差异行")
    p.add_argument("--day-offset", type=int, default=DEFAULT_DAY_OFFSET,
                   help="奇门日柱偏移（默认 49）")
    p.add_argument("--out", default=".",
                   help="报告输出目录（默认当前目录）")
    p.add_argument("--tag", default=None,
                   help="报告文件名后缀标签")
    p.add_argument("--html-out", default=None,
                   help="qimen render 输出 HTML 文件")
    p.add_argument("--phone-ref", action="store_true",
                   help="输出号码侧白话参考章节（默认关）")
    p.add_argument("--q2-only", action="store_true",
                   help="batch-log 只输出 Q2 编码文件，不写月度主日志")
    p.add_argument("rest", nargs="*",
                   help="子命令及参数")


def main(argv=None):
    parser = argparse.ArgumentParser(description="奇门引擎主程序")
    parser.add_argument("--list-backends", action="store_true",
                        help="列出可用后端")
    sub = parser.add_subparsers(dest="domain")

    p_qimen = sub.add_parser("qimen", help="奇门遁甲")
    _add_common_flags(p_qimen)
    p_qimen.set_defaults(func=cmd_qimen)

    p_lunar = sub.add_parser("lunar", help="农历交叉验证")
    _add_common_flags(p_lunar)
    p_lunar.set_defaults(func=cmd_lunar)

    p_pillars = sub.add_parser("pillars", help="四柱交叉验证")
    _add_common_flags(p_pillars)
    p_pillars.set_defaults(func=cmd_pillars)

    p_jieqi = sub.add_parser("jieqi", help="节气查询")
    _add_common_flags(p_jieqi)
    p_jieqi.set_defaults(func=cmd_jieqi)

    args = parser.parse_args(argv)

    if args.list_backends:
        avail = check_available()
        print("农历后端可用性:")
        for name, ok in avail.items():
            print(f"  {name:20s}: {'可用' if ok else '不可用'}")
        try:
            from tianzhi_core import qimen as _tq  # noqa
            print("  tianzhi_core.qimen   : 可用")
        except ImportError:
            print("  tianzhi_core.qimen   : 不可用")
        try:
            import sxtwl  # noqa
            print("  sxtwl                : 可用")
        except ImportError:
            print("  sxtwl                : 不可用")
        try:
            import lunar_python  # noqa
            print("  lunar_python         : 可用")
        except ImportError:
            print("  lunar_python         : 不可用")
        return 0

    if not getattr(args, "func", None):
        parser.print_help()
        return 1

    ret = args.func(args)
    if isinstance(ret, bool):
        return 0 if ret else 1
    return ret or 0


if __name__ == "__main__":
    sys.exit(main())
