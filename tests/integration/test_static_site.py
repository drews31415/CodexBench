"""Static GitHub Pages dashboard built from the versioned public store (no server, no results/ needed)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from analysis import static_site
from analysis import submission_bundle as sb

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / static_site.PAGE
CATALOG = json.loads((ROOT / "public_data/catalog.json").read_text(encoding="utf-8"))


def test_committed_site_reproduces_from_the_public_store():
    assert static_site.check(ROOT) == []


def test_site_is_static_offline_and_ready_for_pages():
    page = PAGE.read_text(encoding="utf-8")
    assert "Content-Security-Policy" in page and "default-src 'none'" in page
    assert not re.search(r'(?:src|href)\s*=\s*["\']?(?:https?:)?//', page)
    assert (ROOT / static_site.NOJEKYLL).is_file()
    assert 'url=dashboard/' in (ROOT / static_site.REDIRECT).read_text(encoding="utf-8")


def test_site_embeds_every_experiment_from_the_store():
    page = PAGE.read_text(encoding="utf-8")
    data, figures = static_site.site_payload(ROOT)
    embedded = json.loads(sb.extract_embedded(page).decode("utf-8"))
    assert embedded == data
    sb.assert_public(embedded)
    assert set(embedded["releases"]) == {r["release_id"] for r in CATALOG["releases"]} == set()
    assert set(embedded["experiments"]) == {e["key"] for e in CATALOG["experiments"]} == {"aah-track-b-main-v1"}
    assert embedded["synthetic"] == [] and "repository_graphs" not in embedded
    for key, export in embedded["experiments"].items():
        assert (key in figures) == bool(export.get("conditions"))


def test_site_refuses_a_tampered_store(tmp_path):
    shutil.copytree(ROOT / "public_data", tmp_path / "public_data")
    shutil.copytree(ROOT / "analysis/dashboard", tmp_path / "analysis/dashboard")
    (tmp_path / "public_data/experiments/aah-track-b-main-v1/export.json").write_text("{}", encoding="utf-8")
    with pytest.raises(static_site.SiteError):
        static_site.site_payload(tmp_path)
    with pytest.raises(static_site.SiteError):
        static_site.site_payload(tmp_path / "missing")


def _render() -> dict:
    done = subprocess.run(["node", str(Path(__file__).with_name("dashboard_render.js")), str(PAGE)],
                          capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed; the page needs only a browser")
def test_site_renders_every_experiment_view_and_selection():
    result = _render()
    assert result["fails"] == [] and result["kind"] == "site"
    assert result["releases"] == 1  # only the "latest data" view: no fixed release in the store
    data, _ = static_site.site_payload(ROOT)
    export = data["experiments"]["aah-track-b-main-v1"]
    graphs = sum(1 for r in export["runs"].values() for i in r["interventions"] if i["graph_detail"])
    assert result["graphs"] == graphs > 0 and result["cases"] == len(export["runs"]) == 120
    assert result["repos"] == 0 and result["steps"] == 8
    bench = result["probes"]["benchmark:__latest__:aah-track-b-main-v1"]
    p = export["progress"]
    for value in ("과제 × 조건 판정", "연구 질문별 결과", "주요 한계", "결과를 믿을 수 있는 근거", "SWE-bench-Live", "DL-045"):
        assert value in bench, value
    if export["status"] == "EVALUATION_IN_PROGRESS":
        assert "독립 판정 진행 중" in bench and f"독립 판정 {p['evaluated']}/{p['planned']} 슬롯" in bench
        assert bench.count(">대기") == p["planned"] - p["evaluated"]  # one pending mark per unjudged slot
    for c, m in export["conditions"].items():
        assert f"{m['successes']}/{m['valid']}\u00a0·\u00a0" in bench, c


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed; the page needs only a browser")
def test_no_earlier_experiment_or_synthetic_record_is_shown():
    result = _render()
    app = (ROOT / "analysis/dashboard/app.js").read_text(encoding="utf-8")
    for old in ("aah-main-emergency", "Main v1", "Main v2", "AMD-01", "S3 합성", "submission-2026-11-27", "AAH-D04"):
        assert old not in app, old
        for key, page in result["probes"].items():
            assert not isinstance(page, str) or old not in page, (key, old)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed; the page needs only a browser")
def test_site_renders_replay_steps_and_notices():
    result = _render()
    assert result["fails"] == []
    assert result["probes"]["stamps"][0] == "2026-11-27 21:30 UTC (2026-11-28 06:30 KST)"
    assert result["probes"]["stamps"][1] == "2026-12-31 15:05 UTC (2027-01-01 00:05 KST)"
    wf = result["probes"]["wfCheck"]
    assert wf["bad"] == [] and wf["runs"] == 120 and wf["loops"] > 0, wf
    start, loop, end = (result["probes"][k] for k in ("wfStart", "wfLoop", "wfEnd"))
    for page in (start, loop, end):
        assert '<svg class="wf"' in page and "Workflow Graph" in page and "그래프 진단과는 다름" in page
    assert "INITIAL_CONTEXT → <strong>RUN</strong>" in start or "INIT → <strong>RUN</strong>" in start
    assert "RECOVERY_CONTEXT → <strong>RUN</strong>" in loop and "↺ 복구 루프" in loop and 'class="we now loop"' in loop
    assert "FINALIZE → <strong>REPORT</strong>" in end and "<strong>독립 평가</strong> — REPORT 뒤" in end
    for key in ("badHash", "badGraph", "badCase", "badIv", "badCompare"):
        assert "주소 확인" in result["probes"][key], key
    cmp = result["probes"]["compare:__latest__:aah-track-b-main-v1"]
    for value in ("두 실행 비교", "처음 갈라짐", "동시 재생", "정책 효과로 해석하지 않는다", "Trajectory 분석에서 자세히"):
        assert value in cmp, value
    assert cmp.count('<svg class="wf"') == 2 and cmp.count('class="cmp-row') == 9  # two workflow graphs, a row per replay step
    overview = result["probes"]["overview"]
    for value in ("시스템 동작 방식", "핵심 기능 탐색", "연구 결과", "Harness Engineering", "Loop Engineering",
                  "복구 개입 실행 → 독립 PASS", "독립 판정 완료", "SWE-bench-Live"):
        assert value in overview, value
    for key, page in result["probes"].items():
        if ":" in key and key.split(":")[0] in ("overview", "benchmark", "replay", "compare", "graph", "sub"):
            assert 'data-key="exp"' not in page and 'data-key="release"' not in page, key  # one fixed data basis, no selectors


def test_submission_snapshot_keeps_its_frozen_dashboard_sources():
    """docs/submission/dashboard.html is built from the frozen copy, so the evolving Pages dashboard cannot change it."""
    frozen = ROOT / sb.FROZEN_DASHBOARD
    page = (ROOT / "docs/submission" / sb.DASHBOARD_NAME).read_text(encoding="utf-8")
    app = (frozen / "app.js").read_text(encoding="utf-8").strip()
    assert app in page and (frozen / "style.css").read_text(encoding="utf-8").strip() in page
    assert app != (ROOT / "analysis/dashboard/app.js").read_text(encoding="utf-8").strip()


def _chrome() -> str | None:
    for candidate in (os.environ.get("CHROME"), "C:/Program Files/Google/Chrome/Application/chrome.exe",
                      "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "/usr/bin/google-chrome", "/usr/bin/chromium",
                      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
        if candidate and Path(candidate).is_file():
            return candidate
    return None


@pytest.mark.skipif(shutil.which("node") is None or _chrome() is None, reason="needs Node.js and a local Chrome/Edge")
def test_site_in_a_real_browser(tmp_path):
    """Desktop/mobile × light/dark rendering: no overflow, overlapping text or CSP/network/console errors; navigation,
    replay playback, graph interaction and address handling work (Chrome DevTools Protocol, no packages)."""
    shots = os.environ.get("AAH_SCREENSHOT_DIR", "")
    done = subprocess.run(["node", str(Path(__file__).with_name("dashboard_browser.js")), str(PAGE), shots],
                          capture_output=True, text=True, encoding="utf-8", timeout=900)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert "skipped" not in result
    assert result["fails"] == [], result["fails"][:10]
    assert result["checks"] > 500
