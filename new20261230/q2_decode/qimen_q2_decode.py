#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qimen_q2_decode.py —— Q2 完整九宫编码解码器（纯翻译，不重算排盘）
纯标准库，零依赖。读取 Q2 行文本，输出精简排盘。

用法:
  python3 qimen_q2_decode.py q2_2027Q1.txt [时间]
  python3 qimen_q2_decode.py q2_2027Q1.txt 2027-01-01 00:01
  无参数时读 q2_2027Q1.txt 中"当前时间"最接近的一条（按 HH:MM 匹配到采样点）
"""
from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

# ---- Q2 枚举（与 qimen_engine_stable._Q2_* 完全一致）----
_Q2_SHEN = ["无", "值符", "螣蛇", "太阴", "六合", "白虎", "玄武", "九地", "九天"]
_Q2_XING = ["无", "天蓬", "天芮", "天冲", "天辅", "天禽", "天心", "天柱", "天任", "天英"]
_Q2_MEN  = ["无", "开门", "休门", "生门", "伤门", "杜门", "景门", "死门", "惊门"]
_Q2_GAN  = ["无", "甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]

GOD_ABBR = {"值符": "符", "螣蛇": "蛇", "太阴": "阴", "六合": "六",
            "白虎": "白", "玄武": "玄", "九地": "地", "九天": "天"}
STAR_ABBR = {"天蓬": "蓬", "天任": "任", "天冲": "冲", "天辅": "辅",
             "天英": "英", "天芮": "芮", "天柱": "柱", "天心": "心",
             "天禽": "禽"}
GONG_NAME = {1: "坎", 2: "坤", 3: "震", 4: "巽", 5: "中",
             6: "乾", 7: "兑", 8: "艮", 9: "离"}

CELL_WIDTH = 23
SLOT_LEFT = 13
SLOT_RIGHT = 10
MARK_WIDTH = 5


# ---- 解码 ----
def decode_global(gval: int) -> dict:
    return {
        "ver": (gval >> 20) & 0xF,
        "yang": ((gval >> 19) & 1) == 1,
        "ju": (gval >> 15) & 0xF,
        "zhifu_star_target": (gval >> 11) & 0xF,
        "zhishi_target": (gval >> 7) & 0xF,
        "xun_idx": (gval >> 3) & 0xF,
        "xun_sym": _Q2_GAN[(gval >> 3) & 0xF] if ((gval >> 3) & 0xF) < len(_Q2_GAN) else "",
        "fuyin": ((gval >> 2) & 1) == 1,
        "fanyin": ((gval >> 1) & 1) == 1,
    }


def decode_palace(pval: int) -> dict:
    return {
        "shen": _Q2_SHEN[(pval >> 44) & 0xF],
        "xing1": _Q2_XING[(pval >> 40) & 0xF],
        "xing2": _Q2_XING[(pval >> 36) & 0xF],
        "men": _Q2_MEN[(pval >> 32) & 0xF],
        "tian1": _Q2_GAN[(pval >> 28) & 0xF],
        "tian2": _Q2_GAN[(pval >> 24) & 0xF],
        "di1": _Q2_GAN[(pval >> 20) & 0xF],
        "di2": _Q2_GAN[(pval >> 16) & 0xF],
        "hidden": _Q2_GAN[(pval >> 12) & 0xF],
        "yin_shen": _Q2_SHEN[(pval >> 8) & 0xF],
        "kong": (pval >> 7) & 1,
        "ma": (pval >> 6) & 1,
        "xing_fu": (pval >> 5) & 1,
        "xing_fan": (pval >> 4) & 1,
        "men_po": (pval >> 3) & 1,
        "men_fu": (pval >> 2) & 1,
        "men_fan": (pval >> 1) & 1,
    }


def parse_q2_line(line: str):
    parts = line.strip().split("|")
    if len(parts) != 6 or parts[0] != "Q2":
        return None
    _, dt, day_gz, hour_gz, term, hexs = parts
    hexs = hexs[2:] if hexs.startswith("0x") else hexs
    data = bytes.fromhex(hexs)
    if len(data) != 57:
        return None
    g = decode_global(int.from_bytes(data[:3], "big"))
    palaces = {}
    for i, gno in enumerate(range(1, 10)):
        pval = int.from_bytes(data[3 + i * 6:3 + (i + 1) * 6], "big")
        palaces[gno] = decode_palace(pval)
    return {
        "datetime": dt, "day_gz": day_gz, "hour_gz": hour_gz, "term": term,
        "global": g, "palaces": palaces,
    }


# ---- 排版（与现有紧凑九宫格同宽）----
def _char_w(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def _dw_str(s: str) -> int:
    return sum(_char_w(c) for c in s)


def _fit_left(s: str, width: int) -> str:
    s = "" if s is None else s.replace("○", "空")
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
    s = "" if s is None else s.replace("○", "空")
    w = _dw_str(s)
    if w > width:
        return _fit_left(s, width)
    return " " * (width - w) + s


def _prefix_mark(mark: str) -> str:
    if not mark:
        return " " * MARK_WIDTH
    return _fit_left(mark, MARK_WIDTH)


def _star_mark(p: dict) -> str:
    if p["xing_fu"]:
        return "星伏"
    if p["xing_fan"]:
        return "星反"
    return ""


def _gate_mark(p: dict) -> str:
    if p["men_po"]:
        return "门迫"
    if p["men_fu"]:
        return "门伏"
    if p["men_fan"]:
        return "门反"
    return ""


def _star_str(p: dict) -> str:
    x1, x2 = p["xing1"], p["xing2"]
    if x2 and x2 != "无":
        # 禽芮类：xing2 是寄星
        if x1 == "天禽":
            return f"禽{STAR_ABBR.get(x2, x2)}"
        if x2 == "天禽":
            return f"{STAR_ABBR.get(x1, x1)}禽"
        return STAR_ABBR.get(x1, x1) + STAR_ABBR.get(x2, x2)
    if x1 == "无":
        return ""
    return x1


def _tian_str(p: dict) -> str:
    t1, t2 = p["tian1"], p["tian2"]
    out = t1 if t1 != "无" else ""
    if t2 and t2 != "无":
        out = f"{out}+{t2}" if out else t2
    return out


def _di_str(p: dict) -> str:
    d1, d2 = p["di1"], p["di2"]
    out = d1 if d1 != "无" else ""
    if d2 and d2 != "无":
        out = f"{out}+{d2}" if out else d2
    return out


def _cell_lines(gno: int, p: dict) -> list:
    markers = ""
    if p["kong"]:
        markers += "空"
    if p["ma"]:
        markers += "马"

    if gno == 5:
        # 中宫：天禽 + 原始中五干；无八神/门/隐神
        di = _di_str(p) or "　"
        r1 = (_prefix_mark("") + _fit_left("中", SLOT_LEFT - MARK_WIDTH)
              + _fit_right(markers, SLOT_RIGHT))
        r2 = (_prefix_mark("") + _fit_left("天禽", SLOT_LEFT - MARK_WIDTH)
              + _fit_right("", SLOT_RIGHT))
        r3 = (_prefix_mark("") + _fit_left("　", SLOT_LEFT - MARK_WIDTH)
              + _fit_right("", SLOT_RIGHT))
        # 行4 删除 → 中宫只出 3 行
        return [r1, r2, r3]

    shen = p["shen"] if p["shen"] != "无" else ""
    star = _star_str(p)
    tian = _tian_str(p)
    door = p["men"] if p["men"] != "无" else ""
    di = _di_str(p)

    r1 = (_prefix_mark("") + _fit_left(shen, SLOT_LEFT - MARK_WIDTH)
          + _fit_right(markers, SLOT_RIGHT))
    r2 = (_prefix_mark(_star_mark(p)) + _fit_left(star, SLOT_LEFT - MARK_WIDTH)
          + _fit_right(tian, SLOT_RIGHT))
    r3 = (_prefix_mark(_gate_mark(p)) + _fit_left(door, SLOT_LEFT - MARK_WIDTH)
          + _fit_right(di, SLOT_RIGHT))
    return [r1, r2, r3]


def format_min(chart: dict) -> str:
    dt = chart["datetime"].replace(" ", " ").strip()
    # 2027-01-01 00:01 → 2027-1-1 00:01
    try:
        y, m, d = dt.split(" ")[0].split("-")
        hm = dt.split(" ")[1]
        dts = f"{int(y)}-{int(m)}-{int(d)} {hm}"
    except Exception:
        dts = dt

    g = chart["global"]
    palaces = chart["palaces"]

    # 值符星名：从落宫读 xing1（主星）；值使门名：值符星本宫对应门
    _STAR_TO_HOME = {"天蓬": 1, "天任": 8, "天冲": 3, "天辅": 4,
                     "天英": 9, "天芮": 2, "天柱": 7, "天心": 6}
    _GATE_HOME = {1: "休门", 8: "生门", 3: "伤门", 4: "杜门",
                  9: "景门", 2: "死门", 7: "惊门", 6: "开门"}
    zf_g = g["zhifu_star_target"]
    zs_g = g["zhishi_target"]
    zf_name = ""
    zs_name = ""
    if 1 <= zf_g <= 9:
        pz = palaces[zf_g]
        zf_name = pz["xing1"] if pz["xing1"] != "无" else (pz["xing2"] if pz["xing2"] != "无" else "")
    if zf_name in _STAR_TO_HOME:
        zs_name = _GATE_HOME.get(_STAR_TO_HOME[zf_name], "")
    if not zs_name and 1 <= zs_g <= 9:
        zs_name = palaces[zs_g]["men"]

    lines = []
    lines.append(dts)
    lines.append(f"{chart['day_gz']} {chart['hour_gz']}")
    lines.append(f"直符：{zf_name}　直使：{zs_name}")
    lines.append(f"伏吟：{'是' if g['fuyin'] else '否'}　反吟：{'是' if g['fanyin'] else '否'}")

    layout = [[4, 9, 2], [3, 5, 7], [8, 1, 6]]
    border = "+" + "+".join(["-" * CELL_WIDTH] * 3) + "+"
    lines.append(border)
    for row in layout:
        cells = [_cell_lines(gno, palaces[gno]) for gno in row]
        for s in range(3):
            lines.append("|" + "|".join(cells[c][s] for c in range(3)) + "|")
        lines.append(border)
    return "\n".join(lines)


def load_q2(path: str):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("Q2|"):
            c = parse_q2_line(line)
            if c:
                rows.append(c)
    return rows


def _pick(rows, target_dt: str = None):
    if not rows:
        return None
    if target_dt:
        for r in rows:
            if r["datetime"] == target_dt:
                return r
        # 没精确匹配则取最近的
        from datetime import datetime
        t = datetime.fromisoformat(target_dt)
        return min(rows, key=lambda r: abs((datetime.fromisoformat(r["datetime"]) - t).total_seconds()))
    # 无目标：按当前时间的 HH:MM 找当天最近采样
    import datetime as _dt
    now = _dt.datetime.now()
    # 只按 HH:MM 选（跨日不处理）
    hm = now.strftime("%H:%M")
    cands = [r for r in rows if r["datetime"][11:16] == hm]
    if cands:
        return cands[0]
    # 否则按 HH:MM 最接近
    def _m(r):
        h, m = int(r["datetime"][11:13]), int(r["datetime"][14:16])
        return abs(h * 60 + m - (now.hour * 60 + now.minute))
    return min(rows, key=_m)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path = "q2_2027Q1.txt"
    target = None
    if len(argv) >= 1:
        path = argv[0]
    if len(argv) >= 3:
        target = f"{argv[1]} {argv[2]}"
    elif len(argv) == 2:
        target = argv[1]
    rows = load_q2(path)
    chart = _pick(rows, target)
    if not chart:
        print(f"无可用 Q2 行: {path}", file=sys.stderr)
        return 1
    print(format_min(chart))
    return 0


if __name__ == "__main__":
    sys.exit(main())
