# Security policy

## Supported versions

| Version | Odoo | Supported |
|---|---|---|
| 19.0.1.x | 19.0 | Yes |

## Scope

This module decides who may confirm a purchase order. In scope, for example:

- confirming an order, or a change of a confirmed order, without the approvals its rule requires;
- approving an order you authored, bought or submitted;
- using, guessing or reading another approver's email link;
- reading approval data, or writing approval fields, beyond what your access rights allow.

Known and accepted behaviour, not considered a vulnerability:

- the Approve link of the email approves on a single click (GET request); anyone who receives or forwards
  the email, or a mail filter that opens links, can use it. Links are single-use and expire
  (7 days by default, configurable);
- users who can write the native `state` field of a purchase order through the API can bypass any approval
  module; restrict that access with Odoo's own rights.

Vulnerabilities in Odoo itself should be reported to Odoo S.A., not here.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private vulnerability reporting instead: open the
repository's **Security** tab, then **Report a vulnerability**.

Include the steps to reproduce, the module version (`__manifest__.py`) and the Odoo version and edition.
You should get a first answer within a week.
