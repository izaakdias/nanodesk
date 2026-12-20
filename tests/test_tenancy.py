import pytest
import yaml

from nanodesk.core.tenancy import TenantConfigError, load_tenants
from nanodesk.tools.catalog import registry
from nanodesk.wiring import TENANTS_DIR


def test_shipped_configs_load():
    tenants = load_tenants(TENANTS_DIR, registry)
    assert set(tenants) == {"telco", "bistro"}


def _write(tmp_path, **overrides):
    cfg = yaml.safe_load((TENANTS_DIR / "bistro.yaml").read_text())
    cfg.update(overrides)
    (tmp_path / "t.yaml").write_text(yaml.safe_dump(cfg))


def test_unknown_tool_fails_at_load(tmp_path):
    _write(tmp_path, tools={"allowed": ["search_kbb"], "scopes": ["kb:read"]})
    with pytest.raises(TenantConfigError, match="unknown tool"):
        load_tenants(tmp_path, registry)


def test_unknown_key_fails_at_load(tmp_path):
    _write(tmp_path, temperature=0.9)
    with pytest.raises(TenantConfigError, match="extra"):
        load_tenants(tmp_path, registry)


def test_auto_approve_must_be_allowed(tmp_path):
    _write(tmp_path, tools={"allowed": ["search_kb"], "scopes": ["kb:read"], "auto_approve": ["open_ticket"]})
    with pytest.raises(TenantConfigError, match="auto_approve"):
        load_tenants(tmp_path, registry)


def test_system_prompt_tells_the_model_today():
    from datetime import date

    from nanodesk.core.tenancy import system_prompt

    tenant = load_tenants(TENANTS_DIR, registry)["telco"]
    prompt = system_prompt(tenant, date(2026, 12, 20))
    assert "20/12/2026" in prompt and "domingo" in prompt
