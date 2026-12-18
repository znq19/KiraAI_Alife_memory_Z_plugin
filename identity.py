"""Canonical identity resolution for migrated memories (AGPL-3.0).

Older KiraOS data was imported under synthetic buckets such as
``legacy:user:123`` or ``legacy:group:qq:456``. Those buckets are not real
entities: they describe an account or a chat that already exists (or will
exist) under the live ``adapter:number`` identifier. This module maps every
synthetic identifier onto the live one so the same number merges instead of
staying a separate "old archive".

Nothing here talks to a database or an adapter; callers pass the entities and
adapter names they know about, which keeps the rules unit-testable.
"""

from __future__ import annotations

from urllib.parse import unquote

LEGACY = "legacy:"
PENDING = "unresolved:"
GLOBAL = "global"
SELF = "self"
UNSCOPED = "unscoped"

GLOBAL_ID = LEGACY + "global"
SELF_ID = LEGACY + "self"
UNSCOPED_ID = LEGACY + "unscoped"

_SESSION_TYPES = {"dm", "gm", "pm"}

# Main-LLM display label for the assistant's own subject (UI still shows「我」).
SELF_LLM_LABEL = "你（自己）"


def _label_key(value):
    """Normalised compare key for LLM display labels (spaces/case/full-width brackets)."""
    text = "".join(str(value or "").split()).casefold()
    return text.replace("（", "(").replace("）", ")")


def display_suffix_id(value):
    """Extract the entity id from a disambiguated display label like 小明(qq:123)."""
    text = str(value or "").strip()
    if text.endswith(")") and "(" in text:
        _base, suffix = text.rsplit("(", 1)
        suffix = suffix[:-1].strip()
        if suffix in (SELF, SELF_ID) or ":" in suffix:
            return suffix
    return ""


def llm_entity_name(entity_id, name):
    """LLM-facing display label: self is reserved; same-named users get (id)."""
    if entity_id in (SELF, SELF_ID):
        return SELF_LLM_LABEL
    text = str(name or "")
    if _label_key(text) == _label_key(SELF_LLM_LABEL):
        return "%s(%s)" % (text, entity_id)
    return text


def _dedupe_names(out):
    base_keys = {}
    for item in out:
        key = _label_key(item.get("name"))
        if key:
            base_keys[key] = base_keys.get(key, 0) + 1
    for item in out:
        key = _label_key(item.get("name"))
        if key and base_keys.get(key, 0) > 1:
            item["name"] = "%s(%s)" % (item.get("name"), item.get("id"))
    all_keys = {_label_key(item.get("name")) for item in out if item.get("name")}
    reserved = _label_key(SELF_LLM_LABEL)
    for item in out:
        if "aliases" not in item:
            continue
        kept, seen = [], set()
        for alias in item.get("aliases") or []:
            text = str(alias or "").strip()
            key = _label_key(text)
            if not text or key in seen:
                continue
            if item.get("id") not in (SELF, SELF_ID) and key == reserved:
                continue
            if key in all_keys or key in base_keys:
                continue
            seen.add(key)
            kept.append(text)
        item["aliases"] = kept
    return out


def llm_names(items):
    """Return copies of {id,name,aliases?} with unique LLM display labels.

    - self keeps the reserved label; a real user using the reserved label gets
      its account suffix.
    - duplicate names in the same rendered list all get (entity id).
    - aliases that collide with the reserved label or any primary name are
      omitted from the LLM view (DB/UI keep them untouched).
    """
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        copy = dict(item)
        copy["name"] = llm_entity_name(copy.get("id"), copy.get("name"))
        out.append(copy)
    return _dedupe_names(out)


def unique_names(items):
    """Like llm_names but keeps names already prepared by the caller (backend who)."""
    out = [dict(item) for item in (items or []) if isinstance(item, dict)]
    return _dedupe_names(out)



def split_adapter(entity_id):
    """Return ``(adapter, number, session_type)`` for ``adapter[:dm|gm]:number``."""
    parts = (entity_id or "").split(":")
    if len(parts) == 2 and all(parts):
        return parts[0], parts[1], ""
    if len(parts) == 3 and all(parts) and parts[1] in _SESSION_TYPES:
        return parts[0], parts[2], "dm" if parts[1] == "pm" else parts[1]
    return "", entity_id or "", ""


def _shape(prefix, entity_id):
    if not entity_id or not entity_id.startswith(prefix):
        return None
    kind, _, rest = entity_id[len(prefix) :].partition(":")
    if kind not in ("user", "group") or not rest:
        return None
    if ":" in rest:
        adapter, _, number = rest.partition(":")
    else:
        adapter, number = "", rest
    if not number or any(c.isspace() or c == ":" for c in number):
        return None
    return kind, adapter, number


