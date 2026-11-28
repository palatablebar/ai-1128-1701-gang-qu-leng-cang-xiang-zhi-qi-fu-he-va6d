from collections import defaultdict

from ..dispute_queue.contracts import DisputeDocketCapacity
from ..dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
from ..demurrage_replay.service import review_berth_assessment as make_decision
from ..delay_huber.service import estimate_reefer_ticket_batch
from .accounting import berth_assessment_observed_risk, balance_dispute_docket, settle_dispute_docket
from .contracts import Comparison, Readout


def dispute_docket_replay_shift(reefer_ticket_observed):
    """箱票值班批。"""
    reefer_revision_stamp = reefer_ticket_observed.gate_stamp
    return (reefer_revision_stamp.date(), reefer_revision_stamp.hour // 8 if reefer_revision_stamp.hour >= 8 else 0)


def dispute_docket_replay_batches(berth_assessment_fit, double_sign_review_report, reefer_ticket_history, dispute_docket_capacity):
    batch = tuple(reefer_ticket_history)
    scores = estimate_reefer_ticket_batch(berth_assessment_fit, [entry.reefer_ticket for entry in batch])
    route_books = {}
    for example, estimate in zip(batch, scores, strict=True):
        route_key = dispute_docket_replay_shift(example.reefer_ticket)
        route_books.setdefault(route_key, []).append((example, estimate))
    for route in sorted(route_books):
        claims = route_books[route]
        anchor = max(example.reefer_ticket.customs_arrival for example, _ in claims)
        labels = {example.reefer_ticket.key: example.target for example, _ in claims}
        decisions = [(example.reefer_ticket, estimate, make_decision(example.reefer_ticket, estimate, double_sign_review_report))
                     for example, estimate in claims]
        predicted = prepare_dispute_docket((propose_dispute_docket_line(entry, decision, anchor) for entry, _, decision in decisions), dispute_docket_capacity)
        reefer_ticket_reference = prepare_dispute_docket((propose_dispute_docket_line(entry, decision, anchor, berth_assessment_observed_risk(estimate.berth_assessment_baseline))
                              for entry, estimate, decision in decisions), dispute_docket_capacity)
        for schedule in (predicted, reefer_ticket_reference):
            balance_dispute_docket(schedule, dispute_docket_capacity)
        yield predicted, reefer_ticket_reference, labels


def _aggregate(readouts):
    reefer_ticket_population = defaultdict(lambda: defaultdict(int))
    for sheet in readouts:
        for group, counters in sheet.per_group.items():
            for name, delta in counters.items():
                reefer_ticket_population[group][name] += delta
    return Readout(sum(sheet.dispute_docket_selected for sheet in readouts), sum(sheet.exposed for sheet in readouts),
                   sum(sheet.missed for sheet in readouts), sum(sheet.held_exposure for sheet in readouts),
                   round(sum(sheet.value for sheet in readouts), 4), {key: dict(value) for key, value in reefer_ticket_population.items()})


def compare(berth_assessment_fit, double_sign_review_report, reefer_ticket_history, dispute_docket_capacity):
    berth_assessment_model, berth_assessment_baseline, gained, lost = [], [], set(), set()
    for berth_assessment, prior, outcome in dispute_docket_replay_batches(berth_assessment_fit, double_sign_review_report, reefer_ticket_history, dispute_docket_capacity):
        berth_assessment_model.append(settle_dispute_docket(berth_assessment, outcome))
        berth_assessment_baseline.append(settle_dispute_docket(prior, outcome))
        a = {row.propose_dispute_docket_line.key for row in berth_assessment.dispute_docket_selected()}
        b = {row.propose_dispute_docket_line.key for row in prior.dispute_docket_selected()}
        gained.update(a - b)
        lost.update(b - a)
    return Comparison(_aggregate(berth_assessment_model), _aggregate(berth_assessment_baseline), tuple(sorted(lost)), tuple(sorted(gained)))


def districts(dispute_docket):
    from .accounting import dispute_docket_totals
    return dispute_docket_totals(dispute_docket)


def dispute_docket_budget_curve(berth_assessment_fit, double_sign_review_report, reefer_ticket_history, maximum=30, step=5):
    if not 0 < maximum <= 150 or step < 1:
        raise ValueError('invalid_curve_range')
    curve = []
    for amount in range(0, maximum + 1, step):
        result = compare(berth_assessment_fit, double_sign_review_report, reefer_ticket_history, DisputeDocketCapacity(amount, tuple([amount * 3] * 3), 6)).json()
        curve.append({'budget': amount, 'selected': result['model']['selected'], 'exposed': result['model']['exposed'],
                      'missed': result['model']['missed'], 'value': result['model']['value'],
                      'delta': result['delta']})
    return curve


def operations_readout(dispute_docket, gate_release_slip_outcomes):
    from .audit import dispute_docket_channel_summary, berth_assessment_exposure_by_group, order_key
    accepted = dispute_docket.dispute_docket_selected()
    ordered = sorted(
        (order_key(row.propose_dispute_docket_line.dispute_docket_priority, row.propose_dispute_docket_line.dispute_docket_hours_left, row.propose_dispute_docket_line.key) for row in accepted)
    )
    return {'channels': dispute_docket_channel_summary(dispute_docket), 'groups': berth_assessment_exposure_by_group(dispute_docket.rows, gate_release_slip_outcomes),
            'first_scheduled': ordered[0][2] if ordered else None,
            'last_scheduled': ordered[-1][2] if ordered else None}


def dispute_docket_physical_readout(reefer_ticket, estimate, assignment, reefer_ticket_reference):
    from .physical_cost import dispute_docket_dispatch_evidence
    centers = tuple(scale.center for scale in reefer_ticket_reference.reefer_ticket_scales)
    return dispute_docket_dispatch_evidence(reefer_ticket, estimate, assignment.propose_dispute_docket_line.dispute_docket_resource_units, centers, assignment.status != 'held')
