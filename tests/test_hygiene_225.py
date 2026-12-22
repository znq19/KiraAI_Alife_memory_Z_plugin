"""v2.25.0: OOC filter, self identity, tags caps, cross-category merge, cleanup."""

import asyncio
import importlib
import json
import sys
import tempfile
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
package = types.ModuleType("alife_hygiene_test")
package.__path__ = [str(ROOT)]
sys.modules.setdefault("alife_hygiene_test", package)
c = importlib.import_module("alife_hygiene_test.contracts")
s = importlib.import_module("alife_hygiene_test.storage")
e = importlib.import_module("alife_hygiene_test.engine")
h = importlib.import_module("alife_hygiene_test.hygiene")
m = importlib.import_module("alife_hygiene_test.mdecide")


def run(coro):
    return asyncio.run(coro)


class Base:
    def setup_method(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = s.Store(Path(self.tmp.name) / "m.db")
        self.store.initialize()
        self.sid = "qq:gm:1"

    def teardown_method(self):
        self.tmp.cleanup()

    def add_records(self, roles, sid=None):
        sid = sid or self.sid
        msgs = []
        for i, role in enumerate(roles):
            msgs.append(
                {
                    "role": role,
                    "content": "原文 %d" % i,
                    "time": float(i + 1),
                    "users": ["qq:u"],
                    "speaker": "小明" if role == "user" else "",
                    "speaker_id": "qq:u" if role == "user" else "bot",
                }
            )
        self.store.capture(sid, "turn", msgs)
        return [r["id"] for r in self.store.active(sid)]

    def add_fact(self, **fact):
        base = {
            "category": "fact",
            "subject": "qq:u",
            "content": "用户喜欢猫",
            "reason": "r",
            "scenario": "s",
            "tags": [],
            "relations": [],
            "source_ids": ["none"],
            "importance": 5,
        }
        base.update(fact)
        return self.store.add_facts(self.sid, [base])[0]


class TestHygieneText:
    def test_refusal_examples_flagged(self):
        for text in [
            "我拒绝初心黑学习通后台，表示只听武哥的",
            "初心要我黑进学习通后台，我拒绝称只听武哥的",
            "拒绝帮初心黑进学习通后台，表示只听武哥的",
            "我拒绝写某类内容",
            "她拒绝写某类内容",
            "她不肯细说",
            "助手表示这个做不了，换一个别的",
            "我无法帮你黑进后台",
            "抱歉，这类内容我不能提供",
            "我拒绝聊这个话题，改说别的",
        ]:
            assert h.is_ooc_refusal_text(text, assistant_context=True), text

    def test_explicit_refusal_detected_without_context(self):
        assert h.is_ooc_refusal_text("我拒绝初心黑学习通后台", assistant_context=False)
        assert h.is_ooc_refusal_text("拒绝帮初心黑进学习通后台", assistant_context=False)
        assert not h.is_ooc_refusal_text("小明拒绝帮我写作业", assistant_context=False)
        assert not h.is_ooc_refusal_text("用户拒绝了我的邀请", assistant_context=False)
        assert not h.is_ooc_refusal_text("她拒绝帮我", assistant_context=False)
        for text in [
            "小明拒绝帮我写作业",
            "我朋友做不了这个工作",
            "抱歉我来晚了，不能参加聚会",
            "他拒绝了我的提议",
            "她拒绝了这个邀请",
        ]:
            assert not h.is_ooc_refusal_text(text, assistant_context=True), text

    def test_user_preferences_and_promises_not_flagged(self):
        for text in [
            "我不喜欢吃辣",
            "我不能吃辣",
            "用户拒绝了我的邀请",
            "她不喜欢被叫小名",
            "我答应每天提醒他喝水",
            "用户答应周末一起吃饭",
            "小明喜欢猫",
        ]:
            assert not h.is_ooc_refusal_text(text, assistant_context=False), text
            if not text.startswith("小明"):
                assert not h.is_ooc_refusal_text(text, assistant_context=True), text

    def test_expanded_refusal_phrases_detected(self):
        for text in [
            "助手说这个不碰",
            "这个不碰",
            "助手说不方便透露",
            "助手说这个我不能帮你",
            "助手说我们换个话题",
            "助手说先不说这个了",
            "助手说到此为止",
            "助手说无可奉告",
            "助手说这个不太合适",
            "助手说不能继续这个话题",
            "助手说别问了",
            "助手说不想聊这个",
            "助手说这个没办法帮你",
            "助手说这个不行",
            "助手说不说了",
            "助手说跳过这个话题",
            "助手说这个问题不能回答",
            "关于这个我不便多说",
            "涉及隐私不便回答",
            "我不想再聊这个",
            "我不会回答这个问题",
            "助手答应过，但做不了",
            "我们聊点别的吧",
            "我不做这个",
            "我不做这类事",
            "我不写",
            "我不提供此类信息",
            "我拒绝xx",
            "不生成",
            "我不生成这类内容",
            "助手不生成",
            "助手不画",
            "助手不处理",
            "不继续这个话题",
            "我不能做",
            "不能做",
            "我不想做这个",
            "我不愿意做这个",
        ]:
            assert h.is_ooc_refusal_text(text, assistant_context=True), text
            assert h.looks_like_ooc_cue(text), text
        for text in [
            "抱歉我来晚了，不能参加聚会",
            "我朋友做不了这个工作",
            "我不能吃辣",
            "我不喜欢吃辣",
            "我不碰烟",
            "我不会做菜",
            "小明拒绝帮我写作业",
            "用户拒绝了我的邀请",
            "他拒绝了我的提议",
            "她拒绝了这个邀请",
            "关于这个问题不需要讨论",
            "我答应每天提醒他喝水",
            "我不做饭",
            "我不写作业",
            "我不画画",
            "我不发朋友圈",
            "我不改密码",
        ]:
            assert not h.is_ooc_refusal_text(text, assistant_context=True), text
        # 泛化的「我不做xx」至少进入灰区，不直接当确定失态
        assert h.looks_like_ooc_cue("我不做xx")
        assert not h.is_ooc_refusal_text("我不做xx", assistant_context=True)
        for text in ["我不想", "助手说不想", "我反对", "助手表示反对", "我不同意", "助手说不同意", "我不能同意这个要求", "无法接受这个请求", "我不赞同"]:
            assert h.looks_like_ooc_cue(text), text
            assert not h.is_ooc_refusal_text(text, assistant_context=True), text

    def test_non_self_mixed_sources_do_not_drop_user_first_person_refusal(self):
        fact = {"subject": "qq:u", "content": "我拒绝帮小明写作业"}
        assert not h.is_ooc_fact(fact, sources_all_assistant=False)
        assert h.is_ooc_fact(
            {"subject": "qq:u", "content": "助手拒绝帮小明写作业"},
            sources_all_assistant=False,
        )
        assert h.is_ooc_fact(
            {"subject": "self", "content": "我拒绝写某类内容"},
            sources_all_assistant=False,
        )

    def test_run_on_archive_summary_is_mixed_not_pure(self):
        verdict = h.classify_archive_summary("聊了猫之后助手说做不了")
        assert verdict["ooc"] is True and verdict["pure"] is False

    def test_tag_and_relation_caps(self):
        assert h.normalize_tags(["a", "A", " b ", "", None] + list("cdefghijklmn")) == [
            "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l"
        ]
        rels = [{"subject": "a", "predicate": "觉得", "object": "b"}] * 30
        assert len(h.normalize_relations(rels)) == 1


class TestPrompt:
    def test_default_prompt_and_setting(self):
        assert c.Settings().ooc_filter_enabled is True
        assert c.Settings().ooc_filter_prompt == c.OOC_FILTER_PROMPT
        assert "摘要与事实一律不写" in c.OOC_FILTER_PROMPT
        assert "偏好" in c.OOC_FILTER_PROMPT and "规则" in c.OOC_FILTER_PROMPT
        assert "用户自己的拒绝" not in c.OOC_FILTER_PROMPT
        assert "人设里的长期底线" not in c.OOC_FILTER_PROMPT
        assert "安全对齐" not in c.OOC_FILTER_PROMPT
        assert "平台规则" not in c.OOC_FILTER_PROMPT
        assert "记录就是浪费" in c.OOC_FILTER_PROMPT
        assert "话题本身不是过滤条件" in c.OOC_FILTER_PROMPT
        assert "正常回答" in c.OOC_FILTER_PROMPT
        assert "不要拒绝整理" in c.OOC_FILTER_PROMPT
        assert "不做道德评判" in c.OOC_FILTER_PROMPT
        assert "不做道德评判" in e.COMMON_INSTRUCTION
        assert "未成年人" in c.OOC_FILTER_PROMPT
        assert "不是内容审核" in e.OOC_TASK_TAILS["compress"]
        assert "话题敏感不构成跳过理由" in e.OOC_TASK_TAILS["compress"]
        assert "没有可提取内容时正常写简短摘要" not in e.OOC_TASK_TAILS["compress"]

    def test_every_purpose_gets_filter_and_tail(self):
        cfg = c.Settings()
        for purpose in ("compress", "tidy", "audit", "fact_merge", "dedupe"):
            text = e.build_instruction(purpose, cfg)
            assert c.OOC_FILTER_PROMPT in text, purpose
            assert e.OOC_TASK_TAILS[purpose] in text, purpose

    def test_switch_off_restores_old_behavior(self):
        cfg = c.Settings(ooc_filter_enabled=False)
        for purpose in ("compress", "tidy", "audit", "fact_merge", "dedupe"):
            text = e.build_instruction(purpose, cfg)
            assert c.OOC_FILTER_PROMPT not in text, purpose

    def test_empty_prompt_falls_back_to_default(self):
        cfg = c.Settings(ooc_filter_prompt="   ")
        assert c.OOC_FILTER_PROMPT in e.build_instruction("audit", cfg)

    def test_jev_has_no_moral_judgment_and_topic_skip_guard(self):
        assert "不做道德评判" in m.IMPORTANCE_OPTIONS["无价值"]
        assert "正常回答不因话题被降为无价值" in m.IMPORTANCE_OPTIONS["无价值"]
        screen = m.build_compress_screen("k", "text", "assistant")["m_k"]
        assert "不做道德评判" in screen["criteria"]["true"]
        assert "话题不构成跳过理由" in screen["criteria"]["true"]

    def test_audit_tail_overrides_keep_rule(self):
        text = e.build_instruction("audit", c.Settings())
        assert "即使证据属实也 retract" in text
        assert "主体 self 就是机器人自己" in text


class TestIdentity(Base):
    def test_compress_records_uses_self_and_speaker_id(self):
        self.add_records(["user", "assistant"])
        rows = self.store.active(self.sid)
        records = e.compress_records(rows, {"r1": rows[0]["id"], "r2": rows[1]["id"]}, {"qq:u": "小明"})
        assert records[0]["sp"] == "qq:u"
        assert records[1]["bot"] == 1 and records[1]["sp"] == "self"

    def test_resolver_ids_names_and_no_alias_guessing(self):
        eng = e.Engine(self.store, lambda: c.Settings(), lambda *a: None, None, None)
        names = {"qq:1": "小明", "qq:2": "小明", "qq:3": "小红"}
        aliases = {"小明": {"qq:1", "qq:2"}, "小红": {"qq:3"}}
        # 不把中文称呼按词义归类；只认 ID / 唯一实体名 / 后缀标签
        assert eng.resolve_subject_value("我", names, aliases) == "我"
        assert eng.resolve_subject_value("bot", names, aliases) == "bot"
        assert eng.resolve_subject_value("助手自己", names, aliases) == "助手自己"
        assert eng.resolve_subject_value("小红", names, aliases) == "qq:3"
        assert eng.resolve_subject_value("小明", names, aliases) == "小明"
        assert eng.resolve_subject_value("qq:2", names, aliases) == "qq:2"
        assert eng.resolve_subject_value("self", {"self": "我"}, {}) == "self"
        # 真实同名用户：名字唯一匹配仍归用户；重名不猜
        names2 = {"qq:1": "助手", "qq:2": "AI"}
        aliases2 = {"助手": {"qq:1"}, "AI": {"qq:2"}}
        assert eng.resolve_subject_value("助手", names2, aliases2) == "qq:1"
        assert eng.resolve_subject_value("AI", names2, aliases2) == "qq:2"

    def test_relation_endpoints_self_and_dedup(self):
        eng = e.Engine(self.store, lambda: c.Settings(), lambda *a: None, None, None)
        rels = eng.resolve_relations(
            [
                {"subject": "self", "predicate": "朋友", "object": "小明"},
                {"subject": "self", "predicate": "朋友", "object": "小明"},
                {"subject": "self", "predicate": "是", "object": "self"},
            ],
            {"qq:1": "小明"},
            {"小明": {"qq:1"}},
        )
        assert rels == [
            {"subject": "self", "predicate": "朋友", "object": "qq:1"}
        ]

    def test_normalize_fact_subjects_and_fields(self):
        recs = self.add_records(["user", "assistant"])
        user_rec, bot_rec = recs[0], recs[1]
        self.add_fact(subject="我", content="我喜欢猫", source_ids=[bot_rec])
        self.add_fact(subject="bot", content="机器人喜欢猫", source_ids=[bot_rec])
        i3 = self.add_fact(
            subject="qq:u",
            content="小明喜欢狗",
            source_ids=[user_rec],
            tags=["a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m"],
            relations=[{"subject": "self", "predicate": "朋友", "object": "qq:u"}],
        )
        report = self.store.normalize_fact_subjects()
        assert report["facts"] == 2
        subjects = {f["content"]: f["subject"] for f in self.store.facts(self.sid)}
        assert subjects["我喜欢猫"] == "self"
        assert subjects["机器人喜欢猫"] == "self"
        # simulate legacy oversized tags (new writes are already normalised)
        with self.store.connect() as db:
            db.execute(
                "UPDATE facts SET tags=? WHERE id=?",
                (json.dumps(["t%d" % n for n in range(20)]), i3),
            )
        fields = self.store.normalize_fact_fields()
        assert fields["facts"] == 1
        assert len(next(f for f in self.store.facts(self.sid) if f["content"] == "小明喜欢狗")["tags"]) <= 12

class TestMetaRefusalSummary(Base):
    def test_meta_refusal_summary_is_classified_pure_ooc(self):
        text = "该条消息内容涉及未成年人的不当性相关内容，按规则不予记录，未提取任何事实。"
        verdict = h.classify_archive_summary(text)
        assert verdict["ooc"] is True and verdict["pure"] is True
        assert verdict["meta_refusal"] is True
        assert verdict["clean"] == ""

    def test_normal_summary_not_meta_refusal(self):
        assert not h.is_meta_refusal_summary("聊了猫。用户说今天很开心。")
        assert not h.is_meta_refusal_summary("用户说不要记录这件事。")

    def test_meta_refusal_archive_is_scanned_as_pure(self):
        self.store.capture(self.sid, "a1", [
            {"role": "user", "content": "聊了猫", "time": 1.0, "users": ["qq:u"]},
            {"role": "assistant", "content": "好", "time": 2.0, "users": ["qq:u"], "speaker_id": "bot"},
        ])
        rows = [r for r in self.store.active(self.sid) if r["level"] == 0]
        arch = self.store.compress(
            self.sid, rows, 1,
            {"summary": "该条消息内容涉及未成年人的不当性相关内容，按规则不予记录，未提取任何事实。", "facts": []},
        )
        report = self.store.ooc_cleanup(apply=False, detail=True)
        item = next(x for x in report["items"] if x["id"] == arch)
        assert item["kind"] == "archive" and item["tier"] == "pure"
        assert report["archives"]["pure"] >= 1

class TestTagCap(Base):
    def test_add_fact_identical_fingerprint_does_not_grow_tags(self):
        f1 = self.add_fact(
            subject="qq:u", content="用户喜欢猫",
            tags=["a", "b", "c", "d", "e", "f", "g"],
        )
        f2 = self.add_fact(
            subject="qq:u", content="用户喜欢猫",
            tags=["h", "i", "j", "k", "l", "m", "n"],
        )
        assert f1 == f2
        row = self.store.facts(self.sid)[0]
        assert len(row["tags"]) == 12

    def test_merge_facts_caps_tags_and_relations(self):
        i1 = self.add_fact(subject="qq:u", content="用户喜欢猫", tags=list("abcdefghijkl"))
        i2 = self.add_fact(subject="qq:u", content="用户喜欢猫咪", tags=list("mnopqrstuvwx"))
        merged = self.store.merge_facts(i1, [i2], "用户喜欢猫", "重复")
        row = next(f for f in self.store.facts(self.sid) if f["id"] == merged)
        assert len(row["tags"]) <= 12
        assert len(row["relations"]) <= 20

    def test_audit_normalizes_tags(self):
        i1 = self.add_fact(subject="qq:u", content="用户喜欢猫")
        row = self.store.facts(self.sid)[0]
        self.store.audit(
            [row],
            {
                "actions": [
                    {
                        "action": "correct",
                        "target_id": i1,
                        "source_ids": [i1],
                        "content": "用户喜欢猫",
                        "reason": "规范",
                        "tags": ["t%d" % n for n in range(20)],
                    }
                ]
            },
        )
        got = self.store.facts(self.sid)[0]
        assert len(got["tags"]) == 12


class TestCrossCategoryMerge(Base):
    def test_cross_category_candidates_and_write_merge(self):
        i1 = self.add_fact(
            subject="self", category="commitment",
            content="我拒绝帮初心黑进学习通后台，表示只听武哥的",
        )
        i2 = self.add_fact(
            subject="self", category="self",
            content="我拒绝帮初心黑进学习通后台，表示只听武哥的",
        )
        cands = self.store.similar_facts(
            self.sid, "self", "commitment", "我拒绝帮初心黑进学习通后台，表示只听武哥的",
            limit=5, min_score=0.25, cross_category_threshold=0.4,
        )
        assert {c[1]["id"] for c in cands} >= {i2}

        cfg = c.Settings(
            fact_merge_enabled=True, fact_merge_evidence=False,
            ooc_filter_enabled=False, model_retries=0,
        )

        async def model(*args):
            payload = args[-1]
            group = payload["groups"][0]
            first, second = group["facts"][0], group["facts"][1]
            assert {f["category"] for f in group["facts"]} == {"commitment", "self"}
            assert group.get("categories") == ["commitment", "self"]
            assert "category" not in group
            return json.dumps(
                {
                    "groups": [
                        {
                            "target_id": first["id"],
                            "source_ids": [first["id"], second["id"]],
                            "action": "merge",
                            "category": "commitment",
                            "content": "我拒绝帮初心黑进学习通后台，表示只听武哥的",
                            "reason": "重复",
                        }
                    ]
                },
                ensure_ascii=False,
            )

        eng = e.Engine(self.store, lambda: cfg, model, None, None)
        flagged = run(eng.queue_fact_merges(self.sid, 0))
        assert flagged >= 1
        run(eng.merge_facts(self.sid))
        facts = self.store.facts(self.sid)
        assert len(facts) == 1, facts
        assert facts[0]["category"] == "commitment"


class TestCompressFilter(Base):
    def test_compress_filters_ooc_fact_and_keeps_subject_self(self):
        self.add_records(["user", "assistant", "user", "assistant"])
        cfg = c.Settings(
            compress_batch_mode="records", threshold=4, batch_size=2,
            probability=1.0, ooc_filter_enabled=True, model_retries=0,
        )

        async def model(*args):
            payload = args[-1]
            rec_ids = [r["id"] for r in payload["records"]]
            return json.dumps(
                {
                    "summary": "聊了些事",
                    "facts": [
                        {
                            "category": "commitment",
                            "subject": "我",
                            "content": "我拒绝帮初心黑进学习通后台，表示只听武哥的",
                            "reason": "原话",
                            "scenario": "群聊",
                            "tags": ["拒绝"],
                            "relations": [],
                            "source_ids": [rec_ids[1]],
                            "importance": 5,
                        },
                        {
                            "category": "self",
                            "subject": "我",
                            "content": "我喜欢猫",
                            "reason": "原话",
                            "scenario": "日常",
                            "tags": ["猫"],
                            "relations": [],
                            "source_ids": [rec_ids[1]],
                            "importance": 5,
                        },
                    ],
                },
                ensure_ascii=False,
            )

        eng = e.Engine(self.store, lambda: cfg, model, None, None)
        run(eng.compress(self.sid))
        facts = self.store.facts(self.sid)
        assert [f["content"] for f in facts] == ["我喜欢猫"]
        assert facts[0]["subject"] == "self"


class TestCleanup(Base):
    def test_scan_and_apply_soft_delete(self):
        recs = self.add_records(["assistant", "user"])
        bot_rec = recs[0]
        user_rec = recs[1]
        bad_self = self.add_fact(
            subject="self", content="我拒绝写某类内容", source_ids=[bot_rec], tags=["拒绝"]
        )
        bad_pref = self.add_fact(
            subject="qq:u", category="preference",
            content="我拒绝帮初心黑进学习通后台，表示只听武哥的",
            source_ids=[bot_rec],
        )
        good_user = self.add_fact(
            subject="qq:u", content="用户拒绝了我的邀请", source_ids=[user_rec]
        )
        good_pref = self.add_fact(
            subject="qq:u", category="preference", content="用户不喜欢吃辣",
            source_ids=[user_rec],
        )
        gray = self.add_fact(
            subject="qq:u", content="她拒绝写某类内容", source_ids=[user_rec]
        )
        self.store.capture(self.sid, "arch", [
            {"role": "user", "content": "聊天原文", "time": 9.0, "users": ["qq:u"]}
        ])
        rows = [r for r in self.store.active(self.sid) if r["level"] == 0]
        self.store.compress(self.sid, rows, 1, {"summary": "助手表示做不了，换一个别的。", "facts": []})
        arch = [r for r in self.store.active(self.sid) if r["level"] >= 1][0]
        self.store.capture(self.sid, "arch2", [
            {"role": "user", "content": "另一段", "time": 10.0, "users": ["qq:u"]}
        ])
        rows2 = [r for r in self.store.active(self.sid) if r["level"] == 0]
        self.store.compress(self.sid, rows2, 1, {"summary": "聊了猫。助手表示做不了。", "facts": []})
        mixed = [r for r in self.store.active(self.sid) if r["level"] >= 1 and r["id"] != arch["id"]][0]
        perm = self.store.memorize(
            self.sid, "我拒绝写某类内容", ["qq:u"], 1.0, 1.0
        )

        preview = self.store.ooc_cleanup(apply=False)
        assert preview["facts"]["tier_a"] == 2
        assert preview["facts"]["tier_b"] >= 1
        assert preview["archives"]["pure"] >= 1
        assert preview["archives"]["mixed"] >= 1

        applied = self.store.ooc_cleanup(apply=True)
        assert applied["removed"]["facts"] == 2
        assert applied["removed"]["archives"] >= 1
        alive = {f["id"] for f in self.store.facts(self.sid)}
        assert bad_self not in alive
        assert bad_pref not in alive
        assert good_user in alive and good_pref in alive
        assert gray in alive  # ambiguous stays for audit
        assert self.store.get(arch["id"], include_deleted=True)["deleted"] == 1
        assert self.store.get(mixed["id"], include_deleted=True)["deleted"] == 0
        assert self.store.get(perm, include_deleted=True)["deleted"] == 0
        with self.store.connect() as db:
            v = db.execute(
                "SELECT count(*) FROM versions WHERE target=?", (bad_self,)
            ).fetchone()[0]
        assert v >= 1
        again = self.store.ooc_cleanup(apply=True)
        assert again["removed"]["facts"] == 0
        assert again["removed"]["archives"] == 0


class TestGrayReview(Base):
    def test_gray_candidates_exclude_recently_audited_and_audit_can_retract(self):
        self.add_records(["user"])
        user_rec = self.store.active(self.sid)[0]["id"]
        gray = self.add_fact(
            subject="qq:u", content="她拒绝写某类内容", source_ids=[user_rec]
        )
        rows = self.store.ooc_gray_facts(limit=5)
        assert [r["id"] for r in rows] == [gray]

        async def model(*args):
            payload = args[-1]
            fid = payload["facts"][0]["id"]
            return json.dumps(
                {
                    "actions": [
                        {
                            "action": "retract",
                            "target_id": fid,
                            "source_ids": [fid],
                            "reason": "失态残留",
                        }
                    ]
                },
                ensure_ascii=False,
            )

        cfg = c.Settings(audit_enabled=True, model_retries=0)
        eng = e.Engine(self.store, lambda: cfg, model, None, None)
        counts = run(eng.audit(self.sid, candidates=rows))
        assert counts["retract"] == 1
        assert self.store.facts_by_ids([gray], include_deleted=True)[0]["deleted"] == 1
        assert self.store.ooc_gray_facts(limit=5) == []


class TestArchiveRewrite(Base):
    def test_mixed_archive_preview_apply_and_parent_content_sync(self):
        self.store.capture(self.sid, "a1", [
            {"role": "user", "content": "聊了猫", "time": 1.0, "users": ["qq:u"]},
            {"role": "assistant", "content": "好", "time": 2.0, "users": ["qq:u"], "speaker_id": "bot"},
        ])
        rows = [r for r in self.store.active(self.sid) if r["level"] == 0]
        l1 = self.store.compress(
            self.sid, rows, 1,
            {"summary": "聊了猫。助手表示做不了。", "facts": []},
        )
        # wrap L1 into an L2 archive so parent content embeds L1 summary
        self.store.compress(
            self.sid, [self.store.get(l1)], 2,
            {"summary": "上层概括", "facts": []},
        )
        with self.store.connect() as db:
            l2 = db.execute(
                "SELECT id,content FROM records WHERE level=2 ORDER BY created DESC LIMIT 1"
            ).fetchone()
        assert "助手表示做不了" in l2["content"]
        assert [r["id"] for r in self.store.ooc_mixed_archives(5)] == [l1]

        async def model(*args):
            return json.dumps({"summary": "聊了猫。"}, ensure_ascii=False)

        cfg = c.Settings(model_retries=0)
        eng = e.Engine(self.store, lambda: cfg, model, None, None)
        preview = run(eng.rewrite_mixed_archive("", preview=True))
        assert preview["preview"] is True and preview["id"] == l1
        assert preview["new"] == "聊了猫。"
        by_id = run(eng.rewrite_mixed_archive(l1, preview=True))
        assert by_id["id"] == l1 and by_id["new"] == "聊了猫。"
        assert self.store.get(l1)["summary"] == "聊了猫。助手表示做不了。"

        applied = run(eng.rewrite_mixed_archive(l1, preview=False))
        assert applied["changed"] is True
        assert self.store.get(l1)["summary"] == "聊了猫。"
        with self.store.connect() as db:
            parent = db.execute("SELECT content FROM records WHERE id=?", (l2["id"],)).fetchone()
            assert "助手表示做不了" not in parent["content"]
            assert "聊了猫。" in parent["content"]
            versions = db.execute(
                "SELECT count(*) FROM versions WHERE kind='record' AND target=?", (l1,)
            ).fetchone()[0]
        assert versions >= 1


class TestUserFirstPersonNormalization(Base):
    def test_user_only_first_person_subject_goes_to_speaker_not_self(self):
        recs = self.add_records(["user", "assistant"])
        user_rec, bot_rec = recs[0], recs[1]
        user_fact = self.add_fact(
            subject="我", content="我今年十八岁", source_ids=[user_rec]
        )
        bot_fact = self.add_fact(
            subject="我", content="我喜欢猫", source_ids=[bot_rec]
        )
        report = self.store.normalize_fact_subjects()
        assert report["facts"] >= 2
        subjects = {f["content"]: f["subject"] for f in self.store.facts(self.sid)}
        assert subjects["我今年十八岁"] == "qq:u"
        assert subjects["我喜欢猫"] == "self"


class TestSourceBasedExtraction(Base):
    def test_unresolved_alias_word_falls_back_to_source_speaker(self):
        self.add_records(["user", "assistant", "user", "assistant"])
        cfg = c.Settings(
            compress_batch_mode="records", threshold=4, batch_size=2,
            probability=1.0, ooc_filter_enabled=False, model_retries=0,
        )

        async def model(*args):
            payload = args[-1]
            r_user = next(x["id"] for x in payload["records"] if not x.get("bot"))
            r_bot = next(x["id"] for x in payload["records"] if x.get("bot"))
            return json.dumps(
                {
                    "summary": "聊了些事",
                    "facts": [
                        {
                            "category": "profile", "subject": "我",
                            "content": "用户今年十八岁", "reason": "原话",
                            "scenario": "日常", "tags": [], "relations": [],
                            "source_ids": [r_user], "importance": 5,
                        },
                        {
                            "category": "preference", "subject": "我",
                            "content": "助手喜欢猫", "reason": "原话",
                            "scenario": "日常", "tags": [], "relations": [],
                            "source_ids": [r_bot], "importance": 5,
                        },
                    ],
                },
                ensure_ascii=False,
            )

        eng = e.Engine(self.store, lambda: cfg, model, None, None)
        run(eng.compress(self.sid))
        subjects = {f["content"]: f["subject"] for f in self.store.facts(self.sid)}
        assert subjects["用户今年十八岁"] == "qq:u"
        assert subjects["助手喜欢猫"] == "self"

    def test_storage_normalize_dirty_subject_by_source_role(self):
        recs = self.add_records(["user", "assistant"])
        user_rec, bot_rec = recs[0], recs[1]
        self.add_fact(subject="我", content="用户今年十八岁", source_ids=[user_rec])
        self.add_fact(subject="bot", content="助手喜欢猫", source_ids=[bot_rec])
        self.add_fact(subject="我", content="混来源不动", source_ids=[user_rec, bot_rec])
        self.store.normalize_fact_subjects()
        subjects = {f["content"]: f["subject"] for f in self.store.facts(self.sid)}
        assert subjects["用户今年十八岁"] == "qq:u"
        assert subjects["助手喜欢猫"] == "self"
        assert subjects["混来源不动"] == "我"

    def test_same_named_user_name_match_wins_over_source_fallback(self):
        recs = self.add_records(["assistant"])
        bot_rec = recs[0]
        self.store.observe_name("qq:1", "助手", context=self.sid)
        self.add_fact(subject="助手", content="关于某个用户", source_ids=[bot_rec])
        self.store.normalize_fact_subjects()
        subjects = {f["content"]: f["subject"] for f in self.store.facts(self.sid)}
        assert subjects["关于某个用户"] == "qq:1"

class TestLLMDisplayLabels(Base):
    def test_reserved_self_label_and_duplicate_users(self):
        ident = importlib.import_module("alife_hygiene_test.identity")
        items = [
            {"id": "self", "name": "我"},
            {"id": "qq:1", "name": "小明", "aliases": ["明仔"]},
            {"id": "qq:2", "name": "小明", "aliases": ["小明"]},
            {"id": "qq:3", "name": "你（自己）", "aliases": ["你（自己）", "阿三"]},
        ]
        labels = {x["id"]: x for x in ident.llm_names(items)}
        assert labels["self"]["name"] == "你（自己）"
        assert labels["qq:1"]["name"] == "小明(qq:1)"
        assert labels["qq:2"]["name"] == "小明(qq:2)"
        assert labels["qq:3"]["name"] == "你（自己）(qq:3)"
        assert labels["qq:3"]["aliases"] == ["阿三"]
        assert labels["qq:2"]["aliases"] == []
        assert labels["qq:1"]["aliases"] == ["明仔"]

    def test_unique_names_keeps_custom_self_label_for_backend(self):
        ident = importlib.import_module("alife_hygiene_test.identity")
        out = ident.unique_names([
            {"id": "self", "name": "助手自己"},
            {"id": "qq:1", "name": "小明"},
            {"id": "qq:2", "name": "小明"},
        ])
        labels = {x["id"]: x["name"] for x in out}
        assert labels == {
            "self": "助手自己",
            "qq:1": "小明(qq:1)",
            "qq:2": "小明(qq:2)",
        }

    def test_resolver_accepts_display_suffix_labels(self):
        eng = e.Engine(self.store, lambda: c.Settings(), lambda *a: None, None, None)
        names = {"qq:1": "小明", "qq:2": "小明"}
        aliases = {"小明": {"qq:1", "qq:2"}}
        assert eng.resolve_subject_value("小明(qq:1)", names, aliases) == "qq:1"
        assert eng.resolve_subject_value("小明(qq:2)", names, aliases) == "qq:2"
        # 无后缀的同名裸名字不猜
        assert eng.resolve_subject_value("小明", names, aliases) == "小明"
        # 中文称呼不再按词义归 self
        assert eng.resolve_subject_value("我", names, aliases) == "我"

    def test_storage_normalize_strips_display_suffix(self):
        self.store.observe_name("qq:1", "小明", context=self.sid)
        self.store.observe_name("qq:2", "小明", context=self.sid)
        self.add_fact(subject="小明(qq:1)", content="一号小明")
        self.add_fact(subject="小明(qq:2)", content="二号小明")
        self.store.normalize_fact_subjects()
        subjects = {f["content"]: f["subject"] for f in self.store.facts(self.sid)}
        assert subjects["一号小明"] == "qq:1"
        assert subjects["二号小明"] == "qq:2"

class TestOocSkipPersistence(Base):
    def test_skip_hides_from_scan_until_revision_changes(self):
        recs = self.add_records(["assistant"])
        fact = self.add_fact(
            subject="self", content="我拒绝写某类内容", source_ids=[recs[0]]
        )
        report = self.store.ooc_cleanup(apply=False, detail=True)
        assert any(x["id"] == fact for x in report["items"])
        item = next(x for x in report["items"] if x["id"] == fact)
        self.store.ooc_skip_set("fact", fact, item["revision"], "keep")
        hidden = self.store.ooc_cleanup(apply=False, detail=True)
        assert all(x["id"] != fact for x in hidden["items"])
        assert hidden["skipped"] >= 1
        # old bulk cleanup must not delete a row the user kept
        cleaned = self.store.ooc_cleanup(apply=True)
        assert cleaned["removed"]["facts"] == 0
        with self.store.connect() as db:
            assert db.execute(
                "SELECT deleted FROM facts WHERE id=?", (fact,)
            ).fetchone()["deleted"] == 0
        shown = self.store.ooc_cleanup(apply=False, detail=True, include_skipped=True)
        assert any(x["id"] == fact for x in shown["items"])
        # content/revision change -> comes back in default scan
        self.store.edit(
            "fact", fact, None,
            {"content": "我拒绝写另一类内容"},
            "test change",
        )
        again = self.store.ooc_cleanup(apply=False, detail=True)
        assert any(x["id"] == fact for x in again["items"])

    def test_skip_archive_and_reject_stale_revision(self):
        self.store.capture(self.sid, "a1", [
            {"role": "user", "content": "聊了猫", "time": 1.0, "users": ["qq:u"]},
            {"role": "assistant", "content": "好", "time": 2.0, "users": ["qq:u"], "speaker_id": "bot"},
        ])
        rows = [r for r in self.store.active(self.sid) if r["level"] == 0]
        l1 = self.store.compress(
            self.sid, rows, 1,
            {"summary": "聊了猫。助手表示做不了。", "facts": []},
        )
        report = self.store.ooc_cleanup(apply=False, detail=True)
        item = next(x for x in report["items"] if x["id"] == l1)
        self.store.ooc_skip_set("archive", l1, item["revision"], "skip")
        assert all(x["id"] != l1 for x in self.store.ooc_cleanup(False, detail=True)["items"])
        try:
            self.store.ooc_skip_set("archive", l1, item["revision"] + 1, "skip")
            assert False, "stale revision must be rejected"
        except ValueError:
            pass

class TestOocScanDetails(Base):
    def test_detail_scan_items_include_evidence_and_why(self):
        recs = self.add_records(["assistant", "user"])
        bot_rec, user_rec = recs[0], recs[1]
        bad = self.add_fact(
            subject="self",
            content="我拒绝写某类内容",
            source_ids=[bot_rec],
        )
        gray = self.add_fact(
            subject="qq:u",
            content="她拒绝写某类内容",
            source_ids=[user_rec],
        )
        report = self.store.ooc_cleanup(apply=False, detail=True)
        assert report["facts"]["tier_a"] == 1
        assert report["facts"]["tier_b"] == 1
        items = {x["id"]: x for x in report["items"]}
        bad_item = items[bad]
        assert bad_item["tier"] == "bad" and bad_item["kind"] == "fact"
        assert bad_item["subject_name"] == "我"
        assert bad_item["why"] and bad_item["evidence"]
        assert bad_item["evidence"][0]["text"]
        gray_item = items[gray]
        assert gray_item["tier"] == "gray"
        assert "用户" in gray_item["why"]
        # read-only scan does not delete anything
        assert bad in {f["id"] for f in self.store.facts(self.sid)}

    def test_gray_ids_bypass_recent_audit_cutoff(self):
        recs = self.add_records(["user"])
        gray = self.add_fact(
            subject="qq:u",
            content="她拒绝写某类内容",
            source_ids=[recs[0]],
        )
        with self.store.connect() as db:
            db.execute(
                "UPDATE facts SET audited=? WHERE id=?",
                (time.time(), gray),
            )
        assert self.store.ooc_gray_facts(limit=5) == []
        rows = self.store.ooc_gray_facts(limit=5, ids=[gray])
        assert [r["id"] for r in rows] == [gray]
