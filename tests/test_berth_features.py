from dataclasses import replace

import pytest

from berthclock.berth_features.scaling import reefer_ticket_percentile, reefer_ticket_scale_for
from berthclock.berth_features.service import describe_berth_assessment_inputs, encode_reefer_ticket, fit_reefer_ticket_reference
from berthclock.settings import COHORTS, SIGNALS


def test_trap_32_constant_signal_keeps_nonzero_scale():
    # TRAP-32
    name, _, minimum, maximum = SIGNALS[1]
    estimate_reefer_ticket = reefer_ticket_scale_for([minimum] * 10, SIGNALS[1])
    assert estimate_reefer_ticket.span > 0
    assert estimate_reefer_ticket.position(minimum) == 0
    assert estimate_reefer_ticket.position(maximum) > 0
    assert estimate_reefer_ticket.lower == minimum == estimate_reefer_ticket.upper


def test_trap_37_missing_flag_has_its_own_feature(dispute_docket_desk, visible):
    # TRAP-37
    ref = dispute_docket_desk.berth_assessment_model.reefer_ticket_reference
    blank = replace(visible, values=(None, *visible.values[1:]))
    refilled = replace(visible, values=(ref.reefer_ticket_scales[0].center, *visible.values[1:]))
    a, b = encode_reefer_ticket(ref, blank), encode_reefer_ticket(ref, refilled)
    assert a.vector[0] == b.vector[0] == 0
    assert a.vector[3] == 1 and b.vector[3] == 0
    assert SIGNALS[0][0] in a.missing
    assert SIGNALS[0][0] not in b.missing


def test_unknown_group_has_all_zero_one_hot(dispute_docket_desk, visible):
    ref = dispute_docket_desk.berth_assessment_model.reefer_ticket_reference
    row = replace(visible, movement_class='新工业区')
    reefer_ticket_vector = encode_reefer_ticket(ref, row)
    assert not reefer_ticket_vector.berth_assessment_known_group
    assert reefer_ticket_vector.berth_assessment_group_support == 0
    assert sum(reefer_ticket_vector.vector[-len(COHORTS):]) == 0
    assert len(reefer_ticket_vector.vector) == len(ref.names)


def test_fit_requires_training_data_only_and_minimum_size(dispute_docket_desk):
    with pytest.raises(ValueError, match='too_few_training_tickets'):
        fit_reefer_ticket_reference([dispute_docket_desk.reefer_ticket_population.berth_assessment_training[0].reefer_ticket])
    for field in describe_berth_assessment_inputs(dispute_docket_desk.berth_assessment_model.reefer_ticket_reference)['training_bounds'].values():
        assert field['nonmissing'] <= len(dispute_docket_desk.reefer_ticket_population.berth_assessment_training)
        assert field['p05'] <= field['center'] <= field['p95']


def test_scale_detects_all_missing_training_column():
    field = SIGNALS[2]
    with pytest.raises(ValueError, match=f'training_signal_empty:{field[0]}'):
        reefer_ticket_scale_for([None, None, None], field)


@pytest.mark.parametrize(('cut', 'expected'), [(0, 2), (.25, 5), (.5, 8), (.75, 10), (1, 12)])
def test_percentile_linear_interpolation(cut, expected):
    assert reefer_ticket_percentile([8, 12, 2], cut) == expected


def test_counterfactual_preserves_other_feature_coordinates(dispute_docket_desk, visible):
    reefer_ticket_reference = dispute_docket_desk.berth_assessment_model.reefer_ticket_reference
    original = encode_reefer_ticket(reefer_ticket_reference, visible)
    changed = encode_reefer_ticket(reefer_ticket_reference, visible, (0, reefer_ticket_reference.reefer_ticket_scales[0].center))
    assert changed.vector[0] == 0.0
    assert changed.vector[1:3] == original.vector[1:3]
    assert changed.vector[-3:] == original.vector[-3:]


def test_outside_reference_is_recorded_before_clipping(dispute_docket_desk, visible):
    reefer_ticket_reference = dispute_docket_desk.berth_assessment_model.reefer_ticket_reference
    row = replace(visible, values=(1e9, visible.values[1], visible.values[2]))
    result = encode_reefer_ticket(reefer_ticket_reference, row)
    assert result.vector[0] == 5
    assert SIGNALS[0][0] in result.berth_assessment_out_of_reference


