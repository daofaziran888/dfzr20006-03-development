"""通风系统领域服务：核定通风按通风接续单实际办理范围交接，换版期间在办核定可继续或退回。"""
from __future__ import annotations

from typing import Any

from app import business_rules as br
from app.services.base import BaseModuleService


class VentilationService(BaseModuleService):
    MODULE = "ventilation"
    ENTITY = "通风方案"
    OPERATION_TERM = "核定通风"
    LIST_FIELDS = ["风量设计", "风机型号", "风路长度", "测风频率", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["风量设计", "风机型号", "风路长度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "核定通风": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "继续办理": "待确认",
        "退回核定": "已撤回",
    }
    NEGATIVE_ACTIONS = ["退回核定"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action in ("继续办理", "退回核定"):
            return br.resolve_inflight_verification(entry_id, action)
        if action == "核定通风":
            vent = self.get_entry(entry_id)
            if vent is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            blocker = br.ventilation_confirm_gate(vent)
            if blocker:
                return None, blocker
            entry, message = super().run_action(entry_id, action)
            if entry is not None:
                br.land_verification_result(entry)
            return entry, message
        return super().run_action(entry_id, action)
