from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError


class HrExpense(models.Model):
    _inherit = "hr.expense"

    grandora_payment_method_line_id = fields.Many2one(
        comodel_name="account.payment.method.line",
        string="Payment Method",
        check_company=True,
        index="btree_not_null",
        domain="[('payment_type', '=', 'outbound'), ('journal_id.active', '=', True), ('company_id', 'parent_of', company_id)]",
        help="Payment method used when the company paid this expenditure.",
    )
    grandora_purchase_order_id = fields.Many2one(
        comodel_name="purchase.order",
        string="Purchase Order",
        check_company=True,
        index="btree_not_null",
    )
    grandora_related_sale_order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Related Sale Order",
        check_company=True,
        index="btree_not_null",
        help="Internal reference to a sale order. This is not the customer reinvoice field of the expenses app.",
    )
    grandora_related_invoice_id = fields.Many2one(
        comodel_name="account.move",
        string="Related Customer Invoice",
        check_company=True,
        index="btree_not_null",
        domain="[('move_type', '=', 'out_invoice')]",
    )
    grandora_can_approve_post = fields.Boolean(compute="_compute_grandora_can_approve_post")
    grandora_display_state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("pending_review", "Pending Review"),
            ("pending_posting", "Pending Posting"),
            ("posted", "Posted"),
            ("refused", "Refused"),
        ],
        string="Display Status",
        compute="_compute_grandora_display_state",
        store=True,
        readonly=True,
        help="Business status derived from the native expenditure, report and journal-entry states.",
    )
    grandora_posted_date = fields.Date(
        string="Posted Accounting Date",
        compute="_compute_grandora_posted_date",
        store=True,
        readonly=True,
        help="Accounting date of the posted journal entry; empty while nothing is posted.",
    )

    @api.depends("state", "sheet_id.account_move_ids.state")
    def _compute_grandora_display_state(self):
        for expense in self:
            if expense.state == "refused":
                expense.grandora_display_state = "refused"
            elif expense.state in ("draft", "reported"):
                expense.grandora_display_state = "draft"
            elif expense.state == "submitted":
                expense.grandora_display_state = "pending_review"
            elif expense.sheet_id.account_move_ids.filtered(lambda move: move.state == "posted"):
                expense.grandora_display_state = "posted"
            else:
                # Approved report, or approved with draft entries only: never "posted".
                expense.grandora_display_state = "pending_posting"

    @api.depends("sheet_id.account_move_ids.state", "sheet_id.account_move_ids.date")
    def _compute_grandora_posted_date(self):
        for expense in self:
            expense.grandora_posted_date = min(
                expense.sheet_id.account_move_ids.filtered(
                    lambda move: move.state == "posted"
                ).mapped("date"),
                default=False,
            )

    @api.depends("state", "sheet_id", "sheet_id.state", "sheet_id.can_approve")
    @api.depends_context("uid")
    def _compute_grandora_can_approve_post(self):
        can_post = (
            self.env.user.has_group("hr_expense.group_hr_expense_team_approver")
            and self.env.user.has_group("account.group_account_invoice")
        )
        for expense in self:
            sheet = expense.sheet_id
            expense.grandora_can_approve_post = bool(
                can_post and sheet and sheet.can_approve and sheet.state in ("submit", "approve")
            )

    @api.constrains("grandora_related_invoice_id")
    def _check_grandora_related_invoice(self):
        for expense in self:
            if expense.grandora_related_invoice_id and expense.grandora_related_invoice_id.move_type != "out_invoice":
                raise ValidationError(_("Only a customer invoice can be linked to an expenditure."))

    @api.constrains("grandora_payment_method_line_id", "company_id")
    def _check_grandora_payment_method_line(self):
        for expense in self.filtered("grandora_payment_method_line_id"):
            method = expense.grandora_payment_method_line_id
            if method not in expense._grandora_selectable_payment_method_lines():
                raise ValidationError(_(
                    "The payment method %(method)s is not an eligible outbound payment method for %(company)s.",
                    method=method.display_name,
                    company=expense.company_id.display_name,
                ))

    def _grandora_selectable_payment_method_lines(self):
        """Same eligible set as native hr.expense.sheet.selectable_payment_method_line_ids."""
        self.ensure_one()
        allowed = self.company_id.company_expense_allowed_payment_method_line_ids
        if allowed:
            return allowed
        return self.env["account.payment.method.line"].search([
            ("payment_type", "=", "outbound"),
            ("journal_id.active", "=", True),
            ("company_id", "parent_of", self.company_id.id),
        ])

    def _get_default_expense_sheet_values(self):
        values = super()._get_default_expense_sheet_values()
        for vals in values:
            expenses = self.browse(vals["expense_line_ids"][0][2])
            methods = expenses.mapped("grandora_payment_method_line_id")
            if expenses and expenses[0].payment_mode == "company_account" and len(methods) == 1:
                vals["payment_method_line_id"] = methods.id
        return values

    def _grandora_lock_records(self):
        if not self.ids:
            return
        # Serialise concurrent submit/post requests on the expenditure itself.
        self.env.cr.execute(
            "SELECT id FROM hr_expense WHERE id IN %s ORDER BY id FOR UPDATE",
            [tuple(self.ids)],
        )
        self.invalidate_recordset([
            "state",
            "sheet_id",
            "payment_mode",
            "product_id",
            "total_amount",
            "total_amount_currency",
            "grandora_payment_method_line_id",
            "grandora_related_invoice_id",
            "sale_order_id",
        ])

    def _grandora_check_no_reinvoice(self):
        """The simplified flow never reinvoices a customer."""
        self.ensure_one()
        if self.sale_order_id:
            raise UserError(_(
                "Expenditure %(expense)s is linked to the customer to reinvoice %(order)s. "
                "The simplified expenditure flow does not reinvoice customers: an expenditure "
                "administrator must remove the link on the native expense report first.",
                expense=self.name,
                order=self.sale_order_id.display_name,
            ))

    def _grandora_check_payment_method_alignment(self):
        """An existing report must not post with a different payment method."""
        self.ensure_one()
        if self.payment_mode != "company_account" or not self.grandora_payment_method_line_id:
            return
        sheet = self.sheet_id
        if sheet and sheet.payment_method_line_id != self.grandora_payment_method_line_id:
            raise UserError(_(
                "Expenditure %(expense)s uses payment method %(expense_method)s but report "
                "%(report)s uses %(report_method)s. Align the report payment method before continuing.",
                expense=self.name,
                expense_method=self.grandora_payment_method_line_id.display_name,
                report=sheet.name,
                report_method=sheet.payment_method_line_id.display_name or _("none"),
            ))

    def _grandora_check_submission(self):
        self.ensure_one()
        if not self.product_id:
            raise UserError(_("Select a category before submitting the expenditure."))
        if not self.product_id.can_be_expensed:
            raise UserError(_("%(product)s is not an expenditure category.", product=self.product_id.display_name))
        if self.company_currency_id.is_zero(self.total_amount):
            raise UserError(_("Set a non-zero amount before submitting the expenditure."))
        self._grandora_check_no_reinvoice()
        if self.grandora_related_invoice_id.move_type not in (False, "out_invoice"):
            raise ValidationError(_("Only a customer invoice can be linked to an expenditure."))
        if self.payment_mode == "company_account":
            if not self.grandora_payment_method_line_id:
                raise UserError(_("Select the payment method used by the company to pay this expenditure."))
            self._check_grandora_payment_method_line()
        self._grandora_check_payment_method_alignment()

    def grandora_save_and_submit(self):
        self.check_access("read")
        self._grandora_lock_records()
        pending = self.env["hr.expense"]
        for expense in self:
            if expense.state in ("submitted", "approved", "done"):
                continue
            if expense.state == "refused":
                raise UserError(_(
                    "Expenditure %(expense)s was refused; reset it before submitting it again.",
                    expense=expense.name,
                ))
            pending |= expense
        if not pending:
            return False
        pending.check_access("write")
        for expense in pending:
            expense._grandora_check_submission()
        for expense in pending:
            sheet = expense.sheet_id
            if not sheet:
                sheet = self.env["hr.expense.sheet"].create(expense._get_default_expense_sheet_values())
            if sheet.state == "draft":
                expense._grandora_check_payment_method_alignment()
                sheet.action_submit_sheet()
        return False

    def grandora_approve_and_post(self):
        self.check_access("read")
        if not self.env.user.has_group("hr_expense.group_hr_expense_team_approver"):
            raise AccessError(_("You are not allowed to approve expenditure."))
        if not self.env.user.has_group("account.group_account_invoice"):
            raise AccessError(_("Posting expenditure requires accounting invoice rights."))
        self._grandora_lock_records()
        pending = self.env["hr.expense"]
        for expense in self:
            sheet = expense.sheet_id
            if not sheet:
                raise UserError(_("Submit the expenditure before approving it."))
            sheet = sheet._grandora_lock_sheet()
            if sheet.state in ("post", "done"):
                continue
            if sheet.state == "cancel":
                raise UserError(_("Report %(report)s was refused and cannot be approved.", report=sheet.name))
            if sheet.state == "draft":
                raise UserError(_("Report %(report)s is not submitted yet.", report=sheet.name))
            pending |= expense
        if not pending:
            return False
        pending.check_access("write")
        for expense in pending:
            expense._grandora_check_no_reinvoice()
            expense._grandora_check_payment_method_alignment()
        for expense in pending:
            sheet = expense.sheet_id
            if sheet.state == "submit":
                action = sheet.with_context(validate_analytic=True).action_approve_expense_sheets()
                if action:
                    # Native duplicate confirmation wizard: show it and stop.
                    return action
                sheet.invalidate_recordset(["state"])
                if sheet.state != "approve":
                    raise UserError(_("Report %(report)s could not be approved.", report=sheet.name))
            if sheet.state == "approve":
                sheet.action_sheet_move_post()
        return False
