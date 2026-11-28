from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DisputeDocketCapacity:
    total: int
    dispute_docket_channels: tuple[int, ...]
    area_limit: int

    def __post_init__(self):
        if self.total < 0 or self.area_limit < 1 or any(value < 0 for value in self.dispute_docket_channels):
            raise ValueError('invalid_capacity')


@dataclass(frozen=True, slots=True)
class DisputeDocketCandidate:
    key: str
    berth_circuit: str
    movement_class: str
    dispute_docket_resource_units: tuple[int, ...]
    review_minutes: int
    dispute_docket_priority: float
    dispute_docket_hold_reason: str | None
    rule: str
    dispute_docket_hours_left: float
    fee_weight: int

    def __post_init__(self):
        if len(self.dispute_docket_resource_units) != 3 or self.review_minutes < 1 or any(cost < 0 for cost in self.dispute_docket_resource_units):
            raise ValueError('invalid_work_cost')


@dataclass(frozen=True, slots=True)
class DisputeDocketLine:
    propose_dispute_docket_line: DisputeDocketCandidate
    status: str
    reason: str

    def reefer_ticket_reference(self):
        item = self.propose_dispute_docket_line
        return {
            'key': item.key, 'area': item.berth_circuit, 'cohort': item.movement_class,
            'costs': item.dispute_docket_resource_units, 'demand': item.review_minutes, 'status': self.status, 'reason': self.reason,
            'priority': round(item.dispute_docket_priority, 4), 'rule': item.rule, 'remaining_hours': item.dispute_docket_hours_left,
        }


@dataclass(frozen=True, slots=True)
class DisputeDocket:
    rows: tuple[DisputeDocketLine, ...]
    remaining: int
    dispute_docket_unused_channels: tuple[int, ...]
    dispute_docket_protected_units: tuple[int, ...]

    def dispute_docket_selected(self):
        return tuple(row for row in self.rows if row.status == 'scheduled')
