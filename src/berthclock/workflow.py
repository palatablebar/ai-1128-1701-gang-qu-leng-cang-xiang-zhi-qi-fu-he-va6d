from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .reefer_tickets.service import load_reefer_ticket_packet
from .release_clock.contracts import ReeferRevisionWindow
from .release_clock.service import trace_reefer_revision, reconstruct_reefer_ticket_history
from .berth_features.service import describe_berth_assessment_inputs, explain_indicators
from .delay_huber.service import fit, estimate_reefer_ticket
from .demurrage_replay.service import replay_dispute_docket, review_berth_assessment
from .dispute_queue.contracts import DisputeDocketCapacity
from .dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
from .reefer_cases.service import compare, districts, dispute_docket_physical_readout, balance_dispute_docket
from .reefer_cases.reserve import quote_shift_reserve
from .berth_ledger.export import digest
from .settings import AREA_LIMIT, CHANNELS, CHANNEL_LIMITS, DEFAULT_BUDGET, SIGNALS, TARGET_NAME
from .settings import EVALUATION_END, FREEZE, VALIDATION_START, EMBARGO_HOURS, MODEL_LABEL, CAPACITY_LABEL

ROOT = Path(__file__).resolve().parents[2]


class DisputeDocketDesk:
    def __init__(self, records=ROOT / 'sample_data', reefer_revision_window=None):
        self.reefer_revision_window = reefer_revision_window or ReeferRevisionWindow(VALIDATION_START, EVALUATION_END, FREEZE, EMBARGO_HOURS)
        self.reefer_ticket_intake, gate_release_slips, self.gate_release_slip_rejections = load_reefer_ticket_packet(records)
        self.gate_release_slips = gate_release_slips
        self.reefer_ticket_population = reconstruct_reefer_ticket_history(self.reefer_ticket_intake.records, gate_release_slips, self.reefer_revision_window)
        self.berth_assessment_model = fit(self.reefer_ticket_population.berth_assessment_training)
        self.double_sign_review_report = replay_dispute_docket(self.berth_assessment_model, self.reefer_ticket_population.double_sign_review_holdout)
        self.active_reefer_tickets = {row.key: row for row in self.reefer_ticket_population.active_reefer_tickets}
        self.berth_assessments = {key: estimate_reefer_ticket(self.berth_assessment_model, reefer_ticket, attribution=True) for key, reefer_ticket in self.active_reefer_tickets.items()}
        self.forecasts = {key: review_berth_assessment(self.active_reefer_tickets[key], berth_assessment, self.double_sign_review_report)
                          for key, berth_assessment in self.berth_assessments.items()}
        self.reefer_ticket_settlements = set()
        self.replay = lru_cache(maxsize=16)(self._replay)

    def _replay(self, budget):
        return compare(self.berth_assessment_model, self.double_sign_review_report, self.reefer_ticket_population.double_sign_review_holdout, self.dispute_docket_capacity(budget)).json()

    def dispute_docket_capacity(self, budget):
        if not isinstance(budget, int) or not 0 <= budget <= 150:
            raise ValueError('budget_out_of_range')
        return DisputeDocketCapacity(budget, CHANNEL_LIMITS, AREA_LIMIT)

    def dispute_docket(self, budget=DEFAULT_BUDGET):
        dispute_docket_capacity = self.dispute_docket_capacity(budget)
        choices = [propose_dispute_docket_line(row, self.forecasts[key], self.reefer_revision_window.reefer_revision_frozen_at) for key, row in self.active_reefer_tickets.items()]
        dispute_docket = prepare_dispute_docket(choices, dispute_docket_capacity)
        audit = balance_dispute_docket(dispute_docket, dispute_docket_capacity)
        rows = []
        for item in dispute_docket.rows:
            key = item.propose_dispute_docket_line.key
            rows.append({**item.reefer_ticket_reference(), **self.forecasts[key].serialize(),
                         'revision': self.active_reefer_tickets[key].manifest_edition, 'impact': self.active_reefer_tickets[key].fee_weight,
                         'operational_evidence': dispute_docket_physical_readout(self.active_reefer_tickets[key], self.forecasts[key].chosen, item, self.berth_assessment_model.reefer_ticket_reference)})
        return {'budget': budget, 'freeze': self.reefer_revision_window.reefer_revision_frozen_at.isoformat(), 'audit': audit,
                'model_validated': self.double_sign_review_report.usable, 'rows': rows, 'districts': districts(dispute_docket)}

    def preview_dispute_docket(self, budget=DEFAULT_BUDGET):
        dispute_docket = self.dispute_docket(budget)
        return {'plan': dispute_docket, 'document': digest(dispute_docket), 'backcheck': self.double_sign_review_report.serialize(),
                'replay': self.replay(budget), 'dataset': self.reefer_ticket_population.counts(),
                'model': MODEL_LABEL, 'capacity_label': CAPACITY_LABEL, 'target': TARGET_NAME, 'channels': CHANNELS,
                'reserve': self.shift_reserve()}

    def shift_reserve(self):
        return quote_shift_reserve(self.berth_assessment_model, self.reefer_ticket_population.double_sign_review_holdout,
                                   tuple(self.active_reefer_tickets.values()), self.forecasts,
                                   settled=self.reefer_ticket_settlements, late_receipts=self.gate_release_slips,
                                   as_of=self.reefer_revision_window.reefer_revision_frozen_at)

    def settle_reefer_tickets(self, keys):
        """Bills confirmed: the named open tickets leave the shared reserve."""
        if isinstance(keys, str):
            raise TypeError('settled_keys_must_be_a_sequence')
        keys = tuple(dict.fromkeys(keys))
        if not keys:
            raise ValueError('no_settlements')
        unknown = [key for key in keys if key not in self.active_reefer_tickets]
        if unknown:
            raise ValueError(f'unknown_open_ticket:{unknown[0]}')
        self.reefer_ticket_settlements.update(keys)
        return self.shift_reserve()

    def survey(self):
        return {'counts': self.reefer_ticket_population.counts(), 'retries': self.reefer_ticket_intake.reefer_ticket_retries,
                'rejected': [asdict(entry) for entry in self.reefer_ticket_intake.reefer_ticket_rejections],
                'invalid_receipts': [asdict(entry) for entry in self.gate_release_slip_rejections]}

    def detail(self, key):
        if key not in self.active_reefer_tickets:
            evidence = trace_reefer_revision(self.reefer_ticket_population, key)
            return {'key': key, 'evidence': evidence} if evidence else None
        row = self.active_reefer_tickets[key]
        measurements = {label: value for (_, label, *_), value in zip(SIGNALS, row.values, strict=True)}
        return {'key': key, 'area': row.berth_circuit, 'cohort': row.movement_class, 'due_at': row.claim_deadline.isoformat(),
                'evidence': trace_reefer_revision(self.reefer_ticket_population, key), 'measurements': measurements,
                'indicators': explain_indicators(self.berth_assessment_model.reefer_ticket_reference, row),
                'estimator': self.berth_assessments[key].display(), 'review': self.forecasts[key].serialize()}

    def dispute_docket_channel_audit(self):
        from .reefer_cases.service import operations_readout
        from .dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
        choices = [propose_dispute_docket_line(row, self.forecasts[key], self.reefer_revision_window.reefer_revision_frozen_at) for key, row in self.active_reefer_tickets.items()]
        sheet = prepare_dispute_docket(choices, self.dispute_docket_capacity(DEFAULT_BUDGET))
        gate_release_slip_outcomes = {key: berth_assessment.value for key, berth_assessment in self.berth_assessments.items()}
        return operations_readout(sheet, gate_release_slip_outcomes)

    def features(self):
        return describe_berth_assessment_inputs(self.berth_assessment_model.reefer_ticket_reference)

    def berth_assessment_stability(self, key):
        from .delay_huber.service import berth_assessment_sensitivity
        reefer_ticket = self.active_reefer_tickets.get(key)
        return berth_assessment_sensitivity(self.berth_assessment_model, reefer_ticket) if reefer_ticket else None

    def stamps(self, key):
        from .release_clock.service import reefer_ticket_offered_versions
        return reefer_ticket_offered_versions(self.reefer_ticket_population, self.reefer_ticket_intake.records, key)

    def double_sign_review_signal_summary(self):
        from .berth_features.service import drift_report
        from .demurrage_replay.service import double_sign_review_register
        return {'population': drift_report(self.reefer_ticket_population.berth_assessment_training, self.active_reefer_tickets.values()),
                'cohorts': double_sign_review_register(self.active_reefer_tickets.values(), self.berth_assessments, self.double_sign_review_report)}

    def alternatives(self, before, after):
        from .dispute_queue.service import scenario
        dispute_docket_candidates = [propose_dispute_docket_line(row, self.forecasts[key], self.reefer_revision_window.reefer_revision_frozen_at) for key, row in self.active_reefer_tickets.items()]
        return scenario(dispute_docket_candidates, self.dispute_docket_capacity(before), self.dispute_docket_capacity(after))
