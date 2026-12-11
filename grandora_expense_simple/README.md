# Grandora Simple Expenditure

Minimal Grandora "Expenditure" entry over the native Odoo 18 Expenses app
(`hr_expense`). Everything still runs through native expense reports, native
accounting entries, native payment registration, native approval rules and
native record rules. This addon only adds a shorter entry form, one payment
method bridge, optional internal links, derived display status, simplified
menus and default F&B categories.

Version: `18.0.1.0.1` (`__manifest__.py` is the source of truth).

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
- Derived display status (`Draft` / `Pending Review` / `Pending Posting` /
  `Posted` / `Refused`) from native expenditure, report and journal-entry
  states, shown instead of the native status bar and list status column.
- Optional internal links to a purchase order, a related sale order and a
  customer invoice, plus permission-aware smart buttons on purchase and sale
  orders.
- Twelve default F&B expenditure categories (`EXP001` … `EXP012`).

Explicitly not in this version: KPI cards, combined order costs, Business
Overview entries, unified vendor-bill reporting, employee/user provisioning,
landed-cost allocations, customer reinvoicing from expenditure, and any custom
reporting model or aggregate. Vendor bills are not converted into expenditures
and this addon does not claim that native duplicate detection compares bills:
it compares expenses only (`hr.expense`).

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
| `grandora_related_invoice_id` | M2O `account.move` | stored, company-checked, customer invoices only (server-side constraint and domain) | optional internal reference |
| `grandora_can_approve_post` | Boolean | non-stored computed, UI helper only | `Approve & Post` button visibility |
| `grandora_display_state` | Selection `draft`/`pending_review`/`pending_posting`/`posted`/`refused` | stored computed, read-only, derived | form badge and list "Status" column; "Posted (actual)" / "Not Posted" search filters |
| `grandora_posted_date` | Date | stored computed, read-only (minimum posted journal-entry date) | "Posted Accounting Date" filter and "Posted Month" grouping |

`grandora_display_state` derivation:

- `refused` → `Refused` (native refusal state);
- `draft` / `reported` → `Draft` (no submitted report);
- `submitted` → `Pending Review` (report waiting for native approval);
- `approved` / `done` with at least one **posted** journal entry → `Posted`;
- `approved` / `done` without a posted entry (no entries, or draft entries
  after native approval) → `Pending Posting`.

The field is never writable and never replaces the native state machine: it is
recomputed from native states, so approvals, refusals, resets/reversals and
payments keep their native paths. An expenditure with draft entries never
shows `Posted`; a posted-but-unpaid expenditure shows `Posted` (accounting
state), while reimbursement stays in the separate native
`hr.expense.sheet.payment_state` / `amount_residual` and the "Paid By" native
`payment_mode`. No paid/reimbursed label is derived from posting.

`grandora_related_sale_order_id` is **not** `sale_expense`'s
`hr.expense.sale_order_id` ("Customer to Reinvoice"). The native reinvoice
field is hidden in the simplified form for every role and is never written by
this addon; `Save & Submit` / `Approve & Post` reject an expenditure that still
carries a native reinvoice link instead of silently clearing it or adding sale
order lines.

### `hr.expense.sheet` (inherited)

No new fields. Adds the private `_grandora_lock_sheet()` report row-lock helper
used by `Approve & Post`.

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

The native expense form is inherited, not replaced. Routine entry keeps:
title/description, Category, the native Amount fields (native quantity and unit
price workflow for categories with a non-zero cost, native total otherwise),
Expense Date, Paid By, the applicable **Payment Method** for company-paid
expenditure, receipts/attachments (`attach_document` widgets and preview) and
the automatic native defaults (company, currency, date, employee for the
current user; recorded-for `employee_id` stays available to approvers exactly
as native). Taxes stay computed from the native category defaults.

Everything optional or technical lives in one native notebook page,
**Additional details**:

- Vendor (company-paid only), internal notes (`description`), taxes
  (`tax_ids` / tax amount);
- Purchase Order, Related Sale Order and Related Customer Invoice links;
- `account_id` and analytic distribution for the native accounting/analytic
  groups only.

These fields are the native fields, hidden in the main layout and re-declared
inside the page. They stay locked once a report exists, exactly as native.
Native `accounting_date` stays where native puts it (visible after approval,
for accounting roles).

Simplified-form rules:

- The native status bar is hidden; `grandora_display_state` is displayed
  instead.
