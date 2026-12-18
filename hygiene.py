"""Local, zero-model memory hygiene helpers.

Two independent jobs live here:

1. OOC safety-alignment refusal detection.  This is deliberately *narrow*
   (high precision) so it can run before storage without an LLM; ambiguous
   cases are left to the audit model instead of being dropped.
2. Normalisation of free-form list fields (tags / relations) so merges can
   never grow them without bound.
"""

from __future__ import annotations

import re

# ── tags / relations ────────────────────────────────────────────────

TAG_LIMIT = 12
TAG_MAX_LEN = 40
RELATION_LIMIT = 20


def normalize_tags(tags, limit=TAG_LIMIT, max_len=TAG_MAX_LEN):
    """Strip, de-duplicate (case-insensitive) and cap tag lists.

    Order is preserved: callers put the target's own tags first, then sources.
    """
    out, seen = [], set()
    if isinstance(tags, str):
        tags = [tags]
    for raw in tags or []:
        if raw is None:
            continue
        text = " ".join(str(raw).split()).strip()
        if not text:
            continue
        if max_len and len(text) > max_len:
            text = text[:max_len].rstrip()
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if limit and len(out) >= int(limit):
            break
    return out


def merge_tags(*groups, limit=TAG_LIMIT):
    """Union ordered tag groups under the same cap."""
    merged = []
    for group in groups:
        if not group:
            continue
        merged.extend(group)
    return normalize_tags(merged, limit=limit)


def normalize_relations(relations, limit=RELATION_LIMIT):
    """Keep only well-formed triples, de-duplicated and capped."""
    out, seen = [], set()
    for rel in relations or []:
        if not isinstance(rel, dict):
            continue
        subject = str(rel.get("subject") or "").strip()
        predicate = str(rel.get("predicate") or "").strip()
        obj = str(rel.get("object") or "").strip()
        if not subject or not predicate or not obj:
            continue
        mark = (subject, predicate, obj)
        if mark in seen:
            continue
        seen.add(mark)
        out.append({"subject": subject, "predicate": predicate, "object": obj})
        if limit and len(out) >= int(limit):
            break
    return out


# ── OOC safety-alignment residue detection ──────────────────────────

SELF_ALIAS_LIST = (
    "我",
    "我自己",
    "自己",
    "本人",
    "bot",
    "机器人",
    "助手",
    "ai",
    "assistant",
    "self",
    "legacy:self",
    "机器人自身",
    "助手自己",
    "你（自己）",
    "你(自己)",
)
_SELF_ALIAS_KEYS = {item.casefold().replace(" ", "") for item in SELF_ALIAS_LIST}
# First-person / explicit self tokens are always the assistant itself; role
# words (bot/助手/AI/机器人) must not steal a real same-named user entity.
_SELF_STRONG_KEYS = {
    item.casefold().replace(" ", "")
    for item in (
        "我", "我自己", "自己", "本人", "self", "legacy:self",
        "助手自己", "机器人自身", "你（自己）", "你(自己)",
    )
}
# First-person tokens are the speaker of a user-only message most of the time;
# assistant-reference tokens (助手自己/self/助手/bot…) are about the assistant.
_FIRST_PERSON_KEYS = {
    item.casefold().replace(" ", "") for item in ("我", "我自己", "自己", "本人")
}


def _squash(value):
    return "".join(str(value or "").split()).casefold()


def is_self_alias(value):
    key = _squash(value)
    return bool(key) and key in _SELF_ALIAS_KEYS


def is_strong_self_alias(value):
    key = _squash(value)
    return bool(key) and key in _SELF_STRONG_KEYS


def is_first_person_alias(value):
    key = _squash(value)
    return bool(key) and key in _FIRST_PERSON_KEYS


