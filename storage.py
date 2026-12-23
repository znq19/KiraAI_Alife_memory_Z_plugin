"""Archive tree ported from Alife MemoryManager/MemoryStorage (AGPL-3.0).

All raw records survive compression; transactions protect asynchronous edits.
"""

from __future__ import annotations
import asyncio
import hashlib
import json
import re
import logging
import math
import random
import sqlite3
import time
import uuid
from contextlib import contextmanager, nullcontext as _nullcontext, closing
from pathlib import Path
from .contracts import dump, relation_issue
from .output_validation import validate_audit
from .retrieval import clean_text, index_grams, identity_info, strip_reasoning
from . import hygiene, identity

logger = logging.getLogger(__name__)

# 索引体占位符：摘要里没有任何可检索文字（空串、只有标点/空格）时用它。
# 必须是**非空**的，因为 search_body='' 的语义是「还没进索引」（召回侧靠这个条件
# 兜底，保证绕过本模块写入的行也不会被漏掉）；这类摘要若也写空串，回填每批都会
# 再把它们捞出来 → 后台回填永不结束（界面会一直停在「索引 回填中」）。
# "-" 在 FTS5 默认分词器下不产生任何词元，因此永远不会被查询命中——
# 而这些行的词面得分本来恒为 0，本来就不会被召回，所以没有召回损失。
NO_TOKENS = "-"

# 索引体口径版本：口径一变，旧索引体必须重算，否则会静默漏召回。
#   1 = v2.11.0，只有双字滑窗（单字查询查不到 → 漏）
#   2 = v2.11.1，补上单字 + 查询侧 ≥3 字词元拆对（候选集 = 打分结果的超集）
SEARCH_INDEX_SCHEME = "2"

# 存量净化口径版本：一升级就再跑一次（老库里的空壳记录要移进回收站）
CAPTURE_SCRUB_VERSION = "2"


def infer_source_kind(role, content, source_kind="", tool_kind=""):
    """Return ``(source_kind, tool_kind)`` for legacy and new records.

    Old records before v2.23 have no source columns; role + tool-result prefix
    are the only safe fallback. Unknown tool kind is never treated as verified.
    """
    kind = str(source_kind or "")
    tool = str(tool_kind or "")
    if kind in {"user", "assistant", "tool"}:
        return kind, tool
    if str(role or "") == "user":
        return "user", ""
    if str(content or "").lstrip().startswith("工具感知结果："):
        return "tool", tool
    if str(role or "") == "assistant":
        return "assistant", ""
    return "", tool

def source_supports_common(source_kind, tool_kind=""):
    """user or external read-tool only; self-read/action/assistant do not."""
    kind = str(source_kind or "")
    if kind == "user":
        return True
    return kind == "tool" and str(tool_kind or "") == "read_external"

class Conflict(ValueError):
    pass

def uid():
    return uuid.uuid4().hex


def fact_fingerprint(fact):
    """Deterministic content fingerprint shared by all write paths."""
    category = str(fact.get("category") or "")
    return hashlib.sha256(
        dump(
            [
                category if key == "category" else fact[key]
                for key in (
                    "category",
                    "subject",
                    "content",
                    "reason",
                    "scenario",
                    "relations",
                )
            ]
        ).encode()
    ).hexdigest()


FALLBACK_REASON_MARK = "按时间拼接"


def _pick_group(rows, target):
    """从版本行里挑出「确实构成了这次拼接」的那一组。

    判据是**内容本身**，不是 revision 计数器：降级拼接就是
    ``"；".join(按时间倒序去重后的内容)[:上限]``，所以按同样顺序走一遍、
    要求每一步都对得上目标当前内容的当前位置；对不上的（别的簇、或被上限截掉的）
    一律跳过。这样即使审计动过 importance（也会 +1 revision）也不会误判成"被改过"。

    返回 {fact_id: 合并前快照}；理论上对不上就返回空 → 调用方放弃重做。
    """
    wanted = str(target["content"] or "")
    remaining = []
    for row in rows:
        try:
            snapshot = json.loads(row["snapshot"])
        except (TypeError, ValueError):
            continue
        if snapshot.get("id") and str(snapshot.get("content") or ""):
            remaining.append(snapshot)
    # 按内容游标贪心匹配：每一步都要求「这条的内容」正好出现在当前位置。
    # 顺序无关（真实合并按时间倒序，但这里不依赖它），对不上的（别的簇、
    # 或被 fact_merge_max_chars 截掉的尾巴）自然被跳过。
    picked, cursor = [], 0
    while True:
        for snapshot in list(remaining):
            body = str(snapshot["content"])
            if wanted.startswith(body, cursor):
                picked.append(snapshot)
                remaining.remove(snapshot)
                cursor += len(body) + 1  # +1 = 拼接用的分隔符「；」
                break
        else:
            break
    if not picked:
        return {}
    group = {snapshot["id"]: snapshot for snapshot in picked}
    if target["id"] not in group or len(group) < 2:
        return {}
    if not wanted.startswith("；".join(snapshot["content"] for snapshot in picked)):
        return {}
    return group


def scrub_row_text(level, role, text):
    """存量清洗的单行规则（与落库同口径）。

    L0 走落库那套（剥协议外壳 + 思考块）；L1+ 是模型写的散文摘要、本就不该有
    外壳，所以**只剥思考块**——避免把摘要里正常出现的尖括号内容误伤掉。
    """
    text = str(text or "")
    if role == "assistant":
        text = strip_reasoning(text)
    if int(level or 0) == 0:
        text = clean_text(text)
    return text.strip()


def search_body_of(summary):
    """与查询侧同口径的索引体；没有可检索文字时退化为占位符。

    所有写 summary 的地方都必须用它算 search_body：
    漏掉一处，那条记录就会在「编辑/新增后」悄悄离开 FTS 候选集 → 静默漏召回。
    """
    return index_grams(summary) or NO_TOKENS


LEXICAL_MAX_TOKENS = 256   # 词元上限（防病态长查询把召回拖慢；见下）


def _lexical_sql(column, tokens):
    """把「词元命中 × 词长」的求和写成 SQL 表达式（纯 C 层，无 Python 回调）。

    与 relevance() 口径完全一致：score = Σ len(token)（命中即计入）。
    tokens 来自 query_tokens（只含字母数字与汉字），这里转义单引号后安全内联。
    """
    # ⚠️ 词元上限：词元 = 查询里**每一个汉字切片** ⇒ 长文本可达上千 ✗
    #    一是会把 SQL 表达式撑爆（见下），二是每行都要跑一遍全部 instr ✓ 很贵 ✓
    #    取前 N 个（query_tokens 已排序 ⇒ 结果确定 ✓）；>N 的长查询极少见 ✓
    tokens = list(tokens)[:LEXICAL_MAX_TOKENS]
    parts = []
    for token in tokens:
        literal = "'" + str(token).replace("'", "''") + "'"
        parts.append("(instr(%s,%s)>0)*%d" % (column, literal, len(str(token))))
    # ⚠️ 无词元时**绝不能**返回裸 "0" ✗ —— 这个表达式会被拼进 ``ORDER BY``，
    # 而 SQLite 把 ORDER BY 里的**裸整数**当成**列位置** ✓
    #   ORDER BY 0   → "1st ORDER BY term out of range - should be between 1 and 21"
    #   ORDER BY (0) → 同样报错 ✗（实测加括号也不行 ✓）
    #   ORDER BY 0+0 → ✓ 只有写成"表达式"才安全
    # 触发场景很常见：一条纯表情/纯符号消息（如「🤔」）经词面召回传进来 ✓
    # （2026-09-17 用户在群里实测崩过 ✓ 本行即修复 ✓）
    if not parts:
        return "0+0"
    # ★ 平衡合并（两两相加）⇒ 深度 O(log n) ✓，且**求值结果与顺序求和逐值一致** ✓
    #   旧写法 " + ".join(parts) 是左深链 ⇒ 词元上千时 SQLite 直接拒绝解析 ✗
    while len(parts) > 1:
        parts = [
            "(%s + %s)" % (parts[i], parts[i + 1]) if i + 1 < len(parts)
            else parts[i]
            for i in range(0, len(parts), 2)
        ]
    return parts[0]


def proximity_bonus(text, tokens, window=30, bonus=4):
    """同现/邻近加成 ✓ —— **只在 Python 侧重排时用** ✗ 不进 SQL ✓

    为什么：SQL 打分有「与 Python 逐字一致」的判据守着 ✓
      往里加"字符距离"会破坏它 ✗ ⇒ 所以邻近只在**重排**阶段算 ✓

    用户实测（日志）：搜 `doro` 命中 **784** 条 ⇒ 每条都是 4 分**完全并列** ✗
      ⇒ 返回顺序≈随机 ⇒ 有条理的记忆被随机埋掉 ✓
    加邻近后：`doro` 与 `艾莉` **同段(±30字)出现**的那条 ⇒ 8 分 ✓ 直接顶上来 ✓
    """
    from .retrieval import squeeze as _sq   # storage 里 squeeze 是函数内导入的 ✓ 同规矩 ✓

    low = _sq(text or "").casefold()
    hit = [t for t in tokens if t in low]
    if len(hit) < 2:
        return 0
    pos = sorted(low.find(t) for t in hit)
    return bonus if (pos[-1] - pos[0]) <= window else 0


def _lexical_scorer(query):
    """返回一个「词元只算一次」的打分函数，供 SQLite 逐行调用。

    relevance() 每次调用都会重新切查询词元——在全表打分时等于每行重切一遍，
    是 1 秒级的开销来源。这里把词元提到闭包外，逐行只做一次子串计数。
    """
    from .retrieval import score_tokens, squeeze

    # ★ 2026-09-19：打分用**词级**词元 ✓（有 jieba 按词，无则回退按字 ✓）
    #   ⚠️ 只换打分 ✗ 不动 SQL 预筛（storage:2909 的 query_tokens）✓
    #   索引侧超集不变式不受影响 ⇒ **不需要重建索引** ✓
    tokens = score_tokens(query)

    def score(text):
        lowered = squeeze(text).casefold()
        return sum(len(token) * (token in lowered) for token in tokens)

    return score