- Both native `Create Report` buttons (with/without a receipt) are hidden;
  `Save & Submit` replaces them. The per-role merged-view test checks both.
- `View Report` and `Split Expense` are troubleshooting controls restricted to
  expense approvers and accounting invoice users; they are not part of the
  ordinary employee flow.
- "Customer to Reinvoice" (`sale_expense.sale_order_id`) is hidden for every
  role. The internal `grandora_related_sale_order_id` link never creates sale
  order lines.
- The optional link selectors are gated by the native target groups
  (`purchase.group_purchase_user`, `sales_team.group_sale_salesman` /
  `account.group_account_manager`, `account.group_account_invoice` /
  `account.group_account_readonly`), so an employee without access to
  purchase/sale/invoice does not get a selector that cannot open.
- Hidden buttons and fields are a UI convenience, never a security boundary:
  every action re-checks access on the server.

### Save & Submit (`hr.expense.grandora_save_and_submit`)

1. Checks native read access, then locks the expense rows (`SELECT … FOR
   UPDATE`, ordered by id) and invalidates cached state, so a request
   re-reads committed state.
2. Ignores an expenditure that is already submitted/approved/posted
   (idempotent, no write attempted), refuses to resubmit a refused one.
   Native write access is checked for the records that still need work.
3. Validates server-side: category present and expenseable, non-zero company
   amount, customer-invoice-only link, no native customer-reinvoice link and,
   for company-paid expenses, an eligible configured outbound payment method
   plus alignment with the payment method of an existing draft report.
4. Creates the native report through native
   `_get_default_expense_sheet_values()` when none exists, reuses the existing
   draft report otherwise, then calls native `action_submit_sheet()`.
5. Returns `False` so the form reloads instead of navigating to the report.

Odoo's default `REPEATABLE READ` isolation makes concurrent writers of the same
rows raise serialization failures; like the RPC layer, callers are expected to
retry through `odoo.service.model.retrying` (this is exactly what the
two-connection test below does). With those native retries, concurrent
requests produce at most one report and one set of journal entries per
expenditure.

### Approve & Post (`hr.expense.grandora_approve_and_post`)

1. Requires native read access, the native expense approver group
   (`hr_expense.group_hr_expense_team_approver`) and Accounting Invoice rights
   (`account.group_account_invoice`) for posting; otherwise raises `AccessError`.
   Native write access is checked for the records that still need work. No
   `sudo()` is used.
2. Locks and re-reads the expenditure and its report; already posted/paid
   reports are ignored (idempotent).
3. Rejects an already populated native customer-reinvoice link and a report
   payment method that differs from the selected company payment method; both
   are explicit errors, no data is changed.
4. For a submitted report, calls native `action_approve_expense_sheets()` with
   the native `validate_analytic` context. If native duplicate detection returns
   the `hr.expense.approve.duplicate` wizard, the action returns it and stops:
   no approval, no draft entries, no posting. The wizard's own decision keeps
   native behaviour (approve without posting), so a later `Approve & Post`
   retries posting — the approved-unposted path is supported.
5. For an approved report with draft entries, calls native
   `action_sheet_move_post()` (employee-paid bills or company-paid payments).
6. Native self-approval rules, analytic validation, journal/account checks, lock
   dates and all other native validation are untouched: they run and can block
   or reschedule the action. With a native lock date covering the document
   date, native posting moves the accounting date out of the locked period
   (native Odoo 18 behaviour); the document/invoice date is unchanged.

### Reporting semantics

- Native date/category/employee/payment filters and native groupings are used;
  no new aggregates are created.
- The list shows `Added by` (`create_uid`) and the derived status, and hides the
  duplicate native status column.
- "Posted (actual)" filters `grandora_display_state = posted`, i.e. it can only
  match expenditures with a posted journal entry. "Not Posted" covers the
  pending/draft side. "Posted Accounting Date" / "Posted Month" use
  `grandora_posted_date`, the posted journal-entry date — for actuals, the date
  definition is the posted accounting date, not the receipt date.
- Reimbursement outstanding is the native payable residual
  (`hr.expense.sheet.amount_residual` / the vendor bill), never the original
  expenditure amount.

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
- Its **Expenditures** entry (native `menu_hr_expense_my_expenses`) opens
  `grandora_expense_action` for every internal user:
  `hr.expense`, `view_mode = list,form,pivot,graph`, native analysis list view,
  native search view and no default search filter. Finance sees every
  expenditure; an employee naturally sees only their own through native record
  rules.
