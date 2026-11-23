import unittest
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper


def paragraph(text):
    return {"type": "paragraph", "text": text}


class PaperStructureTests(unittest.TestCase):
    def manuscript(self):
        sections = [
            {"id": "Intro", "title": "引言", "blocks": [
                {"type": "theorem", "key": "Main", "blocks": [
                    paragraph("对所有实数，平方非负。"), paragraph("等号恰在零点取得。"),
                ]},
            ]},
            {"id": "Derivation", "title": "证明", "blocks": [
                {"type": "proof", "key": "MainProof", "proves": "Main", "blocks": [
                    paragraph("于是"),
                    {"type": "equation", "text": r"x^2=|x|^2\ge0."},
                    paragraph("等号恰在零点取得。"),
                ]},
            ]},
            {"id": "End", "title": "结论", "blocks": [
                paragraph("非负性及其等号条件见 [[Derivation]]。"),
            ]},
        ]
        return paper.index_blocks([
            {**section, "blocks": paper.checked_blocks(section["blocks"], {})} for section in sections
        ])

    def test_theorem_and_proof_render_as_whole_objects(self):
        sections = self.manuscript()
        self.assertFalse(paper.structure_issues(sections))
        tex = paper.render_tex("验证稿", sections, {}, abstract="示例。", keywords=["证明", "公式", "排版"],
                               partial=False, reviewed=True)
        theorem = tex.split(r"\begin{theorem}", 1)[1].split(r"\end{theorem}", 1)[0]
        proof = tex.split(r"\begin{proof}", 1)[1].split(r"\end{proof}", 1)[0]
        self.assertIn("等号恰在零点取得。", theorem)
        self.assertIn(r"\ref{stmt:Main}", proof)
        self.assertIn(r"x^2=|x|^2\ge0.", proof)
        self.assertIn("等号恰在零点取得。", proof)
        self.assertIn(r"\ref{sec:Derivation}", tex)
        self.assertIn(r"\section{结论}", tex)

    def test_checks_detect_premature_proof_closure_and_invalid_target(self):
        sections = self.manuscript()
        proof = deepcopy(sections[1]["blocks"][0])
        proof["blocks"] = proof["blocks"][:1]
        with self.assertRaisesRegex(ValueError, "未收束"):
            paper.checked_blocks([proof], {})
        sections[1]["blocks"][0]["proves"] = "Missing"
        issues = paper.structure_issues(sections)
        self.assertTrue(any(issue["block_id"] == "Derivation.B1" for issue in issues))

    def test_invalid_proof_key_is_replaced_without_rewriting_the_proof(self):
        draft = self.manuscript()
        original = draft[1]["blocks"][0]
        original["key"] = "TopSourceCoefficientsProof"
        trial = deepcopy(draft)
        self.assertEqual(paper.normalize_proof_keys(trial, {}), 1)
        replacement = trial[1]["blocks"][0]
        self.assertRegex(replacement["key"], r"^[A-Za-z][A-Za-z0-9_]{0,23}$")
        self.assertEqual(replacement, {**original, "key": replacement["key"]})
        self.assertEqual(paper.normalize_proof_keys(trial, {}), 0)
        self.assertFalse(paper.inspect_draft(trial, {})[2])
        self.assertFalse(paper.structure_issues(trial))

        draft[0]["blocks"][0]["key"] = replacement["key"]
        self.assertEqual(paper.normalize_proof_keys(draft, {}), 1)
        self.assertNotEqual(draft[1]["blocks"][0]["key"], replacement["key"])

    def test_conclusion_rejects_a_proof_even_through_revision(self):
        sections = self.manuscript()
        proof = deepcopy(sections[1]["blocks"][0])
        body = sections[-1]["blocks"]
        body.append({**proof, "id": "End.B2"})
        issues = paper.structure_issues(sections)
        self.assertTrue(any("结论节" in issue["problem"] and issue["block_id"] == "End.B2" for issue in issues))
        with self.assertRaisesRegex(ValueError, "修订整个"):
            paper.corrections_from({"replacements": [{"block_id": "Derivation.B1", "blocks": [paragraph("一句话。")]}]},
                                   {"Derivation.B1"}, {}, {"Derivation.B1": proof})

    def test_conclusion_has_no_paragraph_or_character_limit(self):
        sections = self.manuscript()
        conclusion = sections[-1]["blocks"]
        conclusion.extend(paragraph("该参数范围内的分类汇总见 [[Derivation]]。" * 12) for _ in range(5))
        self.assertGreater(sum(len(block["text"]) for block in conclusion), 750)
        self.assertIsNone(paper.conclusion_issue(conclusion))

    def test_revision_restores_proof_wrapper_around_returned_children(self):
        sections = self.manuscript()
        proof = sections[1]["blocks"][0]
        block_id = proof["id"]
        children = [paragraph("由下式可见。"), proof["blocks"][1], proof["blocks"][2]]
        reply = {"replacements": [{"block_id": block_id, "blocks": children}]}
        changes = paper.corrections_from(reply, {block_id}, {}, {block_id: proof})

        revised = changes[block_id][0]
        self.assertEqual((revised["type"], revised["key"], revised["proves"]),
                         (proof["type"], proof["key"], proof["proves"]))
        self.assertEqual(revised["blocks"], paper.checked_blocks(children, {}, nested=True))
        self.assertEqual(reply["replacements"][0]["blocks"], children)

    def test_wide_display_wrap_preserves_each_equation_and_tag(self):
        first = r"\alpha=" + r"\frac{a+b}{c+d}+" * 9 + "1"
        second = r"\beta=" + r"\frac{d-c}{a+b}+" * 9 + "2"
        rendered = paper.display_math(first + r"\qquad " + second + r"\tag{3}")
        self.assertEqual(rendered, r"\begin{gathered}" + first + r" \\ " + second + r"\end{gathered}\tag{3}")

    def test_external_statement_requires_evidence_inside_its_object(self):
        stmt = {"type": "lemma", "key": "External", "basis": "external",
                "blocks": [paragraph("外部结果。")]}
        with self.assertRaisesRegex(ValueError, "出处"):
            paper.checked_blocks([stmt], {})
        sources = {"L1": {"title": "Example record", "locators": {"L1-P1": "Section 1"}}}
        stmt["blocks"][0].update(text="外部结果 [L1]。", citations=[
            {"source_id": "L1", "locator": "L1-P1", "claim": "外部结果"},
        ])
        blocks = paper.checked_blocks([stmt], sources)
        self.assertEqual(paper.bibliography([{"blocks": blocks}], sources), {"L1": "Example record"})

    def test_floor_and_misplaced_citation_are_accepted_without_rewriting(self):
        formula = r"q=\left\lfloor\frac{p-1}{d}\right\rfloor"
        passage = r"使用 \(" + formula + r"\) 与相应判据 [L1]。"
        ref = {"source_id": "L1", "locator": "L1-P1", "claim": passage.replace("\\", r"\\")}
        sections = [{"id": "Intro", "title": "引言"}]
        reply = {"sections": [{"id": "Intro", "blocks": [paragraph(passage)]}], "citations": [ref]}
        sources = {"L1": {"locators": {"L1-P1": "Theorem 2.1"}}}
        draft, bound = paper.draft_from(reply, sections, sources)
        checked, _, issues = paper.inspect_draft(draft, sources)
        self.assertEqual(bound, 1)
        self.assertFalse(issues)
        self.assertEqual(checked[0]["blocks"][0]["text"], passage)
        self.assertEqual(checked[0]["blocks"][0]["citations"][0]["claim"], passage)
        self.assertEqual(paper.math_tex(formula), formula)
        self.assertEqual(paper.math_tex(r"\lceil x\rceil"), r"\lceil x\rceil")
        self.assertEqual(paper.math_tex("⌊x⌋"), r"\lfloor x\rfloor ")
        self.assertEqual(paper.prose_tex("⌊x⌋"), r"\ensuremath{\lfloor}x\ensuremath{\rfloor}")
        self.assertIsNone(paper.math_tex(r"\input{source}"))

        for blocks, locator in (([paragraph(passage)] * 2, "L1-P1"), ([paragraph(passage)], "missing")):
            ambiguous = {"sections": [{"id": "Intro", "blocks": blocks}],
                         "citations": [{**ref, "locator": locator}]}
            draft, bound = paper.draft_from(ambiguous, sections, sources)
            self.assertEqual(bound, 0)
            self.assertEqual(len(paper.inspect_draft(draft, sources)[2]), len(blocks))

    def test_format_repair_batches_problems_and_leaves_valid_objects_alone(self):
        sections = [{"id": "Intro", "title": "引言"}, {"id": "Body", "title": "证明"}]
        stable = paragraph("已通过的内容。")
        intro = paragraph("使用题设的判据 [L1]。")
        proof = {"type": "proof", "key": "MainProof", "proves": "Main", "blocks": [
            paragraph(r"令 \(\unknown x\)，并取 \(\bad y\)。"),
            {"type": "equation", "text": r"\unsupported"}, paragraph("论证结束。"),
        ]}
        draft = {"sections": [{"id": "Intro", "blocks": [stable, intro]},
                              {"id": "Body", "blocks": [proof]}]}
        fixed_intro = {**intro, "citations": [
            {"source_id": "L1", "locator": "P1", "claim": "使用题设的判据"}
        ]}
        fixed_proof = {**proof, "blocks": [
            paragraph(r"取 \(x,y\)。"), {"type": "equation", "text": "x=y"}, paragraph("论证结束。")
        ]}
        changes = {"replacements": [{"block_id": "Intro.B2", "block": fixed_intro},
                                    {"block_id": "Body.B1", "block": fixed_proof}]}
        calls = []

        class Job:
            def ask(self, role, instruction, context, **kwargs):
                calls.append((instruction, context))
                return draft if instruction == paper.WRITE else changes

            def retry_operation(self, actor, operation):
                return operation()

            def pause_boundary(self):
                pass

            def event(self, *args):
                pass

            def mail(self, *args):
                pass

        published = paper.write_draft(Job(), {}, sections, "paper-writing", 12000,
                                      {"L1": {"locators": {"P1": "Page 1"}}})
        self.assertEqual([instruction for instruction, _ in calls], [paper.WRITE, paper.DRAFT_REPAIR])
        repair = calls[1][1]
        self.assertEqual(repair["objects"], {"Intro.B2": intro, "Body.B1": proof})
        self.assertEqual(len(repair["issues"][1]["problems"]), 3)
        self.assertEqual(published[0]["blocks"][0]["text"], stable["text"])
        self.assertEqual(published[1]["blocks"][0]["proves"], "Main")
        changes["replacements"][0]["block"] = paragraph("使用题设的判据。")
        with self.assertRaisesRegex(ValueError, "遗漏了原文引文"):
            paper.draft_edits(changes, repair["objects"])

    def test_layout_diagnostics_point_to_the_whole_proof_and_ignore_external_files(self):
        tex = "% agent-object: Intro.B1\n定理正文\n% agent-object: Derivation.B1\n证明正文\n"
        with TemporaryDirectory() as folder:
            root = Path(folder)
            build = root / "paper-build"
            build.mkdir()
            (build / "paper.log").write_text(
                "Overfull \\hbox (10.0pt too wide) in paragraph at lines 4--4\n"
                "Overfull \\hbox (1.0pt too wide) in paragraph at lines 2--2\n", encoding="utf-8")
            (build / "compile.log").write_text(
                "./paper.tex:4: Missing delimiter inserted.\n"
                "package.sty:4: Undefined control sequence.\n", encoding="utf-8")
            for message in ("PDF 排版验收未通过", "XeLaTeX 编译失败"):
                issues = paper.layout_issues(root, tex, message, {"Intro.B1", "Derivation.B1"})
                self.assertEqual([issue["block_id"] for issue in issues], ["Derivation.B1"])
            self.assertFalse(paper.layout_issues(root, tex, "未检测到 XeLaTeX", {"Derivation.B1"}))

    def test_citation_source_alias_is_normalized_without_weakening_validation(self):
        source = {"L1": {"locators": {"P38": "Theorem 2.1"}}}
        ref = {"source": "L1", "locator": "P38", "claim": "使用 Fedder 判据"}
        block = {**paragraph("使用 Fedder 判据 [L1]。"), "citations": [ref]}
        checked = paper.checked_block(block, source)
        self.assertEqual(checked["citations"], [
            {"source_id": "L1", "locator": "P38", "claim": "使用 Fedder 判据"},
        ])
        for invalid in ({**ref, "source_id": "L2"}, {**ref, "locator": "P39"},
                        {**ref, "claim": "与本段无关"}):
            with self.assertRaises(ValueError):
                paper.checked_block({**block, "citations": [invalid]}, source)

    def test_unchanged_format_errors_stop_after_alternative_strategy(self):
        section = {"id": "Intro", "title": "引言"}
        block = {"type": "equation", "text": r"\unknown"}
        repair_calls = []

        class Job:
            def ask(self, role, instruction, data, **kwargs):
                if instruction == paper.WRITE:
                    return {"sections": [{**section, "blocks": [block]}]}
                repair_calls.append(data)
                return {"replacements": [{"block_id": "Intro.B1", "block": block}]}

            def retry_operation(self, actor, operation):
                return operation()

            def pause_boundary(self):
                pass

            def event(self, *args):
                pass

            def mail(self, *args):
                pass

        with self.assertRaisesRegex(ValueError, r"已停滞.+Intro\.B1"):
            paper.write_draft(Job(), {}, [section], "paper-writing", 12000, {})
        self.assertEqual(len(repair_calls), 2)
        self.assertIn("strategy", repair_calls[-1])


if __name__ == "__main__":
    unittest.main()
