"""Mining review test cases from merged PRs: offline, with a local git repo and recorded API payloads."""
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "mining"
sys.path.insert(0, str(ROOT / "scripts"))
import mine_review_cases as mine  # noqa: E402

GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.com",
           "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.com"}
MISSING = "f" * 40


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = mine.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


def comment(login, body, commit, at, kind="Bot"):
    return {"login": login, "kind": kind, "at": at, "body": body, "commit": commit}


class Repo:
    """A local git repo with a base commit and a three-commit PR whose last commit fixes queue.py."""

    def __init__(self, root):
        self.dir = Path(root)
        self.git("init", "-q", "-b", "main")
        self.write("queue.py", "".join(f"line {i}\n" for i in range(20)))
        self.write("worker.py", "work\n")
        self.base = self.commit("base")
        self.write("queue.py", "".join(f"changed {i}\n" for i in range(20)))
        self.first = self.commit("feature")
        self.write("worker.py", "work\nmore\n")
        self.reviewed = self.commit("feature part two")
        self.write("queue.py", "".join(f"fixed {i}\n" for i in range(20)))
        self.fix = self.commit("fix review findings")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.dir), *args], check=True, capture_output=True,
                              text=True, env=GIT_ENV).stdout.strip()

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def commits(self):
        chain = [(self.first, self.base), (self.reviewed, self.first), (self.fix, self.reviewed)]
        return [{"oid": oid, "parents": [parent], "parent_count": 1} for oid, parent in chain]


def thread(path, first, *replies, line=3):
    return {"path": path, "line": line, "side": "RIGHT", "resolved": True, "comments": [first, *replies]}


def full_pr(repo, number=7):
    r = repo.reviewed
    reply = comment("dev-a", "Fixed in the next commit.", r, "2026-01-02T00:00:00Z", "User")
    return {
        "number": number, "title": "Fictional queue change", "url": f"https://example.com/pull/{number}",
        "merged_at": "2026-01-03T00:00:00Z", "author": "dev-a", "truncated": False, "commits": repo.commits(),
        "threads": [
            thread("queue.py", comment("bot-one", "**P1** retry never stops", r, "2026-01-01T01:00:00Z"), reply),
            thread("queue.py", comment("bot-two", "P2 off-by-one on the cap", r, "2026-01-01T02:00:00Z"), reply),
            thread("worker.py", comment("bot-one", "P2 worker leaks", r, "2026-01-01T03:00:00Z"), reply),
            thread("queue.py", comment("bot-one", "P2 nobody answered", r, "2026-01-01T04:00:00Z")),
            thread("queue.py", comment("person-b", "This drops the last item", r, "2026-01-01T05:00:00Z",
                                       "User"), reply),
            thread("queue.py", comment("dev-a", "note to self", r, "2026-01-01T06:00:00Z", "User"), reply),
            thread("queue.py", comment("bot-one", "P3 rename this", r, "2026-01-01T07:00:00Z"), reply),
            thread("queue.py", comment("other-bot", "P1 unrelated bot", r, "2026-01-01T08:00:00Z"), reply),
        ],
    }


class MiningTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "repo").mkdir()
        self.repo = Repo(self.root / "repo")

    def fetched(self, prs):
        path = self.root / "fetched.json"
        meta = {"repo": "example-org/example-repo", "since": "2026-01-01", "until": "2026-01-31"}
        path.write_text(json.dumps({"meta": meta, "prs": prs}), encoding="utf-8")
        return path

    def extend(self, pr, oid):
        pr["commits"].append({"oid": oid, "parents": [pr["commits"][-1]["oid"]], "parent_count": 1})

    def build(self, prs, *extra):
        out = self.root / "packets.jsonl"
        code, stdout, stderr = run("build", "--input", self.fetched(prs), "--repo-dir", self.repo.dir,
                                   "--label-source", "bot-one=bot-one", "--label-source", "Bot-Two=bot-two",
                                   "--out", out, *extra)
        rows = mine.read_jsonl(out) if out.exists() else []
        return code, stdout, stderr, rows


