"""Run the tests of rj_purchase_approval again with Inventory installed:
confirming an order creates receipts, and changing it updates them."""

from odoo.tests import tagged

from odoo.addons.rj_purchase_approval.tests import test_changes, test_circuit, test_email_link, test_rules


@tagged("post_install", "-at_install")
class TestRulesWithStock(test_rules.TestRules):
    allow_inherited_tests_method = True


@tagged("post_install", "-at_install")
class TestCircuitWithStock(test_circuit.TestCircuit):
    allow_inherited_tests_method = True


@tagged("post_install", "-at_install")
class TestChangesWithStock(test_changes.TestChangesAfterConfirmation):
    allow_inherited_tests_method = True


@tagged("post_install", "-at_install")
class TestEmailLinkWithStock(test_email_link.TestEmailLink):
    allow_inherited_tests_method = True
