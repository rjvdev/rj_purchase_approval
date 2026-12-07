# Benchmark – Validation des achats dans les ERP

Objectif : analyser comment Odoo (natif, Enterprise, OCA), SAP S/4HANA, Microsoft Dynamics 365 et Sage X3 gèrent la validation des achats, afin de concevoir un module Odoo 19 gratuit et open source de validation des achats.

## 1. Contexte et problématique

Dans beaucoup d'entreprises, notamment à Madagascar et dans les pays en développement, un achat doit être validé par un ou plusieurs tiers avant d'être confirmé : chef de service, direction financière, direction générale, parfois le conseil d'administration. Le contrôle des dépenses et la séparation des tâches y sont des exigences fortes, souvent imposées par les bailleurs, les auditeurs ou la gouvernance interne.

Or Odoo natif ne propose qu'une seule règle basée sur un montant. Résultat : chaque intégrateur développe ou installe des modules spécifiques (4 ou 5 niveaux de validation, activités, champs d'état personnalisés), ce qui fragmente l'écosystème et complique les montées de version.

## 2. Odoo 19 natif

**Fonctionnement :** dans les paramètres Achats, l'option « Approbation des commandes » active une double validation. Au-delà d'un montant minimum défini au niveau de la société, la commande passe à l'état « À approuver » et doit être confirmée par un utilisateur du groupe Administrateur Achats. Techniquement, cela repose sur les champs `po_double_validation` et `po_double_validation_amount` de la société.

**Points forts :** simple, intégré, sans module tiers.

**Limites :**

- un seul seuil et deux niveaux au maximum ;
- aucun critère autre que le montant (département, catégorie de produit, fournisseur, projet, compte analytique) ;
- l'approbateur est un groupe, pas une personne ni une hiérarchie ;
- pas de limite de signature individuelle ;
- pas de motif de refus structuré ni de renvoi en correction ;
- pas de délégation en cas d'absence.

## 3. Odoo Enterprise

**Studio – règles d'approbation :** Studio permet d'ajouter des règles d'approbation sur un bouton (par exemple « Confirmer la commande »), avec des conditions sur un domaine et un ou plusieurs approbateurs ou groupes.