class BuildTest(MiningTestBase):
    def test_keeps_threads_the_author_confirmed_and_a_later_commit_fixed(self):
        code, _, _, rows = self.build([full_pr(self.repo)], "--severities", "P1,P2")
        self.assertEqual(code, 0)
        [packet] = rows
        self.assertEqual(packet["id"], "example-org-example-repo-pr7")
        self.assertEqual((packet["base_sha"], packet["prefix_head_sha"], packet["final_head_sha"]),
                         (self.repo.base, self.repo.reviewed, self.repo.fix))
        self.assertEqual(packet["prefix_changed_lines"], 41)
        self.assertEqual(sorted(packet["files"]), ["queue.py", "worker.py"])
        self.assertEqual([(t["thread"], t["label_source"], t["severity"]) for t in packet["threads"]],
                         [(0, "bot-one", "P1"), (1, "bot-two", "P2")])
        self.assertIn("fixed 0", packet["threads"][0]["later_diff"])
        self.assertEqual(packet["threads"][0]["fix_commits"], [self.repo.fix])
        reasons = {t["thread"]: t["excluded_reason"] for t in packet["excluded_threads"]}
        self.assertEqual(reasons, {2: "path not changed at the merged head", 3: "no author reply"})
        self.assertIsNone(packet["transcripts"])
        self.assertEqual(packet["provenance"]["label_sources"], ["bot-one", "bot-two"])

    def test_severity_filter_is_optional(self):
        _, _, _, [packet] = self.build([full_pr(self.repo)])
        self.assertEqual([t["thread"] for t in packet["threads"]], [0, 1, 6])

    def test_human_reviewers_count_only_when_named_and_never_the_author(self):
        _, _, _, [packet] = self.build([full_pr(self.repo)], "--severities", "P1,P2", "--human-source", "human")
        # The severity filter applies to named sources only; the human thread has no badge.
        self.assertEqual([t["thread"] for t in packet["threads"]], [0, 1, 4])
        _, _, _, [packet] = self.build([full_pr(self.repo)], "--human-source", "human")
        sources = {t["thread"]: t["label_source"] for t in packet["threads"]}
        self.assertEqual(sources[4], "human")
        self.assertNotIn(5, sources)
        self.assertNotIn(7, sources)

    def test_the_severity_filter_keys_on_how_the_reviewer_matched(self):
        # person-b is named, so the filter applies, though the source name equals --human-source.
        _, _, _, [packet] = self.build([full_pr(self.repo)], "--severities", "P1,P2", "--human-source", "human",
                                       "--label-source", "person-b=human")
        self.assertEqual([t["thread"] for t in packet["threads"]], [0, 1])
        self.assertEqual(mine.label_source(comment("person-b", "x", "c", "t", "User"), "dev-a",
                                           {"person-b": "human"}, "human"), ("human", "named"))
        self.assertEqual(mine.label_source(comment("person-c", "x", "c", "t", "User"), "dev-a", {}, "human"),
                         ("human", "human"))

    def test_funnel_names_why_each_pr_was_dropped(self):
        def variant(number, **change):
            pr = full_pr(self.repo, number)
            pr.update(change)
            return pr

        repo = self.repo
        merge = repo.commits()
        merge[0] = {**merge[0], "parent_count": 2}
        missing = [{"oid": MISSING, "parents": [repo.base], "parent_count": 1}, *repo.commits()[1:]]
        prs = [
            full_pr(repo, 1),
            variant(2, truncated=True),
            variant(3, threads=full_pr(repo)["threads"][:1]),
            variant(4, commits=merge),
            variant(5, commits=repo.commits()[:2]),
            variant(6, commits=missing),
        ]
        for t in prs[5]["threads"]:
            t["comments"][0]["commit"] = MISSING
        code, stdout, _, rows = self.build(prs, "--severities", "P1,P2")
        self.assertEqual(code, 0)
        self.assertEqual([r["pr"] for r in rows], [1])
        for reason in ("API lists truncated", "too few labelled threads", "merge commit before the reviewed commit",
                       "no commits after the reviewed commit", "pinned commit missing from the local clone"):
            self.assertRegex(stdout, rf"\b1  {re.escape(reason)}")
        _, stdout, _, rows = self.build([full_pr(repo)], "--max-lines", "40")
        self.assertEqual(rows, [])
        self.assertIn("change size out of range", stdout)

    def test_a_merge_after_the_review_is_not_a_fix(self):
        pr = full_pr(self.repo)
        pr["commits"][-1]["parent_count"] = 2
        _, stdout, _, rows = self.build([pr], "--severities", "P1,P2")
        self.assertEqual(rows, [])
        self.assertIn("too few confirmed-and-fixed threads", stdout)

    def test_the_author_never_labels_their_own_pr_even_as_a_named_source(self):
        _, _, _, [packet] = self.build([full_pr(self.repo)], "--label-source", "dev-a=dev-a")
        self.assertNotIn(5, [t["thread"] for t in packet["threads"]])

    def test_a_bot_suffix_on_the_login_is_ignored(self):
        code, _, _ = run("build", "--input", self.fetched([full_pr(self.repo)]), "--repo-dir", self.repo.dir,
                         "--label-source", "bot-one[bot]=bot-one", "--label-source", "bot-two=bot-two",
                         "--severities", "P1,P2", "--out", self.root / "p.jsonl")
        self.assertEqual(code, 0)
        [packet] = mine.read_jsonl(self.root / "p.jsonl")
        self.assertEqual([t["label_source"] for t in packet["threads"]], ["bot-one", "bot-two"])

    def test_the_pre_fix_head_is_the_earliest_reviewed_commit_in_pr_order(self):
        pr = full_pr(self.repo)
        first, reply = self.repo.first, pr["threads"][0]["comments"][1]
        # Posted later in time, but on an earlier commit.
        pr["threads"] += [
            thread("queue.py", comment("bot-one", "P1 late look at the first commit", first, "2026-01-01T09:00:00Z"),
                   reply),
            thread("queue.py", comment("bot-two", "P2 another one", first, "2026-01-01T10:00:00Z"), reply)]
        _, _, _, [packet] = self.build([pr], "--severities", "P1,P2")
        self.assertEqual(packet["prefix_head_sha"], self.repo.first)
        self.assertEqual(packet["prefix_changed_lines"], 40)
        self.assertEqual([t["thread"] for t in packet["threads"]], [8, 9])
        others = [t["thread"] for t in packet["excluded_threads"] if t["excluded_reason"] == "posted on another commit"]
        self.assertEqual(others, [0, 1, 2, 3])
        self.assertEqual(packet["threads"][0]["fix_commits"], [self.repo.fix])

    def test_a_fix_that_was_reverted_is_not_a_fix(self):
        pr = full_pr(self.repo)
        self.repo.write("queue.py", "".join(f"changed {i}\n" for i in range(20)))
        self.extend(pr, self.repo.commit("revert the fix"))
        _, stdout, _, rows = self.build([pr], "--severities", "P1,P2")
        self.assertEqual(rows, [])
        self.assertIn("too few confirmed-and-fixed threads", stdout)

    def test_a_reverted_fix_does_not_count_when_other_edits_survive(self):
        pr = full_pr(self.repo)
        fixed = (self.repo.dir / "queue.py").read_text(encoding="utf-8")
        self.repo.write("queue.py", "".join(f"changed {i}\n" for i in range(20)))
        self.extend(pr, self.repo.commit("revert the fix"))
        self.repo.write("queue.py", "".join(f"changed {i}\n" for i in range(20)) + "unrelated tail\n")
        self.extend(pr, self.repo.commit("unrelated edit"))
        self.assertNotEqual(fixed, (self.repo.dir / "queue.py").read_text(encoding="utf-8"))
        _, stdout, _, rows = self.build([pr], "--severities", "P1,P2")
        self.assertEqual(rows, [])
        self.assertIn("too few confirmed-and-fixed threads", stdout)
        fix, revert, unrelated = (c["oid"] for c in pr["commits"][2:])
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, revert, unrelated], "queue.py"), [fix, revert])
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, unrelated], "queue.py"), [])

    def test_two_separate_indentation_changes_are_not_a_revert(self):
        self.repo.write("ws.py", "def f():\n  return 1\n")
        start = self.repo.commit("two spaces")
        self.repo.write("ws.py", "def f():\n    return 1\n")
        four = self.repo.commit("four spaces")
        self.repo.write("ws.py", "def f():\n\treturn 1\n")
        tab = self.repo.commit("a tab")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [four, tab], "ws.py"), [])
        self.repo.write("ws.py", "def f():\n    return 1\n")
        back = self.repo.commit("back to four spaces")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [four, tab, back], "ws.py"), [tab, back])
        self.assertTrue(start)

    def test_a_reindented_nearby_line_does_not_hide_a_revert(self):
        self.repo.write("ctx.py", "# limit\nCAP = 1\n")
        self.repo.commit("start")
        self.repo.write("ctx.py", "# limit\nCAP = 2\n")
        fix = self.repo.commit("the fix")
        self.repo.write("ctx.py", "    # limit\nCAP = 2\n")
        reindent = self.repo.commit("reindent the comment")
        self.repo.write("ctx.py", "    # limit\nCAP = 1\n")
        revert = self.repo.commit("undo the fix")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, reindent, revert], "ctx.py"), [fix, revert])

    def test_a_change_that_keeps_the_new_final_newline_is_not_an_exact_revert(self):
        self.repo.write("eof.txt", "cap 1")
        self.repo.commit("no final newline")
        self.repo.write("eof.txt", "cap 2\n")
        fix = self.repo.commit("the fix, with a final newline")
        self.repo.write("eof.txt", "cap 1\n")
        partial = self.repo.commit("the old text, but the newline stays")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, partial], "eof.txt"), [])
        self.repo.write("eof.txt", "cap 2\n")
        again = self.repo.commit("the fix again")
        self.repo.write("eof.txt", "cap 1")
        self.repo.commit("drop the newline too")
        undo = self.repo.git("rev-parse", "HEAD")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, undo], "eof.txt"), [fix, undo])
        self.assertTrue(again)

    def test_a_revert_of_only_the_executable_bit_is_detected(self):
        script = self.repo.dir / "run.sh"
        self.repo.write("run.sh", "echo hi\n")
        script.chmod(0o644)
        self.repo.commit("not executable")
        script.chmod(0o755)
        fix = self.repo.commit("make it executable")
        script.chmod(0o644)
        revert = self.repo.commit("undo the mode change")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, revert], "run.sh"), [fix, revert])

    def test_the_inverse_edit_at_another_place_is_not_a_revert(self):
        self.repo.write("limits.py", "a\ncap = 1\nb\nc\ncap = 2\nd\n")
        self.repo.commit("two limits")
        self.repo.write("limits.py", "a\ncap = 2\nb\nc\ncap = 2\nd\n")
        fix = self.repo.commit("raise the first limit")
        self.repo.write("limits.py", "a\ncap = 2\nb\nc\ncap = 1\nd\n")
        other = self.repo.commit("lower the second limit")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, other], "limits.py"), [])

    def test_a_revert_is_found_after_its_place_moved(self):
        def commit(text):
            self.repo.write("moved.py", text)
            return self.repo.commit("edit")

        commit("a\nb\nrisky\nc\nd\n")
        fix = commit("a\nb\nc\nd\n")  # the fix only deletes a line
        above = commit("new 1\nnew 2\na\nb\nc\nd\n")
        revert = commit("new 1\nnew 2\na\nb\nrisky\nc\nd\n")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, above, revert], "moved.py"), [fix, revert])

    def test_a_revert_beside_a_line_inserted_at_the_same_place_is_found(self):
        for text in ("a\nnew\nrisky\nb\n", "a\nrisky\nnew\nb\n"):
            with self.subTest(text=text):
                self.repo.write("gap.py", "a\nrisky\nb\n")
                self.repo.commit(f"start for {text!r}")
                self.repo.write("gap.py", "a\nb\n")
                fix = self.repo.commit("delete the risky line")
                self.repo.write("gap.py", "a\nnew\nb\n")
                insert = self.repo.commit("insert where it stood")
                self.repo.write("gap.py", text)
                revert = self.repo.commit("bring the risky line back")
                self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, insert, revert], "gap.py"),
                                 [fix, revert])

    def test_a_revert_between_two_reindented_neighbours_is_found(self):
        self.repo.write("nest.py", "top\na\nrisky\nb\nend\n")
        self.repo.commit("start")
        self.repo.write("nest.py", "top\na\nb\nend\n")
        fix = self.repo.commit("delete the risky line")
        self.repo.write("nest.py", "top\n  a\n  b\nend\n")
        reindent = self.repo.commit("reindent both neighbours")
        self.repo.write("nest.py", "top\n  a\nrisky\n  b\nend\n")
        revert = self.repo.commit("bring the risky line back")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, reindent, revert], "nest.py"), [fix, revert])

    def test_each_restored_place_can_lie_on_its_own_side_of_an_insertion(self):
        def commit(letters):
            self.repo.write("sides.py", "".join(f"{c}\n" for c in letters))
            return self.repo.commit(letters)

        commit("aXbcYd")
        fix, insert, revert = commit("abcd"), commit("anbcNd"), commit("anXbcYNd")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, insert, revert], "sides.py"), [fix, revert])

    def test_a_neighbour_that_shares_a_blank_line_does_not_hide_a_revert(self):
        def commit(text):
            self.repo.write("cases.py", text)
            return self.repo.commit("edit")

        start, one, two = ("def a():\n    return 1\n", "\ndef case_1():\n    check(1)\n",
                           "\ndef case_2():\n    check(2)\n")
        commit(start)
        fix, neighbour, revert = commit(start + one), commit(start + two + one), commit(start + two)
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, neighbour, revert], "cases.py"), [fix, revert])
        # The other way round: the neighbour goes first, then the fix.
        base = commit(start + two + one)
        fix = commit(start + two)
        neighbour, revert = commit(start), commit(start + one)
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, neighbour, revert], "cases.py"), [fix, revert])
        self.assertTrue(base)

    def test_a_revert_inside_one_block_git_reports_for_both_neighbours_is_found(self):
        def commit(letters):
            self.repo.write("inside.py", "".join(f"{c}\n" for c in letters))
            return self.repo.commit(letters)

        commit("sABe")
        fix, around, revert = commit("sXYe"), commit("sXpXYqYe"), commit("sXpABqYe")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, around, revert], "inside.py"), [fix, revert])

    def test_changing_a_copy_beside_the_fix_is_not_a_revert(self):
        def commit(letters):
            self.repo.write("copy.py", "".join(f"{c}\n" for c in letters))
            return self.repo.commit(letters)

        commit("sABe")
        fix, copies, other = commit("sXYe"), commit("sXpXYqXYe"), commit("sXpABqXYe")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, copies, other], "copy.py"), [])

    def test_every_offset_of_overlapping_changes_is_tried(self):
        # Lines 2:4 overlap an insertion of three lines and a deletion of two.
        drift = [(3, 3, 3, 6), (3, 5, 6, 6)]
        self.assertEqual(list(mine.places(2, 4, drift, lambda place: True)), [2, 3, 5])
        self.assertEqual(list(mine.places(2, 4, drift, lambda place: place == 5)), [5])
        self.assertEqual(list(mine.places(2, 4, drift, lambda place: place == 4)), [4])
        self.assertEqual(list(mine.places(9, 10, drift, lambda place: True)), [10])

    def test_a_revert_of_several_places_must_restore_all_of_them(self):
        lines = [f"line {i}\n" for i in range(30)]

        def commit(**edits):
            text = list(lines)
            for key, value in edits.items():
                text[int(key[1:])] = value
            self.repo.write("many.py", "".join(text))
            return self.repo.commit(f"edit {edits}")

        commit()
        fix = commit(l3="one\ntwo\n", l12="", l25="three\n")
        half = commit(l12="", l25="three\n")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, half], "many.py"), [])
        commit(l3="one\ntwo\n", l12="", l25="three\n")
        undo = commit()
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, undo], "many.py"), [fix, undo])

    def test_unrelated_edits_to_one_path_need_no_diff(self):
        shas = []
        for i in range(6):
            self.repo.write("busy.py", f"version {i}\n")
            shas.append(self.repo.commit(f"edit {i}"))
        with mock.patch.object(mine, "changed_ranges", side_effect=AssertionError("no diff needed")):
            self.assertEqual(mine.reverted_commits(self.repo.dir, shas[1:], "busy.py"), [])

    def test_removing_a_file_the_fix_added_is_a_revert(self):
        self.repo.write("guard.py", "guard\n")
        fix = self.repo.commit("add the guard")
        (self.repo.dir / "guard.py").unlink()
        revert = self.repo.commit("remove the guard")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, revert], "guard.py"), [fix, revert])

    def test_a_git_failure_is_an_error_not_a_missing_change(self):
        with self.assertRaisesRegex(mine.MiningError, "git ls-tree"):
            mine.reverted_commits(self.repo.dir, [self.repo.fix, MISSING], "queue.py")

    def test_the_classifier_sees_the_net_change_first(self):
        _, _, _, [packet] = self.build([full_pr(self.repo)], "--severities", "P1,P2")
        later = packet["threads"][0]["later_diff"]
        self.assertTrue(later.startswith("Net change from the reviewed commit to the merged head:"))
        self.assertLess(later.index("+fixed 0"), later.index("Fix commits on this path:"))

    def long_fix(self, before, after, line):
        """The later diff of threads on one line of a file whose earlier lines changed a lot too."""
        self.repo.write("long.py", before)
        reviewed = self.repo.commit("feature")
        self.repo.write("long.py", after)
        fix = self.repo.commit("fix")
        pr = full_pr(self.repo)
        pr["commits"] = [{"oid": o, "parents": [p], "parent_count": 1}
                         for o, p in ((reviewed, self.repo.fix), (fix, reviewed))]
        reply = comment("dev-a", "Fixed.", reviewed, "2026-01-02T00:00:00Z", "User")
        pr["threads"] = [thread("long.py", comment("bot-one", f"P1 finding {i}", reviewed, "2026-01-01T01:00:00Z"),
                                reply, line=line) for i in range(2)]
        _, _, _, [packet] = self.build([pr], "--diff-cap", "1500")
        return packet["threads"][0]["later_diff"]

    def test_a_long_net_change_keeps_the_hunk_at_the_thread(self):
        before = [f"line {i}\n" for i in range(400)]
        after = [f"edited {i}\n" if i % 10 == 0 else text for i, text in enumerate(before)]
        after[350] = "the fix\n"
        later = self.long_fix("".join(before), "".join(after), 351)
        self.assertIn("+the fix", later)
        self.assertNotIn("+edited 0\n", later)
        self.assertIn("hunks shown, nearest to line 351", later)
        self.assertLessEqual(len(later), 1500)

    def test_one_long_hunk_keeps_the_text_that_replaced_the_thread_line(self):
        later = self.long_fix("".join(f"old {i}\n" for i in range(400)),
                              "".join(f"new {i}\n" for i in range(400)), 301)
        self.assertIn("-old 300\n", later)
        self.assertIn("+new 300\n", later)
        self.assertNotIn("-old 0\n", later)
        self.assertIn("[lines left out]", later)
        self.assertLessEqual(len(later), 1500)

    def test_focus_diff_handles_short_diffs_and_one_overlong_line(self):
        head = "diff --git a/x b/x\n--- a/x\n+++ b/x\n"
        short = head + "@@ -1 +1 @@\n-a\n+b\n"
        self.assertEqual(mine.focus_diff(short, 1, 500), short)
        wide = head + "@@ -1 +1 @@\n-" + "a" * 900 + "\n+b\n"
        self.assertLessEqual(len(mine.focus_diff(wide, 1, 300)), 300)
        self.assertEqual(mine.focus_diff(wide, None, 300), wide[:300])
        self.assertEqual(mine.focus_diff(wide, 1, 20), wide[:20])

    def test_focus_diff_clips_overlong_lines_at_the_thread(self):
        pad = "x" * 2000
        hunk = ("@@ -1,9 +1,9 @@\n" + "".join(f"-old {i} {pad}\n" for i in range(1, 10))
                + "".join(f"+new {i} {pad}\n" for i in range(1, 10)))
        shown = mine.focus_diff("--- a/x\n+++ b/x\n" + hunk, 8, 1500)
        self.assertIn("-old 8 ", shown)
        self.assertIn("+new 8 ", shown)
        self.assertNotIn("-old 1 ", shown)
        self.assertLessEqual(len(shown), 1500)

    def test_a_thread_beside_a_long_replaced_block_shows_the_new_text(self):
        before = [f"line {i}\n" for i in range(1, 301)]
        after = before[:50] + [f"new {i}\n" for i in range(20)] + before[150:]
        for line in (48, 50, 51, 151):
            with self.subTest(line=line):
                later = self.long_fix("".join(before), "".join(after), line)
                self.assertIn("\n+new ", later)

    def test_focus_diff_leaves_out_a_hunk_that_has_no_room(self):
        hunks = "".join(f"@@ -{n},1 +{n},1 @@\n-old {n} {'x' * 200}\n+new {n}\n" for n in (10, 40))
        shown = mine.focus_diff("--- a/x\n+++ b/x\n" + hunks, 40, 360)
        self.assertIn("[1 of 2 hunks shown", shown)
        self.assertNotIn("@@ -10", shown)
        self.assertIn("+new 40\n", shown)

    def test_focus_diff_gives_a_long_replacement_the_room_a_short_line_leaves(self):
        head = "--- a/x\n+++ b/x\n@@ -1,3 +1,3 @@\n a\n"
        for old, new in (("short", "n" * 1800 + " end"), ("o" * 1700, "n" * 1800)):
            with self.subTest(old=old[:5]):
                diff = head + f"-{old}\n+{new}\n b\n" + " tail\n" * 400
                shown = mine.focus_diff(diff, 2, 3400)
                self.assertIn("-" + old[:5], shown)
                self.assertIn("+nnn", shown)
                self.assertLessEqual(len(shown), 3400)
        self.assertIn("+" + "n" * 1800 + " end\n", mine.focus_diff(
            head + "-short\n+" + "n" * 1800 + " end\n b\n" + " tail\n" * 400, 2, 3400))

    def test_a_tiny_diff_cap_still_holds(self):
        for cap in ("0", "30"):
            _, _, _, [packet] = self.build([full_pr(self.repo)], "--severities", "P1,P2", "--diff-cap", cap)
            self.assertLessEqual(len(packet["threads"][0]["later_diff"]), int(cap))

    def test_a_cut_marks_text_left_out_before_and_after_it(self):
        body = "".join(f"-old {i}\n+new {i}\n" for i in range(1, 200))
        shown = mine.focus_diff("--- a/x\n+++ b/x\n@@ -1,199 +1,199 @@\n" + body, 100, 500)
        self.assertIn("@@ -1,199 +1,199 @@\n[lines left out]\n", shown)
        self.assertTrue(shown.endswith("\n[lines left out]\n"))
        self.assertLessEqual(len(shown), 500)

    def test_fetch_records_the_side_of_each_thread(self):
        self.assertIn(" diffSide", mine.PR_FRAGMENT)
        raw = {"number": 1, "title": "t", "url": "u", "mergedAt": "m", "author": None,
               "commits": {"totalCount": 0, "nodes": []},
               "reviewThreads": {"totalCount": 2, "nodes": [
                   {"isResolved": True, "path": "a", "line": 1, "originalLine": 1, "diffSide": side,
                    "comments": {"totalCount": 0, "nodes": []}} for side in ("LEFT", "RIGHT")]}}
        self.assertEqual([t["side"] for t in mine.normalize_pr(raw)["threads"]], ["LEFT", "RIGHT"])

    def test_focus_diff_counts_only_git_lines(self):
        body = "".join(f"-old {i} a\u2028b\u2028c\n+new {i}\n" for i in range(1, 60))
        shown = mine.focus_diff("--- a/x\n+++ b/x\n@@ -1,59 +1,59 @@\n" + body, 50, 500)
        self.assertIn("-old 50 ", shown)

    def test_a_thread_on_a_deleted_line_does_not_pick_hunks_by_its_line(self):
        pr = full_pr(self.repo)
        for side, line in (("LEFT", None), (None, None), ("RIGHT", 3)):
            for item in pr["threads"]:
                item["side"] = side
            with self.subTest(side=side), mock.patch.object(mine, "focus_diff", wraps=mine.focus_diff) as focus:
                self.build([pr], "--severities", "P1,P2")
                self.assertEqual({call.args[1] for call in focus.call_args_list}, {line})

    def test_a_path_that_looks_like_pathspec_syntax_is_read_literally(self):
        name = ":!notes.txt"
        self.repo.write(name, "a\n")
        fix = self.repo.commit("add")
        (self.repo.dir / name).unlink()
        revert = self.repo.commit("remove")
        self.assertEqual(mine.reverted_commits(self.repo.dir, [fix, revert], name), [fix, revert])

    def test_a_carriage_return_inside_a_line_is_not_a_hunk(self):
        before = "".join(f"line {i}\n" for i in range(200))
        (self.repo.dir / "cr.txt").write_bytes(before.encode())
        old = self.repo.commit("start")
        (self.repo.dir / "cr.txt").write_bytes(before.replace("line 150\n", "fix\r@@ -1 text\n").replace(
            "line 5\n", "z" * 900 + "\n").encode())
        new = self.repo.commit("fix")
        diff = mine.git(self.repo.dir, "diff", f"{old}..{new}", "--", "cr.txt")
        self.assertIn("+fix\r@@ -1 text", mine.focus_diff(diff, 151, 600))

    def test_a_fix_diff_that_is_not_utf8_does_not_abort_the_build(self):
        pr = full_pr(self.repo)
        (self.repo.dir / "queue.py").write_bytes(b"caf\xe9 au lait\n")
        self.extend(pr, self.repo.commit("windows-1252 text"))
        code, _, _, [packet] = self.build([pr], "--severities", "P1,P2")
        self.assertEqual(code, 0)
        self.assertIn("caf", packet["threads"][0]["later_diff"])

    def test_changed_paths_keep_spaces(self):
        self.repo.write("release notes.md", "notes\n")
        head = self.repo.commit("notes")
        self.assertEqual(mine.paths_changed(self.repo.dir, self.repo.fix, head), ["release notes.md"])

    def test_transcripts_link_by_pr_or_head_and_are_optional(self):
        index = self.root / "transcripts.jsonl"
        mine.write_jsonl(index, [{"repo": "example-org/example-repo", "pr": 7, "ref": "session-a"},
                                 {"head_sha": self.repo.fix, "ref": "session-b"},
                                 {"pr": 7, "ref": "no repo"}, {"repo": "other-org/example-repo", "pr": 7, "ref": "x"}])
        other = full_pr(self.repo, 8)
        code, stdout, _, rows = self.build([full_pr(self.repo), other], "--transcripts", index)
        self.assertEqual(code, 0)
        self.assertEqual(rows[0]["transcripts"], ["session-a", "session-b"])
        self.assertEqual(rows[1]["transcripts"], ["session-b"])
        self.assertIn("transcripts linked for 2 of 2", stdout)

    def test_build_needs_a_label_source(self):
        code, _, stderr = run("build", "--input", self.fetched([]), "--repo-dir", self.repo.dir,
                              "--out", self.root / "x.jsonl")
        self.assertEqual(code, 2)
        self.assertIn("--label-source", stderr)
        code, _, stderr = run("build", "--input", self.fetched([]), "--repo-dir", self.repo.dir,
                              "--label-source", "no-equals", "--out", self.root / "x.jsonl")
        self.assertEqual(code, 2)
        self.assertIn("LOGIN=SOURCE", stderr)


