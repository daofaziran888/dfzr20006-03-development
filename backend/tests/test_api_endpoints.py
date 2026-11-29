"""跨模块API端点测试。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "backend"))

from app.main import app

client = TestClient(app)


def _reload_store():
    """重置内存数据（API 测试共享同一 store，用例间需互相独立）。"""
    import importlib
    import app.seed
    importlib.reload(app.seed)
    from app.store import store as s
    s._tables = {
        name: [dict(row) for row in rows]
        for name, rows in app.seed.SEED_ROWS.items()
    }
    return s


class TestHealthAndOverview:
    """基础端点。"""

    def test_health(self):
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["modules"] == 19

    def test_overview(self):
        resp = client.get("/api/overview")
        assert resp.status_code == 200
        data = resp.json()
        assert "cards" in data
        assert "modules" in data


class TestModuleCRUD:
    """CRUD基本操作。"""

    def test_list_mine_register(self):
        resp = client.get("/api/mine_register")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 5

    def test_get_mine_entry(self):
        resp = client.get("/api/mine_register/1")
        assert resp.status_code == 200
        assert resp.json()["矿山名称"] == "西山煤业一号矿"

    def test_create_entry_missing_fields(self):
        resp = client.post("/api/mine_register", json={"values": {"矿山名称": "测试"}})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False

    def test_create_entry_success(self):
        resp = client.post("/api/mine_register", json={
            "values": {"矿山名称": "测试矿山", "开采矿种": "测试矿", "设计产能": "100吨"}
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_run_action(self):
        resp = client.post("/api/mine_register/3/actions", json={"action": "核定矿山"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["entry"]["status"] == "已确认"


class TestCrossModuleEndpoints:
    """跨模块端点。"""

    def test_mine_to_license(self):
        resp = client.get("/api/cross/mine-to-license/1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_license_to_shaft_valid(self):
        resp = client.get("/api/cross/license-to-shaft/1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_license_to_shaft_invalid(self):
        resp = client.get("/api/cross/license-to-shaft/999")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False

    def test_gas_thresholds(self):
        resp = client.get("/api/cross/gas-thresholds")
        assert resp.status_code == 200
        data = resp.json()
        assert data["count"] >= 2

    def test_gas_trigger_inspect(self):
        resp = client.post("/api/cross/gas-trigger-inspect/2")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_inspect_to_hazard(self):
        resp = client.post("/api/cross/inspect-to-hazard/2")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_hazard_verify(self):
        resp = client.get("/api/cross/hazard-verify/1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False  # 已有验收记录

    def test_equip_to_supply(self):
        resp = client.post("/api/cross/equip-to-supply/2")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_accident_to_hazard(self):
        resp = client.post("/api/cross/accident-to-hazard/1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_closure_prerequisites(self):
        resp = client.get("/api/cross/closure-prerequisites")
        assert resp.status_code == 200
        data = resp.json()
        assert "can_close" in data

    def test_env_for_closure(self):
        resp = client.get("/api/cross/env-for-closure/1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_foreman_to_inspect(self):
        resp = client.post("/api/cross/foreman-to-inspect/1")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True

    def test_dashboard(self):
        resp = client.get("/api/cross/dashboard")
        assert resp.status_code == 200
        data = resp.json()
        assert "gas_alerts" in data

    def test_license_expiry(self):
        resp = client.get("/api/cross/license-expiry")
        assert resp.status_code == 200
        data = resp.json()
        assert "expiring" in data

    def test_rectify_overdue(self):
        resp = client.get("/api/cross/rectify-overdue")
        assert resp.status_code == 200
        data = resp.json()
        assert "overdue" in data

    def test_rectify_overview(self):
        resp = client.get("/api/cross/rectify-overview")
        assert resp.status_code == 200
        data = resp.json()
        assert "total" in data

    def test_persona_modules(self):
        resp = client.get("/api/cross/persona-modules?persona=安监员")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["modules"]) == 8

    def test_persona_check(self):
        resp = client.get("/api/cross/persona-check?persona=安监员&module=mine_register")
        assert resp.status_code == 200
        data = resp.json()
        assert data["access"] is True

    def test_all_snapshots(self):
        resp = client.get("/api/cross/all-snapshots")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 19


class TestShaftRevisionHandoverEndpoints:
    """井巷换版 → 通风接续 → 瓦斯测点 端点。"""

    def test_publish_revision_via_action(self):
        _reload_store()
        resp = client.post("/api/shaft_plan/4/actions", json={"action": "发布换版"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert "VHAND" in data["message"]

    def test_handover_listed_as_module(self):
        _reload_store()
        client.post("/api/shaft_plan/4/actions", json={"action": "发布换版"})
        resp = client.get("/api/vent_handover")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1
        row = data["items"][0]
        assert row["巷道标识"] == "西山-主运输巷"
        assert row["status"] == "待接续"

    def test_gas_point_check_endpoint(self):
        _reload_store()
        client.post("/api/shaft_plan/4/actions", json={"action": "发布换版"})
        resp = client.get("/api/cross/gas-point-check", params={"location": "西山-主运输巷-230m"})
        assert resp.status_code == 200
        assert resp.json()["ok"] is False
        # 办结接续后同一位置放行
        client.post("/api/ventilation/5/actions", json={"action": "继续办理"})
        client.post("/api/vent_handover/1/actions", json={"action": "办理接续"})
        resp = client.get("/api/cross/gas-point-check", params={"location": "西山-主运输巷-230m"})
        assert resp.json()["ok"] is True
        assert resp.json()["basis"]["依据范围"] == 250

    def test_gas_point_registry_and_basis(self):
        _reload_store()
        client.post("/api/shaft_plan/4/actions", json={"action": "发布换版"})
        client.post("/api/ventilation/5/actions", json={"action": "继续办理"})
        client.post("/api/vent_handover/1/actions", json={"action": "办理接续"})
        resp = client.get("/api/cross/gas-point-registry")
        assert resp.status_code == 200
        items = resp.json()["items"]
        main = next(row for row in items if row["巷道标识"] == "西山-主运输巷")
        assert main["现行范围"]["range_m"] == 250
        resp = client.get("/api/cross/gas-point-basis/6")
        assert resp.status_code == 200
        data = resp.json()
        assert data["登记依据"]["依据范围"] == 210
        assert data["现行范围"]["range_m"] == 250

    def test_roadway_range_endpoint(self):
        _reload_store()
        resp = client.get("/api/cross/roadway-range", params={"roadway": "西山-主运输巷"})
        assert resp.status_code == 200
        assert resp.json()["现行范围"]["range_m"] == 210

    def test_gas_create_out_of_range_rejected(self):
        _reload_store()
        resp = client.post("/api/gas_monitor", json={"values": {
            "监测位置": "西山-主运输巷-230m", "瓦斯浓度": "0.5%", "一氧化碳": "9",
        }})
        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert "0-210m" in data["message"]


class TestExport:
    """导出功能测试。"""

    def test_export_csv(self):
        resp = client.get("/api/mine_register/export")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers["content-type"]