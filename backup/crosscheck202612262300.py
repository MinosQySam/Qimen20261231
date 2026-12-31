#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
crosscheck.py —— 多领域交叉验证统一框架（差量细化版）

领域:
  qimen   —— 奇门遁甲（转宫层 + 真实 step 推导，严格拆补）【完整】
  jieqi   —— 节气（sxtwl 后端）【简化，供奇门定局】
  pillars —— 四柱干支（核心函数，供奇门使用）【简化】
  lunar   —— 农历【占位，第二步移植】

本版改动:
  - Diff 数据类新增 meta 字段（结构化差量）
  - QIMEN_SUPER_GOD 的 detail 写入差量方向与大小
  - 扫描统计 super_god_delta（mode × 差量分布），写入 summary

用法:
  python3 crosscheck.py qimen --self-test
  python3 crosscheck.py qimen 2026-12-26T14:30
  python3 crosscheck.py qimen scan 2024-01-01 2024-12-31 --include-ok
  python3 crosscheck.py jieqi --self-test
  python3 crosscheck.py pillars 2026-12-26T14:30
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
    QIMEN_SUPER_GOD = "超神/接气与严格拆补口径分歧（预期）"

    @property
    def is_expected(self) -> bool:
        return self in (DiffType.QIMEN_PEER, DiffType.QIMEN_SUPER_GOD)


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
        "zhifu_star": zhifu_star,
        "zhifu_palace": zhifu_palace,
        "zhishi_gate": zhishi_gate,
        "zhishi_palace": zhifu_palace,
        "zhishi_target": zhishi_target,
        "step_star": step_star,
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

    return {
        "datetime": dt.isoformat(timespec="minutes"),
        "day_gz": gz_from_index(day_idx),
        "hour_gz": gz_from_index(hour_idx),
        "term": term_name,
        "term_time": term_dt.isoformat(timespec="seconds"),
        "info": info,
        "zhifu_star_target": zhifu_star_target,
        "star_formula": f_star,
        "star_bubble": b_star,
        "gate_formula": f_gate,
        "gate_bubble": b_gate,
        "gods": gods,
    }


# ============================================================
# 奇门对比
# ============================================================
def _palace_diff(a: dict, b: dict) -> list:
    return [(p, a.get(p), b.get(p)) for p in RING if a.get(p) != b.get(p)]


def _extract_peer_ju(peer):
    """从 tianzhi-core 返回结构提取 (ju_val, mode, raw)。
    兼容单层 {"ju": 4} 与嵌套 {"ju": {"ju": 4, "mode": "超神"}}。"""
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


def _call_peer(dt_iso: str):
    try:
        from tianzhi_core import qimen as tq
    except ImportError:
        return None
    dt = datetime.datetime.fromisoformat(dt_iso)
    for attr in ("qiju", "pan", "chart", "ju"):
        fn = getattr(tq, attr, None)
        if fn is None:
            continue
        try:
            return fn(dt)
        except Exception:
            continue
    return None


def compare_qimen(chart: dict) -> list:
    diffs = []

    star_diff = _palace_diff(chart["star_formula"], chart["star_bubble"])
    if star_diff:
        diffs.append(Diff("qimen", "star_rotation",
                          f"公式法≠冒泡法: {star_diff}",
                          DiffType.QIMEN_ROTATION))

    gate_diff = _palace_diff(chart["gate_formula"], chart["gate_bubble"])
    if gate_diff:
        diffs.append(Diff("qimen", "gate_rotation",
                          f"公式法≠冒泡法: {gate_diff}",
                          DiffType.QIMEN_ROTATION))

    peer = _call_peer(chart["datetime"])
    if peer is not None:
        peer_ju, peer_mode, peer_raw = _extract_peer_ju(peer)
        self_ju = chart["info"]["ju"]

        if peer_ju is None:
            diffs.append(Diff(
                "qimen", "peer_unparsed",
                f"旁证结构不可解析（类型={type(peer).__name__}）: {peer}",
                DiffType.UNKNOWN,
            ))
        elif int(peer_ju) == int(self_ju):
            pass  # 局数一致，不报
        else:
            delta = int(peer_ju) - int(self_ju)   # 旁证 - 自实现
            detail = (f"自实现(严格拆补)={self_ju} "
                      f"旁证({peer_mode or '未知口径'})={peer_ju} "
                      f"差={delta:+d}")
            if peer_mode in ("超神", "接气", "置闰"):
                diffs.append(Diff(
                    "qimen", "ju", detail, DiffType.QIMEN_SUPER_GOD,
                    meta={"delta": delta, "mode": peer_mode,
                          "self_ju": int(self_ju), "peer_ju": int(peer_ju)},
                ))
            else:
                diffs.append(Diff(
                    "qimen", "ju", detail, DiffType.QIMEN_PEER,
                    meta={"delta": delta, "mode": peer_mode,
                          "self_ju": int(self_ju), "peer_ju": int(peer_ju)},
                ))

    return diffs


