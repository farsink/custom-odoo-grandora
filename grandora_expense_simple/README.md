# Grandora Simple Expenditure

Minimal Grandora "Expenditure" entry over the native Odoo 18 Expenses app
(`hr_expense`). Everything still runs through native expense reports, native
accounting entries, native payment registration, native approval rules and
native record rules. This addon only adds a shorter entry form, one payment
method bridge, optional internal links and default F&B categories.

Version: `18.0.1.0.0` (`__manifest__.py` is the source of truth).

## Scope (v1)

- Keep the native `Expenses` application, renamed **Expenditure** in the app
  launcher, opening the native expenditure list (`hr.expense`, list first,
  then form/pivot/graph). No kanban is added and no custom list/pivot/graph is
  created.
- Keep one native expense report (`hr.expense.sheet`) per expenditure created
  through the Grandora form.
- `Save & Submit` creates or reuses the expense report and submits it without
  navigating to the report.
- `Approve & Post` runs native approval and native posting, including the
  native duplicate-confirmation wizard.
- Optional internal links to a purchase order, a related sale order and a
  customer invoice, plus permission-aware smart buttons on purchase and sale
  orders.
- Twelve default F&B expenditure categories (`EXP001` … `EXP012`).

Explicitly not in this version: KPI cards, combined order costs, Business
Overview entries, unified vendor-bill reporting, automatic employee/user
provisioning, landed-cost allocations, customer reinvoicing from expenditure,
and any custom reporting model. Vendor bills are not converted into
expenditures and this addon does not claim that native duplicate detection
compares bills: it compares expenses only (`hr.expense`).

## Models and fields

No new models and no new access-control groups. Ordinary internal employees
keep the native `base.group_user` expense access; approval, payment and posting
keep their separate native roles (`hr_expense.group_hr_expense_team_approver`,
`hr_expense.group_hr_expense_user`, `hr_expense.group_hr_expense_manager`,
`account.group_account_invoice`).

### `hr.expense` (inherited)

| Field | Type | Stored / computed | Consumers |
|---|---|---|---|
| `grandora_payment_method_line_id` | M2O `account.payment.method.line` | stored, company-checked | `Save & Submit`; copied to `hr.expense.sheet.payment_method_line_id` when the report is created |
| `grandora_purchase_order_id` | M2O `purchase.order` | stored, company-checked | purchase-order smart button and its expenditure action |
| `grandora_related_sale_order_id` | M2O `sale.order` | stored, company-checked | sale-order smart button and its expenditure action |
| `grandora_related_invoice_id` | M2O `account.move` | stored, company-checked, customer invoices only (server-side constraint) | optional internal reference |
| `grandora_can_approve_post` | Boolean | non-stored computed, UI helper only | `Approve & Post` button visibility |

`grandora_related_sale_order_id` is **not** `sale_expense`'s
`hr.expense.sale_order_id` ("Customer to Reinvoice"). The native reinvoice
field stays computed and cleared for non-reinvoiceable products; this addon
does not enable customer reinvoicing and does not add sales order lines.

### `hr.expense.sheet` (inherited)

No new fields. Adds the private `_grandora_lock_sheet()` row-lock helper used by
`Approve & Post`.

### `purchase.order` / `sale.order` (inherited)

| Field | Type | Stored / computed | Consumers |
|---|---|---|---|
| `purchase.order.grandora_expense_count` | Integer | non-stored computed | purchase-order smart button |
| `sale.order.grandora_expense_count` | Integer | non-stored computed | sale-order smart button |

Both counts run as the current user (`_read_group` without `compute_sudo`), so
native expense record rules and access rights decide what is counted. A user
who cannot read an expenditure does not see it counted.

## Behaviour

### Entry form

The native expense form is inherited, not replaced: description, category,
amount, date, paid by, vendor, notes (`description`), receipts attachments,
chatter and all native status/reset/refuse controls stay native. Only the
native `Create Report` buttons are hidden because `Save & Submit` replaces that
entry action; the native `View Report`, `Split Expense`, `Refuse`,
`Reset to Draft` and status bar remain available.

Added on the form:

- `Payment Method` (`grandora_payment_method_line_id`), visible only for
  `Paid By = Company` and locked once a report exists.
- `Purchase Order`, `Related Sale Order`, `Related Customer Invoice` optional
  links, locked once a report exists.
- `Save & Submit` and `Approve & Post` buttons. Hidden buttons are a UI
  convenience, never a security boundary.

New records default `company_id` to the active company of the user and
`currency_id` to the active company currency, and `employee_id` to the user's
employee, exactly as native `hr.expense` does.

### Save & Submit (`hr.expense.grandora_save_and_submit`)

1. Checks native read access, then locks the expense rows (`SELECT … FOR
   UPDATE`, ordered by id) and invalidates the cached state, so a second
   sequential or concurrent request re-reads the committed state.
2. Ignores an expenditure that is already submitted/approved/posted
   (idempotent, no write attempted), refuses to resubmit a refused one.
   Native write access is then checked for the records that still need work.
3. Validates server-side: category present and expenseable, non-zero company
   amount, customer-invoice-only link and, for company-paid expenses, an
   eligible configured outbound payment method.
4. Creates the native report through native
   `_get_default_expense_sheet_values()` when none exists, reuses the existing
   draft report otherwise, then calls native `action_submit_sheet()`.
5. Returns `False` so the form reloads instead of navigating to the report.

Sequential and concurrent requests therefore produce at most one report and one
set of journal entries per expenditure.

### Approve & Post (`hr.expense.grandora_approve_and_post`)

