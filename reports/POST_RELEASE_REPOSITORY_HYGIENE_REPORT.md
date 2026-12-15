# Post-Release Repository Hygiene Report

Date: 2026-12-15
Scope: verify and correct runtime-file tracking on the current `main` branch, and
assess historical exposure.
No application code was changed. No live message was sent. The operator was not
started.

---

## 1. Summary of findings

The runtime files had **already been removed from the tracked tree** in the
release commit `bcdbe6a`, and the cleanup is visible on both `main` and tag
`v1.1.2`. On the current `main`, none of the reported paths is tracked, and every
one of them returns HTTP 404 from `raw.githubusercontent.com` at `main` and at
`v1.1.2`.

They still exist in the **root commit** `dc40db8` ("Initial commit"), which is an
ancestor of `main`. At that commit they return HTTP 200. This is history, not the
current tree.

So the earlier statement "runtime files were removed from the index" was correct
for the release commit, but the audit report did not make clear that they remain
reachable in the old commit. This report corrects that wording.

No new cleanup commit was needed for tracked runtime files. The only new commit
is this report.

---

## 2. Actual tracked-file verification

Commands used: `git ls-tree -r <rev> --name-only`, `git ls-files`,
`git check-ignore`, `curl` raw-file status, and the GitHub trees API. No private
file content was printed.

| Revision | Runtime paths tracked | Notes |
|---|---|---|
| `origin/main` = `9192a30` | **0** | Current branch is clean |
| tag `v1.1.2` = `bcdbe6a` | **0** | Release tree is clean |
| root commit `dc40db8` | **46** | Historical commit, still reachable |

Raw-file HTTP status:

| Path | `main` | `v1.1.2` | `dc40db8` |
|---|---|---|---|
| `data/operator_state.db` | 404 | 404 | 200 |
| `logs/operator.log` | 404 | 404 | 200 |
| `snapshots/source_baseline_20261215_005851.zip` | 404 | 404 | 200 |
| `README_FA.md` | 404 | 404 | 200 |

The `.pyc` files, `logs/errors.log`, `logs/transfers.log`,
`snapshots/SOURCE_HASHES_*.txt` and `data/` follow the same pattern: present only
in `dc40db8`.

GitHub trees API for `main`: 69 entries, 0 matching runtime patterns.

---

## 3. Before and after tracked inventory

**Before** (root commit `dc40db8`), 46 runtime paths:

- `data/operator_state.db` — 1 SQLite database.
- `logs/operator.log`, `logs/errors.log`, `logs/transfers.log` — 3 log files.
- `snapshots/source_baseline_20261215_005851.zip`,
  `snapshots/SOURCE_HASHES_BASELINE.txt`,
  `snapshots/SOURCE_HASHES_V1_1.txt` — 3 archive/hash artifacts.
- 39 `__pycache__/*.pyc` files under `__pycache__/`, `devoperator/`,
  `devoperator/adapters/`, `devoperator/ui/` and `tests/`.
- `config/operator_config.json` — real local configuration (removed in the same
  commit; not counted in the 46 bytecode/data paths).

**After** (release commit `bcdbe6a` and later), 0 of the above are tracked.
`config/operator_config.example.json` is tracked and parses.

`README_FA.md` is not tracked on `main` or `v1.1.2`. Its content was replaced by
the complete Persian `README.md`; the old file remains in `dc40db8` only.

---

## 4. Exact removed Git paths

The release commit `bcdbe6a` deleted 47 tracked paths relative to `dc40db8`:

```
README_FA.md
__pycache__/check_environment.cpython-312.pyc
__pycache__/main.cpython-312.pyc
data/operator_state.db
devoperator/__pycache__/__init__.cpython-312.pyc
devoperator/__pycache__/clipboard.cpython-312.pyc
devoperator/__pycache__/config.cpython-312.pyc
devoperator/__pycache__/engine.cpython-312.pyc
devoperator/__pycache__/logging_setup.cpython-312.pyc
devoperator/__pycache__/paths.cpython-312.pyc
devoperator/__pycache__/statemachine.cpython-312.pyc
devoperator/__pycache__/storage.cpython-312.pyc
devoperator/__pycache__/textutil.cpython-312.pyc
devoperator/__pycache__/timekeeper.cpython-312.pyc
devoperator/__pycache__/uia.cpython-312.pyc
devoperator/__pycache__/vision.cpython-312.pyc
devoperator/__pycache__/winput.cpython-312.pyc
devoperator/adapters/__pycache__/__init__.cpython-312.pyc
devoperator/adapters/__pycache__/base.cpython-312.pyc
devoperator/adapters/__pycache__/chatgpt.cpython-312.pyc
devoperator/adapters/__pycache__/chromium.cpython-312.pyc
devoperator/adapters/__pycache__/freebuff.cpython-312.pyc
devoperator/adapters/__pycache__/scoping.cpython-312.pyc
devoperator/ui/__pycache__/__init__.cpython-312.pyc
devoperator/ui/__pycache__/demo.cpython-312.pyc
devoperator/ui/__pycache__/i18n.cpython-312.pyc
devoperator/ui/__pycache__/main_window.cpython-312.pyc
devoperator/ui/__pycache__/theme.cpython-312.pyc
logs/errors.log
logs/operator.log
logs/transfers.log
snapshots/SOURCE_HASHES_BASELINE.txt
snapshots/SOURCE_HASHES_V1_1.txt
snapshots/source_baseline_20261215_005851.zip
tests/__pycache__/conftest.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_capture_safety.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_completion_detection.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_completion_states.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_deadline_checkpoint.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_engine_transfers.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_gui_demo.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_hover_copy.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_message_integrity.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_state_machine.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_text_extraction.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_time_and_safety.cpython-312-pytest-8.4.2.pyc
tests/__pycache__/test_transfer_recovery.cpython-312-pytest-8.4.2.pyc
```