QIMEN_CSV_FIELDS = [
    "datetime", "day_gz", "hour_gz", "term", "term_time",
    "dun", "ju", "yuan", "xun_shou",
    "zhifu_star", "zhifu_palace", "zhishi_gate", "zhishi_palace",
    "zhishi_target", "shigan_palace", "zhifu_star_target",
    "step_star", "step_gate",
    "star_formula", "star_bubble", "gate_formula", "gate_bubble", "gods",
    "diff_count", "diffs",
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
            if k == "super_god_delta":
                f.write("超神/接气差量分布（旁证-自实现，按 mode×delta）:\n")
                if not v:
                    f.write("  (无)\n")
                else:
                    for key, cnt in sorted(v.items()):
                        f.write(f"  {key}: {cnt}\n")
            else:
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
    super_god_delta = Counter()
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
            if df.diff_type == DiffType.QIMEN_SUPER_GOD and df.meta:
                key = f"{df.meta.get('mode', '?')} | 差{df.meta.get('delta', 0):+d}"
                super_god_delta[key] += 1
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
        "super_god_delta": dict(super_god_delta),
        "include_ok": args.include_ok,
    }, prefix=prefix)

    print(f"扫描完成：{total} 天 (每日 {args.hour:02d}:30)")
    if diff_counter:
        print(f"差异统计: {dict(diff_counter)}")
    else:
        print("差异统计: 无")
    if super_god_delta:
        print("超神/接气差量分布（旁证-自实现）:")
        for key, cnt in sorted(super_god_delta.items()):
            print(f"  {key}: {cnt}")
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
# jieqi 子命令
# ============================================================
def cmd_jieqi(args):
    print("jieqi 子命令（简化版，sxtwl 后端）")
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
# pillars 子命令
# ============================================================
def cmd_pillars(args):
    rest = args.rest or []
    if not rest:
        print("用法: python3 crosscheck.py pillars 2026-12-26T14:30")
        return
    dt = datetime.datetime.fromisoformat(rest[0])
    day_idx = day_gz_index(dt, args.day_offset)
    hour_idx = hour_gz_index(dt, day_idx)
    print(f"时间: {dt.isoformat()}")
    print(f"  日柱: {gz_from_index(day_idx)}")
    print(f"  时柱: {gz_from_index(hour_idx)}")
    print("（完整四方交叉验证待第二步移植 compare.py）")


# ============================================================
# lunar 子命令
# ============================================================
def cmd_lunar(args):
    print("lunar 子命令：第一步占位，第二步移植 阴历润月cross_check.py 的 6 方法")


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

    p = sub.add_parser("pillars", help="四柱干支")
    p.add_argument("rest", nargs="*")
    p.add_argument("--day-offset", type=int, default=DEFAULT_DAY_OFFSET)

    l = sub.add_parser("lunar", help="农历（占位）")
    l.add_argument("rest", nargs="*")
    l.add_argument("--mode", default="sample")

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
            print("  tianzhi-core: 可用（奇门旁证）")
        except ImportError:
            print("  tianzhi-core: 不可用（奇门旁证跳过）")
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
