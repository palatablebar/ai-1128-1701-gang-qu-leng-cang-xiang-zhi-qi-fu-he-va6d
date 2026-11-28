from dataclasses import replace
from datetime import timedelta

import pytest

from berthclock.reefer_tickets.contracts import GateReleaseSlip
from berthclock.reefer_tickets.service import load_reefer_ticket_packet
from berthclock.release_clock.contracts import ReeferRevisionWindow
from berthclock.release_clock.service import reconstruct_reefer_ticket_history
from berthclock.workflow import ROOT


def test_trap_41_future_revision_is_not_visible(dispute_docket_desk, visible):
    # TRAP-41
    later = replace(visible, manifest_edition=visible.manifest_edition + 1, customs_arrival=dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at + timedelta(seconds=1))
    result = reconstruct_reefer_ticket_history([visible, later], [], dispute_docket_desk.reefer_revision_window)
    assert result.active_reefer_tickets == (visible,)
    now = replace(later, customs_arrival=dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at)
    result = reconstruct_reefer_ticket_history([visible, now], [], dispute_docket_desk.reefer_revision_window)
    assert result.active_reefer_tickets == (now,)


def test_trap_42_training_label_at_cutoff_is_mature(dispute_docket_desk):
    # TRAP-42
    sample = dispute_docket_desk.reefer_ticket_population.berth_assessment_training[2]
    edge = replace(sample.gate_release_slip, customs_arrival=dispute_docket_desk.reefer_revision_window.berth_assessment_fit_end)
    future = replace(edge, customs_arrival=edge.customs_arrival + timedelta(microseconds=1))
    visible = reconstruct_reefer_ticket_history([sample.reefer_ticket], [edge], dispute_docket_desk.reefer_revision_window)
    excluded = reconstruct_reefer_ticket_history([sample.reefer_ticket], [future], dispute_docket_desk.reefer_revision_window)
    assert visible.berth_assessment_training[0].gate_release_slip == edge
    assert not excluded.berth_assessment_training
    assert excluded.excluded == {'late_receipt': 1}


def test_training_and_holdout_partition_disjoint(dispute_docket_desk):
    movement_class = dispute_docket_desk.reefer_ticket_population
    assert not {p.reefer_ticket.key for p in movement_class.berth_assessment_training} & {p.reefer_ticket.key for p in movement_class.double_sign_review_holdout}
    assert max(p.reefer_ticket.gate_stamp for p in movement_class.berth_assessment_training) < dispute_docket_desk.reefer_revision_window.berth_assessment_fit_end
    assert min(p.reefer_ticket.gate_stamp for p in movement_class.double_sign_review_holdout) >= dispute_docket_desk.reefer_revision_window.double_sign_review_holdout_start
    for pair in movement_class.berth_assessment_training:
        assert pair.gate_release_slip.customs_arrival <= dispute_docket_desk.reefer_revision_window.berth_assessment_fit_end
        assert pair.gate_release_slip.gate_release_slip_confirmed_at > pair.reefer_ticket.gate_stamp


def test_trap_23_embargo_membership_is_half_open(dispute_docket_desk, visible):
    # TRAP-23
    embargo = dispute_docket_desk.reefer_revision_window.berth_assessment_fit_end
    historical = replace(visible, work_period='history', gate_stamp=embargo, customs_arrival=embargo)
    result = reconstruct_reefer_ticket_history([historical], [], dispute_docket_desk.reefer_revision_window)
    assert result.excluded == {'embargo': 1}
    next_phase = replace(historical, gate_stamp=dispute_docket_desk.reefer_revision_window.double_sign_review_holdout_start,
                         customs_arrival=dispute_docket_desk.reefer_revision_window.double_sign_review_holdout_start)
    assert reconstruct_reefer_ticket_history([next_phase], [], dispute_docket_desk.reefer_revision_window).excluded == {'no_receipt': 1}


