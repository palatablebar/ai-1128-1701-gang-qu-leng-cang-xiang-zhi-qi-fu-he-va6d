from dataclasses import replace
from datetime import timedelta

import pytest

from berthclock.dispute_queue.contracts import DisputeDocketCapacity, DisputeDocketCandidate
from berthclock.dispute_queue.domain import dispute_docket_eligibility, dispute_docket_protected_units
from berthclock.dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
from berthclock.settings import CHANNEL_LIMITS


def job(key, berth_circuit='东区', dispute_docket_priority=4, cost=(1, 1, 1), review_minutes=1, gate=None):
    return DisputeDocketCandidate(key, berth_circuit, 'fixture-group', cost, review_minutes, dispute_docket_priority, gate, '验证申请', 8, 2)


def test_protected_receipts_hold_even_under_large_budget(dispute_docket_desk):
    dispute_docket = dispute_docket_desk.dispute_docket(150)
    decisions = {item['key']: item for item in dispute_docket['rows']}
    protected = [row for row in dispute_docket_desk.active_reefer_tickets.values() if row.appeal_freeze]
    assert protected
    for row in protected:
        assert decisions[row.key]['status'] == 'held'
        assert decisions[row.key]['reason'] == 'custody_locked'


def test_zero_budget_only_queues_eligible_rows(dispute_docket_desk):
    document = dispute_docket_desk.dispute_docket(0)
    assert document['audit']['spent'] == 0
    assert document['audit']['counts']['scheduled'] == 0
    assert document['audit']['counts']['held'] > 0
    assert document['audit']['counts']['queued'] > 0
    assert all(row['reason'] == 'budget_exhausted' for row in document['rows'] if row['status'] == 'queued')


def test_shared_area_quota_prevents_same_area_from_occupying_every_slot():
    rows = [job('C', berth_circuit='西区'), job('A'), job('B')]
    sheet = prepare_dispute_docket(rows, DisputeDocketCapacity(5, (6, 6, 6), 1))
    decisions = {row.propose_dispute_docket_line.key: row for row in sheet.rows}
    assert decisions['A'].status == decisions['C'].status == 'scheduled'
    assert decisions['B'].reason == 'area_limit'
    assert sheet.remaining == 3


def test_trap_19_priority_is_order_independent():
    # TRAP-19
    before = [job('B'), job('D', dispute_docket_priority=10), job('A')]
    cap = DisputeDocketCapacity(2, (6, 6, 6), 3)
    a, b = prepare_dispute_docket(before, cap), prepare_dispute_docket(list(reversed(before)), cap)
    assert a == b
    assert [r.propose_dispute_docket_line.key for r in a.dispute_docket_selected()] == ['D', 'A']


def test_failed_channel_does_not_partially_debit_other_channels():
    cap = DisputeDocketCapacity(9, (4, 0, 5), 3)
    impossible = job('X', dispute_docket_priority=9, cost=(3, 1, 0))
    dispute_docket_possible = job('Y', dispute_docket_priority=1, cost=(2, 0, 1))
    sheet = prepare_dispute_docket([impossible, dispute_docket_possible], cap)
    assert sheet.rows[0].reason == 'channel_exhausted:1'
    assert sheet.rows[1].status == 'scheduled'
    assert sheet.remaining == 8
    assert all(balance >= 0 for balance in sheet.dispute_docket_unused_channels)


def test_duplicate_work_order_is_rejected_without_returning_partial_plan():
    with pytest.raises(ValueError, match='duplicate_dispatch_key'):
        prepare_dispute_docket([job('same'), job('same', berth_circuit='西区')], DisputeDocketCapacity(10, (10, 10, 10), 2))


def test_due_at_exact_freeze_is_hold(dispute_docket_desk, dispute_docket_eligible):
    review = dispute_docket_desk.forecasts[dispute_docket_eligible.key]
    due = replace(dispute_docket_eligible, claim_deadline=dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at)
    result = propose_dispute_docket_line(due, review, dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at)
    assert result.dispute_docket_hours_left == 0
    assert result.dispute_docket_hold_reason == 'missed_window'


def test_contract_cannot_reserve_more_than_exists():
    for limit in [(0, 0, 0), CHANNEL_LIMITS]:
        reserve = dispute_docket_protected_units(DisputeDocketCapacity(30, limit, 4))
        assert len(reserve) == len(limit)
        assert all(0 <= amount <= count for amount, count in zip(reserve, limit))


def test_domain_constraint_is_seen_from_plan_evidence(dispute_docket_desk):
    for entry in dispute_docket_desk.dispute_docket()['rows']:
        row = dispute_docket_desk.active_reefer_tickets[entry['key']]
        hours = (row.claim_deadline - dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at).total_seconds() / 3600
        dispute_docket_resource_units, hold, rule, weight = dispute_docket_eligibility(row, hours)
        assert dispute_docket_resource_units == entry['costs']
        assert rule == entry['rule']
        assert weight > 0


def test_budget_alternative_reports_exactly_the_added_and_removed_work_orders(dispute_docket_desk):
    before, after = dispute_docket_desk.dispute_docket(0), dispute_docket_desk.dispute_docket(25)
    net = dispute_docket_desk.alternatives(0, 25)
    existing = {x['key'] for x in before['rows'] if x['status'] == 'scheduled'}
    upcoming = {x['key'] for x in after['rows'] if x['status'] == 'scheduled'}
    assert set(net['in']) == upcoming - existing
    assert set(net['out']) == existing - upcoming
    assert net['before_scheduled'] == len(existing)
    assert net['after_scheduled'] == len(upcoming)
    appeal_freeze = {x['key'] for x in before['rows'] if x['reason'] == 'custody_locked'}
    assert not appeal_freeze.intersection(row['key'] for row in net['changes'])
    assert not dispute_docket_desk.alternatives(25,25)['changes']


def test_unmet_orders_reference_a_real_accepted_order_not_an_imaginary_slot():
    from berthclock.dispute_queue.service import dispute_docket_unmet
    rows = [job('accepted', berth_circuit='东区', dispute_docket_priority=9, cost=(1, 2, 3)), job('waiting', berth_circuit='东区', dispute_docket_priority=2, cost=(1, 1, 0))]
    dispute_docket = prepare_dispute_docket(rows, DisputeDocketCapacity(1, (6, 6, 6), 2))
    blocked = dispute_docket_unmet(rows, dispute_docket)
    assert len(blocked) == 1
    assert blocked[0]['blocked'] == 'waiting'
    assert blocked[0]['used'] == 'accepted'
    assert blocked[0]['priority_gap'] > 0
    assert work_order_balance(dispute_docket) == DisputeDocketCapacity(1, (6, 6, 6), 2).total


def work_order_balance(dispute_docket):
    return sum(row.propose_dispute_docket_line.review_minutes for row in dispute_docket.dispute_docket_selected()) + dispute_docket.remaining
