import hashlib
import json

from psycopg2 import errors, sql

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare, float_is_zero, float_round


class ProductUomCorrection(models.Model):
    _name = 'grandora.product.uom.correction'
    _description = 'Product Unit Correction'
    _rec_name = 'product_tmpl_id'
    _order = 'id desc'

    product_tmpl_id = fields.Many2one('product.template', required=True, readonly=True, ondelete='restrict')
    source_uom_id = fields.Many2one('uom.uom', required=True, readonly=True, ondelete='restrict')
    target_uom_id = fields.Many2one('uom.uom', required=True, ondelete='restrict', string='Correct unit')
    company_id = fields.Many2one('res.company', required=True, readonly=True, ondelete='restrict')
    reason = fields.Text(required=True)
    confirmed = fields.Boolean(string='All recorded quantities and prices already use the correct unit')
    state = fields.Selection([
        ('draft', 'Draft'), ('reviewed', 'Reviewed'),
        ('applied', 'Applied'), ('reversed', 'Reversed'),
    ], default='draft', required=True, readonly=True, copy=False)
    summary = fields.Text(readonly=True, copy=False)
    review_signature = fields.Char(readonly=True, copy=False, groups='stock.group_stock_manager')
    after_signature = fields.Char(readonly=True, copy=False, groups='stock.group_stock_manager')
    before_units = fields.Json(readonly=True, copy=False, groups='stock.group_stock_manager')
    applied_by_id = fields.Many2one('res.users', readonly=True, copy=False)
    applied_at = fields.Datetime(readonly=True, copy=False)
    reversed_by_id = fields.Many2one('res.users', readonly=True, copy=False)
    reversed_at = fields.Datetime(readonly=True, copy=False)

    def _check_manager(self):
        if not self.env.su and not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_('Only inventory managers can correct product units.'))
        self.check_access('write')

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.user.has_group('stock.group_stock_manager'):
            raise AccessError(_('Only inventory managers can correct product units.'))
        allowed = {'product_tmpl_id', 'target_uom_id', 'reason', 'confirmed'}
        for vals in vals_list:
            if set(vals) - allowed:
                raise AccessError(_('Correction audit fields cannot be supplied manually.'))
            product = self.env['product.template'].browse(vals.get('product_tmpl_id') or self.env.context.get('default_product_tmpl_id')).exists()
            if len(product) != 1:
                raise UserError(_('Choose an existing product before correcting its unit.'))
            product.check_access('write')
            vals.update({
                'product_tmpl_id': product.id, 'source_uom_id': product.uom_id.id,
                'company_id': self.env.company.id, 'state': 'draft',
                'summary': False, 'before_units': False,
                'review_signature': False, 'after_signature': False,
                'applied_by_id': False, 'applied_at': False,
                'reversed_by_id': False, 'reversed_at': False,
            })
        return super().create(vals_list)

    def write(self, vals):
        self._check_manager()
        if set(vals) - {'target_uom_id', 'reason', 'confirmed'} or any(record.state not in ('draft', 'reviewed') for record in self):
            raise AccessError(_('Applied corrections and audit fields cannot be edited.'))
        if {'target_uom_id', 'reason'} & set(vals):
            vals = dict(vals, state='draft', confirmed=False, summary=False, review_signature=False)
        return super().write(vals)

    def unlink(self):
        raise AccessError(_('Unit correction history cannot be deleted.'))

    def _scope_models(self):
        result = {'product.template': ['uom_id', 'uom_po_id']}
        for name in sorted(self.env.registry.models):
            model = self.env[name]
            if name == self._name or not model._auto:
                continue
            product_links = [field for field in ('product_id', 'product_tmpl_id') if field in model._fields and model._fields[field].type == 'many2one' and model._fields[field].comodel_name in ('product.product', 'product.template')]
            unit_fields = [name for name, field in model._fields.items() if field.type == 'many2one' and field.comodel_name == 'uom.uom' and field.store and not field.inherited]
            if product_links and unit_fields:
                result[name] = unit_fields
        for name in ('product.product', 'stock.quant', 'stock.valuation.layer', 'product.supplierinfo', 'product.packaging', 'stock.warehouse.orderpoint', 'grandora.receipt.batch.line'):
            if name in self.env:
                result.setdefault(name, [])
        return result

    def _lock_scope(self, models_to_fields):
        tables = {self.env[name]._table for name in models_to_fields}
        tables.update({'uom_uom', 'uom_category', 'res_company', 'account_journal', 'account_move', 'sale_order', 'purchase_order', 'stock_picking', self._table})
        try:
            with self.env.cr.savepoint():
                self.env.cr.execute(sql.SQL('LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE NOWAIT').format(
                    sql.SQL(', ').join(sql.Identifier(table) for table in sorted(tables))
                ))
        except errors.LockNotAvailable:
            raise UserError(_('Inventory or documents are being updated. Retry the correction when those operations finish.')) from None
        self.env.invalidate_all(flush=False)

    def _scope(self, models_to_fields):
        template = self.product_tmpl_id
        variants = template.with_context(active_test=False).product_variant_ids
        scope = {}
        for name, unit_fields in models_to_fields.items():
            model = self.env[name].sudo().with_context(active_test=False)
            if name == 'product.template':
                records = model.browse(template.id)
            elif name == 'product.product':
                records = model.browse(variants.ids)
            else:
                domains = []
                if 'product_id' in model._fields and model._fields['product_id'].comodel_name == 'product.product':
                    domains.append(('product_id', 'in', variants.ids))
                if 'product_tmpl_id' in model._fields and model._fields['product_tmpl_id'].comodel_name == 'product.template':
                    domains.append(('product_tmpl_id', '=', template.id))
                records = model.search((['|'] if len(domains) == 2 else []) + domains, order='id')
            scope[name] = (records, unit_fields)
        for child, link, parent in (
            ('account.move.line', 'move_id', 'account.move'),
            ('sale.order.line', 'order_id', 'sale.order'),
            ('purchase.order.line', 'order_id', 'purchase.order'),
            ('stock.move', 'picking_id', 'stock.picking'),
        ):
            scope[parent] = (scope[child][0].mapped(link), [])
        return scope

    def _validate_access_and_accounts(self, scope):
        for records, unit_fields in scope.values():
            if not records:
                continue
            if 'company_id' in records._fields and any(company.id not in self.env.companies.ids for company in records.company_id):
                raise AccessError(_('This product has records outside your allowed companies. Ask a manager with access to all affected companies.'))
            records.with_env(self.env).check_access('write' if unit_fields else 'read')
        moves = scope['account.move'][0]
        if moves and not self.env.su and not self.env.user.has_group('account.group_account_manager'):
            raise AccessError(_('Accounting administrator access is also required because this product has accounting entries.'))
        for move in moves:
            if move.inalterable_hash or (move.state == 'posted' and move.restrict_mode_hash_table):
                raise UserError(_('A linked accounting entry is secured. Its unit cannot be corrected.'))
            if move.state == 'posted' and move._get_violated_lock_dates(move.date, move._affect_tax_report()):
                raise UserError(_('A linked accounting entry is in a locked period. Ask your accountant to review it first.'))
            if move.invoice_pdf_report_id:
                raise UserError(_('A linked invoice has an archived PDF. Ask your accountant to review the issued document before correcting its unit.'))

    def _validate_units(self, scope):
        if self.product_tmpl_id.uom_id != self.source_uom_id:
            raise UserError(_('The product unit changed. Start a new correction.'))
        if not self.target_uom_id.active or self.target_uom_id == self.source_uom_id:
            raise UserError(_('Choose an active unit different from the current unit.'))
        if not (self.reason or '').strip():
            raise UserError(_('Explain why the original unit was incorrect.'))
        quantity_fields = {'quantity', 'product_qty', 'product_uom_qty', 'qty_received', 'qty_delivered', 'qty_invoiced', 'reserved_quantity', 'inventory_quantity', 'received_qty', 'min_qty', 'qty', 'product_min_qty', 'product_max_qty', 'qty_multiple', 'qty_to_order', 'unit_amount'}
        for records, unit_fields in scope.values():
            for name in unit_fields:
                if any(unit.category_id != self.source_uom_id.category_id or float_compare(unit.factor, self.source_uom_id.factor, precision_digits=12) for unit in records[name]):
                    raise UserError(_('Some linked records use a different unit scale or category. Only the original unit and its one-for-one aliases can be corrected without conversion.'))
            for name in quantity_fields & set(records._fields):
                if records._fields[name].type != 'float':
                    continue
                for quantity in records.mapped(name):
                    rounded = float_round(quantity, precision_rounding=self.target_uom_id.rounding)
                    if not float_is_zero(quantity - rounded, precision_digits=9):
                        raise UserError(_('The correct unit rounds too coarsely for an existing quantity. Choose a unit with finer rounding.'))

    def _snapshot(self, scope):
        snapshot = {}
        before_units = {}
        for name, (records, unit_fields) in sorted(scope.items()):
            self.env.cr.execute(sql.SQL('SELECT id, to_jsonb(row) FROM {} row WHERE id = ANY(%s) ORDER BY id').format(sql.Identifier(records._table)), [records.ids])
            rows = self.env.cr.fetchall()
            snapshot[name] = [row for _id, row in rows]
            if unit_fields and rows:
                before_units[name] = {str(record_id): {field: row.get(field) for field in unit_fields} for record_id, row in rows}
        units = self.source_uom_id | self.target_uom_id
        for records, unit_fields in scope.values():
            for name in unit_fields:
                units |= records[name]
        for records in (self.before_units or {}).values():
            for values in records.values():
                units |= self.env['uom.uom'].browse([unit_id for unit_id in values.values() if unit_id])
        self.env.cr.execute('SELECT to_jsonb(unit) FROM uom_uom unit WHERE id = ANY(%s) ORDER BY id', [units.ids])
        snapshot['unit_definitions'] = [row[0] for row in self.env.cr.fetchall()]
        signature = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
        return signature, before_units

    def _write_units(self, before_units, target_id=None):
        for name, records in before_units.items():
            model = self.env[name]
            for record_id, values in records.items():
                values = {name: (target_id or value) for name, value in values.items() if value}
                if not values:
                    continue
                assignments = [sql.SQL('{} = %s').format(sql.Identifier(name)) for name in values]
                self.env.cr.execute(sql.SQL('UPDATE {} SET {}, write_uid = %s, write_date = %s WHERE id = %s').format(
                    sql.Identifier(model._table), sql.SQL(', ').join(assignments)
                ), list(values.values()) + [self.env.uid, fields.Datetime.now(), int(record_id)])
        # This is a label-only migration: update stored UoMs together, not price/amount computes.
        self.env.invalidate_all(flush=False)

    def _open(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form', 'target': 'new'}

    def action_review(self):
        self.ensure_one()
        self._check_manager()
        with self.env.cr.savepoint():
            self.env.flush_all()
            models_to_fields = self._scope_models()
            self._lock_scope(models_to_fields)
            if self.state not in ('draft', 'reviewed'):
                raise UserError(_('Only unapplied corrections can be reviewed.'))
            scope = self._scope(models_to_fields)
            self._validate_access_and_accounts(scope)
            self._validate_units(scope)
            signature, _before = self._snapshot(scope)
            summary = _('On hand: %(quantity)s. Quantities, prices, totals and inventory value will not be converted.', quantity=self.product_tmpl_id.qty_available)
            summary += '\n' + '\n'.join('%s: %s' % (records._description, len(records)) for records, _fields in scope.values() if records)
            super().write({'state': 'reviewed', 'summary': summary, 'review_signature': signature, 'confirmed': False})
        return self._open()

    def action_apply(self):
        self.ensure_one()
        self._check_manager()
        with self.env.cr.savepoint():
            self.env.flush_all()
            models_to_fields = self._scope_models()
            self._lock_scope(models_to_fields)
            if self.state != 'reviewed' or not self.confirmed:
                raise UserError(_('Review the correction and confirm that all numbers already use the correct unit.'))
            scope = self._scope(models_to_fields)
            self._validate_access_and_accounts(scope)
            self._validate_units(scope)
            signature, before_units = self._snapshot(scope)
            if signature != self.review_signature:
                raise UserError(_('The product or its documents changed after review. Review the correction again.'))
            self._write_units(before_units, self.target_uom_id.id)
            self.product_tmpl_id.message_post(body=_(
                'Unit corrected from %(old)s to %(new)s without changing quantities or amounts. Reason: %(reason)s',
                old=self.source_uom_id.name, new=self.target_uom_id.name, reason=self.reason,
            ))
            super().write({
                'state': 'applied', 'before_units': before_units,
                'applied_by_id': self.env.uid, 'applied_at': fields.Datetime.now(),
            })
            self.env.flush_all()
            after_signature, _after_units = self._snapshot(self._scope(models_to_fields))
            super().write({'after_signature': after_signature})
        return self._open()

    def action_reverse(self):
        self.ensure_one()
        self._check_manager()
        with self.env.cr.savepoint():
            self.env.flush_all()
            models_to_fields = self._scope_models()
            self._lock_scope(models_to_fields)
            if self.state != 'applied':
                raise UserError(_('Only an applied correction can be reversed.'))
            scope = self._scope(models_to_fields)
            self._validate_access_and_accounts(scope)
            signature, _units = self._snapshot(scope)
            if signature != self.after_signature:
                raise UserError(_('This product or its linked records changed after correction. A blind reversal is no longer safe; ask a manager to review it.'))
            self._write_units(self.before_units)
            self.product_tmpl_id.message_post(body=_(
                'Unit correction reversed: %(new)s restored to %(old)s. Quantities and amounts are unchanged.',
                new=self.target_uom_id.name, old=self.source_uom_id.name,
            ))
            super().write({'state': 'reversed', 'reversed_by_id': self.env.uid, 'reversed_at': fields.Datetime.now()})
        return self._open()
