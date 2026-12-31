#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
qimen_engine_calendar.py —— 奇门引擎 · 日期领域层

从 qimen_engine.py 拆出的独立领域实现：
  - lunar   农历六方法交叉验证
  - pillars 四柱干支四方交叉验证
  - jieqi   节气时间（sxtwl 后端）

依赖 qimen_engine_core.py 与 qimen_engine_stable.py，不依赖 qimen_engine.py。
拆分仅做代码搬迁，未改变算法与输出格式。

本次变更（2026-12）：
  - _lunar_classify：多后端预期分歧改用 DiffType.LUNAR_PEER（原 QIMEN_PEER）
  - _pillars_sxtwl：补 hour 返回值（getHourGZ）
  - _pillars_analyze：返回 (diffs, error_methods)；所有时段均比较时柱；
                      全后端失败时产出 UNKNOWN
  - _pillars_row / PILLARS_CSV_FIELDS：新增 error_methods
  - pillars_scan：汇总 error_backend_days
  - pillars_self_test：清理输出串中的 Tab
"""
from __future__ import annotations

import csv
import datetime
import json
import sys
from collections import Counter
from pathlib import Path

from qimen_engine_core import (
    TIANGAN, DIZHI, ADAPTERS, LUNAR_METHODS, check_available, lunar_table,
    year_gz_from_lunar_year, month_gz_from_lunar, day_gz_index,
    hour_gz_from_day_gan, gz_from_index, gz_to_index,
    DEFAULT_DAY_PILLAR_OFFSET, DEFAULT_LEAP_SWITCH_DAY, TERM_NAMES,
    _TABLE_OFFSET, _TABLE_ANCHOR_JDN, _table_months, _jdn_to_gregorian,
    table_leap_month,
)

from qimen_engine_stable import DiffType, write_report


# ============================================================
# 一、lunar / pillars / jieqi 子命令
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
        return DiffType.LUNAR_PEER
    if len(vals) < 6 and n >= 2 and dissenters <= {"cnlunar"}:
        return DiffType.LUNAR_DISPUTE if n >= 4 else DiffType.LUNAR_RANGE
    if errors_out_of_range:
        return DiffType.LUNAR_RANGE
    return DiffType.LUNAR_DISPUTE


def _lunar_gen_dates(mode):
    if mode == "full":
        cur = datetime.date(1900, 1, 31)
        end = datetime.date(2100, 12, 31)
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
    else:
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
                        if not _lunar_is_ok(e) and (
                            "支持范围" in str(e) or "早于 1900" in str(e)
                            or "1900-01-31" in str(e)
                            or "out of range" in str(e).lower()
                            or "IndexError" in str(e)))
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

    write_rows = rows if include_ok else [
        r for r in rows if not r["agree_all"] or r["error_methods"]]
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
# 二、pillars 子命令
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
    hg = d.getHourGZ(dt.hour)
    return (TIANGAN[yg.tg] + DIZHI[yg.dz],
            TIANGAN[mg.tg] + DIZHI[mg.dz],
            TIANGAN[dg.tg] + DIZHI[dg.dz],
            TIANGAN[hg.tg] + DIZHI[hg.dz])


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
        print("    注：晚子时日柱口径差异为『预期差异』，不计入 FAIL。"
              "（自实现不换日；部分后端 23 点换日）"
              " 如需统一口径请查看 _pillars_self_impl / _pillars_lunar_lite。")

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
    """返回 (diffs, error_methods)。

    - 日柱 / 时柱：所有时段都比；23 点时差异归 WAN_ZI_SHI（预期）
    - 年柱 / 月柱：口径分歧归 YEAR_BOUNDARY / CNLUNAR_SOLAR_TERM（预期）
    - 全后端失败（无任何日柱可比较）时产出 UNKNOWN
    """
    diffs = []
    late_zi = (dt.hour == 23)

    error_methods = [k for k, v in results.items()
                     if isinstance(v, tuple) and len(v) == 2 and v[0] == "ERROR"]

    days = {k: v[2] for k, v in results.items()
            if isinstance(v, tuple) and len(v) >= 4 and v[2]}
    if len(set(days.values())) > 1:
        if late_zi:
            diffs.append(("day_gz",
                          f"晚子时口径分歧（自实现不换日）: {days}",
                          DiffType.WAN_ZI_SHI))
        else:
            diffs.append(("day_gz", f"日柱不一致: {days}", DiffType.UNKNOWN))

    hours = {k: v[3] for k, v in results.items()
             if isinstance(v, tuple) and len(v) >= 4 and v[3]}
    if len(set(hours.values())) > 1:
        if late_zi:
            diffs.append(("hour_gz",
                          f"晚子时时柱口径分歧: {hours}",
                          DiffType.WAN_ZI_SHI))
        else:
            diffs.append(("hour_gz", f"时柱不一致: {hours}", DiffType.UNKNOWN))

    years = {k: v[0] for k, v in results.items()
             if isinstance(v, tuple) and len(v) >= 4 and v[0]}
    if len(set(years.values())) > 1:
        diffs.append(("year_gz", f"年柱口径分歧: {years}", DiffType.YEAR_BOUNDARY))

    months = {k: v[1] for k, v in results.items()
              if isinstance(v, tuple) and len(v) >= 4 and v[1]}
    if len(set(months.values())) > 1:
        diffs.append(("month_gz", f"月柱口径分歧: {months}",
                      DiffType.CNLUNAR_SOLAR_TERM))

    if error_methods and not days:
        diffs.append(("all_backends",
                      f"全部后端异常: {error_methods}",
                      DiffType.UNKNOWN))

    return diffs, error_methods


PILLARS_CSV_FIELDS = [
    "datetime", "year_gz", "month_gz", "day_gz", "hour_gz",
    "error_methods",
    "diff_count", "diffs", "anomaly_codes",
    "has_expected_diff", "has_non_expected_diff",
]


def _pillars_get(results, idx):
    v = results.get("自实现")
    if isinstance(v, (tuple, list)) and len(v) > idx:
        return v[idx]
    return None


def _pillars_row(dt, results, diffs, error_methods):
    return {
        "datetime": dt.isoformat(),
        "year_gz": _pillars_get(results, 0),
        "month_gz": _pillars_get(results, 1),
        "day_gz": _pillars_get(results, 2),
        "hour_gz": _pillars_get(results, 3),
        "error_methods": ";".join(error_methods),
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
    error_backend_days = 0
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
        diffs, error_methods = _pillars_analyze(dt, results)
        if error_methods:
            error_backend_days += 1
        for field, detail, dtype in diffs:
            diff_counter[dtype.value] += 1
        has_non_expected = any(not t.is_expected for _, _, t in diffs)
        row = _pillars_row(dt, results, diffs, error_methods)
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
        "error_backend_days": error_backend_days,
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
    if error_backend_days:
        print(f"存在异常后端的天数: {error_backend_days}")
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
# 三、jieqi 子命令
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
        (2024, "立春", 2, 4, 16, 27),
        (2024, "春分", 3, 20, 11, 6),
        (2024, "夏至", 6, 21, 4, 50),
        (2024, "冬至", 12, 21, 17, 20),
    ]
    all_ok = True
    for year, name, m, d, h, mi in expected:
        tidx = TERM_NAMES.index(name)
        got = _term_time_sxtwl(year, tidx)
        if got is None:
            print(f"  {year} {name}: 未找到")
            all_ok = False
            continue
        diff_min = abs((got - datetime.datetime(year, m, d, h, mi)).total_seconds()) / 60.0
        ok = diff_min <= 2.0
        mark = "OK" if ok else "FAIL"
        print(f"  {year} {name}: 实算={got.strftime('%Y-%m-%d %H:%M:%S')} "
              f"期望={h:02d}:{mi:02d} 差 {diff_min:.1f}分 {mark}")
        if not ok:
            all_ok = False
    print(f"自检结果: {'PASS' if all_ok else 'FAIL'}")
    return all_ok


def cmd_jieqi(args):
    if args.self_test or args.mode == "self-test":
        return jieqi_self_test(args)
    print("用法: jieqi --self-test", file=sys.stderr)
    sys.exit(1)
