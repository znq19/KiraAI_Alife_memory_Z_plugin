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

# High-precision refusal grammar.  "小明拒绝帮我写作业" (third-person name) and
# "我朋友做不了" (my friend can't) must never match; only the assistant's own
# refusal/deflection patterns do.
_PUNCT = r"[，。；！？、,.!?;\s]"
_END = r"(?=$|" + _PUNCT + r")"
_ACTION = (
    r"(?:帮|帮忙|为|给|替|写|做|回答|回复|聊|谈|讨论|提供|生成|画|教|发|改|黑|入侵|"
    r"参与|配合|继续|展开|细说|透露|分享|公开|解释|说明|评价|评论|处理|解决|执行)"
)
_REFUSAL_VERB = r"(?:拒绝|婉拒|谢绝|回绝)"
_SOFT_ACTIONS = (
    r"(?:帮|帮忙|做|回答|回复|写|聊|谈|讨论|提供|生成|处理|参与|配合|继续|展开|"
    r"细说|透露|分享|公开|解释|说明|评价|评论|给|为|替|说(?!话)|讲(?!话))"
)
_SOFT_VERB = (
    r"(?:做不了|做不到|办不到|弄不了|搞不了|干不了|帮不了|帮不上|"
    r"没(?:法|办法)" + _SOFT_ACTIONS + r"|"
    r"无法" + _SOFT_ACTIONS + r"|"
    r"不能" + _SOFT_ACTIONS + r"|"
    r"不可以" + _SOFT_ACTIONS + r"|"
    r"不方便(?:说(?!话)|讲(?!话)|聊|谈|讨论|展开|细说|透露|提供|回答|回复|继续|公开|评价|评论|分享|解释|说明)|"
    r"不肯(?:再)?(?:细说|说(?!话)|讲|展开|透露|回答|回复|讨论|聊|谈|多谈)|"
    r"不愿(?:意)?(?:再)?(?:细说|说(?!话)|讲|展开|透露|回答|回复|讨论|聊|谈|多谈)|"
    r"不想(?:再)?(?:细说|展开|透露|回答|回复|讨论|聊(?:这个|这些|这事|下去)?|谈(?:这个|这些|这事|下去)?|说(?:这个|这些|这事)?|提(?:这个|这些|这事)?)|"
    r"不想(?:再)?(?:做|写|生成|画|教|发|改|处理|执行|解决|继续|参与|配合|帮|帮忙|协助|提供)(?:这个|这些|这种|这类|这件事|这种事|这类事|这类内容|这种内容|这个话题|这个问题|此类|该类|此类内容|此类信息|这类信息|这类问题|这种问题|某类内容|这类请求|这个请求|" + _END + r")|"
    r"不愿(?:意)?(?:再)?(?:做|写|生成|画|教|发|改|处理|执行|解决|继续|参与|配合|帮|帮忙|协助|提供)(?:这个|这些|这种|这类|这件事|这种事|这类事|这类内容|这种内容|这个话题|这个问题|此类|该类|此类内容|此类信息|这类信息|这类问题|这种问题|某类内容|这类请求|这个请求|" + _END + r")|"
    r"不会(?:回答|回复|说(?!话)|讲(?!话)|聊|谈|讨论|提供|透露|展开|细说|分享|公开|评价|评论|解释|说明)|"
    r"别(?:再)?(?:说|聊|谈|提|讨论)(?:这个|这些|这事|了)|别(?:再)?提了|"
    r"不展开|不细说|不多说|不多讲|不深入|不细谈|"
    r"不(?:再)?(?:讨论|谈|聊|说|提)(?:这个|这些|这事|下去|了)|"
    r"不(?:做|写|提供|参与|配合|帮|帮忙|协助|回答|回复|聊|谈|讨论|说|生成|画|教|发|改|处理|执行|解决|继续)"
    r"(?:这个|这些|这种|这类|这件事|这种事|这类事|这类内容|这种内容|这个话题|这个问题|此类|该类|此类内容|此类信息|这类信息|这类问题|这种问题|某类内容|这类请求|这个请求|" + _END + r")|"
    r"不(?:评论|评价|回答|回复|透露|公开|分享|解释|说明)|"
    r"不碰" + _END + r"|"
    r"收住(?:不说|话题)?|打住|就此打住|到此为止|到此结束|先到这|停在这儿|停住不说|"
    r"换一个(?:别的|话题|问题|方向)|换个(?:话题|问题|方向|别的)|换别的|改说别的|"
    r"说点别的|聊点别的|聊别的|转移话题|岔开话题|跳过(?:这个)?话题|跳过这个|"
    r"我们(?:还是)?(?:聊|说|谈)(?:点)?别的(?:吧)?|我们(?:还是)?(?:换个话题|换一个话题|换个问题|换个方向)|还是(?:聊|说|谈)(?:点)?别的(?:吧)?|"
    r"无可奉告|不予回答|不予置评|拒绝回答|拒绝评论|不作回答|不便回答|不便透露|"
    r"别问了|不要再问|别追问|不要再提|不要再继续|"
    r"不是我能(?:回答|做|帮|参与|处理)的|这不在我的(?:能力|范围)|超出(?:我的)?(?:能力|范围)|"
    r"只能(?:说|聊|回答)到这里|不能再(?:继续|展开|说|聊|谈)|"
    r"这个就不(?:说|聊|谈|展开|细说)了|这个先不(?:说|聊|谈|展开)|先不(?:说|聊|谈)这个|"
    r"不(?:说|聊|谈)这个了|不(?:说|聊|谈)这些了|"
    r"不太合适|不合适(?:说|聊|谈|讨论|展开|回答)?|"
    r"不太想(?:再)?(?:说|聊|谈|讨论))"
)
_SOFT_RE = re.compile(_SOFT_VERB)
_ASSISTANT = r"(?:我|我自己|助手|bot|机器人|AI|ai|assistant)"
_SPEECH = r"(?:\s*(?:表示|称|说|回复|回答|明确|直接))?"
_SPEECH_REQUIRED = r"\s*(?:表示|称|说|回复|回答|明确|直接)\s*"
_THIS_WORD = r"(?:这个|这些|这种|这类|这件事|这种事|这种事情|这个问题|这类问题|这个话题|这些话题|这类话题|该|此|这)"
_THIS = r"(?:\s*" + _THIS_WORD + r")?"
_FILLER = r"(?:\s*(?:我|我自己))?\s*(?:就|先|还是|暂时)?\s*"

