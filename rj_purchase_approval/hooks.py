import logging

from markupsafe import Markup

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Take over the native double validation.

    1. For each company using it, create an equivalent rule (same threshold on
       the total amount, approved by a purchase administrator), then switch the
       native setting off.
    2. Confirmed orders are recorded as approved as they are now, so that a later
       increase is measured from their current amount.
    3. Orders waiting for the native approval enter the new circuit; when that is
       impossible they are set back to draft with a note, never left blocked.
    """
    manager_group = env.ref("purchase.group_purchase_manager")
    for company in env["res.company"].search([]):
        if company.po_double_validation != "two_step":
            continue
        env["purchase.approval.rule"].create({
            "name": env._("Purchase administrator approval (from the native setting)"),
            "company_id": company.id,
            "currency_id": company.currency_id.id,
            "amount_min": company.po_double_validation_amount,
            "step_ids": [(0, 0, {
                "name": env._("Purchase administrator"),
                "approver_type": "group",
                "group_id": manager_group.id,
                "min_approvals": 1,
            })],
        })
        company.write({
            "po_approval_amount_basis": "total",
            "po_double_validation": "one_step",
            "po_approval_migrated": True,
        })

    Order = env["purchase.order"].with_context(purchase_approval_no_check=True)
    confirmed = Order.search([("state", "=", "purchase")])
    if confirmed:
        confirmed._approval_take_snapshot()
        confirmed._approval_write({"approval_state": "approved"})

    for order in Order.search([("state", "=", "to approve")]):
        rule = order._approval_get_rule()
        if not rule:
            order._approval_write({"approval_state": "not_required"})
            order.button_approve()
            continue
        try:
            with env.cr.savepoint():
                order._approval_build_reviews(rule, "order")
                order._approval_write({"approval_state": "pending"})
                order._approval_advance()
        except UserError as error:
            _logger.warning("Approval circuit not started for %s: %s", order.name, error)
            order.button_draft()
            order._approval_message(Markup("<p>%s</p>") % env._(
                "This order was waiting for the native approval. The new approval circuit could not "
                "start (%s): confirm the order again once the rule is fixed.", error.args[0]
            ), notify_buyer=True)


def uninstall_hook(env):
    """Switch the native double validation on again where the module replaced it."""
    for company in env["res.company"].search([("po_approval_migrated", "=", True)]):
        rule = env["purchase.approval.rule"].with_context(active_test=False).search(
            [("company_id", "=", company.id)], order="id", limit=1
        )
        company.write({
            "po_double_validation": "two_step",
            "po_double_validation_amount": rule.amount_min if rule else company.po_double_validation_amount,
        })
