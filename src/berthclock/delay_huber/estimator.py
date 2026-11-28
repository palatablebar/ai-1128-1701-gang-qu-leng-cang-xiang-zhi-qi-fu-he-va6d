from sklearn.linear_model import HuberRegressor


def fit_berth_assessment_estimator(features, gate_release_slip_outcomes):
    if features.ndim != 2 or len(features) != len(gate_release_slip_outcomes):
        raise ValueError('misaligned_training_rows')
    berth_assessment_estimator = HuberRegressor(epsilon=1.4, alpha=.01, max_iter=500)
    berth_assessment_estimator.fit(features, gate_release_slip_outcomes)
    return berth_assessment_estimator
