import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictInt

from .reefer_tickets.service import import_reefer_tickets
from .berth_ledger.contracts import PublishError, StalePlan
from .berth_ledger.export import export_dispute_docket_csv
from .berth_ledger.service import compare_demurrage_register_entries, active_reefer_tickets, summarize_demurrage_register, demurrage_register_history, sign_dispute_docket, read_demurrage_register
from .berth_ledger.storage import DemurrageRegister
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import DisputeDocketDesk


def _versions(dispute_docket_desk):
    from .release_clock.vintages import index_reefer_tickets
    return [rows for key, rows in sorted(index_reefer_tickets(dispute_docket_desk.reefer_ticket_intake.records).items()) if key in dispute_docket_desk.active_reefer_tickets]


class PublishRequest(BaseModel):
    budget: StrictInt = Field(ge=0, le=150)
    expected_version: StrictInt = Field(ge=0)
    document: str = Field(pattern=r'^[0-9a-f]{64}$')
    operator: str = Field(min_length=1, max_length=40)


class SettlementRequest(BaseModel):
    tickets: list[str] = Field(min_length=1, max_length=150)


def create_app(dispute_docket_desk=None, demurrage_register=None):
    dispute_docket_desk = dispute_docket_desk if dispute_docket_desk is not None else DisputeDocketDesk()
    demurrage_register = demurrage_register if demurrage_register is not None else DemurrageRegister(Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    app = FastAPI(title=TITLE, version='1.0.0', description='样例训练、业务裁决与签发登记')


    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'service': TITLE, 'live': len(dispute_docket_desk.active_reefer_tickets), 'version': active_reefer_tickets(demurrage_register)}

    @app.get('/api/plan')
    def dispute_docket(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        return {**dispute_docket_desk.preview_dispute_docket(budget), 'version': active_reefer_tickets(demurrage_register)}

    @app.get('/api/reserve')
    def shift_reserve():
        return dispute_docket_desk.shift_reserve()

    @app.post('/api/settlements')
    def settle(request: SettlementRequest):
        try:
            return dispute_docket_desk.settle_reefer_tickets(request.tickets)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/inbox')
    def inbox():
        return dispute_docket_desk.survey()

    @app.post('/api/inbox/check')
    async def check_csv(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 256 * 1024:
                raise HTTPException(413, '本次校验最多接收 256 KiB 文本')
        try:
            double_sign_review_report = import_reefer_tickets(content.decode('utf-8-sig'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'accepted': len(double_sign_review_report.records), 'rejected': double_sign_review_report.reefer_ticket_rejections, 'retries': double_sign_review_report.reefer_ticket_retries}

    @app.get('/api/tickets/{key}')
    def detail(key: str):
        item = dispute_docket_desk.detail(key)
        if item is None:
            raise HTTPException(404, '未找到可见单据')
        return item

    @app.get('/api/tickets/{key}/observations')
    def timestamps(key: str):
        if dispute_docket_desk.detail(key) is None:
            raise HTTPException(404, '未找到可见单据')
        return {'key': key, 'events': dispute_docket_desk.stamps(key)}

    @app.get('/api/tickets/{key}/sensitivity')
    def berth_assessment_sensitivity(key: str):
        item = dispute_docket_desk.berth_assessment_stability(key)
        if item is None:
            raise HTTPException(404, '未找到当前单据')
        return item

    @app.get('/api/model/population')
    def population():
        return dispute_docket_desk.double_sign_review_signal_summary()

    @app.get('/api/plan/compare')
    def budget_replay(before: int = Query(DEFAULT_BUDGET, ge=0, le=150), after: int = Query(0, ge=0, le=150)):
        return dispute_docket_desk.alternatives(before, after)

    @app.get('/api/release-compare')
    def release_replay(before: int = Query(ge=1), after: int = Query(ge=1)):
        changes = compare_demurrage_register_entries(demurrage_register, before, after)
        if changes is None:
            raise HTTPException(404, '至少一份签发版本不存在')
        return changes

    @app.get('/api/dispatch-history')
    def reefer_ticket_dispatch_history(berth_circuit: str = Query(min_length=1, max_length=32, alias='area')):
        from .release_clock.service import reefer_ticket_dispatch_history as history_of_area
        return history_of_area(dispute_docket_desk.reefer_ticket_population, dispute_docket_desk.reefer_ticket_intake.records, berth_circuit)

    @app.get('/api/model/dispersion')
    def dispersion():
        from .berth_features.service import dispersion_report
        return dispersion_report(dispute_docket_desk.reefer_ticket_population)

    @app.get('/api/model/worst-cases')
    def berth_assessment_residuals(limit: int = Query(6, ge=1, le=20)):
        from .delay_huber.service import worst_cases
        return {'rows': worst_cases(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, limit)}

    @app.get('/api/model/release-gate')
    def release_gate_gate():
        from .demurrage_replay.service import demurrage_register_eligibility
        return demurrage_register_eligibility(dispute_docket_desk.double_sign_review_report)

    @app.get('/api/plan/unmet')
    def unmet_review():
        from .dispute_queue.service import dispute_docket_unmet
        from .dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
        candidates = [propose_dispute_docket_line(row, dispute_docket_desk.forecasts[key], dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at) for key, row in dispute_docket_desk.active_reefer_tickets.items()]
        return {'rows': dispute_docket_unmet(candidates, prepare_dispute_docket(candidates, dispute_docket_desk.dispute_docket_capacity(DEFAULT_BUDGET)))}

    @app.get('/api/budget-curve')
    def curve(maximum: int = Query(30, ge=5, le=80), step: int = Query(5, ge=1, le=15)):
        from .reefer_cases.service import dispute_docket_budget_curve
        return {'rows': dispute_docket_budget_curve(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.double_sign_review_report, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, maximum, step)}

    @app.get('/api/releases/{version}/summary')
    def release_summary(version: int):
        result = summarize_demurrage_register(demurrage_register, version)
        if result is None:
            raise HTTPException(404, '未找到签发版本')
        return result

    @app.get('/api/vintages')
    def vintage_overview():
        from .release_clock.service import compare_reefer_revisions
        found = next((rows for rows in _versions(dispute_docket_desk) if len(rows) > 1), None)
        if not found:
            raise HTTPException(404, '没有可供比较的修订')
        return compare_reefer_revisions(*sorted(found, key=lambda row: row.manifest_edition))

    @app.get('/api/plan/channels')
    def dispute_docket_channels():
        return dispute_docket_desk.dispute_docket_channel_audit()

    @app.get('/api/ledger/rule')
    def ledger_rule():
        from .berth_ledger.tax_rule import inspection_share
        candidates = tuple(dispute_docket_desk.active_reefer_tickets.values())
        scheduled = {item['key'] for item in dispute_docket_desk.dispute_docket()['rows'] if item['status'] == 'scheduled'}
        return {'rule': '检验比例',
                'rows': [{'key': row.key, 'share': inspection_share(row, row.key in scheduled)} for row in candidates]}

    @app.get('/api/model/reference')
    def reefer_ticket_reference():
        return dispute_docket_desk.features()

    @app.get('/api/model/backcheck')
    def validation():
        return dispute_docket_desk.double_sign_review_report.serialize()

    @app.get('/api/plan.csv')
    def csv_plan(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        body = export_dispute_docket_csv(dispute_docket_desk.dispute_docket(budget))
        return Response(body, media_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': 'attachment; filename="berthclock-plan.csv"', 'Cache-Control': 'no-store',
        })

    @app.get('/api/releases')
    def releases(limit: int = Query(30, ge=1, le=100), before: int | None = Query(None, ge=1)):
        return {'version': active_reefer_tickets(demurrage_register), 'items': demurrage_register_history(demurrage_register, limit, before)}

    @app.get('/api/releases/{version}')
    def released(version: int):
        data = read_demurrage_register(demurrage_register, version)
        if data is None:
            raise HTTPException(404, '未找到签发版本')
        return data

    @app.post('/api/releases')
    def issue(request: PublishRequest):
        try:
            return sign_dispute_docket(demurrage_register, dispute_docket_desk.dispute_docket(request.budget), request.document, request.expected_version, request.operator)
        except StalePlan as exc:
            raise HTTPException(409, str(exc)) from exc
        except PublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    return app