class FetchTest(unittest.TestCase):
    def fake(self, issue_count=3):
        calls = []

        def graphql(query, variables):
            calls.append((query, variables))
            if "search(" in query:
                page = "page2" if variables.get("after") == "CURSOR1" else "page1"
                data = json.loads((FIXTURES / f"graphql_search_{page}.json").read_text(encoding="utf-8"))
                data["search"]["issueCount"] = issue_count
                return data
            return json.loads((FIXTURES / "graphql_repository.json").read_text(encoding="utf-8"))

        return graphql, calls

    def test_fetch_paginates_and_normalizes(self):
        graphql, calls = self.fake()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fetched.json"
            args = mine.parser().parse_args(["fetch", "--repo", "example-org/example-repo", "--since", "2026-01-01",
                                             "--until", "2026-01-31", "--out", str(out)])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(mine.cmd_fetch(args, graphql), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
        self.assertIn("repo:example-org/example-repo is:pr is:merged merged:2026-01-01..2026-01-31",
                      calls[0][1]["q"])
        self.assertEqual(calls[1][1]["after"], "CURSOR1")
        self.assertIn('repository(owner: "example-org", name: "example-repo")', calls[2][0])
        # GitHub GraphQL refuses a page size above 100.
        sizes = [int(n) for q, _ in calls for n in re.findall(r"first: (\d+)", q)]
        self.assertTrue(sizes and max(sizes) <= 100, sizes)
        self.assertEqual([p["number"] for p in data["prs"]], [11, 13])
        pr11, pr13 = data["prs"]
        self.assertFalse(pr11["truncated"])
        self.assertEqual(pr11["threads"][0]["line"], 7)
        self.assertEqual(pr11["threads"][0]["comments"][0]["kind"], "Bot")
        self.assertEqual(pr11["commits"][0]["parents"], ["0" * 40])
        self.assertTrue(pr13["truncated"])
        self.assertIsNone(pr13["author"])

    def test_fetch_refuses_a_window_past_the_search_cap(self):
        graphql, calls = self.fake(issue_count=1001)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "f.json"
            args = mine.parser().parse_args(["fetch", "--repo", "a/b", "--since", "2026-01-01",
                                             "--until", "2026-12-31", "--out", str(out)])
            with self.assertRaisesRegex(mine.MiningError, "narrow the window"):
                mine.cmd_fetch(args, graphql)
            self.assertFalse(out.exists())
        self.assertFalse(any("repository(" in q for q, _ in calls))


class ClassifyAndSelectTest(MiningTestBase):
    def packets(self):
        self.build([full_pr(self.repo, 7), full_pr(self.repo, 8)], "--severities", "P1,P2")
        return self.root / "packets.jsonl"

    def classify(self, packets, mode, *extra, budget=300):
        command = f"{sys.executable} -I {FIXTURES / 'fake_classifier.py'} {mode}"
        return run("classify", "--input", packets, "--command", command, "--out-dir", self.root / "classified",
                   "--budget-seconds", budget, *extra)

    def test_classify_saves_parsed_records_and_skips_finished_ones(self):
        packets = self.packets()
        code, stdout, _ = self.classify(packets, "hard")
        self.assertEqual(code, 0)
        self.assertIn("example-org-example-repo-pr7 classified", stdout)
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr7.json").read_text(encoding="utf-8"))
        self.assertEqual(record["classification"]["area"], "queue")
        self.assertEqual(len(record["classification"]["findings"]), 2)
        code, stdout, _ = self.classify(packets, "hard")
        self.assertEqual(code, 0)
        self.assertNotIn("example-org-example-repo-pr7", stdout)

    def test_classify_records_bad_output_as_an_error(self):
        packets = self.packets()
        code, stdout, _ = self.classify(packets, "bad")
        self.assertEqual(code, 1)
        self.assertIn("classifier errors: 2", stdout)
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr8.json").read_text(encoding="utf-8"))
        self.assertEqual(record["status"], "error")
        self.assertIn("verdict", record["error"])
        code, _, _ = self.classify(packets, "fail")
        self.assertEqual(code, 1)
        code, _, _ = self.classify(packets, "medium")
        self.assertEqual(code, 0)

    def test_a_rebuilt_packet_is_classified_again(self):
        packets = self.packets()
        self.assertEqual(self.classify(packets, "hard")[0], 0)
        self.build([full_pr(self.repo, 7), full_pr(self.repo, 8)])  # no severity filter: three threads now
        code, stdout, _, _ = self.select(0)
        self.assertIn("0 classified, 2 unclassified or stale", stdout)
        code, stdout, _ = self.classify(packets, "hard")
        self.assertEqual(code, 0)
        self.assertIn("example-org-example-repo-pr7 classified", stdout)
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr7.json").read_text(encoding="utf-8"))
        self.assertEqual(len(record["classification"]["findings"]), 3)

    def test_a_fix_diff_that_is_not_utf8_is_classified_with_replacement(self):
        pr = full_pr(self.repo, 7)
        (self.repo.dir / "queue.py").write_bytes(b"caf\xe9 au lait\n")
        self.extend(pr, self.repo.commit("windows-1252 text"))
        self.build([pr, full_pr(self.repo, 8)], "--severities", "P1,P2")
        packets = self.root / "packets.jsonl"
        code, stdout, stderr = self.classify(packets, "hard")
        self.assertEqual(code, 0)
        self.assertIn("example-org-example-repo-pr7 classified", stdout)
        self.assertIn("example-org-example-repo-pr8 classified", stdout)
        self.assertRegex(stderr, r"example-org-example-repo-pr7: replaced [1-9]\d* bytes that are not UTF-8")
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr7.json").read_text(encoding="utf-8"))
        self.assertGreater(record["replaced_bytes"], 0)
        # The saved hash matches, so a rerun skips the packet instead of paying for the call again.
        code, stdout, _ = self.classify(packets, "hard")
        self.assertEqual(code, 0)
        self.assertNotIn("example-org-example-repo-pr7", stdout)

    def test_another_classifier_command_classifies_again(self):
        packets = self.packets()
        self.assertEqual(self.classify(packets, "hard")[0], 0)
        code, stdout, _ = self.classify(packets, "medium")
        self.assertEqual(code, 0)
        self.assertIn("example-org-example-repo-pr7 classified", stdout)
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr7.json").read_text(encoding="utf-8"))
        self.assertTrue(record["classifier"].endswith("medium"))

    def test_cache_records_are_written_atomically(self):
        path = self.root / "rec.json"
        path.write_text("old", encoding="utf-8")
        real_replace = os.replace
        calls = []

        def record(src, dst):
            calls.append((Path(src).read_text(encoding="utf-8"), Path(dst).read_text(encoding="utf-8")))
            real_replace(src, dst)

        mine.os.replace = record
        try:
            mine.write_atomic(path, "new")
        finally:
            mine.os.replace = real_replace
        # The record was complete in the temp file while the old one stayed in place.
        self.assertEqual(calls, [("new", "old")])
        self.assertEqual(path.read_text(encoding="utf-8"), "new")
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".rec")], [])

    def test_a_failed_write_leaves_the_old_record(self):
        path = self.root / "rec.json"
        path.write_text("old", encoding="utf-8")
        real_replace = os.replace

        def boom(src, dst):
            raise OSError("disk full")

        mine.os.replace = boom
        try:
            with self.assertRaises(OSError):
                mine.write_atomic(path, "new")
        finally:
            mine.os.replace = real_replace
        self.assertEqual(path.read_text(encoding="utf-8"), "old")
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".rec")], [])

    def test_the_budget_stops_new_calls(self):
        code, _, stderr = self.classify(self.packets(), "hard", budget=0)
        self.assertEqual(code, 1)
        self.assertIn("2 packets not classified", stderr)
        self.assertFalse((self.root / "classified" / "example-org-example-repo-pr7.json").exists())

    def test_a_missing_classifier_is_an_error_record(self):
        code, stdout, _ = run("classify", "--input", self.packets(), "--command", "no-such-classifier-command",
                              "--out-dir", self.root / "classified", "--budget-seconds", 60)
        self.assertEqual(code, 1)
        self.assertIn("classifier errors: 2", stdout)
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr7.json").read_text(encoding="utf-8"))
        self.assertIn("cannot start the classifier", record["error"])

    def test_a_descendant_holding_the_pipes_does_not_hang_the_run(self):
        packets = self.root / "one.jsonl"
        self.packets()
        mine.write_jsonl(packets, mine.read_jsonl(self.root / "packets.jsonl")[:1])
        pid_file = self.root / "escaped.pid"
        self.addCleanup(self.kill_pid_file, pid_file)
        started = time.monotonic()
        code, _, _ = self.classify(packets, f"escape {pid_file}", "--timeout", "2")
        self.assertLess(time.monotonic() - started, 25)
        self.assertEqual(code, 1)

    @staticmethod
    def kill_pid_file(path):
        try:
            os.kill(int(path.read_text(encoding="utf-8")), 9)
        except (OSError, ValueError):
            pass

    def test_sigterm_to_the_miner_stops_the_classifier(self):
        packets = self.root / "one.jsonl"
        self.packets()
        mine.write_jsonl(packets, mine.read_jsonl(self.root / "packets.jsonl")[:1])
        pid_file = self.root / "child.pid"
        self.addCleanup(self.kill_pid_file, pid_file)
        command = f"{sys.executable} -I {FIXTURES / 'fake_classifier.py'} sleep {pid_file}"
        miner = subprocess.Popen([sys.executable, "-I", str(ROOT / "scripts" / "mine_review_cases.py"), "classify",
                                  "--input", str(packets), "--command", command, "--out-dir",
                                  str(self.root / "classified"), "--budget-seconds", "120", "--timeout", "60"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(200):
            if pid_file.exists() and pid_file.read_text(encoding="utf-8"):
                break
            time.sleep(0.05)
        else:
            miner.kill()
            self.fail("the classifier never started")
        miner.terminate()
        self.assertEqual(miner.wait(timeout=20), 128 + 15)
        child = int(pid_file.read_text(encoding="utf-8"))
        for _ in range(50):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail("the classifier's child survived SIGTERM to the miner")

    def test_sigterm_while_the_classifier_starts_still_stops_it(self):
        real_popen, started = subprocess.Popen, []

        def popen_then_signal(*args, **kwargs):
            started.append(real_popen(*args, **kwargs))
            os.kill(os.getpid(), signal.SIGTERM)  # lands before run_bounded's cleanup block
            return started[-1]

        previous = signal.signal(signal.SIGTERM, mine.exit_on_sigterm)
        mine.subprocess.Popen = popen_then_signal
        try:
            with self.assertRaises(SystemExit):
                mine.run_bounded([sys.executable, "-I", str(FIXTURES / "fake_classifier.py"), "sleep",
                                  str(self.root / "unused.pid")], "prompt", 60)
        finally:
            mine.subprocess.Popen = real_popen
            signal.signal(signal.SIGTERM, previous)
        [proc] = started
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        # The classifier was killed and reaped, not left waiting on its input.
        self.assertIsNotNone(proc.returncode)
        self.assertEqual(proc.returncode, -signal.SIGKILL)

    def test_the_classifier_does_not_inherit_held_signals(self):
        code, out, _ = mine.run_bounded([sys.executable, "-I", str(FIXTURES / "fake_classifier.py"), "mask"], "", 30)
        self.assertEqual(code, 0)
        blocked = json.loads(out)["blocked"]
        self.assertNotIn(int(signal.SIGTERM), blocked)
        self.assertNotIn(int(signal.SIGINT), blocked)

    def test_a_timed_out_call_is_stopped_with_its_children(self):
        packets = self.root / "one.jsonl"
        self.packets()
        mine.write_jsonl(packets, mine.read_jsonl(self.root / "packets.jsonl")[:1])
        pid_file = self.root / "child.pid"
        started = time.monotonic()
        code, stdout, _ = self.classify(packets, f"sleep {pid_file}", "--timeout", "2")
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(code, 1)
        record = json.loads((self.root / "classified" / "example-org-example-repo-pr7.json").read_text(encoding="utf-8"))
        self.assertIn("was stopped", record["error"])
        child = int(pid_file.read_text(encoding="utf-8"))
        for _ in range(50):
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail("the classifier's child process survived the timeout")

    def test_the_rubric_lets_only_the_net_change_prove_a_fix(self):
        verdicts = mine.RUBRIC[mine.RUBRIC.index("- verdict:"):mine.RUBRIC.index("- difficulty")]
        self.assertIn("net change at the merged head", verdicts)
        self.assertIn("reply alone is not proof", verdicts)
        self.assertNotRegex(verdicts, r"(?i)\bor a reply shows\b")
        packet = mine.read_jsonl(self.packets())[0]
        self.assertIn("reply alone is not proof", mine.classify_prompt(packet))

    def test_parse_classification_rejects_incomplete_answers(self):
        good = {"area": "x", "findings": [{"idx": 0, "verdict": "not-defect"}]}
        self.assertEqual(mine.parse_classification(json.dumps(good), 1), good)
        self.assertEqual(mine.parse_classification("prefix " + json.dumps(good), 1), good)
        for bad, n in ((good, 2), ({"area": "x", "findings": [{"idx": 0, "verdict": "real-fixed"}]}, 1),
                       ({"area": "x", "findings": [{"idx": 3, "verdict": "unclear"}]}, 1),
                       ({"findings": []}, 0), ({"area": "x", "findings": [None]}, 1),
                       ):
            with self.assertRaises(mine.MiningError):
                mine.parse_classification(json.dumps({"result": json.dumps(bad)}), n)
        # Each fixture below is valid apart from the field under test, and the message names that field.
        real = {"verdict": "real-fixed", "difficulty": "hard", "root_cause": "Loop never ends."}
        for bad, n in (({"area": "x", "findings": [{"idx": 0, **real, "duplicate_of": 0}]}, 1),
                       ({"area": "x", "findings": [{"idx": 0, "verdict": "not-defect"},
                                                   {"idx": 1, **real, "duplicate_of": 0}]}, 2)):
            mine.parse_classification(json.dumps({"area": "x", "findings": [
                {k: v for k, v in f.items() if k != "duplicate_of"} for f in bad["findings"]]}), n)
            with self.assertRaisesRegex(mine.MiningError, "duplicate_of must name an earlier real-fixed"):
                mine.parse_classification(json.dumps(bad), n)
        two = [{"idx": 0, "verdict": "not-defect"}, {"idx": 1, "verdict": "not-defect"}]
        mine.parse_classification(json.dumps({"area": "x", "findings": two}), 2)
        with self.assertRaisesRegex(mine.MiningError, r"idx True is invalid"):
            mine.parse_classification(json.dumps({"area": "x", "findings": [two[0], {**two[1], "idx": True}]}), 2)
        with self.assertRaises(mine.MiningError):
            mine.parse_classification("no json here", 1)
        for cause in (None, "", "  ", 3):
            finding = {"idx": 0, "verdict": "real-fixed", "difficulty": "hard", "root_cause": cause}
            with self.assertRaisesRegex(mine.MiningError, "root_cause"):
                mine.parse_classification(json.dumps({"area": "x", "findings": [finding]}), 1)

    def write_classification(self, pid, findings):
        packet = next(p for p in mine.read_jsonl(self.root / "packets.jsonl") if p["id"] == pid)
        path = self.root / "classified" / f"{pid}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"status": "classified", "classification": {"area": "queue", "findings": findings},
                                    "prompt_sha256": mine.prompt_digest(mine.classify_prompt(packet))}),
                        encoding="utf-8")

    def select(self, min_hard):
        out = self.root / "shortlist.jsonl"
        code, stdout, stderr = run("select", "--input", self.root / "packets.jsonl", "--classified-dir",
                                   self.root / "classified", "--min-hard", min_hard, "--out", out)
        return code, stdout, stderr, mine.read_jsonl(out)

    def test_select_shortlists_hard_cases_and_refuses_to_pad(self):
        self.packets()
        self.write_classification("example-org-example-repo-pr7", [
            {"idx": 0, "verdict": "real-fixed", "difficulty": "hard", "root_cause": "Loop never ends."},
            {"idx": 1, "verdict": "real-fixed", "difficulty": "medium", "root_cause": "Cap is one short."}])
        self.write_classification("example-org-example-repo-pr8", [
            {"idx": 0, "verdict": "real-fixed", "difficulty": "easy", "root_cause": "Typo."},
            {"idx": 1, "verdict": "not-defect", "difficulty": None, "root_cause": ""}])
        code, stdout, _, rows = self.select(1)
        self.assertEqual(code, 0)
        [case] = rows
        self.assertEqual(case["id"], "example-org-example-repo-pr7")
        self.assertEqual((case["status"], case["labels"], case["area"]), ("proposed", "partial", "queue"))
        self.assertEqual([(d["id"], d["found_by"], d["difficulty_llm"]) for d in case["ground_truth"]],
                         [("D1", ["bot-one"], "hard"), ("D2", ["bot-two"], "medium")])
        self.assertNotIn("later_diff", json.dumps(case))
        self.assertIn("shortlist labels by source: {'bot-one': 1, 'bot-two': 1}", stdout)
        code, _, stderr, rows = self.select(2)
        self.assertEqual(code, 3)
        self.assertEqual(len(rows), 1)
        self.assertIn("Do not pad the set with easy ones", stderr)

    def test_select_marks_declined_threads_and_warns_on_one_source(self):
        self.packets()
        self.write_classification("example-org-example-repo-pr7", [
            {"idx": 0, "verdict": "real-fixed", "difficulty": "hard", "root_cause": "a"},
            {"idx": 1, "verdict": "not-defect", "difficulty": None, "root_cause": ""}])
        code, stdout, _, rows = self.select(0)
        self.assertEqual((code, rows), (0, []))
        self.assertIn("1 unclassified or stale", stdout)
        case = mine.draft_case(mine.read_jsonl(self.root / "packets.jsonl")[0], {
            "area": "q", "findings": [{"idx": 0, "verdict": "real-fixed", "difficulty": "hard"},
                                      {"idx": 1, "verdict": "not-defect", "difficulty": None}]})
        reasons = [t["excluded_reason"] for t in case["excluded_threads"]]
        self.assertIn("classifier verdict not-defect", reasons)

    def test_two_threads_with_one_root_cause_are_one_defect(self):
        self.packets()
        packet = mine.read_jsonl(self.root / "packets.jsonl")[0]
        case = mine.draft_case(packet, {"area": "q", "findings": [
            {"idx": 0, "verdict": "real-fixed", "difficulty": "hard", "root_cause": "a"},
            {"idx": 1, "verdict": "real-fixed", "difficulty": "hard", "root_cause": "a", "duplicate_of": 0}]})
        [defect] = case["ground_truth"]
        self.assertEqual((defect["also_threads"], defect["found_by"]), ([1], ["bot-one", "bot-two"]))
        self.assertFalse(mine.is_hard(case, 2))
        self.assertEqual(mine.source_name(defect), "bot-one+bot-two")

    def test_one_source_warning(self):
        self.packets()
        for pid in ("example-org-example-repo-pr7", "example-org-example-repo-pr8"):
            self.write_classification(pid, [
                {"idx": 0, "verdict": "real-fixed", "difficulty": "hard", "root_cause": "a"},
                {"idx": 1, "verdict": "real-fixed", "difficulty": "hard", "root_cause": "b"}])
        packets = mine.read_jsonl(self.root / "packets.jsonl")
        for p in packets:
            for t in p["threads"]:
                t["label_source"] = "bot-one"
        mine.write_jsonl(self.root / "packets.jsonl", packets)
        _, stdout, _, rows = self.select(2)
        self.assertEqual(len(rows), 2)
        self.assertIn("every shortlist label comes from one source", stdout)