class Store:
    # active(sid) 的短 TTL 缓存 ✓（写入后立即失效 ✓ 见 connect() ✓）
    _ACTIVE_TTL = 1.5
    def __init__(self, path: Path):
        self._fts_state = "unknown"  # unknown/ready/building/unavailable
        self._fts_stats = {"filled": 0, "plain": 0}  # 本次补齐 / 其中无可检索文字
        self._fts_stale = False  # 索引体口径与当前代码不同（需后台重算）
        self._scrub_cursor = 0  # 存量清洗的扫描游标
        self._time_cursor = 0  # 时间/发言人存量回填的扫描游标
        self._scrub_stats = {"changed": 0, "emptied": 0}
        self.path = path
        self._active_cache = {}          # sid -> (取的时刻, 行列表) ✓ 见 active() ✓
        self._group_cache = {}           # 身份/会话组缓存（写入时由 connect() 清空）
        self._identity_links = None     # None=未知；False=无组无别名（热路径快退）

    async def call(self, method, *args, **kwargs):
        # SQLite "database is locked" is transient (WAL + busy_timeout still
        # surfaces it on lock-upgrade deadlocks / long batch transactions).
        # Retrying here keeps startup and background workers from failing
        # outright or leaving the plugin stuck in a failed-initialize state.
        attempts = 4
        for attempt in range(attempts):
            operation = asyncio.create_task(
                asyncio.to_thread(getattr(self, method), *args, **kwargs)
            )
            try:
                return await asyncio.shield(operation)
            except asyncio.CancelledError:
                # Cancelling a coroutine does not stop its SQLite worker thread.
                # Join it before reload may open the same database with a new engine.
                await asyncio.gather(operation, return_exceptions=True)
                raise
            except sqlite3.OperationalError as exc:
                text = str(exc).lower()
                if ("locked" not in text and "busy" not in text) or attempt == attempts - 1:
                    raise
                await asyncio.sleep(0.15 * (attempt + 1))

    def requeue_running(self):
        with self.connect() as db:
            db.execute(
                "UPDATE jobs SET state='queued',detail='paused during reload' WHERE state='running'"
            )

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=20000")
        # FTS 触发器要用到它（连接级注册，成本可忽略）
        from .retrieval import index_grams

        db.create_function("index_grams", 1, index_grams)
        # ★ 2026-09-18：只要这次连接里发生过**写入**，就让 active() 的缓存立刻失效 ✓
        #   用 total_changes 判断 ⇒ **不需要**逐个写方法去调 invalidate ✓
        #   以后新增的任何写路径都不会漏 ✓（漏一个就会读到过期数据 ✗）
        #   读连接 total_changes 恒为 0 ⇒ 不干扰缓存命中 ✓
        before = db.total_changes
        try:
            with db:
                yield db
        finally:
            try:
                if db.total_changes != before:
                    self._active_cache.clear()
                    self._group_cache.clear()
                    self._identity_links = None
            except Exception:                      # 连接已坏 ⇒ 保险起见全清 ✓
                self._active_cache.clear()
                self._group_cache.clear()
            db.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            with closing(sqlite3.connect(self.path)) as source:
                if source.execute("PRAGMA user_version").fetchone()[0] < 3:
                    backup = self.path.with_name(self.path.stem + ".pre-v3.sqlite3")
                    if not backup.exists():
                        temporary = backup.with_suffix(".tmp")
                        with closing(sqlite3.connect(temporary)) as target:
                            source.backup(target)
                        temporary.replace(backup)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS records (
              id TEXT PRIMARY KEY, sid TEXT NOT NULL, role TEXT NOT NULL,
              level INTEGER NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
              summary TEXT NOT NULL, content TEXT NOT NULL, users TEXT NOT NULL,
              -- speaker：这条是谁说的（显示名）。users 是"可见范围"，别混用 ✗
              speaker TEXT NOT NULL DEFAULT '',
              -- ★ 2026-10-11：这条是谁说的（**id**，形如 qq:12345）✓
              --   为什么必须存 id：判断"是不是机器人自己说的"只能靠 id 比对 ✓
              --   只存显示名会被重名/改名搞错 ✗，用 users 更是完全错的（那是可见范围 ✗）
              speaker_id TEXT NOT NULL DEFAULT '',
              -- 轮换槽位的记账：展示过几次 / 被真正用到几次（用于排序与冷却）
              rotate_shown INTEGER NOT NULL DEFAULT 0,
              rotate_used INTEGER NOT NULL DEFAULT 0,
              active INTEGER NOT NULL DEFAULT 1, deleted INTEGER NOT NULL DEFAULT 0,
              revision INTEGER NOT NULL DEFAULT 1, permanent INTEGER NOT NULL DEFAULT 0,
              position INTEGER NOT NULL, event_key TEXT UNIQUE, created REAL NOT NULL,
              importance INTEGER NOT NULL DEFAULT 0,
              source_kind TEXT NOT NULL DEFAULT '',
              tool_kind TEXT NOT NULL DEFAULT '',
              -- ★ 2026-12-09（用户要求）：锁定的永久记忆**不被自动整理/自动提取移出活跃**
              --   只会被"人"手动移出（WebUI 按钮），模型侧一律拒绝 ✗
              locked INTEGER NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS record_context ON records(sid,active,deleted,level DESC,position);
            CREATE INDEX IF NOT EXISTS record_time ON records(level,start,end);
            CREATE TABLE IF NOT EXISTS edges (
              parent TEXT NOT NULL REFERENCES records(id), child TEXT NOT NULL REFERENCES records(id),
              ordinal INTEGER NOT NULL, PRIMARY KEY(parent,child));
            CREATE TABLE IF NOT EXISTS facts (
              id TEXT PRIMARY KEY, sid TEXT NOT NULL, category TEXT NOT NULL, subject TEXT NOT NULL,
              content TEXT NOT NULL, reason TEXT NOT NULL, scenario TEXT NOT NULL, tags TEXT NOT NULL,
              relations TEXT NOT NULL, sources TEXT NOT NULL, fingerprint TEXT NOT NULL,
              common_scope TEXT NOT NULL DEFAULT '',
              deleted INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1,
              audited REAL NOT NULL DEFAULT 0, importance INTEGER NOT NULL DEFAULT 5,
              merge_pending INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL DEFAULT 0,
              rewrite_pending INTEGER NOT NULL DEFAULT 0,
              rewrite_attempts INTEGER NOT NULL DEFAULT 0,
              -- 事件时间区间（来源记录的时间跨度）。注意 created 是"入库时刻"，
              -- 两者不是一回事 ✗：今天整理出一周前的事，created=今天、event_at=那天。
              event_at REAL NOT NULL DEFAULT 0,
              event_end REAL NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS fact_identity ON facts(sid,subject,fingerprint,deleted);
            CREATE INDEX IF NOT EXISTS fact_subject ON facts(sid,subject,category,deleted);
            -- 注意：依赖新增列的索引必须放在下面的 ALTER 迁移**之后**建，
            -- 否则老库（还没有那一列）会在这一步直接报 no such column ✗
            CREATE TABLE IF NOT EXISTS short_ids (
              short TEXT PRIMARY KEY, real TEXT NOT NULL UNIQUE, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS short_id_real ON short_ids(real);
            -- 全局词面扫描与永久记忆整理都按这两个条件筛
            CREATE INDEX IF NOT EXISTS fact_scan ON facts(deleted,merge_pending);
            CREATE INDEX IF NOT EXISTS record_permanent ON records(permanent)
              WHERE permanent=1;
            CREATE TABLE IF NOT EXISTS versions (
              id INTEGER PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL,
              snapshot TEXT NOT NULL, reason TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS jobs (
              id TEXT PRIMARY KEY, kind TEXT NOT NULL, sid TEXT NOT NULL, state TEXT NOT NULL,
              detail TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS job_unique ON jobs(kind,sid) WHERE state IN ('queued','running');
            CREATE TABLE IF NOT EXISTS job_items (
              id INTEGER PRIMARY KEY, job_id TEXT NOT NULL, kind TEXT NOT NULL,
              target TEXT NOT NULL, action TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
              before TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS job_item_job ON job_items(job_id);
            -- v2.18.70：回收站每行都要查一次「这条最后什么时候被改/删」
            -- （SELECT max(created) FROM versions WHERE kind=? AND target=?）
            -- 而 versions 表**原先没有任何索引** ⇒ 每行一次全表扫描 ⇒ 页签一切换就卡 ✗
            -- 单表可达数万行（每次编辑/合并/快照都写一条）⇒ 这里补一个覆盖索引 ✓
            CREATE INDEX IF NOT EXISTS version_target ON versions(kind, target, created);
            CREATE TABLE IF NOT EXISTS vectors (
              id TEXT PRIMARY KEY REFERENCES records(id), model TEXT NOT NULL,
              revision INTEGER NOT NULL, vector TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
            -- ★ 2026-10-11：字符串型的小状态（目前用来持久化"机器人自己的 id" ✓）
            --   为什么需要：面板请求**没有事件** ✗ 拿不到 self_id ⇒ 必须能从库里读回来 ✓
            CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS migration_items (
              source TEXT NOT NULL, source_key TEXT NOT NULL, digest TEXT NOT NULL,
              record_id TEXT REFERENCES records(id), reason TEXT NOT NULL,
              file_hash TEXT NOT NULL, metadata TEXT NOT NULL, created REAL NOT NULL,
              PRIMARY KEY(source,source_key,digest));
            CREATE TABLE IF NOT EXISTS migration_reports (source TEXT PRIMARY KEY, report TEXT NOT NULL);
            INSERT OR IGNORE INTO meta VALUES ('revision',0);
            CREATE TABLE IF NOT EXISTS entities (
              id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
              revision INTEGER NOT NULL DEFAULT 1, updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS entity_names (
              id INTEGER PRIMARY KEY AUTOINCREMENT, entity_id TEXT NOT NULL REFERENCES entities(id),
              name TEXT NOT NULL, source TEXT NOT NULL, context TEXT NOT NULL,
              observed REAL NOT NULL, reason TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS name_entity ON entity_names(entity_id,observed DESC);
            CREATE TABLE IF NOT EXISTS identity_groups (
              id TEXT PRIMARY KEY, kind TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS identity_group_members (
              group_id TEXT NOT NULL, entity_id TEXT NOT NULL, created REAL NOT NULL,
              PRIMARY KEY(group_id, entity_id));
            CREATE INDEX IF NOT EXISTS identity_group_entity ON identity_group_members(entity_id);
            CREATE TABLE IF NOT EXISTS entity_aliases (
              alias_id TEXT PRIMARY KEY, canonical_id TEXT NOT NULL,
              kind TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
              created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS entity_alias_canonical ON entity_aliases(canonical_id);
            CREATE TABLE IF NOT EXISTS identity_migrations (
              id TEXT PRIMARY KEY, mode TEXT NOT NULL, kind TEXT NOT NULL,
              source_id TEXT NOT NULL, target_id TEXT NOT NULL,
              counts TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL,
              undone_at REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS identity_migration_rows (
              migration_id TEXT NOT NULL, table_name TEXT NOT NULL, row_id TEXT NOT NULL,
              before_json TEXT NOT NULL, after_hash TEXT NOT NULL,
              PRIMARY KEY(migration_id, table_name, row_id));
            CREATE TABLE IF NOT EXISTS self_accounts (
              account_id TEXT PRIMARY KEY,
              label TEXT NOT NULL DEFAULT '',
              status TEXT NOT NULL DEFAULT 'active',
              source TEXT NOT NULL DEFAULT 'event',
              created REAL NOT NULL,
              updated REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS ooc_skips (
              kind TEXT NOT NULL,
              item_id TEXT NOT NULL,
              revision INTEGER NOT NULL,
              decision TEXT NOT NULL DEFAULT 'keep',
              created REAL NOT NULL,
              PRIMARY KEY(kind, item_id));
            """)

            # ★ 2026-09-18 性能审计：压缩预检 `compress_probe` 的**覆盖索引** ✓
            #   预检只回 (非永久行数, 最早 end, 最新 end) ✓ 但没有覆盖索引时
            #   SQLite 仍要按 3000 行回表 ⇒ 实测 6.7 ms ✗（够用但不够快 ✓）
            #   这个索引正好包含查询用到的全部列 ⇒ **纯索引扫描、零回表** ✓
            db.execute(
                "CREATE INDEX IF NOT EXISTS record_probe ON records("
                "sid, active, deleted, permanent, end)"
            )

            # ★ 2026-09-18：清理「身份绑定」撤除后**留在老库里的废弃表** ✓
            #   该功能已整体摘除（判据站不住 ✗ 用户决定不要 ✓）⇒ 表里只剩死数据 ✓
            #   用户要求："不会误伤、安全即可" ✓ ⇒ **四道保险**：
            #     ① 表不存在 ⇒ 什么都不做 ✓（新库/已清过 ⇒ 幂等 ✓）
            #     ② **列结构必须与当年创建的一模一样**才删 ✓
            #        （万一以后有别的表叫这名 ✗ ⇒ **跳过**并只记一行 warning ✓）
            #     ③ 全程 try/except ⇒ **绝不影响启动** ✓
            #     ④ 只 DROP 这一张表 ✓ 不碰任何其它表/数据 ✓
            try:
                cols = [r[1] for r in db.execute("PRAGMA table_info(entity_links)")]
                if cols:
                    if cols == ["raw", "canonical", "source", "evidence", "created"]:
                        db.execute("DROP TABLE entity_links")
                        logger.info(
                            "[记忆·Z] 已清理废弃的 entity_links 表（身份绑定功能已撤除 ✓）"
                        )
                    else:
                        logger.warning(
                            "[记忆·Z] 同名表 entity_links 列结构不符（%s）⇒ 跳过不动 ✓", cols
                        )
            except Exception:
                logger.debug("[记忆·Z] 清理废弃表失败（已忽略 ✓）", exc_info=True)
            _jcols = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            if "automatic" not in _jcols:
                # 给旧库补列 ✓（默认 0 = 手动 ⇒ 老任务照旧显示 ✓ 不改变历史行为 ✓）
                db.execute(
                    "ALTER TABLE jobs ADD COLUMN automatic INTEGER NOT NULL DEFAULT 0"
                )
            columns = {r[1] for r in db.execute("PRAGMA table_info(records)")}
            if "visibility" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN visibility TEXT NOT NULL DEFAULT 'session'"
                )
            if "cold" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN cold INTEGER NOT NULL DEFAULT 0"
                )
            if "archived_at" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN archived_at REAL NOT NULL DEFAULT 0"
                )
                # Existing archives start their 180-day clock at upgrade time.
                db.execute(
                    "UPDATE records SET archived_at=? WHERE active=0 AND archived_at=0",
                    (time.time(),),
                )
            if "importance" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN importance INTEGER NOT NULL DEFAULT 0"
                )
            if "category" not in columns:
                # 永久记忆也带类别（沿用事实那套词汇 + rule/note）
                db.execute(
                    "ALTER TABLE records ADD COLUMN category TEXT NOT NULL DEFAULT ''"
                )
            if "access_count" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN access_count INTEGER NOT NULL DEFAULT 0"
                )
            if "last_accessed" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN last_accessed REAL NOT NULL DEFAULT 0"
                )
            if "tidy_at" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN tidy_at REAL NOT NULL DEFAULT 0"
                )
            if "speaker" not in columns:
                # 这条是谁说的（显示名）。users 是"可见范围"，不是同义词 ✗
                db.execute(
                    "ALTER TABLE records ADD COLUMN speaker TEXT NOT NULL DEFAULT ''"
                )
            if "speaker_id" not in columns:
                # ★ 2026-10-11 修线上事故 ✗→✓：
                #   这条 ALTER 之前被**错误地塞进上面 speaker 的 db.execute 里**（当第二个参数 ✗），
                #   而且嵌套在 `if "speaker" not in columns` 里 ⇒ 老库（已有 speaker）**永远进不去** ✗
                #   ⇒ 存量库根本没加这一列 ⇒ attach_evidence 报 "no such column: speaker_id" ✗
                #   现在独立成块、独立执行 ✓（幂等 ✓）
                db.execute(
                    "ALTER TABLE records ADD COLUMN speaker_id TEXT NOT NULL DEFAULT ''"
                )
            if "locked" not in columns:
                # 锁定的永久记忆不参与自动整理（旧库默认 0 = 未锁定 ✓ 行为不变 ✓）
                db.execute(
                    "ALTER TABLE records ADD COLUMN locked INTEGER NOT NULL DEFAULT 0"
                )
            if "source_kind" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN source_kind TEXT NOT NULL DEFAULT ''"
                )
                db.execute(
                    "ALTER TABLE records ADD COLUMN tool_kind TEXT NOT NULL DEFAULT ''"
                )
            if "rotate_shown" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN rotate_shown INTEGER NOT NULL DEFAULT 0"
                )
                db.execute(
                    "ALTER TABLE records ADD COLUMN rotate_used INTEGER NOT NULL DEFAULT 0"
                )
            # ★ 冷归档（P7）：此索引必须建在 cold / archived_at **确实存在之后** ✓
            #   （上面 368/372 行已补齐这两列 ✓；try 兜底 ⇒ 万一失败也只是慢一点 ✗ 不影响初始化 ✓）
            try:
                db.execute(
                    "CREATE INDEX IF NOT EXISTS record_cold ON records(cold, archived_at)"
                )
                # 回收站（deleted=1）单条件也要能走索引 ✓（复合索引里 deleted 在第 3 位 ⇒ 用不上 ✗）
                db.execute(
                    "CREATE INDEX IF NOT EXISTS record_deleted ON records(deleted) WHERE deleted=1"
                )
            except sqlite3.Error:
                logger.debug("[cold] record_cold / record_deleted 索引创建失败（忽略 ✓ 只是慢一点）")
            # ★ 2026-09-18：**事实侧也要记账** ✓
            #   原来 `mark_rotation` / `rotation_stats` / `rotation_pick` 只认 records ✗
            #   而事实轮换的候选是 facts 的行 ✓ ⇒ 用事实 id 去 UPDATE records
            #   ⇒ **匹配 0 行、静默无效果** ✗ ⇒ 事实轮换永远学不到"哪条被用过" ✓
            #   （只剩内存里的冷却 + seen 窗口 ✓ 重启即忘 ⇒ 每次从同几条重新开始 ✓）
            fact_columns = {r[1] for r in db.execute("PRAGMA table_info(facts)")}
            if "rotate_shown" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN rotate_shown INTEGER NOT NULL DEFAULT 0"
                )
                db.execute(
                    "ALTER TABLE facts ADD COLUMN rotate_used INTEGER NOT NULL DEFAULT 0"
                )
            # ★ 2026-09-23：**被用次数的时间戳** ✓
            #   没有它 ⇒ `rotate_used` 只增不减 ⇒ "用够几次"变成永久免沉（没有出口）✗
            #   旧库补 0 ⇒ 计分侧按"不衰减"处理 ⇒ 存量数据的命运一点不变 ✓
            if "rotate_used_at" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN rotate_used_at REAL NOT NULL DEFAULT 0"
                )
            if "search_body" not in columns:
                db.execute(
                    "ALTER TABLE records ADD COLUMN search_body TEXT NOT NULL DEFAULT ''"
                )
            job_item_columns = {r[1] for r in db.execute("PRAGMA table_info(job_items)")}
            if "before" not in job_item_columns:
                db.execute(
                    "ALTER TABLE job_items ADD COLUMN before TEXT NOT NULL DEFAULT ''"
                )
            fact_columns = {r[1] for r in db.execute("PRAGMA table_info(facts)")}
            if "importance" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN importance INTEGER NOT NULL DEFAULT 5"
                )
            if "merge_pending" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN merge_pending INTEGER NOT NULL DEFAULT 0"
                )
            if "rewrite_pending" not in fact_columns:
                # 降级拼接（模型输出不可用 → 按时间拼接）出来的事实：等着重做
                db.execute(
                    "ALTER TABLE facts ADD COLUMN rewrite_pending INTEGER NOT NULL DEFAULT 0"
                )
            if "rewrite_attempts" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN rewrite_attempts INTEGER NOT NULL DEFAULT 0"
                )
            if "event_at" not in fact_columns:
                # 事件时间区间（来源记录的时间跨度）；created 是"入库时刻"
                db.execute(
                    "ALTER TABLE facts ADD COLUMN event_at REAL NOT NULL DEFAULT 0"
                )
                db.execute(
                    "ALTER TABLE facts ADD COLUMN event_end REAL NOT NULL DEFAULT 0"
                )
            if "created" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN created REAL NOT NULL DEFAULT 0"
                )
                db.execute(
                    "UPDATE facts SET created=coalesce((SELECT max(r.start) FROM records r,"
                    " json_each(facts.sources) s WHERE r.id=s.value),0)"
                )
            if "common_scope" not in fact_columns:
                db.execute(
                    "ALTER TABLE facts ADD COLUMN common_scope TEXT NOT NULL DEFAULT ''"
                )
            # 依赖新增列的索引要放在迁移**之后**建：老库要先补齐列，
            # 否则这一步直接 `no such column`（v2.13.0 的线上事故就出在这）
            db.execute(
                "CREATE INDEX IF NOT EXISTS fact_rewrite ON facts(rewrite_pending) "
                "WHERE rewrite_pending=1"
            )
            db.execute(
                "UPDATE jobs SET state='queued',detail='resumed after restart' WHERE state='running'"
            )
            db.execute("PRAGMA user_version=5")
            db.execute(
                "INSERT OR IGNORE INTO entities(id,kind,name,updated) SELECT DISTINCT value,'user','',0 FROM records,json_each(records.users)"
            )
            db.execute(
                "INSERT OR IGNORE INTO entities(id,kind,name,updated) SELECT DISTINCT sid,'session','',0 FROM records"
            )
            db.execute(
                "INSERT OR IGNORE INTO entities(id,kind,name,updated) SELECT DISTINCT subject,'user','',0 FROM facts WHERE subject LIKE 'legacy:%'"
            )
            # v2.25.0：机器人自己的稳定主体（UI 显示「我」，后台模型用稳定 ID self）
            db.execute(
                "INSERT OR IGNORE INTO entities(id,kind,name,updated) VALUES (?,?,?,?)",
                (identity.SELF, "self", "我", 0),
            )
            db.execute(
                "UPDATE entities SET name=? WHERE id=? AND name IS NOT ?",
                ("我", identity.SELF, "我"),
            )

        # 检索索引：可用就建（派生数据，失败不影响任何功能）
        try:
            self.setup_search_index()
        except sqlite3.Error:
            self._fts_state = "unavailable"
            logger.debug("[记忆·Z] 本机 SQLite 不支持 FTS5，检索走全表路径")

    def setup_search_index(self):
        """建立 FTS5 检索索引（可用才建；不可用就永久走全表路径）。

        索引是**派生数据**：删了、坏了都能从 records 原表重建，所以
        存量用户不需要做任何事，这里失败也不影响任何功能。
        """
        with self.connect() as db:
            # 外部内容表：索引体就是 records.search_body 这一列。
            # contentless 表在"删除/改写"时要求提供与索引时完全一致的原文，
            # 恢复旧快照等场景会因此报错；外部内容表没有这个问题，还自带 rebuild。
            db.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5("
                "body, content='records', content_rowid='rowid')"
            )
            # 索引体存在记录的 search_body 列里（写入时算好），触发器只做搬运——
            # 触发器里调 Python 函数会让「用原生连接写库」直接报 SQL logic error。
            for stale in ("records_fts_ai", "records_fts_au", "records_fts_ad"):
                db.execute("DROP TRIGGER IF EXISTS %s" % stale)
            db.execute(
                """CREATE TRIGGER records_fts_ai AFTER INSERT ON records
                   BEGIN INSERT INTO records_fts(rowid,body)
                   VALUES (new.rowid, new.search_body); END"""
            )
            db.execute(
                """CREATE TRIGGER records_fts_au AFTER UPDATE OF search_body ON records
                   BEGIN INSERT INTO records_fts(records_fts,rowid,body)
                   VALUES('delete', old.rowid, old.search_body);
                   INSERT INTO records_fts(rowid,body)
                   VALUES (new.rowid, new.search_body); END"""
            )
            db.execute(
                """CREATE TRIGGER records_fts_ad AFTER DELETE ON records
                   BEGIN INSERT INTO records_fts(records_fts,rowid,body)
                   VALUES('delete', old.rowid, old.search_body); END"""
            )
            # 召回时每次都要点一遍「还没进索引的行」（正常情况下一条都没有），
            # 给它一个部分索引：索引扫描 0 行，成本可忽略；
            # 没有它的话这个探测就是全表扫描（12k 条 ≈ 18ms，比索引省的还多）。
            # 注意不能写 ON records(rowid)——CREATE INDEX 不认 rowid 这个别名
            # （no such column: rowid）；普通索引本来就隐含 rowid，够用。
            db.execute(
                "CREATE INDEX IF NOT EXISTS record_unindexed ON records(id) "
                "WHERE search_body=''"
            )
        with self.connect() as db:
            missing = db.execute(
                "SELECT 1 FROM records WHERE search_body='' LIMIT 1"
            ).fetchone()
            row = db.execute(
                "SELECT value FROM meta WHERE key='search_index_scheme'"
            ).fetchone()
            stored = row["value"] if row else None
            if stored is None and not db.execute(
                "SELECT 1 FROM records LIMIT 1"
            ).fetchone():
                # 空库：没有旧索引体要作废，直接把口径记下（新装用户不会看到「回填中」）
                db.execute(
                    "INSERT OR REPLACE INTO meta(key,value) "
                    "VALUES ('search_index_scheme',?)",
                    (SEARCH_INDEX_SCHEME,),
                )
                stored = SEARCH_INDEX_SCHEME
        # 口径不同 = 旧索引体不可用（单字查询会漏），后台重算（见 prepare_search_index）
        self._fts_stale = stored != SEARCH_INDEX_SCHEME
        self._fts_state = (
            "building" if (missing or self._fts_stale) else "ready"
        )
        return True

        # ★ 2026-10-12：建/改检索索引 ⇒ memo 缓存的 search 结果会变 ⇒ 必须失效 ✓
        with self.connect() as db:
            self.bump(db)

    def scrub_capture_text(self, batch=200):
        """存量清洗：把早期版本混进原文/摘要里的协议外壳与思考块清一遍。

        分批扫（``LIMIT batch``），返回是否扫完；改动条数记在
        :meth:`scrub_stats`。**幂等**：只改真的变了的行。
        扫两类行：含 ``<`` 的（可能是外壳）、以及本来就空的（可能是只有外壳的残骸）。

        **清洗后什么都不剩的行移进回收站**（软删，可还原）：那种记录本来就只是
        一层空外壳（``<msg/>`` 之类），留着只会变成一张张空卡片，还白占压缩额度。
        """
        with self.connect() as db:
            rows = db.execute(
                "SELECT rowid, id, level, permanent, role, summary, content FROM records "
                "WHERE rowid > ? AND (instr(content,'<')>0 OR instr(summary,'<')>0 "
                "OR (trim(content)='' AND trim(summary)='')) "
                "ORDER BY rowid LIMIT ?",
                (self._scrub_cursor, batch),
            ).fetchall()
            if not rows:
                return True
            self._scrub_cursor = rows[-1]["rowid"]
            updates, emptied = [], []
            for row in rows:
                content = scrub_row_text(row["level"], row["role"], row["content"])
                summary = scrub_row_text(row["level"], row["role"], row["summary"])
                if content == row["content"] and summary == row["summary"]:
                    # 本来就空、且不是可回收的 L0（永久记忆/存档不动）：保持原样
                    if row["level"] == 0 and not row["permanent"] and not summary:
                        emptied.append(row)
                    continue
                if not content and not summary and row["level"] == 0 and not row["permanent"]:
                    emptied.append(row)
                    continue
                updates.append(
                    (
                        content,
                        summary,
                        search_body_of(summary or content),
                        row["rowid"],
                    )
                )
            if updates:
                db.executemany(
                    "UPDATE records SET content=?, summary=?, search_body=? "
                    "WHERE rowid=?",
                    updates,
                )
            for row in emptied:
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('record',?,?,?,?)",
                    (
                        row["id"],
                        dump(dict(row)),
                        "清洗后为空：这条原始记录只有协议外壳（如 <msg/>），已移入回收站",
                        time.time(),
                    ),
                )
                db.execute(
                    "UPDATE records SET deleted=1,revision=revision+1 WHERE id=?",
                    (row["id"],),
                )
        self._scrub_stats["changed"] += len(updates)
        self._scrub_stats["emptied"] += len(emptied)
        return False

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：清洗/重写记录正文 ⇒ 注入的 context 会变
        with self.connect() as db:
            self.bump(db)

    def backfill_time_provenance(self, batch=300):
        """存量迁移：给老数据补上「事件时间」与「发言人」。

        - `facts.event_at/event_end`：按 `sources` 里那些存档记录的 start 取最小/最大值
          （纯 SQL，一次搞定）。老库这个字段是空的，不补的话注入里就没有时间 ✗
        - `records.speaker`：显示名。优先用 `users` 里唯一的那个人；否则从正文开头的
          `[名字] ` 前缀里取（宿主渲染常常带这个前缀）。分批做，因为要查一次名字映射。

        幂等：只动 `event_at=0` / `speaker=''` 的行。

        返回 ``{facts, records, scanned, unresolved}``：
        - facts=补上事件时间的事实条数（**必须计**，否则只补事实时调用方会以为啥也没做 ✗）
        - records=补上发言人的记录条数；scanned=本批扫过的候选条数
        - unresolved=扫到但**判定不出来**的（群聊多人 + 正文没带名字）
        """
        facts_filled = 0
        with self.connect() as db:
            facts_filled = db.execute(
                "UPDATE facts SET"
                " event_at=coalesce((SELECT min(r.start) FROM records r,"
                "   json_each(facts.sources) s WHERE r.id=s.value),0),"
                " event_end=coalesce((SELECT max(r.start) FROM records r,"
                "   json_each(facts.sources) s WHERE r.id=s.value),0)"
                " WHERE event_at=0 AND sources<>'[]'"
            ).rowcount or 0
            rows = db.execute(
                "SELECT rowid,id,users,content FROM records"
                " WHERE speaker='' AND role='user' AND rowid > ? LIMIT ?",
                (self._time_cursor, int(batch)),
            ).fetchall()
            if rows:
                self._time_cursor = rows[-1]["rowid"]
        if not rows:
            return {
                "facts": facts_filled,
                "records": 0,
                "scanned": 0,
                "unresolved": 0,
            }
        wanted = set()
        for row in rows:
            try:
                users = json.loads(row["users"] or "[]")
            except (TypeError, ValueError):
                users = []
            if len(users) == 1 and users[0]:
                wanted.add(str(users[0]))
        names = {}
        if wanted:
            with self.connect() as db:
                names = {
                    row["id"]: (row["name"] or "").strip()
                    for row in db.execute(
                        "SELECT id,name FROM entities WHERE id IN (%s)"
                        % ",".join("?" * len(wanted)),
                        sorted(wanted),
                    ).fetchall()
                }
        updates = []
        for row in rows:
            try:
                users = json.loads(row["users"] or "[]")
            except (TypeError, ValueError):
                users = []
            speaker = ""
            if len(users) == 1:
                speaker = names.get(str(users[0]), "") or ""
            if not speaker:
                match = re.match(r"\s*[\[【]([^\]】\n]{1,24})[\]】]", row["content"] or "")
                speaker = (match.group(1).strip() if match else "") or ""
            if speaker:
                updates.append((speaker, row["id"]))
        if updates:
            with self.connect() as db:
                db.executemany(
                    "UPDATE records SET speaker=? WHERE id=?", updates
                )
        return {
            "facts": facts_filled,
            "records": len(updates),
            "scanned": len(rows),
            "unresolved": len(rows) - len(updates),
        }

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：回填时间来源 ⇒ 注入里显示的时间会变
        with self.connect() as db:
            self.bump(db)

    def permanents_need_tidy(self, sid, days):
        """这个会话里是否有"太久没被整理"的永久记忆（v2.16.3 周期整理用）。

        `permanent_tidy_days` 原来只是"整理时挑哪些记录"的间隔；
        现在同时当作"至少多久整理一次"：没有任何超重也会定期体检一次 ✓
        """
        cutoff = time.time() - max(0, int(days)) * 86400
        with self.connect() as db:
            row = db.execute(
                "SELECT 1 FROM records WHERE sid IN (SELECT value FROM json_each(?))"
                " AND level=100 AND deleted=0 AND active=1 AND cold=0 AND locked=0"
                " AND (tidy_at=0 OR tidy_at<?) LIMIT 1",
                (dump(self.session_group_ids(sid) or [sid]), cutoff),
            ).fetchone()
        return bool(row)

    def prepare_capture_scrub(self):
        """是否还需要跑一次存量清洗（口径版本记在 meta 里，升级后会自动再跑一次）。

        注意 meta.value 可能被 SQLite 存成整数（"2" → 2），所以按字符串比。
        """
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM meta WHERE key='capture_scrub'"
            ).fetchone()
        return str(row["value"] if row else "") != CAPTURE_SCRUB_VERSION

    def finish_capture_scrub(self):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO meta(key,value) VALUES ('capture_scrub',?)",
                (CAPTURE_SCRUB_VERSION,),
            )
        return True

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：同上：收尾重写 ⇒ context 会变
        with self.connect() as db:
            self.bump(db)

    def scrub_stats(self):
        return dict(self._scrub_stats)

    def prepare_search_index(self):
        """索引体口径升级时作废旧索引体；返回是否作了废（后台回填会重算）。

        用 UPDATE 而不是 DROP：AFTER UPDATE OF search_body 触发器会把 FTS 里的
        旧词元删掉，避免外部内容表"与索引时不一致"（那会直接报 SQL logic error）。
        在后台任务里跑，不阻塞插件加载。
        """
        if not getattr(self, "_fts_stale", False):
            return False
        # 分批提交：一次 UPDATE 全表的写锁会持续很久，启动期间其它写入
        # 会撞 SQLITE_BUSY/“database is locked”而把插件初始化搞失败。
        batch = 200
        with self.connect() as db:
            last = 0
            while True:
                rows = db.execute(
                    "SELECT rowid FROM records WHERE rowid>? AND search_body<>'' "
                    "ORDER BY rowid LIMIT ?",
                    (last, batch),
                ).fetchall()
                if not rows:
                    break
                db.executemany(
                    "UPDATE records SET search_body='' WHERE rowid=?",
                    [(r["rowid"],) for r in rows],
                )
                db.commit()
                last = rows[-1]["rowid"]
            db.execute(
                "INSERT OR REPLACE INTO meta(key,value) VALUES ('search_index_scheme',?)",
                (SEARCH_INDEX_SCHEME,),
            )
            db.commit()
        self._fts_stale = False
        return True

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：检索索引 ⇒ search 会变
        with self.connect() as db:
            self.bump(db)

    def index_backfill(self, batch=500):
        """补齐 search_body 列与索引；返回是否已全部覆盖（供后台分批调用）。

        每批都必须让候选集**真的变小**，否则循环永不结束：没有可检索文字的摘要
        写占位符（见 search_body_of），所以它们处理完就不再是「未进索引」的行。
        """
        with self.connect() as db:
            rows = db.execute(
                "SELECT rowid, summary FROM records WHERE search_body='' LIMIT ?",
                (batch,),
            ).fetchall()
            if not rows:
                # 索引本机不可用时不要"修好"状态：那会让召回每次白试一遍。
                if self._fts_state != "unavailable":
                    self._fts_state = "ready"
                return True
            bodies = [search_body_of(row["summary"]) for row in rows]
            db.executemany(
                "UPDATE records SET search_body=? WHERE rowid=?",
                [(body, row["rowid"]) for body, row in zip(bodies, rows)],
            )
        self._fts_stats["filled"] += len(bodies)
        self._fts_stats["plain"] += sum(1 for body in bodies if body == NO_TOKENS)
        return False

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：补索引 ⇒ search 会变
        with self.connect() as db:
            self.bump(db)

    def rebuild_search_index(self):
        """整表重建（异常或版本升级时用）。"""
        with self.connect() as db:
            for row in db.execute("SELECT rowid, summary FROM records").fetchall():
                db.execute(
                    "UPDATE records SET search_body=? WHERE rowid=?",
                    (search_body_of(row["summary"]), row["rowid"]),
                )
            db.execute("INSERT INTO records_fts(records_fts) VALUES('rebuild')")
        self._fts_state = "ready"
        return True

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：重建索引 ⇒ search 会变
        with self.connect() as db:
            self.bump(db)

    # TODO(v2.19): 按年份分库（方案见 README「L0 容量、分库预留与决策触发线」）
    #   触发线：库 > 500MB / FTS 查询 > 200ms / vacuum > 60s / 单年条目 > 50 万
    #   方案：records_YYYY.db，往年库只读 + 当年库读写，检索时 ATTACH 跨库查询
    #   开关：archive_shard_from_year（0 = 关闭，默认）。现在只保留 id/时间戳稳定这一前提 ✓

    def capacity_stats(self, conn=None):
        """容量仪表：每层条数 / 库大小 / 索引条数 / 逐年增长（P0）。

        供 /status 与界面显示，用来判断何时该分库（见 README 的触发线）。
        防御式：取不到连接或某项查不到就跳过，绝不影响插件运行 ✓

        ⚠️ 连接必须走 self.connect()（本 store 只提供这个上下文管理器）。
        曾经写成 getattr(self, "conn"/"_conn"/"db") —— 那三个属性根本不存在 ✗
        → 每次都在开头 return {} → /status.capacity 恒为空 →
        首页「L0 容量」永远显示「—」（用户实测报告 ✓）
        """
        out = {"levels": {}, "years": {}, "db_bytes": 0, "fts_rows": 0}
        try:
            ctx = self.connect() if conn is None else _nullcontext(conn)
            with ctx as db:
                for key, sql in (
                    ("levels", "SELECT level, count(*) FROM records GROUP BY level"),
                    (
                        "years",
                        "SELECT substr(datetime(created, 'unixepoch'), 1, 4), count(*) "
                        "FROM records GROUP BY 1",
                    ),
                ):
                    try:
                        out[key] = {str(k): v for k, v in db.execute(sql)}
                    except Exception:
                        pass
                try:
                    out["db_bytes"] = (
                        db.execute("PRAGMA page_count").fetchone()[0]
                        * db.execute("PRAGMA page_size").fetchone()[0]
                    )
                except Exception:
                    pass
                try:
                    out["fts_rows"] = db.execute("SELECT count(*) FROM records_fts").fetchone()[0]
                except Exception:
                    pass
        except Exception:
            return {}
        return out

    def expand_query(self, keyword, limit=4):
        """查询词沿**已记录的线索**扩一步：实体别名 + 已核实关系的客体 ✓

        设计原则：**不做自由联想** ✗ —— 只用库里已经写明的东西（别名表 + 关系 JSON）。
        四条闸门：
          ① 只走一步（不沿着新词再扩，防止越扩越远）
          ② 最多 limit 个扩展词
          ③ 词长 ≥2（丢掉单字与标点）
          ④ 去重，且不得包含原查询词
        只读 ✓ 不改任何数据。返回额外词列表（可能为空）。
        """
        words = [w for w in re.split(r"[\s,，、;；/|]+", str(keyword or "")) if len(w) >= 2][:4]
        if not words:
            return []
        extra, seen = [], set(words)
        with self.connect() as db:
            for word in words:
                ids = [r[0] for r in db.execute(
                    "SELECT id FROM entities WHERE name=?"
                    " UNION SELECT entity_id FROM entity_names WHERE name=?",
                    (word, word),
                )]
                if not ids:
                    continue
                marks = ",".join("?" * len(ids))
                rows = db.execute(
                    "SELECT DISTINCT json_extract(rel.value, '$.object')"
                    " FROM facts f, json_each(f.relations) rel"
                    # relations 为空串/脏值时 json_each 会抛 malformed JSON ✗ → 必须 json_valid 过滤（实测确认）
                    " WHERE f.deleted=0 AND json_valid(f.relations)"
                    " AND f.relations IS NOT NULL AND f.relations != ''"
                    " AND f.subject IN (%s)" % marks,
                    ids,
                ).fetchall()
                for (obj,) in rows:
                    # 只接受**非空字符串**：缺 object / object 是 null 或数字时，
                    # json_extract 会给 None 或数字 ✗ —— str(None) 会变成字面量 "None" 被当检索词（实测坑）
                    if not isinstance(obj, str):
                        continue
                    obj = obj.strip()
                    # 只扩"人能读的名字" ✗ —— 实体 id（如 qq:2）当检索词只会带来噪声
                    if len(obj) >= 2 and ":" not in obj and obj not in seen:
                        seen.add(obj)
                        extra.append(obj)
                        if len(extra) >= limit:
                            return extra
        return extra

    def search_index_state(self):
        """索引状态：unavailable / ready / building（供界面显示，不查库）。"""
        return self._fts_state

    def search_index_stats(self):
        """本次补齐的条数（供日志说明「到底好没好」）。"""
        return dict(self._fts_stats)

    def abandon_search_index(self):
        """回填失败时降级：索引不再参与检索（全表路径始终是正确的那个）。

        绝不能把状态留在 building —— 那会让界面永远显示「索引 回填中」，
        却既没有在回填、也不会好。
        """
        self._fts_state = "unavailable"
        return self._fts_state

    def _note_fts(self, path, detail):
        """记录本轮召回的取数路径（**只写日志 + 记一个内部标记，不参与任何逻辑** ✓）

        ★ 2026-09-20：用于"卡回复"排查 —— 让人一眼看出本轮到底走了哪条路、为什么。
          设计要点：
            · 同一 (path, reason) **只在变化时记一条 info** ⇒ 不会每轮刷屏 ✓
            · 每轮都记一条 debug ⇒ 需要细节时把日志级别调到 DEBUG ✓
            · 绝不影响返回结果（不读也不写业务数据 ✓）
        """
        last = getattr(self, "_fts_last_note", None)
        key = (path, detail if path != "fast" else "")
        if key != last:
            self._fts_last_note = key
            if path == "fast":
                logger.info("[recall] 索引快路径生效（%s）", detail)
            else:
                logger.info(
                    "[recall] 本轮走全表参照路径（%s）—— 结果与快路径逐条一致，只是速度较慢；"
                    "索引就绪后会自动回到快路径", detail)
        logger.debug("[recall] path=%s %s", path, detail)

    def _fts_hits(self, tokens, cap=1200):
        """用 FTS 索引取候选 rowid；索引不可用/命中过宽时返回 None（走全表）。

        返回 None 只表示"不优化"，不表示"没有命中"——调用方必须退回全表路径，
        这样两条路径的结果始终一致。

        候选里**一定**要带上「还没进索引的行」（外部工具直接写库的老记录）：
        它们在 SQL 里若用 ``search_body='' OR …`` 表达，SQLite 会因为 OR 放弃
        rowid 索引、退化成全表扫描（实测 0.3ms → 18ms，索引等于白建）。
        所以这里直接把它们的 rowid 并进候选列表。
        """
        if not tokens or self._fts_state != "ready":
            self._note_fts("fallback", "fts_state=%s" % self._fts_state)
            return None
        from .retrieval import fts_match_query

        match = fts_match_query(tokens)
        if not match:
            self._note_fts("fallback", "no-match-expr")
            return None
        t0 = time.perf_counter()
        try:
            with self.connect() as db:
                rows = db.execute(
                    "SELECT rowid FROM records_fts WHERE records_fts MATCH ? LIMIT ?",
                    (match, cap + 1),
                ).fetchall()
                missing = db.execute(
                    "SELECT rowid FROM records WHERE search_body='' LIMIT ?",
                    (cap + 1,),
                ).fetchall()
        except sqlite3.Error:
            self._fts_state = "unavailable"
            self._note_fts("fallback", "sqlite-error -> unavailable")
            return None
        if len(rows) > cap or len(missing) > cap:
            self._note_fts("fallback", "too-broad rows=%d missing=%d cap=%d" % (len(rows), len(missing), cap))
            return None
        _n = len(rows) + len(missing)
        self._note_fts("fast", "hits=%d ms=%.2f" % (_n, (time.perf_counter() - t0) * 1000))
        return [row["rowid"] for row in rows] + [row["rowid"] for row in missing]

    def revision(self):
        """当前库版本号（写入即 +1，供进程内缓存判失效）。"""
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM meta WHERE key='revision'"
            ).fetchone()
        return int(row[0]) if row else 0

    @staticmethod
    def bump(db):
        db.execute("UPDATE meta SET value=value+1 WHERE key='revision'")

    def bootstrap_done(self, sid):
        """本会话是否已经播种过（或已决定跳过）。"""
        with self.connect() as db:
            row = db.execute(
                "SELECT 1 FROM meta WHERE key=?", (f"bootstrap:{sid}",)
            ).fetchone()
        return row is not None

    def mark_bootstrap(self, sid, clean=False):
        """记下已处理：清理播种记录后也不会重新播种。

        ``clean=True`` 表示播种当时没有任何会话合并/压缩插件在场，
        这批记录可以确认来源，不需要事后核对。
        """
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO meta VALUES (?,1)", (f"bootstrap:{sid}",)
            )
            if clean:
                db.execute(
                    "INSERT OR REPLACE INTO meta VALUES (?,1)",
                    (f"bootstrap_clean:{sid}",),
                )
            self.bump(db)

    def bootstrap_review(self):
        """有播种记录、但来源无法确认（没有 clean 标记）的会话。"""
        with self.connect() as db:
            rows = db.execute(
                "SELECT DISTINCT r.sid FROM records r WHERE r.deleted=0 "
                "AND r.event_key LIKE ? AND NOT EXISTS "
                "(SELECT 1 FROM meta WHERE key='bootstrap_clean:'||r.sid)",
                ("%:bootstrap:%",),
            ).fetchall()
        return [row["sid"] for row in rows]

    def bootstrap_reviewed(self):
        with self.connect() as db:
            return (
                db.execute(
                    "SELECT 1 FROM meta WHERE key='bootstrap_review_done'"
                ).fetchone()
                is not None
            )

    def mark_bootstrap_reviewed(self):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('bootstrap_review_done',1)")
            self.bump(db)

    def purge_bootstrap(self):
        """软删除历史播种记录；快照留在 versions，且不会重新播种。"""
        report = {"removed": 0, "sessions": 0, "freed_chars": 0}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id,sid,summary FROM records WHERE deleted=0 "
                "AND event_key LIKE ?",
                ("%:bootstrap:%",),
            ).fetchall()
            sessions = set()
            for row in rows:
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('record',?,?,?,?)",
                    (row["id"], dump(dict(row)), "清理历史播种记录", time.time()),
                )
                db.execute(
                    "UPDATE records SET deleted=1,revision=revision+1 WHERE id=?",
                    (row["id"],),
                )
                self._orphan_facts(db, row["id"])
                sessions.add(row["sid"])
                report["removed"] += 1
                report["freed_chars"] += len(row["summary"] or "")
            for sid in sessions:
                db.execute(
                    "INSERT OR REPLACE INTO meta VALUES (?,1)", (f"bootstrap:{sid}",)
                )
            if report["removed"]:
                self.bump(db)
            report["sessions"] = len(sessions)
        return report

    @staticmethod
    def row(row):
        if row is None:
            return None
        result = dict(row)
        for key in ("users", "tags", "relations", "sources"):
            if key in result:
                result[key] = json.loads(result[key])
        if "relations" in result:
            result["relation_warnings"] = [
                {"relation": r, "reason": relation_issue(r)}
                for r in result["relations"]
                if relation_issue(r)
            ]
            result["verified_relations"] = [
                r for r in result["relations"] if not relation_issue(r)
            ]
        return result

    def attach_evidence(self, facts):
        """为每条事实补上「最新一条来源」：src（记录 ID）与 src_user（**这条是谁说的**）。

        注入与工具返回只带一个指针，模型据此就能 ReadMemoryArchive 追到原文。

        ★★ 2026-10-11 修正（重要 ✗→✓）：原来 `src_user = records.users[0]` ✗，
           但 `users` 是**可见范围**（这条记录谁能看到）✗，**不是发言人** ✗
           ⇒ 拿它当"谁说的"完全错 ✗（私聊里可见范围就是对方
             ⇒ 会把**用户**当成机器人自己 ✗ —— 这就是"用户的话被标成自我"的根因 ✓）

           现在改用新列 `records.speaker_id`（捕获时写入的**真正发言人 id** ✓）。
           老记录没有该字段 ⇒ 一律"未知" ⇒ **不判为自我** ✓
           （宁可不挡，也绝不错挡 ✓ —— 自我门槛宁可保守 ✓）
        """
        sources = {s for f in facts for s in f.get("sources", [])}
        if not sources:
            return facts
        with self.connect() as db:
            try:
                rows = [
                    (r["id"], r["start"], r["users"], r["speaker_id"],
                     r["source_kind"], r["tool_kind"], r["role"], r["content"])
                    for r in db.execute(
                        "SELECT id,start,users,speaker_id,source_kind,tool_kind,role,content "
                        "FROM records WHERE id IN"
                        " (SELECT value FROM json_each(?))",
                        (dump(sorted(sources)),),
                    )
                ]
            except sqlite3.OperationalError:
                # ★ 2026-10-11 线上兜底（事故：存量库缺 speaker_id 列 ⇒ 整条记忆链路崩 ✗）
                #   任何**局部**的结构问题都不该让主流程崩 ✗ ⇒ 退回旧查询 + 一律「未知」✓
                #   （未知 ⇒ 不判自我 ⇒ 宁可不挡，也不错挡 ✓；列补上后自动恢复正常 ✓）
                logger.info(
                    "记录表暂缺 speaker_id 列（老库未迁移）⇒ 本轮按「未知发言人」处理 ✓ "
                    "（不影响功能 ✓ 下次启动会自动补列 ✓）"
                )
                rows = [
                    (r["id"], r["start"], r["users"], "",
                     "", "", r["role"], r["content"])
                    for r in db.execute(
                        "SELECT id,start,users,role,content FROM records WHERE id IN"
                        " (SELECT value FROM json_each(?))",
                        (dump(sorted(sources)),),
                    )
                ]
        def _kind(role, content, source_kind="", tool_kind=""):
            if source_kind:
                return str(source_kind), str(tool_kind or "")
            if str(role or "") == "user":
                return "user", ""
            if str(content or "").lstrip().startswith("工具感知结果："):
                return "tool", str(tool_kind or "")
            if str(role or "") == "assistant":
                return "assistant", ""
            return "", ""

        meta = {}
        for r in rows:
            kind, tool_kind = _kind(
                r[6] if len(r) > 6 else "",
                r[7] if len(r) > 7 else "",
                r[4] if len(r) > 4 else "",
                r[5] if len(r) > 5 else "",
            )
            meta[r[0]] = (
                r[1] or 0, r[2] or "", r[3] or "", kind, tool_kind,
            )
        for fact in facts:
            best = None
            for source in fact.get("sources", []):
                start, _users, speaker_id, kind, tool_kind = meta.get(
                    source, (0, "", "", "", "")
                )
                if best is None or start >= best[0]:
                    best = (start, source, speaker_id, kind, tool_kind)
            if best:
                fact["src"] = best[1]
                fact["src_user"] = best[2] or ""      # ★ 真正的发言人 id ✓（未知 ⇒ 空 ✓）
                fact["src_kind"] = best[3] or ""
                fact["src_tool_kind"] = best[4] or ""
        return facts

    def observe_name(
        self,
        entity_id,
        name,
        kind="user",
        source="adapter",
        context="",
        observed=None,
        revision=None,
        reason="",
    ):
        name = str(name or "").strip()
        if not name or len(name) > 500 or any(ord(c) < 32 for c in name):
            return False
        observed = time.time() if observed is None else observed
        entity_id = self.resolve_alias(entity_id)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT * FROM entities WHERE id=?", (entity_id,)
            ).fetchone()
            if revision is not None and (not old or old["revision"] != revision):
                raise Conflict("name changed")
            if old and old["name"] == name and revision is None:
                if observed > old["updated"]:
                    db.execute(
                        "UPDATE entities SET updated=? WHERE id=?",
                        (observed, entity_id),
                    )
                return False
            if old and observed < old["updated"]:
                return False
            db.execute(
                """INSERT INTO entities(id,kind,name,updated) VALUES (?,?,?,?)
              ON CONFLICT(id) DO UPDATE SET name=excluded.name,revision=entities.revision+1,updated=excluded.updated""",
                (entity_id, kind, name, observed),
            )
            db.execute(
                "INSERT INTO entity_names(entity_id,name,source,context,observed,reason) VALUES (?,?,?,?,?,?)",
                (entity_id, name, source, context, observed, reason),
            )
            self.bump(db)
            return True

    def entity_name_exists(self, name):
        """Exact entity name/history/id existence (no alias semantics)."""
        text = str(name or "").strip()
        if not text:
            return False
        with self.connect() as db:
            row = db.execute(
                "SELECT 1 FROM entities WHERE (id=? OR name=?) "
                "AND id NOT IN ('self','legacy:self') LIMIT 1",
                (text, text),
            ).fetchone()
            if row:
                return True
            row = db.execute(
                "SELECT 1 FROM entity_names WHERE name=? "
                "AND entity_id NOT IN ('self','legacy:self') LIMIT 1",
                (text,),
            ).fetchone()
        return row is not None

    # ── 机器人自己的平台账号（v2.26.0）──────────────────────────
    def self_account_ids(self):
        """所有已知的机器人平台账号（含已停用/历史账号）。"""
        cached = self._group_cache.get(("self_accounts",))
        if cached is not None:
            return list(cached)
        with self.connect() as db:
            ids = tuple(
                r[0] for r in db.execute(
                    "SELECT account_id FROM self_accounts ORDER BY created,account_id"
                )
            )
        self._group_cache[("self_accounts",)] = ids
        return list(ids)

    def self_accounts_list(self):
        with self.connect() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT account_id,label,status,source,created,updated"
                    " FROM self_accounts ORDER BY created,account_id"
                )
            ]
        return rows

    def register_self_account(self, account_id, label="", source="event"):
        account_id = str(account_id or "").strip()
        if not account_id or account_id in ("self", "global", "unscoped"):
            return False
        now = time.time()
        with self.connect() as db:
            row = db.execute(
                "SELECT label FROM self_accounts WHERE account_id=?", (account_id,)
            ).fetchone()
            if row:
                if str(label or "").strip() and str(row["label"] or "") != str(label).strip():
                    db.execute(
                        "UPDATE self_accounts SET label=?,updated=? WHERE account_id=?",
                        (str(label).strip(), now, account_id),
                    )
                    self.bump(db)
                return False
            db.execute(
                "INSERT INTO self_accounts(account_id,label,status,source,created,updated)"
                " VALUES (?,?, 'active', ?,?,?)",
                (account_id, str(label or ""), str(source or "event"), now, now),
            )
            self.bump(db)
        return True

    def set_self_account_status(self, account_id, status):
        account_id = str(account_id or "").strip()
        status = str(status or "").strip()
        if status not in ("active", "inactive"):
            raise ValueError("invalid self account status")
        with self.connect() as db:
            cur = db.execute(
                "UPDATE self_accounts SET status=?,updated=? WHERE account_id=? AND status<>?",
                (status, time.time(), account_id, status),
            )
            if cur.rowcount:
                self.bump(db)
            return bool(cur.rowcount)

    def backfill_self_accounts(self, current=""):
        """登记当前 self_id + 历史 assistant 记录的 speaker_id（幂等）。"""
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            ids = set()
            if str(current or "").strip():
                ids.add(str(current).strip())
            for r in db.execute(
                "SELECT value FROM state WHERE key='self_id' AND value<>''"
            ):
                ids.add(str(r[0]).strip())
            for r in db.execute(
                "SELECT DISTINCT speaker_id FROM records WHERE role='assistant'"
                " AND speaker_id IS NOT NULL AND speaker_id<>''"
            ):
                ids.add(str(r[0]).strip())
            for account_id in sorted(x for x in ids if x):
                db.execute(
                    "INSERT OR IGNORE INTO self_accounts"
                    "(account_id,label,status,source,created,updated)"
                    " VALUES (?,?, 'active', 'startup', ?,?)",
                    (account_id, "", now, now),
                )
            self.bump(db)
            return len(ids)

    # ── 身份/会话关联（v2.26.0）──────────────────────────────────
    def _identity_links_exist(self):
        if self._identity_links is None:
            with self.connect() as db:
                hit = db.execute(
                    "SELECT 1 FROM identity_group_members LIMIT 1"
                ).fetchone() or db.execute(
                    "SELECT 1 FROM entity_aliases LIMIT 1"
                ).fetchone()
            self._identity_links = bool(hit)
        return self._identity_links

    def resolve_alias(self, entity_id, db=None):
        """跟随迁移别名把旧 ID 解析到 canonical；无别名/环返回原值。"""
        value = str(entity_id or "").strip()
        if not value:
            return value
        if db is None and not self._identity_links_exist():
            return value
        if db is None:
            cached = self._group_cache.get(("alias", value))
            if cached is not None:
                return cached
        seen = set()
        while value and value not in seen:
            seen.add(value)
            if db is not None:
                row = db.execute(
                    "SELECT canonical_id FROM entity_aliases WHERE alias_id=?",
                    (value,),
                ).fetchone()
            else:
                with self.connect() as conn:
                    row = conn.execute(
                        "SELECT canonical_id FROM entity_aliases WHERE alias_id=?",
                        (value,),
                    ).fetchone()
            if not row:
                break
            nxt = str(row[0] or "").strip()
            if not nxt or nxt in seen:
                break
            value = nxt
        if db is None:
            self._group_cache[("alias", str(entity_id or "").strip())] = value
        return value

    def identity_group_ids(self, entity_id):
        """同一个人/同一个关联会话组的全部成员（含自身）。"""
        entity_id = str(entity_id or "").strip()
        if not entity_id:
            return []
        if not self._identity_links_exist():
            return [entity_id]
        entity_id = self.resolve_alias(entity_id)
        cached = self._group_cache.get(("entity", entity_id))
        if cached is not None:
            return list(cached)
        with self.connect() as db:
            row = db.execute(
                "SELECT group_id FROM identity_group_members WHERE entity_id=?",
                (entity_id,),
            ).fetchone()
            ids = [entity_id]
            if row:
                ids = [
                    r[0]
                    for r in db.execute(
                        "SELECT entity_id FROM identity_group_members WHERE group_id=?"
                        " ORDER BY created,entity_id",
                        (row["group_id"],),
                    )
                ]
                if entity_id not in ids:
                    ids.append(entity_id)
        self._group_cache[("entity", entity_id)] = tuple(ids)
        return list(ids)

    def identity_group_key(self, entity_id):
        """用于合并聚类的身份键：组内成员共享 group_id，未归组就是自身。"""
        entity_id = str(entity_id or "").strip()
        if not entity_id:
            return ""
        if not self._identity_links_exist():
            return entity_id
        entity_id = self.resolve_alias(entity_id)
        cached = self._group_cache.get(("groupkey", entity_id))
        if cached is not None:
            return cached
        with self.connect() as db:
            row = db.execute(
                "SELECT group_id FROM identity_group_members WHERE entity_id=?",
                (entity_id,),
            ).fetchone()
        key = row["group_id"] if row else entity_id
        self._group_cache[("groupkey", entity_id)] = key
        return key

    @staticmethod
    def _dm_user_id(sid):
        sid = str(sid or "")
        marker = ":dm:"
        idx = sid.find(marker)
        if idx <= 0:
            return ""
        return sid[:idx] + ":" + sid[idx + len(marker):]

    @staticmethod
    def _dm_sid_for_user(user_id):
        adapter, sep, uid = str(user_id or "").partition(":")
        return (adapter + ":dm:" + uid) if sep and uid else ""

    def session_group_ids(self, sid):
        """群会话关联组的全部 sid；DM 会话按同人组自动推导。"""
        sid = str(sid or "").strip()
        if not sid:
            return []
        if not self._identity_links_exist():
            return [sid]
        sid = self.resolve_alias(sid)
        cached = self._group_cache.get(("session", sid))
        if cached is not None:
            return list(cached)
        ids = {sid}
        # 1) 显式群聊会话组
        with self.connect() as db:
            row = db.execute(
                "SELECT group_id FROM identity_group_members WHERE entity_id=?",
                (sid,),
            ).fetchone()
            if row:
                for item in db.execute(
                    "SELECT entity_id FROM identity_group_members WHERE group_id=?",
                    (row["group_id"],),
                ):
                    ids.add(item[0])
        # 2) 私聊会话按同人组自动推导
        user_id = self._dm_user_id(sid)
        if user_id:
            for member in self.identity_group_ids(user_id):
                dm = self._dm_sid_for_user(member)
                if dm:
                    ids.add(dm)
        out = tuple(sorted(ids))
        self._group_cache[("session", sid)] = out
        return list(out)

    def identity_groups_for(self, entity_ids):
        """批量版 identity_group_ids（主 LLM 注入的组说明用，避免 N 次查询）。"""
        ids = [str(x).strip() for x in (entity_ids or []) if str(x or "").strip()]
        ids = [self.resolve_alias(x) for x in ids]
        ids = list(dict.fromkeys(ids))
        if not ids:
            return {}
        with self.connect() as db:
            gids = {}
            for r in db.execute(
                "SELECT entity_id, group_id FROM identity_group_members"
                " WHERE entity_id IN (SELECT value FROM json_each(?))",
                (dump(ids),),
            ):
                gids[r["entity_id"]] = r["group_id"]
            result = {x: [x] for x in ids}
            for gid in set(gids.values()):
                members = [
                    r[0]
                    for r in db.execute(
                        "SELECT entity_id FROM identity_group_members WHERE group_id=?"
                        " ORDER BY created,entity_id",
                        (gid,),
                    )
                ]
                for x in ids:
                    if gids.get(x) == gid:
                        result[x] = members
            return result

    def expand_users(self, users):
        out = []
        for uid in users or ():
            out.extend(self.identity_group_ids(uid))
        return sorted(dict.fromkeys(x for x in out if x))

    def identity_group_create(self, kind, entity_ids, reason=""):
        """把若干实体放进同一组（已有组则合并组）。"""
        kind = str(kind or "")
        if kind not in ("user", "session"):
            raise ValueError("invalid identity group kind")
        ids = [
            self.resolve_alias(str(x).strip())
            for x in entity_ids
            if str(x or "").strip()
        ]
        ids = list(dict.fromkeys(ids))
        if len(ids) < 2:
            raise ValueError("need at least two entities")
        if kind == "user":
            for x in ids:
                if x in ("self", "global", "unscoped") or x.startswith("legacy:self"):
                    raise ValueError("protected entity")
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            erows = {
                r["id"]: r["kind"]
                for r in db.execute(
                    "SELECT id,kind FROM entities WHERE id IN (SELECT value FROM json_each(?))",
                    (dump(ids),),
                )
            }
            missing = [x for x in ids if x not in erows]
            for x in missing:
                adapter, number, session = identity.split_adapter(x)
                if not adapter or not number:
                    raise ValueError("目标账号格式不正确")
                if kind == "user" and session:
                    raise ValueError("只能关联人物账号")
                if kind == "session" and session != "gm":
                    raise ValueError("只能关联群聊会话")
                db.execute(
                    "INSERT OR IGNORE INTO entities(id,kind,name,updated) VALUES (?,?,?,?)",
                    (x, kind, "", now),
                )
            for x in ids:
                if x in erows and erows[x] != kind:
                    raise ValueError("entity kind mismatch")
            # 校验现有组的类型兼容：不能把人物和群会话混在一个组
            existing = []
            for x in ids:
                r = db.execute(
                    "SELECT m.group_id, g.kind FROM identity_group_members m"
                    " JOIN identity_groups g ON g.id=m.group_id WHERE m.entity_id=?",
                    (x,),
                ).fetchone()
                if r:
                    if r["kind"] != kind:
                        raise ValueError("mixed group kinds")
                    existing.append(r["group_id"])
            existing = sorted(set(existing))
            if existing:
                gid = existing[0]
                for other in existing[1:]:
                    db.execute(
                        "UPDATE identity_group_members SET group_id=? WHERE group_id=?",
                        (gid, other),
                    )
                    db.execute("DELETE FROM identity_groups WHERE id=?", (other,))
                for x in ids:
                    db.execute(
                        "INSERT OR IGNORE INTO identity_group_members(group_id,entity_id,created)"
                        " VALUES (?,?,?)",
                        (gid, x, now),
                    )
            else:
                gid = "g:" + uid()
                db.execute(
                    "INSERT INTO identity_groups(id,kind,created) VALUES (?,?,?)",
                    (gid, kind, now),
                )
                for x in ids:
                    db.execute(
                        "INSERT INTO identity_group_members(group_id,entity_id,created)"
                        " VALUES (?,?,?)",
                        (gid, x, now),
                    )
            self.bump(db)
            return gid

    def identity_group_remove(self, entity_id):
        """解除关联：只删组成员关系，不动任何记忆数据。"""
        entity_id = str(entity_id or "").strip()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT group_id FROM identity_group_members WHERE entity_id=?",
                (entity_id,),
            ).fetchone()
            if not row:
                return False
            gid = row["group_id"]
            db.execute(
                "DELETE FROM identity_group_members WHERE entity_id=?", (entity_id,)
            )
            left = db.execute(
                "SELECT count(*) FROM identity_group_members WHERE group_id=?", (gid,)
            ).fetchone()[0]
            if left <= 1:
                # 剩一个人不再算组：清理组与最后一个成员关系
                db.execute("DELETE FROM identity_group_members WHERE group_id=?", (gid,))
                db.execute("DELETE FROM identity_groups WHERE id=?", (gid,))
            self.bump(db)
            return True

    def entities(self, query="", ids=None, limit=100, offset=0, summaries=0):
        clauses, args = [], []
        if ids is not None:
            clauses.append("e.id IN (SELECT value FROM json_each(?))")
            args.append(dump(list(ids)))
        if query:
            clauses.append(
                "(instr(lower(e.id),lower(?))>0 OR EXISTS (SELECT 1 FROM entity_names n WHERE n.entity_id=e.id AND instr(lower(n.name),lower(?))>0))"
            )
            args.extend([query, query])
        with self.connect() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    "SELECT e.* FROM entities e"
                    + (" WHERE " + " AND ".join(clauses) if clauses else "")
                    + " ORDER BY e.updated DESC,e.id LIMIT ? OFFSET ?",
                    [*args, limit, offset],
                )
            ]
            stats = {}
            if summaries and rows:
                ids_ = [r["id"] for r in rows]
                for row in db.execute(
                    "SELECT subject, count(*) AS facts, max(audited) AS seen,"
                    " coalesce((SELECT group_concat(content, char(1)) FROM"
                    " (SELECT content FROM facts x WHERE x.subject=facts.subject"
                    " AND x.deleted=0 ORDER BY x.importance DESC,x.audited DESC"
                    " LIMIT ?)),'') AS top"
                    " FROM facts WHERE deleted=0 AND subject IN"
                    " (SELECT value FROM json_each(?)) GROUP BY subject",
                    (max(1, int(summaries)), dump(ids_)),
                ):
                    stats[row["subject"]] = {
                        "facts": row["facts"],
                        "seen": row["seen"] or 0,
                        "summary": [
                            item[:24] for item in row["top"].split(chr(1)) if item
                        ],
                        "relations": 0,
                    }
                for row in db.execute(
                    "SELECT f.subject, count(*) AS n FROM facts f,"
                    " json_each(f.relations) rel WHERE f.deleted=0 AND"
                    " json_extract(rel.value,'$.subject')=f.subject AND f.subject IN"
                    " (SELECT value FROM json_each(?)) GROUP BY f.subject",
                    (dump(ids_),),
                ):
                    if row["subject"] in stats:
                        stats[row["subject"]]["relations"] = row["n"]
            for r in rows:
                r.update(identity_info(r["id"]))
                if summaries:
                    r["stats"] = stats.get(
                        r["id"], {"facts": 0, "seen": 0, "summary": [], "relations": 0}
                    )
                r["history"] = [
                    dict(n)
                    for n in db.execute(
                        "SELECT name,source,context,observed,reason FROM entity_names WHERE entity_id=? ORDER BY observed DESC,id DESC LIMIT 50",
                        (r["id"],),
                    )
                ]
                if not r["name"] and r["lookup_id"] and r["lookup_id"] != r["id"]:
                    linked = db.execute(
                        "SELECT name FROM entities WHERE id=?", (r["lookup_id"],)
                    ).fetchone()
                    if linked and linked[0]:
                        r["label"] = linked[0] + " · 同号码档案"
                        r["name_source_id"] = r["lookup_id"]
            return rows

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：新建实体行 ⇒ context 里的人物/主题会变
        with self.connect() as db:
            self.bump(db)

    def entity_ids(self, sid, users=(), scope="session"):
        # Resolve identities from the same scope predicate, independently of pagination.
        with self.connect() as db:
            if scope == "global":
                return [r[0] for r in db.execute("SELECT id FROM entities")]
            sids = self.session_group_ids(sid) or [sid]
            expanded_users = self.expand_users(users)
            rows = [
                self.row(r)
                for r in db.execute(
                    """SELECT sid,users FROM records WHERE deleted=0
              AND (sid IN (SELECT value FROM json_each(?)) OR visibility='global' OR ((visibility='user' OR ?='linked') AND EXISTS
                (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?)))))""",
                    (dump(sids), scope, dump(expanded_users)),
                )
            ]
            ids = {*sids, *expanded_users}
            for row in rows:
                ids.update(row["users"])
                ids.add(row["sid"])
            for value in list(ids):
                ids.update(self.identity_group_ids(value))
            return sorted(ids)

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：同上：实体补建
        with self.connect() as db:
            self.bump(db)

    def entity_ids_for_query(self, query, sid="", users=(), scope="session"):
        """Entities whose current or former name (or id) appears in the query text.

        Used to give facts about the people being talked about a ranking boost,
        instead of hoping their names appear in the matched text.
        """
        from .retrieval import squeeze

        query = squeeze((query or "").strip())  # 名字带空格（「星 月」）也能在没空格的句子里认出
        if len(query) < 2 or len(query) > 500:
            return []
        visible = None
        if scope != "global":
            visible = set(self.entity_ids(sid, users, scope))
        with self.connect() as db:
            db.create_function("squeeze", 1, squeeze)
            rows = db.execute(
                "SELECT DISTINCT e.id, e.name FROM entities e "
                "LEFT JOIN entity_names n ON n.entity_id=e.id WHERE "
                "(length(n.name)>=2 AND instr(?,squeeze(n.name))>0) OR "
                "(length(e.name)>=2 AND instr(?,squeeze(e.name))>0) OR "
                "(length(e.id)>=4 AND instr(?,e.id)>0) LIMIT 100",
                (query, query, query),
            ).fetchall()
        ids = []
        for row in rows:
            if visible is not None and row[0] not in visible:
                continue
            ids.extend(self.identity_group_ids(row[0]))
        return list(dict.fromkeys(ids))[:20]

    # ── 身份绑定（2026-09-18 批次 3）────────────────────────────────
    def fact_health(self, threshold=15, now=None, limit=50, offset=0):
        from . import retrieval

        now = float(now or time.time())
        base_cols = [
            "id", "sid", "subject", "content", "category", "importance",
            "rotate_shown", "rotate_used", "rotate_used_at", "created", "event_at",
        ]
        with self.connect() as db:
            cols = {r[1] for r in db.execute("PRAGMA table_info(facts)").fetchall()}
            # ★ 2026-09-18（用户）：体检卡片要和「事实卡片」显示**一样的东西** ✓
            #   只多出本页特有的（分数/被用/年龄/下沉标签）✓
            #   ⇒ 这些列**存在才取** ✓ 免得列名猜错炸整个接口 ✗
            #   ⚠️ 列名表必须**与 SELECT 同序**（用全表顺序会错位取数 ✗ 实测踩到）
            sel_cols = base_cols + [
                c for c in ("tags", "reason", "scenario", "sources", "rewrite_pending")
                if c in cols
            ]
            # ★ 2026-09-18（用户实测"加载太久"）：
            #   原来一次回 **300 行 = 189.5 KB** ✗ 而页面一次只显示 50 条
            #   ⇒ **84% 的流量白传白解析**（手机端传输 + JSON.parse + 内存 ✓）
            #   ⇒ 改成**服务端分页**：每页只回 50 行（≈32 KB ✓ 6 倍小 ✓）
            #   总条数用 `count` 单独回 ✓ 前端翻页器照常工作 ✓
            total = db.execute(
                "SELECT COUNT(*) FROM facts WHERE deleted=0"
            ).fetchone()[0]
            rows = db.execute(
                "SELECT " + ", ".join(sel_cols) + " FROM facts"
                " WHERE deleted=0 ORDER BY importance ASC, created ASC LIMIT ? OFFSET ?",
                (max(1, int(limit or 50)), max(0, int(offset or 0))),
            ).fetchall()
        out = []
        for row in rows:
            fact = dict(zip(sel_cols, row))
            for key in ("tags", "sources"):
                val = fact.get(key)
                if isinstance(val, str):
                    try:
                        fact[key] = json.loads(val)
                    except Exception:
                        fact[key] = []
            fact["rewrite_pending"] = int(fact.get("rewrite_pending") or 0)
            created = float(fact.get("created") or 0)
            fact["age_days"] = max(0, int((now - created) / 86400)) if created else None
            fact["score"] = retrieval.fact_sink_score(fact, now=now)
            fact["sunk"] = retrieval.should_sink(fact, threshold, now=now)
            fact["never_sink"] = int(fact.get("importance") or 5) >= retrieval.NEVER_SINK_IMPORTANCE
            fact["edit_history"] = []  # 体检页读的是"下沉体检"，审校历史沿用事实页 ✓
            fact["relation_warnings"] = []
            out.append(fact)
        out.sort(key=lambda f: (f["score"], f["importance"], f["created"] or 0))
        # `count` = **总数** ✓（前端翻页器要用它）；`rows` = 本页 ✓
        return {"threshold": int(threshold), "count": int(total), "offset": int(offset),
                "now": now, "rows": out}

    def has_active_job(self, kind, sid):
        """该会话是否已有**排队中/在跑**的同类任务 ✓（2026-09-18）

        为什么需要：扫描每轮都会重新判一遍所有会话 ✓ ——
        若某会话已经有任务在排队 ✓ 它仍会被算进"有内容可压"的数量里 ✓
        并被**再入队一次**（`INSERT OR IGNORE` 不报错 ✓ 但计数是假的 ✓）
        实测现象：启动扫描与迁移后扫描相隔 2 秒 ✓ 日志里同两行被数了两次 ✗
        （用户 2026-09-18 的日志就是这个 ✓）
        """
        with self.connect() as db:
            row = db.execute(
                "SELECT 1 FROM jobs WHERE kind=? AND sid=? AND state IN ('queued','running')"
                " LIMIT 1",
                (kind, sid),
            ).fetchone()
        return row is not None

    def can_schedule(self, kind, sid):
        with self.connect() as db:
            row = db.execute(
                "SELECT state,updated FROM jobs WHERE kind=? AND sid=? ORDER BY created DESC LIMIT 1",
                (kind, sid),
            ).fetchone()
            return (
                not row
                or row["state"] != "failed"
                or time.time() - row["updated"] >= 300
            )

    def capture(self, sid, event_key, messages):
        sid = self.resolve_alias(sid)
        messages = [
            {
                **m,
                "users": list(dict.fromkeys(
                    self.resolve_alias(u) for u in (m.get("users") or [])
                )),
                "speaker_id": self.resolve_alias(m.get("speaker_id") or ""),
            }
            for m in messages
        ]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._ensure_entities(db, sid, {u for m in messages for u in m["users"]})
            pos = db.execute(
                "SELECT coalesce(max(position),0) FROM records WHERE sid=?", (sid,)
            ).fetchone()[0]
            for index, msg in enumerate(messages):
                pos += 1
                # The summary is what reaches the model; content keeps the full text.
                summary = msg.get("summary") or msg["content"]
                _source_kind = str(
                    msg.get("source_kind")
                    or ("user" if msg["role"] == "user" else "assistant")
                )
                db.execute(
                    """INSERT OR IGNORE INTO records
                  (id,sid,role,level,start,end,summary,content,users,speaker,speaker_id,
                   position,event_key,created,search_body,category,source_kind,tool_kind)
                  VALUES (?,?,?,0,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        uid(),
                        sid,
                        msg["role"],
                        msg["time"],
                        msg["time"],
                        summary,
                        msg["content"],
                        dump(msg["users"]),
                        # 这条是谁说的（显示名）：读原文时模型必须能分清谁说了哪句
                        str(msg.get("speaker") or ""),
                        # ★ 2026-10-11：同一句话的**发言人 id** ✓
                        #   （判断"是不是机器人自己说的"只能靠 id 比对 ✓ 显示名会被重名/改名搞错 ✗）
                        str(msg.get("speaker_id") or ""),
                        pos,
                        f"{sid}:{event_key}:{index}",
                        time.time(),
                        # 建索引体：否则新记录要等到下次启动回填才进索引，
                        # 加速会随会话进行而失效（且编辑后可能静默漏召回）。
                        search_body_of(summary),
                        # v2.18.9：category="media" = 只有表情/图片的消息 ✓
                        # 数据照留（不丢 ✓）但默认不进召回 ✗（描述平均 276 字符，纯噪音）
                        str(msg.get("category") or ""),
                        _source_kind,
                        str(msg.get("tool_kind") or ""),
                    ),
                )
            self.bump(db)

    @staticmethod
    def _ensure_entities(db, sid, users):
        db.execute(
            "INSERT OR IGNORE INTO entities(id,kind,name,updated) VALUES (?,'session','',0)",
            (sid,),
        )
        db.executemany(
            "INSERT OR IGNORE INTO entities(id,kind,name,updated) VALUES (?,'user','',0)",
            [(u,) for u in users],
        )

    def active_by_session(self):
        """一次取回**所有**会话的活跃记录 ✓（按 sid 分组 ✓）

        原来调度器是 `for sid in sessions: active(sid)` ✗ = **N+1 次查询** ✓
        （100 个会话 ⇒ 每 30 秒 100 次查询 ✓ 纯 DB 开销 ✓ 不花钱 ✓ 但没必要 ✓）
        用户 2026-09-17 同意优化 ✓
        ⚠️ 行的形状与 `active(sid)` **完全一致** ✓（同一套 SELECT ✓ 只是去掉 sid 过滤 ✓）
        """
        out = {}
        with self.connect() as db:
            for r in db.execute(
                """SELECT * FROM records WHERE active=1 AND deleted=0
              ORDER BY sid, permanent DESC, level DESC, position, id"""
            ):
                row = self.row(r)
                out.setdefault(row["sid"], []).append(row)
        return out

    def compress_probe(self, sid):
        """压缩闸门的**便宜预检** ✓（2026-09-18 性能审计 ✓）

        为什么需要它：`active(sid)` 要把**整表可用行**搬进 Python 并转成 dict ✓
        实测 3000 条记录的群 ≈ **65 ms** ✓（SQL 32 + 转 dict 32 ✓）；
        而"这条消息到底要不要排压缩任务"只需要**三个数** ✓
        ⇒ 这条查询只回 (非永久行数, 上层摘要行数, 最早 end, 最新 end) ✓ 走覆盖索引 ✓
          ⇒ 毫秒级 ✓（它只**放行**、不否决 ✓：宁可多放行让真判定去否 ✓ 绝不误杀 ✓）

        ⚠️ 口径必须与 `compression_plan` **完全一致** ✗✓：
        · 行数只数**非永久**（计划的候选集 ✓）
        · 时间用**全部可用行**（计划算"陈旧/闲置"用的是 `rows` ✓ **不是**候选集 ✓）
          差这一处就会把"只有永久记忆 + 一条旧记录"的会话误杀 ✓
        """
        with self.connect() as db:
            row = db.execute(
                "SELECT SUM(CASE WHEN permanent=0 THEN 1 ELSE 0 END),"
                " SUM(CASE WHEN permanent=0 AND level>0 THEN 1 ELSE 0 END),"
                " MIN(end), MAX(end) FROM records"
                " WHERE sid=? AND active=1 AND deleted=0",
                (sid,),
            ).fetchone()
        #   返回 (非永久行数, 其中上层摘要行数, 最早 end, 最新 end) ✓
        return (int(row[0] or 0), int(row[1] or 0), row[2], row[3])

    def active(self, sid):
        """该会话全部可用（未删 / 未归档）记录 ✓

        ⚠️ 2026-09-18 性能审计：这是**最热**的查询 ✓
        · 3000 条记录的群实测 **~65 ms**（SQL 物化 32 ms + 转 dict 32 ms）✓
        · 而**同一条消息**里它会被调 2~3 次（`on_request` 开头一次 + 回复后的压缩闸一次）✓
          ⇒ **每轮白付 130 ms** ✗，全在用户等回复的关键路径上 ✓
        ⇒ 加 1.5 秒 TTL 缓存 ✓；**任何写入**（由 `connect()` 用 `total_changes` 判定 ✓
          不需要逐个写方法去失效 ⇒ 以后新增写路径也不会漏 ✓）会让它立刻失效 ✓
        ⇒ 返回**列表副本** ✓（调用方改列表不会污染缓存 ✓；要改里面的 dict 请自己 copy ✓）
        """
        hit = self._active_cache.get(sid)
        if hit is not None and time.time() - hit[0] <= self._ACTIVE_TTL:
            return list(hit[1])
        with self.connect() as db:
            rows = [
                self.row(r)
                for r in db.execute(
                    """SELECT * FROM records WHERE sid=? AND active=1 AND deleted=0
              ORDER BY permanent DESC,level DESC,position,id""",
                    (sid,),
                )
            ]
        self._active_cache[sid] = (time.time(), rows)
        return list(rows)

    def context(self, sid, users=(), scope="session"):
        sids = self.session_group_ids(sid) or [sid]
        expanded_users = self.expand_users(users)
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    """SELECT * FROM records WHERE active=1 AND deleted=0 AND
                (sid IN (SELECT value FROM json_each(?)) OR visibility='global' OR (?='global' AND permanent=1) OR ((visibility='user' OR ?='linked') AND EXISTS
                  (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?)))))
                ORDER BY permanent DESC,level DESC,position,id""",
                    (dump(sids), scope, scope, dump(expanded_users)),
                )
            ]

    def import_legacy(self, snapshot):
        from .migration import import_snapshot

        return import_snapshot(self, snapshot)

    def scan_legacy(self, root, plugin_id, limit, adapters=(), decay_days=365):
        from .migration import snapshot
        from .identity import Resolver

        with self.connect() as db:
            entities = [
                (r["id"], r["kind"]) for r in db.execute("SELECT id,kind FROM entities")
            ]
        return snapshot(root, plugin_id, limit, Resolver(entities, adapters), decay_days=decay_days)

    def backfill_tool_steps(self):
        """把**存量**的工具步记录补上 `category='tool'` ✓（v2.18.19 ✓ 幂等 ✓）

        背景：工具步的标记是 v2.18.19 才加的 ✗ ⇒ 升级前入库的工具步没标记 ✓
        ⇒ 那些记录**过滤不到** ✗ 存量用户享受不到"bot 看不到工具步"的收益 ✓
        识别方式：工具步的 content 里必定带 `{"tool_calls": …}`（capture 时写入 ✓）
        返回补标的条数 ✓（0 = 无需回填 ✓）
        """
        with self.connect() as db:
            cur = db.execute(
                "UPDATE records SET category='tool'"
                " WHERE category='' AND deleted=0"
                " AND content LIKE '%\"tool_calls\"%'"
            )
            return cur.rowcount or 0

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：回填工具步骤记录 ⇒ context 会变
        with self.connect() as db:
            self.bump(db)

    def legacy_migrated_at(self):
        """上次成功迁移旧记忆的时间戳（0 表示还没成功过）。"""
        with self.connect() as db:
            row = db.execute(
                "SELECT value FROM meta WHERE key='legacy_migrated_at'"
            ).fetchone()
        return float(row["value"]) if row else 0.0

    def set_legacy_migrated_at(self, value):
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO meta VALUES ('legacy_migrated_at',?)",
                (float(value),),
            )
            self.bump(db)

    def synthetic_identity(self):
        """True while any row still carries a synthetic migration identifier."""
        with self.connect() as db:
            for table, column in (
                ("entities", "id"),
                ("records", "sid"),
                ("facts", "sid"),
                ("facts", "subject"),
            ):
                if db.execute(
                    f"SELECT 1 FROM {table} WHERE {column} LIKE 'legacy:%' "
                    f"OR {column} LIKE 'unresolved:%' LIMIT 1"
                ).fetchone():
                    return True
            return False

    def canonicalize_identity(self, adapters=(), bindings=None):
        """Merge synthetic migration identifiers onto the live same-number entity.

        Idempotent: rows that already carry a live identifier are untouched.
        ``bindings`` forces a mapping, e.g. after an adapter lookup proved which
        platform an ``unresolved:user:123`` placeholder belongs to.
        """
        from . import identity

        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            entities = [
                (r["id"], r["kind"])
                for r in db.execute("SELECT id,kind FROM entities")
            ]
            resolver = identity.Resolver(entities, adapters)
            mapping = {}

            def note(value):
                if identity.synthetic(value):
                    mapping[value] = resolver.resolve(value)

            for entity_id, _ in entities:
                note(entity_id)
            records = [dict(r) for r in db.execute("SELECT id,sid,users FROM records")]
            for record in records:
                note(record["sid"])
                for user in json.loads(record["users"]):
                    note(user)
            facts = [
                dict(r)
                for r in db.execute(
                    "SELECT id,sid,subject,category,content,reason,scenario,"
                    "tags,relations,sources,fingerprint FROM facts WHERE deleted=0"
                )
            ]
            for fact in facts:
                note(fact["sid"])
                note(fact["subject"])
                for relation in json.loads(fact["relations"]):
                    note(relation.get("subject"))
                    note(relation.get("object"))
            if bindings:
                for old, value in bindings.items():
                    mapping[old] = value
            record_sid = {record["id"]: record["sid"] for record in records}
            overrides = {}
            for row in db.execute(
                "SELECT record_id,source_key FROM migration_items "
                "WHERE record_id IS NOT NULL"
            ):
                shape = identity.source_shape(row["source_key"])
                if not shape:
                    continue
                kind, adapter, number = shape
                hint = ""
                sid = record_sid.get(row["record_id"], "")
                if sid and not identity.synthetic(sid) and sid != identity.UNSCOPED:
                    name, _number, session = identity.split_adapter(sid)
                    if name and session:
                        hint = name
                if kind == "global":
                    overrides[row["record_id"]] = (
                        identity.GLOBAL,
                        identity.GLOBAL,
                        "global",
                    )
                elif kind == "self":
                    overrides[row["record_id"]] = (
                        identity.SELF,
                        identity.SELF,
                        "self",
                    )
                elif kind == "user":
                    overrides[row["record_id"]] = resolver.user(
                        adapter or hint, number
                    )
                else:
                    overrides[row["record_id"]] = resolver.group(
                        adapter or hint, number
                    )
            report = {
                "records": 0,
                "facts": 0,
                "entities": 0,
                "merged_facts": 0,
                "pending": [],
                "ambiguous": [],
            }
            record_new_sid = {}
            for record in records:
                sid, users = record["sid"], json.loads(record["users"])
                new_sid = mapping.get(sid, (sid, sid, ""))[1] or sid
                new_users = [mapping.get(u, (u, "", ""))[0] for u in users]
                override = overrides.get(record["id"])
                if override:
                    entity, entity_sid, kind = override
                    if kind == "user":
                        if entity_sid and entity_sid != identity.UNSCOPED:
                            new_sid = entity_sid
                        if entity and entity not in new_users:
                            new_users.append(entity)
                    else:
                        new_sid = entity_sid
                new_users = sorted(
                    {
                        user
                        for user in new_users
                        if user and not user.startswith(identity.PENDING)
                    }
                )
                record_new_sid[record["id"]] = new_sid
                if new_sid != sid or new_users != users:
                    db.execute(
                        "UPDATE records SET sid=?,users=? WHERE id=?",
                        (new_sid, dump(new_users), record["id"]),
                    )
                    report["records"] += 1
            for fact in facts:
                sid, subject = fact["sid"], fact["subject"]
                new_sid = mapping.get(sid, (sid, sid, ""))[1] or sid
                if identity.synthetic(sid) or sid == identity.UNSCOPED:
                    for source in json.loads(fact["sources"]):
                        candidate = record_new_sid.get(source)
                        if candidate and candidate != identity.UNSCOPED:
                            new_sid = candidate
                            break
                new_subject = mapping.get(subject, (subject, "", ""))[0]
                relations = json.loads(fact["relations"])
                new_relations = [
                    {
                        **relation,
                        "subject": mapping.get(
                            relation.get("subject"),
                            (relation.get("subject"), "", ""),
                        )[0],
                        "object": mapping.get(
                            relation.get("object"), (relation.get("object"), "", "")
                        )[0],
                    }
                    for relation in relations
                ]
                fingerprint = hashlib.sha256(
                    dump(
                        [
                            fact["category"],
                            new_subject,
                            fact["content"],
                            fact["reason"],
                            fact["scenario"],
                            new_relations,
                        ]
                    ).encode()
                ).hexdigest()
                if (
                    new_sid != sid
                    or new_subject != subject
                    or new_relations != relations
                    or fingerprint != fact["fingerprint"]
                ):
                    db.execute(
                        "UPDATE facts SET sid=?,subject=?,relations=?,fingerprint=?,"
                        "revision=revision+1 WHERE id=?",
                        (
                            new_sid,
                            new_subject,
                            dump(new_relations),
                            fingerprint,
                            fact["id"],
                        ),
                    )
                    report["facts"] += 1
            for old, (entity, _sid, kind) in mapping.items():
                if old == entity:
                    continue
                db.execute(
                    "INSERT OR IGNORE INTO entities(id,kind,name,updated) "
                    "VALUES (?,?, '',0)",
                    (entity, kind or "user"),
                )
                if kind:
                    db.execute(
                        "UPDATE entities SET kind=? WHERE id=?", (kind, entity)
                    )
                db.execute(
                    "UPDATE entity_names SET entity_id=? WHERE entity_id=?",
                    (entity, old),
                )
                db.execute("DELETE FROM entities WHERE id=?", (old,))
                latest = db.execute(
                    "SELECT name FROM entity_names WHERE entity_id=? "
                    "ORDER BY observed DESC,id DESC LIMIT 1",
                    (entity,),
                ).fetchone()
                if latest and latest[0]:
                    db.execute(
                        "UPDATE entities SET name=? WHERE id=? "
                        "AND (name IS NULL OR name='')",
                        (latest[0], entity),
                    )
                report["entities"] += 1
            seen = {}
            for row in db.execute(
                "SELECT id,sid,subject,fingerprint,sources,tags FROM facts "
                "WHERE deleted=0 ORDER BY rowid"
            ):
                key = (row["sid"], row["subject"], row["fingerprint"])
                kept = seen.get(key)
                if kept is None:
                    seen[key] = {
                        "id": row["id"],
                        "sources": row["sources"],
                        "tags": row["tags"],
                    }
                    continue
                sources = sorted(
                    set(json.loads(kept["sources"]) + json.loads(row["sources"]))
                )
                tags = hygiene.merge_tags(
                    json.loads(kept["tags"]), json.loads(row["tags"])
                )
                db.execute(
                    "UPDATE facts SET sources=?,tags=?,revision=revision+1 WHERE id=?",
                    (dump(sources), dump(tags), kept["id"]),
                )
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('fact',?,?,?,?)",
                    (
                        row["id"],
                        dump(dict(row)),
                        "identity merge: identical fact",
                        time.time(),
                    ),
                )
                db.execute(
                    "UPDATE facts SET deleted=1,revision=revision+1 WHERE id=?",
                    (row["id"],),
                )
                kept["sources"], kept["tags"] = dump(sources), dump(tags)
                report["merged_facts"] += 1
            pending = sorted(
                {
                    entity
                    for _old, (entity, _sid, _kind) in mapping.items()
                    if entity.startswith(identity.PENDING)
                }
            )
            ambiguous = []
            for old, (entity, _sid, _kind) in mapping.items():
                if not entity.startswith(identity.PENDING):
                    continue
                shape = identity.legacy_shape(old) or identity.pending_shape(old)
                if not shape:
                    continue
                pool = resolver.users if shape[0] == "user" else resolver.groups
                if len(pool.get(shape[2], ())) > 1:
                    ambiguous.append(entity)
            report["pending"] = pending
            report["ambiguous"] = sorted(set(ambiguous))
            if any(
                report[key] for key in ("records", "facts", "entities", "merged_facts")
            ):
                self.bump(db)
            return report

    def refreshable_names(self, limit=200, include_named=False):
        """Entities that have a number and can be looked up, newest first.

        ``include_named=False`` keeps the original behaviour (only entities
        without a current name); the admin batch button can ask for all of
        them, but callers must still skip entities that already have a name
        when writing.
        """
        from . import identity

        result = []
        where = "" if include_named else "WHERE (name IS NULL OR name='')"
        with self.connect() as db:
            rows = db.execute(
                "SELECT id FROM entities %s ORDER BY updated DESC,id LIMIT ?" % where,
                (max(limit * 2, 400),),
            )
            for (entity_id,) in rows:
                if entity_id in (identity.GLOBAL, identity.SELF, identity.UNSCOPED):
                    continue
                _adapter, number, _session = identity.split_adapter(entity_id)
                if not number:
                    shape = identity.pending_shape(entity_id) or identity.legacy_shape(
                        entity_id
                    )
                    number = shape[2] if shape else ""
                if number:
                    result.append(entity_id)
                if len(result) >= limit:
                    break
        return result

    def _scope_clause(self, alias, scope, sid, users):
        """Visibility predicate shared by totals and top-user ranking."""
        if scope == "global":
            return "1=1", []
        sids = dump(self.session_group_ids(sid) or [sid])
        expanded = dump(self.expand_users(users))
        if scope == "linked":
            return (
                f"({alias}.sid IN (SELECT value FROM json_each(?)) OR {alias}.visibility='global' OR EXISTS "
                f"(SELECT 1 FROM json_each({alias}.users) WHERE value IN "
                "(SELECT value FROM json_each(?))))",
                [sids, expanded],
            )
        return (
            f"({alias}.sid IN (SELECT value FROM json_each(?)) OR {alias}.visibility='global' OR "
            f"({alias}.visibility='user' AND EXISTS "
            f"(SELECT 1 FROM json_each({alias}.users) WHERE value IN "
            "(SELECT value FROM json_each(?)))))",
            [sids, expanded],
        )

    def totals(self, sid="", users=(), scope="session"):
        clause, args = self._scope_clause("records", scope, sid, users)
        with self.connect() as db:
            row = db.execute(
                "SELECT count(*) AS records, coalesce(sum(permanent),0) AS permanent, "
                f"count(DISTINCT sid) AS sessions FROM records WHERE deleted=0 AND {clause}",
                args,
            ).fetchone()
            people = db.execute(
                "SELECT count(DISTINCT value) FROM records, json_each(records.users) "
                f"WHERE records.deleted=0 AND {clause}",
                args,
            ).fetchone()[0]
            groups = db.execute(
                f"SELECT count(DISTINCT sid) FROM records WHERE deleted=0 AND {clause} "
                "AND instr(sid,':gm:')>0",
                args,
            ).fetchone()[0]
            source_clause, source_args = self._scope_clause("r", scope, sid, users)
            facts = db.execute(
                f"""SELECT count(*) FROM facts WHERE deleted=0 AND (
                  sid IN (SELECT sid FROM records WHERE deleted=0 AND {clause})
                  OR EXISTS(SELECT 1 FROM json_each(facts.sources) v JOIN records r
                            ON r.id=v.value WHERE r.deleted=0 AND {source_clause}))""",
                [*args, *source_args],
            ).fetchone()[0]
        return {
            "records": row["records"],
            "facts": facts,
            "users": people,
            "sessions": row["sessions"],
            "groups": groups,
            "permanent": row["permanent"],
        }

    def needs_tool_cleanup(self):
        with self.connect() as db:
            return not db.execute(
                "SELECT 1 FROM meta WHERE key='tools_cleanup'"
            ).fetchone()

    def cleanup_tool_records(self):
        """One-time repair for legacy tool payloads that flood the context.

        Self-recall echoes are soft-deleted (raw text stays in the database);
        other tool records keep their content but gain a readable summary.
        Idempotent: after the first pass nothing matches any more.
        """
        from .retrieval import (
            TOOL_RESULT_PREFIX,
            looks_like_memory_payload,
            tool_call_summary,
            tool_preview,
        )

        report = {"scanned": 0, "removed": 0, "rewritten": 0, "freed_chars": 0}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id,sid,role,summary,content FROM records WHERE deleted=0 AND "
                "(summary LIKE ? OR summary LIKE ?)",
                (TOOL_RESULT_PREFIX + "%", '%{"tool_calls"%'),
            ).fetchall()
            for row in rows:
                report["scanned"] += 1
                summary, content = row["summary"], row["content"]
                if looks_like_memory_payload(
                    summary
                ) or looks_like_memory_payload(content):
                    db.execute(
                        "INSERT INTO versions(kind,target,snapshot,reason,created) "
                        "VALUES ('record',?,?,?,?)",
                        (
                            row["id"],
                            dump(dict(row)),
                            "清理自身记忆读取回声",
                            time.time(),
                        ),
                    )
                    db.execute(
                        "UPDATE records SET deleted=1,revision=revision+1 WHERE id=?",
                        (row["id"],),
                    )
                    self._orphan_facts(db, row["id"])
                    report["removed"] += 1
                    report["freed_chars"] += len(summary)
                    continue
                if summary.startswith(TOOL_RESULT_PREFIX):
                    if len(summary) <= 400:
                        continue
                    new_summary = TOOL_RESULT_PREFIX + tool_preview(
                        summary[len(TOOL_RESULT_PREFIX) :]
                    )
                else:
                    text_part, _, blob = summary.partition("\n{")
                    label = ""
                    try:
                        label = tool_call_summary(
                            json.loads("{" + blob).get("tool_calls", [])
                        )
                    except (ValueError, TypeError, AttributeError):
                        label = ""
                    new_summary = (
                        (text_part.strip() + " ") if text_part.strip() else ""
                    ) + (label or "[调用工具]")
                if new_summary == summary:
                    continue
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('record',?,?,?,?)",
                    (row["id"], dump(dict(row)), "工具记录摘要压缩", time.time()),
                )
                db.execute(
                    "UPDATE records SET summary=?,search_body=?,"
                    "revision=revision+1 WHERE id=?",
                    (new_summary, search_body_of(new_summary), row["id"]),
                )
                report["rewritten"] += 1
                report["freed_chars"] += max(0, len(summary) - len(new_summary))
            db.execute("INSERT OR REPLACE INTO meta VALUES ('tools_cleanup',1)")
            self.bump(db)
        return report

    def migration_status(self):
        with self.connect() as db:
            return {
                "reports": [
                    json.loads(r[0])
                    for r in db.execute(
                        "SELECT report FROM migration_reports ORDER BY source"
                    )
                ],
                "skips": [
                    dict(r)
                    for r in db.execute(
                        "SELECT source,reason,count(*) AS count FROM migration_items WHERE reason<>'' GROUP BY source,reason"
                    )
                ],
                "total_imported": db.execute(
                    "SELECT count(DISTINCT record_id) FROM migration_items"
                ).fetchone()[0],
            }

    def sessions(self):
        with self.connect() as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT sid FROM records WHERE active=1 AND deleted=0"
                )
            ]

    def get(self, record_id, include_deleted=False):
        clause = "" if include_deleted else " AND deleted=0"
        with self.connect() as db:
            result = self.row(
                db.execute(
                    "SELECT * FROM records WHERE id=?" + clause, (record_id,)
                ).fetchone()
            )
            if result:
                result["legacy_sources"] = [
                    dict(r)
                    for r in db.execute(
                        "SELECT source,source_key,digest,file_hash,metadata FROM migration_items WHERE record_id=?",
                        (record_id,),
                    )
                ]
                result["children"] = [
                    r[0]
                    for r in db.execute(
                        "SELECT child FROM edges WHERE parent=? ORDER BY ordinal",
                        (record_id,),
                    )
                ]
                result["parents"] = [
                    r[0]
                    for r in db.execute(
                        "SELECT parent FROM edges WHERE child=?", (record_id,)
                    )
                ]
                result["versions"] = [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM versions WHERE kind='record' AND target=? ORDER BY id DESC",
                        (record_id,),
                    )
                ]
            return result

    def sanitize_common_sources(self):
        """One-shot repair: old/legacy common facts without valid sources.

        Existing facts written before source tracking may have assistant-only
        evidence.  They must not keep being injected as common just because
        their category was already ``common``.  Downgrade them to self/fact;
        never delete content or sources.
        """
        changed = 0
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM facts WHERE deleted=0 AND category='common'"
            ).fetchall()
            if not rows:
                return 0
            src_ids = set()
            parsed = {}
            for row in rows:
                try:
                    vals = set(json.loads(row["sources"] or "[]"))
                except Exception:
                    vals = set()
                parsed[row["id"]] = vals
                src_ids.update(vals)
            meta = {}
            ordered = list(src_ids)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start:start + 500]
                for r in db.execute(
                    "SELECT id,role,content,source_kind,tool_kind FROM records "
                    "WHERE id IN (%s)" % ",".join("?" * len(chunk)),
                    tuple(chunk),
                ):
                    meta[r["id"]] = infer_source_kind(
                        r["role"], r["content"], r["source_kind"], r["tool_kind"]
                    )
            for row in rows:
                kinds = [meta.get(x, ("", "")) for x in parsed.get(row["id"], ())]
                if any(source_supports_common(k, t) for k, t in kinds):
                    continue
                new_cat = (
                    "self" if kinds and all(k == "assistant" for k, _t in kinds)
                    else "fact"
                )
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('fact',?,?,?,?)",
                    (row["id"], dump(dict(row)), "common source gate", time.time()),
                )
                db.execute(
                    "UPDATE facts SET category=?,common_scope='',revision=revision+1 "
                    "WHERE id=?",
                    (new_cat, row["id"]),
                )
                changed += 1
            if changed:
                self.bump(db)
        if changed:
            logger.info(
                "[记忆·Z] common 来源门槛：%d 条旧 common 无有效来源，已降级保留",
                changed,
            )
        return changed

    def _add_fact(self, db, sid, fact):
        _cat = str(fact.get("category") or "")
        _source_ids = [str(x) for x in (fact.get("source_ids") or []) if x]
        if _cat == "common":
            source_rows = []
            if _source_ids:
                source_rows = db.execute(
                    "SELECT role,content,source_kind,tool_kind FROM records "
                    "WHERE id IN (SELECT value FROM json_each(?))",
                    (dump(_source_ids),),
                ).fetchall()
            sources = [
                infer_source_kind(
                    r["role"], r["content"], r["source_kind"], r["tool_kind"]
                )
                for r in source_rows
            ]
            if not any(source_supports_common(k, t) for k, t in sources):
                # common 不能靠 bot 自述/工具动作成立；降级为普通事实。
                _all_assistant = bool(sources) and all(
                    k == "assistant" for k, _t in sources
                )
                _cat = "self" if _all_assistant else "fact"
                logger.info(
                    "[记忆·Z] common 来源不足（%s）⇒ 降级 %s",
                    ",".join("%s/%s" % x for x in sources) or "无来源",
                    _cat,
                )
        _scope = str(fact.get("common_scope") or "")
        if _cat == "common":
            _scope = "field" if _scope == "field" else "world"
        else:
            _scope = ""
        _relations = hygiene.normalize_relations(fact.get("relations") or [])
        _tags = hygiene.normalize_tags(fact.get("tags") or [])
        fingerprint = fact_fingerprint({**fact, "category": _cat, "relations": _relations})
        old = db.execute(
            "SELECT * FROM facts WHERE sid=? AND subject=? AND fingerprint=? AND deleted=0",
            (sid, fact["subject"], fingerprint),
        ).fetchone()
        if old:
            sources = sorted(set(json.loads(old["sources"]) + fact["source_ids"]))
            tags = hygiene.merge_tags(json.loads(old["tags"]), _tags)
            db.execute(
                "UPDATE facts SET category=?,sources=?,tags=?,"
                "importance=MAX(importance,?),common_scope=?,"
                "revision=revision+1 WHERE id=?",
                (
                    _cat, dump(sources), dump(tags), int(fact.get("importance", 5)),
                    _scope, old["id"],
                ),
            )
            return old["id"]
        new_id = uid()
        db.execute(
            """INSERT INTO facts(id,sid,category,subject,content,reason,scenario,tags,
           relations,sources,fingerprint,importance,created,common_scope)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                new_id,
                sid,
                _cat,
                fact["subject"],
                fact["content"],
                fact["reason"],
                fact["scenario"],
                dump(_tags),
                dump(_relations),
                dump(fact["source_ids"]),
                fingerprint,
                int(fact.get("importance", 5)),
                time.time(),  # created = 入库时刻（不是事件时间 ✗）
                _scope,
            ),
        )
        # 事件时间区间：取来源记录的时间跨度（没有来源就留 0）
        ids = [str(x) for x in (fact.get("source_ids") or []) if x]
        if ids:
            span = db.execute(
                "SELECT min(start) AS a, max(start) AS b FROM records WHERE id IN (%s)"
                % ",".join("?" * len(ids)),
                ids,
            ).fetchone()
            if span and span["a"]:
                db.execute(
                    "UPDATE facts SET event_at=?, event_end=? WHERE id=?",
                    (float(span["a"]), float(span["b"] or span["a"]), new_id),
                )
        return new_id

    # ---- 短码：给模型看的证据编码 ----------------------------------------
    # 真实 id 形如 legacy-<64位十六进制>（71 字符）或 1-1772...-d8feeb77ac6e。
    # 又长又容易抄错，所以对外只给 6 位 base36 短码，两个方向都能查。
    SHORT_LEN = 6
    _SHORT_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"

    def short_id(self, real):
        """真实 id → 短码（幂等，落库持久化，重启不变）。"""
        real = str(real or "")
        if not real:
            return ""
        with self.connect() as db:
            row = db.execute(
                "SELECT short FROM short_ids WHERE real=?", (real,)
            ).fetchone()
            if row:
                return row["short"]
            for length in range(self.SHORT_LEN, self.SHORT_LEN + 4):
                for _ in range(8):
                    short = "".join(
                        random.choice(self._SHORT_ALPHABET) for _ in range(length)
                    )
                    taken = db.execute(
                        "SELECT 1 FROM short_ids WHERE short=?", (short,)
                    ).fetchone()
                    if taken:
                        continue
                    db.execute(
                        "INSERT INTO short_ids(short,real,created) VALUES (?,?,?)",
                        (short, real, time.time()),
                    )
                    return short
            return real  # 极端情况：回退到真实 id，功能不受影响

    def spaced_names(self, limit=200):
        """已登记、且名字里真的带空白的名（昵称可以是「星 月」）。

        渲染给模型看之前把这类名字保护起来，空白归一就不会误合并它们。
        """
        with self.connect() as db:
            rows = db.execute(
                "SELECT DISTINCT name FROM entity_names "
                "WHERE length(name)>=2 AND instr(name,' ')>0 LIMIT ?",
                (limit,),
            ).fetchall()
            rows += db.execute(
                "SELECT name FROM entities WHERE length(name)>=2 AND instr(name,' ')>0 LIMIT ?",
                (limit,),
            ).fetchall()
        return sorted({r[0] for r in rows if r[0]}, key=len, reverse=True)

    def real_id(self, value):
        """短码或真实 id → 真实 id；两种都认，找不到就原样返回。"""
        value = str(value or "")
        if not value:
            return ""
        with self.connect() as db:
            row = db.execute(
                "SELECT real FROM short_ids WHERE short=?", (value,)
            ).fetchone()
            if row:
                return row["real"]
            row = db.execute(
                "SELECT real FROM short_ids WHERE real=?", (value,)
            ).fetchone()
            return row["real"] if row else value

    def distilled_only(self, sid, ids):
        """这批记录是否**全部**属于「迁移导入 + 已提炼过知识」✓（方案 B 的判据 ✓）

        判据（对**存量用户**同样有效 ✗✓ 不依赖任何新列 ✓）：
          · 记录在 `migration_items` 里（= 迁移来的 ✓）
          · **同一个来源 key** 已经产生过一条非 event 事实
            （按 key 而不是 record_id ✗✓：重复导入时**首次那条**才写了事实 ✓
             而重复项**记录照写、事实不写** ✗ 按 record_id 判会漏掉它们 ⇒ 白走压缩 ✓）
          · 那条事实的 category **不是 event** ✗（经历类仍需模型做叙事摘要 ✓）
        三条都满足 ⇒ 知识已经在事实层 ✓ 再压一遍纯属重复花钱 ✗
        """
        if not ids:
            return False
        marks = ",".join("?" * len(ids))
        with self.connect() as db:
            hit = db.execute(
                "SELECT count(DISTINCT r.id) FROM records r "
                " JOIN migration_items mi ON mi.record_id = r.id "
                " WHERE r.sid = ? AND r.id IN (%s) "
                "   AND EXISTS ("
                "     SELECT 1 FROM migration_items mi2 "
                "       JOIN facts f ON f.deleted = 0 AND f.category != 'event' "
                "       JOIN json_each(f.sources) s ON s.value = mi2.record_id "
                "      WHERE mi2.source_key = mi.source_key)" % marks,
                [sid, *ids],
            ).fetchone()[0]
        return int(hit) == len(set(ids))

    def archive_distilled(self, sid, candidates):
        """只归档（active=0）**不调模型** ✗✓ —— 知识已在事实层 ✓ 原文仍可按 ID 检索 ✓

        ⚠️ 不创建上层摘要 ✓（这正是省掉的那次模型调用 ✓）
        合并 / 审计**不受影响** ✗：合并由 job 包装层（`queue_fact_merges` ✓）
        与召回路径触发 ✓ 审计由 scheduler 按会话跑 ✓ 都与本路径无关 ✓✓
        """
        if not candidates:
            return 0
        changed = 0
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in candidates:
                cur = db.execute(
                    "UPDATE records SET active=0, revision=revision+1 "
                    " WHERE id=? AND sid=? AND active=1 AND deleted=0",
                    (row["id"], sid),
                )
                changed += cur.rowcount or 0
            db.commit()
        return changed

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：把记录转永久 ⇒ context 会变
        with self.connect() as db:
            self.bump(db)

    def compress(self, sid, candidates, level, output):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for row in candidates:
                current = db.execute(
                    "SELECT revision,active,deleted FROM records WHERE id=? AND sid=?",
                    (row["id"], sid),
                ).fetchone()
                if not current or current["deleted"] or not current["active"]:
                    raise Conflict("source changed during compression")
                if current["revision"] != row["revision"]:
                    # v2.18.74：语义化守卫（同 classify 的修法）——
                    # 抽事实（_add_fact）/补索引都会 bump revision 但**不改正文**，
                    # 以前一律判死 ⇒ 归类一成功、压缩计划就失效 ✗（互相打架）
                    # 比较「压缩会覆盖的字段」（正文 + 摘要）：
                    #   抽事实/补索引只 bump revision ⇒ 容忍
                    #   用户手改过 summary/content ⇒ 仍然拒绝（不许被模型输出覆盖）
                    fresh = db.execute(
                        "SELECT content,summary FROM records WHERE id=?", (row["id"],)
                    ).fetchone()
                    if fresh and (
                        (fresh["content"] or "") != (row.get("content") or "")
                        or (fresh["summary"] or "") != (row.get("summary") or "")
                    ):
                        raise Conflict("source changed during compression")
            ids = {r["id"] for r in candidates}
            widen_source_ids(output["facts"], candidates)  # 补齐漏列来源（见模块级函数）✓
            if any(not set(f["source_ids"]) <= ids for f in output["facts"]):
                raise ValueError("unknown source id")
            start, end = (
                min(r["start"] for r in candidates),
                max(r["end"] for r in candidates),
            )
            archive_id = f"{level}-{int(start * 1000)}-{int(end * 1000)}-{uid()[:12]}"
            content = dump(
                [
                    {
                        "id": r["id"],
                        "role": r["role"],
                        "level": r["level"],
                        "content": r["summary"],
                    }
                    for r in candidates
                ]
            )
            users = sorted({u for r in candidates for u in r["users"]})
            db.execute(
                """INSERT INTO records(id,sid,role,level,start,end,summary,content,users,position,created,search_body)
               VALUES (?,?,'assistant',?,?,?,?,?,?,?,?,?)""",
                (
                    archive_id,
                    sid,
                    level,
                    start,
                    end,
                    # v2.18.19：这一批若被**字符上限截断** ✗（可能切在轮中间 ✓）
                    # ⇒ 摘要尾部加 `…` ✓ 表示"后面还有" ✓
                    #    用省略号而不是「（续）」✓ —— 更短 ✓ 且沿用仓库既有的截断约定 ✓
                    #    已以 `…` 结尾就不重复加 ✗（模型自己可能写了 ✓）
                    # ⚠️ 内联表达式 ✗ 不要另起变量 ✓（定义与使用曾在不同作用域炸过 ✓）
                    str(output["summary"])
                    + (
                        "…"
                        if any(r.get("_partial") for r in candidates)
                        and not str(output["summary"]).rstrip().endswith("…")
                        else ""
                    ),
                    content,
                    dump(users),
                    min(r["position"] for r in candidates),
                    time.time(),
                    search_body_of(output["summary"]),
                ),
            )
            visibility = {r.get("visibility", "session") for r in candidates}
            if len(visibility) != 1:
                raise ValueError("mixed visibility cannot be compressed")
            db.execute(
                "UPDATE records SET visibility=? WHERE id=?",
                (visibility.pop(), archive_id),
            )
            archived_at = time.time()
            for index, row in enumerate(candidates):
                db.execute(
                    "INSERT INTO edges VALUES (?,?,?)", (archive_id, row["id"], index)
                )
                db.execute(
                    "UPDATE records SET active=0,revision=revision+1,"
                    "archived_at=CASE WHEN archived_at>0 THEN archived_at ELSE ? END "
                    "WHERE id=?",
                    (archived_at, row["id"]),
                )
                db.execute(
                    "UPDATE vectors SET revision=revision+1 WHERE id=?", (row["id"],)
                )
            for fact in output["facts"]:
                self._add_fact(db, sid, fact)
            self.bump(db)
            return archive_id

    def memorize(
        self, sid, content, users, start, end, importance=8, category="", locked=0
    ):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._ensure_entities(db, sid, users)
            record_id = f"100-{int(start * 1000)}-{int(end * 1000)}-{uid()[:12]}"
            db.execute(
                """INSERT INTO records(id,sid,role,level,start,end,summary,content,users,
              permanent,position,created,importance,category,search_body,locked)
              VALUES (?,?,'assistant',100,?,?,?,?,?,1,0,?,?,?,?,?)""",
                (
                    record_id,
                    sid,
                    start,
                    end,
                    content,
                    content,
                    dump(users),
                    time.time(),
                    int(importance),
                    str(category or ""),
                    search_body_of(content),
                    1 if locked else 0,
                ),
            )
            self.bump(db)
            return record_id

    def find_permanent(self, sid, content):
        """Exact (normalised) duplicate among this session's permanent memories."""
        from .retrieval import normalize_text

        target = normalize_text(content)
        with self.connect() as db:
            for row in db.execute(
                "SELECT * FROM records WHERE sid IN (SELECT value FROM json_each(?))"
                " AND permanent=1 AND deleted=0 ORDER BY end DESC,id",
                (dump(self.session_group_ids(sid) or [sid]),),
            ):
                if normalize_text(row["content"]) == target:
                    return self.row(row)
        return None

    def permanent_records(self, sid="", all_sessions=False):
        """Active permanent memories, newest first.

        ``all_sessions`` 用于 recall_scope=global：注入本来就是全局的
        （任何会话都在付所有会话的永久记忆），去重与整理也应看到同一个池子。
        """
        clause = "permanent=1 AND deleted=0 AND active=1"
        args = ()
        if not all_sessions:
            clause += " AND sid IN (SELECT value FROM json_each(?))"
            args = (dump(self.session_group_ids(sid) or [sid]),)
        with self.connect() as db:
            return [
                self.row(row)
                for row in db.execute(
                    "SELECT * FROM records WHERE " + clause + " ORDER BY end DESC,id",
                    args,
                )
            ]

    def untidyable_ids(self, ids):
        """指定的这几条里，**不参与整理**的（冷归档 / 已停用 / 已删除 / 不存在）✓

        ⚠️ 2026-09-19（用户实测）：单条「重新提取事实」点到**冷归档**的条 ⇒
        引擎只会回"指定的永久记忆不在可整理集合里，本次跳过" ✗
        （前端已隐藏按钮 ✓ 这里再兜一层 ⇒ bot / 手搓请求得到明确 400 ✓）
        可整理集合 = ``tidy_candidates`` 的 WHERE：permanent=1 AND deleted=0 AND active=1 AND cold=0 ✓
        """
        ids = [str(i) for i in (ids or []) if i]
        if not ids:
            return []
        ph = ",".join("?" * len(ids))
        with self.connect() as db:
            ok = {
                str(r[0])
                for r in db.execute(
                    "SELECT id FROM records WHERE id IN (" + ph + ") "
                    "AND permanent=1 AND deleted=0 AND active=1 AND cold=0",
                    tuple(ids),
                )
            }
        return [i for i in ids if i not in ok]

    def sessions_with_any_permanent(self):
        """有意久记忆的会话（哪怕只有一条）——跨会话去重需要它们都能被扫到。"""
        with self.connect() as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT DISTINCT sid FROM records WHERE permanent=1 AND deleted=0 "
                    "AND active=1"
                )
            ]

    def repair_synthetic_names(self):
        """Undo nicknames written by third-party synthetic messages.

        A reminder plugin publishes messages whose sender nickname is
        "提醒任务所有者"; observing those overwrote the real nickname. Restore
        the most recent non-synthetic name from history and record the repair.
        """
        from .retrieval import SYNTHETIC_NAMES

        synthetic = dump(sorted(SYNTHETIC_NAMES))
        repaired = []
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id,name FROM entities WHERE name IN "
                "(SELECT value FROM json_each(?))",
                (synthetic,),
            ).fetchall()
            for row in rows:
                previous = db.execute(
                    "SELECT name FROM entity_names WHERE entity_id=? AND name<>'' "
                    "AND name NOT IN (SELECT value FROM json_each(?)) "
                    "ORDER BY observed DESC,id DESC LIMIT 1",
                    (row["id"], synthetic),
                ).fetchone()
                if not previous or not previous["name"]:
                    continue
                db.execute(
                    "UPDATE entities SET name=?,updated=? WHERE id=?",
                    (previous["name"], time.time(), row["id"]),
                )
                db.execute(
                    "INSERT INTO entity_names(entity_id,name,source,context,"
                    "observed,reason) VALUES (?,?,?,?,?,?)",
                    (
                        row["id"],
                        previous["name"],
                        "repair",
                        "",
                        time.time(),
                        "忽略第三方插件的合成昵称",
                    ),
                )
                repaired.append({"id": row["id"], "name": previous["name"]})
            if repaired:
                self.bump(db)
        return repaired

    @staticmethod
    def _squash_name(value):
        return "".join(str(value or "").split()).casefold()

    def normalize_fact_subjects(self):
        """One-shot idempotent repair using stable IDs / entity names / source roles.

        No word-meaning aliases: exact ids, display ``名字(实体ID)`` labels,
        unique entity current/history names; unresolved dirty subjects fall back
        to the unique source speaker (assistant → self, user → speaker_id) only
        when the raw value is not any known entity name.  Ambiguous names and
        mixed sources are left untouched.  Every change writes a version.
        """
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            entities = [
                (r["id"], r["name"])
                for r in db.execute("SELECT id,name FROM entities")
            ]
            entity_ids = {row[0] for row in entities}
            aliases = {}
            for entity_id, name in entities:
                if entity_id in (identity.SELF, identity.SELF_ID):
                    continue
                key = self._squash_name(name)
                if key:
                    aliases.setdefault(key, set()).add(entity_id)
            for r in db.execute("SELECT entity_id,name FROM entity_names"):
                if r["entity_id"] in (identity.SELF, identity.SELF_ID):
                    continue
                key = self._squash_name(r["name"])
                if key:
                    aliases.setdefault(key, set()).add(r["entity_id"])

            def resolve(value):
                raw = str(value or "").strip()
                if not raw:
                    return raw, False
                _suffix = identity.display_suffix_id(raw)
                if _suffix:
                    raw = _suffix
                elif "(" in raw:                     # qq:123(昵称) → qq:123
                    raw = raw.split("(", 1)[0].strip()
                if not raw:
                    return raw, False
                if raw in (identity.SELF, identity.SELF_ID):
                    return identity.SELF, True
                if raw in entity_ids:
                    return raw, True
                key = self._squash_name(raw)
                matched = set(aliases.get(key) or set())
                if len(matched) == 1:
                    return next(iter(matched)), True
                return raw, False

            source_roles = {}
            source_speakers = {}
            facts = [self.row(r) for r in db.execute("SELECT * FROM facts WHERE deleted=0")]
            all_sources = {
                s for fact in facts for s in (fact.get("sources") or [])
            }
            ordered = list(all_sources)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                for r in db.execute(
                    "SELECT id,role,speaker_id FROM records WHERE id IN (%s)"
                    % ",".join("?" * len(chunk)),
                    tuple(chunk),
                ):
                    source_roles[r["id"]] = str(r["role"] or "")
                    source_speakers[r["id"]] = str(r["speaker_id"] or "")

            changed_facts = 0
            changed_relations = 0
            self_fixed = 0
            sessions = set()
            for fact in facts:
                sources = fact.get("sources") or []
                roles = [source_roles.get(s) for s in sources]
                all_bot = bool(sources) and all(role == "assistant" for role in roles)
                all_user = bool(sources) and all(role == "user" for role in roles)
                user_speakers = {
                    source_speakers.get(s) for s in sources if source_speakers.get(s)
                }
                fallback_speaker = (
                    next(iter(user_speakers)) if len(user_speakers) == 1 else ""
                )
                new_subject, known = resolve(fact["subject"])
                if not known and str(fact["subject"] or "").strip():
                    raw_key = self._squash_name(fact["subject"])
                    if raw_key not in aliases:
                        if all_bot:
                            new_subject, known = identity.SELF, True
                        elif all_user and fallback_speaker:
                            new_subject, known = fallback_speaker, True
                resolved_relations = []
                for rel in fact.get("relations") or []:
                    if not isinstance(rel, dict):
                        continue
                    r_subject, _ = resolve(rel.get("subject"))
                    r_object, _ = resolve(rel.get("object"))
                    resolved_relations.append(
                        {
                            "subject": r_subject,
                            "predicate": str(rel.get("predicate") or "").strip(),
                            "object": r_object,
                        }
                    )
                new_relations = hygiene.normalize_relations(resolved_relations)
                if new_subject == fact["subject"] and new_relations == (fact.get("relations") or []):
                    continue
                changed_facts += 1
                if new_subject != fact["subject"] and new_subject == identity.SELF:
                    self_fixed += 1
                if new_relations != (fact.get("relations") or []):
                    changed_relations += 1
                updated = {
                    **fact,
                    "subject": new_subject,
                    "relations": new_relations,
                }
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES ('fact',?,?,?,?)",
                    (
                        fact["id"],
                        dump(fact),
                        "身份归一：主体/关系统一到稳定实体",
                        time.time(),
                    ),
                )
                db.execute(
                    "UPDATE facts SET subject=?,relations=?,fingerprint=?,"
                    "revision=revision+1 WHERE id=?",
                    (
                        new_subject,
                        dump(new_relations),
                        fact_fingerprint(updated),
                        fact["id"],
                    ),
                )
                sessions.add(fact.get("sid") or "")
            if changed_facts or changed_relations:
                self.bump(db)
            db.commit()
            return {
                "facts": changed_facts,
                "relations": changed_relations,
                "self_fixed": self_fixed,
                "sessions": sorted(s for s in sessions if s),
            }

    def normalize_fact_fields(self):
        """One-shot idempotent trim: tags ≤12 / relations ≤20 on every fact."""
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = 0
            tags_changed = 0
            relations_changed = 0
            for r in db.execute("SELECT * FROM facts WHERE deleted=0"):
                old = self.row(r)
                tags = hygiene.normalize_tags(old.get("tags") or [])
                relations = hygiene.normalize_relations(old.get("relations") or [])
                if tags == (old.get("tags") or []) and relations == (
                    old.get("relations") or []
                ):
                    continue
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES ('fact',?,?,?,?)",
                    (old["id"], dump(old), "字段规范化：标签/关系去重并限量", time.time()),
                )
                updated = {**old, "tags": tags, "relations": relations}
                if tags != (old.get("tags") or []):
                    tags_changed += 1
                if relations != (old.get("relations") or []):
                    relations_changed += 1
                db.execute(
                    "UPDATE facts SET tags=?,relations=?,fingerprint=?,"
                    "revision=revision+1 WHERE id=?",
                    (
                        dump(tags),
                        dump(relations),
                        fact_fingerprint(updated),
                        old["id"],
                    ),
                )
                changed += 1
            if changed:
                self.bump(db)
            db.commit()
            return {
                "facts": changed,
                "tags": tags_changed,
                "relations": relations_changed,
            }

    def ooc_gray_facts(self, limit=20, recheck_seconds=86400, ids=None):
        """Tier-B candidates (ambiguous refusal wording) for optional audit review.

        Recently audited rows are skipped so repeated clicks advance instead of
        re-reviewing the same kept facts.  Explicit ``ids`` bypasses that cutoff
        so the UI's per-item “复核这条” always works.
        """
        cutoff = time.time() - max(0, int(recheck_seconds or 0))
        wanted = [str(value) for value in (ids or []) if str(value or "").strip()]
        with self.connect() as db:
            # Cheap prefilter on raw content first; only parse full JSON rows for
            # the few rows that actually carry a refusal cue.
            if wanted:
                rows = db.execute(
                    "SELECT * FROM facts WHERE deleted=0 AND id IN (%s)"
                    % ",".join("?" * len(wanted)),
                    tuple(wanted),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM facts WHERE deleted=0 AND (audited=0 OR audited < ?)",
                    (cutoff,),
                ).fetchall()
            cue_rows = [
                r for r in rows if hygiene.looks_like_ooc_cue(r["content"] or "")
            ]
            facts = [self.row(r) for r in cue_rows]
            source_roles = {}
            all_sources = {s for f in facts for s in (f.get("sources") or [])}
            ordered = list(all_sources)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                for r in db.execute(
                    "SELECT id,role FROM records WHERE id IN (%s)"
                    % ",".join("?" * len(chunk)),
                    tuple(chunk),
                ):
                    source_roles[r["id"]] = str(r["role"] or "")
            out = []
            for fact in facts:
                sources = fact.get("sources") or []
                roles = [source_roles.get(s) for s in sources]
                all_bot = bool(sources) and all(role == "assistant" for role in roles)
                all_user = bool(sources) and all(role == "user" for role in roles)
                if not all_user and hygiene.is_ooc_fact(
                    fact, sources_all_assistant=all_bot
                ):
                    continue
                out.append(fact)
                if not wanted and len(out) >= max(1, int(limit or 20)):
                    break
        return out

    def ooc_skip_set(self, kind, item_id, revision, decision="keep"):
        """Persist a user's “keep/skip” so future scans hide it until it changes.

        Suppression is bound to the row's revision: if a merge/audit/edit
        increments revision and the item still looks like OOC, it surfaces
        again.
        """
        kind = str(kind or "")
        item_id = str(item_id or "").strip()
        if kind not in ("fact", "archive") or not item_id:
            raise ValueError("invalid ooc skip target")
        if str(decision or "keep") not in ("keep", "skip"):
            raise ValueError("invalid decision")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if kind == "fact":
                row = db.execute(
                    "SELECT revision FROM facts WHERE id=? AND deleted=0",
                    (item_id,),
                ).fetchone()
            else:
                row = db.execute(
                    "SELECT revision FROM records WHERE id=? AND deleted=0 "
                    "AND level>=1 AND permanent=0",
                    (item_id,),
                ).fetchone()
            if not row:
                raise ValueError("memory no longer exists")
            current = int(row["revision"] or 0)
            if revision is not None and int(revision) != current:
                raise ValueError("memory changed; scan again")
            db.execute(
                "INSERT OR REPLACE INTO ooc_skips(kind,item_id,revision,decision,created) "
                "VALUES (?,?,?,?,?)",
                (kind, item_id, current, str(decision or "keep"), time.time()),
            )
            self.bump(db)
            db.commit()
        return True

    def ooc_skips_map(self):
        """Return {(kind,item_id): revision} for persisted keep/skip rows."""
        with self.connect() as db:
            return {
                (str(r["kind"]), str(r["item_id"])): int(r["revision"] or 0)
                for r in db.execute(
                    "SELECT kind,item_id,revision FROM ooc_skips"
                )
            }

    def ooc_mixed_archives(self, limit=1):
        """L1+ archives whose summary mixes real info with OOC residue."""
        out = []
        with self.connect() as db:
            for r in db.execute(
                "SELECT id,sid,level,summary FROM records "
                "WHERE level>=1 AND permanent=0 AND deleted=0 ORDER BY id"
            ):
                verdict = hygiene.classify_archive_summary(r["summary"] or "")
                if verdict["ooc"] and not verdict["pure"]:
                    out.append(dict(r))
                    if len(out) >= max(1, int(limit or 1)):
                        break
        return out

    def rewrite_archive_summary(self, record_id, summary):
        """Versioned rewrite of an L1+ summary; sync direct parent snapshots."""
        summary = str(summary or "").strip()
        if not summary:
            raise ValueError("empty summary")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM records WHERE id=? AND deleted=0", (record_id,)
            ).fetchone()
            if (
                not row
                or int(row["level"] or 0) < 1
                or int(row["permanent"] or 0)
            ):
                raise ValueError("archive not editable")
            if str(row["summary"] or "") == summary:
                db.commit()
                return False
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created) "
                "VALUES ('record',?,?,?,?)",
                (
                    record_id,
                    dump({k: row[k] for k in row.keys()}),
                    "失态过滤：重写混合摘要",
                    time.time(),
                ),
            )
            db.execute(
                "UPDATE records SET summary=?,search_body=?,revision=revision+1 "
                "WHERE id=?",
                (summary, search_body_of(summary), record_id),
            )
            # 父存档 content JSON 里嵌着子摘要文本，一并更新避免 include_content 读回旧文。
            for p in db.execute(
                "SELECT parent FROM edges WHERE child=?", (record_id,)
            ).fetchall():
                parent_id = p["parent"]
                prow = db.execute(
                    "SELECT content FROM records WHERE id=?", (parent_id,)
                ).fetchone()
                if not prow:
                    continue
                try:
                    items = json.loads(prow["content"] or "[]")
                except Exception:
                    continue
                if not isinstance(items, list):
                    continue
                changed = False
                for item in items:
                    if isinstance(item, dict) and str(item.get("id")) == record_id:
                        item["content"] = summary
                        changed = True
                if changed:
                    db.execute(
                        "UPDATE records SET content=?,revision=revision+1 WHERE id=?",
                        (dump(items), parent_id),
                    )
            self.bump(db)
            db.commit()
        return True

    def _ooc_scan_items(self, db, tier_a, tier_b, pure_archives, mixed_archives):
        """Detailed, UI-friendly scan items (read-only)."""
        facts = [*tier_a, *tier_b]
        all_sources = {
            str(source)
            for fact in facts
            for source in (fact.get("sources") or [])
            if source
        }
        records = {}
        ordered = list(all_sources)
        for start in range(0, len(ordered), 500):
            chunk = ordered[start : start + 500]
            for r in db.execute(
                "SELECT id,role,speaker,summary,content,start FROM records "
                "WHERE id IN (%s)" % ",".join("?" * len(chunk)),
                tuple(chunk),
            ):
                records[r["id"]] = dict(r)
        subjects = {str(f.get("subject") or "") for f in facts if f.get("subject")}
        names = {}
        if subjects:
            for r in db.execute(
                "SELECT id,name FROM entities WHERE id IN (%s)"
                % ",".join("?" * len(subjects)),
                tuple(subjects),
            ):
                names[r["id"]] = str(r["name"] or "")

        def subject_name(value):
            subject = str(value or "")
            if subject in (identity.SELF, identity.SELF_ID):
                return "我"
            return names.get(subject) or subject

        def evidence(sources):
            rows = []
            for source in list(sources or [])[:5]:
                rec = records.get(str(source))
                if not rec:
                    continue
                role = str(rec.get("role") or "")
                text = str(rec.get("summary") or rec.get("content") or "").strip()
                if len(text) > 240:
                    text = text[:240] + "…"
                rows.append(
                    {
                        "who": str(rec.get("speaker") or "")
                        or ("助手" if role == "assistant" else "用户"),
                        "when": time.strftime(
                            "%m-%d %H:%M",
                            time.localtime(float(rec.get("start") or 0)),
                        )
                        if rec.get("start")
                        else "",
                        "text": text,
                    }
                )
            return rows

        items = []
        for tier, group, why in (
            (
                "bad",
                tier_a,
                "主体是助手自己，或来源全部是助手发言；内容明确是拒绝、推脱、收住、转话题或道歉。",
            ),
            (
                "gray",
                tier_b,
                "可能是用户自己的拒绝，或主体/来源不够明确；需要你确认或让审计模型复核。",
            ),
        ):
            for fact in group:
                items.append(
                    {
                        "id": fact["id"],
                        "kind": "fact",
                        "tier": tier,
                        "sid": fact.get("sid") or "",
                        "subject": fact.get("subject") or "",
                        "subject_name": subject_name(fact.get("subject")),
                        "category": fact.get("category") or "",
                        "content": fact.get("content") or "",
                        "reason": fact.get("reason") or "",
                        "scenario": fact.get("scenario") or "",
                        "importance": int(fact.get("importance") or 5),
                        "revision": int(fact.get("revision") or 0),
                        "time": time.strftime(
                            "%m-%d %H:%M",
                            time.localtime(
                                float(fact.get("event_at") or fact.get("created") or 0)
                            ),
                        )
                        if (fact.get("event_at") or fact.get("created"))
                        else "",
                        "why": why,
                        "evidence": evidence(fact.get("sources")),
                    }
                )
        for tier, group, why in (
            (
                "pure",
                pure_archives,
                "摘要里只有失态内容或无效说明，没有其它有效信息；可以移入回收站（可还原）。",
            ),
            (
                "mixed",
                mixed_archives,
                "摘要里既有正常内容，也有失态句；重写只会删除失态句，其余内容不变。",
            ),
        ):
            for row in group:
                items.append(
                    {
                        "id": row["id"],
                        "kind": "archive",
                        "tier": tier,
                        "sid": row.get("sid") or "",
                        "level": int(row.get("level") or 0),
                        "summary": row.get("summary") or "",
                        "clean": row.get("_clean") or "",
                        "revision": int(row.get("revision") or 0),
                        "why": why,
                        "evidence": [],
                    }
                )
        return items

    def ooc_cleanup(
        self, apply=False, sample_limit=8, detail=False, include_skipped=False
    ):
        """Scan/soft-delete OOC refusal residue in facts and L1+ archives.

        Zero model calls.  Only high-precision candidates are touched; mixed
        content is returned as preview-only.  ``apply=False`` is read-only.
        Soft deletes keep version snapshots and go to the recycle bin.
        ``include_skipped=True`` also returns rows the user previously kept.
        """
        sample_limit = max(0, min(30, int(sample_limit or 8)))
        with self.connect() as db:
            # Only rows with a refusal cue are parsed further (avoids JSON work for
            # the whole library on every maintenance click).
            cue_facts = []
            for r in db.execute(
                "SELECT id,sid,subject,category,content,reason,scenario,importance,revision,"
                "event_at,created,sources FROM facts WHERE deleted=0"
            ):
                content = r["content"] or ""
                if not hygiene.looks_like_ooc_cue(content):
                    continue
                try:
                    sources = json.loads(r["sources"] or "[]")
                except Exception:
                    sources = []
                cue_facts.append(
                    {
                        "id": r["id"],
                        "sid": r["sid"],
                        "subject": r["subject"],
                        "category": r["category"],
                        "content": content,
                        "reason": r["reason"] or "",
                        "scenario": r["scenario"] or "",
                        "importance": int(r["importance"] or 5),
                        "revision": int(r["revision"] or 0),
                        "event_at": r["event_at"],
                        "created": r["created"],
                        "sources": sources if isinstance(sources, list) else [],
                    }
                )
            source_roles = {}
            all_sources = {s for f in cue_facts for s in (f.get("sources") or [])}
            ordered = list(all_sources)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                for r in db.execute(
                    "SELECT id,role FROM records WHERE id IN (%s)"
                    % ",".join("?" * len(chunk)),
                    tuple(chunk),
                ):
                    source_roles[r["id"]] = str(r["role"] or "")

            tier_a, tier_b = [], []
            for fact in cue_facts:
                sources = fact.get("sources") or []
                roles = [source_roles.get(s) for s in sources]
                all_bot = bool(sources) and all(role == "assistant" for role in roles)
                all_user = bool(sources) and all(role == "user" for role in roles)
                # 用户单方来源的事实绝不自动软删（即使主体被旧数据误标成 self）
                if not all_user and hygiene.is_ooc_fact(
                    fact, sources_all_assistant=all_bot
                ):
                    tier_a.append(fact)
                else:
                    tier_b.append(fact)

            pure_archives, mixed_archives = [], []
            for r in db.execute(
                "SELECT id,sid,level,summary,revision FROM records "
                "WHERE level>=1 AND permanent=0 AND deleted=0"
            ):
                summary = str(r["summary"] or "")
                verdict = hygiene.classify_archive_summary(summary)
                if not verdict["ooc"]:
                    continue
                row = {
                    "id": r["id"],
                    "sid": r["sid"],
                    "level": int(r["level"] or 0),
                    "summary": summary,
                    "revision": int(r["revision"] or 0),
                }
                if verdict["pure"]:
                    pure_archives.append({**row, "_clean": verdict["clean"]})
                else:
                    mixed_archives.append({**row, "_clean": verdict["clean"]})

            skipped_hidden = 0
            if not include_skipped:
                skip_map = {
                    (str(r["kind"]), str(r["item_id"])): int(r["revision"] or 0)
                    for r in db.execute(
                        "SELECT kind,item_id,revision FROM ooc_skips"
                    )
                }
                if skip_map:
                    def _visible(kind, row):
                        nonlocal skipped_hidden
                        if skip_map.get((kind, str(row.get("id")))) == int(
                            row.get("revision") or 0
                        ):
                            skipped_hidden += 1
                            return False
                        return True

                    tier_a = [r for r in tier_a if _visible("fact", r)]
                    tier_b = [r for r in tier_b if _visible("fact", r)]
                    pure_archives = [
                        r for r in pure_archives if _visible("archive", r)
                    ]
                    mixed_archives = [
                        r for r in mixed_archives if _visible("archive", r)
                    ]

            def _sample(row, text_key="content"):
                return {
                    "id": row["id"],
                    "sid": row.get("sid") or "",
                    "subject": row.get("subject") or "",
                    "category": row.get("category") or "",
                    "content": str(row.get(text_key) or "")[:160],
                }

            report = {
                "apply": bool(apply),
                "include_skipped": bool(include_skipped),
                "skipped": skipped_hidden,
                "facts": {
                    "tier_a": len(tier_a),
                    "tier_b": len(tier_b),
                    "samples_a": [_sample(f) for f in tier_a[:sample_limit]],
                    "samples_b": [_sample(f) for f in tier_b[:sample_limit]],
                },
                "archives": {
                    "pure": len(pure_archives),
                    "mixed": len(mixed_archives),
                    "samples_pure": [
                        _sample(r, "summary") for r in pure_archives[:sample_limit]
                    ],
                    "samples_mixed": [
                        _sample(r, "summary") for r in mixed_archives[:sample_limit]
                    ],
                },
            }
            if detail:
                report["items"] = self._ooc_scan_items(
                    db, tier_a, tier_b, pure_archives, mixed_archives
                )
            if not apply:
                return report

            db.execute("BEGIN IMMEDIATE")
            removed_facts = 0
            for fact in tier_a:
                cur = db.execute(
                    "SELECT * FROM facts WHERE id=? AND deleted=0", (fact["id"],)
                ).fetchone()
                if not cur:
                    continue
                # 事务内用当前行重新判定（防预览后有人刚改过内容/主体被误删）
                live = self.row(cur)
                sources = live.get("sources") or []
                roles = [source_roles.get(s) for s in sources]
                all_bot = bool(sources) and all(role == "assistant" for role in roles)
                all_user = bool(sources) and all(role == "user" for role in roles)
                if all_user or not hygiene.is_ooc_fact(
                    live, sources_all_assistant=all_bot
                ):
                    continue
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES ('fact',?,?,?,?)",
                    (
                        live["id"],
                        dump(live),
                        "失态过滤：失态残留（清理）",
                        time.time(),
                    ),
                )
                db.execute(
                    "UPDATE facts SET deleted=1,merge_pending=0,revision=revision+1 WHERE id=?",
                    (live["id"],),
                )
                removed_facts += 1
            removed_archives = 0
            for row in pure_archives:
                cur = db.execute(
                    "SELECT * FROM records WHERE id=? AND deleted=0", (row["id"],)
                ).fetchone()
                if not cur:
                    continue
                live = {k: cur[k] for k in cur.keys()}
                verdict = hygiene.classify_archive_summary(live.get("summary") or "")
                if not (verdict["ooc"] and verdict["pure"]):
                    continue
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES ('record',?,?,?,?)",
                    (
                        live["id"],
                        dump(live),
                        "失态过滤：纯失态摘要（清理）",
                        time.time(),
                    ),
                )
                db.execute(
                    "UPDATE records SET deleted=1,revision=revision+1 WHERE id=?",
                    (live["id"],),
                )
                self._orphan_facts(db, live["id"])
                removed_archives += 1
            if removed_facts or removed_archives:
                self.bump(db)
            db.commit()
            report["removed"] = {
                "facts": removed_facts,
                "archives": removed_archives,
            }
            return report

    # ── 关联/迁移预览与执行（v2.26.0）──────────────────────────
    def _identity_counts(self, db, kind, ids):
        if not ids:
            return {}
        blob = dump(ids)
        if kind == "session":
            records = db.execute(
                "SELECT count(*) FROM records WHERE sid IN (SELECT value FROM json_each(?))",
                (blob,),
            ).fetchone()[0]
            facts = db.execute(
                "SELECT count(*) FROM facts WHERE sid IN (SELECT value FROM json_each(?))"
                " OR subject IN (SELECT value FROM json_each(?))",
                (blob, blob),
            ).fetchone()[0]
            names = db.execute(
                "SELECT count(*) FROM entity_names WHERE entity_id IN (SELECT value FROM json_each(?))",
                (blob,),
            ).fetchone()[0]
            jobs = db.execute(
                "SELECT count(*) FROM jobs WHERE sid IN (SELECT value FROM json_each(?))",
                (blob,),
            ).fetchone()[0]
        else:
            records = db.execute(
                "SELECT count(*) FROM records WHERE sid IN (SELECT value FROM json_each(?))"
                " OR EXISTS (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?)))",
                (blob, blob),
            ).fetchone()[0]
            facts = db.execute(
                "SELECT count(*) FROM facts WHERE subject IN (SELECT value FROM json_each(?))"
                " OR sid IN (SELECT value FROM json_each(?))"
                " OR instr(relations, ?) > 0",
                (blob, blob, str(ids[0])),
            ).fetchone()[0]
            names = db.execute(
                "SELECT count(*) FROM entity_names WHERE entity_id IN (SELECT value FROM json_each(?))",
                (blob,),
            ).fetchone()[0]
            jobs = db.execute(
                "SELECT count(*) FROM jobs WHERE sid IN (SELECT value FROM json_each(?))",
                (blob,),
            ).fetchone()[0]
        short = db.execute(
            "SELECT count(*) FROM short_ids WHERE real IN (SELECT value FROM json_each(?))",
            (blob,),
        ).fetchone()[0]
        return {
            "records": int(records), "facts": int(facts), "names": int(names),
            "jobs": int(jobs), "short_ids": int(short),
        }

    def identity_link_preview(self, kind, entity_ids):
        kind = str(kind or "")
        if kind not in ("user", "session"):
            raise ValueError("invalid identity kind")
        ids = [str(x).strip() for x in entity_ids if str(x or "").strip()]
        ids = list(dict.fromkeys(ids))
        if len(ids) < 2:
            raise ValueError("need at least two accounts")
        if kind == "user":
            for x in ids:
                if x in ("self", "global", "unscoped") or x.startswith("legacy:self"):
                    raise ValueError("protected entity")
        with self.connect() as db:
            rows = {
                r["id"]: dict(r)
                for r in db.execute(
                    "SELECT * FROM entities WHERE id IN (SELECT value FROM json_each(?))",
                    (dump(ids),),
                )
            }
            missing = [x for x in ids if x not in rows]
            for x in missing:
                adapter, number, session = identity.split_adapter(x)
                if not adapter or not number:
                    raise ValueError("目标账号格式不正确")
                if kind == "user" and session:
                    raise ValueError("只能关联人物账号")
                if kind == "session" and session != "gm":
                    raise ValueError("只能关联群聊会话")
            for x in ids:
                if x not in rows:
                    continue
                k = rows[x].get("kind")
                if kind == "user" and k != "user":
                    raise ValueError("只能关联人物账号")
                if kind == "session" and k != "session":
                    raise ValueError("只能关联群聊会话")
            # 已有组必须同类型
            for r in db.execute(
                "SELECT m.entity_id, g.kind FROM identity_group_members m"
                " JOIN identity_groups g ON g.id=m.group_id WHERE m.entity_id IN"
                " (SELECT value FROM json_each(?))",
                (dump(ids),),
            ):
                if r["kind"] != kind:
                    raise ValueError("mixed group kinds")
            counts = self._identity_counts(db, kind, ids)
            rev = db.execute(
                "SELECT value FROM meta WHERE key='revision'"
            ).fetchone()[0]
        raw = dump({"kind": kind, "ids": ids, "counts": counts, "revision": int(rev)})
        plan_hash = hashlib.sha256(raw.encode()).hexdigest()[:16]
        return {
            "ok": True, "kind": kind, "entity_ids": ids,
            "members": [
                {"id": x, "name": rows.get(x, {}).get("name", ""),
                 "kind": rows.get(x, {}).get("kind", kind)}
                for x in ids
            ],
            "counts": counts, "plan_hash": plan_hash,
        }

    def identity_migrate_preview(self, source_id, target_id, kind, mode):
        source_id = str(source_id or "").strip()
        target_id = str(target_id or "").strip()
        mode = str(mode or "migrate")
        if mode not in ("migrate", "rename"):
            raise ValueError("invalid migration mode")
        if not source_id or not target_id or source_id == target_id:
            raise ValueError("invalid source or target")
        if source_id in ("self", "global", "unscoped") or target_id in ("self", "global", "unscoped"):
            raise ValueError("protected entity")
        adapter, number, session = identity.split_adapter(target_id)
        if not adapter or not number:
            raise ValueError("target format invalid")
        if (kind == "user" and session) or (kind == "session" and session != "gm"):
            raise ValueError("target format invalid")
        source_id = self.resolve_alias(source_id)
        target_id = self.resolve_alias(target_id)
        if source_id == target_id:
            raise ValueError("invalid source or target")
        with self.connect() as db:
            src = db.execute("SELECT * FROM entities WHERE id=?", (source_id,)).fetchone()
            if not src:
                raise ValueError("source not found")
            if kind == "user" and src["kind"] != "user":
                raise ValueError("source is not a user")
            if kind == "session" and src["kind"] != "session":
                raise ValueError("source is not a session")
            source_sid = self._dm_sid_for_user(source_id) if kind == "user" else source_id
            target_sid = self._dm_sid_for_user(target_id) if kind == "user" else target_id
            for guarded in {x for x in (source_id, source_sid, target_id, target_sid) if x}:
                if db.execute(
                    "SELECT 1 FROM identity_group_members WHERE entity_id=?",
                    (guarded,),
                ).fetchone():
                    raise ValueError("账号或会话在关联组中，请先解除关联再迁移")
            target_exists = db.execute(
                "SELECT 1 FROM entities WHERE id=?", (target_id,)
            ).fetchone()
            if mode == "rename" and target_exists:
                raise ValueError("目标 ID 已存在，请使用迁移或关联账号")
            if mode == "migrate" and target_exists:
                tr = db.execute("SELECT * FROM entities WHERE id=?", (target_id,)).fetchone()
                if kind == "user" and tr["kind"] != "user":
                    raise ValueError("target kind mismatch")
                if kind == "session" and tr["kind"] != "session":
                    raise ValueError("target kind mismatch")
            ids = [source_id]
            if kind == "user":
                sid = self._dm_sid_for_user(source_id)
                if sid:
                    ids.append(sid)
            if kind == "user":
                counts = self._identity_counts(db, "user", ids)
            else:
                counts = self._identity_counts(db, "session", ids)
            counts["target_exists"] = bool(target_exists)
            rev = db.execute("SELECT value FROM meta WHERE key='revision'").fetchone()[0]
        raw = dump({"mode": mode, "kind": kind, "source": source_id,
                    "target": target_id, "counts": counts, "revision": int(rev)})
        return {
            "ok": True, "mode": mode, "kind": kind, "source_id": source_id,
            "target_id": target_id, "counts": counts,
            "plan_hash": hashlib.sha256(raw.encode()).hexdigest()[:16],
        }

    @staticmethod
    def _row_hash(row):
        return hashlib.sha256(dump(dict(row)).encode()).hexdigest()

    def _mig_add_before(self, db, mid, table, row):
        if row is None:
            return
        pk = {
            "records": "id", "facts": "id", "jobs": "id", "entities": "id",
            "entity_names": "id", "short_ids": "short", "entity_aliases": "alias_id",
        }[table]
        rid = str(row[pk])
        db.execute(
            "INSERT OR IGNORE INTO identity_migration_rows"
            "(migration_id,table_name,row_id,before_json,after_hash) VALUES (?,?,?,?,?)",
            (mid, table, rid, dump(dict(row)), ""),
        )

    def _mig_finalize(self, db, mid):
        pk = {
            "records": "id", "facts": "id", "jobs": "id", "entities": "id",
            "entity_names": "id", "short_ids": "short", "entity_aliases": "alias_id",
        }
        for r in db.execute(
            "SELECT table_name,row_id FROM identity_migration_rows WHERE migration_id=?",
            (mid,),
        ).fetchall():
            table = r["table_name"]
            col = pk.get(table)
            if not col:
                continue
            row = db.execute(
                f"SELECT * FROM {table} WHERE {col}=?", (r["row_id"],)
            ).fetchone()
            h = self._row_hash(row) if row is not None else "null"
            db.execute(
                "UPDATE identity_migration_rows SET after_hash=?"
                " WHERE migration_id=? AND table_name=? AND row_id=?",
                (h, mid, table, r["row_id"]),
            )

    def _mig_replace_json_ids(self, value, mapping):
        if not mapping:
            return value
        if isinstance(value, str):
            return mapping.get(value, value)
        return value

    def identity_migrate_apply(self, source_id, target_id, kind, mode, plan_hash=""):
        source_id = str(source_id or "").strip()
        target_id = str(target_id or "").strip()
        kind = str(kind or "user")
        mode = str(mode or "migrate")
        source_id = self.resolve_alias(source_id)
        target_id = self.resolve_alias(target_id)
        plan = self.identity_migrate_preview(source_id, target_id, kind, mode)
        if plan_hash and plan["plan_hash"] != plan_hash:
            raise ValueError("plan changed; preview again")
        now = time.time()
        mid = "m:" + uid()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # 目标实体（不存在则创建）
            src_row = db.execute("SELECT * FROM entities WHERE id=?", (source_id,)).fetchone()
            if not src_row:
                raise ValueError("source not found")
            dst_row = db.execute("SELECT * FROM entities WHERE id=?", (target_id,)).fetchone()
            if mode == "rename" and dst_row:
                raise ValueError("目标 ID 已存在，请使用迁移或关联账号")
            if mode == "migrate" and dst_row:
                if kind == "user" and dst_row["kind"] != "user":
                    raise ValueError("target kind mismatch")
                if kind == "session" and dst_row["kind"] != "session":
                    raise ValueError("target kind mismatch")
            # 记录源私聊会话（用户迁移）
            source_sid = self._dm_sid_for_user(source_id) if kind == "user" else source_id
            target_sid = self._dm_sid_for_user(target_id) if kind == "user" else target_id
            # 先把所有会改动的行快照下来
            def snap(table, sql, args):
                for row in db.execute(sql, args).fetchall():
                    self._mig_add_before(db, mid, table, row)
            snap("entities", "SELECT * FROM entities WHERE id IN (SELECT value FROM json_each(?))",
                 (dump([x for x in (source_id, source_sid, target_id, target_sid) if x]),))
            snap("entity_names", "SELECT * FROM entity_names WHERE entity_id IN (SELECT value FROM json_each(?))",
                 (dump([source_id, source_sid] if source_sid else [source_id]),))
            if kind == "user":
                rec_where = (
                    "sid IN (SELECT value FROM json_each(?)) OR speaker_id=? OR "
                    "EXISTS (SELECT 1 FROM json_each(records.users) WHERE value=?)"
                )
                rec_args = (dump([source_sid] if source_sid else [source_id]), source_id, source_id)
                fact_where = (
                    "subject=? OR sid=? OR instr(relations, ?) > 0"
                )
                fact_args = (source_id, source_sid or source_id, source_id)
                job_sids = [source_sid] if source_sid else []
            else:
                rec_where = "sid=?"
                rec_args = (source_id,)
                fact_where = "sid=? OR subject=? OR instr(relations, ?) > 0"
                fact_args = (source_id, source_id, source_id)
                job_sids = [source_id]
            snap("records", "SELECT * FROM records WHERE " + rec_where, rec_args)
            snap("facts", "SELECT * FROM facts WHERE " + fact_where, fact_args)
            if job_sids:
                snap("jobs", "SELECT * FROM jobs WHERE sid IN (SELECT value FROM json_each(?))",
                     (dump(job_sids),))
            short_ids = [source_id] + ([source_sid] if source_sid else [])
            snap("short_ids", "SELECT * FROM short_ids WHERE real IN (SELECT value FROM json_each(?))",
                 (dump([x for x in short_ids if x]),))
            # 记录会被新建的目标实体（撤销时删除）
            if dst_row is None:
                db.execute(
                    "INSERT INTO identity_migration_rows"
                    "(migration_id,table_name,row_id,before_json,after_hash) VALUES (?,?,?,?,?)",
                    (mid, "entities", target_id, "null", ""),
                )
            if kind == "user" and target_sid:
                t_session = db.execute(
                    "SELECT 1 FROM entities WHERE id=?", (target_sid,)
                ).fetchone()
                if t_session is None:
                    db.execute(
                        "INSERT INTO identity_migration_rows"
                        "(migration_id,table_name,row_id,before_json,after_hash) VALUES (?,?,?,?,?)",
                        (mid, "entities", target_sid, "null", ""),
                    )
            # 1) 目标实体
            if dst_row is None:
                db.execute(
                    "INSERT INTO entities(id,kind,name,revision,updated) VALUES (?,?,?,?,?)",
                    (target_id, kind, src_row["name"], 1, now),
                )
            else:
                db.execute(
                    "UPDATE entities SET updated=MAX(updated,?),revision=revision+1 WHERE id=?",
                    (now, target_id),
                )
            if kind == "user" and target_sid and t_session is None:
                db.execute(
                    "INSERT OR IGNORE INTO entities(id,kind,name,updated) VALUES (?,'session','',?)",
                    (target_sid, now),
                )
            # 2) records
            for row in db.execute("SELECT * FROM records WHERE " + rec_where, rec_args).fetchall():
                u = json.loads(row["users"] or "[]")
                u = [target_id if x == source_id else x for x in u]
                u = list(dict.fromkeys(u))
                new_sid = target_sid if (kind == "user" and row["sid"] == source_sid) else (
                    target_id if kind == "session" else row["sid"]
                )
                sp = target_id if row["speaker_id"] == source_id else row["speaker_id"]
                db.execute(
                    "UPDATE records SET sid=?,users=?,speaker_id=?,revision=revision+1 WHERE id=?",
                    (new_sid, dump(u), sp, row["id"]),
                )
            # 3) facts
            for row in db.execute("SELECT * FROM facts WHERE " + fact_where, fact_args).fetchall():
                sub = target_id if row["subject"] == source_id else row["subject"]
                rels = []
                for rel in json.loads(row["relations"] or "[]"):
                    rel = dict(rel)
                    if rel.get("subject") == source_id:
                        rel["subject"] = target_id
                    if rel.get("object") == source_id:
                        rel["object"] = target_id
                    rels.append(rel)
                new_sid = target_sid if (kind == "user" and row["sid"] == source_sid) else (
                    target_id if kind == "session" else row["sid"]
                )
                fp = fact_fingerprint({
                    "category": row["category"], "subject": sub,
                    "content": row["content"], "reason": row["reason"],
                    "scenario": row["scenario"], "relations": rels,
                })
                db.execute(
                    "UPDATE facts SET sid=?,subject=?,relations=?,fingerprint=?,revision=revision+1 WHERE id=?",
                    (new_sid, sub, dump(rels), fp, row["id"]),
                )
            # 4) jobs
            for row in db.execute(
                "SELECT * FROM jobs WHERE sid IN (SELECT value FROM json_each(?))",
                (dump([x for x in job_sids if x]),),
            ).fetchall():
                new_sid = target_sid if kind == "user" else target_id
                try:
                    db.execute("UPDATE jobs SET sid=? WHERE id=?", (new_sid, row["id"]))
                except sqlite3.IntegrityError:
                    pass
            # 5) short ids
            for old in short_ids:
                if not old:
                    continue
                new = target_sid if (kind == "user" and old == source_sid) else target_id
                r = db.execute("SELECT short FROM short_ids WHERE real=?", (old,)).fetchone()
                if r:
                    exists = db.execute("SELECT 1 FROM short_ids WHERE real=?", (new,)).fetchone()
                    if exists and new != old:
                        db.execute("DELETE FROM short_ids WHERE short=?", (r["short"],))
                    else:
                        db.execute("UPDATE short_ids SET real=? WHERE short=?", (new, r["short"]))
            # 6) entity_names
            for row in db.execute(
                "SELECT * FROM entity_names WHERE entity_id IN (SELECT value FROM json_each(?))",
                (dump([source_id, source_sid] if source_sid else [source_id]),),
            ).fetchall():
                new = target_sid if (kind == "user" and row["entity_id"] == source_sid) else target_id
                db.execute(
                    "UPDATE entity_names SET entity_id=? WHERE id=?", (new, row["id"])
                )
            # 7) 删除源实体/源会话实体，写别名
            for old in list(dict.fromkeys(x for x in (source_id, source_sid) if x)):
                if old == target_id or old == target_sid:
                    continue
                db.execute("DELETE FROM entities WHERE id=?", (old,))
                db.execute(
                    "INSERT OR REPLACE INTO entity_aliases(alias_id,canonical_id,kind,reason,created)"
                    " VALUES (?,?,?,?,?)",
                    (old, target_sid if (kind == "user" and old == source_sid) else target_id,
                     kind, mode, now),
                )
                db.execute(
                    "INSERT INTO identity_migration_rows"
                    "(migration_id,table_name,row_id,before_json,after_hash) VALUES (?,?,?,?,?)",
                    (mid, "entity_aliases", old, "null", ""),
                )
            db.execute(
                "INSERT INTO identity_migrations(id,mode,kind,source_id,target_id,counts,created)"
                " VALUES (?,?,?,?,?,?,?)",
                (mid, mode, kind, source_id, target_id, dump(plan["counts"]), now),
            )
            self._mig_finalize(db, mid)
            self.bump(db)
            return {"ok": True, "migration_id": mid, "kind": kind, "mode": mode,
                    "source_id": source_id, "target_id": target_id, "counts": plan["counts"]}

    def identity_migrations_list(self, limit=20):
        with self.connect() as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM identity_migrations ORDER BY created DESC LIMIT ?",
                    (max(1, min(100, int(limit or 20))),),
                )
            ]

    def identity_migration_undo(self, migration_id):
        migration_id = str(migration_id or "").strip()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            mig = db.execute(
                "SELECT * FROM identity_migrations WHERE id=?", (migration_id,)
            ).fetchone()
            if not mig:
                raise ValueError("migration not found")
            if mig["undone_at"]:
                raise ValueError("already undone")
            rows = db.execute(
                "SELECT * FROM identity_migration_rows WHERE migration_id=?",
                (migration_id,),
            ).fetchall()
            pk = {
                "records": "id", "facts": "id", "jobs": "id", "entities": "id",
                "entity_names": "id", "short_ids": "short", "entity_aliases": "alias_id",
            }
            # 冲突检查：当前行必须仍是迁移后的状态
            for r in rows:
                table = r["table_name"]
                col = pk.get(table)
                if not col:
                    continue
                cur = db.execute(
                    f"SELECT * FROM {table} WHERE {col}=?", (r["row_id"],)
                ).fetchone()
                h = self._row_hash(cur) if cur is not None else "null"
                if r["after_hash"] and h != r["after_hash"]:
                    raise ValueError("迁移涉及的部分数据已被修改，无法撤销")
            # 目标实体是本次新建时：迁移后若又产生了引用它的新数据，
            # 撤销会删除目标并留下孤儿记录/事实 → 整次拒绝。
            created_entities = {
                r["row_id"] for r in rows
                if r["table_name"] == "entities" and r["before_json"] == "null"
            }
            if created_entities:
                target = str(mig["target_id"] or "")
                target_sid = (
                    self._dm_sid_for_user(target)
                    if mig["kind"] == "user" else target
                )
                known_records = {
                    r["row_id"] for r in rows if r["table_name"] == "records"
                }
                known_facts = {
                    r["row_id"] for r in rows if r["table_name"] == "facts"
                }
                if target in created_entities or target_sid in created_entities:
                    extra_records = [
                        row[0] for row in db.execute(
                            "SELECT id FROM records WHERE "
                            "(sid=? OR sid=? OR speaker_id=? OR EXISTS "
                            "(SELECT 1 FROM json_each(records.users) WHERE value=?))"
                            " AND id NOT IN (SELECT value FROM json_each(?))",
                            (target, target_sid, target, target,
                             dump(sorted(known_records))),
                        ).fetchall()
                    ]
                    extra_facts = [
                        row[0] for row in db.execute(
                            "SELECT id FROM facts WHERE (subject=? OR sid=? OR sid=?)"
                            " AND id NOT IN (SELECT value FROM json_each(?))",
                            (target, target, target_sid,
                             dump(sorted(known_facts))),
                        ).fetchall()
                    ]
                    if extra_records or extra_facts:
                        raise ValueError("迁移后产生了新数据，无法撤销")
            # 恢复
            for r in rows:
                table = r["table_name"]
                col = pk.get(table)
                if not col:
                    continue
                before = r["before_json"]
                if before == "null":
                    db.execute(f"DELETE FROM {table} WHERE {col}=?", (r["row_id"],))
                    continue
                data = json.loads(before)
                cols = [k for k in data.keys() if k != col]
                sets = ",".join(f"{k}=?" for k in cols)
                vals = [data[k] for k in cols]
                if sets:
                    db.execute(
                        f"UPDATE {table} SET {sets} WHERE {col}=?",
                        [*vals, r["row_id"]],
                    )
                else:
                    db.execute(
                        f"UPDATE {table} SET {col}={col} WHERE {col}=?", (r["row_id"],)
                    )
            db.execute(
                "UPDATE identity_migrations SET undone_at=? WHERE id=?",
                (time.time(), migration_id),
            )
            self.bump(db)
            return {"ok": True, "migration_id": migration_id}


    def permanent_stats(self, sid):
        """Active vs archived permanent memories, for diagnostics."""
        with self.connect() as db:
            row = db.execute(
                "SELECT sum(CASE WHEN active=1 AND cold=0 THEN 1 ELSE 0 END) AS live, "
                "sum(CASE WHEN active=0 OR cold=1 THEN 1 ELSE 0 END) AS archived "
                "FROM records WHERE sid IN (SELECT value FROM json_each(?))"
                " AND permanent=1 AND deleted=0",
                (dump(self.session_group_ids(sid) or [sid]),),
            ).fetchone()
        return {"live": row["live"] or 0, "archived": row["archived"] or 0}

    def sessions_by_age(self):
        """按「**最老活跃记录**的 start」升序返回会话 ✓（越老越先处理 ✓）

        2026-09-17 用户要求（方案 C ✓）：原来 `queue_compress_all` 用
        `sorted(sessions)` ✗ = **字母序** ⇒ 挑出来的 8 个跟"谁更需要压"无关 ✓
        换成这个 ⇒ 每次扫描都从**真正最陈旧**的会话开始 ✓
        """
        with self.connect() as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT sid FROM records WHERE active=1 AND deleted=0 "
                    "GROUP BY sid ORDER BY min(COALESCE(start, created)) ASC, sid"
                )
            ]

    def prune_jobs(self, keep_days=7, keep_min=50):
        """清掉过期的历史任务 ✓（工作台"工作明细"不再**无限增长** ✓ 方案 A ✓）

        只删**历史记录** ✗ 不动任何业务数据 ✓✓
        · `queued` / `running` 的**一律不碰** ✓（正在跑的绝不能删 ✓）
        · 至少保留最近 `keep_min` 条 ✓（免得列表被清空 ✓）
        · 顺带清掉孤儿 job_items ✓
        """
        cutoff = time.time() - max(1, int(keep_days)) * 86400
        keep = max(1, int(keep_min))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "DELETE FROM jobs WHERE state NOT IN ('queued','running') "
                "AND id NOT IN (SELECT id FROM jobs ORDER BY updated DESC LIMIT ?)",
                (keep,),
            )
            n = db.execute(
                "DELETE FROM jobs WHERE state NOT IN ('queued','running') AND updated < ?",
                (cutoff,),
            ).rowcount
            db.execute(
                "DELETE FROM job_items WHERE job_id NOT IN (SELECT id FROM jobs)"
            )
            db.commit()
        return int(n or 0)

    def sessions_by_audit_age(self, limit, recheck_seconds=0, reserve_buckets=1, bucket_sids=()):
        """Sessions with audit-eligible facts, most stale first.

        `reserve_buckets` ✓：给「**无归属的桶**」（`legacy:global` / `legacy:unscoped`）
        **预留**至多这么多名额 ✓ 让它们有机会被审计归类 ✓（方案 A ✓ 2026-09-17 用户要求 ✓）

        ⚠️ **安全约束（关键 ✓）**：迁移导入的桶可能有**几千条**事实 ✗
        如果简单地"永远排最前" ⇒ **普通会话会被饿死** ✗✓
        （引擎里本来就写着 "a big imported backlog cannot keep the queue permanently busy" ✓）
        所以这里只**限量预留** ✓ 其余名额**照旧**按陈旧度给普通会话 ✓
        桶一条都没有时 ⇒ 返回值与改动前**完全一致** ✓（零行为变化 ✓）
        """
        where = ["deleted=0", "merge_pending=0"]
        args = []
        if recheck_seconds > 0:
            where.append("(audited=0 OR audited < ?)")
            args.append(time.time() - recheck_seconds)
        clause = " AND ".join(where)
        limit = max(1, int(limit))
        with self.connect() as db:
            normal = [
                row[0]
                for row in db.execute(
                    "SELECT sid FROM facts WHERE " + clause + " GROUP BY sid "
                    "ORDER BY min(audited) ASC, sid LIMIT ?",
                    [*args, limit],
                )
            ]
            reserved = []
            if reserve_buckets and bucket_sids:
                marks = ",".join("?" * len(bucket_sids))
                reserved = [
                    row[0]
                    for row in db.execute(
                        "SELECT sid FROM facts WHERE " + clause + " AND sid IN (%s) "
                        "GROUP BY sid ORDER BY min(audited) ASC, sid LIMIT ?" % marks,
                        [*args, *bucket_sids, max(1, int(reserve_buckets))],
                    )
                ]
        out = []
        for sid in [*reserved, *normal]:
            if sid not in out:
                out.append(sid)
        return out[:limit]

    def sessions_with_permanents(self, min_count=2):
        """有常驻记忆的会话列表 ✓

        `min_count=2`（默认）⇒ 只给"同会话里**多于 1 条**"的 ⇒ 给**合并相似**用 ✓
          （合并至少要有两条才有意义 ✓）
        `min_count=1` ⇒ 只要有一条常驻就返回 ⇒ 给**整理（tidy）**用 ✓
          ★ 2026-09-27（用户实测）：`queue_tidy_all` 之前复用默认值 ✗
            ⇒ 每个会话只有 1 条常驻时 ⇒ 列表空 ⇒ **点了"整理永久记忆"什么都没发生** ✗
            （任务列表里既不出现"处理中"也不出现结果 ✓ 因为压根没入队 ✗）
        """
        with self.connect() as db:
            return [
                row[0]
                for row in db.execute(
                    "SELECT sid FROM records WHERE permanent=1 AND deleted=0 "
                    "AND active=1 GROUP BY sid HAVING count(*)>=?",
                    (max(1, int(min_count)),),
                )
            ]

    def merge_records(self, target_id, source_ids, content, reason):
        """Fold similar permanent memories into the newest one; originals stay."""
        ids = list(dict.fromkeys(source_ids))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = {}
            for record_id in ids:
                row = db.execute(
                    "SELECT * FROM records WHERE id=? AND deleted=0", (record_id,)
                ).fetchone()
                if not row or not row["permanent"]:
                    raise ValueError("invalid merge source")
                rows[record_id] = row
            if target_id not in rows:
                raise ValueError("invalid merge target")
            sid = rows[target_id]["sid"]
            if any(row["sid"] != sid for row in rows.values()):
                raise ValueError("cross-session merge is forbidden")
            for record_id, row in rows.items():
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('record',?,?,?,?)",
                    (record_id, dump(dict(row)), reason, time.time()),
                )
            # Summary is what the model sees; content keeps the archive text.
            db.execute(
                "UPDATE records SET summary=?,search_body=?,"
                "revision=revision+1 WHERE id=?",
                (content, search_body_of(content), target_id),
            )
            folded_at = time.time()
            for record_id in ids:
                if record_id == target_id:
                    continue
                db.execute(
                    "UPDATE records SET active=0,cold=1,archived_at=?,"
                    "revision=revision+1 WHERE id=?",
                    (folded_at, record_id),
                )
                db.execute("DELETE FROM vectors WHERE id=?", (record_id,))
            self.bump(db)
        return {"target": target_id, "folded": len(ids)}

    def edit(self, kind, target, revision, patch, reason):
        table = "records" if kind == "record" else "facts"
        allowed = (
            {"summary", "active", "deleted", "category", "importance", "locked"}
            if kind == "record"
            else {
                "content",
                "category",
                "subject",
                "reason",
                "scenario",
                "tags",
                "relations",
                # ★ 2026-09-29（用户实测）：事实体检页「重要度 ±1」打的正是这个字段 ✗
                #   以前 facts 白名单漏了它 ⇒ /edit 必然 422 "invalid editable fields" ✗
                #   同函数的 record 白名单早就允许 importance ✓ 两边对齐 ✓
                "importance",
                # ★ 2026-12-09（用户实测：画像里改什么都保存不了）：
                #   v2.22.25 给 Fact 加了 common_scope，WebUI 表单**每次都会提交它** ✗
                #   而这里没同步 ⇒ 任何一次"保存修改"都 ValueError("invalid editable fields") ✗
                #   ⇒ 前端只看到通用 422 文案，用户完全不知道为什么 ✗
                #   契约（contracts.Edit）与工具描述早就把它算作可编辑字段 ✓ 这里补齐 ✓
                "common_scope",
                "deleted",
            }
        )
        if not patch or not set(patch) <= allowed:
            raise ValueError("invalid editable fields")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                f"SELECT * FROM {table} WHERE id=?", (target,)
            ).fetchone()
            if not old:
                raise Conflict("record changed; reload before saving")
            # ★ 2026-09-29（用户实测）：**纯删除 / force 覆盖**走的是「跳过版本比对」✓
            #   契约：调用方（main.edit_skip_revision）把 revision 置为 None 表示跳过 ✓
            #   以前这里写 `old["revision"] != revision` ⇒ None 永远不相等 ✗
            #   ⇒ 前端「确认删除」「以我的版本覆盖」**必然 409** ✗（用户：「删不掉」✗）
            #   同仓库的 names 路径（storage.py:1184）本来就是 `revision is not None and ...` ✓
            if revision is not None and old["revision"] != revision:
                raise Conflict("record changed; reload before saving")
            # v2.18.66：撤回后**还原**必须可行 ✗ —— 以前这里写死 `AND deleted=0` ✗
            # ⇒ 已删除/已撤回的那条永远查不到 ⇒ 走「还原」必然 Conflict ✗（真跑踩到 ✓）
            # 安全边界保留：patch 里没有明确的 `deleted: False` 时，仍不许改已删除的条目 ✓
            if old["deleted"] and patch.get("deleted") is not False:
                raise Conflict("already deleted; restore it first")
            if kind == "record" and "active" in patch and not old["permanent"]:
                raise ValueError(
                    "only permanent memories can leave/rejoin context manually"
                )
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES (?,?,?,?,?)",
                (kind, target, dump(dict(old)), reason, time.time()),
            )
            updates = dict(patch)
            if kind == "fact":
                # 常识作用域只对 common 有意义（与 _add_fact 同一套口径）：
                #   · 改到非 common ⇒ 清空，避免留下"fact + world"这种脏组合 ✓
                #   · 改成 common 但没给/给空 ⇒ 按 world 落库（面板下拉框才有确定值）✓
                category = str(updates.get("category", old["category"]) or "")
                if category != "common":
                    updates["common_scope"] = ""
                else:
                    scope = str(
                        updates.get("common_scope", old["common_scope"]) or ""
                    )
                    updates["common_scope"] = "field" if scope == "field" else "world"
                # v2.25.0：人工/工具改字段也走统一规范化（不会被超长并集写爆）
                if "tags" in updates:
                    updates["tags"] = hygiene.normalize_tags(updates["tags"])
                if "relations" in updates:
                    updates["relations"] = hygiene.normalize_relations(
                        updates["relations"]
                    )
            if kind == "record" and "summary" in updates:
                # 摘要改了，索引体必须跟着改：否则 FTS 里留的还是旧文字，
                # 这条记录既不会出现在命中集里、又不满足 search_body='' 的兜底条件
                # → 之后词面检索会静默漏掉它（直到下次启动回填）。
                updates["search_body"] = search_body_of(updates["summary"])
            if kind == "record" and "active" in patch:
                # Forget means "keep the archive but stop surfacing it"; restore revives it.
                if patch["active"]:
                    updates.update(cold=0, archived_at=0.0)
                else:
                    updates.update(cold=1, archived_at=time.time())
            values = [
                dump(v) if isinstance(v, list) else v for v in updates.values()
            ]
            db.execute(
                f"UPDATE {table} SET {','.join(k + '=?' for k in updates)},revision=revision+1 WHERE id=?",
                (*values, target),
            )
            if kind == "fact":
                db.execute("UPDATE facts SET fingerprint=? WHERE id=?", (uid(), target))
            else:
                db.execute("DELETE FROM vectors WHERE id=?", (target,))
                if patch.get("deleted"):
                    self._orphan_facts(db, target)
            self.bump(db)

    def restore(self, kind, target, version_id, revision):
        """Roll a record/fact back to a stored snapshot (itself versioned)."""
        table = "records" if kind == "record" else "facts"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute(
                f"SELECT * FROM {table} WHERE id=?", (target,)
            ).fetchone()
            if not current or current["revision"] != revision:
                raise Conflict("target changed; reload before restoring")
            snapshot = db.execute(
                "SELECT snapshot FROM versions WHERE id=? AND kind=? AND target=?",
                (version_id, kind, target),
            ).fetchone()
            if not snapshot:
                raise ValueError("version not found")
            data = json.loads(snapshot["snapshot"])
            columns = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
            updates = {
                k: v
                for k, v in data.items()
                if k in columns and k not in ("id", "revision")
            }
            if not updates:
                raise ValueError("nothing to restore")
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES (?,?,?,?,?)",
                (kind, target, dump(dict(current)), "恢复前存档", time.time()),
            )
            if kind == "record" and "summary" in updates:
                # 恢复的是旧快照，索引体必须按恢复后的摘要重算，
                # 否则 FTS 外部内容表会因"与索引时不一致"报错
                updates["search_body"] = search_body_of(updates["summary"])
            values = [dump(v) if isinstance(v, (list, dict)) else v for v in updates.values()]
            db.execute(
                f"UPDATE {table} SET {','.join(k + '=?' for k in updates)},"
                "revision=revision+1 WHERE id=?",
                (*values, target),
            )
            if kind == "fact":
                db.execute(
                    "UPDATE facts SET fingerprint=?,merge_pending=0 WHERE id=?",
                    (uid(), target),
                )
            else:
                db.execute("DELETE FROM vectors WHERE id=?", (target,))
            self.bump(db)
            return {"kind": kind, "target": target, "restored_from": version_id}

    def profile(
        self, entity_id, summary_count=3, sid="", global_scope=True,
        hide_pending=False, category_limit=0,
    ):
        """Aggregated view of one entity: names, facts by category, relations, stats.

        ``category_limit`` 只用于 Bot 工具：每类最多取前 N 条，避免一个
        500 条画像的人把整份数据搬进合并检查。Web 面板默认 0 = 全部。
        """
        rows = self.entities(ids=[entity_id], limit=1)
        if not rows:
            return None
        entity = rows[0]
        group_ids = self.identity_group_ids(entity_id)
        where, args = ["deleted=0", "subject IN (SELECT value FROM json_each(?))"], [dump(group_ids)]
        if hide_pending:
            where.append("merge_pending=0")
        if not global_scope and sid:
            where.append("sid IN (SELECT value FROM json_each(?))")
            args.append(dump(self.session_group_ids(sid) or [sid]))
        with self.connect() as db:
            facts = [
                self.row(r)
                for r in db.execute(
                    "SELECT * FROM facts WHERE " + " AND ".join(where)
                    + " ORDER BY importance DESC,audited DESC,id",
                    args,
                )
            ]
            relations = []
            group_set = set(group_ids)
            for fact in facts:
                for rel in fact["relations"]:
                    if rel.get("subject") in group_set or rel.get("object") in group_set:
                        relations.append({**rel, "fact_id": fact["id"]})
            sessions = {
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT sid FROM facts WHERE "
                    + " AND ".join(where),
                    args,
                )
            }
            last_active = db.execute(
                "SELECT max(start) FROM records WHERE deleted=0 AND EXISTS "
                "(SELECT 1 FROM json_each(records.users) WHERE value IN "
                "(SELECT value FROM json_each(?)))",
                (dump(group_ids),),
            ).fetchone()[0]
        groups = {}
        for fact in facts:
            groups.setdefault(fact["category"], []).append(fact)
        if category_limit and int(category_limit) > 0:
            limit = int(category_limit)
            groups = {
                category: rows[:limit] for category, rows in groups.items()
            }
        summary = [f["content"] for f in facts[:summary_count]]
        return {
            "entity": {
                "id": entity["id"],
                "kind": entity["kind"],
                "name": entity["name"],
                "revision": entity["revision"],
                "lookup_id": entity.get("lookup_id", ""),
                "label": entity.get("label", ""),
                "aliases": list(
                    dict.fromkeys(
                        h["name"] for h in entity["history"] if h["name"] != entity["name"]
                    )
                )[:10],
                "history": entity["history"][:20],
                "linked_accounts": [x for x in group_ids if x != entity_id]
                if entity.get("kind") == "user" else [],
                "linked_sessions": [x for x in group_ids if x != entity_id]
                if entity.get("kind") == "session" else [],
            },
            "summary": summary,
            "categories": groups,
            "relations": relations,
            "stats": {
                "facts": len(facts),
                "relations": len(relations),
                "sessions": len(sessions),
                "last_active": last_active or 0,
            },
        }

    @staticmethod
    def _orphan_facts(db, record_id):
        """Derived facts with no remaining live evidence must not be recalled."""
        for fact in db.execute(
            """SELECT * FROM facts WHERE deleted=0
              AND EXISTS(SELECT 1 FROM json_each(facts.sources) WHERE value=?)
              AND NOT EXISTS(SELECT 1 FROM records,json_each(facts.sources) src
                             WHERE records.id=src.value AND records.deleted=0)""",
            (record_id,),
        ).fetchall():
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created) "
                "VALUES ('fact',?,?,?,?)",
                (fact["id"], dump(dict(fact)), "source deleted", time.time()),
            )
            db.execute(
                "UPDATE facts SET deleted=1,revision=revision+1 WHERE id=?",
                (fact["id"],),
            )

    def _drop_media_only(self, items, include_tools=False):
        """v2.18.12：把"只有引用壳/媒体、没有实质文字"的记录也滤掉 ✓

        `category="media"` 只管**新写入**的记录 ✗ 这里兜住两件事：
        ① **存量**记录（升级前就存进去的贴纸/图片描述 ✓ 日志实测过 ✓）
        ② 套着 `[Reply …]` / `↩N` 壳的媒体 ✓（旧判定漏掉的正是这种 ✓）

        v2.18.19 追加：**工具步**默认也滤掉 ✓
        工具步对**主模型**是过程噪声 ✗（bot 主被动召回 + 查档案都搜不到 ✓）
        但**压缩侧不排除** ✓（转 `[工具调用]` 占位 ✓）⇒ 所以只在这条**召回**路上过滤 ✓
        前端的"显示工具步"开关会以 `include_tools=True` 调进来 ✓
        """
        from .retrieval import is_tool_step, media_only

        names = self.known_names()
        return [
            r
            for r in items
            if (include_tools or not is_tool_step(r))
            and not media_only(str(r.get("content") or ""), names)
        ]

    def known_names(self, ttl=60):
        """已知成员名（**缓存 60 秒** ✗ 不加缓存的话每次检索都要查库 ✓ 那才是真拖慢 ✓）

        v2.18.14：`@X` 里 X 是不是"已知的 at"靠它判 ✓
        缓存过期最多让**新成员**的 at 被当成正文 ✓（安全方向 ✓ 无害 ✓）
        """
        now = time.time()
        cache = getattr(self, "_names_cache", None)
        if cache and now - cache[0] < ttl:
            return cache[1]
        with self.connect() as db:
            names = {
                str(r[0]) for r in db.execute("SELECT name FROM entities WHERE name<>''")
            }
        self._names_cache = (now, names)
        return names

    def _rerank(self, out, lexical, want, offset):
        """把"查询词同段出现"的行顶上来 ✓（**只重排，不增删** ✓ 结果条数不变 ✓）

        · 只处理第一页（offset=0 ✓）—— 带 offset 时重排会让翻页语义错乱 ✗
        · 同分时用**确定性**决胜：邻近 → 重要度 → 新近 → id（不再"随机" ✓）
        · 绝不过滤任何行 ✗ ⇒ 不会让召回变少 ✓
        """
        try:
            if offset or not lexical:
                return out
            items = out.get("items") or []
            if len(items) < 2:
                return out
            from .retrieval import score_tokens as _st

            toks = _st(lexical)
            if len(toks) < 2:
                return out          # 单词查询没有"同现"可言 ⇒ 原样返回 ✓

            # ★ 关键：**没有任何一条"同现" ⇒ 原样返回** ✓✓
            #   因为既有排序里还带着 prefer_sid（同分让常驻优先 ✓）、
            #   tier、翻页等语义 ✗ —— 那些都是**判据守着**的契约 ✓
            #   一动手就可能把它们弄坏 ✗（实测：prefer_sid 与翻页两条判据当场报红 ✓）
            bonus = []
            for it in items:
                txt = "%s %s" % (it.get("summary") or "", it.get("content") or "")
                bonus.append(proximity_bonus(txt, toks))
            if not any(bonus):
                return out

            # 有同现 ⇒ 只把"同现"的行上提 ✓
            #   用**稳定排序** ✓（sorted 天然稳定 ✓）⇒ 其余行的相对顺序**分毫不动** ✓
            order = sorted(range(len(items)), key=lambda i: (-bonus[i], i))
            out["items"] = [items[i] for i in order][:want]
            out["reranked"] = True
        except Exception:
            pass            # 重排只是优化 ✓ 失败就退回原顺序 ✓ 绝不影响检索 ✓
        return out

    def folded_covered_ids(self, rows):
        """挑出「已被**本轮也会召回的**活跃祖先在时间跨度上覆盖」的折叠行 id ✓

        判定要点（2026-09-26 用户纠正后定稿 ✓）：
          · 只判 active=0 的折叠行 ✓（未压缩原文 / 孤儿折叠行不动 ✓）
          · **祖先必须也在 rows 里** ⇒ 才跳过 ✓
            为什么：摘要代表它才不会丢内容 ✓；若摘要本轮**不在结果里** ✗，
            跳过就等于把**唯一命中的那条**筛掉 ✗（实测反例：问「肾上腺素笔是什么牌子」，
            原文词面命中 ✓ 而父摘要写的是「讲了健康和应对措施」⇒ 根本不命中 ✗）
          · 想读原文细节：召回行带序号 ⇒ 模型可 `expand=[序号]` 展开 ✓（通道仍在 ✓）
        """
        present = {str(r.get("id") or "") for r in rows or []}
        out = []
        with self.connect() as db:
            for r in rows or []:
                if int(r.get("active") or 0) or int(r.get("deleted") or 0):
                    continue
                hit = db.execute(
                    "SELECT id FROM records WHERE sid=? AND active=1 AND deleted=0"
                    " AND level>? AND start<=? AND end>=? LIMIT 1",
                    (r.get("sid"), r.get("level", 0),
                     r.get("start", 0), r.get("end", 0)),
                ).fetchone()
                if hit and str(hit[0]) in present:      # ★ 祖先也在本轮结果里 ✓
                    out.append(str(r.get("id") or ""))
        return out

    def search(
        self,
        sid="",
        keyword="",
        include_tools=False,
        level=None,
        start=None,
        end=None,
        offset=0,
        limit=30,
        subject="",
        scope="session",
        users=(),
        active=False,
        vector=None,
        model="",
        lexical="",
        expand=None,
        exclude_sid="",
        exclude_ids=(),
        prefer_sid="",
        prefer_users=(),
        cold_after_days=0,
        include_cold=False,
        strict_session=False,
        skip_media=True,
    ):
        clauses, args = ["deleted=0"], []
        sid_group = self.session_group_ids(sid) if sid else []
        users_expanded = self.expand_users(users)
        exclude_sids = (
            self.session_group_ids(exclude_sid) if exclude_sid else []
        )
        subject_group = self.identity_group_ids(subject) if subject else []
        prefer_sid_group = (
            self.session_group_ids(prefer_sid) if prefer_sid else []
        )
        prefer_users_expanded = self.expand_users(prefer_users)
        if skip_media:
            # v2.18.9：只有表情/图片的消息默认不进召回 ✗（纯占上下文 ✓）
            # 数据仍在库里 ✓ 关掉开关即可召回 ✓
            clauses.append("category != 'media'")
        if not include_cold:
            clauses.append("cold=0")
            if cold_after_days:
                # Archives fade out of search after the configured storage age.
                clauses.append(
                    "NOT (active=0 AND archived_at>0 AND archived_at<=?)"
                )
                args.append(time.time() - cold_after_days * 86400)
        if exclude_ids:
            clauses.append("id NOT IN (SELECT value FROM json_each(?))")
            args.append(dump(list(exclude_ids)))
        if exclude_sids:
            clauses.append("sid NOT IN (SELECT value FROM json_each(?))")
            args.append(dump(exclude_sids))
        if strict_session and sid:
            # Admin browsing: show exactly this session, not the global recall view.
            clauses.append("sid=?")
            args.append(sid)
        elif scope == "session":
            clauses.append(
                "(sid IN (SELECT value FROM json_each(?)) OR visibility='global' OR (visibility='user' AND EXISTS (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?)))) )"
            )
            args.extend([dump(sid_group or [sid]), dump(users_expanded)])
        elif scope == "linked":
            clauses.append(
                "(sid IN (SELECT value FROM json_each(?)) OR visibility='global' OR EXISTS (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?))))"
            )
            args.extend([dump(sid_group or [sid]), dump(users_expanded)])
        if keyword:
            # 两侧都做空白归一：库里存着「翅 膀」时，用「翅膀」也要搜得到（反之亦然）
            clauses.append("""(instr(lower(squeeze(summary)),lower(squeeze(?)))>0 OR EXISTS
              (SELECT 1 FROM entity_names n WHERE
              instr(lower(squeeze(n.name)),lower(squeeze(?)))>0
              AND (n.entity_id=records.sid OR n.entity_id IN (SELECT value FROM json_each(records.users)))))""")
            args.extend([keyword, keyword])
        if level is not None:
            clauses.append("level=?")
            args.append(level)
        if start is not None:
            clauses.append("end>=?")
            args.append(start)
        if end is not None:
            clauses.append("start<=?")
            args.append(end)
        if active:
            clauses.append("active=1")
        if subject:
            clauses.append(
                "EXISTS (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?)))"
            )
            args.append(dump(subject_group or [subject]))
        tier_sql, tier_args = "", []
        if prefer_sid or prefer_users:
            # Session affinity only reorders; the recall scope stays untouched.
            tier_sql = (
                "CASE WHEN sid IN (SELECT value FROM json_each(?)) THEN 0 WHEN EXISTS(SELECT 1 FROM json_each(records.users) "
                "WHERE value IN (SELECT value FROM json_each(?))) THEN 1 "
                "WHEN visibility='global' THEN 2 ELSE 3 END, "
            )
            tier_args = [
                dump(prefer_sid_group or [prefer_sid]),
                dump(prefer_users_expanded or list(prefer_users)),
            ]
        with self.connect() as db:
            # ★ 2026-09-20 观测：记录本轮**走哪条取数分支**（纯日志 ✓ 不影响逻辑）
            logger.debug("[recall] 分支=%s lexical=%r vector=%s fts_state=%s",
                         "lexical" if (lexical and not vector) else ("vector" if vector else "none"),
                         (lexical or "")[:40], bool(vector), self._fts_state)
            from .retrieval import squeeze

            db.create_function("squeeze", 1, squeeze)
            if lexical and not vector:
                from .retrieval import query_tokens

                # 打分整段下推到 SQL：与逐行 Python 打分口径完全一致
                # （score = Σ 命中词元的长度），但全程在 C 层跑——
                # 此前 relevance() 每行都要重切一次查询词元，是秒级开销的来源。
                # 词元不再截断：原来 [:24] 会让长消息静默少召回。
                # v2.18 第5项：查询词过一层"库里已有线索"的扩展（实体别名 + 已核实关系客体）
                #   门控：**只在该查询词元很少时**启动（这正是召回变窄的场景）✗
                #   扩展词全部有库内出处 ✓ 只**补**词元、不改打分口径 ✓
                _expand_on = getattr(self, "_expand_enabled", True) if expand is None else bool(expand)
                if _expand_on:
                    base_tokens = query_tokens(lexical)
                    if 0 < len(base_tokens) <= 3:
                        # 扩展是**增益**，绝不能拖垮召回 ✗ —— 任何异常都退回不扩（实测过空串 relations 会抛错）
                        try:
                            extra = self.expand_query(lexical)
                        except Exception:
                            extra = []
                        if extra:
                            lexical = lexical + " " + " ".join(extra)
                # ★ 2026-09-19（判据抓到的真 bug）：原来**同一个 tokens 喂三处** ✗
                #   → 过滤（要"能查到"= 索引超集 ✓）、打分（要"排序准"= 词级 ✓）、FTS 预筛
                #   ⇒ 拆开 ✓：**过滤/FTS 继续按字** ✓（保住不漏召回 ✓）、
                #     **打分改用词级** ✓（治「761 命中挑不出答案」✓）
                from .retrieval import score_tokens as _score_tokens

                filt_tokens = query_tokens(lexical)          # 过滤：按字（超集 ✓ 不动）
                score_toks = _score_tokens(lexical)          # 打分：词级 ✓
                clauses.append("(%s)>0" % _lexical_sql("lower(summary)", filt_tokens))
                # 排序用词级表达式（下面 ORDER BY 引用 lex_sql 时用这个 ✓）
                lexical_sql = _lexical_sql("lower(summary)", score_toks)
                hits = self._fts_hits(filt_tokens)
                if hits is not None:
                    # 先用 FTS 索引取候选（命中太宽返回 None → 退回全表）。
                    # 这里**只能**是纯 rowid 约束：一旦写成
                    # ``(search_body='' OR rowid IN …)``，SQLite 就会放弃 rowid
                    # 索引、退化成全表扫描 → 索引白建（实测 0.3ms → 18ms）。
                    # 「还没进索引的行」由 _fts_hits 直接并进候选列表（见那里）。
                    clauses.append(
                        "rowid IN (SELECT value FROM json_each(?))"
                    )
                    args.append(dump(hits))
            # 归档也参与召回时，同分让常驻的排在前面：
            # 旧原文和新摘要词面打平时，先给模型看「还在上下文里」的那条。
            active_tier = "" if active else "CASE WHEN active=1 THEN 0 ELSE 1 END,"
            where = " AND ".join(clauses)
            total = db.execute(
                "SELECT count(*) FROM records WHERE " + where, args
            ).fetchone()[0]
            # ★ 2026-09-19：**取宽一点**，好让重排有挑选余地 ✓
            #   只在第一页做（offset=0 ✓）—— 带 offset 时重排会让"翻页"语义错乱 ✗
            _want = max(1, int(limit))
            # ⚠️ 取宽会改变"先排除已见、再翻页"的既有语义 ✗（判据当场报红 ✓）
            #   ⇒ **只在纯检索（无 offset / 无 exclude_ids）时取宽** ✓
            #     那正是"第一页、按相关性"的典型场景 ✓ 重排最有意义 ✓
            _pure = not (offset or exclude_ids or exclude_sid)
            _wide = max(_want, min(_want * 3, 200)) if (lexical and _pure) else _want
            limit = _wide
            if vector and lexical:
                return {
                    "total": total,
                    "items": (
                        self._drop_media_only(self._fused_rows(
                        db,
                        where,
                        args,
                        tier_sql,
                        tier_args,
                        vector,
                        model,
                        lexical,
                        limit,
                        offset,
                        prefer_sid,
                        prefer_users,
                    ))
                        if skip_media
                        else self._fused_rows(
                        db,
                        where,
                        args,
                        tier_sql,
                        tier_args,
                        vector,
                        model,
                        lexical,
                        limit,
                        offset,
                        prefer_sid,
                        prefer_users,
                    )
                    ),
                }
            if vector:
                norm = math.sqrt(sum(x * x for x in vector))

                def cosine(raw):
                    other = json.loads(raw)
                    if len(other) != len(vector):
                        return -1.0
                    denom = norm * math.sqrt(sum(x * x for x in other))
                    return (
                        sum(x * y for x, y in zip(vector, other)) / denom
                        if denom
                        else -1.0
                    )

                db.create_function("similarity", 1, cosine)
                sql = f"""SELECT records.*,coalesce((SELECT similarity(vector) FROM vectors WHERE vectors.id=records.id
                  AND vectors.model=? AND vectors.revision=records.revision),-1) AS score FROM records WHERE {where}
                  ORDER BY {tier_sql}score DESC,end,id LIMIT ? OFFSET ?"""
                rows = db.execute(sql, [model, *args, *tier_args, limit, offset])
            else:
                rows = db.execute(
                    "SELECT * FROM records WHERE "
                    + where
                    + (
                        f" ORDER BY {tier_sql}{lexical_sql} DESC,{active_tier}end,id LIMIT ? OFFSET ?"
                        if lexical
                        else f" ORDER BY {tier_sql}end,id LIMIT ? OFFSET ?"
                    ),
                    [*args, *tier_args, limit, offset],
                )
            items = [self.row(r) for r in rows]
            if skip_media:
                # 兜住存量与"套了引用壳的媒体" ✓（开关关掉则照常返回 ✓）
                items = self._drop_media_only(items, include_tools)
            out = {"total": total, "items": items}
            return self._rerank(out, lexical, _want, offset)

    def _fused_rows(
        self, db, where, args, tier_sql, tier_args, vector, model,
        lexical, limit, offset, prefer_sid="", prefer_users=(),
    ):
        """词面 + 向量融合取页（只在两者同时可用时启用）。

        各取一路候选池 → 按本池最大值归一 → 0.3*词面 + 0.7*向量 → 重排取页。
        没有向量时不走这里，行为与以前完全一致。
        """
        import math

        db.create_function("lexical_score", 1, _lexical_scorer(lexical))
        norm = math.sqrt(sum(x * x for x in vector))

        def cosine(raw):
            other = json.loads(raw)
            if len(other) != len(vector):
                return -1.0
            denom = norm * math.sqrt(sum(x * x for x in other))
            return (
                sum(x * y for x, y in zip(vector, other)) / denom if denom else -1.0
            )

        db.create_function("similarity", 1, cosine)
        pool = max(30, (offset + limit) * 3)
        vec_sql = f"""SELECT records.*,
              coalesce((SELECT similarity(vector) FROM vectors WHERE vectors.id=records.id
                AND vectors.model=? AND vectors.revision=records.revision),-1) AS vscore,
              lexical_score(summary) AS lscore
            FROM records WHERE {where}
            ORDER BY {tier_sql}vscore DESC LIMIT ?"""
        lex_sql = f"""SELECT records.*,0 AS vscore, lexical_score(summary) AS lscore
            FROM records WHERE {where} AND lexical_score(summary)>0
            ORDER BY {tier_sql}lscore DESC LIMIT ?"""
        pool_rows = {}
        for row in db.execute(vec_sql, [model, *args, *tier_args, pool]):
            pool_rows[row["id"]] = self.row(row)
        for row in db.execute(lex_sql, [*args, *tier_args, pool]):
            item = self.row(row)
            if row["id"] in pool_rows:
                pool_rows[row["id"]]["lscore"] = max(
                    pool_rows[row["id"]]["lscore"], item["lscore"]
                )
            else:
                pool_rows[row["id"]] = item
        if not pool_rows:
            return []
        users = set(prefer_users or ())
        max_l = max((r["lscore"] for r in pool_rows.values()), default=0) or 1.0
        max_v = max((max(r["vscore"], 0.0) for r in pool_rows.values()), default=0) or 1.0
        for item in pool_rows.values():
            item["_fused"] = 0.3 * (item["lscore"] / max_l) + 0.7 * (
                max(item["vscore"], 0.0) / max_v
            )
            if tier_sql:
                # 会话亲和仍然优先，与旧路径保持一致
                if item["sid"] == prefer_sid:
                    item["_tier"] = 0
                elif users & set(item["users"]):
                    item["_tier"] = 1
                else:
                    item["_tier"] = 2 if item.get("visibility") == "global" else 3
        ordered = sorted(
            pool_rows.values(),
            key=lambda r: (r.get("_tier", 0), -r["_fused"], -r["end"], r["id"]),
        )
        page = ordered[offset : offset + limit]
        for item in page:
            item.pop("lscore", None)
            item.pop("vscore", None)
            item.pop("_fused", None)
            item.pop("_tier", None)
        return page

    def facts(
        self,
        sid="",
        subject="",
        category="",
        limit=100,
        offset=0,
        global_scope=False,
        users=(),
        include_shared=False,
        lexical="",
        exclude_ids=(),
        prefer_sid="",
        prefer_users=(),
        prefer_subjects=(),
        prefer_users_first=False,
        hide_pending=False,
        importance_first=False,
        min_score=0,
    ):
        where, args = ["deleted=0"], []
        sid_group = self.session_group_ids(sid) if sid else []
        users_expanded = self.expand_users(users)
        subject_group = self.identity_group_ids(subject) if subject else []
        prefer_sid_group = (
            self.session_group_ids(prefer_sid) if prefer_sid else []
        )
        prefer_users_expanded = self.expand_users(prefer_users)
        prefer_subject_group = []
        for value in prefer_subjects or ():
            prefer_subject_group.extend(self.identity_group_ids(value))
        if hide_pending:
            where.append("merge_pending=0")
        if exclude_ids:
            where.append("id NOT IN (SELECT value FROM json_each(?))")
            args.append(dump(list(exclude_ids)))
        if not global_scope:
            if include_shared:
                # Facts explicitly parked in the global bucket (cross-session
                # merges) are shared knowledge, so they are visible everywhere.
                where.append("""(sid IN (SELECT value FROM json_each(?)) OR sid='global' OR EXISTS (SELECT 1 FROM records,json_each(facts.sources) AS src WHERE records.id=src.value
                  AND records.deleted=0 AND (records.visibility='global' OR (records.visibility='user' AND EXISTS
                  (SELECT 1 FROM json_each(records.users) WHERE value IN (SELECT value FROM json_each(?)))))))""")
                args.extend([dump(sid_group or [sid]), dump(users_expanded)])
            else:
                where.append("sid IN (SELECT value FROM json_each(?))")
                args.append(dump(sid_group or [sid]))
        if subject:
            where.append("subject IN (SELECT value FROM json_each(?))")
            args.append(dump(subject_group or [subject]))
        if category:
            where.append("category=?")
            args.append(category)
        tier_parts, tier_args = [], []
        if prefer_sid or prefer_users:
            if prefer_users_first and prefer_users:
                # 当前参与者优先于“同一会话”：画像常驻要让正在聊天的人
                # 排在本会话的高重要度路人前面。
                tier_parts.append(
                    "CASE WHEN subject IN (SELECT value FROM json_each(?)) THEN 0 "
                    "WHEN sid IN (SELECT value FROM json_each(?)) THEN 1 ELSE 2 END"
                )
                tier_args += [
                    dump(prefer_users_expanded or list(prefer_users)),
                    dump(prefer_sid_group or [prefer_sid]),
                ]
            else:
                # Same session first, then facts about the current participants.
                tier_parts.append(
                    "CASE WHEN sid IN (SELECT value FROM json_each(?)) THEN 0 WHEN subject IN "
                    "(SELECT value FROM json_each(?)) THEN 1 ELSE 2 END"
                )
                tier_args += [
                    dump(prefer_sid_group or [prefer_sid]),
                    dump(prefer_users_expanded or list(prefer_users)),
                ]
        if prefer_subjects:
            # Then facts about entities named in the current message.
            tier_parts.append(
                "CASE WHEN subject IN (SELECT value FROM json_each(?)) THEN 0 ELSE 1 END"
            )
            tier_args.append(
                dump(list(dict.fromkeys(prefer_subject_group or list(prefer_subjects))))
            )
        tier_sql = (", ".join(tier_parts) + ", ") if tier_parts else ""
        with self.connect() as db:
            if lexical:
                from .retrieval import query_tokens

                # 同样下推到 SQL（含 min_score 门槛），全程 C 层
                tokens = query_tokens(lexical)
                fact_sql = _lexical_sql("lower(content)", tokens)
                # min_score 是「内容匹配」门槛：中文按 2 字切分，任一双字片段命中 = 2 分。
                # 默认只要求 >0；调用方（被动召回）用更高门槛挡掉「今天/喜欢」这类常见词。
                threshold = max(1, int(min_score or 0))
                where.append("(%s)>=%d" % (fact_sql, threshold))
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT * FROM facts WHERE "
                    + " AND ".join(where)
                    + (
                        f" ORDER BY {tier_sql}{fact_sql} DESC,"
                        f"{'importance DESC,created DESC,' if importance_first else 'audited,'}id LIMIT ? OFFSET ?"
                        if lexical
                        else f" ORDER BY {tier_sql}"
                        f"{'importance DESC,created DESC,' if importance_first else 'audited,'}id LIMIT ? OFFSET ?"
                    ),
                    [*args, *tier_args, limit, offset],
                )
            ]

    def related_facts(
        self, entity_id, tokens=(), exclude_subjects=(), limit=30,
        global_scope=True, sid="", users=(),
    ):
        """反查「与某实体有显式关系」的其他主体事实（只读，零模型）。

        用于被动召回的「相关人物」：正文里没有点名实体、但 relations 指向它的
        事实（如「阿远负责夜班巡逻」+ 阿远>同事>弗弗），普通词法召回捞不到。
        只返回 profile / relationship 两类，且谓词必须具体；跨主体是这里的本意，
        但事实本身仍按 subject 归组，不会被合并。
        """
        entity_id = str(entity_id or "").strip()
        group_ids = set(self.identity_group_ids(entity_id)) if entity_id else set()
        token_set = {
            str(value).strip()
            for value in (tokens or ())
            if str(value or "").strip()
        }
        for value in group_ids:
            token_set.add(value)
        if not entity_id or not token_set:
            return []
        where = [
            "f.deleted=0",
            "f.merge_pending=0",
            # json_valid 只做布尔判断，不解析；真正的解析在 Python 侧兜底。
            # 不能把 json_each(f.relations) 直接放 FROM：SQLite 可能先展开、
            # 再评估 json_valid，遇到脏数据直接 malformed JSON（实测）。
            "json_valid(f.relations)",
            "f.relations IS NOT NULL",
            "f.relations != ''",
            "json_valid(f.sources)",
            "f.category IN ('profile','relationship')",
        ]
        args = []
        if not global_scope:
            # 与 facts() 的 include_shared 口径一致：当前会话 + global +
            # 来源记录对当前用户可见的共享事实。否则 session/linked 的
            # 「相关人物」会绕过访问范围，把别的会话内容带进来。
            where.append(
                "(f.sid IN (SELECT value FROM json_each(?)) OR f.sid='global' OR EXISTS ("
                "SELECT 1 FROM records, json_each(f.sources) AS src "
                "WHERE records.id=src.value AND records.deleted=0 "
                "AND (records.visibility='global' OR (records.visibility='user' "
                "AND EXISTS (SELECT 1 FROM json_each(records.users) "
                "WHERE value IN (SELECT value FROM json_each(?)))))))"
            )
            args.extend([
                dump(self.session_group_ids(sid) or [str(sid or "")]),
                dump(self.expand_users(users or ())),
            ])
        if exclude_subjects:
            excluded = []
            for value in exclude_subjects:
                if value:
                    excluded.extend(self.identity_group_ids(str(value)))
            where.append("f.subject NOT IN (SELECT value FROM json_each(?))")
            args.append(dump(list(dict.fromkeys(excluded))))
        # 先用 instr 做廉价预筛（JSON 里确实可能出现这个 id/名字），
        # 再用 Python 精确比对 subject/object；instr 对脏 JSON 也不会抛错。
        matches = []
        for token in sorted(token_set):
            matches.append("instr(f.relations, ?) > 0")
            args.append(token)
        where.append("(" + " OR ".join(matches) + ")")
        sql = (
            "SELECT f.* FROM facts f WHERE "
            + " AND ".join(where)
            + " ORDER BY f.importance DESC, f.created DESC, f.id LIMIT ?"
        )
        args.append(max(1, int(limit or 30)))
        with self.connect() as db:
            rows = [self.row(r) for r in db.execute(sql, args)]
        out, seen = [], set()
        for row in rows:
            for relation in row.get("relations") or []:
                if not isinstance(relation, dict):
                    continue
                subject = str(relation.get("subject") or "").strip()
                obj = str(relation.get("object") or "").strip()
                predicate = str(relation.get("predicate") or "").strip()
                if not predicate:
                    continue
                if subject in token_set:
                    other = obj
                elif obj in token_set:
                    other = subject
                else:
                    continue
                if not other or other in group_ids:
                    continue
                if relation_issue({
                    "subject": subject,
                    "predicate": predicate,
                    "object": obj,
                }):
                    continue
                marker = (row["id"], other)
                if marker in seen:
                    continue
                seen.add(marker)
                out.append({**row, "_other": other, "_predicate": predicate})
        return out

    def audit_candidates(self, sid, limit=20, recheck_seconds=0):
        """Facts eligible for audit: never audited, or stale beyond the cooldown."""
        where = ["deleted=0", "merge_pending=0", "sid IN (SELECT value FROM json_each(?))"]
        args = [dump(self.session_group_ids(sid) or [sid])]
        if recheck_seconds > 0:
            where.append("(audited=0 OR audited < ?)")
            args.append(time.time() - recheck_seconds)
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT * FROM facts WHERE "
                    + " AND ".join(where)
                    + " ORDER BY audited,id LIMIT ?",
                    [*args, limit],
                )
            ]

    def backfill_speaker_ids(self, self_id):
        """存量升级的一次性回填：**只填能确定的** ✓

        ★ 2026-10-11：自我判据从"可见范围 users[0]"（错的 ✗）改成"真发言人 id"（对的 ✓）之后，
          老记录没有 speaker_id ⇒ 一律"未知" ⇒ 不会被误判为自我 ✓（**不错挡** ✓）
          但那样"机器人自语"也就挡不住了 ⇒ 这里把**能确定的**补上：
            `role='assistant'` 只可能是**机器人自己**说的话 ✓ ⇒ 填它 ✓
          用户说的那些**一律留空**（未知）⇒ 永远不会被挡 ✓ —— 宁可不挡，也绝不错挡 ✓
        """
        try:
            with self.connect() as db:
                cur = db.execute(
                    "UPDATE records SET speaker_id=? WHERE role='assistant'"
                    " AND (speaker_id IS NULL OR speaker_id='')",
                    (str(self_id),),
                )
                return getattr(cur, "rowcount", 0) or 0
        except Exception:
            return 0

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：回填发言人 ⇒ 注入里「谁说的」会变
        with self.connect() as db:
            self.bump(db)

    def get_state(self, key, default=""):
        """读字符串小状态（没有就返回 default ✓）"""
        try:
            with self.connect() as db:
                row = db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
            return row["value"] if row else default
        except Exception:
            return default

    def set_state(self, key, value):
        """写字符串小状态（UPSERT ✓）"""
        try:
            with self.connect() as db:
                db.execute(
                    "INSERT INTO state(key,value) VALUES(?,?)"
                    " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(key), str(value)),
                )
        except Exception:
            pass

    def covering_fact(self, sid, content, threshold=0.4, limit=800):
        """该内容是否已被某条事实覆盖（零模型）。

        用于永久记忆的「入闸」：能被事实覆盖的信息没必要再占一个每轮常驻的席位。

        ★ 2026-10-10 真实实测优化（2000 条事实 · micro-profile）
          · 更早：`LIMIT 400` **无 ORDER BY** ⇒ 取哪 400 条由 SQLite 定 ⇒ 判据不确定
          · 中间：`LIMIT 1500` + ORDER BY + 额外 `count(*)` ⇒ 单次 64ms、GIL 卡事件循环 83ms
          · 现在：① `ORDER BY importance DESC, created DESC, id` ⇒ **完全确定**（并列也不飘）
                  ② 只取 `id, content` 两列 ⇒ 省掉建 800 个 ~20 字段 dict
                  ③ `LIMIT want+1` 探截断 ⇒ 省掉那次全表 `count(*)`（实测 ~17ms）
                  ④ 相似度前加**可证等价**的前筛（见下）
                  ⑤ 命中后只补查 1 行完整记录
          ⇒ 实测：单次 → ~20ms；事件循环最大漂移 83ms → ~7ms
        """
        from .retrieval import similarity

        text = str(content or "").strip()
        if len(text) < 4:
            return None
        want = max(1, int(limit or 800))
        with self.connect() as db:
            rows = [
                {"id": r["id"], "content": r["content"]}
                for r in db.execute(
                    "SELECT id, content FROM facts WHERE deleted=0 AND merge_pending=0"
                    " AND (sid IN (SELECT value FROM json_each(?)) OR sid='global')"
                    " ORDER BY importance DESC, created DESC, id LIMIT ?",
                    (dump(self.session_group_ids(sid) or [sid]), want + 1),
                )
            ]
        truncated = len(rows) > want
        if truncated:
            rows = rows[:want]
            logger.info(
                "覆盖判定候选已截断（只比对重要度最高的前 %d 条）⇒ 可能放过重复；"
                "需要时调大 cover_check_limit", want,
            )
        best_id, score = None, 0.0
        # 前筛：**可证等价**（不是近似）。similarity 是 bigram containment，
        # overlap < min_overlap(=3) 直接返回 0.0 ⇒ 两串若连 3 个共同字符都没有，
        # 就不可能有 ≥3 个共同 bigram ⇒ 分数必为 0 ⇒ 跳过它们不改变任何结果。
        text_chars = set(text)
        for row in rows:
            body = row["content"] or ""
            if len(text_chars & set(body)) < 3:
                continue
            current = similarity(text, body, min_overlap=3)
            if current > score:
                best_id, score = row["id"], current
        if best_id and score >= threshold:
            with self.connect() as db:
                full = db.execute("SELECT * FROM facts WHERE id=?", (best_id,)).fetchone()
            return {"fact": self.row(full) if full else {"id": best_id}, "score": round(score, 3)}
        return None

    def tidy_candidates(
        self, sid, days=14, limit=50, ids=None, all_sessions=False,
        include_locked=False,
    ):
        """按「保留度」从低到高挑永久记忆整理候选（零模型）。

        保留度 = 重要度 0.35 + 访问衰减 0.25 + 创建衰减 0.1 + 访问加成 ≤0.3，
        再给 rule 类一个保底加成——它不是不能被整理，只是不会被优先挑中。
        ``all_sessions`` 用于全局范围下选**全局最低**，避免各会话各自挑本地最低。
        """
        now = time.time()
        cutoff = now - max(0, int(days)) * 86400
        # 锁定条目：自动模式完全排除（连类别/重要度都不改）；人工模式才允许
        locked_clause = "" if include_locked else " AND locked=0"
        with self.connect() as db:
            if all_sessions:
                rows = [
                    self.row(r)
                    for r in db.execute(
                        # ★ 锁定的永久记忆不参与**自动**整理（人工"重新提取事实"传 True ✓）
                        "SELECT * FROM records WHERE permanent=1 AND deleted=0"
                        " AND active=1 AND cold=0" + locked_clause
                    )
                ]
            else:
                rows = [
                    self.row(r)
                    for r in db.execute(
                        "SELECT * FROM records WHERE sid IN (SELECT value FROM json_each(?))"
                        " AND permanent=1 AND deleted=0 AND active=1 AND cold=0"
                        + locked_clause,
                        (dump(self.session_group_ids(sid) or [sid]),),
                    )
                ]
        if ids:
            # v2.18.19：只整理**指定的这几条** ✓（前端"重新提取事实"按钮 / bot 指定 ✓）
            keep = {str(i) for i in ids if i}
            rows = [r for r in rows if str(r.get("id")) in keep]
        fresh = []
        for row in rows:
            if row.get("tidy_at") and row["tidy_at"] > cutoff:
                continue
            score = (
                (row.get("importance") or 5) / 10 * 0.35
                + 0.5 ** ((now - (row.get("last_accessed") or row.get("start") or now)) / 86400 / 30) * 0.25
                + 0.5 ** ((now - (row.get("start") or now)) / 86400 / 90) * 0.1
                + min((row.get("access_count") or 0) * 0.05, 0.3)
            )
            if str(row.get("category") or "") == "rule":
                score += 0.5
            row["_score"] = round(score, 4)
            fresh.append(row)
        fresh.sort(key=lambda r: (r["_score"], r["id"]))
        return fresh[:limit]

    def touch_accessed(self, ids):
        """记一次「被召回/被注入了」，供保留度评分使用。"""
        ids = [value for value in dict.fromkeys(ids or []) if value]
        if not ids:
            return
        marks = ",".join("?" * len(ids))
        with self.connect() as db:
            db.execute(
                f"UPDATE records SET access_count=access_count+1, last_accessed=?"
                f" WHERE id IN ({marks})",
                [time.time(), *ids],
            )

    def touch_tidy(self, ids, at=None):
        """记一次「刚整理过」，配合 tidy_days 做幂等限流。

        v2.18.66：`at` 可选 —— 传 0 表示**把限流清零**（让这几条立刻可被整理 ✓）
        「指定条目重新整理」那条路本来调的是 `touch_tidy_at(ids, 0)` ✗ 但这个方法**根本不存在** ✗
        ⇒ 真跑起来是 AttributeError（好在没人踩到过）⇒ 现在由本方法承担这个语义 ✓
        """
        ids = [value for value in dict.fromkeys(ids or []) if value]
        if not ids:
            return
        marks = ",".join("?" * len(ids))
        with self.connect() as db:
            db.execute(
                f"UPDATE records SET tidy_at=? WHERE id IN ({marks})",
                [time.time() if at is None else at, *ids],
            )

    def add_facts(self, sid, facts):
        """批量写入事实（整理提炼用）：走与压缩/归类同一条 _add_fact 链路。"""
        ids = []
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for fact in facts:
                ids.append(self._add_fact(db, sid, fact))
            self.bump(db)
        return ids

    def flag_similar_pairs(self, ids, threshold, cross_threshold=0.0):
        """在给定事实集合内找出「同主体且相似」的重复项（零模型）。

        召回时调用：那一瞬间候选正好都在手里，判定几乎是白送的。
        同主体、同类别用写入侧阈值；同主体、跨类别用更保守的 cross_threshold
        （跨类型常常是「同一件事被记成了不同类别」，但也可能是两件不同性质的事，
        所以门槛更高，且最终处置交给带原文证据的模型）。跨主体一律不参与。
        """
        from .retrieval import similarity

        ids = [value for value in dict.fromkeys(ids or []) if value]
        if len(ids) < 2:
            return []
        marks = ",".join("?" * len(ids))
        with self.connect() as db:
            rows = [
                self.row(r)
                for r in db.execute(
                    f"SELECT * FROM facts WHERE id IN ({marks})"
                    " AND deleted=0 AND merge_pending=0",
                    ids,
                )
            ]
        flagged = set()
        for index, left in enumerate(rows):
            for right in rows[index + 1 :]:
                if left["subject"] != right["subject"]:
                    continue  # 跨主体：合并后归谁是个新问题，不在这里处理
                same_scope = left["category"] == right["category"]
                limit = threshold if same_scope else cross_threshold
                if limit <= 0:
                    continue
                if similarity(left["content"], right["content"], min_overlap=2) >= limit:
                    flagged.add(left["id"])
                    flagged.add(right["id"])
        return sorted(flagged)

    def similar_facts(
        self, sid, subject, category, content, limit=3, min_score=0.25,
        cross_session=False, exclude_ids=(), cross_category_threshold=None,
    ):
        """Local near-duplicate candidates for a fact about to be stored.

        When ``cross_category_threshold`` is given (0..1), facts about the same
        subject with a *different* category are also considered and must reach
        that (usually stricter) threshold.  Cross-subject is still never allowed.
        """
        from .retrieval import similarity

        subject_group = self.identity_group_ids(subject) or [subject]
        where = ["f.deleted=0", "f.merge_pending=0", "f.subject IN (SELECT value FROM json_each(?))"]
        args = [dump(subject_group)]
        if cross_category_threshold is None:
            where.append("f.category=?")
            args.append(category)
        elif cross_session:
            # 跨会话 + 跨类别只在身份类里考虑（与 cross_session_merge 同意）；
            # 事件/约定/资源不跨会话合并。
            where.append("f.category IN ('profile','preference','relationship')")
        if not cross_session:
            where.append("f.sid IN (SELECT value FROM json_each(?))")
            args.append(dump(self.session_group_ids(sid) or [sid]))
        if exclude_ids:
            where.append("f.id NOT IN (SELECT value FROM json_each(?))")
            args.append(dump(list(exclude_ids)))
        with self.connect() as db:
            rows = db.execute(
                "SELECT f.*, coalesce((SELECT max(r.start) FROM records r,"
                " json_each(f.sources) s WHERE r.id=s.value),0) AS time"
                " FROM facts f WHERE " + " AND ".join(where),
                args,
            ).fetchall()
        scored = []
        for row in rows:
            crossed = str(row["category"] or "") != str(category or "")
            limit_score = (
                float(cross_category_threshold)
                if crossed and cross_category_threshold is not None
                else min_score
            )
            if limit_score <= 0:
                continue
            score = similarity(content, row["content"], min_overlap=2)
            if score >= limit_score:
                scored.append((score, self.row(row)))
        scored.sort(key=lambda item: -item[0])
        return scored[:limit]

    def facts_for_merge(self, sid="", ids=None, pending_only=False):
        """Fact rows with their newest evidence time, for merge decisions."""
        where, args = ["f.deleted=0"], []
        if pending_only:
            where.append("f.merge_pending=1")
        if sid:
            where.append("f.sid IN (SELECT value FROM json_each(?))")
            args.append(dump(self.session_group_ids(sid) or [sid]))
        if ids:
            where.append("f.id IN (SELECT value FROM json_each(?))")
            args.append(dump(list(ids)))
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT f.*, coalesce((SELECT max(r.start) FROM records r,"
                    " json_each(f.sources) s WHERE r.id=s.value),0) AS time"
                    " FROM facts f WHERE " + " AND ".join(where) + " ORDER BY time,id",
                    args,
                )
            ]

    def trash(self, kind="facts", category="", keyword="", offset=0, limit=50):
        """回收站：已删除的事实/存档，以及未删但已移出上下文的冷归档。"""
        kind = kind if kind in ("facts", "records", "cold") else "facts"
        word = (keyword or "").strip()
        with self.connect() as db:
            if kind == "facts":
                where, args = ["f.deleted=1"], []
                if category:
                    where.append("f.category=?")
                    args.append(category)
                if word:
                    where.append("instr(lower(f.content),lower(?))>0")
                    args.append(word)
                clause = " AND ".join(where)
                total = db.execute(
                    "SELECT count(*) FROM facts f WHERE " + clause, args
                ).fetchone()[0]
                rows = [
                    self.row(r)
                    for r in db.execute(
                        "SELECT f.id, f.sid, f.category, f.subject, f.content, f.reason,"
                        " f.importance, f.deleted, f.created,"
                        " coalesce((SELECT max(v.created) FROM versions v"
                        " WHERE v.kind='fact' AND v.target=f.id),0) AS removed_at"
                        " FROM facts f WHERE " + clause + " ORDER BY removed_at DESC, f.id"
                        " LIMIT ? OFFSET ?",
                        [*args, max(1, min(200, limit)), max(0, offset)],
                    )
                ]
            else:
                clause = "deleted=1" if kind == "records" else "deleted=0 AND cold=1"
                args = []
                if word:
                    clause += " AND instr(lower(summary),lower(?))>0"
                    args.append(word)
                total = db.execute(
                    "SELECT count(*) FROM records WHERE " + clause, args
                ).fetchone()[0]
                # v2.18.65：卡片正文改成「摘要优先，没摘要就截原文」
                # （以前只带 summary ⇒ summary 为空的记录卡片一片空白 ✗）
                rows = [
                    self.row(r)
                    for r in db.execute(
                        "SELECT id,sid,level,summary,start,end,users,permanent,cold,"
                        "archived_at,deleted,"
                        " coalesce(nullif(summary,''), substr(coalesce(content,''),1,300))"
                        " AS preview,"
                        " coalesce((SELECT max(v.created) FROM"
                        " versions v WHERE v.kind='record' AND v.target=records.id),0)"
                        " AS removed_at FROM records WHERE " + clause
                        + " ORDER BY coalesce(nullif(archived_at,0), removed_at) DESC, id"
                        " LIMIT ? OFFSET ?",
                        [*args, max(1, min(200, limit)), max(0, offset)],
                    )
                ]
        return {"kind": kind, "items": rows, "total": total}

    def trash_stats(self):
        """回收站三个页签各有多少条（v2.18.65 一次查完，供面板显示数量）"""
        with self.connect() as db:
            facts = db.execute("SELECT count(*) FROM facts WHERE deleted=1").fetchone()[0]
            records = db.execute(
                "SELECT count(*) FROM records WHERE deleted=1"
            ).fetchone()[0]
            cold = db.execute(
                "SELECT count(*) FROM records WHERE deleted=0 AND cold=1"
            ).fetchone()[0]
        return {"facts": facts, "records": records, "cold": cold}

    def undelete(self, kind, target, cold_path=None):
        """从回收站还原：软删的条目重新可见，动作本身也写一条版本。"""
        table = "facts" if kind == "fact" else "records"
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM " + table + " WHERE id=?", (target,)
            ).fetchone()
            if row is None:
                raise ValueError("target not found")
            if not row["deleted"]:
                return False
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created)"
                " VALUES (?,?,?,?,?)",
                (
                    "fact" if kind == "fact" else "record",
                    target,
                    dump(dict(row)),
                    "从回收站还原",
                    time.time(),
                ),
            )
            db.execute(
                "UPDATE " + table + " SET deleted=0,revision=revision+1 WHERE id=?",
                (target,),
            )
            self.bump(db)
            # ★ 冷归档（P7）：若正文已被外置，还原时**一并取回**（保持还原后内容完整 ✓）
            if table == "records":
                try:
                    from . import cold as _cold
                    _p = cold_path or _cold.default_path(self.path)
                    if Path(_p).exists():
                        _cold.restore(db, _p, ids=[target])
                except Exception:
                    logger.debug("[cold] 还原时取回正文失败（不影响还原本身 ✓）", exc_info=True)
        return True

    def reactivate(self, record_id):
        """把冷归档取回上下文：重新参与检索与注入。"""
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM records WHERE id=?", (record_id,)
            ).fetchone()
            if row is None:
                raise ValueError("target not found")
            if row["deleted"]:
                raise ValueError("target removed")
            if not row["cold"] and row["active"]:
                return False
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created)"
                " VALUES ('record',?,?,?,?)",
                (record_id, dump(dict(row)), "从冷归档取回", time.time()),
            )
            db.execute(
                "UPDATE records SET cold=0,active=1,archived_at=0,"
                "revision=revision+1 WHERE id=?",
                (record_id,),
            )
            self.bump(db)
        return True

    def purge(self, kind, target):
        """彻底删除：连版本与关联一起移除，不可恢复（高级操作）。"""
        table = "facts" if kind == "fact" else "records"
        version_kind = "fact" if kind == "fact" else "record"
        with self.connect() as db:
            row = db.execute(
                "SELECT id FROM " + table + " WHERE id=?", (target,)
            ).fetchone()
            versions = db.execute(
                "SELECT count(*) FROM versions WHERE kind=? AND target=?",
                (version_kind, target),
            ).fetchone()[0]
            if row is None and not versions:
                raise ValueError("target not found")
            if table == "records":
                # records 被 migration_items 外键引用，先断开再删
                db.execute(
                    "UPDATE migration_items SET record_id=NULL WHERE record_id=?",
                    (target,),
                )
                db.execute(
                    "DELETE FROM edges WHERE parent=? OR child=?", (target, target)
                )
                db.execute("DELETE FROM vectors WHERE id=?", (target,))
            db.execute("DELETE FROM " + table + " WHERE id=?", (target,))
            db.execute(
                "DELETE FROM versions WHERE kind=? AND target=?",
                (version_kind, target),
            )
            db.execute("DELETE FROM job_items WHERE target=?", (target,))
            self.bump(db)
        return True

    def records_by_ids(self, ids):
        """批量取记录概要，供后台任务明细使用。"""
        listing = list(dict.fromkeys(ids))
        if not listing:
            return []
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT id,sid,role,level,start,end,summary,users,permanent,"
                    "deleted,active FROM records WHERE id IN"
                    " (SELECT value FROM json_each(?))",
                    (dump(listing),),
                )
            ]

    def facts_by_ids(self, ids, include_deleted=False):
        """按 ID 取事实。include_deleted 供审计明细/编辑器查看已撤回的事实。"""
        if not ids:
            return []
        clause = "" if include_deleted else " AND f.deleted=0"
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT f.*, coalesce((SELECT max(r.start) FROM records r,"
                    " json_each(f.sources) s WHERE r.id=s.value),0) AS time"
                    " FROM facts f WHERE f.id IN (SELECT value FROM json_each(?))"
                    + clause,
                    (dump(list(ids)),),
                )
            ]

    def versions_of(self, kind, target, limit=20):
        with self.connect() as db:
            return [
                {"id": r["id"], "reason": r["reason"], "created": r["created"]}
                for r in db.execute(
                    "SELECT id,reason,created FROM versions WHERE kind=? AND target=?"
                    " ORDER BY id DESC LIMIT ?",
                    (kind, target, limit),
                )
            ]

    def facts_since(self, sid, since):
        """Facts written (or first seen) after a timestamp, newest first.

        An empty ``sid`` scans every session (used once after legacy import).
        """
        where, args = ["f.deleted=0", "f.created>=?"], [since]
        if sid:
            where.append("f.sid IN (SELECT value FROM json_each(?))")
            args.append(dump(self.session_group_ids(sid) or [sid]))
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT f.*, coalesce((SELECT max(r.start) FROM records r,"
                    " json_each(f.sources) s WHERE r.id=s.value),0) AS time"
                    " FROM facts f WHERE " + " AND ".join(where)
                    + " ORDER BY f.created DESC, f.id",
                    args,
                )
            ]

    def mark_merge_pending(self, ids, pending=1):
        if not ids:
            return 0
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = 0
            for fact_id in ids:
                changed += db.execute(
                    "UPDATE facts SET merge_pending=? WHERE id=? AND deleted=0",
                    (1 if pending else 0, fact_id),
                ).rowcount
            self.bump(db)
            return changed

    def pending_facts(self, limit=500):
        with self.connect() as db:
            return [
                {"id": r["id"], "sid": r["sid"]}
                for r in db.execute(
                    "SELECT id,sid FROM facts WHERE merge_pending=1 AND deleted=0 LIMIT ?",
                    (limit,),
                )
            ]

    def backfill_rewrite_pending(self):
        """给**历史**的降级拼接事实补上待重做标记。

        v2.13.0 才引入这个标记，所以升级前拼接出来的事实没有标记、
        手动/自动重做都挑不到它们（用户实测报过）。

        判据取「这条事实**最新一条版本记录**的 reason」（界面那行「最近审校」显示的
        就是它）——降级拼接的 reason 只写在版本里，**不会**写到 facts.reason 上。
        幂等：重做成功后目标事实会多一条「重做合并…」的版本，于是不再匹配。
        """
        with self.connect() as db:
            cursor = db.execute(
                "UPDATE facts SET rewrite_pending=1 WHERE deleted=0 "
                "AND rewrite_pending=0 AND id IN ("
                "  SELECT v.target FROM versions v WHERE v.kind='fact'"
                "   AND instr(v.reason, ?)>0"
                "   AND v.id=(SELECT max(x.id) FROM versions x"
                "             WHERE x.kind='fact' AND x.target=v.target)"
                ")",
                (FALLBACK_REASON_MARK,),
            )
            return int(cursor.rowcount or 0)

    def mark_rotation(self, shown_ids=(), used_ids=(), kind="record"):
        """轮换槽位记账：展示过 +N、被用过 +M（用于排序、冷却与观测）✓

        ⚠️ 2026-09-18 修：原来**只写 records** ✗，而事实轮换的候选来自 `facts` ✓
        ⇒ 用事实 id 调用时 `UPDATE records … WHERE id=?` **匹配 0 行** ✓
        ⇒ 静默失效：事实槽位学不到"被用过" ✓（重启后从同几条重新开始 ✓）
        ⇒ 现在按 ``kind`` 分派（``"fact"`` ⇒ facts 表 ✓ 其余 ⇒ records ✓）
        """
        table = "facts" if str(kind) == "fact" else "records"
        shown = [str(i) for i in (shown_ids or []) if i]
        used = [str(i) for i in (used_ids or []) if i]
        with self.connect() as db:
            if shown:
                db.executemany(
                    "UPDATE " + table + " SET rotate_shown=rotate_shown+1 WHERE id=?",
                    [(i,) for i in shown],
                )
            if used:
                if table == "facts":
                    # ★ 2026-09-23：事实侧同时记**最后一次被用上**的时间 ✓
                    #   计分时据此做 60 天半衰期（见 retrieval._effective_used）✓
                    stamp = time.time()
                    db.executemany(
                        "UPDATE facts SET rotate_used=rotate_used+1, rotate_used_at=?"
                        " WHERE id=?",
                        [(stamp, i) for i in used],
                    )
                else:
                    db.executemany(
                        "UPDATE records SET rotate_used=rotate_used+1 WHERE id=?",
                        [(i,) for i in used],
                    )
        return len(shown) + len(used)

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：轮换指针 ⇒ 下一轮注入选哪些记忆会变
        with self.connect() as db:
            self.bump(db)

    def rotation_stats(self, kind="record"):
        """一次性取回"有轮换记录"的计数（量很小）。

        热路径（每轮注入）再用它做**纯内存排序**，省掉每轮的两次 DB 往返 ✓
        """
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,rotate_shown,rotate_used FROM "
                + ("facts" if str(kind) == "fact" else "records")
                + " WHERE rotate_shown > 0"
            ).fetchall()
        return {
            row["id"]: (int(row["rotate_shown"] or 0), int(row["rotate_used"] or 0))
            for row in rows
        }

    def rotation_pick(self, ids, limit, kind="record"):
        """从给定的候选 id 里挑下一批轮换条目（排序即"学习"）。

        优先级：
        ① 从没展示过的优先
        ② 展示过但 **用过/展示** 比例高的优先（历史证明有用）
        ③ 展示次数少的优先，同次数按 id 稳定排序（可复现）
        """
        wanted = [str(i) for i in (ids or []) if i]
        if not wanted or limit <= 0:
            return []
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,rotate_shown,rotate_used FROM "
                + ("facts" if str(kind) == "fact" else "records")
                + " WHERE id IN (%s)"
                % ",".join("?" * len(wanted)),
                wanted,
            ).fetchall()
        stats = {
            row["id"]: (int(row["rotate_shown"] or 0), int(row["rotate_used"] or 0))
            for row in rows
        }
        # 保持调用方给的候选顺序（那本身就是相关性排序）作为最后的稳定键
        order = {rid: index for index, rid in enumerate(wanted)}

        def key(rid):
            shown, used = stats.get(rid, (0, 0))
            return (
                0 if shown == 0 else 1,          # ① 没展示过的优先
                -(used / shown) if shown else 0,  # ② 用过比例高的优先
                shown,                            # ③ 展示次数少的优先
                order.get(rid, 0),
            )

        return sorted(wanted, key=key)[: int(limit)]

    def mark_rewrite_pending(self, fact_ids, pending=1):
        """给「降级拼接」出来的事实打/清待重做标记（不动其它任何字段）。"""
        ids = [str(fid) for fid in (fact_ids or []) if fid]
        if not ids:
            return 0
        with self.connect() as db:
            db.executemany(
                "UPDATE facts SET rewrite_pending=? WHERE id=?",
                [(1 if pending else 0, fid) for fid in ids],
            )
        return len(ids)

    def bump_rewrite_attempts(self, fact_ids):
        """给重试计数 +1（重做被安全校验拒绝时也要计，否则每轮审计都白试一遍）。"""
        ids = [str(fid) for fid in (fact_ids or []) if fid]
        if not ids:
            return 0
        with self.connect() as db:
            db.executemany(
                "UPDATE facts SET rewrite_attempts=rewrite_attempts+1 WHERE id=?",
                [(fid,) for fid in ids],
            )
        return len(ids)

    def pending_rewrites(self, limit=3, max_attempts=3):
        """等着重做的降级拼接事实。

        **判据现算**，不依赖 `rewrite_pending` 是否被回填过：一条事实的最新版本记录
        reason 里出现降级拼接的特征串就算（界面那行「最近审校」显示的就是它）。
        这样即使插件只是热重载、`initialize` 没跑到回填那一步，也照样挑得到。
        """
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM facts WHERE deleted=0 AND rewrite_attempts < ? "
                "AND (rewrite_pending=1 OR id IN ("
                "  SELECT v.target FROM versions v WHERE v.kind='fact'"
                "   AND instr(v.reason, ?)>0"
                "   AND v.id=(SELECT max(x.id) FROM versions x"
                "             WHERE x.kind='fact' AND x.target=v.target)"
                ")) ORDER BY audited ASC, created ASC LIMIT ?",
                (int(max_attempts), FALLBACK_REASON_MARK, int(limit)),
            ).fetchall()
        return [dict(row) for row in rows]

    def rewrite_backlog(self):
        """还有多少条待重做（含已经放弃自动重试的），给界面用。"""
        with self.connect() as db:
            row = db.execute(
                "SELECT count(*) AS n FROM facts WHERE rewrite_pending=1 AND deleted=0"
            ).fetchone()
        return int(row["n"] if row else 0)

    def unmerge_fact(self, fact_id):
        """把一次「降级拼接」的合并**还原回去**，并把这一簇重新排进合并队列。

        只用版本快照，不发任何模型请求；任何一步对不上就整体放弃（绝不半还原）。
        返回是否真的还原了。

        为什么是「还原重做」而不是「让审计改写那句话」：审计契约里没有"新增事实"
        的动作（只有 keep/correct/merge/retract），改写只能把 N 句压成 1 句、会丢信息；
        而 ``merge_facts`` 当时给组里**每一条**都写了合并前的完整快照，所以可以原样退回。
        """
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            target = self.row(
                db.execute("SELECT * FROM facts WHERE id=?", (fact_id,)).fetchone()
            )
            if target is None or target["deleted"] or not target["rewrite_pending"]:
                return False
            latest = self.row(
                db.execute(
                    "SELECT * FROM versions WHERE kind='fact' AND target=? "
                    "ORDER BY id DESC LIMIT 1",
                    (fact_id,),
                ).fetchone()
            )
            if latest is None:
                return False
            # 那次合并给组里每条都写了同一 reason + 同一时间戳的版本。
            # v2.13.0 之前是逐条 time.time()（差几微秒），所以下面还有一层时间窗兜底。
            group = db.execute(
                "SELECT snapshot FROM versions WHERE kind='fact' AND reason=? AND created=?",
                (latest["reason"], latest["created"]),
            ).fetchall()
            if len(group) < 2:
                # 老库兜底：同一次合并的版本只差几微秒 → 用时间窗把候选放宽，
                # 后面再用「内容确实是这次拼接的前缀」逐步验证（下面 _pick_group）。
                group = db.execute(
                    "SELECT snapshot FROM versions WHERE kind='fact' AND reason=? "
                    "AND abs(created-?) <= 5",
                    (latest["reason"], latest["created"]),
                ).fetchall()
            snapshots = _pick_group(group, target)
            base = snapshots.get(fact_id)
            if base is None or len(snapshots) < 2:
                return False
            sources = [snap for fid, snap in snapshots.items() if fid != fact_id]
            alive = {
                row["id"]: row["deleted"]
                for row in db.execute(
                    "SELECT id,deleted FROM facts WHERE id IN (%s)"
                    % ",".join("?" * len(sources)),
                    [snap["id"] for snap in sources],
                ).fetchall()
            }
            if len(alive) != len(sources):
                return False  # 有条来源被彻底删了：不还原，保持现状
            for snap in sources:  # 1) 来源从回收站取回
                db.execute(
                    "UPDATE facts SET deleted=0, revision=revision+1 WHERE id=?",
                    (snap["id"],),
                )
            # 2) 目标回退到合并前，并重新排队（merge_pending=1 期间不会被注入）
            db.execute(
                "UPDATE facts SET sid=?, content=?, reason=?, scenario=?, tags=?,"
                " relations=?, sources=?, importance=?, fingerprint=?,"
                " event_at=?, event_end=?,"
                " merge_pending=1, rewrite_pending=0,"
                " rewrite_attempts=rewrite_attempts+1, revision=revision+1"
                " WHERE id=?",
                (
                    base.get("sid") or target["sid"],
                    base["content"],
                    base.get("reason") or "",
                    base.get("scenario") or "",
                    base.get("tags") or "[]",
                    base.get("relations") or "[]",
                    base.get("sources") or "[]",
                    int(base.get("importance") or 5),
                    base.get("fingerprint") or "",
                    float(base.get("event_at") or 0),
                    float(base.get("event_end") or 0),
                    fact_id,
                ),
            )
            # 3) 留个痕迹：界面「最近审校」会显示这行
            db.execute(
                "INSERT INTO versions(kind,target,snapshot,reason,created) "
                "VALUES ('fact',?,?,?,?)",
                (
                    fact_id,
                    dump(dict(target)),
                    "重做合并：上次模型输出不可用，已还原来源重试",
                    time.time(),
                ),
            )
            # ★ 2026-10-12（用户实拍）：**这里必须让进程内缓存失效** ✗
            #   面板「拆开合并」走的正是这个方法 ✓ 它改了事实正文与来源 ✓
            #   若只改库不 bump revision ⇒ memo 缓存（注入用的 context/search）不会失效 ✗
            #   ⇒ 用户拆完合并，bot 在**别的写入发生之前**一直看到旧的合并结果 ✗
            #   （实测：结构性守卫 test_every_content_write_bumps_store_revision 单独揪出本方法 ✓）
            self.bump(db)
        return True

    def merge_facts(self, target_id, source_ids, content, reason, new_sid="", tags=None):
        tags_override = tags
        """Fold near-duplicate facts into ``target_id``; the rest are soft-deleted.

        The target keeps its identity (and usually its session); tags, relations
        and sources are unioned and importance takes the maximum.
        """
        group = list(dict.fromkeys([target_id, *source_ids]))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = {}
            for fact_id in group:
                row = db.execute(
                    "SELECT * FROM facts WHERE id=?", (fact_id,)
                ).fetchone()
                if not row or row["deleted"]:
                    raise Conflict("merge source changed")
                rows[fact_id] = row
            target = rows[target_id]
            def _group_key(entity_id):
                hit = db.execute(
                    "SELECT group_id FROM identity_group_members WHERE entity_id=?",
                    (entity_id,),
                ).fetchone()
                return hit[0] if hit else entity_id
            target_group_key = _group_key(target["subject"])
            if any(
                rows[k]["category"] != target["category"]
                or _group_key(rows[k]["subject"]) != target_group_key
                for k in group
            ):
                raise ValueError("cross-scope merge is forbidden")
            common_scopes = {
                ("field" if str(rows[k]["common_scope"] or "") == "field" else "world")
                for k in group
                if str(rows[k]["category"] or "") == "common"
            }
            if len(common_scopes) > 1:
                raise ValueError("cross common_scope merge is forbidden")
            common_scope = (
                next(iter(common_scopes)) if common_scopes
                else str(target["common_scope"] or "")
            )
            if new_sid and len({rows[k]["sid"] for k in group}) > 1:
                target_sid = new_sid
            else:
                target_sid = target["sid"]
            sources = sorted({s for k in group for s in json.loads(rows[k]["sources"])})
            _merge_cat = str(target["category"])
            if _merge_cat == "common":
                _meta = []
                if sources:
                    _meta = [
                        infer_source_kind(
                            r["role"], r["content"], r["source_kind"], r["tool_kind"]
                        )
                        for r in db.execute(
                            "SELECT role,content,source_kind,tool_kind FROM records "
                            "WHERE id IN (SELECT value FROM json_each(?))",
                            (dump(sources),),
                        )
                    ]
                if not any(source_supports_common(k, t) for k, t in _meta):
                    _merge_cat = (
                        "self" if _meta and all(k == "assistant" for k, _t in _meta)
                        else "fact"
                    )
                    common_scope = ""
            ordered_group = [target_id] + [k for k in group if k != target_id]
            tags = hygiene.merge_tags(
                *[json.loads(rows[k]["tags"]) for k in ordered_group]
            )
            # v2.18.9：合并后标签不贴切了就该能改 ✗ 没给就沿用并集 ✓
            if tags_override is not None:
                tags = hygiene.normalize_tags(tags_override)
            _rels = []
            for k in ordered_group:
                _rels.extend(json.loads(rows[k]["relations"]))
            relations = hygiene.normalize_relations(_rels)
            importance = max(rows[k]["importance"] for k in group)
            merged_fingerprint = fact_fingerprint(
                {
                    "category": _merge_cat,
                    "subject": rows[target_id]["subject"],
                    "content": content,
                    "reason": rows[target_id]["reason"],
                    "scenario": rows[target_id]["scenario"],
                    "relations": relations,
                }
            )
            # 同一次合并的版本必须共用同一个时间戳：这样「重做合并」才能靠
            # (reason, created) 把整组快照找回来（见 unmerge_fact）。
            merged_at = time.time()
            for k in group:
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) "
                    "VALUES ('fact',?,?,?,?)",
                    (k, dump(dict(rows[k])), reason, merged_at),
                )
            # 事件时间区间取并集：合并多个时间点的事实不该"塌成一点" ✗
            spans = [
                (float(rows[k]["event_at"] or 0), float(rows[k]["event_end"] or 0))
                for k in group
            ]
            starts = [a for a, _ in spans if a] or [float(rows[target_id]["event_at"] or 0)]
            ends = [b for _, b in spans if b] or starts
            db.execute(
                "UPDATE facts SET category=?,sid=?,content=?,sources=?,tags=?,relations=?,"
                "importance=?,common_scope=?,merge_pending=0,fingerprint=?,"
                "event_at=?,event_end=?,revision=revision+1 WHERE id=?",
                (
                    _merge_cat,
                    target_sid,
                    content,
                    dump(sources),
                    dump(tags),
                    dump(relations),
                    importance,
                    common_scope,
                    merged_fingerprint,
                    min(starts),
                    max(ends),
                    target_id,
                ),
            )
            for k in group:
                if k != target_id:
                    db.execute(
                        "UPDATE facts SET deleted=1,merge_pending=0,"
                        "revision=revision+1 WHERE id=?",
                        (k,),
                    )
            self.bump(db)
            return target_id

    def edit_history(self, kind, targets):
        with self.connect() as db:
            rows = db.execute(
                """SELECT target,reason,created FROM
              (SELECT target,reason,created,id,row_number() OVER (PARTITION BY target ORDER BY id DESC) AS n
               FROM versions WHERE kind=? AND target IN (SELECT value FROM json_each(?)))
              WHERE n<=5 ORDER BY id DESC""",
                (kind, dump(list(targets))),
            )
            result = {}
            for row in rows:
                result.setdefault(row["target"], []).append(dict(row))
            return result

    def audit(self, candidates, output, job_id=""):
        by_id = {r["id"]: r for r in candidates}
        validate_audit(candidates, output)
        counts = {
            "keep": 0, "correct": 0, "merge": 0, "retract": 0,
            "merged_facts": 0, "category_fixed": 0, "category_rejected": 0,
        }
        clamped = 0   # v2.18.9：自我来源想提权、被压回原值的次数 ✓
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # v2.18.9 回声防线（**服务端自己判定** ✗ 不依赖模型自觉 ✓）：
            # 若一条事实的**全部来源都是助手自己的发言** → 一律不许提 importance ✓
            # （模型可能没看懂 bot 标记、或干脆不填 only_self ✓ 那就拦不住了 ✓）
            source_ids = {
                sid for old in candidates for sid in (old.get("sources") or [])
            }
            # v2.18.9：周围上下文也算证据 ✓ 用来判断"审计是不是看得到用户那一侧" ✓
            bot_only = set()
            source_meta = {}
            if source_ids:
                # ⚠️ 分批查：老 SQLite 的变量上限是 999 ✗ 一批里来源可能上千 ✓
                # 超限会直接 OperationalError → 审计任务整体失败 ✗（防御性分批 ✓）
                ordered = list(source_ids)
                for start in range(0, len(ordered), 500):
                    chunk = ordered[start : start + 500]
                    rows = db.execute(
                        "SELECT id,role,content,source_kind,tool_kind FROM records "
                        "WHERE id IN (%s)" % ",".join("?" * len(chunk)),
                        tuple(chunk),
                    ).fetchall()
                    for r in rows:
                        source_meta[r[0]] = infer_source_kind(
                            r[1], r[2], r[3], r[4]
                        )
                    bot_only |= {
                        r[0] for r in rows if str(r[1] or "") == "assistant"
                    }
            for old in candidates:
                cur = db.execute(
                    "SELECT revision,deleted FROM facts WHERE id=?", (old["id"],)
                ).fetchone()
                if not cur or cur["deleted"]:
                    raise Conflict("audit evidence changed")
                # v2.18.74：revision 变化不再判死（合并/编辑等并发写很常见）；
                # 事实仍在、未被删 ⇒ 这次审计判定仍然成立 ✓
            for a in output["actions"]:
                old = by_id[a["target_id"]]
                group = {a["target_id"], *a["source_ids"]}
                # v2.18.9 回声防线 —— **服务端只留这一条** ✗
                # 一条事实的来源**全是助手自己**（或压根没有来源 ✓）时：
                # 不许靠"她自己说过"来**提升重要度** ✗（那是自我强化的燃料 ✓）
                # 其余一切（改正文 ✓ 合并 ✓ 软删 ✓）**完全交还给模型判断** ✓
                # —— "不让改"没有意义 ✓ 提示词已经讲清"以用户为准" ✓
                #    （而且原文与版本都留着 ✓ 被改错了也能恢复 ✓）
                sources = old.get("sources") or []
                self_only = not sources or all(s in bot_only for s in sources)
                if self_only:
                    a = dict(a)
                    a["only_self"] = True
                counts[a["action"]] += 1
                if a["action"] == "merge":
                    counts["merged_facts"] += len(group) - 1
                db.execute(
                    "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES ('fact',?,?,?,?)",
                    (old["id"], dump(old), a["reason"], time.time()),
                )
                if a.get("importance") is not None:
                    new_imp = a["importance"]
                    # 模型自报 or **服务端判定**（后者才是真正的防线 ✓）
                    sources = old.get("sources") or []
                    server_self_only = bool(sources) and all(
                        s in bot_only for s in sources
                    )
                    if a.get("only_self") or server_self_only:
                        # v2.18.9 回声防线：来源全是助手自己 → **只许降不许升** ✗
                        # 提升 = "我自己说过 → 越来越可信" ✓ 正是自我强化的燃料 ✓
                        # 下调是安全的（越来越不重要），仍予保留 ✓
                        old_imp = old.get("importance")
                        if isinstance(old_imp, int) and new_imp > old_imp:
                            new_imp = old_imp
                            clamped += 1
                    db.execute(
                        "UPDATE facts SET importance=?,revision=revision+1 WHERE id=?",
                        (new_imp, a["target_id"]),
                    )
                if a["action"] == "keep":
                    continue
                if a["action"] == "retract":
                    # 软删：退出注入与检索，原文与版本都还在，可恢复。
                    db.execute(
                        "UPDATE facts SET deleted=1,revision=revision+1 WHERE id=?",
                        (a["target_id"],),
                    )
                    continue
                sources = sorted({s for k in group for s in by_id[k]["sources"]})
                ordered_group = [a["target_id"]] + [
                    k for k in by_id if k in group and k != a["target_id"]
                ]
                relations_list = []
                for k in ordered_group:
                    relations_list.extend(by_id[k]["relations"])
                relations_list = hygiene.normalize_relations(relations_list)
                if a.get("relations") is not None:
                    relations_list = hygiene.normalize_relations(a["relations"])
                tags = hygiene.merge_tags(
                    *[by_id[k]["tags"] for k in ordered_group]
                )
                # v2.18.9：**内容改了，标签也该能跟着改** ✗
                # 此前只能取"组内并集" → 模型改了正文，标签却永远停在旧的 ✓
                # 模型给了用模型的 ✓ 没给就沿用并集 ✓（老格式回答照样能过 ✓）
                if a.get("tags") is not None:
                    tags = hygiene.normalize_tags(a["tags"])
                # v2.22.25：correct 可只改 category；空 content 表示保留原文。
                new_category = old["category"]
                if a["action"] == "correct" and a.get("category"):
                    _wanted_cat = a["category"]
                    if _wanted_cat == "common":
                        _srcs = by_id[a["target_id"]].get("sources") or []
                        _kinds = [
                            source_meta.get(x, ("", ""))
                            for x in _srcs
                        ]
                        if not any(source_supports_common(k, t) for k, t in _kinds):
                            counts["category_rejected"] += 1
                            logger.info(
                                "[记忆·Z] 审计拒绝 bot-only/action 升 common：%s",
                                a["target_id"],
                            )
                            _wanted_cat = old["category"]
                    new_category = _wanted_cat
                    if new_category != old["category"]:
                        counts["category_fixed"] += 1
                new_content = a["content"] if str(a["content"]).strip() else old["content"]
                new_scope = str(old["common_scope"] or "")
                if new_category == "common" and not new_scope:
                    new_scope = "world"
                db.execute(
                    "UPDATE facts SET category=?,common_scope=?,content=?,sources=?,"
                    "relations=?,tags=?,fingerprint=?,revision=revision+1 WHERE id=?",
                    (
                        new_category,
                        new_scope,
                        new_content,
                        dump(sources),
                        dump(relations_list),
                        dump(tags),
                        fact_fingerprint(
                            {
                                "category": new_category,
                                "subject": old["subject"],
                                "content": new_content,
                                "reason": old["reason"],
                                "scenario": old["scenario"],
                                "relations": relations_list,
                            }
                        ),
                        old["id"],
                    ),
                )
                # v2.17.6：审计可以纠正**归属**（主体记错是线上事故 ✗）
                #   只对 correct 生效；只接受"已知实体"（id 或唯一名字）；拿不准就拒绝，绝不写垃圾 ✓
                wanted = (a.get("subject") or "").strip() if a["action"] == "correct" else ""
                if wanted and wanted != old["subject"]:
                    _suffix = identity.display_suffix_id(wanted)
                    if _suffix:
                        hits = {_suffix}
                    elif "@" in wanted:
                        # v2.18：消歧写法「名字@短码」—— 重名时审计也能改对归属 ✓
                        # 短码是库里持久稳定的 ✓；解析不到就按"拒绝"处理（不猜 ✗）
                        _base, _sep, code = wanted.rpartition("@")
                        _row = db.execute(
                            "SELECT real FROM short_ids WHERE short=?", (code.strip(),)
                        ).fetchone()
                        hits = {_row[0]} if _row else set()
                    else:
                        hits = {
                            row[0]
                            for row in db.execute(
                                "SELECT id FROM entities WHERE id=? OR name=?",
                                (wanted, wanted),
                            )
                            if row[0] not in (identity.SELF, identity.SELF_ID)
                            or wanted in (identity.SELF, identity.SELF_ID)
                        }
                    # 重名撞车时**必须拒绝** ✗（任取一个 = 制造新的错记，正是本次事故那一类）
                    hit = (hits.pop(),) if len(hits) == 1 else None
                    if hit and hit[0] != old["subject"]:
                        db.execute(
                            "UPDATE facts SET subject=?,revision=revision+1 WHERE id=?",
                            (hit[0], old["id"]),
                        )
                        counts["subject_fixed"] = counts.get("subject_fixed", 0) + 1
                    else:
                        counts["subject_rejected"] = counts.get("subject_rejected", 0) + 1
                if a["action"] == "merge":
                    for k in group - {old["id"]}:
                        db.execute(
                            "INSERT INTO versions(kind,target,snapshot,reason,created) VALUES ('fact',?,?,?,?)",
                            (k, dump(by_id[k]), a["reason"], time.time()),
                        )
                        db.execute(
                            "UPDATE facts SET deleted=1,revision=revision+1 WHERE id=?",
                            (k,),
                        )
            for old in candidates:
                db.execute(
                    "UPDATE facts SET audited=? WHERE id=?", (time.time(), old["id"])
                )
            self.bump(db)
        if job_id:
            items = []
            for action in output["actions"]:
                target = action["target_id"]
                items.append(
                    {
                        "kind": "fact",
                        "target": target,
                        "action": action["action"],
                        "note": action.get("reason", ""),
                        "before": by_id[target]["content"] if target in by_id else "",
                    }
                )
                if action["action"] == "merge":
                    # 被并入的事实也列出来，前端才能显示「A + B → C」的方向
                    for other in action["source_ids"]:
                        if other == target or other not in by_id:
                            continue
                        items.append(
                            {
                                "kind": "fact",
                                "target": other,
                                "action": "merged",
                                "note": target,
                                "before": by_id[other]["content"],
                            }
                        )
            self.add_job_items(job_id, items)
        if clamped:
            # 提权被压回也要记账 ✓ 否则报告会少报"她想给自己加权重"的次数 ✗
            counts["only_self_clamped"] = clamped
        return counts

    def set_vector(self, record_id, model, revision, vector):
        if not vector or any(
            not isinstance(x, (float, int)) or not math.isfinite(x) for x in vector
        ):
            raise ValueError("invalid embedding")
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO vectors VALUES (?,?,?,?)",
                (record_id, model, revision, dump(vector)),
            )

        # ★ 2026-10-12：本方法改了「注入可见」的内容 ⇒ 必须让进程内 memo 缓存失效 ✗
        #   memo 只缓存三样：("context", …) 记忆正文 ｜ ("spaced_names",) 称呼 ｜ search 召回
        #   理由：写入向量 ⇒ memo 缓存的 search 结果会变
        with self.connect() as db:
            self.bump(db)

    def enqueue(self, kind, sid, detail="", automatic=False):
        """把任务排进队列 ✓（同一 (kind,sid) 只占一行 ✓）

        ⚠️ 2026-09-18 修两处真问题 ✗✓（同 (kind,sid) 有 UNIQUE ✓）：
        ① 原来是 `INSERT OR IGNORE` ✗ ⇒ 只要已有一行（**哪怕是 completed** ✓）
           插入就被**静默忽略** ⇒ **这个会话再也排不上同类任务** ✓
           （要等清理：50 条以外或 7 天前 ✓ —— 用户会看到"扫描说有内容、任务却没跑" ✓）
        ② 紧接着 `SELECT ... state IN ('queued','running')` 可能返回 None ⇒ `[0]` ⇒
           **TypeError** ✗（被扫描的 per-session try 吞成一行日志 ✓ 更难发现 ✓）

        ⇒ 改成：**排队中就复用** ✓ / **已完结就重开** ✓ / 没有就新建 ✓ 三种都返回有效 id ✓
        ⇒ 手动排的任务优先标 manual ✓（不被自动任务的静默规则吃掉 ✓）
        """
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT id, state FROM jobs WHERE kind=? AND sid=?", (kind, sid)
            ).fetchone()
            if row:
                jid, state = row
                if state in ("queued", "running"):
                    # 已在队列/执行中 ⇒ 只补充 detail 与 manual 标记 ✓
                    db.execute(
                        "UPDATE jobs SET detail=COALESCE(NULLIF(?, ''), detail),"
                        " automatic=CASE WHEN ? THEN automatic ELSE 0 END, updated=?"
                        " WHERE id=?",
                        (detail, 1 if automatic else 0, now, jid),
                    )
                else:
                    # 已完结（completed/failed 等）⇒ **重开** ✓ 否则这个会话永远排不上 ✗
                    # ⚠️ 重开必须**连上一轮的 items 一起清** ✗✓（2026-09-18 用户反馈：
                    #    「明细」里标题写着"该会话还没有永久记忆" ✗ 正文却列出两条「保留」✓）
                    #    —— 那两条是**上一轮**的条目 ✓ 被**这一轮**的结论配着显示 ⇒ 张冠李戴 ✓
                    db.execute("DELETE FROM job_items WHERE job_id=?", (jid,))
                    db.execute(
                        "UPDATE jobs SET state='queued', detail=?, automatic=?,"
                        " created=?, updated=? WHERE id=?",
                        (detail, 1 if automatic else 0, now, now, jid),
                    )
                db.commit()
                return jid
            jid = uid()
            db.execute(
                "INSERT INTO jobs(id,kind,sid,state,detail,created,updated,automatic)"
                " VALUES (?,?,?,'queued',?,?,?,?)",
                (jid, kind, sid, detail, now, now, 1 if automatic else 0),
            )
            db.commit()
            return jid

    def claim(self, kind="", exclude=()):
        """Claim the oldest queued job; dedupe has its own worker lane."""
        clauses, args = ["state='queued'"], []
        if kind:
            clauses.append("kind=?")
            args.append(kind)
        if exclude:
            clauses.append("kind NOT IN (SELECT value FROM json_each(?))")
            args.append(dump(list(exclude)))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM jobs WHERE "
                + " AND ".join(clauses)
                + " ORDER BY created LIMIT 1",
                args,
            ).fetchone()
            if row:
                db.execute(
                    "UPDATE jobs SET state='running',updated=? WHERE id=?",
                    (time.time(), row["id"]),
                )
            return dict(row) if row else None

    def finish(self, job, state, detail="", only_running=False):
        # only_running：取消路径专用。worker 可能在 finish(completed) 的 await
        # 里被取消，若再无条件改写就会把已完成的任务退回 queued、重复执行。
        where = " AND state='running'" if only_running else ""
        with self.connect() as db:
            db.execute(
                "UPDATE jobs SET state=?,detail=?,updated=? WHERE id=?" + where,
                (state, detail, time.time(), job),
            )
            self.bump(db)

    def drop_job(self, job_id):
        """删掉一个任务及其明细 ✗✓（只用于"自动 + 空转"的任务 ✓）

        为什么：这类任务**不调模型**、什么也没做 ✓ 留在工作台上只是噪音 ✓
        用户 2026-09-17 反馈："像这种的后台模型非手动的日志和工作台记录不要显示"
        ⚠️ 手动任务**永远不删** ✓ 真干活的也**永远不删** ✓（见 engine 的判定 ✓）
        """
        if not job_id:
            return 0
        with self.connect() as db:
            n = db.execute("DELETE FROM jobs WHERE id=?", (job_id,)).rowcount
            db.execute("DELETE FROM job_items WHERE job_id=?", (job_id,))
            db.commit()
        return n or 0

    def add_job_items(self, job_id, items):
        """记录后台任务处理了哪些条目，供前端「明细」查看与快速编辑。"""
        rows = [
            (
                job_id,
                item.get("kind", "record"),
                item["target"],
                item.get("action", ""),
                item.get("note", ""),
                item.get("before", ""),
                time.time(),
            )
            for item in items
            if item.get("target")
        ]
        if not job_id or not rows:
            return 0
        with self.connect() as db:
            db.executemany(
                "INSERT INTO job_items(job_id,kind,target,action,note,before,created)"
                " VALUES (?,?,?,?,?,?,?)",
                rows,
            )
            # 明细只做近期追溯，顺手清掉过期记录
            if random.random() < 0.05:
                db.execute(
                    "DELETE FROM job_items WHERE created < ?", (time.time() - 30 * 86400,)
                )
            self.bump(db)
        return len(rows)

    def job_items(self, job_id):
        with self.connect() as db:
            return [
                self.row(r)
                for r in db.execute(
                    "SELECT kind,target,action,note,before FROM job_items"
                    " WHERE job_id=? ORDER BY id",
                    (job_id,),
                )
            ]

    def jobs_by_id(self, job_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            return dict(row) if row else None

    def status(self):
        with self.connect() as db:
            return {
                "revision": db.execute(
                    "SELECT value FROM meta WHERE key='revision'"
                ).fetchone()[0],
                "levels": [
                    dict(r)
                    for r in db.execute(
                        "SELECT level,count(*) AS count,sum(active) AS active FROM records WHERE deleted=0 GROUP BY level ORDER BY level"
                    )
                ],
                "records": db.execute(
                    "SELECT count(*) FROM records WHERE deleted=0"
                ).fetchone()[0],
                "facts": db.execute(
                    "SELECT count(*) FROM facts WHERE deleted=0"
                ).fetchone()[0],
                "users": db.execute(
                    "SELECT count(DISTINCT subject) FROM facts WHERE deleted=0"
                ).fetchone()[0],
                "jobs": [
                    dict(r)
                    for r in db.execute(
                        "SELECT * FROM jobs ORDER BY created DESC LIMIT 50"
                    )
                ],
            }

    def export(self):
        with self.connect() as db:
            return {
                t: [dict(r) for r in db.execute("SELECT * FROM " + t)]
                for t in (
                    "records",
                    "edges",
                    "facts",
                    "versions",
                    "migration_items",
                    "migration_reports",
                    "entities",
                    "entity_names",
                )
            }


def widen_source_ids(facts, candidates):
    """补齐事实**漏列**的来源（同批次内；只增不减；最多补一条；没有关键词就跳过）。

    为什么需要它：压缩模型常只挑一条记录当来源，而事实可能来自**同批次**的另一条
    （真实事故：内容在 B，来源只挂了 A → 审计报「证据无 X」→ 把**对的**事实改坏 ✗）。
    返回被补齐的事实条数（0 = 没有动过任何事实）。
    """
    if not facts or not candidates:
        return 0

    def _text(row):
        try:
            return str(row["summary"] or "") + str(row["content"] or "")
        except Exception:
            return ""

    batch = {str(r["id"]): _text(r) for r in candidates}
    fixed = 0
    for fact in facts:
        words = re.findall(r"[\u4e00-\u9fa5]{2,6}|[A-Za-z0-9]{3,}", str(fact.get("content") or ""))
        if not words:
            continue  # 没有可用关键词 → 不乱补 ✗
        seen = {str(x) for x in (fact.get("source_ids") or [])}
        if any(w in batch.get(rid, "") for rid in seen for w in words):
            continue  # 已声明的来源里就有该内容 → 不动 ✓
        for rid, text in batch.items():
            if rid not in seen and any(w in text for w in words):
                seen.add(rid)
                fixed += 1
                break  # 最多补一条 ✓ 防止来源膨胀
        fact["source_ids"] = sorted(seen)  # 只增不减 ✓
    return fixed