**Application Approvals :** elle gère des demandes en amont (demande d'achat, dépense, etc.) avec plusieurs approbateurs, un minimum d'approbations requises et la génération d'une demande de prix.

**Limites :** nécessite une licence Enterprise et Studio ; paramétrage au cas par cas, peu portable entre bases ; pas de vraie notion de limites de signature par personne ni de hiérarchie dynamique.

## 4. OCA – tier-validation

**Modules :** `base_tier_validation` (moteur générique, auteur ForgeFlow) et `purchase_tier_validation` (application aux commandes d'achat). Pour Odoo 19, ces modules ont été déplacés du dépôt OCA/purchase-workflow vers le dépôt dédié OCA/tier-validation, où `purchase_tier_validation` est disponible en version 19.0. D'autres extensions y sont migrées ou en cours : `purchase_requisition_tier_validation`, `purchase_stock_tier_validation`.

**Fonctionnement :** on définit des « tiers » (niveaux) par modèle, chacun avec un domaine de conditions (Python ou domaine Odoo), un type d'approbateur (utilisateur, groupe, champ dynamique comme le responsable), une séquence et une option d'approbation séquentielle. Les documents affichent l'état de validation, les commentaires et l'historique.

**Points forts :** gratuit, générique, très flexible, éprouvé.

**Limites :** configuration technique (domaines, Python) peu accessible aux utilisateurs métier ; pas de notion native de limites de signature par personne ; ergonomie perfectible ; étendre le moteur à un nouveau modèle demande du développement.

## 5. Modules payants de l'Odoo Apps Store

Pour Odoo 19, l'Apps Store compte déjà plusieurs modules de validation multi-niveaux, chacun avec sa propre logique :

- [Purchase Approval Matrix](https://apps.odoo.com/apps/modules/19.0/purchase_approval_matrix) : matrice de validation multi-niveaux sur les commandes.
- [Role-Based Multi-Level Purchase Order Approval](https://apps.odoo.com/apps/modules/19.0/purchase_approval_kanak) : catégories et règles d'approbation calquées sur la hiérarchie.
- [sh\_purchase\_dynamic\_approval](https://apps.odoo.com/apps/modules/19.0/sh_purchase_dynamic_approval) : approbations dynamiques à plusieurs niveaux sur demandes de prix et commandes.
- [fk\_purchase\_order\_approvals](https://apps.odoo.com/apps/modules/19.0/fk_purchase_order_approvals) : confirmation réservée à des groupes d'approbation autorisés.
- [eq\_dynamic\_po\_approval](https://apps.odoo.com/apps/modules/15.0/eq_dynamic_po_approval) : licence OPL-1, maintenu de la version 11 à la 19.
- Sur GitHub, [procurement\_approval](https://github.com/TanvirAhmedCSE/procurement_approval) combine validation multi-niveaux, contrôle budgétaire par département ou projet, notation fournisseur et rapprochement à trois voies.

Ces modules prouvent l'ampleur du besoin, mais chacun réinvente sa logique, sans standard commun ni garantie de maintenance.

## 6. SAP S/4HANA

**Release strategy classique :** stratégie de libération basée sur la classification. Des caractéristiques (montant, usine, groupe d'acheteurs, type de document) déterminent un groupe et une stratégie, avec des codes de libération séquentiels.

**Flexible Workflow :** solution recommandée dans S/4HANA. Le workflow est basé sur des scénarios, avec plusieurs conditions de démarrage possibles. Il propose une libération automatique, à une étape ou multi-étapes, et une étape « à retravailler » permettant au manager de renvoyer la commande en correction. Les approbateurs traitent depuis l'application My Inbox.

**Points à retenir :** conditions multicritères, étapes ordonnées, renvoi en correction, libération automatique sous seuil.

## 7. Microsoft Dynamics 365 Supply Chain Management

**Workflows configurables :** l'administrateur dessine des workflows avec étapes, conditions et escalades. Microsoft documente le besoin de faire approuver les demandes et commandes par un autre utilisateur que leur auteur.

**Limites de signature (signing limits) :** une limite d'approbation est le montant maximum qu'un employé est autorisé à approuver pour un type de document. Elle peut être définie par poste ou par niveau de rémunération, puis combinée à la hiérarchie managériale : le workflow remonte la hiérarchie jusqu'à trouver une personne dont la limite couvre le montant.

**Points à retenir :** limites de signature par personne ou poste, remontée hiérarchique automatique, séparation des tâches.

## 8. Sage X3

**Gestion des signatures :** paramétrable au niveau des demandes d'achat et des commandes. Chaque signataire a un plafond (par exemple jusqu'à 5 000 $ pour l'un, 10 000 $ pour l'autre). Le statut de signature est « Non », « Partiellement » ou « Totalement ».

**Circuit :** les signatures s'enchaînent, la réponse à un événement déclenchant le suivant. Un paramètre permet de clôturer la commande si la signature est refusée. Retour terrain : si une commande signée est modifiée, elle repart en début de circuit.

**Points à retenir :** plafonds par signataire, statut de signature partiel, réinitialisation du circuit après modification.

## Autres solutions du marché

**Oracle NetSuite :** chaque fiche employé porte une limite d'achat, montant achetable sans approbation, et une limite d'approbation. L'approbateur doit avoir une limite au moins égale au montant de la demande. SuiteFlow permet ensuite des circuits multi-niveaux conditionnels, par filiale, département ou compte.

**ERPNext :** une règle d'autorisation bloque toute commande au-dessus d'une limite jusqu'à ce que l'approbateur désigné la valide. Les workflows ajoutent plusieurs niveaux d'approbation par rôle, avec notifications.

**Zoho Books :** quatre types de validation pour les commandes d'achat : aucune, simple, multi-niveaux ou personnalisée. Jusqu'à 10 niveaux, chacun avec son approbateur. Un administrateur peut donner une approbation finale qui court-circuite la hiérarchie.

**Points à retenir :** la limite d'achat sans approbation et la limite d'approbation par employé sont présentes chez NetSuite, Dynamics 365 et Sage X3 ; c'est la pièce qui manque le plus à Odoo.

## 9. Synthèse comparative

| Solution | Niveaux multiples | Critères multiples | Limite par personne | Hiérarchie dynamique | Renvoi en correction | Gratuit |
| --- | --- | --- | --- | --- | --- | --- |
| Odoo natif | Non (2 max) | Montant seul | Non | Non | Non | Oui |
| Odoo Enterprise | Oui | Domaine | Non | Non | Non | Non |
| OCA tier-validation | Oui | Domaine | Non | Partiel | Partiel | Oui |
| Modules Apps Store | Oui | Variable | Variable | Variable | Variable | Rarement |
| SAP S/4HANA | Oui | Oui | Partiel | Oui | Oui | Non |
| Dynamics 365 | Oui | Oui | Oui | Oui | Oui | Non |
| Sage X3 | Oui | Oui | Oui | Partiel | Oui | Non |
| NetSuite | Oui | Oui | Oui | Oui | Oui | Non |
| ERPNext | Oui | Oui | Partiel | Partiel | Oui | Oui |
| Zoho Books | Oui (10 max) | Partiel | Non | Non | Oui | Non |

## 10. Conclusions pour le module Odoo 19

Les bonnes pratiques communes aux grands ERP, à reprendre dans le module :

1. **Matrice d'approbation multicritères** : montant, société, département, catégorie, fournisseur, compte analytique.
2. **Limites de signature par personne ou par poste**, à la manière de Dynamics 365 et Sage X3.
3. **Remontée hiérarchique automatique** via le responsable de l'employé.
4. **Étapes séquentielles ou parallèles**, avec nombre minimum d'approbations.
5. **Refus motivé et renvoi en correction**, comme le Flexible Workflow de SAP.
6. **Réinitialisation du circuit** si la commande est modifiée après approbation.
7. **Délégation et escalade** en cas d'absence ou de délai dépassé.
8. **Séparation des tâches** : l'auteur ne peut pas approuver sa propre commande.
9. **Traçabilité complète** pour l'audit.
10. **Configuration sans code**, accessible aux utilisateurs métier, contrairement aux domaines Python de l'OCA.

## 11. Sources

- [Paramétrage natif Odoo, deux niveaux](https://odoo-users.readthedocs.io/en/latest/purchase/purchases/rfq/approvals.html)
- [Analyse des approbations Odoo et Studio](https://iventureteam.com/blog/odoo-sales-order-approval-thresholds-studio-rules-and-audit-trail/)
- [Champs techniques po\_double\_validation](https://github.com/zakk-io/govoo/issues/292)
- [Odoo 19 Approvals](https://octurasolutions.com/resources/odoo-19-approvals-module-streamline-purchase-expense-and-leave-requests)
- [Dépôt OCA tier-validation](https://github.com/OCA/tier-validation)
- [Déplacement de purchase\_tier\_validation en 19.0](https://github.com/OCA/purchase-workflow/pull/3164)
- [base\_tier\_validation 19.0](https://github.com/OCA/tier-validation/tree/19.0/base_tier_validation)
- [Exemple de module Apps Store Odoo 19](https://apps.odoo.com/apps/modules/19.0/fk_purchase_order_approvals)
- [SAP Learning – Flexible Workflows](https://learning.sap.com/courses/purchasing-in-sap-s-4hana/setting-up-flexible-workflows-in-purchasing)
- [SAP Community – Flexible Workflow procurement](https://community.sap.com/t5/technology-blog-posts-by-members/flexible-workflows-for-procurement-in-sap-s-4hana/ba-p/14234315)
- [SAP – Release strategy vs Flexible Workflow](https://www.yuvaplannextech.com/blog/sap-po-release-strategy-s4hana)
- [Microsoft Learn – Workflows achats](https://learn.microsoft.com/en-us/dynamics365/supply-chain/procurement/procurement-sourcing-workflows)
- [Microsoft Learn – Workflow demandes d'achat](https://learn.microsoft.com/en-us/dynamics365/supply-chain/procurement/purchase-requisitions-workflow)
- [Dynamics 365 – Signing limits](https://community.dynamics.com/365/supply-chain-management/b/explore-microsoft-dynamics-365-together/posts/workflow-signing-limit-purchase-order-in-microsoft-dynamics-365-finance-and-operations-part-3)
- [Sage X3 – Signature workflow](https://www.rklesolutions.com/blog/sage-x3-purchase-signature-workflow)
- [Sage X3 – Plafonds par signataire](https://www.rklesolutions.com/blog/signature-workflow-x3)
- [Sage X3 Online Help – Signatures commandes](https://online-help.sagex3.com/erp/12/en-us/Content/OBJ/ADP_ACH_APPPOH.htm)
- [Sage Community – Reset du circuit](https://communityhub.sage.com/sage-global-solutions/sage_x3/f/general-discussion/152186/setup-of-purchasing-signature-management)

* [NetSuite – Approval routing](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_N2395258.html)
* [NetSuite – Approbation d'une demande d'achat](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_N2395820.html)
* [NetSuite – Limites et approbateurs](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_N2395573.html)
* [ERPNext – Authorization Rule](https://docs.erpnext.com/docs/user/manual/en/authorization-rule)
* [ERPNext – Workflows](https://docs.erpnext.com/docs/user/manual/en/setting-up/workflows)
* [Zoho Books – Préférences commandes d'achat](https://www.zoho.com/us/books/help/purchase-order/preferences.html)
* [Zoho Books – Workflow d'approbation](https://www.zoho.com/us/books/help/transaction-approval/transaction-approval-workflow.html)
* [Zoho Books – Approbation des achats](https://www.zoho.com/us/books/kb/transaction-approval/enable-purchase-transaction-approval.html)
