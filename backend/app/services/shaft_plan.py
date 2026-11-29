"""井巷设计领域服务：审核方案之外，新增「发布换版」把待生效方案切换给通风系统。"""
from __future__ import annotations

from typing import Any

from app import business_rules as br
from app.services.base import BaseModuleService


class ShaftPlanService(BaseModuleService):
    MODULE = "shaft_plan"
    ENTITY = "巷道方案"
    OPERATION_TERM = "审核方案"
    LIST_FIELDS = ["巷道类型", "巷道标识", "断面尺寸", "支护方式", "设计高程", "巷道长度", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["巷道类型", "巷道标识", "断面尺寸", "支护方式", "巷道长度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"审核方案": "已确认", "提交确认": "待确认", "撤回记录": "已撤回", "发布换版": "已确认"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "发布换版":
            return br.publish_shaft_revision(entry_id)
        return super().run_action(entry_id, action)
