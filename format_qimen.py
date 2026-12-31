#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
format_qimen.py —— 奇门遁甲文本/HTML 排版小工具

布局（每宫 23 显示列 = 左槽 13 + 右槽 10）：
  行1：八神全名（与星/门同列对齐）           | 空/马右对齐
  行2：星伏/星反 + 九星(含权重)             | 天盘干右对齐
  行3：门迫/门伏/门反 + 八门(含权重)         | 地盘干右对齐
  行4：隐干+隐八神(八神简称)左对齐          | 格局右对齐

禽芮所在宫十干克应只保留：
  1) 中宫干 + 坤宫干
  2) 中宫干 + 转盘后所属宫地盘干
  3) 坤宫干 + 转盘后所属宫地盘干

空亡力量折减：
  假空（临马或旺相） ×0.6
  真空（休囚死绝无马） ×0.2
  保底留 1，不置 0

时宫与日宫关系（以日宫为主，时宫为对比者）：
  时宫生日宫（客生主）   ：日宫得助，乘法/加法
  时宫与日宫比和         ：无损益，并列/加 0
  时宫克日宫（客克主）   ：损在我，比值显示受制
  日宫生时宫（主生客）   ：益在他，日宫耗散，除法折减
  日宫克时宫（主克客）   ：损在他（半实半虚），比值显示

用法：
  python3 format_qimen.py 2013-09-12T03:07:16
  python3 format_qimen.py 2013-09-12T03:07:16 --html qimen.html
