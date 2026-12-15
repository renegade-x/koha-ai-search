"""Group G: non-functional and security (TC-31 to TC-34).

Latency numbers are MEASURED and recorded with record_property (JUnit XML). The assertion
is the R08 acceptance target (p95 <= 2.0 s); it is a target, not a result.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from kohasearch.ai.providers.fake import FakeEmbeddingProvider
from kohasearch.web.app import create_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from load_test import run_load, run_sequential  # noqa: E402

R08_P95_TARGET_MS = 2000.0


@pytest.mark.nf
def test_tc_31_response_time_target(services_factory, mini_catalog, record_property):
    services = services_factory(mini_catalog)
    stats = run_sequential(services.adapter, n=60)
    record_property("p50_ms", stats["p50_ms"])
    record_property("p95_ms", stats["p95_ms"])
    record_property("provider", "fake")
    assert stats["errors"] == 0
    assert stats["p95_ms"] <= R08_P95_TARGET_MS


@pytest.mark.nf
@pytest.mark.real_model
def test_tc_31b_response_time_real_model(services_factory, mini_catalog, record_property):
    from kohasearch.ai.providers.sbert_local import SbertLocalProvider
    from kohasearch.config import load_settings

    settings = load_settings()
    provider = SbertLocalProvider(
        settings.get("ai.model_name"), settings.get("ai.model_revision"), 1
    )
    services = services_factory(
        mini_catalog,
        provider=provider,
        index_provider=provider,
        overrides={"ai": {"provider": "sbert_local"}},
    )
    record_property("cold_start_ms", services.adapter.warm_up())
    stats = run_sequential(services.adapter, n=60)
    record_property("p50_ms", stats["p50_ms"])
    record_property("p95_ms", stats["p95_ms"])
    record_property("fallbacks", stats["fallbacks"])
    assert stats["errors"] == 0
    assert stats["p95_ms"] <= R08_P95_TARGET_MS


@pytest.mark.nf
@pytest.mark.parametrize("mode", ["ok", "slow"])
def test_tc_32_concurrent_users(services_factory, mini_catalog, record_property, mode):
    provider = FakeEmbeddingProvider(mode=mode, delay_ms=400 if mode == "slow" else 0)
    services = services_factory(
        mini_catalog, provider=provider, overrides={"ai": {"timeout_ms": 150}}
    )
    stats = run_load(services.adapter, threads=20, requests_per_thread=5)
    record_property("mode", mode)
    record_property("requests", stats["requests"])
    record_property("p95_ms", stats["p95_ms"])
    record_property("errors", stats["errors"])
    assert stats["requests"] == 100 and stats["errors"] == 0
    assert stats["unique_run_ids"] == 100  # nothing lost or duplicated
    assert services.sidecar.table_counts()["SearchRun"] == 100
    if mode == "slow":
        assert stats["fallbacks"] == 100  # fallback works under load
    else:
        assert stats["fallbacks"] == 0


@pytest.mark.nf
def test_tc_33_no_secrets_in_the_repository(tmp_path):
    scanner = shutil.which("detect-secrets", path=str(Path(sys.executable).parent))
    if scanner is None:
        pytest.skip("detect-secrets not installed")
    out = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "scan_secrets.py"),
            "--json-out",
            str(tmp_path / "s.json"),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    findings = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    assert findings["results"] == {}, out.stdout
    # Secrets are read only from the environment.
    assert ".env" in (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    config_text = (ROOT / "config" / "default.yaml").read_text(encoding="utf-8")
    for name in ("QUERY_HASH_SALT:", "AI_API_KEY:", "FLASK_SECRET_KEY:", "REVIEWER_TOKEN:"):
        assert name not in config_text


@pytest.mark.nf
def test_tc_34_access_control(services_factory, tiny_catalog):
    services = services_factory(tiny_catalog)
    client = create_app(services).test_client()
    assert client.get("/review").status_code == 403
    assert client.get("/admin/ai-log").status_code == 403
    assert client.post("/review/some-id", data={"action": "accept"}).status_code == 403
    denied = [e for e in services.audit.read_all() if e["event"] == "access_denied"]
    assert [e["path"] for e in denied] == ["/review", "/admin/ai-log", "/review/some-id"]
    # Wrong token is refused; the right token (stub role check) is allowed.
    assert client.get("/review", headers={"X-Reviewer-Token": "nope"}).status_code == 403
    ok = client.get(
        "/review", headers={"X-Reviewer-Token": "test-reviewer-token"}
    )  # pragma: allowlist secret
    assert ok.status_code == 200
