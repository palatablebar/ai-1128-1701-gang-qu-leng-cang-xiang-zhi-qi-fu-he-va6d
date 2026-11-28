from dataclasses import replace
from datetime import timedelta

import pytest

from berthclock.dispute_queue.domain import dispute_docket_eligibility
from berthclock.dispute_queue.service import propose_dispute_docket_line
from berthclock.settings import COHORTS


@pytest.mark.parametrize('case', ((0, (19, 35, 13), 2, 'double_signature_window_closed', (1, 2, 1)), (0, (19, 35, 13), 3, None, (1, 2, 1))))
def test_specific_domain_transition(case, dispute_docket_desk, dispute_docket_eligible):
    group, values, remaining, expected_hold, expected_channels = case
    due = dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at + timedelta(hours=remaining)
    row = replace(dispute_docket_eligible, movement_class=COHORTS[group], values=values, review_minutes=3,
                  appeal_freeze=False, customs_check=True, claim_deadline=due)
    dispute_docket_channels, hold, rule, multiplier = dispute_docket_eligibility(row, remaining)
    assert dispute_docket_channels == expected_channels
    assert hold == expected_hold
    assert rule.strip()
    assert multiplier > 0
    dispatched = propose_dispute_docket_line(row, dispute_docket_desk.forecasts[dispute_docket_eligible.key], dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at)
    assert dispatched.dispute_docket_resource_units == expected_channels
    assert dispatched.dispute_docket_hold_reason == expected_hold
    assert dispatched.rule == rule
    assert dispatched.dispute_docket_hours_left == remaining


def test_domain_hold_cannot_consume_capacity(dispute_docket_desk, dispute_docket_eligible):
    from berthclock.dispute_queue.service import prepare_dispute_docket
    config = dispute_docket_desk.dispute_docket_capacity(80)
    group, values, hours, hold, _ = (0, (19, 35, 13), 2, 'double_signature_window_closed', (1, 2, 1))
    reefer_ticket = replace(dispute_docket_eligible, movement_class=COHORTS[group], values=values, review_minutes=3,
                      appeal_freeze=False, customs_check=True,
                      claim_deadline=dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at + timedelta(hours=hours))
    double_sign_review = dispute_docket_desk.forecasts[dispute_docket_eligible.key]
    job = propose_dispute_docket_line(reefer_ticket, double_sign_review, dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at)
    decision = prepare_dispute_docket([job], config)
    assert decision.rows[0].reason == hold
    assert decision.rows[0].status == 'held'
    assert decision.remaining == config.total
    assert tuple(a+b for a,b in zip(decision.dispute_docket_unused_channels,decision.dispute_docket_protected_units)) == config.dispute_docket_channels