def legacy_shape(entity_id):
    """Describe a synthetic identifier, or ``None`` when it is already stable."""
    if entity_id in (GLOBAL_ID, SELF_ID, UNSCOPED_ID):
        return entity_id[len(LEGACY) :], "", ""
    return _shape(LEGACY, entity_id)


def pending_shape(entity_id):
    """Describe an ``unresolved:user:123`` placeholder, or ``None``."""
    return _shape(PENDING, entity_id)


def synthetic(entity_id):
    return bool(entity_id) and (
        entity_id.startswith(LEGACY) or entity_id.startswith(PENDING)
    )


def source_shape(source_key):
    """Parse a migration source key such as ``entities/user_qq:1/facts.toml#a``."""
    path = (source_key or "").split("#", 1)[0]
    parts = path.split("/")
    if parts and parts[0] == "global":
        return ("self", "", "") if "self" in parts else ("global", "", "")
    if len(parts) > 1 and parts[0] == "entities":
        kind, _, entity = parts[1].partition("_")
        entity = unquote(entity)
        if kind not in ("user", "group") or not entity:
            return None
        if ":" in entity:
            adapter, _, number = entity.partition(":")
        else:
            adapter, number = "", entity
        if not number:
            return None
        return kind, adapter, number
    return None


class Resolver:
    """Resolve synthetic identifiers against known entities and live adapters."""

    def __init__(self, entities=(), adapters=()):
        self.adapters = [a for a in dict.fromkeys(adapters) if a]
        self.users = {}
        self.groups = {}
        for item in entities:
            entity_id, kind = item if isinstance(item, (tuple, list)) else (item, "")
            adapter, number, session = split_adapter(entity_id)
            if not adapter or not number:
                continue
            if kind == "user" and not session:
                self.users.setdefault(number, set()).add(entity_id)
            elif kind == "session" and session == "gm":
                self.groups.setdefault(number, set()).add(entity_id)

    def _pick(self, adapter, number, pool, suffix):
        candidates = pool.get(number, set())
        explicit = f"{adapter}{suffix}{number}" if adapter else ""
        if explicit and explicit in candidates:
            return explicit
        if len(candidates) == 1:
            return next(iter(candidates))
        if adapter and adapter in self.adapters:
            return explicit
        if len(self.adapters) == 1:
            return f"{self.adapters[0]}{suffix}{number}"
        return ""

    def user(self, adapter, number):
        target = self._pick(adapter, number, self.users, ":")
        if not target:
            return f"{PENDING}user:{number}", UNSCOPED, "user"
        return target, f"{target.split(':', 1)[0]}:dm:{number}", "user"

    def group(self, adapter, number):
        target = self._pick(adapter, number, self.groups, ":gm:")
        if not target:
            return f"{PENDING}group:{number}", UNSCOPED, "session"
        return target, target, "session"

    def resolve(self, entity_id):
        """Return ``(entity_id, session_sid, kind)``; unchanged ids pass through."""
        shape = legacy_shape(entity_id)
        if shape is None:
            shape = pending_shape(entity_id)
        if shape is None:
            return entity_id, "", ""
        kind, adapter, number = shape
        if kind == "global":
            return GLOBAL, GLOBAL, "global"
        if kind == "self":
            return SELF, SELF, "self"
        if kind == "unscoped":
            return UNSCOPED, UNSCOPED, "session"
        if kind == "user":
            return self.user(adapter, number)
        return self.group(adapter, number)

    def canonical_location(self, sid, visibility, subject, users):
        """Map one migration location onto live identifiers."""
        hint = ""
        if sid and not synthetic(sid) and sid != UNSCOPED:
            adapter, _number, session = split_adapter(sid)
            if adapter and session:
                hint = adapter
        shape = legacy_shape(subject)
        if shape is None:
            shape = pending_shape(subject)
        if shape and shape[0] == "user" and not shape[1] and hint:
            entity, entity_sid, kind = self.user(hint, shape[2])
        elif shape:
            entity, entity_sid, kind = self.resolve(subject)
        else:
            # The subject is already stable; only the archive bucket may be synthetic.
            bucket, bucket_sid, bucket_kind = self.resolve(sid)
            if bucket_kind == "":
                return sid, visibility, subject, list(users)
            if bucket_kind == "user":
                names = list(dict.fromkeys([*users, subject]))
                return bucket_sid or sid, visibility, subject, names
            return bucket_sid, visibility, subject, list(users)
        if kind == "global":
            return GLOBAL, "global", GLOBAL, []
        if kind == "self":
            return SELF, "global", SELF, []
        if kind == "unscoped":
            return UNSCOPED, visibility, UNSCOPED, list(users)
        if kind == "user":
            names = list(dict.fromkeys([*users, entity]))
            session = sid
            if entity_sid and entity_sid != UNSCOPED:
                # Keep the archive on the same account's private session.
                session = entity_sid
            return session, visibility, entity, names
        if kind == "session":
            return entity_sid, visibility, entity, list(users)
        return sid, visibility, subject, list(users)