- The native **My Expenses** submenu and **My Reports** submenu are disabled
  (`active = False`): report creation and report browsing are not part of the
  simplified employee flow. Native administrative report actions remain
  available to authorized users through the native **Expense Reports** menu.
- Native **Reporting** stays restricted to its native expense approver group;
  native **Configuration** is restricted to
  `hr_expense.group_hr_expense_manager`. No group is created or granted to
  ordinary users.
- `purchase.order` and `sale.order` forms get an `Expenditure` smart button
  opening `grandora_expense_action_from_purchase` /
  `grandora_expense_action_from_sale`: a native `hr.expense` list filtered on
  the order, with the link pre-filled for a new record
  (`default_grandora_purchase_order_id` / `default_grandora_related_sale_order_id`).

## Dependencies and cross-addon links

**Depends on:** `hr_expense`, `purchase`, `sale`, `sale_expense`.
`sale_expense` is a standard Odoo module used only to hide its native
"Customer to Reinvoice" field and to reject a populated native reinvoice link;
no reinvoicing logic is added.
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

30 automated test methods (34 test executions in the Odoo test stats), all on
isolated `odoo18_test_*` databases. They cover entry, category data, save &
submit / approve & post, access control, optional-link validation and Form
saves with blank optional links, payment method alignment, reinvoice
rejection, link access, order counts, lock dates, native reset/reversal, the
derived status transitions, posted-date actual filters, rendered form/list/
search semantics, role-based menus and the two-connection concurrency check.

Plain addon database (no Grandora chain):

```bash
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf \
  -d odoo18_test_expense_simple -i sale_expense --stop-after-init \
  --http-port=8071 --db-filter='.*'
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf \
  -d odoo18_test_expense_simple -u grandora_expense_simple --test-enable \
  --test-tags /grandora_expense_simple --stop-after-init \
  --http-port=8071 --db-filter='.*'
```

Grandora regression database (Grandora chain + `sale_expense` already present):

```bash
./odoo/venv/bin/python ./odoo/odoo-bin -c ./odoo.conf \
  -d odoo18_test_expense_regression -u grandora_expense_simple --test-enable \
  --test-tags /grandora_expense_simple --stop-after-init \
  --http-port=8071 --db-filter='.*'
```

`--http-port` only avoids the local live server on 8069. Do not run
`--test-enable` or upgrades against `odoo18_dev`.

### Real concurrency check

`tests/test_expense_concurrency.py` is a two-connection check, not a SQL mock:

- it runs only when the database name starts with `odoo18_test_` (otherwise it
  is skipped), and commits its own fixtures (unique employee user, one
  company/employee/category expense) through independent cursors so the
  worker threads can see them. These fixtures stay in the disposable test
  database; nothing is ever committed to `odoo18_dev`;
- two threads with independent cursors/environments call
  `grandora_save_and_submit` on the same draft expenditure and, in the second
  test, `grandora_approve_and_post` on the same submitted report;
- each caller retries through native `odoo.service.model.retrying`, like the
  RPC layer; the committed results are read back in a fresh cursor and must be
  exactly one report, one set of journal entries, all posted;
- exceptions and timeouts are propagated and fail the test (no silent passes).

Worker threads temporarily get a dummy `Registry._lock`, exactly like the core
`Registry.enter_test_mode` used by HTTP tests, because the test server holds
that lock while it runs. The registry is already loaded, so no second registry
is created. The logs of a passing run show the real
`could not serialize access due to concurrent update` retries.

Limit: this is an Odoo test-server check, not a load test. It does not claim
throughput numbers.

## Known limits

- One report per expenditure is created by the Grandora form path; native
  multi-expense reports and the native report screens are unchanged and still
  work.
- The derived display status is read-only and recomputed; it does not replace
  or lock the native state machine.
- Multi-record `Approve & Post` returns the first duplicate wizard and stops;
  the form button is single-record.
- Reusing an approved-but-unposted report requires the user to press
  `Approve & Post` again after the duplicate wizard or the blocking error is
  resolved.
- An expenditure that still has a native "Customer to Reinvoice" link is
  rejected by both buttons; this is intentional, not a bug.
- `grandora_expense_count` is a live count, not a stored total, and is not a
  reporting figure.
