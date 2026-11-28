from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ReeferTicket:
    key: str
    manifest_edition: int
    berth_circuit: str
    movement_class: str
    gate_stamp: datetime
    customs_arrival: datetime
    claim_deadline: datetime
    values: tuple[float | None, ...]
    review_minutes: int
    fee_weight: int
    appeal_freeze: bool
    customs_check: bool
    work_period: str

    @property
    def reefer_ticket_identity(self) -> tuple[str, int]:
        return self.key, self.manifest_edition


@dataclass(frozen=True, slots=True)
class GateReleaseSlip:
    key: str
    manifest_edition: int
    gate_release_slip_confirmed_at: datetime
    customs_arrival: datetime
    value: float


@dataclass(frozen=True, slots=True)
class ReeferTicketRejection:
    line: int
    key: str
    reason: str


@dataclass(frozen=True, slots=True)
class ReeferTicketIntake:
    records: tuple[ReeferTicket, ...]
    reefer_ticket_rejections: tuple[ReeferTicketRejection, ...]
    reefer_ticket_retries: int = 0
