"""通风接续领域服务：接续单由井巷设计「发布换版」出具，值班员在此办结或退回。"""
from __future__ import annotations

from typing import Any

from app import business_rules as br
from app.services.base import BaseModuleService


class VentHandoverService(BaseModuleService):
    MODULE = "vent_handover"
    ENTITY = "通风接续单"
    OPERATION_TERM = "办理接续"
    LIST_FIELDS = ["巷道标识", "旧版范围", "新版范围", "办理范围", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["巷道标识", "旧版范围", "新版范围"]
    STATUS_ORDER = ["待接续", "已接续", "已退回"]
    ACTION_RULES = {"办理接续": "已接续", "退回换版": "已退回"}
    NEGATIVE_ACTIONS = ["退回换版"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 接续单只能由井巷设计「发布换版」自动出具，不接受手工登记
        return None, ["通风接续单由井巷设计「发布换版」自动出具，无需手工登记"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return br.settle_handover(entry_id, action)