`config/operator_config.json` was renamed to
`config/operator_config.example.json` in the same commit.

---

## 5. Local copies preserved

`git rm --cached` was used, so the files were removed from the Git index only.
They are still on disk in the local project:

| Local path | Present |
|---|---|
| `data/operator_state.db` | yes |
| `data/operator_state_backup_pre_migration_20261215_042356.db` | yes |
| `data/operator_state_backup_v1_to_v2_20261215_042356.db` | yes |
| `logs/operator.log`, `logs/errors.log`, `logs/transfers.log` | yes |
| `snapshots/source_baseline_20261215_005851.zip` | yes |
| `snapshots/SOURCE_HASHES_BASELINE.txt`, `SOURCE_HASHES_V1_1.txt` | yes |
| `config/operator_config.json` (real configuration) | yes |

Nothing was deleted from disk. The local operational database was not modified.

---

## 6. `.gitignore` verification

Tested in the fresh clone with `git check-ignore --stdin --verbose`:

| Test path | Rule that matched |
|---|---|
| `data/operator_state.db` | `.gitignore:26:data/` |
| `logs/operator.log` | `.gitignore:27:logs/` |
| `snapshots/x.zip` | `.gitignore:28:snapshots/` |
| `config/operator_config.json` | `.gitignore:39:config/operator_config.json` |
| `foo/__pycache__/a.pyc` | `.gitignore:2:__pycache__/` |
| `x.db` | `.gitignore:31:*.db` |

`git ls-files` on the clone returns no match for `*.db`, `*.sqlite`, `*.log`,
`*.pyc`, `snapshots/`, `data/`, `logs/` or the real configuration.
`config/operator_config.example.json` is tracked and parses as JSON.

---

## 7. Current branch commit

- Branch: `main`
- Cleanup of runtime paths: `bcdbe6a45af09eff6f3f34fdb9f98d11d062a54e`
  ("Release AI Development Operator v1.1.2")
- Audit report: `9192a30bfbce5813d16fa04fe04f4c650ab01a3a`
- This report adds one further documentation-only commit on `main`.

The V1.1.2 source code in `bcdbe6a` is unchanged. No application file was edited
in this mission.

---

## 8. Fresh-clone verification

Cloned `https://github.com/Niknam1382/AI-Development-Operator` into a temporary
directory and checked out the default branch:

| Check | Result |
|---|---|
| HEAD | `9192a30` (before this report commit) |
| Persian README | present, `README.md`, first line is Persian |
| English README | present, `README_EN.md` |
| Version string | `__version__ = "1.1.2"` |
| Source files | present under `devoperator/` |
| Tests | 14 test modules |
| `.gitignore` | present, rules match as in section 6 |
| Runtime data in tree | none |
| Tracked `.pyc` files | none |
| Example configuration | `config/operator_config.example.json` |

---

## 9. Tag status

Unchanged and verified through the GitHub API:

- Name: `v1.1.2`
- Object: annotated tag `ed47df68ae5fa037c2a38985a9a5e8008670e006`
- Target commit: `bcdbe6a45af09eff6f3f34fdb9f98d11d062a54e`
- Branches: `main` only
- Tags: `v1.1.2` only

No tag was moved, deleted or re-pointed. No force-push was made.

---

## 10. Historical exposure and remaining risks

Still exposed through Git history:

- Commit `dc40db8ab002fd481210628891b1e3fe16e40500` is reachable from `main` as
  the root commit. Its tree contains the database, three logs, three
  snapshot/hash files, the bytecode and `README_FA.md`.
- Direct links to those files at that commit work (HTTP 200), and the commit is
  visible in the repository history and in `git clone` history.
- Tag `v1.1.2` and the current `main` tree do **not** contain any of these paths.
- There is **no GitHub Release** and no release asset, so no artifact hosts them.
  The Releases API returns an empty list.

What was actually in those historical files, from metadata inspection only:

- The database had 0 sessions, 0 cycles, 0 transfers, 0 allowance rows and 2
  events with a longest message of 21 characters.
- The three logs held 11 lines in total, longest 222 characters, with startup
  diagnostics and local Windows Python paths.
- The snapshot ZIP held source files only.
- No credential, token, cookie or conversation payload was found.

These checks reduce risk. They do not prove that no sensitive value exists
anywhere in history, because metadata cannot inspect every byte.

Remaining risks:

1. Machine-specific local paths are still public in old log lines.
2. An empty operational database file is still downloadable at the old commit.
3. Clones still download the old blobs, so repository size and exposure remain
   until history is rewritten.
4. GitHub may keep unreferenced objects available for some time after any rewrite.

---

## 11. Does history cleanup need owner authorization?

Yes. Removing the files from `dc40db8` and its descendants requires rewriting
public history (for example `git filter-repo`) and a force-push to `main`. That
changes every commit hash, invalidates existing clones, and would move the
release lineage. It would also require a decision about tag `v1.1.2`, which this
mission must not touch.

The owner must authorize that separately. It was not done here.

If the owner decides to proceed, the safe sequence is: create a mirror backup,
rewrite the paths out, keep or recreate `v1.1.2` by explicit decision, force-push,
then ask GitHub Support to purge cached views. Until then, the current tree is
clean, and the old commit remains accessible.

---

## 12. Verdict

- Current `main` tree: **clean of runtime files and bytecode**.
- Tag `v1.1.2` tree: **clean**, unchanged.
- Old commit `dc40db8`: **still contains those files**, and they are still
  publicly downloadable at that commit.
- The repository is **not fully purged**. History cleanup needs owner
  authorization and was not performed.