class BySourceTest(unittest.TestCase):
    CASES = [{"id": "c1", "status": "approved", "ground_truth": [{"id": "D1", "found_by": ["bot-one"]},
                                                                 {"id": "D2", "found_by": ["bot-two"]}]},
             {"id": "c2", "status": "approved", "ground_truth": [{"id": "D1", "found_by": ["bot-one"]}]},
             {"id": "c3", "status": "proposed", "ground_truth": [{"id": "D1", "found_by": ["bot-one"]}]}]

    @staticmethod
    def grade(version, trial, defect, verdict, case="c1"):
        return {"case_id": case, "version": version, "trial": trial, "defect_id": defect, "verdict": verdict}

    @staticmethod
    def plan(trials=1, versions=("baseline", "candidate"), cases=("c1", "c2")):
        return [{"version": v, "case_id": c, "trial": t} for v in versions for c in cases
                for t in range(1, trials + 1)]

    def full(self, version, verdicts, trials=1):
        """Grade every planned trial: verdicts maps (case, defect) to a verdict."""
        return [self.grade(version, t, d, verdict, c) for t in range(1, trials + 1)
                for (c, d), verdict in verdicts.items()]

    def test_recall_splits_by_label_source_and_version(self):
        grades = (self.full("baseline", {("c1", "D1"): "found", ("c1", "D2"): "partial", ("c2", "D1"): "missed"})
                  + self.full("candidate", {("c1", "D1"): "found", ("c1", "D2"): "found", ("c2", "D1"): "found"}))
        table, skipped = mine.recall_by_source(self.CASES, grades, self.plan())
        self.assertEqual(skipped, [])
        self.assertEqual(table[("bot-one", "baseline")], {"points": 1.0, "grades": 2, "ungraded": 0})
        self.assertEqual(table[("bot-two", "baseline")], {"points": 0.5, "grades": 1, "ungraded": 0})
        code, stdout, _ = self.by_source(grades, self.plan())
        self.assertEqual(code, 0)
        self.assertIn("| bot-one | 1/2 = 50% | 2/2 = 100% |", stdout)

    def test_a_version_that_skipped_a_whole_planned_trial_is_incomplete(self):
        # The candidate graded only c1; it never ran c2. Without the plan it would read 100%.
        grades = (self.full("baseline", {("c1", "D1"): "found", ("c1", "D2"): "found", ("c2", "D1"): "missed"})
                  + self.full("candidate", {("c1", "D1"): "found", ("c1", "D2"): "found"}))
        table, skipped = mine.recall_by_source(self.CASES, grades, self.plan())
        self.assertEqual(skipped, [("candidate", "c2", 1)])
        self.assertEqual(table[("bot-one", "candidate")]["ungraded"], 1)
        code, stdout, stderr = self.by_source(grades, self.plan())
        self.assertEqual(code, 1)
        self.assertIn("| bot-one | 1/2 = 50% | incomplete: 1 defects ungraded |", stdout)
        self.assertIn("version 'candidate' skipped planned trial 1 of 'c2'", stderr)

    def test_a_skipped_second_trial_is_incomplete(self):
        verdicts = {("c1", "D1"): "found", ("c1", "D2"): "found", ("c2", "D1"): "found"}
        grades = self.full("baseline", verdicts, trials=2) + self.full("candidate", verdicts, trials=1)
        _, skipped = mine.recall_by_source(self.CASES, grades, self.plan(trials=2))
        self.assertEqual(skipped, [("candidate", "c1", 2), ("candidate", "c2", 2)])

    def test_a_trial_that_left_one_defect_ungraded_is_incomplete(self):
        grades = (self.full("baseline", {("c1", "D1"): "found", ("c1", "D2"): "missed", ("c2", "D1"): "found"})
                  + self.full("candidate", {("c1", "D1"): "found", ("c2", "D1"): "found"}))
        code, stdout, stderr = self.by_source(grades, self.plan())
        self.assertEqual(code, 1)
        self.assertIn("| bot-two | 0/1 = 0% | incomplete: 1 defects ungraded |", stdout)
        self.assertNotIn("skipped", stderr)

    def test_unequal_trial_counts_cannot_favour_a_version(self):
        # Same skill on every test case; only the plan's weights differ.
        plan = ([{"version": "baseline", "case_id": "c1", "trial": t} for t in (1, 2, 3)]
                + [{"version": "baseline", "case_id": "c2", "trial": 1}]
                + [{"version": "candidate", "case_id": "c1", "trial": 1}]
                + [{"version": "candidate", "case_id": "c2", "trial": t} for t in (1, 2, 3)])
        with self.assertRaisesRegex(mine.MiningError, "different trial counts"):
            mine.recall_by_source(self.CASES, [], plan)

    def test_recall_rejects_bad_grade_rows_and_plans(self):
        g, plan = self.grade, self.plan()
        for grades in ([g("baseline", 1, "D9", "found")], [g("baseline", 1, "D1", "maybe")],
                       [g("baseline", 1, "D1", "found", "c3")],
                       [{"case_id": "c1", "version": "baseline", "defect_id": "D1", "verdict": "found"}],
                       [g("baseline", 1, "D1", "found"), g("baseline", 1, "D1", "missed")],
                       [g("baseline", 2, "D1", "found")], [g("other", 1, "D1", "found")]):
            with self.assertRaises(mine.MiningError):
                mine.recall_by_source(self.CASES, grades, plan)
        for bad_plan, message in (([], "empty"), (plan + plan[:1], "duplicate plan row"),
                                  ([{"version": "v", "case_id": "c1"}], "lacks trial"),
                                  (plan + [{"version": "v", "case_id": "c3", "trial": 1}], "no approved"),
                                  (self.plan(cases=("c1",)), "leaves c2 out"),
                                  (self.plan(versions=("baseline",)) + self.plan(trials=2, versions=("candidate",)),
                                   "different trial counts for c1")):
            with self.assertRaisesRegex(mine.MiningError, message):
                mine.recall_by_source(self.CASES, [], bad_plan)
        with self.assertRaisesRegex(mine.MiningError, "approved"):
            mine.recall_by_source([{**self.CASES[0], "status": "proposed"}], [], plan)

    def by_source(self, grades, plan):
        with tempfile.TemporaryDirectory() as tmp:
            mine.write_jsonl(Path(tmp) / "c.jsonl", self.CASES)
            mine.write_jsonl(Path(tmp) / "g.jsonl", grades)
            mine.write_jsonl(Path(tmp) / "p.jsonl", plan)
            return run("by-source", "--cases", Path(tmp) / "c.jsonl", "--grades", Path(tmp) / "g.jsonl",
                       "--plan", Path(tmp) / "p.jsonl")


class MiningDocsTest(unittest.TestCase):
    def test_skill_links_the_mining_reference_and_stays_generic(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        doc = (ROOT / "references" / "mining.md").read_text(encoding="utf-8")
        self.assertIn("references/mining.md", skill)
        self.assertLess(len(skill.splitlines()), 500)
        for sub in ("fetch", "build", "classify", "select", "by-source"):
            self.assertIn(f"mine_review_cases.py {sub}", doc)
        script = (ROOT / "scripts" / "mine_review_cases.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"/Users/|/home/", doc + skill + script))


if __name__ == "__main__":
    unittest.main()
