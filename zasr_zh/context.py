# -*- coding: utf-8 -*-
"""可参照上下文纠错：热词/实体表 + 参考文本 + 前几轮对话。

设计原则：
- 只做“音近纠错”与“别名到规范名”替换，不自由改写句子。
- 已经是热词规范写法的片段受保护，不被其他短词误改。
- 多个候选重叠时用加权区间 DP 取总分最高且互不重叠的组合。
- 参考文本 / 前几轮对话可自动提取专名作为低权重热词；显式热词优先。
- 所有改动保留 before/after、类型、相似度与上下文命中数，便于审计。
"""
from __future__ import annotations
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable
import re

from .pinyin_fuzzy import char_syllable_key, han_syllables, is_han, is_han_text, one_edit_apart, syllable_similarity


_AUTO_ENTITY_TAGS = {"nr", "ns", "nt", "nz", "nrt", "nrfg"}
_AUTO_SUFFIX_RE = re.compile(
    r"(?:会议纪要|会议记录|会议|接入|对比|整理|负责|使用|应用|评估|测试|调研|方案|计划|项目组|团队)$"
)
_AUTO_PREFIX_RE = re.compile(r"^(?:接入|对比|整理|负责|使用|应用|评估|测试|调研|支持|采用|实现)")
_AUTO_REJECT_RE = re.compile(
    r"(?:我们|你们|他们|咱们|大家|需要|准备|负责|接入|对比|整理|讨论|安排|确认|完成|进行|"
    r"今天|明天|昨天|本周|下周|上周|目前|后续|下一步|以及|等等)"
)


@lru_cache(maxsize=1)
def _pseg():
    import jieba
    jieba.setLogLevel(20)
    import jieba.posseg as pseg
    return pseg


@dataclass
class ContextTerm:
    term: str
    aliases: list[str] = field(default_factory=list)
    weight: float = 1.0


@dataclass
class ContextPack:
    hotwords: list[ContextTerm] = field(default_factory=list)
    context_text: str = ""
    previous_turns: list[str] = field(default_factory=list)
    auto_extract: bool = True

    @classmethod
    def from_mapping(cls, data: dict | None) -> "ContextPack":
        data = data or {}
        raw_terms = data.get("hotwords") or data.get("terms") or []
        terms: list[ContextTerm] = []
        for item in raw_terms:
            if isinstance(item, ContextTerm):
                terms.append(item)
            elif isinstance(item, str):
                for line in item.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    if "|" in line:
                        name, _, alias_part = line.partition("|")
                        aliases = [a.strip() for a in re.split(r"[,，]", alias_part) if a.strip()]
                        terms.append(ContextTerm(name.strip(), aliases))
                    else:
                        terms.append(ContextTerm(line))
            elif isinstance(item, dict):
                term = str(item.get("term") or item.get("name") or "").strip()
                if term:
                    aliases = item.get("aliases") or []
                    if isinstance(aliases, str):
                        aliases = [a.strip() for a in re.split(r"[,，]", aliases) if a.strip()]
                    terms.append(ContextTerm(term, [str(a) for a in aliases], float(item.get("weight", 1.0))))
        return cls(
            hotwords=terms,
            context_text=str(data.get("context_text") or data.get("reference") or ""),
            previous_turns=[str(x) for x in (data.get("previous_turns") or [])],
            auto_extract=bool(data.get("auto_extract", True)),
        )

    def evidence_text(self) -> str:
        return "\n".join([self.context_text, *self.previous_turns])

    def effective_terms(self) -> tuple[list[ContextTerm], list[str]]:
        """合并显式热词与从上下文自动提取的专名（低权重、去重）。"""
        terms = list(self.hotwords)
        seen = {t.term for t in terms if t.term}
        auto_terms: list[str] = []
        if self.auto_extract:
            for term in extract_context_terms(self.evidence_text()):
                if term in seen:
                    continue
                terms.append(ContextTerm(term, weight=0.6))
                seen.add(term)
                auto_terms.append(term)
        return terms, auto_terms


