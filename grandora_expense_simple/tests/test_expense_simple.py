from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestGrandoraExpenseSimple(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, mail_create_nolog=True))
        cls.company = cls.env.company
        cls.product = cls.env.ref("grandora_expense_simple.expense_product_exp001_fuel")
        cls.vendor = cls.env["res.partner"].create({"name": "Expenditure Vendor", "supplier_rank": 1})
        cls.customer = cls.env["res.partner"].create({"name": "Expenditure Customer", "customer_rank": 1})

        cls.employee_user = new_test_user(
            cls.env, login="gr_exp_employee", groups="base.group_user", company_id=cls.company.id,
        )
        cls.employee = cls.env["hr.employee"].create({
            "name": "Expenditure Employee",
            "user_id": cls.employee_user.id,
            "company_id": cls.company.id,
        })
        cls.other_employee_user = new_test_user(
            cls.env, login="gr_exp_other", groups="base.group_user", company_id=cls.company.id,
        )
        cls.other_employee = cls.env["hr.employee"].create({
            "name": "Other Expenditure Employee",
            "user_id": cls.other_employee_user.id,
            "company_id": cls.company.id,
        })
        cls.approver_user = new_test_user(
            cls.env,
            login="gr_exp_approver",
            groups="base.group_user,account.group_account_invoice,hr_expense.group_hr_expense_user",
            company_id=cls.company.id,
        )
        cls.approver = cls.env["hr.employee"].create({
            "name": "Expenditure Approver",
            "user_id": cls.approver_user.id,
            "company_id": cls.company.id,
        })
        cls.purchase_user = new_test_user(
            cls.env,
            login="gr_exp_purchase",
            groups="base.group_user,purchase.group_purchase_user",
            company_id=cls.company.id,
        )
        cls.purchase_employee = cls.env["hr.employee"].create({
            "name": "Expenditure Purchase User",
            "user_id": cls.purchase_user.id,
            "company_id": cls.company.id,
        })
        cls.sale_user = new_test_user(
            cls.env,
            login="gr_exp_sale",
            groups="base.group_user,sales_team.group_sale_salesman",
            company_id=cls.company.id,
        )
        cls.sale_employee = cls.env["hr.employee"].create({
            "name": "Expenditure Sales User",
            "user_id": cls.sale_user.id,
            "company_id": cls.company.id,
        })

        cls.purchase_journal = cls.env["account.journal"].search([
            ("type", "=", "purchase"), ("company_id", "=", cls.company.id),
        ], limit=1)
        cls.company.expense_journal_id = cls.purchase_journal
        cls.bank_journal = cls.env["account.journal"].search([
            ("type", "=", "bank"), ("company_id", "=", cls.company.id),
        ], limit=1)
        cls.payment_method_line = cls.bank_journal.outbound_payment_method_line_ids[:1]
        cls.outstanding_account = cls.env["account.account"].search([
            ("account_type", "=", "asset_current"),
            ("reconcile", "=", True),
            ("company_ids", "in", cls.company.id),
        ], limit=1)
        cls.payment_method_line.payment_account_id = cls.outstanding_account
        cls.inbound_method_line = cls.env["account.payment.method.line"].search([
            ("payment_type", "=", "inbound"),
            ("company_id", "=", cls.company.id),
        ], limit=1)

    def _expense_values(self, user=None, **values):
        base = {
            "name": "Test expenditure",
            "employee_id": (user or self.employee_user).employee_id.id,
            "product_id": self.product.id,
            "total_amount_currency": 100.0,
            "payment_mode": "own_account",
        }
        base.update(values)
        return base

    def _create_expense(self, user=None, **values):
        return self.env["hr.expense"].with_user(user or self.employee_user).create(
            self._expense_values(user=user, **values)
        )

    def _submit(self, expense, user=None):
        self.assertFalse(expense.with_user(user or self.employee_user).grandora_save_and_submit())
        return self.env["hr.expense.sheet"].browse(expense.sheet_id.id)

    def _approve_and_post(self, expense, user=None):
        result = expense.with_user(user or self.approver_user).grandora_approve_and_post()
        self.env.invalidate_all()
        return result

    def test_default_categories_are_service_zero_cost_and_not_reinvoiceable(self):
        for code, name in (
            ("EXP001", "Fuel"), ("EXP002", "Travel/Taxi"), ("EXP003", "Transportation"),
            ("EXP004", "Delivery"), ("EXP005", "Staff Meals"), ("EXP006", "Maintenance"),
            ("EXP007", "Cleaning"), ("EXP008", "Utilities"), ("EXP009", "Packaging"),
            ("EXP010", "Office"), ("EXP011", "Marketing"), ("EXP012", "Misc"),
        ):
            product = self.env["product.product"].search([("default_code", "=", code)])
            self.assertEqual(len(product), 1, code)
            self.assertEqual(product.name, name)
            self.assertEqual(product.type, "service")
            self.assertTrue(product.can_be_expensed)
            self.assertEqual(product.expense_policy, "no")
            self.assertEqual(product.standard_price, 0.0)
            self.assertEqual(product.list_price, 0.0)
            self.assertFalse(product.taxes_id)
            self.assertFalse(product.supplier_taxes_id)

    def test_employee_save_and_submit_creates_one_native_report(self):
        expense = self._create_expense()
        self.assertFalse(expense.sheet_id)
        sheet = self._submit(expense)
        self.assertTrue(sheet)
        self.assertEqual(sheet.state, "submit")
        self.assertEqual(expense.state, "submitted")
        # Sequential repeat: no second report, no error.
        self.assertFalse(expense.grandora_save_and_submit())
        self.assertEqual(expense.sheet_id, sheet)
        self.assertEqual(self.env["hr.expense.sheet"].search_count([("employee_id", "=", self.employee.id)]), 1)

    def test_submit_and_post_serialize_with_row_locks(self):
        expense = self._create_expense()
        with patch.object(self.env.cr, "execute", wraps=self.env.cr.execute) as execute:
            self._submit(expense)
        queries = [call.args[0] or "" for call in execute.call_args_list]
        self.assertTrue(any("FROM hr_expense WHERE" in query and "FOR UPDATE" in query for query in queries))
        with patch.object(self.env.cr, "execute", wraps=self.env.cr.execute) as execute:
            self._approve_and_post(expense)
        queries = [call.args[0] or "" for call in execute.call_args_list]
        self.assertTrue(any("FROM hr_expense_sheet WHERE" in query and "FOR UPDATE" in query for query in queries))
        sheet = self.env["hr.expense.sheet"].browse(expense.sheet_id.id)
        self.assertEqual(sheet.state, "post")
        move = sheet.account_move_ids
        self.assertEqual(len(move), 1)
        self.assertEqual(move.state, "posted")
        # Sequential repeat: no second report and no second journal entry.
        self.assertFalse(self._approve_and_post(expense))
        sheet = self.env["hr.expense.sheet"].browse(sheet.id)
        self.assertEqual(sheet.account_move_ids, move)

    def test_employee_cannot_write_or_submit_other_employee_expenditure(self):
        other_expense = self._create_expense(user=self.other_employee_user)
        with self.assertRaises(AccessError):
            other_expense.with_user(self.employee_user).write({"total_amount_currency": 5.0})
        with self.assertRaises(AccessError):
            other_expense.with_user(self.employee_user).grandora_save_and_submit()
        self.assertFalse(other_expense.sheet_id)

    def test_employee_cannot_approve_or_post_by_rpc(self):
        draft = self._create_expense()
        with self.assertRaises(AccessError):
            draft.grandora_approve_and_post()
        expense = self._create_expense(name="Second expenditure", total_amount_currency=120.0)
        sheet = self._submit(expense)
        with self.assertRaises(AccessError):
            expense.grandora_approve_and_post()
        # Approve natively so draft journal entries exist, then retry as the employee.
        sheet.with_user(self.approver_user).action_approve_expense_sheets()
        sheet.invalidate_recordset()
        self.assertEqual(sheet.state, "approve")
        self.assertTrue(sheet.account_move_ids)
        self.assertTrue(all(move.state == "draft" for move in sheet.account_move_ids))
        with self.assertRaises(AccessError):
            sheet.with_user(self.employee_user).action_sheet_move_post()
        sheet.invalidate_recordset()
        self.assertTrue(all(move.state == "draft" for move in sheet.account_move_ids))

    def test_approve_and_post_employee_paid_creates_payable_residual(self):
        expense = self._create_expense()
        sheet = self._submit(expense)
        self.assertFalse(self._approve_and_post(expense))
        self.assertEqual(sheet.state, "post")
        self.assertEqual(sheet.payment_state, "not_paid")
        move = sheet.account_move_ids
        self.assertEqual(len(move), 1)
        self.assertEqual(move.state, "posted")
        self.assertEqual(move.move_type, "in_invoice")
        self.assertEqual(move.partner_id, self.employee.work_contact_id)
        self.assertAlmostEqual(move.amount_residual, 100.0, 2)
        self.assertEqual(move.invoice_date, sheet.accounting_date)

    def test_self_approval_is_blocked_by_native_policy(self):
        expense = self._create_expense(user=self.approver_user)
        sheet = self._submit(expense, user=self.approver_user)
        with self.assertRaises(UserError):
            expense.with_user(self.approver_user).grandora_approve_and_post()
        sheet.invalidate_recordset()
        self.assertEqual(sheet.state, "submit")
        self.assertFalse(sheet.account_move_ids)

    def test_duplicate_wizard_stops_and_retry_posts(self):
        first = self._create_expense(name="Duplicate candidate")
        first_sheet = self._submit(first)
        first_sheet.with_user(self.approver_user).action_approve_expense_sheets()
        first_sheet.invalidate_recordset()
        self.assertEqual(first_sheet.state, "approve")
        self.assertTrue(first_sheet.account_move_ids)

        second = self._create_expense(name="Duplicate candidate")
        second_sheet = self._submit(second)
        action = self._approve_and_post(second)
        self.assertIsInstance(action, dict)
        self.assertEqual(action.get("res_model"), "hr.expense.approve.duplicate")
        self.assertEqual(second_sheet.state, "submit")
        self.assertFalse(second_sheet.account_move_ids)

        wizard = self.env["hr.expense.approve.duplicate"].with_context(
            default_sheet_ids=second_sheet.ids,
            default_expense_ids=first.ids,
        ).create({})
        wizard.action_approve()
        second_sheet.invalidate_recordset()
        self.assertEqual(second_sheet.state, "approve")
        self.assertTrue(second_sheet.account_move_ids)
        self.assertTrue(all(move.state == "draft" for move in second_sheet.account_move_ids))

        self.assertFalse(self._approve_and_post(second))
        self.assertEqual(second_sheet.state, "post")
        self.assertTrue(all(move.state == "posted" for move in second_sheet.account_move_ids))

    def test_company_paid_uses_configured_payment_method_and_outstanding_account(self):
        expense = self._create_expense(
            payment_mode="company_account",
            vendor_id=self.vendor.id,
            grandora_payment_method_line_id=self.payment_method_line.id,
        )
        sheet = self._submit(expense)
        self.assertEqual(sheet.payment_method_line_id, self.payment_method_line)
        self.assertEqual(sheet.journal_id, self.bank_journal)
        self.assertFalse(self._approve_and_post(expense))
        self.assertEqual(sheet.state, "done")
        move = sheet.account_move_ids
        self.assertEqual(len(move), 1)
        self.assertEqual(move.state, "posted")
        payment = move.origin_payment_id
        self.assertTrue(payment)
        self.assertEqual(payment.payment_method_line_id, self.payment_method_line)
        self.assertEqual(payment.journal_id, self.bank_journal)
        self.assertEqual(payment.move_id, move)
        self.assertEqual(payment.state, "in_process")
        outstanding_lines = move.line_ids.filtered(
            lambda line: line.account_id == self.outstanding_account
        )
        self.assertAlmostEqual(sum(outstanding_lines.mapped("balance")), -100.0, 2)

    def test_company_paid_requires_eligible_configured_payment_method(self):
        expense = self._create_expense(payment_mode="company_account", vendor_id=self.vendor.id)
        with self.assertRaises(UserError):
            expense.grandora_save_and_submit()
        self.assertFalse(expense.sheet_id)
        self.assertTrue(self.inbound_method_line)
        with self.assertRaises(ValidationError):
            expense.grandora_payment_method_line_id = self.inbound_method_line

    def test_links_are_company_checked_invoice_only_and_access_controlled(self):
        customer_invoice = self.env["account.move"].create({
            "move_type": "out_invoice",
            "partner_id": self.customer.id,
            "invoice_date": fields.Date.today(),
        })
        vendor_bill = self.env["account.move"].create({
            "move_type": "in_invoice",
            "partner_id": self.vendor.id,
            "journal_id": self.purchase_journal.id,
            "invoice_date": fields.Date.today(),
        })
        expense = self.env["hr.expense"].create(self._expense_values())
        expense.write({"grandora_related_invoice_id": customer_invoice.id})
        self.assertEqual(expense.grandora_related_invoice_id, customer_invoice)
        with self.assertRaises(ValidationError):
            expense.grandora_related_invoice_id = vendor_bill

        purchase_order = self.env["purchase.order"].create({"partner_id": self.vendor.id})
        other_company = self.env["res.company"].create({"name": "Grandora Expenditure Test B"})
        other_company_order = self.env["purchase.order"].create({
            "partner_id": self.vendor.id,
            "company_id": other_company.id,
        })
        expense.grandora_purchase_order_id = purchase_order
        with self.assertRaises(UserError):
            expense.grandora_purchase_order_id = other_company_order
        # The relation is unreadable for a plain employee: no purchase access and no name leak.
        self._create_expense(name="Employee link", grandora_purchase_order_id=purchase_order.id)
        with self.assertRaises(AccessError):
            self.env["purchase.order"].with_user(self.employee_user).search([])
        with self.assertRaises(AccessError):
            expense.with_user(self.employee_user).grandora_purchase_order_id.display_name

    def test_order_expenditure_counts_respect_access(self):
        purchase_order = self.env["purchase.order"].create({"partner_id": self.vendor.id})
        sale_order = self.env["sale.order"].create({
            "partner_id": self.customer.id,
            "user_id": self.sale_user.id,
        })
        self.env["hr.expense"].create({
            "name": "Linked expenditure",
            "employee_id": self.other_employee.id,
            "product_id": self.product.id,
            "total_amount_currency": 100.0,
            "payment_mode": "own_account",
            "grandora_purchase_order_id": purchase_order.id,
            "grandora_related_sale_order_id": sale_order.id,
        })
        self.assertEqual(purchase_order.grandora_expense_count, 1)
        self.assertEqual(sale_order.grandora_expense_count, 1)
        self.assertEqual(purchase_order.with_user(self.purchase_user).grandora_expense_count, 0)
        self.assertEqual(sale_order.with_user(self.sale_user).grandora_expense_count, 0)

    def test_hard_lock_date_blocks_entries_inside_the_locked_period(self):
        expense = self._create_expense()
        sheet = self._submit(expense)
        self.company.hard_lock_date = fields.Date.today()
        self.assertFalse(self._approve_and_post(expense))
        sheet.invalidate_recordset()
        self.assertEqual(sheet.state, "post")
        move = sheet.account_move_ids
        self.assertEqual(len(move), 1)
        self.assertEqual(move.state, "posted")
        self.assertGreater(move.date, self.company.hard_lock_date)
        self.assertEqual(move.invoice_date, fields.Date.today())

    def test_native_reset_and_reversal_path_remains_available(self):
        expense = self._create_expense()
        sheet = self._submit(expense)
        self.assertFalse(self._approve_and_post(expense))
        self.assertEqual(sheet.state, "post")
        self.assertEqual(sheet.account_move_ids.state, "posted")
        sheet.with_user(self.approver_user).action_reset_expense_sheets()
        self.env.invalidate_all()
        sheet = self.env["hr.expense.sheet"].browse(sheet.id)
        self.assertEqual(sheet.state, "draft")
        self.assertFalse(sheet.account_move_ids)
        self.assertEqual(expense.state, "reported")

    def test_views_render_for_employee_and_accounting_roles(self):
        employee_form = self.env["hr.expense"].with_user(self.employee_user).get_view(view_type="form")["arch"]
        self.assertIn("grandora_save_and_submit", employee_form)
        self.assertIn("grandora_can_approve_post", employee_form)
        approver_form = self.env["hr.expense"].with_user(self.approver_user).get_view(view_type="form")["arch"]
        self.assertIn("grandora_approve_and_post", approver_form)
        self.env["hr.expense"].with_user(self.employee_user).get_view(view_type="list")
        purchase_form = self.env["purchase.order"].get_view(view_type="form")["arch"]
        self.assertIn("grandora_expense_count", purchase_form)
        sale_form = self.env["sale.order"].get_view(view_type="form")["arch"]
        self.assertIn("grandora_expense_count", sale_form)

    def test_menus_open_expenditure_list(self):
        action = self.env.ref("grandora_expense_simple.grandora_expense_action")
        self.assertEqual(self.env.ref("hr_expense.menu_hr_expense_root").name, "Expenditure")
        self.assertEqual(self.env.ref("hr_expense.menu_hr_expense_my_expenses_all").action, action)
        self.assertEqual(action.view_mode, "list,form,pivot,graph")
        self.assertNotIn("kanban", action.view_mode)
        self.assertEqual(action.view_id, self.env.ref("hr_expense.hr_expense_view_expenses_analysis_tree"))
        menus = self.env["ir.ui.menu"].with_user(self.employee_user).load_web_menus(False)
        expenditure = [
            menu for menu in menus.values()
            if menu["id"] != "root" and menu["id"] == menu["appID"] and menu["name"] == "Expenditure"
        ]
        self.assertEqual(len(expenditure), 1)
        self.assertEqual(expenditure[0]["actionID"], action.id)

    def test_no_reinvoice_no_stock_or_cost_change(self):
        product = self.product
        sale_lines = self.env["sale.order.line"].search_count([("product_id", "=", product.id)])
        standard_price = product.standard_price
        expense = self._create_expense()
        self._submit(expense)
        self.assertFalse(self._approve_and_post(expense))
        self.assertEqual(expense.state, "approved")
        if "sale_order_id" in expense._fields:
            self.assertFalse(expense.sale_order_id)
        self.assertEqual(self.env["sale.order.line"].search_count([("product_id", "=", product.id)]), sale_lines)
        product.invalidate_recordset()
        self.assertEqual(product.standard_price, standard_price)
        for field_name in ("base_cost", "landing_cost", "landing_cost_actual", "total_cost"):
            if field_name in product._fields:
                self.assertEqual(product[field_name], 0.0, field_name)
