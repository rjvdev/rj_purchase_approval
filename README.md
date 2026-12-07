# Purchase Approval for Odoo 19

Free (MIT) multi-level approval of purchase orders for Odoo 19, Community and Enterprise.
It replaces the native double validation (one threshold, two levels) with rules, approval steps,
signing limits and approval by email.

| Module | Role |
|---|---|
| `rj_purchase_approval` | The approval engine. Depends on `purchase` and `hr`. |
| `rj_purchase_approval_stock` | Blocks receipts while a change waits for approval. Installed automatically with Inventory (`purchase_stock`). |

## What it does

**When to approve: rules.** Purchase > Configuration > Approvals > Approval Rules. Rules are checked by
priority; the first matching rule applies. Simple mode: an amount range. Advanced mode (Purchase settings):
buyer departments, product categories, vendors, new vendors, analytic accounts, goods / services /
investments, and a free expert condition. Each rule shows a plain-language summary, for example
"If the untaxed amount reaches 5,000,000 Ar and the department is Logistics, the buyer's manager approves,
then Finance Director approves."

**Who approves: steps.** Specific users, members of a group, the buyer's manager, the manager of the
buyer's department, the first manager whose signing limit covers the amount, or external approvers
without an Odoo account (by email). Options: number of approvals required (for example 2 of 3, or all),
run with the previous step, skip an approver who already approved.

**Signing limits.** Per employee or job position, per currency: "purchase without approval up to" and
"can approve up to". A limit on the employee replaces the one of their job position.

**How to approve.**
- In Odoo: Approve, Refuse, Send Back for Correction on the order; Purchase > Orders > To Approve;
  batch approval from the list.
- An activity for each approver who has access to Purchase.
- An email with Approve and Refuse buttons. Approve records the decision in one click. Refuse opens a
  page to choose the reason or send the order back for correction. Links are single-use, expire
  (7 days by default) and work without an Odoo session.

**Control.**
- The author, the buyer and the person who submits an order never approve it, purchase administrators
  included. Without approval, an order passes only if both the buyer and the submitter have a purchase
  limit that covers it.
- Approval fields cannot be written through the API; an approval only holds for the order as approved
  (any change of amount, lines, vendor, buyer, analytic, company or date restarts the circuit).
- A refusal needs a reason (configurable list); a request for correction needs a comment.
- An order modified during its approval starts the circuit again.
- A confirmed order stays confirmed. Decreases and increases within a tolerance (5 % of the last approved
  amount by default) need no approval. Beyond it, or with a new product or another vendor, the change must
  be approved and bills (and receipts, with Inventory) are blocked until then.
- Full history on the order and in Purchase > Reporting > Approval History: approver, decision, channel,
  comment, reason, delay, IP address for email links.

**Settings** (Purchase > Settings > Approvals, per company): enable, amount basis (untaxed or total),
exemption threshold, approval by email and link validity, confirmation after the last approval, cancel
refused orders, change tolerance, advanced rules.

On installation, a company using the native double validation gets an equivalent rule (same threshold on
the total, approved by a purchase administrator), and the native setting is switched off; it is switched on
again on uninstallation. Orders waiting for the native approval enter the new circuit (or go back to draft
with a note if no approver can be found), and confirmed orders are recorded as approved as they are.

## Known limits of version 1

- Internal approvers without access to Purchase cannot open the order in Odoo: they approve from the email.
- An email link can be used by anyone who receives the email (forwarded email, mail filter that opens
  links). Links are single-use and expire.
- Not in version 1: delegation and escalation, reminders, simulator, ready-made rule templates, dashboard,
  PDF audit report, budget and blanket order criteria, vendor bills and expenses.

## Development

Tested with the [odoo-multiverse](https://github.com/rjvdev/odoo-multiverse) lab:

```bash
odoomv link 19 rj_purchase_approval
odoomv link 19 rj_purchase_approval_stock
odoomv test 19 rj_purchase_approval
odoomv test 19 rj_purchase_approval_stock
```

The second command runs the whole suite again with Inventory installed. The CI does the same on every pull request.

## License

MIT, see [LICENSE](LICENSE). Security issues: see [SECURITY.md](SECURITY.md).

Specification and design (French): `docs/cahier-des-charges.md`, `docs/benchmark.md`, `docs/conception.md`.
