"""Tests for Operations Coordinator Meta-Agent, Backup API Channel,
Main/Coordinator verification decoupling, circuit breakers, and guidance scheduling."""
import os
from threading import Event
from unittest.mock import patch

import app
import coordinator as coordinator_mod
import engine
import openai_api
import research_records
import verification
from test_resume import LocalJobTestCase, PLAN, ROLES, publication


COORD_ROLES = {**ROLES, "coordinator": {"model": "coord-fast", "effort": "low"}}
BACKUP_CHANNEL = {
    "base": "https://backup.example.com/v1",
    "key": "backup-key-1234567890",
    "model": "backup-model",
    "effort": "",
}


class CoordinatorTests(LocalJobTestCase):
    def test_optional_coordinator_role_not_auto_assigned_and_backup_alias(self):
        entries = [
            openai_api.describe({"id": "gpt-5"}),
            openai_api.describe({"id": "gpt-4o-mini"}),
        ]
        suggested = openai_api.assign(entries)
        self.assertNotIn("coordinator", suggested)

        base_body = {
            "base_url": "https://primary.example.com/v1",
            "api_key": "primary-key-1234567890",
            "task": "# Topic\nTest task",
            "roles": {r: {"model": "gpt-5", "effort": "high"} for r in engine.ROLES},
        }
        # 1) Omitting coordinator works
        _, roles1, _, _, _, search1, _ = app.config(base_body)
        self.assertNotIn("coordinator", roles1)
        self.assertIsNone(search1)

        # 2) Blank coordinator model is treated as disabled (user chooses explicitly)
        body_blank = {
            **base_body,
            "roles": {**base_body["roles"], "coordinator": {"model": "", "effort": ""}},
            "backup": {
                "base_url": "https://backup.example.com/v1",
                "api_key": "backup-key-1234567890",
                "model": "backup-model",
            },
        }
        _, roles2, _, _, _, search2, _ = app.config(body_blank)
        self.assertNotIn("coordinator", roles2)
        self.assertEqual(search2["model"], "backup-model")
        self.assertEqual(search2["base"], "https://backup.example.com/v1")

        # 3) Explicit coordinator model is preserved
        body_set = {
            **base_body,
            "roles": {**base_body["roles"], "coordinator": {"model": "coord-fast", "effort": "low"}},
        }
        _, roles3, _, _, _, _, _ = app.config(body_set)
        self.assertEqual(roles3["coordinator"], {"model": "coord-fast", "effort": "low"})

    def test_backup_channel_handles_literature_web_fallback_and_coordinator_failover(self):
        job = engine.Job(
            self.root, "# Test Kerr Problem\nProve uniqueness.", COORD_ROLES,
            "primary-key-1234567890", 1, "https://primary.example.com/v1",
            search=BACKUP_CHANNEL, primary_web_capable=True,
        )
        seen_calls = []

        def fake_respond(key, base, setting, instructions, payload, web=False, *args, **kwargs):
            seen_calls.append((base, setting["model"], web))
            if base == "https://primary.example.com/v1" and web:
                raise openai_api.WebUnavailable("primary endpoint has no web_search", 400)
            if base == "https://primary.example.com/v1" and setting["model"] == "coord-fast":
                raise openai_api.APIError("无法连接 primary.example.com (ConnectionResetError)", 502)
            if base == "https://backup.example.com/v1" and web:
                return {"search_summary": "found via backup", "papers": [], "_web_searched": True, "_web_sources": []}
            if base == "https://backup.example.com/v1" and setting["model"] == "backup-model":
                return {
                    "title": "Kerr 唯一性研究",
                    "subtitle_md": "判定 Kerr 族中 \\(\\mathbf{b}=\\mathbf{0}\\) 唯一性。",
                    "tags": ["广义相对论", "Killing 张量"],
                    "stage_headline": "备用通道已接管展示编排。",
                }
            raise AssertionError(f"Unexpected call: {base} {setting}")

        with patch("openai_api.respond", side_effect=fake_respond):
            lit_reply = job.ask("literature", "search", {"q": 1}, web=True, limit=2000)
            self.assertTrue(lit_reply["_web_searched"])
            display = job.coordinator.curate_display(stage="planning", async_run=False)

        self.assertEqual(display["source"], "coordinator")
        self.assertIn("\\(\\mathbf{b}=\\mathbf{0}\\)", display["subtitle_md"])
        self.assertEqual(job.coordinator.public_state()["channel"], "backup")
        # Both primary attempts happened and failed over cleanly to backup
        self.assertEqual(seen_calls[0][0], "https://primary.example.com/v1")
        self.assertEqual(seen_calls[1], ("https://backup.example.com/v1", "backup-model", True))
        self.assertEqual(seen_calls[2], ("https://primary.example.com/v1", "coord-fast", False))
        self.assertEqual(seen_calls[3], ("https://backup.example.com/v1", "backup-model", False))

    def test_l1_auto_retry_recovers_transient_connection_reset_without_manual_wait(self):
        job = engine.Job(
            self.root, "# Test", COORD_ROLES,
            "primary-key-1234567890", 1, "https://primary.example.com/v1",
            search=BACKUP_CHANNEL,
        )
        job.update(plan=PLAN, literature={"papers": []})
        job.checkpoint(phase="research")
        worker_attempts = 0

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            nonlocal worker_attempts
            if setting["model"] in ("coord-fast", "backup-model"):
                if "分诊" in instructions:
                    return {
                        "level": "L1_transient",
                        "action": "retry_backoff",
                        "delay_seconds": 15,
                        "throttle_concurrency": False,
                        "diagnosis": "网关连接重置，自动退避重试。",
                        "repair_hint": "",
                    }
                return {
                    "title": "测试任务",
                    "subtitle_md": "自动恢复验证。",
                    "tags": ["测试"],
                    "stage_headline": "运行中",
                }
            if instructions == engine.WORKER:
                worker_attempts += 1
                if worker_attempts <= 2:
                    raise openai_api.APIError("无法连接 agi.tongji.edu.cn (ConnectionResetError)", 502)
            if instructions.startswith(verification.REVIEW_PLAN_MATH):
                refs = [s["id"] for s in payload["source_index"]]
                return {
                    "rationale": "small proof",
                    "obligations": [{"id": "O1", "claim": "test claim", "source_refs": refs, "assumptions": []}],
                    "units": [{"id": "U1", "title": "test check", "question": "verify test claim",
                               "obligation_ids": ["O1"], "source_refs": refs, "depends_on": [], "complexity": "trivial"}],
                }
            return self.fake(key, base, setting, instructions, payload, *args, **kwargs)

        with patch.dict(os.environ, {"SYZYGY_COORDINATOR_RETRY_DELAYS": "0,0,0"}), \
                patch("openai_api.respond", side_effect=respond), \
                patch("paper.write_paper", side_effect=lambda j, **kw: publication(j)):
            job.run()

        self.assertEqual(job.state["status"], "inconclusive")
        self.assertEqual(worker_attempts, 3)
        self.assertEqual(len(job.state["facts"]), 1)
        self.assertGreaterEqual(job.coordinator.public_state()["total_heals"], 2)
        self.assertEqual(job.coordinator.public_state()["diagnoses"], {})

    def test_l3_circuit_breaker_isolates_failed_route_while_sibling_continues(self):
        job = engine.Job(
            self.root, "# Test Two Routes", COORD_ROLES,
            "primary-key-1234567890", 1, "https://primary.example.com/v1",
            search=BACKUP_CHANNEL,
        )
        two_plan = {
            **PLAN,
            "routes": [
                {"title": "正向证明", "assignment": "broken-route"},
                {"title": "反向检验", "assignment": "healthy-route"},
            ],
        }
        job.update(plan=two_plan, literature={"papers": []})
        job.checkpoint(phase="research")
        healthy_done = Event()

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if setting["model"] in ("coord-fast", "backup-model"):
                if "分诊" in instructions:
                    return {
                        "level": "L1_transient",
                        "action": "retry_backoff",
                        "delay_seconds": 15,
                        "throttle_concurrency": False,
                        "diagnosis": "网关持续断连，已尝试退避恢复。",
                        "repair_hint": "",
                    }
                return {
                    "title": "双线容错测试",
                    "subtitle_md": "单线故障隔离。",
                    "tags": ["容错"],
                    "stage_headline": "反向检验持续推进",
                }
            if instructions == engine.WORKER and payload.get("assignment") == "broken-route":
                raise openai_api.APIError("无法连接 agi.tongji.edu.cn (ConnectionResetError)", 502)
            if instructions.startswith(verification.REVIEW_PLAN_MATH):
                refs = [s["id"] for s in payload["source_index"]]
                return {
                    "rationale": "small proof",
                    "obligations": [{"id": "O1", "claim": "test claim", "source_refs": refs, "assumptions": []}],
                    "units": [{"id": "U1", "title": "test check", "question": "verify test claim",
                               "obligation_ids": ["O1"], "source_refs": refs, "depends_on": [], "complexity": "trivial"}],
                }
            result = self.fake(key, base, setting, instructions, payload, *args, **kwargs)
            if instructions == engine.VERIFIER and payload["candidate"]["id"].endswith("worker-2"):
                healthy_done.set()
            return result

        with patch.dict(os.environ, {"SYZYGY_COORDINATOR_RETRY_DELAYS": "0,0,0"}), \
                patch("openai_api.respond", side_effect=respond), \
                patch("paper.write_paper", side_effect=lambda j, **kw: publication(j)):
            thread = self.run_thread(job)
            # worker-1 trips circuit breaker after 3 auto-retries and isolates into waiting retry
            action = self.wait_retry(job, "worker-1")
            # Meanwhile healthy sibling worker-2 ran to completion and accepted its fact!
            self.wait(healthy_done)
            self.assertIn("worker-1", job.coordinator.public_state()["diagnoses"])
            self.assertTrue(action["waiting"])
            job.pause(mode="finish")
            thread.join(5)

        self.assertEqual(len(job.state["facts"]), 1)
        self.assertTrue(job.state["facts"][0]["id"].endswith("worker-2"))

    def test_decoupled_verification_planning_compiles_complexity_without_main_budget_math(self):
        job = engine.Job(
            self.root, "# Test Decoupled", COORD_ROLES,
            "primary-key-1234567890", 1, "https://primary.example.com/v1",
        )
        job.update(plan=PLAN, literature={"papers": []})
        job.save_worker({"id": "worker-1", "title": "正向证明", "assignment": "prove"}, round=1, attempt=1)
        review_input = {
            "task": "# Test Decoupled",
            "candidate": {"id": "S-1-worker-1", "scope": "partial", "statement": "Lemma A", "argument": "Step 1\nStep 2", "dependencies": []},
            "accepted_dependencies": [],
        }
        flow = verification.ReviewFlow(job, "worker-1", review_input, 38000)
        main_prompts = []

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if setting["model"] == "coord-fast":
                return {"title": "t", "subtitle_md": "s", "tags": ["a"], "stage_headline": "h"}
            if instructions.strip().startswith(verification.REVIEW_PLAN_MATH.strip()[:25]):
                main_prompts.append(payload)
                self.assertNotIn("recent_budget_outcomes", payload)
                return {
                    "rationale": "纯数学拆解：先验基础引理再验主步。",
                    "obligations": [
                        {"id": "O1", "claim": "验证声明与步骤1", "source_refs": ["claim", "L1"], "assumptions": []},
                        {"id": "O2", "claim": "验证步骤2", "source_refs": ["L2"], "assumptions": ["O1"]},
                    ],
                    "units": [
                        {"id": "U1", "title": "引理1", "question": "检查步骤1", "obligation_ids": ["O1"], "source_refs": ["claim", "L1"], "depends_on": [], "complexity": "trivial"},
                        {"id": "U2", "title": "主推步", "question": "检查步骤2", "obligation_ids": ["O2"], "source_refs": ["L2"], "depends_on": ["U1"], "complexity": "deep"},
                    ],
                }
            if instructions.strip().startswith(verification.UNIT_VERIFIER.strip()[:25]):
                obls = [o["id"] for o in payload["obligations"]]
                return {
                    "verdict": "accept",
                    "checked_obligations": obls,
                    "findings": [{"obligation_id": oid, "evidence": "verified"} for oid in obls],
                    "feedback": "ok",
                    "needs_split": False,
                }
            if instructions.strip().startswith(verification.OVERALL_VERIFIER.strip()[:25]):
                obls = [o["id"] for o in payload["obligations"]]
                return {
                    "verdict": "accept",
                    "target_met": False,
                    "checked_obligations": obls,
                    "feedback": "all verified",
                    "checks": {
                        "coverage_complete": True, "assumptions_checked": True,
                        "dependency_chain_checked": True, "composition_checked": True, "scope_checked": True,
                    },
                }
            raise AssertionError(f"Unexpected prompt: {instructions[:80]}")

        with patch("openai_api.respond", side_effect=respond):
            final = flow.run(route="dag")

        self.assertEqual(final["verdict"], "accept")
        self.assertEqual(len(main_prompts), 1)
        compiled_units = flow.state["plan"]["units"]
        self.assertEqual(compiled_units["U1"]["complexity"], "trivial")
        self.assertEqual(compiled_units["U2"]["complexity"], "deep")
        self.assertGreaterEqual(compiled_units["U1"]["output_tokens"], 2048)
        self.assertGreater(compiled_units["U2"]["output_tokens"], compiled_units["U1"]["output_tokens"])

    def test_guidance_scheduling_hard_deadline_and_strategic_sync_to_main(self):
        job = engine.Job(
            self.root, "# Test Guidance", COORD_ROLES,
            "primary-key-1234567890", 3, "https://primary.example.com/v1",
        )
        job.update(plan=PLAN, literature={"papers": []})
        job.checkpoint(phase="research")
        worker = {"id": "worker-1", "title": "正向证明", "assignment": "prove"}
        job.save_worker(worker, round=1, attempt=1, stage="worker", mode="repair", context={"round": 1})

        # Coordinator tries to defer way past the user's hard deadline (proposes Round 99),
        # but Kernel MUST clamp inject_round to deadline_round = 3 (min_inject=2, max_wait=2 -> deadline=3)!
        def coord_respond(*args, **kwargs):
            return {
                "targets": ["worker-1"],
                "schedule": {"worker-1": {"inject_round": 99, "rationale": "想推迟很久"}},
                "strategic_sync": True,
                "summary": "安排在修补完成后注入。",
            }

        with patch("openai_api.respond", side_effect=coord_respond):
            item = job.add_user_guidance(
                "direction", "改用能量估计路径",
                delivery_mode="deadline", max_wait_rounds=2, target_scope="auto",
            )

        self.assertEqual(item["deadline_rounds"]["worker-1"], 3)
        self.assertEqual(item["schedule"]["worker-1"]["inject_round"], 3)
        self.assertTrue(item["strategic_sync"])

        # Round 2: not yet at scheduled round 3 (nor deadline 3) -> deferred
        job.save_worker(worker, round=2, attempt=1, stage="worker", mode="normal", context=None)
        job.recovery["workers"]["worker-1"].pop("round_guidance", None)
        g2 = job.guidance_for_round("worker-1", 2)
        self.assertEqual(g2, [])

        # Round 3: hits hard deadline -> MUST be injected!
        job.save_worker(worker, round=3, attempt=1, stage="worker", mode="normal", context=None)
        job.recovery["workers"]["worker-1"].pop("round_guidance", None)
        g3 = job.guidance_for_round("worker-1", 3)
        self.assertEqual(len(g3), 1)
        self.assertEqual(g3[0]["id"], "H-1")

        # Main Agent strategic queue received the direction sync!
        synced = job.coordinator.pop_strategic_guidance()
        self.assertEqual(len(synced), 1)
        self.assertEqual(synced[0]["type"], "direction")

    def test_record_lookup_typo_suggestion_and_coordinator_pause_summary(self):
        facts = {
            "F-1-worker-1": {
                "id": "F-1-worker-1", "statement": "S", "argument": "## [P-MainLemma]\nProof.",
                "replay": "print(1)", "replay_command": "python a.py",
            }
        }
        lookup = research_records.RecordLookup(facts, {}, {}, None)
        suggestions = coordinator_mod.suggest_record_ids("F-1-worker-1:repla", lookup)
        self.assertIn("F-1-worker-1:replay", suggestions)

        job = engine.Job(
            self.root, "# Test Pause", COORD_ROLES,
            "primary-key-1234567890", 1, "https://primary.example.com/v1",
            search=BACKUP_CHANNEL,
        )
        captured = {"reasoning_text": "working on tensor identity", "output_text": "", "text_truncated": False}
        raw_path = job.path / "checkpoints" / "worker-1" / "stream.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text("{}", encoding="utf-8")

        def respond(key, base, setting, instructions, payload, *args, **kwargs):
            if base == "https://primary.example.com/v1":
                raise openai_api.APIError("primary down", 503)
            return {"summary": "通过备用通道完成的快速暂停续接笔记。"}

        with patch("openai_api.respond", side_effect=respond):
            job.save_pause_note("worker-1", "id-1", "worker", {"a": 1}, captured,
                                job._key, job._base, job.roles["worker"], raw_path)

        note = job.recovery["pause_notes"]["worker-1"]
        self.assertEqual(note["source"], "coordinator")
        self.assertFalse(note["verified"])
        self.assertIn("备用通道", note["summary"])

    def test_corrupt_control_placeholder_rejected_and_bilingual_plan_display(self):
        bad_resp = {
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text":
                '{"statement": "固定潮汐方向 \\u001b[?] 等价", "argument": "proof"}'}]}],
        }
        with self.assertRaises(openai_api.ModelOutputError):
            openai_api.parse_response(bad_resp, False)

        bad_fffd = {
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text":
                '{"statement": "Bad char \ufffd here"}'}]}],
        }
        with self.assertRaises(openai_api.ModelOutputError):
            openai_api.parse_response(bad_fffd, False)

        # Clean plan with bilingual display_i18n
        raw_plan = {
            "mode": "binary",
            "target": "Prove uniqueness of b=0.",
            "milestones": ["M1"],
            "search_questions": ["Q1"],
            "routes": [
                {"title": "正向证明", "assignment": "prove"},
                {"title": "反向检验", "assignment": "counterexample"},
            ],
            "display_i18n": {
                "source_lang": "zh",
                "zh": {"title": "Kerr 潮汐唯一性", "subtitle_md": "判定 \\(\\mathbf{b}=0\\)。", "tags": ["广义相对论"]},
                "en": {"title": "Kerr Tidal Uniqueness", "subtitle_md": "Determine \\(\\mathbf{b}=0\\).", "tags": ["General Relativity"]},
            },
        }
        plan = engine.normalize_plan(raw_plan)
        self.assertEqual(plan["display_i18n"]["en"]["title"], "Kerr Tidal Uniqueness")
        job = engine.Job(self.root, "# Kerr 潮汐唯一性\nTest", ROLES, "fake-key-12345", 1, "https://example.com/v1")
        job.update(plan=plan)
        disp = job.coordinator.curate_display(stage="literature", async_run=False)
        self.assertEqual(disp["zh"]["title"], "Kerr 潮汐唯一性")
        self.assertEqual(disp["en"]["title"], "Kerr Tidal Uniqueness")
        self.assertEqual(disp["en"]["tags"], ["General Relativity"])

