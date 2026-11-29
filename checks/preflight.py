"""Preflight assertions for the duty-shift reserve quote.

Run inside the container so the numbers are the ones finance will see:

    docker compose exec -T app python checks/preflight.py
"""

from berthclock.settings import RESERVE_FLOOR_RATE
from berthclock.workflow import DisputeDocketDesk


def review_shift_reserve(quote):
    districts = quote['districts']
    findings = []
    if not districts:
        findings.append('每个片区留款之和为空')
    if round(sum(item['reserve'] for item in districts.values()), 2) != quote['total']:
        findings.append('片区留款之和与全港总额不符')
    if quote['reconciliation']['districts_total'] != quote['port']['reserve']:
        findings.append('对账口径不一致')
    if not quote['reconciliation']['balanced']:
        findings.append('对账未平衡')
    for name, item in districts.items():
        expected = round(item['rate'] * item['open_weight'], 2)
        if abs(item['reserve'] - expected) > 0.02:
            findings.append(f'{name} 留款与费率×费权不符')
        if item['rate'] < RESERVE_FLOOR_RATE:
            findings.append(f'{name} 低于保底费率')
        if item['source'] == 'district' and item['evidence']['shifts'] < quote['basis']['min_shifts']:
            findings.append(f'{name} 样本不足以片区费率计价')
    for carried in quote['carried']:
        if carried['used_for_reserve']:
            findings.append(f"{carried['key']} 晚到账单进入了费率表")
    return findings


def main():
    desk = DisputeDocketDesk()
    quote = desk.shift_reserve()
    findings = review_shift_reserve(quote)
    print(f"片区数 {len(quote['districts'])}，全港备付 {quote['total']}")
    for name, item in quote['districts'].items():
        print(f"  {name:<8} 费率 {item['rate']:<7} 来源 {item['source']:<8} 留款 {item['reserve']:<8} 未结 {item['open_tickets']} 票")
    print('对账', quote['reconciliation']['formula'], '通过' if not findings else findings)
    return 1 if findings else 0


if __name__ == '__main__':
    raise SystemExit(main())