1. Requires native read access, the native expense approver group
   (`hr_expense.group_hr_expense_team_approver`) and Accounting Invoice rights
   (`account.group_account_invoice`) for posting; otherwise raises `AccessError`.
   Native write access is checked for the records that still need work. No
   `sudo()` is used.
2. Locks and re-reads the report; already posted/paid reports are ignored
   (idempotent).
3. For a submitted report, calls native `action_approve_expense_sheets()` with
   the native `validate_analytic` context. If native duplicate detection returns
   the `hr.expense.approve.duplicate` wizard, the action returns it and stops:
   no approval, no draft entries, no posting. The wizard's own decision keeps
   native behaviour (approve without posting), so a later `Approve & Post`
   retries posting — the approved-unposted path is supported.
4. For an approved report with draft entries, calls native
   `action_sheet_move_post()` (employee-paid bills or company-paid payments).
5. Native self-approval rules, analytic validation, journal/account checks, lock
   dates and all other native validation are untouched: they run and can block
   or reschedule the action. With a native lock date covering the document
   date, native posting moves the accounting date out of the locked period
   (native Odoo 18 behaviour); the document/invoice date is unchanged.

Native approval creates draft journal entries. Only a posted `account.move`
counts as posted; the native expense/report state and the native
`payment_state` (reimbursement) stay separate, so an approved-with-draft-entries
expenditure never displays as posted or paid.

### Paid by

- `Employee (to reimburse)` uses the native expense journal and creates the
  native vendor bill for the employee work contact; the payable residual is the
  native `account.move.amount_residual`.
- `Company` uses the selected configured native outbound payment method and
  journal, and the native outstanding account resolution:
  `payment_method_line.payment_account_id` then
  `company.expense_outstanding_account_id`. No account, journal or payment
  method is created by this addon.

## Data: default expenditure categories

`data/expense_categories.xml` (`noupdate="1"`, so local edits survive upgrades)
creates service products `EXP001` … `EXP012`:

| Code | Category |
|---|---|
| EXP001 | Fuel |
| EXP002 | Travel/Taxi |
| EXP003 | Transportation |
| EXP004 | Delivery |
| EXP005 | Staff Meals |
| EXP006 | Maintenance |
| EXP007 | Cleaning |
| EXP008 | Utilities |
| EXP009 | Packaging |
| EXP010 | Office |
| EXP011 | Marketing |
| EXP012 | Misc |

Each is an explicit `service` product (non-stock, untracked), `can_be_expensed`,
`expense_policy = no` (no customer reinvoicing), zero cost and zero sales price,
unit of measure, no taxes, and no accounts. Installation never rewrites existing
categories, chart of accounts, journals or payment configuration. Posting an
expenditure does not change `standard_price`, and this addon never touches the
Grandora cost chain (`base_cost`, `landing_cost`, `landing_cost_actual`,
`total_cost`) or stock valuation.

## Menus and actions

- Native app menu `hr_expense.menu_hr_expense_root` is renamed **Expenditure**.
- Native submenu `hr_expense.menu_hr_expense_my_expenses_all` opens
  `grandora_expense_action`: `hr.expense`, `view_mode = list,form,pivot,graph`,
  native analysis list view, native search view.
- `purchase.order` and `sale.order` forms get an `Expenditure` smart button
  opening `grandora_expense_action_from_purchase` /
  `grandora_expense_action_from_sale`: a native `hr.expense` list filtered on
  the order, with the link pre-filled for a new record
  (`default_grandora_purchase_order_id` / `default_grandora_related_sale_order_id`).

## Dependencies and cross-addon links

**Depends on:** `hr_expense`, `purchase`, `sale`.
**Downstream dependents:** none. Nothing else in `custom-addons/` consumes this
addon's fields.
**Cross-addon links:** none. Expenditure does not read or write Grandora cost,
batch, invoice-report or sale/purchase-simple fields; Grandora addons are not
dependencies so expenditure keeps working on a plain Odoo Expenses install.

## Local configuration prerequisites

On a database where these are unset, **company-paid** expenditure can be entered
and submitted but cannot be approved/posted; the native error explains the
missing account:

- an active outbound payment method on a bank/cash journal, with
  `payment_account_id` set, or a company `expense_outstanding_account_id`;
- a company `expense_journal_id` (otherwise native falls back to the first
  purchase journal, if any).

This addon never creates or changes that accounting configuration. Local
`odoo18_dev` currently has no expense journal, no outstanding account and no
payment account on its two outbound methods, so company-paid posting is blocked
there until an accountant configures it. Employee-paid reimbursement works with
the native journal/account fallbacks.

## Tests

`tests/test_expense_simple.py` runs on an isolated `odoo18_test_*` database:

```bash
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf \
  -d odoo18_test_expense_simple -i grandora_expense_simple --without-demo=all --stop-after-init \
  --http-port=8071 --db-filter='.*'
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf \
  -d odoo18_test_expense_simple -u grandora_expense_simple --test-enable --stop-after-init \
  --http-port=8071 --db-filter='.*'
```

`--http-port` only avoids the local live server on 8069. Do not run
`--test-enable` or upgrades against `odoo18_dev`.

## Known limits

- One report per expenditure is created by the Grandora form path; native
  multi-expense reports and the native report screens are unchanged and still
  work.
- Multi-record `Approve & Post` returns the first duplicate wizard and stops;
  the form button is single-record.
- Reusing an approved-but-unposted report requires the user to press
  `Approve & Post` again after the duplicate wizard or the blocking error is
  resolved.
- `grandora_expense_count` is a live count, not a stored total, and is not a
  reporting figure.