def test_population_counts_reconcile_to_training_and_live(dispute_docket_desk):
    double_sign_review_report = dispute_docket_desk.double_sign_review_signal_summary()
    populations = double_sign_review_report['population']
    assert {row['signal'] for row in populations} == {field[0] for field in SIGNALS}
    for row in populations:
        assert sum(row['reference']) == len(dispute_docket_desk.reefer_ticket_population.berth_assessment_training)
        assert sum(row['current']) == len(dispute_docket_desk.active_reefer_tickets)
        assert row['missing_now'] == row['current'][-1]
        assert row['psi'] >= 0
        assert row['missing_then'] == row['reference'][-1]
    groups = double_sign_review_report['cohorts']
    assert sum(row['tickets'] for row in groups.values()) == len(dispute_docket_desk.active_reefer_tickets)
    assert any(row['manual'] for row in groups.values())


def test_population_index_uses_one_frozen_bin_definition():
    from berthclock.berth_features.drift import reefer_ticket_cutpoints, reefer_ticket_histogram, reefer_ticket_population_distance
    berth_assessment_training = [0, 0, 1, 2, None, 1, 3]
    bins = reefer_ticket_cutpoints(berth_assessment_training)
    clean = reefer_ticket_histogram(bins, berth_assessment_training)
    drifted = reefer_ticket_histogram(bins, [None] * len(berth_assessment_training))
    assert len(clean) == len(drifted)
    assert clean[-1] == 1
    assert drifted[-1] == len(berth_assessment_training)
    assert reefer_ticket_population_distance(clean, clean) == 0
    assert reefer_ticket_population_distance(clean, drifted) > .25
    assert reefer_ticket_population_distance(clean, [0] * len(clean)) is None
    with pytest.raises(ValueError, match='incompatible'):
        reefer_ticket_population_distance(clean, [1])


def test_group_dispersion_uses_shrinkage_and_names_supported_groups(dispute_docket_desk):
    double_sign_review_report = dispute_docket_desk.double_sign_review_signal_summary()
    spread = double_sign_review_report['cohorts']
    dispersion = __import__(f'berthclock.berth_features.service', fromlist=['dispersion_report']).dispersion_report(dispute_docket_desk.reefer_ticket_population)
    assert dispersion['support'] == len(dispute_docket_desk.reefer_ticket_population.berth_assessment_training)
    assert set(dispersion['groups']) == set(dispute_docket_desk.berth_assessment_model.reefer_ticket_reference.support)
    assert all(0 <= value['value'] < 4 for value in dispersion['groups'].values())
    assert all(value['supported'] for value in dispersion['groups'].values())
    assert dispersion['total_groups'] == len({pair.reefer_ticket.movement_class for pair in dispute_docket_desk.reefer_ticket_population.berth_assessment_training})


def test_dispersion_refuses_single_row_or_negative_support(dispute_docket_desk):
    from berthclock.berth_features.dispersion import target_spread
    with pytest.raises(ValueError, match='invalid_spread_support'):
        target_spread(dispute_docket_desk.reefer_ticket_population.berth_assessment_training, 0)
    with pytest.raises(ValueError, match='insufficient_target_rows'):
        target_spread(dispute_docket_desk.reefer_ticket_population.berth_assessment_training[:1])


def test_group_effect_reports_counts_and_requires_live_rows(dispute_docket_desk):
    from berthclock.delay_huber.service import spot_effect
    chosen = next(iter(dispute_docket_desk.active_reefer_tickets.values())).movement_class
    double_sign_review_report = spot_effect(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.active_reefer_tickets.values(), chosen)
    assert double_sign_review_report['chosen'] == chosen
    assert sum(item['rows'] for item in double_sign_review_report['groups']) == len(dispute_docket_desk.active_reefer_tickets)
    assert all(item['rows'] > 0 for item in double_sign_review_report['groups'])
    with pytest.raises(ValueError, match='too_few_spot_rows'):
        spot_effect(dispute_docket_desk.berth_assessment_model, list(dispute_docket_desk.active_reefer_tickets.values())[:2], chosen)
