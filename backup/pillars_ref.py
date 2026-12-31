#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pillars_ref.py —— 四柱四方交叉验证参考实现（从 天干地支compare.py 抽取，供 crosscheck.py 复用）。

后端: lunar-lite / cnlunar / 自实现 / sxtwl
口径:
  - 年柱：农历正月初一为界
  - 月柱：农历月；闰月过十五后（十六起）归入下一个农历月（LEAP_SWITCH_DAY）
  - 日柱：儒略日连续计数，00:00 为日柱分界点（DAY_PILLAR_OFFSET=49）
  - 时柱：五鼠遁；早晚子时均用当天日干
  - lunar-lite 显式 year_divide="normal", month_divide="normal"
  - cnlunar 月柱为节气月口径，只作参考列（差异为预期）
"""
from __future__ import annotations
import datetime
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional

# ============================================================
# 常量
# ============================================================
TIANGAN = "甲乙丙丁戊己庚辛壬癸"
DIZHI = "子丑寅卯辰巳午未申酉戌亥"

DEFAULT_DAY_PILLAR_OFFSET = 49
DEFAULT_LEAP_SWITCH_DAY = 16


# ============================================================
# 差异类型枚举
# ============================================================
class DiffType(Enum):
    WAN_ZI_SHI = "晚子时换日口径分歧"
    CNLUNAR_SOLAR_TERM = "cnlunar节气月柱口径分歧（预期）"
    LEAP_CHECKPOINT = "闰月口径分歧（检查点）"
    YEAR_BOUNDARY = "年柱分界口径分歧"
    SUSPECTED_ERROR = "疑似错误"
    UNKNOWN = "待核查"

    @property
    def is_expected(self) -> bool:
        return self in (DiffType.WAN_ZI_SHI, DiffType.CNLUNAR_SOLAR_TERM)


# ============================================================
# 数据结构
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


@dataclass(frozen=True)
class Diff:
    pillar: str
    detail: str
    diff_type: DiffType

    @property
    def is_expected(self) -> bool:
        return self.diff_type.is_expected


# ============================================================
# 干支基础函数
# ============================================================
def gz_from_index(idx: int) -> str:
    idx %= 60
    return TIANGAN[idx % 10] + DIZHI[idx % 12]


def gz_to_index(gz: str) -> int:
    for i in range(60):
        if TIANGAN[i % 10] + DIZHI[i % 12] == gz:
            return i
    raise ValueError(f"无效干支: {gz}")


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


def day_gz_from_datetime(dt: datetime.datetime, offset: int) -> str:
    d = dt.date()
    a = (14 - d.month) // 12
    y = d.year + 4800 - a
    m = d.month + 12 * a - 3
    jdn = (d.day + (153 * m + 2) // 5 + 365 * y + y // 4
           - y // 100 + y // 400 - 32045)
    return gz_from_index((jdn + offset) % 60)


def hour_gz_from_day_gan(day_gan_idx: int, hour: int) -> str:
    zhi_idx = ((hour + 1) // 2) % 12
    zi_gan = (day_gan_idx % 5) * 2
    gan_idx = (zi_gan + zhi_idx) % 10
    return TIANGAN[gan_idx] + DIZHI[zhi_idx]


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


# ============================================================
# 后端基类
# ============================================================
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


# ============================================================
# 后端注册与比较
# ============================================================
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

    # 月柱：农历月口径内部比较
    lunar_vals = {}
    for name in ("lunar-lite", "自实现"):
        r = records.get(name)
        if r and r.ok and r.month:
            lunar_vals[name] = r.month
    if len(lunar_vals) > 1 and len(set(lunar_vals.values())) > 1:
        diffs.append(("month", f"农历月口径内部不一致: {lunar_vals}", None))

    # cnlunar 节气月参考
    cn = records.get("cnlunar")
    if cn and cn.ok and cn.month:
        lunar_set = set(lunar_vals.values())
        if lunar_set and cn.month not in lunar_set:
            diffs.append((
                "month",
                f"cnlunar节气月={cn.month}; 农历月={lunar_vals}",
                DiffType.CNLUNAR_SOLAR_TERM,
            ))

    # 日柱：四方
    day_vals = {}
    for name in ("lunar-lite", "cnlunar", "自实现", "sxtwl"):
        r = records.get(name)
        if r and r.ok and r.day:
            day_vals[name] = r.day
    if len(day_vals) > 1 and len(set(day_vals.values())) > 1:
        diffs.append(("day", f"{day_vals}", None))

    # 年柱、时柱：三方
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
