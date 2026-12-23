from decimal import Decimal

from sqlalchemy import func, select

from ...kernel import clock
from ...kernel.context import scoped
from ...kernel.i18n import L
from ...kernel.plugin import Metric
from .models import Debt, Payment
from .service import effective_allocations


def collect(ctx):
    if not ctx.user.has('field.payment'):
        return []
    on = clock.today()
    effective = effective_allocations(on).subquery()
    debit_used = dict(ctx.db.execute(select(effective.c.debt_id, func.sum(effective.c.amount)).group_by(effective.c.debt_id)).all())
    credit_used = dict(ctx.db.execute(select(effective.c.credit_id, func.sum(effective.c.amount)).where(effective.c.credit_id.is_not(None)).group_by(effective.c.credit_id)).all())
    payment_used = dict(ctx.db.execute(select(effective.c.payment_id, func.sum(effective.c.amount)).where(effective.c.payment_id.is_not(None)).group_by(effective.c.payment_id)).all())
    refunds = dict(ctx.db.execute(select(Payment.refund_of_id, func.sum(Payment.amount)).where(Payment.refund_of_id.is_not(None),
        Payment.paid_date <= on).group_by(Payment.refund_of_id)).all())
    groups = {}
    debts = ctx.db.execute(scoped(select(Debt).where(Debt.confirmed_date <= on), Debt, ctx.user, 'settle.read')).scalars()
    for row in debts:
        values = groups.setdefault((row.side, row.currency_code), {})
        balance = row.amount - debit_used.get(row.id, Decimal(0)) - (credit_used.get(row.id, Decimal(0)) if row.kind == 'credit' else Decimal(0))
        key = 'debit_balance' if row.kind == 'debit' else 'credit_balance'
        values[key] = values.get(key, Decimal(0)) + balance
        if row.kind == 'debit' and row.due_date < on:
            values['overdue_balance'] = values.get('overdue_balance', Decimal(0)) + balance
    payments = ctx.db.execute(scoped(select(Payment).where(Payment.paid_date <= on), Payment, ctx.user, 'settle.read')).scalars()
    for row in payments:
        values = groups.setdefault((row.side, row.currency_code), {})
        free = Decimal(0) if row.refund_of_id is not None else row.amount - payment_used.get(row.id, Decimal(0)) - refunds.get(row.id, Decimal(0))
        key = 'unallocated_refunds' if row.kind == 'refund' else 'unallocated_payments'
        values[key] = values.get(key, Decimal(0)) + free
        if row.kind in ('advance', 'deposit'):
            values['advance_balance'] = values.get('advance_balance', Decimal(0)) + free
    labels = {'debit_balance': L('未核销债项', 'Open debit items', 'ยอดหนี้คงค้าง'), 'credit_balance': L('未抵扣贷项', 'Open credit items', 'ยอดเครดิตคงค้าง'),
        'overdue_balance': L('逾期债项', 'Overdue debit items', 'ยอดหนี้เกินกำหนด'), 'unallocated_payments': L('未分配收付款', 'Unallocated payments', 'รับจ่ายเงินที่ยังไม่ตัดยอด'),
        'unallocated_refunds': L('未关联退款', 'Unallocated refunds', 'เงินคืนที่ยังไม่เชื่อมโยง'), 'advance_balance': L('预收预付及定金余额', 'Open advances and deposits', 'ยอดรับจ่ายล่วงหน้าและเงินมัดจำ')}
    metrics = []
    for (side, currency), values in sorted(groups.items()):
        for key, amount in sorted(values.items()):
            metrics.append(Metric(f'settle.{side}.{currency}.{key}', labels[key], amount, currency,
                f'SETTLE: {side} confirmed items minus effective allocations/reversals; funds minus linked refunds; business date {on}; currencies separated', '',
                drilldown=f'/settle?side={side}&currency={currency}&tab=' + ('payments' if key in ('unallocated_payments', 'unallocated_refunds', 'advance_balance') else 'debts'),
                note=L('业务结算余额，不是利润；预收预付与贷项单列', 'Business settlement balances, not profit; advances and credits are separate',
                    'ยอดชำระบัญชีธุรกิจ ไม่ใช่กำไร แยกยอดล่วงหน้าและเครดิต')))
    return metrics
