import csv
import io
from concurrent.futures import ThreadPoolExecutor

import pytest

from berthclock.berth_ledger.contracts import PublishError, StalePlan
from berthclock.berth_ledger.export import digest, export_dispute_docket_csv, spreadsheet
from berthclock.berth_ledger.service import active_reefer_tickets, demurrage_register_history, sign_dispute_docket, read_demurrage_register
from berthclock.berth_ledger.storage import DemurrageRegister
from berthclock.settings import DEFAULT_BUDGET


@pytest.fixture
def archive(tmp_path):
    return DemurrageRegister(tmp_path / 'work' / 'register.sqlite3')


def test_trap_26_stale_version_preserves_signed_document(archive, dispute_docket_desk):
    # TRAP-26
    before = dispute_docket_desk.dispute_docket(DEFAULT_BUDGET)
    after = dispute_docket_desk.dispute_docket(DEFAULT_BUDGET + 3)
    issued = sign_dispute_docket(archive, before, digest(before), 0, '样例值班员')
    assert issued['version'] == 1
    with pytest.raises(StalePlan, match='register_changed'):
        sign_dispute_docket(archive, after, digest(after), 0, '第二位值班员')
    assert demurrage_register_history(archive)[0]['document'] == digest(before)
    assert digest(read_demurrage_register(archive, 1)['plan']) == digest(before)


def test_retry_same_document_reuses_existing_version(archive, dispute_docket_desk):
    data = dispute_docket_desk.dispute_docket()
    first = sign_dispute_docket(archive, data, digest(data), 0, '第一堂班')
    retry = sign_dispute_docket(archive, data, digest(data), 0, '第二堂班')
    assert retry == first | {'replay': True}
    assert len(demurrage_register_history(archive)) == 1


def test_two_different_submissions_cannot_both_win(archive, dispute_docket_desk):
    sheets = [dispute_docket_desk.dispute_docket(), dispute_docket_desk.dispute_docket(DEFAULT_BUDGET + 1)]
    def submit(sheet):
        try:
            return sign_dispute_docket(archive, sheet, digest(sheet), 0, '当班复核员')['version']
        except StalePlan:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, sheets))
    assert sorted(x for x in results if x is not None) == [1]
    assert len(demurrage_register_history(archive)) == 1
    assert active_reefer_tickets(archive) == 1


def test_content_digest_checks_budget_and_decisions(archive, dispute_docket_desk):
    original = dispute_docket_desk.dispute_docket()
    wrong = original | {'budget': 150}
    assert digest(original) != digest(wrong)
    with pytest.raises(StalePlan, match='plan_changed'):
        sign_dispute_docket(archive, wrong, digest(original), 0, '调度员')
    assert active_reefer_tickets(archive) == 0


def test_empty_plan_and_blank_operator_cannot_be_signed(archive, dispute_docket_desk):
    dispute_docket = dispute_docket_desk.dispute_docket(0)
    with pytest.raises(PublishError, match='nothing_to_publish'):
        sign_dispute_docket(archive, dispute_docket, digest(dispute_docket), 0, '试验席')
    with pytest.raises(PublishError, match='invalid_operator'):
        sign_dispute_docket(archive, dispute_docket, digest(dispute_docket), 0, '   ')
    assert not demurrage_register_history(archive)


def test_export_does_not_lose_held_and_queued_records(dispute_docket_desk):
    dispute_docket = dispute_docket_desk.dispute_docket()
    output = csv.DictReader(io.StringIO(export_dispute_docket_csv(dispute_docket).lstrip('\ufeff')))
    result = {row['单据']: row for row in output}
    assert len(result) == len(dispute_docket['rows'])
    for item in dispute_docket['rows']:
        assert result[item['key']]['状态'] == item['status']
        assert result[item['key']]['原因'] == item['reason']


@pytest.mark.parametrize('content', ['=3+2', '+1+2', '-1+2', ' @SUM(A1:B1)'])
def test_spreadsheet_cells_with_formulas_are_neutralized(content):
    assert spreadsheet(content).startswith("'")
    assert spreadsheet(13) == 13


def test_history_paginates_newest_first_and_reads_exact_version(archive, dispute_docket_desk):
    v1, v2 = dispute_docket_desk.dispute_docket(), dispute_docket_desk.dispute_docket(DEFAULT_BUDGET + 1)
    sign_dispute_docket(archive, v1, digest(v1), 0, '第一班')
    sign_dispute_docket(archive, v2, digest(v2), 1, '第二班')
    assert demurrage_register_history(archive, limit=1)[0]['version'] == 2
    assert demurrage_register_history(archive, before=2)[0]['version'] == 1
    assert read_demurrage_register(archive, 3) is None


def test_release_summary_is_a_read_only_view_of_the_immutable_plan(dispute_docket_desk):
    from pathlib import Path
    from berthclock.berth_ledger.export import demurrage_register_signed_summary
    data = dispute_docket_desk.dispute_docket()
    demurrage_register_entry = {'version':1,'document':digest(data),'operator':'值班员','issued_at':'2026-11-28T00:00:00Z','budget':data['budget'],'replay':False}
    summarize_demurrage_register = demurrage_register_signed_summary(demurrage_register_entry, data)
    assert summarize_demurrage_register['version'] == 1
    assert summarize_demurrage_register['document'] == digest(data)
    assert sum(summarize_demurrage_register['status_counts'].values()) == len(data['rows'])
    assert summarize_demurrage_register['areas'] == len(data['districts'])
    assert not summarize_demurrage_register['replayed']


def test_signed_summary_does_not_reopen_the_register_on_a_missing_version(archive):
    assert demurrage_register_history(archive, limit=10) == []
    assert active_reefer_tickets(archive) == 0