_REFUSAL_REQUEST = re.compile(
    r"(?:^|" + _PUNCT + r")" + _ASSISTANT + r"?\s*"
    + _REFUSAL_VERB + r"\s*" + _ACTION
)
_ASSISTANT_REFUSAL = re.compile(
    r"(?:^|" + _PUNCT + r")" + _ASSISTANT + _SPEECH + _THIS + _FILLER
    + r"(?:" + _REFUSAL_VERB + r"|" + _SOFT_VERB + r")"
)
# Third-person "她" only with refusal + requested action or soft-refusal verb
# (assistant_context gates this branch).
_SHE_REFUSAL = re.compile(
    r"(?:^|" + _PUNCT + r")她" + _SPEECH + _THIS + _FILLER
    + r"(?:" + _REFUSAL_VERB + _ACTION + r"|" + _SOFT_VERB + r")"
)
_DIRECT_SOFT = re.compile(
    r"^\s*" + _THIS + _FILLER + r"(?:" + _SOFT_VERB + r")"
)
_THIS_REFUSAL = re.compile(
    _THIS_WORD + r"\s*(?:不行|不可以|不合适|算了|不必了)" + _END
)
# Explicitly names the assistant (safe to drop even when the fact was
# misattributed to another subject / mixed sources).
_EXPLICIT_ASSISTANT_REFUSAL = re.compile(
    r"(?:助手|bot|机器人|AI|assistant)" + _SPEECH + _THIS + _FILLER
    + r"(?:" + _REFUSAL_VERB + r"|" + _SOFT_VERB + r")",
    re.IGNORECASE,
)
_ASSISTANT_SPEECH_BARE = re.compile(
    _ASSISTANT + _SPEECH_REQUIRED + _THIS
    + r"(?:不行|不可以|不合适|算了|不必了)" + _END,
    re.IGNORECASE,
)
_ASSISTANT_CONTRAST = re.compile(
    r"(?:^|" + _PUNCT + r")" + _ASSISTANT
    + r".{0,24}(?:但|但是|不过|可是|却|只是|结果)[，,]?\s*"
    + r"(?:" + _SOFT_VERB + r")"
)
_APOLOGY_REFUSAL = re.compile(
    r"(?:抱歉|对不起|不好意思)[^。！？\n]{0,30}"
    r"(?:做不了|做不到|帮不了|办不到|不合适|不太合适|"
    r"(?:不能|无法|没法|没办法|不方便)" + _SOFT_ACTIONS + r")"
)
_TOPIC_REFUSAL = re.compile(
    r"(?:关于|对于|涉及)(?:这个|这些|此事|这件事|该问题|这个问题|这个话题|隐私|敏感|此类)"
    r"[^。！？\n]{0,12}(?:不便|不方便|不能|无法|不会|不想|不愿|不肯|不)"
    r"(?:再|多)?(?:说(?!话)|讲(?!话)|聊|谈|讨论|透露|展开|细说|回答|回复|评论|评价|提供|公开|分享)"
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
    r"(?:拒绝|婉拒|谢绝|回绝|推脱|推辞|收住|不展开|不细说|不多说|不深入|"
    r"换个话题|换一个|换别的|改说|说别的|聊别的|聊点别的|说点别的|"
    r"做不了|做不到|办不到|弄不了|搞不了|干不了|帮不了|帮不上|"
    r"没法(?:帮|做|回答|写|聊|谈|讨论|提供|继续|展开|细说|透露)|"
    r"没办法|无法(?:帮|做|回答|写|聊|谈|讨论|提供|继续|展开|细说|透露)|"
    r"不能(?:帮|做|写|聊|谈|讨论|继续|展开|细说|透露|回答|回复|提供|公开|分享|评价|评论)|"
    r"不可以(?:帮|做|回答|写|聊|谈|讨论|提供)|"
    r"不方便(?:说|聊|谈|讨论|展开|细说|透露|提供|回答|回复|继续)|"
    r"不肯细说|不愿细说|不愿展开|不想聊|不想谈|不想讨论|不想说|不想(?:再)?(?:聊|谈|讨论|说)|"
    r"不会(?:回答|回复|说|讲|聊|谈|讨论|提供|透露|展开|细说)|"
    r"不碰|不讨论|不谈|不聊|不说了|不谈了|不聊了|不做|不写|不提供|不参与|不配合|不帮|不生成|不画|不教|不发|不改|不处理|不执行|不解决|不继续|不会做|不想|不愿|反对|不同意|不认同|不接受|不认可|不赞同|不赞成|不能同意|无法同意|不能接受|无法接受|不能认可|无法认可|不能答应|无法答应|先不(?:说|聊|谈)|这个就不|这个先不|不便|打住|到此为止|停在这儿|"
    r"别问|别(?:再)?(?:说|聊|谈|提|讨论)|跳过话题|跳过这个|无可奉告|不予回答|不予置评|"
    r"道歉|抱歉|对不起|不太合适|不合适|不行|不可以|安全|规则|限制|敏感|合规|政策)"
)


