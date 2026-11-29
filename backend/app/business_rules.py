"""矿山安全监察管理平台 — 跨模块业务规则引擎。

实现10条真实跨模块数据流、业务规则校验和3类岗位准入规则。
所有规则通过 store 读写内存数据，不引入外部依赖。
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from app.store import store


# ---------------------------------------------------------------------------
# Gas concentration thresholds
# ---------------------------------------------------------------------------
GAS_ALERT_THRESHOLD = 1.0        # 瓦斯浓度 >= 1.0% 触发预警
GAS_EMERGENCY_THRESHOLD = 1.5    # 瓦斯浓度 >= 1.5% 触发紧急停产
CO_ALERT_THRESHOLD = 24          # 一氧化碳 >= 24ppm 触发报警

# License expiry window
LICENSE_EXPIRY_WARNING_DAYS = 30

# Rectification deadline tolerance
RECTIFY_OVERDUE_DAYS = 0         # 超过整改期限即标记逾期


# ===========================================================================
# Cross-module flow 1: 矿山登记 → 证照管理 → 井巷设计
# ===========================================================================

def flow_mine_to_license(mine_id: int) -> dict[str, Any]:
    """检查矿山登记状态以决定证照管理是否可确认。"""
    mine = store.find("mine_register", mine_id)
    if mine is None:
        return {"ok": False, "message": f"矿山 {mine_id} 不存在", "mine": None}
    if mine.get("status") != "已确认":
        return {"ok": False, "message": f"矿山 {mine.get('矿山名称')} 尚未确认，无法颁发证照", "mine": mine}
    return {"ok": True, "message": "", "mine": mine}


def flow_license_to_shaft(mine_id: int) -> dict[str, Any]:
    """井巷设计前提：矿山已确认且持有效证照。"""
    mine_result = flow_mine_to_license(mine_id)
    if not mine_result["ok"]:
        return mine_result
    # 检查有效证照（通过 mine_id 字段匹配）
    licenses = [
        row for row in store.rows("license_mgr")
        if row.get("mine_id") == mine_id and row.get("status") == "已确认"
    ]
    if not licenses:
        return {"ok": False, "message": f"矿山没有有效证照，无法进行井巷设计", "mine": mine_result["mine"]}
    return {"ok": True, "message": "", "mine": mine_result["mine"], "licenses": licenses}


# ===========================================================================
# Cross-module flow 2: 井巷设计 → 通风系统 → 瓦斯监测
# ===========================================================================

def flow_shaft_to_ventilation(shaft_id: int) -> dict[str, Any]:
    """通风系统仅对井巷设计中已确认的巷道生效。"""
    shaft = store.find("shaft_plan", shaft_id)
    if shaft is None:
        return {"ok": False, "message": f"巷道方案 {shaft_id} 不存在"}
    if shaft.get("status") != "已确认":
        return {"ok": False, "message": f"巷道方案 {shaft.get('巷道类型')} 尚未确认"}
    return {"ok": True, "message": "", "shaft": shaft}


def flow_ventilation_to_gas(vent_id: int) -> dict[str, Any]:
    """瓦斯监测点引用通风分区，仅已确认通风方案有效。"""
    vent = store.find("ventilation", vent_id)
    if vent is None:
        return {"ok": False, "message": f"通风方案 {vent_id} 不存在"}
    if vent.get("status") != "已确认":
        return {"ok": False, "message": f"通风方案尚未确认"}
    return {"ok": True, "message": "", "ventilation": vent}


# ===========================================================================
# Cross-module flow 11: 井巷换版 → 通风接续 → 瓦斯测点登记
# ===========================================================================
#
# 井巷设计「发布换版」出具通风接续单（vent_handover），把待生效的巷道方案
# 切换给通风系统。值班员办理接续单时，该巷道在办（待确认）的通风核定必须
# 逐笔选择「继续办理」或「退回核定」，接续单才能办结。任一时刻每条巷道只有
# 一份已接续范围供新测点受理：接续单确认前维持旧范围，确认后切换到新范围，
# 退回则新范围作废。测点登记时把现行依据（版本+范围+来源）快照在监测记录上，
# 供后续回查。

HANDOVER_PENDING = "待接续"
HANDOVER_CONTINUED = "已接续"
HANDOVER_RETURNED = "已退回"

VENT_DECISION_PENDING = "待处理"
VENT_DECISION_CONTINUE = "继续办理"
VENT_DECISION_RETURNED = "已退回"


def _parse_length_m(text: Any) -> float | None:
    """从「210m」「210米」这类文本中解析巷道长度（米）。"""
    match = re.search(r"(\d+(?:\.\d+)?)", str(text or ""))
    return float(match.group(1)) if match else None


def _roadway_of(plan: dict[str, Any]) -> str:
    return str(plan.get("巷道标识") or "").strip()


def _vent_roadway(vent: dict[str, Any]) -> str:
    """通风核定所属巷道：优先取冗余字段，缺失时按 shaft_id 回溯方案。"""
    roadway = str(vent.get("巷道标识") or "").strip()
    if roadway:
        return roadway
    shaft = store.find("shaft_plan", int(vent.get("shaft_id", 0) or 0))
    return _roadway_of(shaft) if shaft else ""


def roadway_keys() -> list[str]:
    """全部已登记的巷道标识。"""
    keys = {_roadway_of(row) for row in store.rows("shaft_plan")}
    keys.discard("")
    return sorted(keys)


def effective_shaft_plan(roadway: str) -> dict[str, Any] | None:
    """巷道当前现行方案。

    优先取显式标记「现行/已生效」的已确认方案；没有标记时，若已确认且
    未退出换版流程的方案只有一版，则视其为现行方案。
    """
    confirmed = [
        row for row in store.rows("shaft_plan")
        if _roadway_of(row) == roadway and row.get("status") == "已确认"
    ]
    marked = [row for row in confirmed if row.get("换版状态") in ("现行", "已生效")]
    if marked:
        return max(marked, key=lambda row: int(row.get("id", 0)))
    candidates = [
        row for row in confirmed
        if row.get("换版状态") not in ("已替换", "已退回", "换版待接续")
    ]
    if len(candidates) == 1:
        return candidates[0]
    return None


def handovers_for(roadway: str, *, status: str | None = None) -> list[dict[str, Any]]:
    rows = [
        row for row in store.rows("vent_handover")
        if row.get("巷道标识") == roadway and (status is None or row.get("status") == status)
    ]
    return sorted(rows, key=lambda row: int(row.get("id", 0)))


def effective_range(roadway: str) -> dict[str, Any] | None:
    """巷道现行接续范围（新测点受理的唯一依据）。

    有已接续的换版单时以最新一单的新版范围为准，否则以现行方案的范围为准。
    """
    continued = handovers_for(roadway, status=HANDOVER_CONTINUED)
    if continued:
        latest = continued[-1]
        return {
            "range_m": latest.get("new_range_m"),
            "version": latest.get("new_version"),
            "source": latest.get("登记编号"),
        }
    plan = effective_shaft_plan(roadway)
    if plan is None:
        return None
    return {
        "range_m": _parse_length_m(plan.get("巷道长度")),
        "version": plan.get("生效版本"),
        "source": plan.get("登记编号"),
    }


def publish_shaft_revision(shaft_id: int) -> tuple[dict[str, Any] | None, str]:
    """井巷设计「发布换版」：出具通风接续单，把待生效方案切换给通风系统。"""
    plan = store.find("shaft_plan", shaft_id)
    if plan is None:
        return None, f"巷道方案 {shaft_id} 不存在或已归档"
    if plan.get("status") != "已确认":
        return None, f"方案 {plan.get('登记编号')} 尚未审核确认，不能发布换版"
    roadway = _roadway_of(plan)
    if not roadway:
        return None, "方案未登记巷道标识，无法换版"
    if plan.get("换版状态") == "换版待接续":
        return None, f"方案 {plan.get('登记编号')} 已发布换版，接续单待办理"

    current = effective_shaft_plan(roadway)
    if current is None:
        return None, f"{roadway} 暂无在用方案，无需换版"
    if int(current.get("id", 0)) == shaft_id:
        return None, f"方案 {plan.get('登记编号')} 已是{roadway}现行版本"
    if handovers_for(roadway, status=HANDOVER_PENDING):
        return None, f"{roadway} 已存在待接续的换版单，同一巷道同时只能办理一次换版"

    old_range = _parse_length_m(current.get("巷道长度"))
    new_range = _parse_length_m(plan.get("巷道长度"))
    if old_range is None or new_range is None:
        return None, "新旧方案的巷道长度缺失，无法出具接续单"

    # 挂接该巷道在办（待确认）的通风核定，供值班员逐笔决定继续办理或退回
    inflight = []
    for vent in store.rows("ventilation"):
        if vent.get("status") == "待确认" and _vent_roadway(vent) == roadway:
            vent["巷道标识"] = roadway
            inflight.append({
                "vent_id": vent.get("id"),
                "登记编号": vent.get("登记编号"),
                "核定范围": vent.get("核定范围"),
                "采用版本": vent.get("采用版本"),
                "处理": VENT_DECISION_PENDING,
                "办理范围": None,
            })

    rows = store.rows("vent_handover")
    new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    handover = {
        "id": new_id,
        "巷道标识": roadway,
        "旧版范围": f"{current.get('生效版本')} / 0-{old_range:g}m",
        "新版范围": f"{plan.get('生效版本')} / 0-{new_range:g}m",
        "办理范围": "",
        "登记编号": f"VHAND-{new_id:04d}",
        "负责人": "值班员",
        "生效版本": plan.get("生效版本"),
        "备注说明": f"由巷道方案 {plan.get('登记编号')} 发布换版出具",
        "status": HANDOVER_PENDING,
        "pending": True,
        "abnormal": False,
        "mine_id": plan.get("mine_id"),
        "old_shaft_id": current.get("id"),
        "new_shaft_id": shaft_id,
        "old_version": current.get("生效版本"),
        "new_version": plan.get("生效版本"),
        "old_range_m": old_range,
        "new_range_m": new_range,
        "inflight_vents": inflight,
        "创建时间": date.today().isoformat(),
        "办理时间": "",
    }
    rows.append(handover)
    plan["换版状态"] = "换版待接续"
    message = f"已出具通风接续单 {handover['登记编号']}（{roadway}：0-{old_range:g}m → 0-{new_range:g}m）"
    if inflight:
        message += f"，在办核定 {len(inflight)} 笔待值班员逐笔处理"
    return plan, message


def _find_handover_slot(vent_id: int) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """在待接续的换版单中查找该核定占用的槽位。"""
    for handover in store.rows("vent_handover"):
        if handover.get("status") != HANDOVER_PENDING:
            continue
        for slot in handover.get("inflight_vents", []):
            if int(slot.get("vent_id", 0)) == vent_id:
                return handover, slot
    return None, None


def resolve_inflight_verification(vent_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
    """换版中断（待接续）期间，已受理核定的继续办理/退回入口。"""
    vent = store.find("ventilation", vent_id)
    if vent is None:
        return None, f"通风方案 {vent_id} 不存在或已归档"
    handover, slot = _find_handover_slot(vent_id)
    if handover is None or slot is None:
        return None, f"核定 {vent.get('登记编号')} 未关联待接续的换版单，无需{action}"
    if slot.get("处理") != VENT_DECISION_PENDING:
        return None, f"核定 {vent.get('登记编号')} 已处理为「{slot.get('处理')}」，不可重复办理"

    if action == "继续办理":
        slot["处理"] = VENT_DECISION_CONTINUE
        slot["办理范围"] = slot.get("核定范围")
        vent["办理范围"] = slot.get("核定范围")
        return vent, (
            f"核定 {vent.get('登记编号')} 继续办理，"
            f"按原核定范围 0-{slot.get('核定范围')}m 交接（接续单 {handover.get('登记编号')}）"
        )
    if action == "退回核定":
        slot["处理"] = VENT_DECISION_RETURNED
        vent["status"] = "已撤回"
        vent["pending"] = False
        vent["abnormal"] = True
        return vent, (
            f"核定 {vent.get('登记编号')} 已退回，"
            f"待换版办结后按新版范围重新核定（接续单 {handover.get('登记编号')}）"
        )
    return None, f"动作「{action}」不属于在办核定可执行范围"


def settle_handover(handover_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
    """值班员办结接续单：办理接续（新范围生效）或退回换版（维持旧范围）。"""
    handover = store.find("vent_handover", handover_id)
    if handover is None:
        return None, f"通风接续单 {handover_id} 不存在或已归档"
    if action not in ("办理接续", "退回换版"):
        return None, f"动作「{action}」不属于vent_handover可执行范围"
    if handover.get("status") != HANDOVER_PENDING:
        return None, f"接续单 {handover.get('登记编号')} 已办结（{handover.get('status')}）"

    unresolved = [
        slot.get("登记编号") for slot in handover.get("inflight_vents", [])
        if slot.get("处理") == VENT_DECISION_PENDING
    ]
    if unresolved:
        return None, (
            f"在办核定 {'、'.join(str(no) for no in unresolved)} 尚未处理，"
            "请先逐笔选择继续办理或退回核定"
        )

    roadway = str(handover.get("巷道标识") or "")
    new_plan = store.find("shaft_plan", int(handover.get("new_shaft_id", 0) or 0))
    old_plan = store.find("shaft_plan", int(handover.get("old_shaft_id", 0) or 0))
    handover["办理时间"] = date.today().isoformat()
    handover["pending"] = False

    if action == "办理接续":
        handover["status"] = HANDOVER_CONTINUED
        handover["办理范围"] = str(handover.get("新版范围") or "")
        if new_plan is not None:
            new_plan["换版状态"] = "已生效"
        if old_plan is not None:
            old_plan["换版状态"] = "已替换"
        return handover, (
            f"接续单 {handover.get('登记编号')} 已接续，{roadway} 现行范围切换为 "
            f"0-{handover.get('new_range_m'):g}m（{handover.get('new_version')}），"
            "新测点按此范围受理"
        )

    handover["status"] = HANDOVER_RETURNED
    handover["abnormal"] = True
    handover["办理范围"] = str(handover.get("旧版范围") or "")
    if new_plan is not None:
        new_plan["换版状态"] = "已退回"
    return handover, (
        f"接续单 {handover.get('登记编号')} 已退回，{roadway} 维持现行范围 "
        f"0-{handover.get('old_range_m'):g}m（{handover.get('old_version')}）"
    )


def ventilation_confirm_gate(vent: dict[str, Any]) -> str | None:
    """核定通风前的换版门禁：返回阻止原因，None 表示放行。"""
    if vent.get("status") == "已撤回":
        return f"核定 {vent.get('登记编号')} 已退回，不可确认"
    handover, slot = _find_handover_slot(int(vent.get("id", 0)))
    if slot is not None and slot.get("处理") == VENT_DECISION_PENDING:
        return (
            f"接续单 {handover.get('登记编号')} 待办理，核定 {vent.get('登记编号')} "
            "需先在换版单中选择继续办理或退回核定"
        )
    return None


def land_verification_result(vent: dict[str, Any]) -> None:
    """核定通风确认后，按接续单实际办理范围交接，落入测点登记清单依据。"""
    handed_range = vent.get("办理范围", vent.get("核定范围"))
    vent["交接范围"] = handed_range
    vent["交接时间"] = date.today().isoformat()


def match_roadway(location: str) -> str | None:
    """从监测位置文本中匹配巷道标识（取最长匹配，避免子串误判）。"""
    matches = [key for key in roadway_keys() if key in location]
    if not matches:
        return None
    return max(matches, key=len)


def parse_chainage(location: str) -> float | None:
    """从监测位置文本中解析点位里程，如「西山-主运输巷-230m」。"""
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|米)", str(location or ""))
    return float(match.group(1)) if match else None


def check_gas_point(location: str) -> tuple[bool, str, dict[str, Any] | None]:
    """新测点登记校验：只能落在巷道现行接续范围内。

    返回 (是否可登记, 原因, 依据快照)。未命中版本化巷道的位置不做强校验。
    """
    text = str(location or "").strip()
    roadway = match_roadway(text)
    if roadway is None:
        return True, "", None
    chainage = parse_chainage(text)
    if chainage is None:
        return False, f"监测位置「{text}」未标注点位里程，无法核对{roadway}的现行接续范围", None
    effective = effective_range(roadway)
    if effective is None or effective.get("range_m") is None:
        return False, f"{roadway} 暂无现行方案范围，不能登记测点", None
    if chainage > float(effective["range_m"]):
        pending = handovers_for(roadway, status=HANDOVER_PENDING)
        hint = ""
        if pending:
            hint = (
                f"；新版 0-{pending[-1].get('new_range_m'):g}m 待接续确认，"
                "未确认的半套范围不能用于新测点"
            )
        return False, (
            f"点位 {chainage:g}m 超出{roadway}现行接续范围 0-{effective['range_m']:g}m"
            f"（采用版本 {effective['version']}）{hint}"
        ), None
    basis = {
        "巷道标识": roadway,
        "点位里程": chainage,
        "依据版本": effective["version"],
        "依据范围": effective["range_m"],
        "依据来源": effective["source"],
    }
    return True, "", basis


def gas_point_registry() -> list[dict[str, Any]]:
    """瓦斯监测测点登记清单：每条巷道的现行受理范围、核定依据与已登记测点。"""
    registry: list[dict[str, Any]] = []
    for roadway in roadway_keys():
        effective = effective_range(roadway)
        vents = [
            {
                "id": vent.get("id"),
                "登记编号": vent.get("登记编号"),
                "核定范围": vent.get("核定范围"),
                "采用版本": vent.get("采用版本"),
                "交接范围": vent.get("交接范围", vent.get("办理范围")),
            }
            for vent in store.rows("ventilation")
            if _vent_roadway(vent) == roadway and vent.get("status") == "已确认"
        ]
        points = [
            {
                "id": row.get("id"),
                "监测位置": row.get("监测位置"),
                "点位里程": row.get("点位里程"),
                "依据版本": row.get("依据版本"),
                "依据范围": row.get("依据范围"),
                "依据来源": row.get("依据来源"),
                "status": row.get("status"),
            }
            for row in store.rows("gas_monitor")
            if row.get("巷道标识") == roadway
        ]
        registry.append({
            "巷道标识": roadway,
            "现行范围": effective,
            "待接续": bool(handovers_for(roadway, status=HANDOVER_PENDING)),
            "核定依据": vents,
            "已登记测点": points,
        })
    return registry


def gas_point_basis(gas_id: int) -> dict[str, Any]:
    """回查测点登记时采用的巷道版本与覆盖范围，并对照现行范围。"""
    gas = store.find("gas_monitor", gas_id)
    if gas is None:
        return {"ok": False, "message": f"监测记录 {gas_id} 不存在"}
    roadway = str(gas.get("巷道标识") or "").strip()
    registered = {
        "监测位置": gas.get("监测位置"),
        "巷道标识": roadway or None,
        "点位里程": gas.get("点位里程"),
        "依据版本": gas.get("依据版本"),
        "依据范围": gas.get("依据范围"),
        "依据来源": gas.get("依据来源"),
    }
    if not roadway:
        return {"ok": True, "登记依据": registered, "现行范围": None, "在现行范围内": None}
    effective = effective_range(roadway)
    chainage = gas.get("点位里程")
    within = None
    if effective and chainage is not None and effective.get("range_m") is not None:
        within = float(chainage) <= float(effective["range_m"])
    return {
        "ok": True,
        "登记依据": registered,
        "现行范围": effective,
        "在现行范围内": within,
    }


# ===========================================================================
# Cross-module flow 3: 瓦斯监测 → 巡检计划 → 巡检记录
# ===========================================================================

def check_gas_thresholds() -> list[dict[str, Any]]:
    """检查所有已确认的瓦斯监测记录，返回超阈值记录列表。"""
    alerts: list[dict[str, Any]] = []
    for row in store.rows("gas_monitor"):
        if row.get("status") != "已确认":
            continue
        try:
            gas_val = float(str(row.get("瓦斯浓度", "0")).replace("%", ""))
        except ValueError:
            gas_val = 0
        try:
            co_val = float(str(row.get("一氧化碳", "0")))
        except ValueError:
            co_val = 0

        level = "normal"
        if gas_val >= GAS_EMERGENCY_THRESHOLD:
            level = "emergency"
        elif gas_val >= GAS_ALERT_THRESHOLD:
            level = "alert"
        elif co_val >= CO_ALERT_THRESHOLD:
            level = "co_alert"

        if level != "normal":
            alerts.append({**row, "alert_level": level, "gas_value": gas_val, "co_value": co_val})
    return alerts


def gas_trigger_inspect_plan(gas_id: int) -> dict[str, Any]:
    """瓦斯超阈值自动生成巡检计划。"""
    gas = store.find("gas_monitor", gas_id)
    if gas is None:
        return {"ok": False, "message": f"监测记录 {gas_id} 不存在"}
    if gas.get("status") != "已确认":
        return {"ok": False, "message": "监测记录未确认"}

    try:
        gas_val = float(str(gas.get("瓦斯浓度", "0")).replace("%", ""))
    except ValueError:
        gas_val = 0

    if gas_val < GAS_ALERT_THRESHOLD:
        return {"ok": False, "message": f"瓦斯浓度 {gas_val}% 未达预警阈值"}

    # 自动生成巡检计划
    plans = store.rows("inspect_plan")
    new_id = max((int(row.get("id", 0)) for row in plans), default=0) + 1
    plan = {
        "id": new_id,
        "巡检区域": f"{gas.get('监测位置', '')} 瓦斯预警巡检",
        "巡检项目": "瓦斯浓度、一氧化碳浓度、通风状态",
        "计划日期": date.today().isoformat(),
        "检查班组": "安监班组A",
        "登记编号": f"INSP-G{gas_id}",
        "负责人": gas.get("负责人", "安监员"),
        "生效版本": "v1",
        "备注说明": f"由瓦斯监测记录 {gas_id} 自动触发（浓度 {gas_val}%）",
        "status": "已确认",
        "pending": False,
        "abnormal": gas_val >= GAS_EMERGENCY_THRESHOLD,
        "trigger_gas_id": gas_id,
    }
    plans.append(plan)
    return {"ok": True, "message": f"已自动生成巡检计划 {new_id}", "plan": plan}


# ===========================================================================
# Cross-module flow 4: 巡检记录 → 隐患整改
# ===========================================================================

def inspect_log_to_hazard(log_id: int) -> dict[str, Any]:
    """巡检记录中检查结论为不合格时，自动生成隐患整改记录。"""
    log = store.find("inspect_log", log_id)
    if log is None:
        return {"ok": False, "message": f"巡检记录 {log_id} 不存在"}
    if log.get("status") != "已确认":
        return {"ok": False, "message": "巡检记录未确认"}

    conclusion = str(log.get("检查结论", ""))
    if "合格" in conclusion and "不合格" not in conclusion:
        return {"ok": False, "message": "巡检结论合格，无需生成隐患"}

    # 自动创建隐患整改
    hazards = store.rows("hazard_rectify")
    new_id = max((int(row.get("id", 0)) for row in hazards), default=0) + 1
    hazard = {
        "id": new_id,
        "隐患描述": f"{log.get('检查点位', '')}：{log.get('问题描述', '检查不合格')}",
        "风险等级": "高风险" if log.get("abnormal") else "中风险",
        "整改措施": "立即停止作业，进行隐患排查与整改",
        "整改期限": (date.today() + timedelta(days=7)).isoformat(),
        "登记编号": f"HAZA-L{log_id}",
        "负责人": log.get("负责人", "安监员"),
        "生效版本": "v1",
        "备注说明": f"由巡检记录 {log_id} 自动生成",
        "status": "草稿",
        "pending": True,
        "abnormal": log.get("abnormal", False),
        "source_inspect_log_id": log_id,
    }
    hazards.append(hazard)
    return {"ok": True, "message": f"已自动生成隐患整改 {new_id}", "hazard": hazard}


# ===========================================================================
# Cross-module flow 5: 隐患整改 → 整改验收
# ===========================================================================

def verify_hazard_rectify(hazard_id: int) -> dict[str, Any]:
    """整改验收关联隐患整改，每个隐患只能验收一次。"""
    hazard = store.find("hazard_rectify", hazard_id)
    if hazard is None:
        return {"ok": False, "message": f"隐患单 {hazard_id} 不存在"}
    if hazard.get("status") != "已确认":
        return {"ok": False, "message": "隐患尚未整改完成，不可验收"}

    # 检查是否已有验收记录
    for row in store.rows("rectify_verify"):
        if str(row.get("登记编号", "")) == f"RECT-H{hazard_id}":
            return {"ok": False, "message": f"隐患单 {hazard_id} 已有验收记录", "existing": row}

    return {"ok": True, "message": "", "hazard": hazard}


# ===========================================================================
# Cross-module flow 6: 应急预案 → 演练记录 → 安全培训
# ===========================================================================

def flow_plan_to_drill(plan_id: int) -> dict[str, Any]:
    """演练记录关联应急预案，仅已确认预案可执行演练。"""
    plan = store.find("emergency_plan", plan_id)
    if plan is None:
        return {"ok": False, "message": f"应急预案 {plan_id} 不存在"}
    if plan.get("status") != "已确认":
        return {"ok": False, "message": "应急预案尚未确认"}
    return {"ok": True, "message": "", "plan": plan}


def drill_to_training(drill_id: int) -> dict[str, Any]:
    """演练评估得分低于60分或参演人数不足时，建议安排安全培训。"""
    drill = store.find("drill_record", drill_id)
    if drill is None:
        return {"ok": False, "message": f"演练记录 {drill_id} 不存在"}
    if drill.get("status") != "已确认":
        return {"ok": False, "message": "演练记录未确认"}

    try:
        score = float(str(drill.get("评估得分", "0")))
    except ValueError:
        score = 0

    try:
        participants = int(str(drill.get("参演人数", "0")))
    except ValueError:
        participants = 0

    needs_training = score < 60 or participants < 10
    reason = ""
    if score < 60:
        reason += f"演练得分 {score} 低于60分；"
    if participants < 10:
        reason += f"参演人数 {participants} 不足10人；"

    return {
        "ok": True,
        "needs_training": needs_training,
        "reason": reason.strip("；"),
        "drill": drill,
    }


# ===========================================================================
# Cross-module flow 7: 设备检测 → 物资供应
# ===========================================================================

def equip_inspect_to_supply(inspect_id: int) -> dict[str, Any]:
    """设备检测不合格时自动生成物资供应申请。"""
    insp = store.find("equip_inspect", inspect_id)
    if insp is None:
        return {"ok": False, "message": f"检测记录 {inspect_id} 不存在"}
    if insp.get("status") != "已确认":
        return {"ok": False, "message": "检测记录未确认"}

    result = str(insp.get("检测结果", ""))
    if "合格" in result and "不合格" not in result:
        return {"ok": False, "message": "设备检测合格，无需补充物资"}

    # 自动生成物资申请
    supplies = store.rows("supply_chain")
    new_id = max((int(row.get("id", 0)) for row in supplies), default=0) + 1
    supply = {
        "id": new_id,
        "物资名称": f"{insp.get('设备名称', '')} 备件及维修材料",
        "规格型号": f"检测问题: {result}",
        "申请数量": 1,
        "紧急程度": "紧急" if insp.get("abnormal") else "普通",
        "登记编号": f"SUPP-E{inspect_id}",
        "负责人": insp.get("负责人", "矿长"),
        "生效版本": "v1",
        "备注说明": f"由设备检测记录 {inspect_id} 自动生成",
        "status": "草稿",
        "pending": True,
        "abnormal": insp.get("abnormal", False),
        "source_equip_inspect_id": inspect_id,
    }
    supplies.append(supply)
    return {"ok": True, "message": f"已自动生成物资申请 {new_id}", "supply": supply}


# ===========================================================================
# Cross-module flow 8: 事故上报 → 隐患整改 → 闭坑审查
# ===========================================================================

def accident_to_hazard(accident_id: int) -> dict[str, Any]:
    """事故上报后自动创建相关隐患整改项。"""
    acc = store.find("accident_log", accident_id)
    if acc is None:
        return {"ok": False, "message": f"事故记录 {accident_id} 不存在"}
    if acc.get("status") != "已确认":
        return {"ok": False, "message": "事故记录未确认"}

    hazards = store.rows("hazard_rectify")
    new_id = max((int(row.get("id", 0)) for row in hazards), default=0) + 1
    hazard = {
        "id": new_id,
        "隐患描述": f"事故 {acc.get('事故类型', '')} 相关隐患排查 ({acc.get('初步原因', '')})",
        "风险等级": "高风险",
        "整改措施": f"针对事故原因 {acc.get('初步原因', '')} 进行全面排查整改",
        "整改期限": (date.today() + timedelta(days=3)).isoformat(),
        "登记编号": f"HAZA-A{accident_id}",
        "负责人": acc.get("负责人", "安监员"),
        "生效版本": "v1",
        "备注说明": f"由事故记录 {accident_id} 自动生成",
        "status": "已确认",
        "pending": False,
        "abnormal": True,
        "source_accident_id": accident_id,
    }
    hazards.append(hazard)
    return {"ok": True, "message": f"已自动生成隐患整改 {new_id}", "hazard": hazard}


def check_closure_prerequisites() -> dict[str, Any]:
    """闭坑审查前置条件检查。"""
    # 1) 所有隐患整改必须已完成
    open_hazards = [
        row for row in store.rows("hazard_rectify")
        if row.get("status") in ("草稿", "待确认")
    ]

    # 2) 检查是否有未处理事故
    open_accidents = [
        row for row in store.rows("accident_log")
        if row.get("status") not in ("已确认", "已撤回")
    ]

    # 3) 环评记录是否全部达标
    env_records = store.rows("env_impact")
    env_failures = [
        row for row in env_records
        if str(row.get("达标状况", "")) != "达标"
    ]

    can_close = len(open_hazards) == 0 and len(open_accidents) == 0 and len(env_failures) == 0

    blockers: list[str] = []
    if open_hazards:
        blockers.append(f"有 {len(open_hazards)} 条隐患未整改完成")
    if open_accidents:
        blockers.append(f"有 {len(open_accidents)} 条事故未结案")
    if env_failures:
        blockers.append(f"有 {len(env_failures)} 条环评不达标")

    return {
        "can_close": can_close,
        "blockers": blockers,
        "open_hazards": len(open_hazards),
        "open_accidents": len(open_accidents),
        "env_failures": len(env_failures),
    }


# ===========================================================================
# Cross-module flow 9: 环境影响 → 闭坑审查
# ===========================================================================

def env_for_closure(mine_id: int) -> dict[str, Any]:
    """获取指定矿山的环评汇总数据，供闭坑审查使用。"""
    env_rows = store.rows("env_impact")
    mine_env = [
        row for row in env_rows
        if row.get("mine_id") == mine_id
    ]
    compliant = [row for row in mine_env if str(row.get("达标状况", "")) == "达标"]
    non_compliant = [row for row in mine_env if str(row.get("达标状况", "")) != "达标"]

    return {
        "ok": True,
        "mine_id": mine_id,
        "total": len(mine_env),
        "compliant": len(compliant),
        "non_compliant": len(non_compliant),
        "can_proceed": len(non_compliant) == 0,
        "records": mine_env,
    }


# ===========================================================================
# Cross-module flow 10: 班前会管理 → 巡检计划
# ===========================================================================

def foreman_to_inspect(foreman_id: int) -> dict[str, Any]:
    """根据班前会出勤情况分配巡检人员。"""
    foreman = store.find("foreman_shift", foreman_id)
    if foreman is None:
        return {"ok": False, "message": f"班前记录 {foreman_id} 不存在"}
    if foreman.get("status") != "已确认":
        return {"ok": False, "message": "班前记录未确认"}

    try:
        shift_enrollment = int(str(foreman.get("出勤人数", "0")))
    except ValueError:
        shift_enrollment = 0

    work_area = str(foreman.get("作业面", ""))

    if shift_enrollment < 3:
        return {"ok": False, "message": f"出勤人数 {shift_enrollment} 不足，无法分配巡检任务", "available": shift_enrollment}

    # 按出勤人数创建巡检计划
    inspect_teams = max(1, shift_enrollment // 3)
    plans = store.rows("inspect_plan")
    created: list[dict[str, Any]] = []
    for i in range(inspect_teams):
        new_id = max((int(row.get("id", 0)) for row in plans), default=0) + 1
        plan = {
            "id": new_id,
            "巡检区域": f"{work_area} 第{i+1}组区域",
            "巡检项目": "安全设施、通风状态、瓦斯浓度",
            "计划日期": date.today().isoformat(),
            "检查班组": f"班次{i+1}组",
            "登记编号": f"INSP-F{foreman_id}-{i+1}",
            "负责人": foreman.get("负责人", "安监员"),
            "生效版本": "v1",
            "备注说明": f"由班前会记录 {foreman_id} 出勤 {shift_enrollment} 人自动分配",
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "source_foreman_id": foreman_id,
        }
        plans.append(plan)
        created.append(plan)

    return {
        "ok": True,
        "message": f"已创建 {len(created)} 个巡检计划",
        "plans": created,
        "available": shift_enrollment,
    }


# ===========================================================================
# Business validation rules (independent validators)
# ===========================================================================

def validate_gas_threshold(values: dict[str, Any]) -> tuple[bool, str]:
    """校验瓦斯浓度阈值。"""
    gas_str = str(values.get("瓦斯浓度", "0")).replace("%", "")
    try:
        gas_val = float(gas_str)
    except ValueError:
        return False, "瓦斯浓度必须是数值"

    if gas_val >= GAS_EMERGENCY_THRESHOLD:
        return True, f"警报：瓦斯浓度 {gas_val}% 已达紧急停产阈值 {GAS_EMERGENCY_THRESHOLD}%"
    elif gas_val >= GAS_ALERT_THRESHOLD:
        return True, f"预警：瓦斯浓度 {gas_val}% 已达预警阈值 {GAS_ALERT_THRESHOLD}%"
    return True, "正常"


def check_license_expiry() -> list[dict[str, Any]]:
    """检查证照即将过期（30天以内）。"""
    expiring: list[dict[str, Any]] = []
    today = date.today()
    for row in store.rows("license_mgr"):
        if row.get("status") != "已确认":
            continue
        expiry_str = str(row.get("有效期至", ""))
        try:
            expiry = date.fromisoformat(expiry_str)
            days_left = (expiry - today).days
            if days_left <= LICENSE_EXPIRY_WARNING_DAYS:
                expiring.append({**row, "days_left": days_left})
        except ValueError:
            pass
    return expiring


def check_rectify_overdue() -> list[dict[str, Any]]:
    """检查逾期的隐患整改项。"""
    overdue: list[dict[str, Any]] = []
    today = date.today()
    for row in store.rows("hazard_rectify"):
        if row.get("status") in ("已撤回", "已确认"):
            continue
        deadline_str = str(row.get("整改期限", ""))
        try:
            deadline = date.fromisoformat(deadline_str)
            days_overdue = (today - deadline).days
            if days_overdue > RECTIFY_OVERDUE_DAYS:
                overdue.append({**row, "days_overdue": days_overdue})
        except ValueError:
            pass
    return overdue


def get_rectify_overview() -> dict[str, Any]:
    """隐患整改概览。"""
    rows = store.rows("hazard_rectify")
    drafted = sum(1 for r in rows if r.get("status") == "草稿")
    confirmed = sum(1 for r in rows if r.get("status") == "待确认")
    done = sum(1 for r in rows if r.get("status") == "已确认")
    overdue = check_rectify_overdue()
    return {
        "total": len(rows),
        "drafted": drafted,
        "in_progress": confirmed,
        "completed": done,
        "overdue": len(overdue),
    }


# ===========================================================================
# Dashboard / cross-module summary
# ===========================================================================

def cross_module_dashboard() -> dict[str, Any]:
    """跨模块综合看板。"""
    gas_alerts = check_gas_thresholds()
    expiring_licenses = check_license_expiry()
    overdue_rectify = check_rectify_overdue()
    closure_status = check_closure_prerequisites()

    return {
        "gas_alerts": len(gas_alerts),
        "gas_alert_details": [
            {"id": a["id"], "location": a.get("监测位置"), "level": a["alert_level"],
             "gas": a.get("gas_value"), "co": a.get("co_value")}
            for a in gas_alerts
        ],
        "expiring_licenses": len(expiring_licenses),
        "expiring_license_details": [
            {"id": l["id"], "type": l.get("证照类型"), "days_left": l.get("days_left")}
            for l in expiring_licenses
        ],
        "overdue_rectifications": len(overdue_rectify),
        "overdue_details": [
            {"id": r["id"], "desc": r.get("隐患描述"), "days_overdue": r.get("days_overdue")}
            for r in overdue_rectify
        ],
        "closure_ready": closure_status["can_close"],
        "closure_blockers": closure_status["blockers"],
    }


# ===========================================================================
# Persona / role access control
# ===========================================================================

PERSONA_MODULES = {
    "安监员": [
        "mine_register", "gas_monitor", "inspect_plan", "inspect_log",
        "hazard_rectify", "rectify_verify", "training_safe", "env_impact",
    ],
    "矿长": [
        "license_mgr", "emergency_plan", "drill_record", "foreman_shift",
        "accident_log", "supply_chain",
    ],
    "技术专家组": [
        "shaft_plan", "ventilation", "vent_handover", "equip_inspect", "closure_audit",
    ],
}

PERSONA_DESC = {
    "安监员": "负责矿山登记、瓦斯监测、巡检计划与记录、隐患排查整改、安全培训和环境影响评估",
    "矿长": "负责证照管理、应急预案、演练记录、班前会管理、事故上报和物资供应审批",
    "技术专家组": "负责井巷设计审核、通风系统核定、通风接续办理、设备检测和闭坑审查",
}


def persona_modules(persona: str) -> list[str]:
    """获取指定岗位可访问的模块列表。"""
    return PERSONA_MODULES.get(persona, [])


def check_persona_access(persona: str, module: str) -> bool:
    """检查指定岗位是否有准入规则访问某模块。"""
    return module in PERSONA_MODULES.get(persona, [])