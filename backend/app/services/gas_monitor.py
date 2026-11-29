"""瓦斯监测领域服务：新测点按巷道现行接续范围受理，登记时快照采用版本与覆盖范围。"""
from __future__ import annotations

from typing import Any

from app import business_rules as br
from app.services.base import BaseModuleService


class GasMonitorService(BaseModuleService):
    MODULE = "gas_monitor"
    ENTITY = "监测记录"
    OPERATION_TERM = "记录监测"
    LIST_FIELDS = ["监测位置", "瓦斯浓度", "一氧化碳", "监测时刻", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["监测位置", "瓦斯浓度", "一氧化碳"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"记录监测": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def create_precheck(self, values: dict[str, Any]) -> list[str]:
        ok, reason, _basis = br.check_gas_point(str(values.get("监测位置") or ""))
        return [] if ok else [reason]

    def decorate_entry(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        ok, _reason, basis = br.check_gas_point(str(values.get("监测位置") or ""))
        if ok and basis:
            entry.update(basis)
