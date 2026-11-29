import argparse
import json
import os
from pathlib import Path

from .reefer_tickets.service import import_reefer_tickets
from .berth_ledger.export import export_dispute_docket_csv
from .berth_ledger.service import demurrage_register_history, sign_dispute_docket
from .berth_ledger.storage import DemurrageRegister
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import DisputeDocketDesk


def build_parser():
    parser = argparse.ArgumentParser(prog='berthclock', description=TITLE)
    parser.add_argument('--data', type=Path, help='带原始记录与回执的输入目录')
    parser.add_argument('--state', type=Path, default=Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    commands = parser.add_subparsers(dest='task', required=True)
    commands.add_parser('inbox', help='接收和隔离统计')
    commands.add_parser('backcheck', help='按时间窗口对比历史基线')
    commands.add_parser('reserve', help='当班备付额与片区留款对账')
    commands.add_parser('history', help='查看签发历史')
    detail = commands.add_parser('ticket', help='查看单据的模型和复核证据')
    detail.add_argument('key')
    reefer_ticket_intake = commands.add_parser('check-csv', help='校验外部数据并列出故障行')
    reefer_ticket_intake.add_argument('file', type=Path)
    draw = commands.add_parser('plan', help='生成待签发计划')
    draw.add_argument('--budget', type=int, default=DEFAULT_BUDGET)
    draw.add_argument('--export', type=Path)
    draw.add_argument('--summary', dest='compact', action='store_true')
    issue = commands.add_parser('publish', help='用已审计划摘要和台账版本签发')
    issue.add_argument('--budget', type=int, default=DEFAULT_BUDGET)
    issue.add_argument('--expect', type=int, required=True)
    issue.add_argument('--document', required=True)
    issue.add_argument('--operator', required=True)
    return parser


def present_plan(dispute_docket_desk, args):
    data = dispute_docket_desk.preview_dispute_docket(args.budget)
    if args.export:
        args.export.write_text(export_dispute_docket_csv(data['plan']), encoding='utf-8')
    if args.compact:
        return {'document': data['document'], 'model': data['model'], 'audit': data['plan']['audit'],
                'backcheck': data['backcheck']['overall'], 'metric': data['backcheck']['metric']}
    return data


def run(args):
    if args.task == 'check-csv':
        result = import_reefer_tickets(args.file.read_text(encoding='utf-8-sig'))
        return {'accepted': len(result.records), 'retries': result.reefer_ticket_retries,
                'rejected': [{'line': row.line, 'key': row.key, 'reason': row.reason} for row in result.reefer_ticket_rejections]}
    if args.task == 'history':
        return demurrage_register_history(DemurrageRegister(args.state))
    dispute_docket_desk = DisputeDocketDesk(args.data) if args.data else DisputeDocketDesk()
    if args.task == 'inbox':
        return dispute_docket_desk.survey()
    if args.task == 'backcheck':
        return dispute_docket_desk.double_sign_review_report.serialize()
    if args.task == 'reserve':
        return dispute_docket_desk.shift_reserve()
    if args.task == 'ticket':
        result = dispute_docket_desk.detail(args.key)
        if result is None:
            raise ValueError('unknown_ticket')
        return result
    if args.task == 'plan':
        return present_plan(dispute_docket_desk, args)
    return sign_dispute_docket(DemurrageRegister(args.state), dispute_docket_desk.dispute_docket(args.budget), args.document, args.expect, args.operator)


def main():
    parser = build_parser()
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'{exc}\n')


if __name__ == '__main__':
    main()
