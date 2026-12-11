from odoo import models


class HrExpenseSheet(models.Model):
    _inherit = "hr.expense.sheet"

    def _grandora_lock_sheet(self):
        self.ensure_one()
        self.env.cr.execute("SELECT id FROM hr_expense_sheet WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(["state", "approval_state", "account_move_ids", "payment_method_line_id"])
        return self
