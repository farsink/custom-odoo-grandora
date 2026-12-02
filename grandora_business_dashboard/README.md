# Grandora Business Dashboard

## Purpose
Executive business overview in Odoo’s existing **Dashboards** application and the main administrator’s default backend screen. The dashboard provides selectable Today, This Week, This Month, and This Year sales periods alongside a clearly labelled current inventory-health snapshot.

## Models
| Model | Type | File |
|---|---|---|
| `grandora.business.dashboard` | Abstract service | `models/business_dashboard.py` |

## Fields added
None. This addon does not add persistent or inherited Odoo fields.

## Configured existing fields

| Model | Existing field | Configuration | Consumer |
|---|---|---|---|
| `res.users` (`base.user_admin` only) | `action_id` (Many2one → `ir.actions.actions`) | Set to `action_grandora_business_dashboard` on install/upgrade | Odoo's native backend home-action fallback |

Other users’ home actions are unchanged. Explicit action URLs and normal app navigation still use Odoo's native routing; no redirect controller or custom startup JavaScript is added. The administrator home action is reapplied on module upgrades.

## App launcher and production deployment

The optional `muk_auto_app_switcher` addon forces the launcher open after the first backend action, even when a home action is configured. **Uninstall that addon once** in each environment where the dashboard should be the initial screen. It has no installed dependents in the inspected local environment and contributes only the auto-open asset patch; verify dependents before uninstalling elsewhere. Do not edit MuK theme files. The normal app launcher and other MuK theme modules remain available for manual navigation.

For a later production rollout (not performed by this local change):

1. Take a database/filestore backup and record the administrator's previous Home Action and the auto-switcher's installed state.
2. Follow `docs/client-addon-updates.md` in the project root: deploy a tested, pinned addon Git tag. Prefer a focused dashboard-only release on the production code baseline. If the release also contains newer local inventory/statement/purchase/sales changes, upgrade all of those changed addons as well; do not load newer Python code against their older production schema. Do not transfer this local development database or its neutralized configuration.
3. Uninstall **MuK Auto App Switcher** (`muk_auto_app_switcher`) from Apps if installed, after verifying no installed dependents. This is a separate, explicit deployment step; upgrading the dashboard alone does not uninstall it.
4. Stop production Odoo and upgrade only this addon with the deployed code:

   ```powershell
   cd C:\odoo-project\transfer-package
   docker compose stop odoo
   docker compose run --rm odoo -d odoo18_dev -u grandora_business_dashboard --stop-after-init
   docker compose up -d odoo
   ```

5. Log out/in or open a fresh `/odoo` tab as the main administrator. Business Overview should appear without the launcher overlay; the launcher button should still open apps manually. Other users retain their current home settings.

Rollback requires restoring the previous administrator Home Action in user preferences and reinstalling `muk_auto_app_switcher` if it was previously installed, together with the prior addon release. Code rollback alone does not revert a stored user preference.

## Dashboard metrics
- **Sales total**, **invoice count**, and **average invoice value**: posted customer invoices (`out_invoice`) in the selected `invoice_date` period. Credit notes are excluded.
- **Inventory value**, **low-stock items**, and **batches expiring in 30 days**: current active-company values from `grandora.onhand.batch.dashboard`.

All internal users can view these aggregate KPIs, including inventory value. The endpoint returns no line-level records; normal Odoo access controls still govern drill-downs.

## Cross-addon links
- Depends on `grandora_onhand_batch_dashboard` and reuses its active-company batch valuation, low-stock, expiry, product, lot, and quantity semantics.
- Inventory's audited unit-label correction preserves quantities, costs and valuation; executive aggregate semantics remain unchanged. The source of truth remains `grandora_inventory_product_features` through the on-hand dashboard.
- Depends on Odoo `spreadsheet_dashboard` only to make Business Overview the default action of the existing Dashboards app. The native Dashboards submenu remains available.

## Verification

`tests/test_business_dashboard.py` checks the administrator home action in addition to dashboard data, periods, company scope and portal access. Deployment verification must also confirm `muk_auto_app_switcher` is uninstalled and test a fresh backend load; the optional launcher's state is not an addon dependency.

## Downstream dependents
None.
