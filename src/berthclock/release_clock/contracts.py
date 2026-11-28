from dataclasses import dataclass
from datetime import datetime, timedelta

from ..reefer_tickets.contracts import ReeferTicket, GateReleaseSlip


@dataclass(frozen=True, slots=True)
class ReeferRevisionWindow:
    double_sign_review_holdout_start: datetime
    double_sign_review_holdout_end: datetime
    reefer_revision_frozen_at: datetime
    embargo_hours: int

    def __post_init__(self):
        dates = (self.double_sign_review_holdout_start, self.double_sign_review_holdout_end, self.reefer_revision_frozen_at)
        if any(point.utcoffset() is None for point in dates):
            raise ValueError('window_timezone_required')
        if not self.double_sign_review_holdout_start < self.double_sign_review_holdout_end <= self.reefer_revision_frozen_at or self.embargo_hours < 0:
            raise ValueError('window_order')

    @property
    def berth_assessment_fit_end(self):
        return self.double_sign_review_holdout_start - timedelta(hours=self.embargo_hours)


@dataclass(frozen=True, slots=True)
class ReeferTicketEvidence:
    reefer_ticket: ReeferTicket
    gate_release_slip: GateReleaseSlip

    @property
    def target(self):
        return self.gate_release_slip.value


@dataclass(frozen=True, slots=True)
class ReeferTicketWindowedPopulation:
    berth_assessment_training: tuple[ReeferTicketEvidence, ...]
    double_sign_review_holdout: tuple[ReeferTicketEvidence, ...]
    active_reefer_tickets: tuple[ReeferTicket, ...]
    excluded: dict[str, int]
    reefer_revision_window: ReeferRevisionWindow

    def counts(self):
        return {
            'training': len(self.berth_assessment_training), 'holdout': len(self.double_sign_review_holdout),
            'current': len(self.active_reefer_tickets), 'excluded': dict(sorted(self.excluded.items())),
        }