def extract_context_terms(text: str, max_terms: int = 40) -> list[str]:
    """从参考文本 / 前几轮对话中保守提取可当热词的专名。

    来源：
    1) jieba 词性为 nr/ns/nt/nz/nrt/nrfg 的专名类词；
    2) 中文引号/书名号里的短语；
    3) “联系人/人物/产品/项目/地名/术语/关键词：”等标签后的枚举项，
       去掉常见动作后缀和连接词。
    只提取 2–20 字词，去重，最多 max_terms 个；显式热词始终优先于自动词。
    """
    text = (text or "").strip()
    if not text:
        return []
    sample = text[:5000]
    out: list[str] = []
    seen: set[str] = set()

    def add(word: str):
        w = re.sub(r"\s+", "", word or "")
        w = w.strip("·•,，。；;：:、()（）[]【】<>《》\"'“”‘’")
        if not (2 <= len(w) <= 20):
            return
        if _AUTO_REJECT_RE.search(w):
            return
        if w not in seen:
            seen.add(w)
            out.append(w)

    pseg = _pseg()
    for w, flag in pseg.cut(sample):
        if flag in _AUTO_ENTITY_TAGS:
            add(w)

    for m in re.finditer(r"[“「《]([^”」》\n]{2,20})[”」》]", sample):
        add(m.group(1))

    label_re = re.compile(
        r"(?:涉及人物|人物|人名|联系人|产品名|产品|项目名|项目|公司|机构|地名|地点|术语|关键词)[：:]\s*([^。\n；;]+)"
    )
    for m in label_re.finditer(sample):
        for part in re.split(r"(?:与|和|及|以及|、|，|,)", m.group(1)):
            p = part.strip(" 　·•")
            for _ in range(4):
                p2 = _AUTO_SUFFIX_RE.sub("", p)
                p2 = _AUTO_PREFIX_RE.sub("", p2)
                if p2 == p:
                    break
                p = p2
            p = p.strip(" 　·•")
            if 2 <= len(p) <= 12 and not re.search(r"[。！？；:：]", p):
                add(p)
        if len(out) >= max_terms:
            break
    return out[:max_terms]


def _find_all(haystack: str, needle: str, ignore_case_ascii: bool = False) -> list[tuple[int, int]]:
    if not haystack or not needle:
        return []
    if ignore_case_ascii:
        flags = re.IGNORECASE
        return [(m.start(), m.end()) for m in re.finditer(re.escape(needle), haystack, flags)]
    out: list[tuple[int, int]] = []
    step = len(needle)
    start = 0
    while True:
        i = haystack.find(needle, start)
        if i < 0:
            break
        out.append((i, i + step))
        start = i + step
    return out


def _spans_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _candidate(span, before, after, term, kind, score, similarity, context_hits):
    return {
        "start": span[0], "end": span[1],
        "before": before, "after": after,
        "term": term, "kind": kind,
        "score": round(score, 4),
        "similarity": round(similarity, 4),
        "context_hits": context_hits,
    }


def _prefix_sums(flags: Iterable[bool]) -> list[int]:
    out = [0]
    for flag in flags:
        out.append(out[-1] + (1 if flag else 0))
    return out


