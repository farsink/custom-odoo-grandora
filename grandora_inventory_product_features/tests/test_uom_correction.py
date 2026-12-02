import base64
from unittest.mock import patch

from lxml import etree

from odoo import Command, fields, sql_db
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install', '-at_install')
class TestProductUomCorrection(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.source = cls.env['uom.uom'].create({
            'name': 'Incorrect count label',
            'category_id': cls.env.ref('uom.product_uom_unit').category_id.id,
            'uom_type': 'bigger', 'factor': 1, 'rounding': 0.01,
        })
        cls.target = cls.env.ref('uom.product_uom_kgm')
        cls.partner = cls.env['res.partner'].create({'name': 'Unit correction partner'})
        cls.worker = new_test_user(cls.env, login='uom_stock_worker', groups='stock.group_stock_user')
        cls.manager = new_test_user(cls.env, login='uom_correction_manager', groups='stock.group_stock_manager,account.group_account_manager,sales_team.group_sale_manager,purchase.group_purchase_manager,uom.group_uom')
        cls.inventory_manager = new_test_user(cls.env, login='uom_inventory_manager', groups='stock.group_stock_manager,sales_team.group_sale_manager,purchase.group_purchase_manager')

    def setUp(self):
        super().setUp()
        self.product = self.env['product.product'].create({
            'name': 'Beef with incorrect unit', 'type': 'consu', 'is_storable': True,
            'tracking': 'lot', 'uom_id': self.source.id, 'uom_po_id': self.source.id,
            'base_cost': 37, 'landing_cost': 3,
        })
        self.order = self.env['purchase.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({
                'product_id': self.product.id, 'name': self.product.name,
                'product_qty': 9.2, 'product_uom': self.source.id,
                'price_unit': 52, 'date_planned': fields.Datetime.now(),
            })],
        })
        self.order.button_confirm()
        self.picking = self.order.picking_ids
        self.picking.action_generate_batch_lines()
        self.picking.batch_line_ids.received_qty = 9.2
        self.picking.button_validate()
        self.assertEqual(self.picking.state, 'done')
        self.order.action_create_invoice()
        self.bill = self.order.invoice_ids
        self.bill.invoice_date = fields.Date.today()
        self.bill.action_post()
        self.sale = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({
                'product_id': self.product.id, 'product_uom': self.source.id,
                'product_uom_qty': 2.3, 'price_unit': 71,
            })],
        })

    def _correction(self, **values):
        return self.env['grandora.product.uom.correction'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'target_uom_id': self.target.id,
            'reason': 'The recorded numbers already represent kilograms.',
            **values,
        })

    def _apply(self):
        correction = self._correction()
        correction.action_review()
        correction.confirmed = True
        correction.action_apply()
        return correction

    def _numbers(self):
        self.env.flush_all()
        return {
            'on_hand': self.product.qty_available,
            'base_cost': self.product.base_cost, 'total_cost': self.product.total_cost,
            'standard_price': self.product.standard_price, 'sale_price': self.product.list_price,
            'purchase': self.order.order_line.read(['product_qty', 'qty_received', 'qty_invoiced', 'price_unit', 'price_subtotal']),
            'sale': self.sale.order_line.read(['product_uom_qty', 'price_unit', 'price_subtotal']),
            'bill': self.bill.line_ids.read(['quantity', 'price_unit', 'debit', 'credit', 'balance', 'amount_currency']),
            'bill_total': self.bill.amount_total,
            'moves': self.picking.move_ids.read(['product_uom_qty', 'quantity', 'product_qty']),
            'move_lines': self.picking.move_line_ids.read(['quantity', 'lot_id']),
            'valuation': self.env['stock.valuation.layer'].search([('product_id', '=', self.product.id)]).read(['quantity', 'unit_cost', 'value', 'remaining_qty', 'remaining_value']),
        }

    def _latest_correction(self):
        return self.env['grandora.product.uom.correction'].search([
            ('product_tmpl_id', '=', self.product.product_tmpl_id.id),
        ], order='id desc', limit=1)

    def test_normal_template_save_corrects_labels_without_conversion(self):
        before = self._numbers()
        self.product.product_tmpl_id.with_user(self.manager).write({'uom_id': self.target.id})
        self.assertEqual(self.product.uom_id, self.target)
        self.assertEqual(self.product.uom_po_id, self.target)
        self.assertEqual(self.bill.invoice_line_ids.product_uom_id, self.target)
        self.assertEqual(self.picking.move_line_ids.product_uom_id, self.target)
        self.assertEqual(self._numbers(), before)
        correction = self._latest_correction()
        self.assertEqual(correction.state, 'applied')
        self.assertEqual(correction.applied_by_id, self.manager)
        correction.with_user(self.manager).action_reverse()
        self.assertEqual(self._numbers(), before)

    def test_normal_variant_save_corrects_labels_without_conversion(self):
        before = self._numbers()
        self.product.with_user(self.manager).write({'uom_id': self.target.id, 'uom_po_id': self.target.id})
        self.assertEqual(self.product.uom_id, self.target)
        self.assertEqual(self.order.order_line.product_uom, self.target)
        self.assertEqual(self.sale.order_line.product_uom, self.target)
        self.assertEqual(self._numbers(), before)
        self._latest_correction().with_user(self.manager).action_reverse()
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self._numbers(), before)

    def test_same_unit_save_does_not_create_a_correction(self):
        before = self._numbers()
        self.product.product_tmpl_id.write({'uom_id': self.source.id})
        self.assertFalse(self._latest_correction())
        self.assertEqual(self._numbers(), before)

    def test_normal_save_keeps_explicit_unrelated_edits(self):
        self.product.with_user(self.manager).write({
            'uom_id': self.target.id, 'uom_po_id': self.target.id,
            'list_price': 99, 'barcode': 'UOM-SAVE-TEST',
        })
        self.assertEqual(self.product.list_price, 99)
        self.assertEqual(self.product.barcode, 'UOM-SAVE-TEST')
        self.assertEqual(self.sale.order_line.price_unit, 71)
        self.assertEqual(self.order.order_line.price_unit, 52)
        self._latest_correction().with_user(self.manager).action_reverse()
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self.product.list_price, 99)
        self.assertEqual(self.product.barcode, 'UOM-SAVE-TEST')

    def test_failed_save_rolls_back_other_edits_and_audit(self):
        before = self._numbers()
        self.env.company.fiscalyear_lock_date = fields.Date.today()
        for product in (self.product.product_tmpl_id, self.product):
            with self.subTest(model=product._name):
                with self.assertRaises(UserError):
                    product.write({'uom_id': self.target.id, 'list_price': 123, 'barcode': 'FAILED-UOM-SAVE'})
                self.assertEqual(self.product.uom_id, self.source)
                self.assertFalse(self.product.barcode)
                self.assertFalse(self._latest_correction())
                self.assertEqual(self._numbers(), before)

    def test_late_save_failure_rolls_back_labels_other_edits_and_audit(self):
        before = self._numbers()
        model = self.env['grandora.product.uom.correction']
        original = type(model)._write_units

        def fail_after_updates(record, before_units, target_id=None):
            original(record, before_units, target_id)
            raise UserError('Simulated failure after updating labels')

        with patch.object(type(model), '_write_units', fail_after_updates):
            with self.assertRaises(UserError):
                self.product.write({'uom_id': self.target.id, 'list_price': 123, 'barcode': 'FAILED-LATE-SAVE'})
        self.assertEqual(self.product.uom_id, self.source)
        self.assertFalse(self.product.barcode)
        self.assertFalse(self._latest_correction())
        self.assertEqual(self._numbers(), before)

    def test_archived_invoice_pdf_blocks_normal_save(self):
        self.bill.invoice_pdf_report_file = base64.b64encode(b'%PDF-1.4 archived test invoice')
        self.assertTrue(self.bill.invoice_pdf_report_id)
        with self.assertRaises(UserError):
            self.product.product_tmpl_id.write({'uom_id': self.target.id})
        self.assertEqual(self.product.uom_id, self.source)
        self.assertFalse(self._latest_correction())

    def test_bulk_save_is_atomic_when_one_product_has_mixed_units(self):
        second = self.env['product.product'].create({
            'name': 'Second mislabeled product', 'uom_id': self.source.id,
            'uom_po_id': self.source.id, 'tracking': 'none',
        })
        self.sale.order_line.copy({
            'order_id': self.sale.id, 'product_id': second.id,
            'product_uom': self.env.ref('uom.product_uom_dozen').id,
        })
        templates = (self.product | second).product_tmpl_id
        with self.assertRaises(UserError):
            templates.write({'uom_id': self.target.id, 'description_sale': 'Should roll back'})
        self.assertEqual(templates.uom_id, self.source)
        self.assertTrue(all(not product.description_sale for product in templates))
        self.assertFalse(self._latest_correction())

    def test_sync_context_cannot_bypass_unit_safety(self):
        self.env.company.fiscalyear_lock_date = fields.Date.today()
        for flag in ('grandora_skip_total_cost_sync', 'grandora_skip_lot_sequence_sync'):
            with self.assertRaises(UserError):
                self.product.product_tmpl_id.with_context(**{flag: True}).write({'uom_id': self.target.id})
            self.assertEqual(self.product.uom_id, self.source)
            self.assertFalse(self._latest_correction())

    def test_conflicting_purchase_unit_is_rejected_atomically(self):
        with self.assertRaises(UserError):
            self.product.product_tmpl_id.write({
                'uom_id': self.target.id,
                'uom_po_id': self.env.ref('uom.product_uom_dozen').id,
                'list_price': 123,
            })
        self.assertEqual(self.product.uom_id, self.source)
        self.assertFalse(self._latest_correction())

    def test_direct_save_requires_accounting_access(self):
        with self.assertRaises(AccessError):
            self.product.with_user(self.inventory_manager).write({'uom_id': self.target.id})
        self.assertFalse(self._latest_correction())

    def test_correct_units_preserves_stock_money_and_identity(self):
        before = self._numbers()
        original_id = self.product.id
        correction = self._apply()
        self.assertEqual(correction.state, 'applied')
        self.assertEqual(self.product.id, original_id)
        self.assertEqual(self.product.uom_id, self.target)
        self.assertEqual(self.product.uom_po_id, self.target)
        self.assertEqual(self.order.order_line.product_uom, self.target)
        self.assertEqual(self.sale.order_line.product_uom, self.target)
        self.assertEqual(self.bill.invoice_line_ids.product_uom_id, self.target)
        self.assertEqual(self.picking.move_ids.product_uom, self.target)
        self.assertEqual(self.picking.move_line_ids.product_uom_id, self.target)
        self.assertEqual(self.picking.move_line_ids.lot_id.product_uom_id, self.target)
        self.assertEqual(self._numbers(), before)
        self.assertEqual(correction.source_uom_id, self.source)
        self.assertTrue(correction.applied_by_id)
        self.assertTrue(correction.before_units)
        self.assertIn('9.2', correction.summary)
        html, _kind = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', self.bill.ids)
        document = etree.HTML(html)
        self.assertTrue(document.xpath('//*[normalize-space(text()) = $unit]', unit=self.target.name))
        self.assertNotIn(self.source.name.encode(), html)

    def test_reverse_restores_units_without_changing_numbers(self):
        before = self._numbers()
        correction = self._apply()
        correction.action_reverse()
        self.assertEqual(correction.state, 'reversed')
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self.bill.invoice_line_ids.product_uom_id, self.source)
        self.assertEqual(self.picking.move_line_ids.lot_id.product_uom_id, self.source)
        self.assertEqual(self._numbers(), before)
        with self.assertRaises(UserError):
            correction.action_reverse()

    def test_reverse_blocks_later_document_edit(self):
        correction = self._apply()
        self.sale.order_line.price_unit = 80
        with self.assertRaises(UserError):
            correction.action_reverse()
        self.assertEqual(self.product.uom_id, self.target)
        self.assertEqual(correction.state, 'applied')

    def test_reverse_blocks_new_transactions(self):
        correction = self._apply()
        self.env['purchase.order.line'].create({
            'order_id': self.order.id, 'product_id': self.product.id,
            'name': 'New transaction', 'product_qty': 1,
            'product_uom': self.target.id, 'price_unit': 52,
            'date_planned': fields.Datetime.now(),
        })
        with self.assertRaises(UserError):
            correction.action_reverse()

    def test_review_goes_stale_after_activity(self):
        correction = self._correction()
        correction.action_review()
        correction.confirmed = True
        self.sale.order_line.price_unit = 90
        with self.assertRaises(UserError):
            correction.action_apply()
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self.bill.invoice_line_ids.product_uom_id, self.source)

    def test_confirmation_and_review_are_required(self):
        correction = self._correction()
        with self.assertRaises(UserError):
            correction.action_apply()
        correction.action_review()
        with self.assertRaises(UserError):
            correction.action_apply()

    def test_equal_scale_aliases_are_corrected_and_restored_exactly(self):
        alias = self.source.copy({'name': 'Pcs alias for wrong unit'})
        self.sale.order_line.product_uom = alias
        before = self._numbers()
        correction = self._apply()
        self.assertEqual(self.sale.order_line.product_uom, self.target)
        self.assertEqual(self._numbers(), before)
        correction.action_reverse()
        self.assertEqual(self.sale.order_line.product_uom, alias)
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self._numbers(), before)

    def test_mixed_units_are_rejected_without_partial_changes(self):
        self.sale.order_line.product_uom = self.env.ref('uom.product_uom_dozen')
        correction = self._correction()
        with self.assertRaises(UserError):
            correction.action_review()
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self.picking.move_ids.product_uom, self.source)

    def test_locked_accounting_is_rejected(self):
        self.env.company.fiscalyear_lock_date = fields.Date.today()
        with self.assertRaises(UserError):
            self._correction().action_review()
        self.assertEqual(self.product.uom_id, self.source)

    def test_secured_invoice_is_rejected(self):
        self.env.cr.execute('UPDATE account_move SET inalterable_hash=%s WHERE id=%s', ['secured-test-entry', self.bill.id])
        self.bill.invalidate_recordset(['inalterable_hash'])
        with self.assertRaises(UserError):
            self._correction().action_review()

    def test_stock_user_cannot_call_correction_methods(self):
        correction = self._correction()
        with self.assertRaises(AccessError):
            correction.with_user(self.worker).action_review()
        with self.assertRaises(AccessError):
            self.product.product_tmpl_id.with_user(self.worker).write({'uom_id': self.target.id})

    def test_audit_cannot_be_forged_or_edited(self):
        model = self.env['grandora.product.uom.correction']
        with self.assertRaises(AccessError):
            self._correction(state='applied')
        correction = self._apply()
        with self.assertRaises(AccessError):
            correction.write({'before_units': {}})
        with self.assertRaises(AccessError):
            correction.write({'reason': 'Edited history'})
        with self.assertRaises(AccessError):
            correction.unlink()
        self.assertTrue(model.browse(correction.id).exists())

    def test_reject_same_unit_or_inactive_target(self):
        with self.assertRaises(UserError):
            self._correction(target_uom_id=self.source.id).action_review()
        self.target.active = False
        with self.assertRaises(UserError):
            self._correction().action_review()

    def test_target_rounding_must_not_lose_quantities(self):
        self.target.rounding = 1
        with self.assertRaises(UserError):
            self._correction().action_review()

    def test_real_manager_can_apply_and_reverse(self):
        correction = self._correction().with_user(self.manager)
        correction.action_review()
        correction.confirmed = True
        correction.action_apply()
        self.assertEqual(self.product.uom_id, self.target)
        correction.action_reverse()
        self.assertEqual(self.product.uom_id, self.source)

    def test_accounting_access_is_required_for_accounting_history(self):
        with self.assertRaises(AccessError):
            self._correction().with_user(self.inventory_manager).action_review()

    def test_other_company_records_block_correction(self):
        other = self.env['res.company'].create({'name': 'Other unit correction company'})
        self.env['sale.order'].with_company(other).create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({
                'product_id': self.product.id, 'product_uom': self.source.id,
                'product_uom_qty': 1, 'price_unit': 52,
            })],
        })
        with self.assertRaises(AccessError):
            self._correction().with_context(allowed_company_ids=self.env.company.ids).action_review()

    def test_activity_lock_fails_without_waiting_or_changing_units(self):
        correction = self._correction()
        with sql_db.db_connect(self.env.cr.dbname).cursor() as other:
            other.execute('LOCK TABLE stock_move IN ROW EXCLUSIVE MODE NOWAIT')
            with self.assertRaises(UserError):
                correction.action_review()
            with self.assertRaises(UserError):
                self.product.write({'uom_id': self.target.id, 'barcode': 'FAILED-BUSY-SAVE'})
            self.assertFalse(self.product.barcode)
            self.assertEqual(self._latest_correction(), correction)
            other.rollback()
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(correction.state, 'draft')

    def test_changed_unit_definition_blocks_reverse(self):
        correction = self._apply()
        self.source.rounding = 0.001
        with self.assertRaises(UserError):
            correction.action_reverse()

    def test_return_uses_corrected_unit_without_conversion_error(self):
        self._apply()
        wizard = self.env['stock.return.picking'].with_context(active_id=self.picking.id, active_model='stock.picking').create({})
        wizard.product_return_moves.quantity = 9.2
        action = wizard.action_create_returns()
        returned = self.env['stock.picking'].browse(action['res_id'])
        self.assertEqual(returned.move_ids.product_uom, self.target)
        self.assertAlmostEqual(returned.move_ids.product_uom_qty, 9.2)

    def test_failure_after_updates_rolls_back_every_label(self):
        correction = self._correction()
        correction.action_review()
        correction.confirmed = True
        original = type(correction)._write_units

        def fail_after_updates(record, before_units, target_id=None):
            original(record, before_units, target_id)
            raise UserError('Simulated failure after updating labels')

        with patch.object(type(correction), '_write_units', fail_after_updates):
            with self.assertRaises(UserError):
                correction.action_apply()
        self.assertEqual(self.product.uom_id, self.source)
        self.assertEqual(self.bill.invoice_line_ids.product_uom_id, self.source)
        self.assertEqual(self.picking.move_line_ids.product_uom_id, self.source)
        self.assertEqual(correction.state, 'reviewed')
        self.assertFalse(correction.before_units)

    def test_context_cannot_forge_audit_defaults(self):
        correction = self.env['grandora.product.uom.correction'].with_context(
            default_state='applied', default_before_units={'forged': True},
            default_applied_by_id=self.worker.id,
        ).create({
            'product_tmpl_id': self.product.product_tmpl_id.id,
            'target_uom_id': self.target.id, 'reason': 'Wrong unit label',
        })
        self.assertEqual(correction.state, 'draft')
        self.assertFalse(correction.before_units)
        self.assertFalse(correction.applied_by_id)

    def test_applied_record_cannot_be_reviewed_again(self):
        correction = self._apply()
        with self.assertRaises(UserError):
            correction.action_review()
        self.assertEqual(correction.state, 'applied')

    def test_existing_product_and_variant_forms_save_without_extra_buttons(self):
        for model, product in [('product.template', self.product.product_tmpl_id), ('product.product', self.product)]:
            with self.subTest(model=model):
                root = etree.fromstring(self.env[model].get_view(view_type='form')['arch'])
                self.assertFalse(root.xpath("//button[@name='action_correct_uom' or @name='action_view_uom_corrections']"))
                self.assertTrue(root.xpath("//field[@name='uom_id']"))
                before = self._numbers()
                with Form(product.with_user(self.manager)) as form:
                    form.uom_id = self.target
                self.assertEqual(self.product.uom_id, self.target)
                self.assertEqual(self.product.uom_po_id, self.target)
                self.assertEqual(self._numbers(), before)
                self._latest_correction().with_user(self.manager).action_reverse()
                self.assertEqual(self.product.uom_id, self.source)
