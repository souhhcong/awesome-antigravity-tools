"""
Comprehensive offline unit & integration test suite for awesome-antigravity-tools.

Run with:
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import aat_cli
import discover_candidates
import generate_badges
import generate_docs
import parse_submission
import validate_catalog


def _load_health_check():
    spec = importlib.util.spec_from_file_location("health_check", SCRIPTS_DIR / "health-check.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


health_check = _load_health_check()


def make_sample_catalog() -> dict:
    return {
        "schema_version": "1.0.0",
        "repository": "wllzhang/awesome-antigravity-tools",
        "categories": [
            {
                "id": "ide-extensions-cockpits",
                "icon": "🖥️",
                "name_en": "IDE Extensions & Cockpits",
                "name_zh": "IDE 扩展与专属控制台",
                "description_en": "Extensions built exclusively for Antigravity.",
                "description_zh": "专为 Antigravity 打造的扩展。",
            }
        ],
        "tools": [
            {
                "id": "alpha-tool",
                "name": "AlphaTool",
                "repo": "acme/alpha-tool",
                "url": "https://github.com/acme/alpha-tool",
                "category": "ide-extensions-cockpits",
                "description_en": "Monitors Antigravity model quotas in real time.",
                "description_zh": "实时监控 Antigravity 模型配额。",
                "exclusivity_reason_en": "Connects directly to Antigravity local language server.",
                "exclusivity_reason_zh": "直接连接 Antigravity 本地语言服务器。",
                "platforms": ["VS Code", "Windows"],
                "tags": ["VS Code", "Quota"],
                "install_hint": "Install VSIX from releases",
                "added_at": "2026-11-18",
            },
            {
                "id": "beta-tool",
                "name": "BetaTool",
                "repo": "acme/beta-tool",
                "url": "https://github.com/acme/beta-tool",
                "category": "ide-extensions-cockpits",
                "description_en": "Switches Antigravity IDE profiles cleanly.",
                "description_zh": "一键切换 Antigravity IDE 配置文件。",
                "exclusivity_reason_en": "Manages Antigravity local profile stores natively.",
                "exclusivity_reason_zh": "原生管理 Antigravity 本地配置存储。",
                "platforms": ["Cross-Platform"],
                "tags": ["Rust", "Desktop"],
                "added_at": "2026-11-18",
            },
        ],
    }


class TestCatalogValidator(unittest.TestCase):
    def test_real_catalog_passes_strictly(self):
        real = json.loads((REPO_ROOT / "data" / "tools.json").read_text(encoding="utf-8"))
        errors, warnings = validate_catalog.validate_catalog_data(real)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        ok_tpl, _ = validate_catalog.validate_issue_template_categories(real)
        self.assertTrue(ok_tpl)

    def test_issue_template_category_drift_and_auto_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            tpl = Path(tmp) / "submit_tool.yml"
            tpl.write_text(
                (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "submit_tool.yml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            sample = make_sample_catalog()
            ok_before, _ = validate_catalog.validate_issue_template_categories(sample, tpl)
            self.assertFalse(ok_before)
            self.assertTrue(validate_catalog.sync_issue_template_categories(sample, tpl))
            ok_after, _ = validate_catalog.validate_issue_template_categories(sample, tpl)
            self.assertTrue(ok_after)

    def test_rejects_duplicate_repo_and_self_reference(self):
        cat = make_sample_catalog()
        dup = copy.deepcopy(cat["tools"][0])
        dup["id"] = "alpha-dup"
        dup["name"] = "AlphaDup"
        cat["tools"].append(dup)
        errors, _ = validate_catalog.validate_catalog_data(cat)
        self.assertTrue(any("duplicate repository" in e for e in errors))

        cat2 = make_sample_catalog()
        cat2["tools"][0]["repo"] = "wllzhang/awesome-antigravity-tools"
        cat2["tools"][0]["url"] = "https://github.com/wllzhang/awesome-antigravity-tools"
        errors2, _ = validate_catalog.validate_catalog_data(cat2)
        self.assertTrue(any("must not reference itself" in e for e in errors2))

    def test_real_exclusions_and_overlap_checks(self):
        real_cat = json.loads((REPO_ROOT / "data" / "tools.json").read_text(encoding="utf-8"))
        real_excl = json.loads((REPO_ROOT / "data" / "exclusions.json").read_text(encoding="utf-8"))
        self.assertEqual(validate_catalog.validate_exclusions_data(real_excl, real_cat), [])

        bad_excl = {
            "schema_version": "1.0.0",
            "repository": "wllzhang/awesome-antigravity-tools",
            "exclusions": [
                {
                    "repo": "acme/alpha-tool",
                    "category": "invalid-cat",
                    "reason_en": "Overlaps and bad category.",
                    "reason_zh": "冲突且非法分类。",
                    "excluded_at": "2026-02-30",
                },
                {
                    "repo": "acme/alpha-tool",
                    "category": "cross-agent",
                    "reason_en": "Duplicate entry.",
                    "reason_zh": "重复条目。",
                    "excluded_at": "2026-11-27",
                },
            ],
        }
        errs = validate_catalog.validate_exclusions_data(bad_excl, make_sample_catalog())
        self.assertTrue(any("overlaps with active catalog tools" in e for e in errs))
        self.assertTrue(any("invalid exclusion category" in e for e in errs))
        self.assertTrue(any("duplicate excluded repository" in e for e in errs))
        self.assertTrue(any("not a valid calendar date" in e for e in errs))

    def test_rejects_bad_punctuation_and_invalid_platform(self):
        cat = make_sample_catalog()
        cat["tools"][0]["description_en"] = "lowercase description without period"
        cat["tools"][0]["description_zh"] = "这是一个缺少中文句号的测试描述"
        cat["tools"][0]["platforms"] = ["Solaris"]
        errors, _ = validate_catalog.validate_catalog_data(cat)
        self.assertTrue(any("start with a capital letter" in e for e in errors))
        self.assertTrue(any("end with a period" in e for e in errors))
        self.assertTrue(any("end with '。'" in e for e in errors))
        self.assertTrue(any("invalid platforms" in e for e in errors))

    def test_warns_on_hyperbole_and_unsorted_order(self):
        cat = make_sample_catalog()
        cat["tools"][0]["description_en"] = "The best revolutionary quota monitor for Antigravity."
        cat["tools"].reverse()
        errors, warnings = validate_catalog.validate_catalog_data(cat)
        self.assertEqual(errors, [])
        self.assertTrue(any("promotional language" in w for w in warnings))
        self.assertTrue(any("alphabetically sorted" in w for w in warnings))


class TestDocsGenerator(unittest.TestCase):
    def test_renders_bilingual_with_archived_tag_and_accurate_badge(self):
        cat = make_sample_catalog()
        snap = {
            "generated_at": "2026-11-18T00:00:00Z",
            "repositories": [
                {"full_name": "acme/alpha-tool", "status": "HEALTHY", "stars": 1500, "health_score": 92},
                {"full_name": "acme/beta-tool", "status": "ARCHIVED", "stars": 300, "health_score": 25},
            ],
        }
        en = generate_docs.render_readme_en(cat, snap)
        zh = generate_docs.render_readme_zh(cat, snap)
        self.assertIn("`[Archived]` Switches Antigravity IDE profiles cleanly.", en)
        self.assertIn("`[Archived]` 一键切换 Antigravity IDE 配置文件。", zh)
        self.assertIn("1/2%20Active%20%2850%25%29", en)
        self.assertIn("1.8k", en)
        self.assertIn("CONTRIBUTING.zh-CN.md", zh)

    def test_real_readmes_are_in_sync(self):
        real_cat = json.loads((REPO_ROOT / "data" / "tools.json").read_text(encoding="utf-8"))
        snap = generate_docs.load_json(REPO_ROOT / "data" / "health_snapshot.json")
        self.assertTrue(
            generate_docs.write_or_check(
                REPO_ROOT / "README.md", generate_docs.render_readme_en(real_cat, snap), check_only=True
            )
        )
        self.assertTrue(
            generate_docs.write_or_check(
                REPO_ROOT / "README.zh-CN.md", generate_docs.render_readme_zh(real_cat, snap), check_only=True
            )
        )

    def test_github_anchors_match_all_readme_headings(self):
        import re

        self.assertEqual(generate_docs.github_anchor("🖥️ IDE Extensions & Cockpits"), "\ufe0f-ide-extensions--cockpits")
        self.assertEqual(generate_docs.github_anchor("🏷️ Badge"), "\ufe0f-badge")
        for fname in ("README.md", "README.zh-CN.md"):
            text = (REPO_ROOT / fname).read_text(encoding="utf-8")
            valid_anchors = {
                f"#{generate_docs.github_anchor(m.group(1))}" for m in re.finditer(r"^##+\s+(.+)$", text, flags=re.MULTILINE)
            }
            for link in re.findall(r"\]\((#[^)]+)\)", text):
                self.assertIn(link, valid_anchors, f"Broken TOC anchor {link!r} in {fname}")


class TestHealthEngineV2(unittest.TestCase):
    def test_health_score_bounds_and_penalties(self):
        high = health_check.compute_health_score("HEALTHY", 2, 5000, 120, "MIT", True, 5, True)
        self.assertEqual(high, 100)

        stale = health_check.compute_health_score("STALE", 250, 100, 10, "Apache-2.0", True, 2, False)
        self.assertLess(stale, high)
        self.assertGreater(stale, 40)

        archived = health_check.compute_health_score("ARCHIVED", 5, 10000, 500, "MIT", True, 4, True)
        self.assertLessEqual(archived, 25)

        dead = health_check.compute_health_score("DEAD", 0, 0, 0, None, False, 0, False)
        self.assertEqual(dead, 0)

    def test_audit_mocked_http_and_history_retention(self):
        repos = [
            {
                "id": "a",
                "title": "Alpha",
                "url": "https://github.com/acme/alpha",
                "owner": "acme",
                "repo": "alpha",
                "full_name": "acme/alpha",
                "section": "IDE",
                "section_zh": "IDE",
            },
            {
                "id": "b",
                "title": "Gone",
                "url": "https://github.com/acme/gone",
                "owner": "acme",
                "repo": "gone",
                "full_name": "acme/gone",
                "section": "IDE",
                "section_zh": "IDE",
            },
        ]

        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def fake_repo(owner, repo, token="", retries=3):
            if repo == "alpha":
                return 200, {
                    "archived": False,
                    "disabled": False,
                    "stargazers_count": 600,
                    "forks_count": 40,
                    "open_issues_count": 3,
                    "language": "Rust",
                    "license": {"spdx_id": "MIT"},
                    "default_branch": "main",
                    "pushed_at": now_iso,
                    "topics": ["antigravity"],
                    "description": "Antigravity tool",
                }
            return 404, {"error": "Not found"}

        with mock.patch.object(health_check, "query_github_repo", side_effect=fake_repo), mock.patch.object(
            health_check, "query_latest_release", return_value=("v1.2.0", now_iso)
        ):
            results = health_check.audit_repositories(repos, fetch_releases=True)

        self.assertEqual(results[0]["status"], "HEALTHY")
        self.assertEqual(results[0]["latest_release"], "v1.2.0")
        self.assertEqual(results[1]["status"], "DEAD")
        self.assertEqual(results[1]["health_score"], 0)

        snap = health_check.build_snapshot_payload(results, datetime(2026, 11, 18, 2, 0, tzinfo=timezone.utc))
        prev = {
            "repositories": [
                {"full_name": "acme/alpha", "status": "HEALTHY", "stars": 590},
                {"full_name": "acme/gone", "status": "HEALTHY", "stars": 10},
            ]
        }
        changes = health_check.detect_status_changes(snap, prev)
        self.assertEqual(changes, [{"repo": "acme/gone", "from": "HEALTHY", "to": "DEAD"}])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            hist_path = tmp_path / "history.json"
            health_check.update_health_history(hist_path, snap, status_changes=changes, max_days=30)
            # Second update same day should deduplicate
            health_check.update_health_history(hist_path, snap, status_changes=changes, max_days=30)
            hist = json.loads(hist_path.read_text(encoding="utf-8"))
            self.assertEqual(len(hist["entries"]), 1)

            rep_en = tmp_path / "report.md"
            issue_md = tmp_path / "issue.md"
            _, action_count = health_check.generate_report_en(
                snap, rep_en, issue_file=issue_md, previous_snapshot=prev, status_changes=changes
            )
            self.assertEqual(action_count, 1)
            self.assertTrue(issue_md.exists())
            self.assertIn("(+10)", rep_en.read_text(encoding="utf-8"))
            self.assertIn("Status Transitions Since Last Audit", rep_en.read_text(encoding="utf-8"))

            rep_zh = tmp_path / "report.zh.md"
            health_check.generate_report_zh(snap, rep_zh, previous_snapshot=prev, status_changes=changes)
            zh_txt = rep_zh.read_text(encoding="utf-8")
            self.assertIn("(+10)", zh_txt)
            self.assertIn("上次巡检以来的状态变更", zh_txt)
            self.assertIn("需维护者处理的仓库", zh_txt)


class TestBadgesAndDiscovery(unittest.TestCase):
    def test_badge_payloads(self):
        cat = make_sample_catalog()
        snap = {
            "summary": {
                "total": 2,
                "healthy": 2,
                "health_ratio_pct": 100.0,
                "total_stars": 12450,
                "average_health_score": 88.5,
            }
        }
        badges = generate_badges.build_badges(cat, snap)
        self.assertEqual(badges["stars.json"]["message"], "12.4k")
        self.assertEqual(badges["health.json"]["color"], "brightgreen")
        self.assertEqual(badges["score.json"]["message"], "88.5/100")

    def test_discovery_scoring_separates_native_vs_generic_noise(self):
        native = {
            "name": "antigravity-quota-hud",
            "description": "Real-time Antigravity IDE quota HUD using local language server.",
            "language": "TypeScript",
            "stargazers_count": 320,
            "license": {"spdx_id": "MIT"},
        }
        generic = {
            "name": "awesome-ai-prompts",
            "description": "Prompt collection and skill pack for Claude Code, Codex, Cursor, Windsurf, Copilot, and Antigravity.",
            "language": None,
            "stargazers_count": 5000,
            "license": {"spdx_id": "MIT"},
        }
        native_score, _ = discover_candidates.score_candidate(native)
        generic_score, _ = discover_candidates.score_candidate(generic)
        self.assertGreaterEqual(native_score, 80)
        self.assertLess(generic_score, 30)

        agy_native = {
            "name": "agy-statusline",
            "description": "Statusline sidecar for Google Antigravity CLI.",
            "language": "TypeScript",
            "stargazers_count": 40,
            "license": {"spdx_id": "MIT"},
        }
        agy_score, _ = discover_candidates.score_candidate(agy_native)
        self.assertGreaterEqual(agy_score, 90)

    def test_discovery_freshness_filter_sort_and_aat_cmd(self):
        now = datetime(2026, 11, 27, tzinfo=timezone.utc)
        items = [
            {
                "full_name": "acme/agy-fresh",
                "name": "agy-fresh",
                "description": "Google Antigravity sidecar HUD plugin.",
                "language": "TypeScript",
                "stargazers_count": 30,
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2026-11-25T10:00:00Z",
            },
            {
                "full_name": "acme/antigravity-stale",
                "name": "antigravity-stale",
                "description": "Antigravity quota HUD extension.",
                "language": "TypeScript",
                "stargazers_count": 900,
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2025-12-01T10:00:00Z",
            },
            {
                "full_name": "acme/alpha-tool",
                "name": "alpha-tool",
                "description": "Already cataloged Antigravity tool.",
                "language": "Rust",
                "stargazers_count": 500,
                "license": {"spdx_id": "MIT"},
                "pushed_at": "2026-11-26T10:00:00Z",
            },
        ]
        ranked = discover_candidates.filter_and_rank_candidates(
            items,
            {"ACME/alpha-tool"},
            min_stars=5,
            min_score=55,
            max_days_inactive=180,
            sort_by="recent",
            limit=10,
            now_dt=now.replace(tzinfo=None),
        )
        self.assertEqual([c["full_name"] for c in ranked], ["acme/agy-fresh"])
        self.assertEqual(
            discover_candidates.filter_and_rank_candidates(items, set(), limit=0),
            [],
        )
        # Escapes shell metacharacters, newlines, and collapses dot-only descriptions
        cmd_out = discover_candidates.render_aat_commands(
            [
                {
                    "full_name": "acme/agy-edge",
                    "stars": 12,
                    "score": 80,
                    "pushed_at": "2026-11-26",
                    "language": "TypeScript",
                    "description": 'Fixes `agy` $PATH\nand "quotes" ...',
                },
                {
                    "full_name": "acme/agy-dots",
                    "stars": 8,
                    "score": 70,
                    "pushed_at": "2026-11-25",
                    "language": "Go",
                    "description": "...",
                },
            ]
        )
        self.assertIn(r'Fixes \`agy\` \$PATH and \"quotes\" .', cmd_out)
        self.assertIn('--desc-en "Antigravity-exclusive engineering tool."', cmd_out)

        all_ranked = discover_candidates.filter_and_rank_candidates(
            items,
            {"acme/alpha-tool"},
            min_stars=5,
            min_score=55,
            max_days_inactive=0,
            sort_by="stars",
            limit=10,
        )
        self.assertEqual([c["full_name"] for c in all_ranked], ["acme/antigravity-stale", "acme/agy-fresh"])

    def test_discovery_default_queries_cover_agy_and_google_antigravity(self):
        joined = "\n".join(discover_candidates.DEFAULT_QUERIES).lower()
        self.assertIn("agy in:name", joined)
        self.assertIn('"google antigravity"', joined)
        self.assertIn("antigravity in:name", joined)

    def test_discovery_policy_penalties_and_exclusions_ledger(self):
        bypass = {
            "name": "antigravity-cleaner",
            "description": "Bypass Region Lock & Sanctions for Google Antigravity.",
            "language": "Go",
            "stargazers_count": 400,
            "license": {"spdx_id": "Apache-2.0"},
        }
        tos_proxy = {
            "name": "antigravity-claude-proxy",
            "description": "Proxy exposing free Claude models over reverse OAuth limits.",
            "language": "JavaScript",
            "stargazers_count": 2000,
            "license": {"spdx_id": "MIT"},
        }
        b_score, b_reasons = discover_candidates.score_candidate(bypass)
        t_score, t_reasons = discover_candidates.score_candidate(tos_proxy)
        self.assertIn("penalty:region-bypass", b_reasons)
        self.assertLess(b_score, 55)
        self.assertIn("penalty:tos-proxy-risk", t_reasons)
        self.assertLess(t_score, 65)

        excluded_slugs = discover_candidates.load_excluded_slugs(REPO_ROOT / "data" / "exclusions.json")
        self.assertIn("noefabris/opencode-antigravity-auth", excluded_slugs)
        filtered = discover_candidates.filter_and_rank_candidates(
            [
                {
                    "full_name": "NoeFabris/opencode-antigravity-auth",
                    "name": "opencode-antigravity-auth",
                    "description": "Antigravity OAuth plugin.",
                    "language": "TypeScript",
                    "stargazers_count": 10000,
                    "license": {"spdx_id": "MIT"},
                    "pushed_at": "2026-11-26T00:00:00Z",
                }
            ],
            excluded_slugs,
            min_stars=5,
            min_score=0,
        )
        self.assertEqual(filtered, [])

    def test_discovery_tightened_policy_true_positives_and_true_negatives(self):
        region_true_positives = [
            (
                "antigravity-bypass-russia",
                "Google Antigravity & Gemini bypass in Russia (Windows & macOS, No VPN, SmartDNS NRPT & SIMD binary patcher)",
            ),
            (
                "antigravity-bypass-russia",
                "Desktop helper utility for Google Antigravity.",
            ),
            (
                "antigravity-smartdns-helper",
                "SmartDNS NRPT launcher for Google Antigravity.",
            ),
            (
                "antigravity-novpn",
                "Google Antigravity patcher for restricted users (No VPN).",
            ),
            (
                "antigravity-unlocker",
                "Google Antigravity bypass in Belarus for desktop.",
            ),
        ]
        for name, desc in region_true_positives:
            score, reasons = discover_candidates.score_candidate(
                {
                    "name": name,
                    "description": desc,
                    "language": "C++",
                    "stargazers_count": 300,
                    "license": {"spdx_id": "MIT"},
                }
            )
            self.assertIn("penalty:region-bypass", reasons, f"Missed region bypass: {name} | {desc}")
            self.assertLess(score, 55, f"Region bypass score too high ({score}): {name} | {desc}")

        tos_true_positives = [
            (
                "dsh-agy",
                "OAuth auth + model access plugin for Antigravity with multi-account pool, 429 rotation.",
            ),
            (
                "agy-oauth-pool",
                "Google Antigravity multi-account pool for shared inference traffic.",
            ),
            (
                "antigravity-429-rotator",
                "Automatic 429 rotation proxy for Google Antigravity requests.",
            ),
            (
                "agy-cred-relay",
                "Credential-relay proxy forwarding Antigravity sessions to third-party clients.",
            ),
            (
                "antigravity-model-auth",
                "OAuth auth + model access plugin for external agents.",
            ),
            (
                "flow-antigravity-pool",
                "Google Flow and Antigravity multi-account pool with 429 failover.",
            ),
            (
                "google-flow-oauth-relay",
                "OAuth token relay for Google Flow accounts.",
            ),
        ]
        for name, desc in tos_true_positives:
            score, reasons = discover_candidates.score_candidate(
                {
                    "name": name,
                    "description": desc,
                    "language": "TypeScript",
                    "stargazers_count": 400,
                    "license": {"spdx_id": "MIT"},
                }
            )
            self.assertIn("penalty:tos-proxy-risk", reasons, f"Missed ToS proxy risk: {name} | {desc}")
            self.assertLess(score, 55, f"ToS proxy score too high ({score}): {name} | {desc}")

        flow_score, flow_reasons = discover_candidates.score_candidate(
            {
                "name": "flow2api",
                "description": "OpenAI and Gemini compatible API gateway for Google Flow (Veo 3.1, Nano Banana, and Omni) featuring multi-account pooling, automatic cookie refresh, and proxy support.",
                "language": "Python",
                "stargazers_count": 3200,
                "license": {"spdx_id": "MIT"},
            }
        )
        self.assertNotIn("penalty:tos-proxy-risk", flow_reasons, f"False positive tos-proxy-risk on flow2api: {flow_reasons}")
        self.assertGreaterEqual(flow_score, 60)

        legitimate_tools = [
            (
                "antigravity-proxy",
                "Transparent Windows DLL-injection proxy utility that routes Antigravity process traffic through SOCKS5/HTTP proxies without requiring TUN mode.",
                "C++",
            ),
            (
                "liftgate",
                "Run Antigravity as a local OpenAI Responses and Anthropic Messages gateway via official agy acp over stdio with native GPUI desktop and TUI controls (no account pool).",
                "Rust",
            ),
            (
                "agy-gyro",
                "High-performance Rust local Antigravity Enterprise Gateway (genai wire protocol), transient HTTP 429/5xx retry proxy, and live token usage monitor.",
                "Rust",
            ),
            (
                "ACP-Ant",
                "OpenAI and Anthropic compatible API server bridging Google's official Antigravity CLI over ACP with per-account proxy and tool-calling support.",
                "Python",
            ),
            (
                "paseo-agy-acp",
                "Apache-2.0 Paseo provider powered by the official agy acp kernel enabling dual Antigravity Pro account coexistence, mode mapping, admission queuing, and skill discovery.",
                "TypeScript",
            ),
            (
                "pi-antigravity-acp-provider",
                "First-class Agent Client Protocol (agy acp) provider extension bridging Google Antigravity CLI sessions without reverse-engineered OAuth.",
                "TypeScript",
            ),
            (
                "agy-auth",
                "Lightweight Go CLI utility for fast multi-account profile management and credential switching across Google Antigravity CLI (agy) and Desktop.",
                "Go",
            ),
            (
                "agy-switch",
                "Cross-platform Tauri desktop app, tray widget, and CLI synchronizing Antigravity accounts, quota-based smart switching, and token analytics.",
                "Rust",
            ),
            (
                "paragravity",
                "Non-invasive parallel multi-account and isolated sandbox instance manager for Google Antigravity.",
                "Python",
            ),
        ]
        for name, desc, lang in legitimate_tools:
            score, reasons = discover_candidates.score_candidate(
                {
                    "name": name,
                    "description": desc,
                    "language": lang,
                    "stargazers_count": 200,
                    "license": {"spdx_id": "MIT"},
                }
            )
            self.assertNotIn("penalty:region-bypass", reasons, f"False positive region-bypass on {name}")
            self.assertNotIn("penalty:tos-proxy-risk", reasons, f"False positive tos-proxy-risk on {name}")
            self.assertGreaterEqual(score, 60, f"Legitimate tool scored too low ({score}): {name} {reasons}")


class TestCliAndSubmissionParser(unittest.TestCase):
    def test_cli_search_stats_and_add(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat_path = Path(tmp) / "tools.json"
            cat_path.write_text(json.dumps(make_sample_catalog()), encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = aat_cli.main(["--catalog", str(cat_path), "search", "quota", "--json"])
            self.assertEqual(rc, 0)
            items = json.loads(buf.getvalue())
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["id"], "alpha-tool")

            rc_add = aat_cli.main(
                [
                    "--catalog",
                    str(cat_path),
                    "add",
                    "--repo",
                    "acme/gamma-acp",
                    "--category",
                    "ide-extensions-cockpits",
                    "--desc-en",
                    "Streams Antigravity ACP events into a local inspector.",
                    "--desc-zh",
                    "将 Antigravity ACP 事件流式输出到本地检查器。",
                    "--reason-en",
                    "Built specifically for Antigravity agy acp protocol inspection.",
                    "--reason-zh",
                    "专为 Antigravity agy acp 协议调试而设计。",
                    "--platforms",
                    "Cross-Platform",
                    "--tags",
                    "ACP,CLI",
                ]
            )
            self.assertEqual(rc_add, 0)
            updated = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual(len(updated["tools"]), 3)

    def test_submission_parser_valid_and_duplicate(self):
        cat = make_sample_catalog()
        valid_body = """
