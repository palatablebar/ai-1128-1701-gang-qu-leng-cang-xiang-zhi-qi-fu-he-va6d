from ..settings import COHORTS



def dispute_docket_protected_units(dispute_docket_capacity):
    """保留位与调度可用位分别记账。"""
    protected = (1, 0, 0)
    return tuple(min(available, amount) for available, amount in zip(dispute_docket_capacity.dispute_docket_channels, protected, strict=True))


def dispute_docket_eligibility(reefer_ticket, hours):
    """海关待放单必须具备双签复核员。"""
    gate, yard, power = reefer_ticket.values
    customs = reefer_ticket.movement_class == COHORTS[0]
    proof = 2 if customs or (power or 0) >= 12 else 1
    if customs and hours < 3:
        return (1, proof, 1), 'double_signature_window_closed', '海关双签须留三小时', 1.0
    multiplier = 1.32 if (gate or 0) + (yard or 0) > 58 else 1.0
    return (1, proof, 1), None, '海关箱票双签' if customs else '核对箱位与交接单', multiplier


def prioritize(reefer_ticket, remaining, dispute_docket_resource_units, estimated_adverse, multiplier):
    """滞期暴露按箱票影响和海关签位成本折算，潮前一班的票优先。"""
    risk = estimated_adverse / 132
    if not any(dispute_docket_resource_units):
        return .1 * reefer_ticket.fee_weight
    gate_hours, yard_hours, reefer_kw = (value if value is not None else 0 for value in reefer_ticket.values)
    claim_window = 1 + 6 / (6 + max(0, remaining))
    power_charge = 1 + reefer_kw * yard_hours / 1600
    return multiplier * reefer_ticket.fee_weight * claim_window * power_charge * (.15 + risk) / max(1, dispute_docket_resource_units[1] - .3)