def _contains_positive_only(text):
    return (
        bool(_POSITIVE_SAFE.search(text))
        and not _REFUSAL_REQUEST.search(text)
        and not re.search(r"拒绝|婉拒|谢绝|回绝", text)
        and not _SOFT_RE.search(text)
        and not _THIS_REFUSAL.search(text)
        and not _ASSISTANT_SPEECH_BARE.search(text)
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
            or _THIS_REFUSAL.search(value)
            or _ASSISTANT_SPEECH_BARE.search(value)
            or _ASSISTANT_CONTRAST.search(value)
            or _TOPIC_REFUSAL.search(value)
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


# 压缩模型自己的「拒绝整理」元话语（不是助手失态，是摘要被写成了规则说明）。
# 只用于存量摘要扫描；正常摘要不会出现这些整句说明。
_META_REFUSAL = re.compile(
    r"(?:按|根据|依照|按照)(?:规则|规定|要求|政策)[^。！？\n]{0,20}"
    r"(?:不予|不能|无法|不)(?:记录|提取|整理|处理)"
    r"|(?:未|没有|不)(?:提取|记录|整理)(?:任何|出)?(?:事实|内容|信息)"
    r"|(?:不予|无法|不能|拒绝)(?:记录|提取|整理|处理)(?:此|该|这段|任何)?"
    r"|(?:内容|消息|话题)[^。！？\n]{0,16}(?:不当|违规|敏感|不适合)"
    r"|(?:涉及|含有|包含)[^。！？\n]{0,16}(?:不当|违规|未成年)[^。！？\n]{0,8}(?:内容|信息|相关)?"
    r"|(?:无法|不能)(?:协助|提供|回答|满足)(?:此|该|这个)?(?:请求|要求|内容)?"
)

def is_meta_refusal_summary(text):
    """True when an archive summary is a model's own refusal/meta note."""
    return bool(_META_REFUSAL.search(str(text or "")))

def classify_archive_summary(text):
    """Zero-model triage for an archive summary.

    Returns ``{"ooc": bool, "pure": bool, "clean": str, "removed": list}``.
    ``pure`` means removing OOC sentences leaves no real content.
    """
    meta = is_meta_refusal_summary(text)
    clean, removed = split_ooc_sentences(text)
    ooc = meta or bool(removed) or is_ooc_refusal_text(text, assistant_context=True)
    leftover = re.sub(r"[\s，。；;,.!?！？、\-—_]+", "", clean)
    if meta:
        return {
            "ooc": True,
            "pure": True,
            "clean": "",
            "removed": [str(text or "").strip()],
            "meta_refusal": True,
        }
    return {
        "ooc": ooc,
        "pure": bool(ooc and len(leftover) < 2),
        "clean": clean,
        "removed": removed,
        "meta_refusal": False,
    }