### Tool Name

GammaBridge

### Repository / Project URL

https://github.com/acme/gamma-bridge

### Category

IDE Extensions & Cockpits

### One-line Description (English)

Bridges Antigravity IDE session events to local webhooks.

### Antigravity Exclusivity Rationale

Hooks directly into Antigravity IDE SessionStart and Stop lifecycle events.

### Platforms

Windows, macOS

### Tags

CLI, Hooks
"""
        entry, errors = parse_submission.build_candidate_entry(parse_submission.parse_issue_form(valid_body), cat)
        self.assertEqual(errors, [])
        self.assertEqual(entry["repo"], "acme/gamma-bridge")
        self.assertEqual(entry["category"], "ide-extensions-cockpits")
        comment = parse_submission.render_triage_comment(entry, errors)
        self.assertIn("<!-- aat-submission-triage -->", comment)

        dup_body = valid_body.replace("acme/gamma-bridge", "acme/alpha-tool")
        _, dup_errors = parse_submission.build_candidate_entry(parse_submission.parse_issue_form(dup_body), cat)
        self.assertTrue(any("Duplicate submission" in e for e in dup_errors))

        excl_map = parse_submission.load_exclusions_map(REPO_ROOT / "data" / "exclusions.json")
        excl_body = valid_body.replace("acme/gamma-bridge", "NoeFabris/opencode-antigravity-auth")
        _, excl_errors = parse_submission.build_candidate_entry(
            parse_submission.parse_issue_form(excl_body), cat, exclusions=excl_map
        )
        self.assertTrue(any("Excluded repository (`tos-risk-proxy`)" in e for e in excl_errors))

    def test_cli_recommend_and_compare(self):
        real_cat = REPO_ROOT / "data" / "tools.json"
        real_snap = REPO_ROOT / "data" / "health_snapshot.json"

        buf_en = io.StringIO()
        with redirect_stdout(buf_en):
            rc_en = aat_cli.main(
                ["--catalog", str(real_cat), "--snapshot", str(real_snap), "recommend", "windows proxy", "--json"]
            )
        self.assertEqual(rc_en, 0)
        recs_en = json.loads(buf_en.getvalue())
        self.assertGreaterEqual(len(recs_en), 1)
        self.assertEqual(recs_en[0]["id"], "antigravity-proxy")
        self.assertGreater(recs_en[0]["match_score"], 0)

        buf_zh = io.StringIO()
        with redirect_stdout(buf_zh):
            rc_zh = aat_cli.main(
                ["--catalog", str(real_cat), "--snapshot", str(real_snap), "recommend", "硬链接", "--lang", "zh", "--json"]
            )
        self.assertEqual(rc_zh, 0)
        recs_zh = json.loads(buf_zh.getvalue())
        self.assertEqual(recs_zh[0]["id"], "antigravity-junction-skill-fix")

        buf_cmp = io.StringIO()
        with redirect_stdout(buf_cmp):
            rc_cmp = aat_cli.main(
                ["--catalog", str(real_cat), "--snapshot", str(real_snap), "compare", "liftgate", "agy-gyro", "--markdown"]
            )
        self.assertEqual(rc_cmp, 0)
        md_out = buf_cmp.getvalue()
        self.assertIn("liftgate", md_out)
        self.assertIn("agy-gyro", md_out)

        rc_bad = aat_cli.main(["--catalog", str(real_cat), "--snapshot", str(real_snap), "compare", "liftgate"])
        self.assertEqual(rc_bad, 1)
        rc_too_many = aat_cli.main(
            ["--catalog", str(real_cat), "--snapshot", str(real_snap), "compare", "a", "b", "c", "d", "e"]
        )
        self.assertEqual(rc_too_many, 1)

        # Stopword & substring guard: "i need a theme" should rank dedicated theme tools (including obsidian-prism),
        # never match single-letter "tag:i", and "workflow" must not trigger "flow"
        catalog_obj, health_map, cat_map, enriched = aat_cli.load_enriched_catalog(real_cat, real_snap)
        _ = catalog_obj, health_map, cat_map
        theme_recs = aat_cli.recommend_tools(enriched, "i need a theme", limit=3)
        self.assertIn(
            theme_recs[0]["id"],
            {"antigravity-codex-theme", "chuanban-antigravity-theme-patch", "obsidian-prism"},
        )
        self.assertIn("obsidian-prism", [r["id"] for r in theme_recs])
        self.assertTrue(all("tag:i" not in r["match_reasons"] for r in theme_recs))

        wf_recs = aat_cli.recommend_tools(enriched, "workflow", limit=5)
        self.assertTrue(all("syn-name:flow" not in r["match_reasons"] for r in wf_recs))

        # Markdown pipe/newline escaping in compare
        md_esc = aat_cli.render_comparison_markdown(
            [
                {
                    **enriched[0],
                    "name": "Tool|One",
                    "tags": ["Tag|A\nLine2"],
                    "exclusivity_reason_en": "Built | specifically\nfor agy",
                },
                enriched[1],
            ]
        )
        self.assertIn(r"Tool\|One", md_esc)
        self.assertIn(r"Tag\|A Line2", md_esc)
        self.assertIn(r"Built \| specifically for agy", md_esc)

    def test_cli_remove_and_doctor(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat_path = Path(tmp) / "tools.json"
            cat_path.write_text(json.dumps(make_sample_catalog()), encoding="utf-8")

            rc_missing = aat_cli.main(["--catalog", str(cat_path), "remove", "non-existent-tool"])
            self.assertEqual(rc_missing, 1)

            rc_rm = aat_cli.main(["--catalog", str(cat_path), "remove", "beta-tool"])
            self.assertEqual(rc_rm, 0)
            after = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual([t["id"] for t in after["tools"]], ["alpha-tool"])

            # Removing the last remaining tool fails schema validation (tools must be non-empty)
            rc_last = aat_cli.main(["--catalog", str(cat_path), "remove", "alpha-tool"])
            self.assertEqual(rc_last, 1)
            still_there = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual([t["id"] for t in still_there["tools"]], ["alpha-tool"])

        with tempfile.TemporaryDirectory() as tmp:
            j_dir = Path(tmp) / "fake_skill"
            j_dir.mkdir()
            self.assertFalse(aat_cli._is_reparse_or_symlink(j_dir))
            with mock.patch("os.lstat", return_value=mock.Mock(st_file_attributes=0x0400)):
                self.assertTrue(aat_cli._is_reparse_or_symlink(j_dir))

        real_cat = json.loads((REPO_ROOT / "data" / "tools.json").read_text(encoding="utf-8"))
        snap = json.loads((REPO_ROOT / "data" / "health_snapshot.json").read_text(encoding="utf-8"))
        health_map = {r["full_name"].lower(): r for r in snap.get("repositories", [])}
        cat_map = {c["id"]: c for c in real_cat.get("categories", [])}
        enriched = [aat_cli.enrich_tool(t, health_map, cat_map) for t in real_cat["tools"]]

        win_report = aat_cli.run_doctor(
            enriched,
            env_probe={
                "os": "Windows",
                "agy_in_path": True,
                "proxy_configured": True,
                "proxy_vars": ["HTTPS_PROXY"],
                "windows_junction_risk": True,
                "junction_paths": [r"C:\Users\demo\.gemini\config\skills\my-skill"],
            },
        )
        win_ids = {t["id"] for t in win_report["recommended_tools"]}
        self.assertIn("antigravity-junction-skill-fix", win_ids)
        self.assertIn("antigravity-proxy", win_ids)
        self.assertIn("agy-hud", win_ids)
        self.assertEqual(win_report["checks"][0]["severity"], "warn")

        mac_report = aat_cli.run_doctor(
            enriched,
            env_probe={
                "os": "macOS",
                "agy_in_path": False,
                "proxy_configured": False,
                "proxy_vars": [],
                "windows_junction_risk": False,
                "junction_paths": [],
            },
        )
        mac_ids = {t["id"] for t in mac_report["recommended_tools"]}
        self.assertIn("agy-remote-wecom", mac_ids)
        self.assertIn("antigravity-cli", mac_ids)

        buf_doc = io.StringIO()
        with redirect_stdout(buf_doc):
            rc_doc = aat_cli.main(
                [
                    "--catalog",
                    str(REPO_ROOT / "data" / "tools.json"),
                    "--snapshot",
                    str(REPO_ROOT / "data" / "health_snapshot.json"),
                    "doctor",
                    "--os",
                    "linux",
                    "--json",
                ]
            )
        self.assertEqual(rc_doc, 0)
        parsed = json.loads(buf_doc.getvalue())
        self.assertEqual(parsed["environment"]["os"], "Linux")

    def test_submission_parser_normalization_and_url_edge_cases(self):
        self.assertEqual(
            parse_submission.extract_github_slug("https://GITHUB.COM/acme/agy-tool.GIT/?tab=readme#top"),
            "acme/agy-tool",
        )
        self.assertIsNone(parse_submission.extract_github_slug("https://github.com/../evil"))
        self.assertEqual(
            parse_submission.normalize_platforms("macos / win | vs code、windows, antigravity"),
            ["macOS", "Windows", "VS Code", "Antigravity IDE"],
        )
        self.assertEqual(parse_submission.normalize_platforms("Solaris"), ["Cross-Platform"])
        cat = make_sample_catalog()
        body = """