def correct_text(text: str, context: ContextPack | dict | None = None, allow_edit1: bool = False) -> dict:
    """按上下文纠错并返回结构化结果。

    默认只做同长度、逐音节模糊相等的替换，避免“航空→航空局”这类
    插字造成的语义破坏；allow_edit1 仅为实验开关，生产默认关闭。
    返回：text / original / changes / candidate_count / protected_spans / auto_terms。
    """
    text = text or ""
    pack = context if isinstance(context, ContextPack) else ContextPack.from_mapping(context)
    evidence = pack.evidence_text()
    hotwords, auto_terms = pack.effective_terms()
    hotwords = [t for t in hotwords if t.term]

    # 1) 保护已是规范写法的实体片段（只保护规范名，不保护待替换别名）
    protected_spans: list[tuple[int, int]] = []
    for t in hotwords:
        protected_spans.extend(_find_all(text, t.term))
    protected_spans = sorted(set(protected_spans))
    protected_flags = [False] * len(text)
    for a, b in protected_spans:
        for i in range(a, min(b, len(text))):
            protected_flags[i] = True
    protected_prefix = _prefix_sums(protected_flags)

    # 预计算文本逐字模糊音节与汉字前缀，供同长度近音滑窗快速比较
    text_chars = list(text)
    text_keys = tuple(char_syllable_key(ch) for ch in text_chars)
    han_prefix = _prefix_sums(1 if is_han(ch) else 0 for ch in text_chars)
    n_text = len(text_chars)

    raw_candidates: list[dict] = []
    phonetic_groups: dict[int, dict[tuple[str, ...], list[ContextTerm]]] = {}
    term_hits = {t.term: evidence.count(t.term) for t in hotwords}
    for t in hotwords:
        term = t.term
        if not term:
            continue
        hits = term_hits.get(term, 0)

        # 2) 显式别名：直接替换为规范名（英文别名忽略大小写）
        for alias in t.aliases:
            if not alias or alias == term:
                continue
            for a, b in _find_all(text, alias, ignore_case_ascii=bool(re.search(r"[A-Za-z]", alias))):
                before = text[a:b]
                if before == term:
                    continue
                raw_candidates.append(_candidate(
                    (a, b), before, term, term, "alias",
                    220.0 + min(len(alias), 8) + min(t.weight, 5.0) + hits * 2.0,
                    1.0, hits))

        # 3) 英文规范名大小写归一（不涉音近）
        if re.search(r"[A-Za-z]", term):
            for a, b in _find_all(text, term, ignore_case_ascii=True):
                before = text[a:b]
                if before != term:
                    raw_candidates.append(_candidate(
                        (a, b), before, term, term, "case",
                        180.0 + len(term) + hits * 2.0, 1.0, hits))

        # 4) 纯中文热词：按词长分组，同长度模糊音只扫描文本一遍
        if not is_han_text(term) or len(term) < 2:
            continue
        n = len(term)
        term_keys = han_syllables(term)
        if len(term_keys) != n:
            continue
        phonetic_groups.setdefault(n, {}).setdefault(term_keys, []).append(t)

        # 实验开关：长度差 1 的近似匹配，默认关闭
        if allow_edit1 and n >= 3:
            for wlen in (n - 1, n + 1):
                if wlen < 2:
                    continue
                for a in range(0, n_text - wlen + 1):
                    b = a + wlen
                    span = (a, b)
                    if han_prefix[b] - han_prefix[a] != wlen:
                        continue
                    if protected_prefix[b] - protected_prefix[a] > 0:
                        continue
                    if any(_spans_overlap(span, p) for p in protected_spans):
                        continue
                    window = text[a:b]
                    if window == term or not one_edit_apart(term, window):
                        continue
                    sim = syllable_similarity(term, window)
                    if sim < 0.66:
                        continue
                    score = 100.0 * sim + min(t.weight, 5.0) * 1.5 + min(n, 6) * 0.4 + hits * 2.0
                    raw_candidates.append(_candidate(
                        span, window, term, term, "phonetic_edit1", score, sim, hits))

    # 4b) 同长度近音匹配：每个词长只滑窗一次，通过 key 字典命中候选热词
    for n, key_map in sorted(phonetic_groups.items()):
        for a in range(0, n_text - n + 1):
            b = a + n
            if han_prefix[b] - han_prefix[a] != n:
                continue
            if protected_prefix[b] - protected_prefix[a] > 0:
                continue
            matches = key_map.get(text_keys[a:b])
            if not matches:
                continue
            window = text[a:b]
            for t in matches:
                if window == t.term:
                    continue
                hits = term_hits.get(t.term, 0)
                score = 100.0 + min(t.weight, 5.0) * 1.5 + min(n, 6) * 0.4 + hits * 2.0
                raw_candidates.append(_candidate(
                    (a, b), window, t.term, t.term, "phonetic", score, 1.0, hits))

    # 5) 去重：同一位置同一替换保留分值最高的候选
    best_by_key: dict[tuple[int, int, str], dict] = {}
    for c in raw_candidates:
        key = (c["start"], c["end"], c["after"])
        if key not in best_by_key or c["score"] > best_by_key[key]["score"]:
            best_by_key[key] = c
    candidates = sorted(best_by_key.values(), key=lambda c: (c["end"], c["start"], -c["score"]))

    # 6) 加权区间调度：互不重叠且总分最高
    if candidates:
        dp = [0.0] * (len(candidates) + 1)
        take = [False] * (len(candidates) + 1)
        prev_idx = [0] * (len(candidates) + 1)
        import bisect
        ends = [c["end"] for c in candidates]
        for i, c in enumerate(candidates, 1):
            j = bisect.bisect_right(ends, c["start"], 0, i - 1)
            prev_idx[i] = j
            val = dp[j] + c["score"]
            if val > dp[i - 1]:
                dp[i] = val
                take[i] = True
            else:
                dp[i] = dp[i - 1]
        chosen: list[dict] = []
        i = len(candidates)
        while i > 0:
            if take[i]:
                chosen.append(candidates[i - 1])
                i = prev_idx[i]
            else:
                i -= 1
        chosen.reverse()
    else:
        chosen = []

    # 7) 应用改写
    out = []
    cursor = 0
    for c in chosen:
        out.append(text[cursor:c["start"]])
        out.append(c["after"])
        cursor = c["end"]
    out.append(text[cursor:])
    new_text = "".join(out)
    changes = [{
        "before": c["before"], "after": c["after"], "term": c["term"],
        "kind": c["kind"], "start": c["start"], "end": c["end"],
        "score": c["score"], "similarity": c["similarity"],
        "context_hits": c["context_hits"],
    } for c in chosen]
    return {
        "ok": True,
        "original": text,
        "text": new_text,
        "changed": new_text != text,
        "changes": changes,
        "candidate_count": len(candidates),
        "protected_spans": len(protected_spans),
        "hotword_count": len(hotwords),
        "auto_terms": auto_terms,
    }