"""
from __future__ import annotations

import datetime
import html
import json
import sys
import unicodedata
from pathlib import Path

from crosscheck_core import (
    RING, DIZHI, GATE_HOME, STAR_HOME, OPPOSITE,
    _JIAZI60, lunar_table, TERM_NAMES,
    STAR_WUXING, PALACE_WUXING, WX_SHENG, WX_KE,
    GAN_WUXING, gz_to_index, get_xun_shou,
)

# ------------------------------------------------------------
# 常量
# ------------------------------------------------------------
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

# 每宫固定 23 显示列：左槽 13，右槽 10
CELL_WIDTH = 23
SLOT_LEFT = 13
SLOT_RIGHT = 10
MARK_WIDTH = 5  # 标记区宽度（星伏/门迫 4 列 + 1 空格）

# 力量权重公式： (年*1 + 月*2 + 宫*3 + 4) // 2
STATE_SCORE = {"旺": 4, "相": 3, "休": 2, "囚": 1, "废": 0, "死": 0}
POWER_YEAR = 1
POWER_MONTH = 2
POWER_PALACE = 3
POWER_BASE = 4
POWER_DIV = 2

# 空亡折减系数
KONG_FACTOR_FALSE = 0.6
KONG_FACTOR_TRUE = 0.2


# ------------------------------------------------------------
# 显示宽度 / 对齐
# ------------------------------------------------------------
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


# ------------------------------------------------------------
# 基础
# ------------------------------------------------------------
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


# ------------------------------------------------------------
# 力量权重
# ------------------------------------------------------------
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
    """宫总权重：星 + 门 + 天盘干 + 地盘干 + 暗干（含寄干）。"""
    total = 0
    st = chart["extended"]["strength"][g]

    for sm in st.get("stars", []):
        total += _power_item(sm, g, chart)

    if st.get("door"):
        total += _power_item(st["door"], g, chart)

    for stm in st.get("stems", []):
        total += _power_item(stm, g, chart)

    return max(1, total)


# ------------------------------------------------------------
# 星 / 门 / 干 显示
# ------------------------------------------------------------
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


# ------------------------------------------------------------
# 吉凶 / 标记
# ------------------------------------------------------------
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


# ------------------------------------------------------------
# 时宫与日宫关系
# ------------------------------------------------------------
def _find_stem_palace(gz: str, chart: dict) -> int:
    tg = gz[0]
    if tg == "甲":
        idx = gz_to_index(gz)
        _name, sym = get_xun_shou(idx)
        stem = sym
    else:
        stem = tg

    # 优先天盘干落宫
    for g in range(1, 10):
        p = chart["palaces"][g]
        tian = p.get("tian") or []
        if stem in tian:
            return g

    # 回退地盘干
    for g in range(1, 10):
        p = chart["palaces"][g]
        di = p.get("di") or []
        if stem in di:
            return g

    # 再回退暗干
    for g in range(1, 10):
        if chart["palaces"][g].get("hidden") == stem:
            return g

    return 5


def _format_time_day_relation(chart: dict) -> str:
    """
    以日宫为主，时宫为对比者：
      - 时生日 / 比和：加法或乘法，表示日宫得助或不损
      - 时克日：比值，表示日宫受损的相对劣势
      - 日生时（主生客）：日宫耗散，用除法/减法折减（不增益）
      - 日克时（主克客）：比值，日宫轻耗
    """
    g_time = _find_stem_palace(chart["hour_gz"], chart)
    g_day = _find_stem_palace(chart["day_gz"], chart)

    w_time = _palace_total_weight(g_time, chart)
    w_day = _palace_total_weight(g_day, chart)

    wx_t = PALACE_WUXING[g_time]
    wx_d = PALACE_WUXING[g_day]

    d_label = f"日宫{_gong_label(g_day)}({wx_d})"
    t_label = f"时宫{_gong_label(g_time)}({wx_t})"

    # ---------- 1. 时宫生日宫（客生主）：日宫得助，用乘法或加法 ----------
    if WX_SHENG[wx_t] == wx_d:
        ratio = w_time / w_day if w_day else 0
        gain = w_time - w_day
        gain_str = f"+{gain}" if gain >= 0 else str(gain)
        return (
            f"时宫日宫（日为主）：{t_label}生{d_label}，客生主，日宫得助。"
            f"助力：{w_day}×{ratio:.1f} 或 {w_day}{gain_str}"
        )

    # ---------- 2. 比和：无损益，并列或加法为0 ----------
    if wx_t == wx_d:
        return (
            f"时宫日宫（日为主）：{t_label}与{d_label}比和，无损益。"
            f"日宫权重 {w_day} + 0，时宫权重 {w_time}"
        )

    # ---------- 3. 时宫克日宫（客克主）：损在我，比值显示 ----------
    if WX_KE[wx_t] == wx_d:
        return (
            f"时宫日宫（日为主）：{t_label}克{d_label}，客克主，损在我。"
            f"日宫:时宫 = {w_day}:{w_time}（日宫受制）"
        )

    # ---------- 4. 日宫生时宫（主生客）：益在他，日宫耗散，用除法折减 ----------
    if WX_SHENG[wx_d] == wx_t:
        drain_factor = 1 + (w_time / w_day if w_day else 0)
        remaining = w_day / drain_factor if drain_factor else w_day
        return (
            f"时宫日宫（日为主）：{d_label}生{t_label}，主生客，日宫耗散。"
            f"日宫折减：{w_day}÷{drain_factor:.1f} ≈ {remaining:.1f}"
        )

    # ---------- 5. 日宫克时宫（主克客）：损在他，半实半虚，比值 ----------
    if WX_KE[wx_d] == wx_t:
        return (
            f"时宫日宫（日为主）：{d_label}克{t_label}，主克客，损在他（半实半虚）。"
            f"日宫:时宫 = {w_day}:{w_time}"
        )

    return "时宫日宫：关系未判定"


# ------------------------------------------------------------
# 禽芮宫十干克应过滤
# ------------------------------------------------------------
def _load_keying_json():
    f = DATA_DIR / "qimen_keying81.json"
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data.get("items", {})
    except Exception:
        return {}


def _get_filtered_keying(chart: dict) -> list:
    original = list(chart["extended"].get("keying81", []))

    qin_rui_g = None
    for g in RING:
        sms = chart["palaces"][g].get("star_meta", [])
        names = {s.get("star") for s in sms}
        if "天芮" in names and "天禽" in names:
            qin_rui_g = g
            break

    if qin_rui_g is None:
        return original

    p = chart["palaces"][qin_rui_g]
    tms = p.get("tian_meta", [])

    zhong_tm = None
    kun_tm = None
    for tm in tms:
        if tm.get("source_palace") == 5 or tm.get("is_center_hosted"):
            zhong_tm = tm
        elif tm.get("source_palace") == 2:
            kun_tm = tm

    if not (zhong_tm and kun_tm):
        return original

    zhong_stem = zhong_tm.get("stem")
    kun_stem = kun_tm.get("stem")
    suoshu_di = p.get("di_raw")

    wanted_pairs = []
    for a, b in (
        (zhong_stem, kun_stem),
        (zhong_stem, suoshu_di),
        (kun_stem, suoshu_di),
    ):
        if a and b and (a, b) not in wanted_pairs:
            wanted_pairs.append((a, b))

    by_g = {}
    for it in original:
        by_g.setdefault(it["palace"], []).append(it)

    qin_group = by_g.get(qin_rui_g, [])
    pair_map = {(it["tian"], it["di"]): it for it in qin_group}
    json_items = _load_keying_json()

    new_qin_group = []
    for a, b in wanted_pairs:
        if (a, b) in pair_map:
            new_qin_group.append(pair_map[(a, b)])
        else:
            key = f"{a}_{b}"
            entry = json_items.get(key)
            if entry:
                new_qin_group.append({
                    "palace": qin_rui_g,
                    "tian": a,
                    "di": b,
                    "tian_source_palace": 5 if a == zhong_stem else 2,
                    "di_source_palace": qin_rui_g if b == suoshu_di else 2,
                    "tian_is_center_hosted": a == zhong_stem,
                    "di_is_center_hosted": False,
                    "key": key,
                    "name": entry.get("name"),
                    "verdict": entry.get("verdict"),
                    "text": entry.get("text"),
                    "relation_top_to_bottom": "",
                    "relation_desc": "",
                })

    out = []
    for g in RING:
        if g == qin_rui_g:
            out.extend(new_qin_group)
        else:
            out.extend(by_g.get(g, []))
    return out


# ------------------------------------------------------------
# 头部
# ------------------------------------------------------------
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
            f"农历：{ly}年{leap_str}{lm:02d}月{ld:02d}日"
            f"{dt.hour}时{dt.minute}分"
        )
    except Exception:
        lines.append("农历：N/A")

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
    lines.append(f"{term_name}：{term_time_fmt}　{next_name}：{next_fmt}")

    lines.append(
        f"干支：{ext['year_gz']}年　{ext['month_gz']}月　"
        f"{chart['day_gz']}日　{chart['hour_gz']}时"
    )

    ky = _xun_kong(ext["year_gz"])
    km = _xun_kong(ext["month_gz"])
    kd = _xun_kong(chart["day_gz"])
    kh = _xun_kong(chart["hour_gz"])
    lines.append(f"旬空：{ky}空　{km}空　{kd}空　{kh}空")

    zhifu_palace = i.get("zhifu_palace")
    zhishi_palace = i.get("zhishi_palace", zhifu_palace)
    lines.append(
        f"直符：{i['zhifu_star']}({_gong_label(zhifu_palace)})　"
        f"直使：{i['zhishi_gate']}({_gong_label(zhishi_palace)})　"
        f"旬首：{i['xun_shou']}"
    )

    ff = ext.get("fuyin_fanyin", {})
    lines.append(
        f"伏吟：{'是' if ff.get('fuyin') else '否'}　"
        f"反吟：{'是' if ff.get('fanyin') else '否'}"
    )

    _, special = _patterns_by_g(chart)
    if special:
        sp = [f"{it['name']}[{_verdict_icon(it.get('verdict'))}]"
              for it in special]
        lines.append("特殊格局：" + "；".join(sp))

    return lines


# ------------------------------------------------------------
# 九宫格
# ------------------------------------------------------------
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


# ------------------------------------------------------------
# 十干克应 / 八门克应 / 星门克应
# ------------------------------------------------------------
def _format_keying(chart: dict) -> list[str]:
    keying = _get_filtered_keying(chart)
    by_palace = {}
    for it in keying:
        by_palace.setdefault(it["palace"], []).append(it)

    lines = ["", "十干克应"]
    for g in RING:
        if g not in by_palace:
            continue
        lines.append(f"第{g}宫")
        for it in by_palace[g]:
            text = it.get("text") or it.get("verdict") or ""
            lines.append(f"{it['tian']}加{it['di']}：{text}")
    return lines


def _format_gate_keying(chart: dict) -> list[str]:
    f = DATA_DIR / "qimen_bamen_keying.json"
    if not f.exists():
        return []
    items = json.loads(f.read_text(encoding="utf-8")).get("items", {})

    lines = ["", "八门克应"]
    for g in RING:
        p = chart["palaces"][g]
        door = p.get("door")
        if not door:
            continue
        lines.append(f"第{g}宫")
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

    lines = ["", "星门克应"]
    for g in RING:
        p = chart["palaces"][g]
        star = p.get("star")
        door = p.get("door")
        if not (star and door):
            continue
        key = f"{star}_{door}"
        if key in items:
            lines.append(f"第{g}宫")
            verdict = items[key].get("verdict", "")
            star_s = STAR_ABBR.get(star, star)
            door_s = door[0] if door else ""
            text = items[key].get("text", "")
            lines.append(f"{star_s}加{door_s}：{text} {verdict}".rstrip())
    return lines


# ------------------------------------------------------------
# 纯文本入口
# ------------------------------------------------------------
def format_qimen_chart(chart: dict) -> str:
    lines = []
    lines.extend(_format_header(chart))
    lines.extend(_format_palaces_text(chart))
    lines.append("")
    lines.append("标记：行1八神+空马；行2星伏/星反+九星|天盘干；"
                 "行3门迫/门伏/门反+八门|地盘干；行4隐干+隐八神|格局；"
                 "空亡假空×0.6/真空×0.2")
    lines.append(_format_time_day_relation(chart))
    lines.extend(_format_keying(chart))
    lines.extend(_format_gate_keying(chart))
    lines.extend(_format_star_gate_keying(chart))
    return "\n".join(lines)


# ------------------------------------------------------------
# HTML 表格版
# ------------------------------------------------------------
def format_qimen_html(chart: dict, standalone: bool = True) -> str:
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
        "标记：行1八神+空马；行2星伏/星反+九星|天盘干；"
        "行3门迫/门伏/门反+八门|地盘干；行4隐干+隐八神|格局；"
        "空亡假空×0.6/真空×0.2",
        _format_time_day_relation(chart),
    ]
    section_lines.extend(_format_keying(chart))
    section_lines.extend(_format_gate_keying(chart))
    section_lines.extend(_format_star_gate_keying(chart))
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


# ------------------------------------------------------------
# CLI
# ------------------------------------------------------------
def _cli():
    if len(sys.argv) < 2:
        print("用法: python3 format_qimen.py YYYY-MM-DDTHH:MM:SS "
              "[--html out.html] [day_offset]")
        return

    dt = datetime.datetime.fromisoformat(sys.argv[1])
    html_path = None
    day_offset = 49

    i = 2
    while i < len(sys.argv):
        a = sys.argv[i]
        if a == "--html" and i + 1 < len(sys.argv):
            html_path = sys.argv[i + 1]
            i += 2
        else:
            day_offset = int(a)
            i += 1

    from crosscheck import qimen_chart_full
    chart = qimen_chart_full(dt, day_offset)

    if html_path:
        Path(html_path).write_text(format_qimen_html(chart), encoding="utf-8")
        print(f"HTML 已写入: {html_path}")
        print("可用 LibreOffice Writer 打开该 HTML，表格绝对对齐；可另存为 .odt")
    else:
        print(format_qimen_chart(chart))


if __name__ == "__main__":
    _cli()