### Tool Name

GammaEdge

### Repository / Project URL

https://github.com/acme/gamma-edge.git?ref=main#install

### Category

IDE Extensions & HUDs

### One-line Description (English)

Bridges Antigravity agy acp streams with low-latency buffering.

### Antigravity Exclusivity Rationale

Built directly around Google Antigravity agy acp stdio transport.

### Antigravity Exclusivity Rationale (Chinese, Optional)

专为 Google Antigravity agy acp 标准传输构建。

### Platforms

macos, win32, vscode

### Tags

ACP, CLI
"""
        entry, errors = parse_submission.build_candidate_entry(parse_submission.parse_issue_form(body), cat)
        self.assertEqual(errors, [])
        self.assertEqual(entry["repo"], "acme/gamma-edge")
        self.assertEqual(entry["platforms"], ["macOS", "Windows", "VS Code"])
        self.assertEqual(entry["exclusivity_reason_zh"], "专为 Google Antigravity agy acp 标准传输构建。")

    def test_cli_end_to_end_smoke(self):
        real_cat = str(REPO_ROOT / "data" / "tools.json")
        real_snap = str(REPO_ROOT / "data" / "health_snapshot.json")

        buf_stats = io.StringIO()
        with redirect_stdout(buf_stats):
            self.assertEqual(aat_cli.main(["--catalog", real_cat, "--snapshot", real_snap, "stats", "--json"]), 0)
        stats_data = json.loads(buf_stats.getvalue())
        self.assertGreaterEqual(stats_data["total_tools"], 37)

        buf_rec = io.StringIO()
        with redirect_stdout(buf_rec):
            self.assertEqual(aat_cli.main(["--catalog", real_cat, "--snapshot", real_snap, "recommend", "quota hud"]), 0)
        self.assertIn("recommended Antigravity-exclusive tool", buf_rec.getvalue())

        buf_cmp = io.StringIO()
        with redirect_stdout(buf_cmp):
            self.assertEqual(
                aat_cli.main(
                    ["--catalog", real_cat, "--snapshot", real_snap, "compare", "agy-fast", "antigravity-agy-dart", "--markdown", "--lang", "zh"]
                ),
                0,
            )
        self.assertIn("专有性依据", buf_cmp.getvalue())

        buf_doc = io.StringIO()
        with redirect_stdout(buf_doc):
            self.assertEqual(
                aat_cli.main(
                    ["--catalog", real_cat, "--snapshot", real_snap, "doctor", "--os", "windows", "--lang", "zh"]
                ),
                0,
            )
        self.assertIn("本地环境体检 (Windows)", buf_doc.getvalue())

    def test_wave2_review_regressions_and_guards(self):
        legitimate_cases = [
            ("antigravity-hud", "Dependency-free statusline for agy showing Gemini and Claude model limits."),
            ("antigravity-meter", "Free, open-source Antigravity HUD for Gemini and Claude quotas."),
            ("agy-acp-gateway", "Official agy acp gateway exposing Claude models behind an HTTP proxy."),
            ("antigravity-webui", "Self-hosted Antigravity web UI behind a reverse proxy with OAuth."),
            ("antigravity-auth-hud", "OAuth account switcher and rate limit monitor for Google Antigravity."),
        ]
        for name, desc in legitimate_cases:
            score, reasons = discover_candidates.score_candidate(
                {
                    "name": name,
                    "description": desc,
                    "language": "TypeScript",
                    "stargazers_count": 600,
                    "license": {"spdx_id": "MIT"},
                }
            )
            self.assertNotIn("penalty:tos-proxy-risk", reasons, f"False positive on {desc}")
            self.assertGreaterEqual(score, 75, f"Unexpected low score for {desc}: {score} {reasons}")

        for name, desc in (
            ("antigravity-cleaner", "Region eligibility and HTTP 403 restriction bypass patcher."),
            ("Antigravity", "Google account geo-restriction bypass launcher."),
        ):
            b_score, b_reasons = discover_candidates.score_candidate(
                {
                    "name": name,
                    "description": desc,
                    "language": "Go",
                    "stargazers_count": 400,
                    "license": {"spdx_id": "Apache-2.0"},
                }
            )
            self.assertIn("penalty:region-bypass", b_reasons)
            self.assertLess(b_score, 55)

        long_pipe_desc = ("A" * 119) + "|tail|more"
        md = discover_candidates.render_markdown_table(
            [
                {
                    "full_name": "acme/antigravity-md",
                    "url": "https://github.com/acme/antigravity-md",
                    "stars": 100,
                    "language": "Python",
                    "license": "MIT",
                    "pushed_at": "2026-11-26",
                    "signals": ["dedicated-name"],
                    "score": 85,
                    "description": long_pipe_desc,
                }
            ]
        )
        self.assertNotIn("\\ |", md)

        malformed = {
            "schema_version": "1.0.0",
            "repository": "wllzhang/awesome-antigravity-tools",
            "exclusions": [
                {
                    "repo": "acme/bad.git",
                    "category": ["bad"],
                    "reason_en": "Invalid repo suffix and non-string category.",
                    "reason_zh": "无效仓库后缀与非字符串分类。",
                    "excluded_at": "2026-11-26",
                },
                {
                    "repo": "../evil",
                    "category": "pruned-stale",
                    "reason_en": "Traversal path should be rejected.",
                    "reason_zh": "应拒绝路径穿越格式。",
                    "excluded_at": "2026-11-26",
                },
            ],
        }
        errs = validate_catalog.validate_exclusions_data(malformed, catalog_data={"tools": None})
        self.assertTrue(any("acme/bad.git" in e for e in errs))
        self.assertTrue(any("../evil" in e for e in errs))
        self.assertTrue(any("invalid exclusion category" in e for e in errs))

        with tempfile.TemporaryDirectory() as tmp:
            cat_path = Path(tmp) / "tools.json"
            cat_path.write_text(json.dumps(make_sample_catalog()), encoding="utf-8")
            snap_path = Path(tmp) / "snapshot.json"
            snap_path.write_text(json.dumps({"tools": {}}), encoding="utf-8")
            rc_excl = aat_cli.main(
                [
                    "--catalog",
                    str(cat_path),
                    "--snapshot",
                    str(snap_path),
                    "add",
                    "--repo",
                    "NoeFabris/opencode-antigravity-auth",
                    "--category",
                    "ide-extensions-cockpits",
                    "--desc-en",
                    "Excluded OAuth plugin for testing CLI gate.",
                    "--desc-zh",
                    "用于测试 CLI 剔除门禁的排除仓库。",
                    "--reason-en",
                    "Should be rejected by exclusions ledger gate.",
                    "--reason-zh",
                    "应被剔除清单门禁拦截。",
                    "--platforms",
                    "Cross-Platform",
                    "--tags",
                    "Test",
                ]
            )
            self.assertEqual(rc_excl, 1)

            out_md = Path(tmp) / "nested" / "radar.md"
            out_sh = Path(tmp) / "nested" / "commands.sh"
            orig_search = discover_candidates.search_github_repos
            orig_argv = sys.argv
            try:
                def fail_search(*args, **kwargs):
                    raise RuntimeError("API rate limit")

                discover_candidates.search_github_repos = fail_search
                sys.argv = ["discover_candidates.py", "--catalog", str(cat_path), "--out", str(out_md)]
                self.assertEqual(discover_candidates.main(), 1)

                def ok_search(query, per_page=25, token="", *, raise_on_error=False):
                    if "agy in:name" in query:
                        return [
                            {
                                "full_name": "acme/agy-widget",
                                "name": "agy-widget",
                                "html_url": "https://github.com/acme/agy-widget",
                                "description": "Compact agy cockpit HUD for Antigravity.",
                                "language": "Rust",
                                "stargazers_count": 120,
                                "license": {"spdx_id": "MIT"},
                                "pushed_at": "2026-11-25T00:00:00Z",
                            }
                        ]
                    return []

                discover_candidates.search_github_repos = ok_search
                sys.argv = [
                    "discover_candidates.py",
                    "--catalog",
                    str(cat_path),
                    "--out",
                    str(out_md),
                    "--out-aat-cmd",
                    str(out_sh),
                ]
                self.assertEqual(discover_candidates.main(), 0)
                self.assertIn("acme/agy-widget", out_md.read_text(encoding="utf-8"))
                self.assertIn("aat_cli.py add", out_sh.read_text(encoding="utf-8"))
            finally:
                discover_candidates.search_github_repos = orig_search
                sys.argv = orig_argv


    def test_packaging_metadata_and_fail_fast_bundled_targets(self):
        import tomllib
        import types

        pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIn("setuptools>=77", pyproject["build-system"]["requires"])
        self.assertEqual(pyproject["project"]["license"], "MIT")
        self.assertEqual(pyproject["project"]["license-files"], ["LICENSE"])
        self.assertEqual(
            pyproject["project"]["scripts"],
            {
                "aat": "awesome_antigravity_tools.aat_cli:main",
                "aat-mcp": "awesome_antigravity_tools.mcp_server:main",
            },
        )
        self.assertEqual(pyproject["tool"]["setuptools"]["packages"], ["awesome_antigravity_tools"])
        self.assertEqual(
            pyproject["tool"]["setuptools"]["package-dir"],
            {"awesome_antigravity_tools": "scripts"},
        )

        # Load setup.py with lightweight stub setuptools modules so this test stays 100% stdlib-only
        fake_setuptools = types.ModuleType("setuptools")
        fake_setuptools.setup = lambda **kwargs: None  # type: ignore[attr-defined]
        fake_cmd = types.ModuleType("setuptools.command")
        fake_build_py_mod = types.ModuleType("setuptools.command.build_py")

        class _StubBuildPy:
            def run(self) -> None:
                pass

            def get_outputs(self, include_bytecode: int = 1) -> list[str]:
                return []

        fake_build_py_mod.build_py = _StubBuildPy  # type: ignore[attr-defined]

        with mock.patch.dict(
            sys.modules,
            {
                "setuptools": fake_setuptools,
                "setuptools.command": fake_cmd,
                "setuptools.command.build_py": fake_build_py_mod,
            },
        ):
            spec = importlib.util.spec_from_file_location("aat_setup_test", REPO_ROOT / "setup.py")
            assert spec and spec.loader
            setup_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(setup_mod)

        with tempfile.TemporaryDirectory() as tmp:
            build_lib = Path(tmp) / "build_lib"
            pairs = setup_mod.resolve_bundled_targets(REPO_ROOT, build_lib)
            self.assertEqual(len(pairs), len(setup_mod.BUNDLED_FILES))
            for src, dst in pairs:
                self.assertTrue(src.is_file())
                self.assertEqual(dst.parent, build_lib / "awesome_antigravity_tools" / "_bundled")

            incomplete_root = Path(tmp) / "incomplete_sdist"
            (incomplete_root / "data").mkdir(parents=True)
            (incomplete_root / "data" / "tools.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(FileNotFoundError) as ctx:
                setup_mod.resolve_bundled_targets(incomplete_root, build_lib)
            self.assertIn("llms.txt", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
