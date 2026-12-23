# -*- coding: utf-8 -*-
"""轻量拼音规范化：忽略声调，并对常见普通话模糊音做归并。

只做音系相似度判断，不负责改写文本。中文识别常见同音/近音错误
（zh/z、ch/c、sh/s、n/l、an/ang、en/eng、in/ing 等）在这里归并，
供上下文纠错器做候选生成。
"""
from __future__ import annotations
from functools import lru_cache
from pypinyin import lazy_pinyin


def is_han(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def is_han_text(text: str) -> bool:
    return bool(text) and all(is_han(ch) for ch in text)


@lru_cache(maxsize=8192)
def syllable_key(py: str) -> str:
    """把一个无声调拼音音节转成模糊音 key。"""
    s = (py or "").strip().lower().replace("v", "u").replace("ü", "u")
    if not s:
        return s
    # 声母模糊：翘舌/平舌、n/l
    if s.startswith("zh"):
        s = "z" + s[2:]
    elif s.startswith("ch"):
        s = "c" + s[2:]
    elif s.startswith("sh"):
        s = "s" + s[2:]
    elif s.startswith("n"):
        s = "l" + s[1:]
    # 韵母模糊：先长后短，避免 iang 被 ang 规则截断
    for src, dst in (
        ("iang", "ian"),
        ("uang", "uan"),
        ("iong", "ion"),
        ("ang", "an"),
        ("eng", "en"),
        ("ing", "in"),
        ("ong", "on"),
    ):
        if s.endswith(src):
            s = s[: -len(src)] + dst
            break
    return s


@lru_cache(maxsize=8192)
def char_syllable_key(ch: str) -> str | None:
    """单个汉字 -> 模糊音节 key；非汉字返回 None。"""
    if not ch or len(ch) != 1 or not is_han(ch):
        return None
    pys = lazy_pinyin(ch, style=0, errors="ignore")
    if not pys:
        return None
    return syllable_key(pys[0])


@lru_cache(maxsize=16384)
def han_syllables(text: str) -> tuple[str, ...]:
    """纯汉字串 -> 模糊音节元组。非纯汉字串返回空元组。"""
    if not is_han_text(text):
        return ()
    pys = lazy_pinyin(text, style=0, errors="ignore")
    if not pys:
        return ()
    return tuple(syllable_key(p) for p in pys)


def syllable_similarity(a: str, b: str) -> float:
    """两个汉字符串的音节级相似度，0..1。

    同长度要求逐位模糊音相同（1.0）才视为强匹配；
    这里返回逐位相等比例，供调用方设置阈值。
    """
    sa, sb = han_syllables(a), han_syllables(b)
    if not sa or not sb:
        return 0.0
    if len(sa) == len(sb):
        return sum(1 for x, y in zip(sa, sb) if x == y) / len(sa)
    # 长度不同时用编辑距离衡量音节序列
    n, m = len(sa), len(sb)
    prev = list(range(m + 1))
    for i, x in enumerate(sa, 1):
        cur = [i]
        for j, y in enumerate(sb, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if x == y else 1)))
        prev = cur
    return max(0.0, 1.0 - prev[m] / max(n, m))


def one_edit_apart(a: str, b: str) -> bool:
    """判定两个音节的模糊音序列是否只差一次插/删/替换。"""
    sa, sb = han_syllables(a), han_syllables(b)
    if not sa or not sb or abs(len(sa) - len(sb)) > 1:
        return False
    if len(sa) == len(sb):
        return sum(1 for x, y in zip(sa, sb) if x != y) == 1
    if len(sa) > len(sb):
        sa, sb = sb, sa
    i = j = 0
    skipped = False
    while i < len(sa) and j < len(sb):
        if sa[i] == sb[j]:
            i += 1
            j += 1
        elif skipped:
            return False
        else:
            skipped = True
            j += 1
    return True