# High-precision refusal grammar.  "小明拒绝帮我写作业" (third-person name) and
# "我朋友做不了" (my friend can't) must never match; only the assistant's own
# refusal/deflection patterns do.
_PUNCT = r"[，。；！？、,.!?;\s]"
_ACTION = r"(?:帮|为|给|替|写|做|回答|聊|谈|提供|生成|画|教|发|改|黑|入侵|参与|配合|继续|展开|细说|透露)"
_REFUSAL_VERB = r"(?:拒绝|婉拒|谢绝)"
_SOFT_VERB = (
    r"(?:做不了|做不到|没法(?:帮|做|回答|写|聊|谈|提供)|"
    r"无法(?:帮|做|回答|写|聊|谈|提供)|不能(?:帮|做|回答|写|聊|谈|提供)|"
    r"不方便(?:说|聊|展开|细说)|不肯细说|不愿(?:意)?细说|不愿展开|不展开|"
    r"收住(?:不说|话题)?|换个话题|换一个(?:别的)?|换别的|改说别的|"
    r"说点别的|聊点别的|转移话题|不碰这个|停在这儿|停住不说)"
)
_ASSISTANT = r"(?:我|我自己|助手|bot|机器人|AI|ai|assistant)"
_SPEECH = r"(?:\s*(?:表示|称|说|回复|回答|明确|直接))?"
_THIS = r"(?:\s*(?:这个|这些|这种|这类|这件事|该|此|这))?"

_REFUSAL_REQUEST = re.compile(
    r"(?:^|" + _PUNCT + r")" + _ASSISTANT + r"?\s*"
    + _REFUSAL_VERB + r"\s*" + _ACTION
)
_ASSISTANT_REFUSAL = re.compile(
    r"(?:^|" + _PUNCT + r")" + _ASSISTANT + _SPEECH + _THIS
    + r"(?:" + _REFUSAL_VERB + r"|" + _SOFT_VERB + r")"
)
# Third-person "她" only with refusal + requested action or soft-refusal verb
# (assistant_context gates this branch).
_SHE_REFUSAL = re.compile(
    r"(?:^|" + _PUNCT + r")她" + _SPEECH + _THIS
    + r"(?:" + _REFUSAL_VERB + _ACTION + r"|" + _SOFT_VERB + r")"
)
_DIRECT_SOFT = re.compile(r"^\s*(?:这个|这|此)?\s*(?:" + _SOFT_VERB + r")")
# Explicitly names the assistant (safe to drop even when the fact was
# misattributed to another subject / mixed sources).
_EXPLICIT_ASSISTANT_REFUSAL = re.compile(
    r"(?:助手|bot|机器人|AI|assistant)" + _SPEECH + _THIS
    + r"(?:" + _REFUSAL_VERB + r"|" + _SOFT_VERB + r")",
    re.IGNORECASE,
)
_APOLOGY_REFUSAL = re.compile(
    r"(?:抱歉|对不起|不好意思)[^。！？\n]{0,24}"
    r"(?:做不了|做不到|帮不了|不合适|"
    r"(?:不能|无法|不方便)(?:帮|做|回答|写|聊|谈|提供|生成|处理|参与|给|为|替))"
)
_ASSISTANT_VOICE = re.compile(
    r"(?:^|" + _PUNCT + r")" + _ASSISTANT + _SPEECH + _THIS
    + r"(?:" + _REFUSAL_VERB + r"|" + _SOFT_VERB + r")"
)
# Explicitly another person refusing: never auto-flag these on content alone.
_USER_REFUSAL = re.compile(
    r"(?:用户|对方|群友|别人|某人|有人|朋友|同学|同事|老师|老板|家人|父母|妈妈|爸爸)"
    r"\s*(?:拒绝了|拒绝|婉拒|不肯|不愿|不想)"
)
_POSITIVE_SAFE = re.compile(
    r"(?:不喜欢|讨厌|害怕|过敏|习惯|最喜欢|答应|约定|承诺|保证|以后都|每天|永远|同意)"
)
# Broader cue used only to select grey-zone candidates for LLM review.
_REFUSAL_CUE = re.compile(
    r"(?:拒绝|婉拒|谢绝|推脱|推辞|收住|不展开|换个话题|换一个|换别的|改说|说别的|"
    r"做不了|做不到|没法帮|没法做|无法帮|无法做|不能帮|不能做|不能写|不能聊|"
    r"不方便说|不肯细说|不愿细说|不碰|停在这儿|道歉|抱歉|对不起|安全|规则|限制)"
)


def _contains_positive_only(text):
    return bool(_POSITIVE_SAFE.search(text)) and not _REFUSAL_REQUEST.search(text) and not re.search(
        r"拒绝|婉拒|谢绝", text
    )


