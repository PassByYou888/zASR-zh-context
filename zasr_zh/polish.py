# -*- coding: utf-8 -*-
"""中文润色：确定性、可关闭、保守改写。

不是大模型改写器，不编造内容；只做可解释的规范化：
- 去口语赘词（嗯/呃/句首“那个，”“就是说，”）
- 数字/时间/百分比规范化（十岁→10岁，五万元→50000元，下午三点半→下午3点半）
- 标点修复、按连接词断句、补句末标点
- 保持原意；所有阶段变化写入 changes 便于对照。
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import re

try:
    import cn2an
except Exception:  # pragma: no cover
    cn2an = None


@dataclass
class PolishOptions:
    remove_fillers: bool = True
    normalize_numbers: bool = True
    fix_punctuation: bool = True
    add_clause_breaks: bool = True
    terminal_punctuation: bool = True

    @classmethod
    def from_mapping(cls, data: dict | None) -> "PolishOptions":
        data = data or {}
        return cls(**{k: bool(data[k]) for k in cls.__dataclass_fields__ if k in data})


_CN_NUM = "零〇一二两三四五六七八九十百千万亿点"
_MEASURE = (
    "万元|亿元|美元|元|岁|人|名|位|次|份|条|辆|座|层|间|家|张|台|套|天|年|个月|"
    "小时|分钟|秒|公里|千米|厘米|毫米|米|英里|英尺|英寸|公斤|千克|克|吨|升|毫升|度|倍|%"
)
_TIME_PERIODS = ("上午", "下午", "中午", "晚上", "凌晨", "早上", "傍晚")


def _cn2num(token: str):
    if cn2an is None:
        return None
    try:
        value = cn2an.cn2an(token, "smart")
    except Exception:
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def _num_to_text(token: str) -> str:
    value = _cn2num(token)
    if value is None:
        return token
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def _remove_fillers(s: str) -> str:
    # 句首/句中的明确语气词；不碰“额”作名词（额头）的情形，除非句首或标点后
    s = re.sub(r"[嗯呃]+[，,、\s]*", "", s)
    # “额”只在其后有停顿标点时按语气词删除，避免误删“额头上”
    s = re.sub(r"(^|[。！？；，,\n])额+[，,、\s]+", r"\1", s)
    # 有标点隔离的口头禅才删，避免误删“那个项目”“就是说法的”
    s = re.sub(r"(^|[。！？；，,\n])(?:那个|就是说)[，,]\s*", r"\1", s)
    s = re.sub(r"(^|[。！？；，,\n])(?:那个|就是说)(?=(?:我们|你们|他们|咱们|我|你|他|她))", r"\1", s)
    s = re.sub(r"(这个){2,}", "这个", s)
    s = re.sub(r"(然后){2,}", "然后", s)
    s = re.sub(r"^[，,、；;：:\s]+", "", s)
    return s


def _normalize_numbers(s: str) -> str:
    # 百分之三十 -> 30%
    def pct(m):
        v = _cn2num(m.group(1))
        if v is None:
            return m.group(0)
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return f"{v}%"
    s = re.sub(r"百分之([" + _CN_NUM + r"]+)", pct, s)

    # 时间：下午三点半 -> 下午3点半；三点十五分 -> 3点15分；单独“一点”不动
    def time_repl(m):
        period, hour_s, minute_s = m.group(1) or "", m.group(2), m.group(3) or ""
        hour = _cn2num(hour_s)
        has_minute = bool(minute_s)
        looks_time = bool(period) or has_minute or hour_s.endswith("点") or len(hour_s) > 1
        if hour_s in ("一", "两", "二", "三", "四", "五", "六", "七", "八", "九", "十") and not (period or has_minute):
            return m.group(0)
        if not looks_time:
            return m.group(0)
        if hour is None:
            h_out = hour_s
        else:
            if isinstance(hour, float) and hour.is_integer():
                hour = int(hour)
            h_out = str(hour)
        min_out = minute_s
        if minute_s == "半":
            min_out = "半"
        elif minute_s in ("钟", "点钟"):
            min_out = "点钟"
        elif minute_s.endswith("分"):
            body = minute_s[:-1]
            v = _cn2num(body)
            if v is not None:
                if isinstance(v, float) and v.is_integer():
                    v = int(v)
                min_out = f"{v}分"
        elif minute_s and re.match(r"^[" + _CN_NUM + r"]+$", minute_s):
            v = _cn2num(minute_s)
            if v is not None:
                min_out = str(int(v) if isinstance(v, float) and v.is_integer() else v)
        return f"{period}{h_out}点{min_out}"
    s = re.sub(
        r"(" + "|".join(_TIME_PERIODS) + r")?([" + _CN_NUM + r"\d]{1,2})点((?:半|点钟?|[" + _CN_NUM + r"]{1,4}分?)?)",
        time_repl,
        s,
    )

    # 数量 + 单位：三十岁 -> 30岁，五万元 -> 50000元，一百二十公里 -> 120公里
    def measure_repl(m):
        tok = m.group(1)
        v = _cn2num(tok)
        if v is None:
            return m.group(0)
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v)
    s = re.sub(r"([" + _CN_NUM + r"]+)(?=(?:" + _MEASURE + r"))", measure_repl, s)
    return s


def _fix_punctuation(s: str) -> str:
    # ASR 分段换行在润色时视作句界，避免整段无标点
    if "\n" in s or "\r" in s:
        parts = [p.strip() for p in re.split(r"[\r\n]+", s) if p.strip()]
        joined = ""
        for p in parts:
            if joined and joined[-1] not in "。！？；：，":
                joined += "。"
            joined += p
        s = joined
    # 数字小数点不改成句号
    s = s.replace("％", "%").replace("…", "…")
    s = re.sub(r"(?<!\d)\.(?!\d)", "。", s)
    s = s.replace("?", "？").replace("!", "！").replace(";", "；")
    # 逗号/冒号：只在中文或数字周围改为全角，避免动英文 URL/时间
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s*,\s*", "，", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s*:\s*", "：", s)
    s = re.sub(r"\s+([，。！？；：、])", r"\1", s)
    s = re.sub(r"([，、])([，。！？；：])+", r"\2", s)
    s = re.sub(r"。+", "。", s)
    s = re.sub(r"，+", "，", s)
    s = re.sub(r"^[，、；：。]+", "", s)
    return s


def _add_clause_breaks(s: str) -> str:
    markers = "然后|另外|接下来|此外|所以|但是|不过|而且|最后"
    pattern = re.compile(r"([^，。！？；,.!?;]{6,}?)(" + markers + ")")

    def repl(m):
        head, marker = m.group(1), m.group(2)
        # 不要重复插逗号；也不拆“最后”等若前面是标点
        return head + "，" + marker
    prev = None
    # 最多两轮，避免长句里连接词连续递归
    for _ in range(2):
        prev = s
        s = pattern.sub(repl, s)
        if s == prev:
            break
    return s


def polish_text(text: str, options: PolishOptions | dict | None = None) -> dict:
    text = text or ""
    opts = options if isinstance(options, PolishOptions) else PolishOptions.from_mapping(options)
    original = text
    s = text
    changes = []

    def step(stage: str, fn):
        nonlocal s
        before = s
        s = fn(s)
        s = re.sub(r"[ \t]+", " ", s).strip()
        if s != before:
            changes.append({"stage": stage, "before": before, "after": s})

    if opts.remove_fillers:
        step("remove_fillers", _remove_fillers)
    if opts.normalize_numbers:
        step("normalize_numbers", _normalize_numbers)
    if opts.fix_punctuation:
        step("fix_punctuation", _fix_punctuation)
    if opts.add_clause_breaks:
        step("add_clause_breaks", _add_clause_breaks)
    if opts.terminal_punctuation and s:
        if s[-1] in "，、；：,;:":
            s = s[:-1] + "。"
        elif s[-1] not in "。！？…）】》”\"":
            s += "。"

    return {
        "ok": True,
        "original": original,
        "text": s,
        "changed": s != original,
        "changes": changes,
        "options": asdict(opts),
    }