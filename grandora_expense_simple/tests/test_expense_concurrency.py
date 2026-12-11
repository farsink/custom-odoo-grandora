import threading
import traceback
import unittest
import uuid

from odoo import SUPERUSER_ID, api
from odoo.modules.registry import DummyRLock, Registry
from odoo.service.model import retrying
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, get_db_name, new_test_user


class _temporary_dummy_registry_lock:
    """Let worker threads build environments while the test server runs.

    The Odoo test server holds ``Registry._lock`` for the whole run, so any
    thread creating an ``Environment`` (which resolves the registry) would
    block. Core does the same swap in ``Registry.enter_test_mode``. The
    registry is already loaded, so lookups hit the cache instead of building
    a registry.
    """

    def __enter__(self):
        self.saved = Registry._lock
        Registry._lock = DummyRLock()

    def __exit__(self, exc_type, exc_value, tb):
        Registry._lock = self.saved


@tagged("post_install", "-at_install")
class TestGrandoraExpenseConcurrency(TransactionCase):
    """Real two-connection check of the submit and post buttons.

    The test cursor of a TransactionCase is rolled back, so committed fixtures
    are created through independent cursors: two worker threads must see them.
    This only runs on an isolated ``odoo18_test_*`` database; the fixtures it
    commits (one draft/posted expenditure set per run, with unique logins) are
    disposable test data, never live data.

    Workers reuse ``self.registry`` instead of instantiating ``Registry`` in
    the thread: the test server holds ``Registry._lock`` for the whole run.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not get_db_name().startswith("odoo18_test_"):
            raise unittest.SkipTest(
                "Two-connection expenditure concurrency runs only on an odoo18_test_* database."
            )

    def _commit(self, function):
        with self.registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {"tracking_disable": True, "mail_create_nolog": True})
            result = function(env)
            cr.commit()
        return result

    def _committed_expense(self, approver=False):
        """Create a committed employee, expense and (for posting) approver."""
        suffix = uuid.uuid4().hex[:10]

        def build(env):
            company = env.company
            product = env.ref("grandora_expense_simple.expense_product_exp001_fuel")
            employee_user = new_test_user(
                env, login=f"gr_conc_emp_{suffix}", groups="base.group_user", company_id=company.id,
            )
            employee = env["hr.employee"].create({
                "name": f"Concurrency Employee {suffix}",
                "user_id": employee_user.id,
                "company_id": company.id,
            })
            expense = env["hr.expense"].create({
                "name": f"Concurrency expenditure {suffix}",
                "employee_id": employee.id,
                "product_id": product.id,
                "total_amount_currency": 23.45,
                "payment_mode": "own_account",
            })
            approver_user_id = False
            if approver:
                approver_user = new_test_user(
                    env,
                    login=f"gr_conc_appr_{suffix}",
                    groups="base.group_user,account.group_account_invoice,hr_expense.group_hr_expense_user",
                    company_id=company.id,
                )
                approver_user_id = approver_user.id
            return employee_user.id, approver_user_id, expense.id

        return self._commit(build)

    def _run_concurrently(self, calls):
        """Run (user_id, expense_id, method_name) calls on independent cursors."""
        barrier = threading.Barrier(len(calls))
        results = [None] * len(calls)
        registry = self.registry

        def worker(index, user_id, expense_id, method_name):
            def target():
                try:
                    with registry.cursor() as cr:
                        env = api.Environment(cr, user_id, {})

                        def attempt():
                            call_env = api.Environment(cr, user_id, {})
                            expense = call_env["hr.expense"].browse(expense_id).with_user(user_id)
                            return getattr(expense, method_name)()

                        barrier.wait(timeout=30)
                        results[index] = {"value": retrying(attempt, env)}
                        cr.commit()
                except BaseException as exc:  # noqa: BLE001 - surfaced in the test below
                    results[index] = {"error": exc, "traceback": traceback.format_exc()}

            return threading.Thread(target=target, daemon=True)

        threads = [worker(index, *call) for index, call in enumerate(calls)]
        with _temporary_dummy_registry_lock():
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=120)
            alive = any(thread.is_alive() for thread in threads)
        self.assertFalse(alive, "concurrency worker timed out")
        for result in results:
            if "error" in result:
                self.fail(f"concurrency worker failed: {result['error']}\n{result['traceback']}")
        return results

    def _read(self, expense_id):
        def build(env):
            expense = env["hr.expense"].browse(expense_id)
            sheets = env["hr.expense.sheet"].search([("expense_line_ids", "in", expense_id)])
            return {
                "state": expense.state,
                "sheet_state": sheets.state,
                "sheet_count": len(sheets),
                "move_count": len(sheets.account_move_ids),
                "move_states": set(sheets.account_move_ids.mapped("state")),
            }

        return self._commit(build)

    def test_two_connections_submit_the_same_expenditure(self):
        employee_user_id, _approver_user_id, expense_id = self._committed_expense()
        self._run_concurrently([
            (employee_user_id, expense_id, "grandora_save_and_submit"),
            (employee_user_id, expense_id, "grandora_save_and_submit"),
        ])
        committed = self._read(expense_id)
        self.assertEqual(committed["state"], "submitted")
        self.assertEqual(committed["sheet_count"], 1)
        self.assertEqual(committed["sheet_state"], "submit")

    def test_two_connections_post_the_same_expenditure(self):
        employee_user_id, approver_user_id, expense_id = self._committed_expense(approver=True)
        self.assertTrue(approver_user_id)
        # Commit the submitted report first, then race the two posting callers.
        self._run_concurrently([(employee_user_id, expense_id, "grandora_save_and_submit")])
        self._run_concurrently([
            (approver_user_id, expense_id, "grandora_approve_and_post"),
            (approver_user_id, expense_id, "grandora_approve_and_post"),
        ])
        committed = self._read(expense_id)
        self.assertEqual(committed["sheet_state"], "post")
        self.assertEqual(committed["move_count"], 1)
        self.assertEqual(committed["move_states"], {"posted"})