def test_conflicting_outcomes_not_picked_by_input_order(dispute_docket_desk):
    pair = dispute_docket_desk.reefer_ticket_population.berth_assessment_training[4]
    a, b = pair.gate_release_slip, replace(pair.gate_release_slip, value=pair.gate_release_slip.value + 1)
    x = reconstruct_reefer_ticket_history([pair.reefer_ticket], [a, b], dispute_docket_desk.reefer_revision_window)
    y = reconstruct_reefer_ticket_history([pair.reefer_ticket], [b, a], dispute_docket_desk.reefer_revision_window)
    assert not x.berth_assessment_training and not y.berth_assessment_training
    assert x.excluded == y.excluded == {'conflicting_receipts': 1}


def test_no_cross_phase_revision_can_promote_a_work_order(dispute_docket_desk, visible):
    wrong_phase = replace(visible, manifest_edition=2, work_period='history')
    result = reconstruct_reefer_ticket_history([visible, wrong_phase], [], dispute_docket_desk.reefer_revision_window)
    assert not result.active_reefer_tickets
    assert result.excluded == {'mixed_phase_revision': 1}


def test_point_in_time_evidence_does_not_read_the_reinspection(dispute_docket_desk):
    reefer_ticket_intake, gate_release_slips, _ = load_reefer_ticket_packet(ROOT / 'sample_data')
    pair = next(row for row in dispute_docket_desk.reefer_ticket_population.berth_assessment_training if any(r.key == row.reefer_ticket.key and r.manifest_edition == 2 for r in reefer_ticket_intake.records))
    active_reefer_tickets = dispute_docket_desk.detail(pair.reefer_ticket.key)['evidence']
    assert active_reefer_tickets['revision'] == 1
    assert active_reefer_tickets['known_target'] == pair.gate_release_slip.value
    assert active_reefer_tickets['role'] == 'training'


def test_naive_or_inverted_window_refused(dispute_docket_desk):
    reefer_revision_window = dispute_docket_desk.reefer_revision_window
    with pytest.raises(ValueError, match='window_order'):
        ReeferRevisionWindow(reefer_revision_window.double_sign_review_holdout_end, reefer_revision_window.double_sign_review_holdout_start, reefer_revision_window.reefer_revision_frozen_at, 5)
    with pytest.raises(ValueError, match='window_timezone_required'):
        replace(reefer_revision_window, reefer_revision_frozen_at=reefer_revision_window.reefer_revision_frozen_at.replace(tzinfo=None))


def test_area_history_excludes_future_and_unlabelled_orders(dispute_docket_desk):
    from berthclock.release_clock.service import reefer_ticket_dispatch_history
    berth_circuit = next(iter(sorted({row.berth_circuit for row in dispute_docket_desk.active_reefer_tickets.values()})))
    before = reefer_ticket_dispatch_history(dispute_docket_desk.reefer_ticket_population, dispute_docket_desk.reefer_ticket_intake.records, berth_circuit)
    assert before['area'] == berth_circuit
    assert before['rows']
    for row in before['rows']:
        assert row['observed_at'] < dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at.isoformat()
        assert row['status'] in {'matured', 'waiting_evidence'}
    with pytest.raises(ValueError, match='invalid_history_limit'):
        reefer_ticket_dispatch_history(dispute_docket_desk.reefer_ticket_population, dispute_docket_desk.reefer_ticket_intake.records, berth_circuit, 0)


def test_revision_diff_does_not_invent_an_unseen_revision(dispute_docket_desk):
    from berthclock.release_clock.service import compare_reefer_revisions
    second = next(row for row in dispute_docket_desk.reefer_ticket_intake.records if row.manifest_edition>1)
    first = next(row for row in dispute_docket_desk.reefer_ticket_intake.records if row.key==second.key and row.manifest_edition==1)
    result = compare_reefer_revisions(first, second)
    assert result['key'] == first.key
    assert result['to'] > result['from']
    assert any(item['field']=='impact' for item in result['changes'])
    assert result['received_gap_hours'] == pytest.approx((second.customs_arrival-first.customs_arrival).total_seconds()/3600)
    with pytest.raises(ValueError, match='revision_not_forward'):
        compare_reefer_revisions(second, first)
    with pytest.raises(ValueError, match='different_work_orders'):
        other = next(row for row in dispute_docket_desk.reefer_ticket_intake.records if row.key!=first.key and row.manifest_edition==1)
        compare_reefer_revisions(first, replace(other, manifest_edition=2))
