"""Tes pemeriksaan CHANGELOG (M7).

Menjalankan scripts/check-changelog.sh di repo git sementara.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check-changelog.sh"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "changelog.yml"

BASE_CHANGELOG = """# Changelog

## [Unreleased]

### Added
- entri lama (#1)

## [1.0.0] - 2024-01-01

### Added
- entri versi lama
"""


def _git(repo: Path, *args: str) -> None:
    env = os.environ.copy()
    env["GIT_AUTHOR_NAME"] = "Test"
    env["GIT_AUTHOR_EMAIL"] = "test@example.com"
    env["GIT_COMMITTER_NAME"] = "Test"
    env["GIT_COMMITTER_EMAIL"] = "test@example.com"
    subprocess.run(
        ["git", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "CHANGELOG.md").write_text(BASE_CHANGELOG, encoding="utf-8")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "README.md").write_text("second\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "second")
    return repo


def _set_changelog(repo: Path, content: str) -> None:
    (repo / "CHANGELOG.md").write_text(content, encoding="utf-8")


def _with_unreleased_entry(entry: str) -> str:
    return BASE_CHANGELOG.replace(
        "- entri lama (#1)",
        "- entri lama (#1)\n" + entry,
    )


def _run(
    repo: Path,
    title: str,
    body: str = "",
    labels=None,
    base: str | None = None,
    extra_env: dict | None = None,
):
    env = os.environ.copy()
    for key in ("PR_TITLE", "PR_BODY", "PR_LABELS", "BASE_REF"):
        env.pop(key, None)
    env["PR_TITLE"] = title
    env["PR_BODY"] = body
    if labels is not None:
        env["PR_LABELS"] = json.dumps(labels)
    if base is not None:
        env["BASE_REF"] = base
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )


# ── M7-P1 / M7-P2 / M7-N1 / M7-N2 ───────────────────────────────────────────


def test_m7_p1_changelog_covers_feat_fix_prs_since_115():
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    required = [
        116, 117, 118, 119, 120, 122, 123, 124, 126, 127, 128, 129, 132,
        133, 135, 138, 139, 140, 141, 142, 143, 149, 152, 156, 158, 160,
        161, 164, 166, 171, 172, 173, 174,
    ]
    missing = [n for n in required if not re.search(rf"#{n}\b", changelog)]
    assert not missing, f"PR feat/fix belum tercakup di CHANGELOG.md: {missing}"


def test_m7_p2_docs_pr_passes_without_changelog(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "docs: perbarui panduan kontributor")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "tidak wajib" in res.stdout.lower()


def test_m7_n1_fix_pr_without_changelog_fails_with_guidance(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "fix: perbaiki tombol simpan")
    combined = res.stdout + res.stderr
    assert res.returncode == 1
    assert "Unreleased" in combined
    assert "Contoh entri" in combined
    assert "skip-changelog" in combined
    assert "belum diperbarui" in combined


def test_m7_n2_shell_metacharacters_in_title_are_not_executed(tmp_path):
    repo = _make_repo(tmp_path)
    title = 'fix: $(touch pwned) `touch pwned2`; touch pwned3 "\''
    _set_changelog(repo, _with_unreleased_entry("- **Perbaikan** (#99): aman."))
    res = _run(repo, title)
    assert res.returncode == 0, res.stdout + res.stderr
    for victim in ("pwned", "pwned2", "pwned3"):
        assert not (repo / victim).exists()
        assert not (tmp_path / victim).exists()
    # Tanpa entri CHANGELOG pun tetap gagal dengan rapi, bukan menjalankan shell.
    _set_changelog(repo, BASE_CHANGELOG)
    res2 = _run(repo, title)
    assert res2.returncode == 1
    for victim in ("pwned", "pwned2", "pwned3"):
        assert not (repo / victim).exists()
        assert not (tmp_path / victim).exists()


def test_m7_l2_multiline_title_with_workflow_commands_is_sanitized(tmp_path):
    repo = _make_repo(tmp_path)
    title = "fix: perbaiki\n::error::boom\n::set-output name=x::y"
    res = _run(repo, title)
    combined = res.stdout + res.stderr
    assert res.returncode == 1
    assert "::error::" not in combined
    assert "::set-output" not in combined


# ── Aturan L2 ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "title",
    [
        "feat: tambah fitur",
        "fix: perbaiki bug",
        "FEAT(ui): huruf besar",
        "Fix(api): scope apa pun",
        "feat(scope with space): oke",
    ],
)
def test_m7_l2_feat_and_fix_any_case_or_scope_require_changelog(tmp_path, title):
    repo = _make_repo(tmp_path)
    res = _run(repo, title)
    assert res.returncode == 1, res.stdout + res.stderr


def test_m7_l2_breaking_bang_requires_changelog(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "docs!: ubah perilaku")
    assert res.returncode == 1
    assert "breaking" in res.stdout.lower()


def test_m7_l2_breaking_change_body_requires_changelog(tmp_path):
    repo = _make_repo(tmp_path)
    body = "Ringkasan\n\nBREAKING CHANGE: field lama dihapus\n"
    res = _run(repo, "docs: ubah perilaku", body=body)
    assert res.returncode == 1
    assert "BREAKING CHANGE" in res.stdout


def test_m7_l2_breaking_change_body_mid_line_does_not_require(tmp_path):
    repo = _make_repo(tmp_path)
    body = "Catatan: ada BREAKING CHANGE: tapi bukan di awal baris\n"
    res = _run(repo, "docs: ubah perilaku", body=body)
    assert res.returncode == 0


def test_m7_l2_added_nonempty_line_in_unreleased_passes(tmp_path):
    repo = _make_repo(tmp_path)
    _set_changelog(repo, _with_unreleased_entry("- **Fitur baru** (#50): berguna."))
    res = _run(repo, "feat: tambah fitur")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "Unreleased" in res.stdout


def test_m7_l2_deleting_lines_only_does_not_satisfy(tmp_path):
    repo = _make_repo(tmp_path)
    _set_changelog(
        repo,
        BASE_CHANGELOG.replace("- entri lama (#1)\n", ""),
    )
    res = _run(repo, "fix: perbaiki bug")
    assert res.returncode == 1


def test_m7_l2_adding_blank_line_only_does_not_satisfy(tmp_path):
    repo = _make_repo(tmp_path)
    _set_changelog(
        repo,
        BASE_CHANGELOG.replace("### Added\n", "### Added\n\n"),
    )
    res = _run(repo, "fix: perbaiki bug")
    assert res.returncode == 1


def test_m7_l2_adding_to_old_version_section_does_not_satisfy(tmp_path):
    repo = _make_repo(tmp_path)
    _set_changelog(
        repo,
        BASE_CHANGELOG.replace(
            "- entri versi lama",
            "- entri versi lama\n- tambahan di versi lama",
        ),
    )
    res = _run(repo, "fix: perbaiki bug")
    assert res.returncode == 1


def test_m7_l2_skip_changelog_label_exact_passes(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "fix: perbaiki bug", labels=["skip-changelog"])
    assert res.returncode == 0, res.stdout + res.stderr
    assert "skip-changelog" in res.stdout
    assert "dilewati" in res.stdout


def test_m7_l2_skip_changelog_label_must_match_exactly(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "fix: perbaiki bug", labels=["skip-changelog-extra"])
    assert res.returncode == 1


def test_m7_l2_non_conventional_title_passes_with_warning_example(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "Perbaiki tombol simpan")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "bukan conventional commit" in res.stdout
    assert "feat(" in res.stdout


def test_m7_l2_missing_base_fails_loudly(tmp_path):
    repo = _make_repo(tmp_path)
    res = _run(repo, "docs: hanya dokumen", base="tidak-ada-ref-ini")
    assert res.returncode != 0
    combined = res.stdout + res.stderr
    assert "Gagal" in combined
    assert "tidak-ada-ref-ini" in combined


def test_m7_l2_not_a_git_repo_fails_loudly(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "CHANGELOG.md").write_text(BASE_CHANGELOG, encoding="utf-8")
    res = _run(plain, "docs: hanya dokumen")
    assert res.returncode != 0
    assert "git" in (res.stdout + res.stderr).lower()


def test_m7_l2_base_ref_override_changes_comparison(tmp_path):
    repo = _make_repo(tmp_path)
    _set_changelog(repo, _with_unreleased_entry("- **Baru** (#2): oke."))
    _git(repo, "add", "CHANGELOG.md")
    _git(repo, "commit", "-q", "-m", "add changelog")
    # HEAD^1 = commit tanpa entri baru → tambahan terdeteksi.
    res_default = _run(repo, "feat: tambah fitur")
    assert res_default.returncode == 0, res_default.stdout + res_default.stderr
    # BASE_REF=HEAD → working tree sama dengan BASE, tidak ada tambahan.
    res_head = _run(repo, "feat: tambah fitur", base="HEAD")
    assert res_head.returncode == 1


# ── Workflow ────────────────────────────────────────────────────────────────


def test_m7_l2_workflow_matches_contract():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "pull_request_target" not in text
    assert re.search(r"pull_request:", text)
    assert re.search(r"branches:\s*\[main\]", text)
    for event_type in ("opened", "synchronize", "reopened", "edited", "labeled", "unlabeled"):
        assert event_type in text
    assert re.search(r"permissions:\s*\n\s*contents:\s*read", text)
    assert "github.event.pull_request.number" in text
    assert "concurrency:" in text
    assert "actions/checkout@v4" in text
    assert "fetch-depth: 2" in text
    assert "PR_TITLE: ${{ github.event.pull_request.title }}" in text
    assert "PR_BODY: ${{ github.event.pull_request.body }}" in text
    assert "PR_LABELS: ${{ toJSON(github.event.pull_request.labels.*.name) }}" in text
    assert "bash scripts/check-changelog.sh" in text


def test_m7_l2_workflow_has_no_expression_inside_run():
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    in_run = False
    run_indent = 0
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if in_run and indent <= run_indent:
            in_run = False
        if re.match(r"^\s*(?:-\s+)?run:", line):
            in_run = True
            run_indent = indent
            assert "${{" not in line, f"${{{{ }}}} di dalam run: {line}"
            continue
        if in_run:
            assert "${{" not in line, f"${{{{ }}}} di dalam run: {line}"
