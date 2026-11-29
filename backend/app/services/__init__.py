"""领域服务注册表：通用资源路由按模块 key 分派到独立业务服务。"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.mine_register import MineRegisterService
from app.services.license_mgr import LicenseMgrService
from app.services.shaft_plan import ShaftPlanService
from app.services.ventilation import VentilationService
from app.services.vent_handover import VentHandoverService
from app.services.gas_monitor import GasMonitorService
from app.services.inspect_plan import InspectPlanService
from app.services.inspect_log import InspectLogService
from app.services.hazard_rectify import HazardRectifyService
from app.services.rectify_verify import RectifyVerifyService
from app.services.emergency_plan import EmergencyPlanService
from app.services.drill_record import DrillRecordService
from app.services.equip_inspect import EquipInspectService
from app.services.foreman_shift import ForemanShiftService
from app.services.accident_log import AccidentLogService
from app.services.training_safe import TrainingSafeService
from app.services.env_impact import EnvImpactService
from app.services.closure_audit import ClosureAuditService
from app.services.supply_chain import SupplyChainService

SERVICES: dict[str, BaseModuleService] = {
    "mine_register": MineRegisterService(),
    "license_mgr": LicenseMgrService(),
    "shaft_plan": ShaftPlanService(),
    "ventilation": VentilationService(),
    "vent_handover": VentHandoverService(),
    "gas_monitor": GasMonitorService(),
    "inspect_plan": InspectPlanService(),
    "inspect_log": InspectLogService(),
    "hazard_rectify": HazardRectifyService(),
    "rectify_verify": RectifyVerifyService(),
    "emergency_plan": EmergencyPlanService(),
    "drill_record": DrillRecordService(),
    "equip_inspect": EquipInspectService(),
    "foreman_shift": ForemanShiftService(),
    "accident_log": AccidentLogService(),
    "training_safe": TrainingSafeService(),
    "env_impact": EnvImpactService(),
    "closure_audit": ClosureAuditService(),
    "supply_chain": SupplyChainService(),
}


def service_for(module: str) -> BaseModuleService | None:
    return SERVICES.get(module)