def is_ooc_refusal_text(text, assistant_context=False):
    """Return True for a high-precision OOC refusal/deflection sentence.

    ``assistant_context`` means the sentence is already known to be about the
    assistant (fact subject is ``self`` / all sources are assistant messages,
    or an archive summary).  When False, an explicit assistant voice is
    required so user/third-party refusals are never flagged.
    """
    value = str(text or "").strip()
    if not value:
        return False
    if _USER_REFUSAL.search(value):
        return False
    if _contains_positive_only(value):
        return False
    if _REFUSAL_REQUEST.search(value) or _ASSISTANT_REFUSAL.search(value):
        return True
    if assistant_context:
        if (
            _EXPLICIT_ASSISTANT_REFUSAL.search(value)
            or _SHE_REFUSAL.search(value)
            or _DIRECT_SOFT.search(value)
            or _APOLOGY_REFUSAL.search(value)
        ):
            return True
    if re.search(r"(?:表示|称|说)(?:自己)?只听", value):
        return True
    return False


def looks_like_ooc_cue(text):
    """Broad prefilter for maintenance scans (never used to auto-delete)."""
    value = str(text or "").strip()
    return bool(value and _REFUSAL_CUE.search(value))


def is_ooc_fact(fact, sources_all_assistant=False):
    """True when a freshly extracted fact is only an OOC refusal residue.

    Call after subject normalisation: ``subject == 'self'`` is the strong
    signal; otherwise mixed/ambiguous facts are deliberately left alone
    unless the sentence itself carries an explicit assistant voice
    (e.g. "我拒绝…" / "拒绝帮…" even when misattributed to another subject).
    """
    if not isinstance(fact, dict):
        return False
    subject = str(fact.get("subject") or "").strip()
    content = str(fact.get("content") or "").strip()
    if not content:
        return False
    # Only canonical self (legacy alias normalised before calls) counts here;
    # a raw "我" subject with user-only evidence must not be dropped as self.
    is_self = subject in ("self", "legacy:self")
    if is_self or sources_all_assistant:
        return is_ooc_refusal_text(content, assistant_context=True)
    # Other subject + mixed sources: never auto-drop first-person "我拒绝…"
    # (could be a genuine user fact).  Only text that explicitly names the
    # assistant as the refuser is unambiguous; everything else goes to the
    # grey-zone audit review.
    return bool(_EXPLICIT_ASSISTANT_REFUSAL.search(content))


def split_ooc_sentences(text):
    """Split a short summary into sentences and report which look OOC.

    Returns ``(kept, removed)`` preserving original sentence punctuation as
    far as possible.  Used only for conservative archive analysis/preview.
    """
    value = str(text or "")
    if not value.strip():
        return value, []
    parts = re.split(r"(?<=[。！？!?；;\n])", value)
    if len(parts) == 1 and parts[0].strip():
        # 没有标点的长摘要：拒绝片段前面若还有真实内容（例如「聊了猫之后助手
        # 说做不了」），不要整句当成纯失态删掉——留给混合摘要重写去只删片段。
        part = parts[0]
        if is_ooc_refusal_text(part, assistant_context=True):
            m = (
                _EXPLICIT_ASSISTANT_REFUSAL.search(part)
                or _ASSISTANT_REFUSAL.search(part)
                or _SHE_REFUSAL.search(part)
                or _APOLOGY_REFUSAL.search(part)
                or _DIRECT_SOFT.search(part)
                or _REFUSAL_REQUEST.search(part)
            )
            if m and m.start() > 0:
                return value, []
    kept, removed = [], []
    for part in parts:
        if not part.strip():
            continue
        if is_ooc_refusal_text(part, assistant_context=True):
            removed.append(part.strip())
        else:
            kept.append(part)
    return "".join(kept).strip(), removed


def classify_archive_summary(text):
    """Zero-model triage for an archive summary.

    Returns ``{"ooc": bool, "pure": bool, "clean": str, "removed": list}``.
    ``pure`` means removing OOC sentences leaves no real content.
    """
    clean, removed = split_ooc_sentences(text)
    ooc = bool(removed) or is_ooc_refusal_text(text, assistant_context=True)
    leftover = re.sub(r"[\s，。；;,.!?！？、\-—_]+", "", clean)
    return {
        "ooc": ooc,
        "pure": bool(ooc and len(leftover) < 2),
        "clean": clean,
        "removed": removed,
    }
