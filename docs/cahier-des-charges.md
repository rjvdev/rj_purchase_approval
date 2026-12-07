# Cahier des charges – Module de validation des achats Odoo 19

Le module répond à trois questions pour chaque achat : **quand faut-il valider, qui valide, et comment valide-t-on**. Chaque question propose plusieurs options combinables, configurables sans code. Licence LGPL-3, publication sur GitHub et sur l'Odoo Apps Store, gratuit.

## 1. Objectifs

- Remplacer la double validation native d'Odoo, limitée à un seuil et deux niveaux.
- Réunir dans un seul module gratuit les bonnes pratiques de SAP, Dynamics 365, Sage X3, NetSuite, ERPNext, Zoho Books et de l'OCA.
- Rester configurable par un responsable achats, sans domaine Python ni développement.
- Répondre aux réalités des entreprises de Madagascar et des pays en développement : décideurs souvent absents ou en déplacement, exigences des bailleurs et des auditeurs, coût des licences.

## 2. Architecture

Un seul module, `rj_purchase_approval`, dépendant de `purchase`, `hr` et `mail`. Il regroupe :

- le moteur : règles (quand), approbateurs (qui), validation par bouton, motifs de refus, historique ;
- la validation par e-mail avec boutons Approuver et Refuser, sans compte Odoo ;
- les modèles préremplis PME, ONG et bailleurs, grande entreprise, proposés par un assistant à l'installation.

Une seule installation, une seule fiche sur l'Apps Store, une seule maintenance.

Tous les modules publiés portent le préfixe `rj_`, signature commune de la gamme.

Chaque fonction s'active ou se désactive dans les paramètres des Achats.

## 3. Quand faut-il valider ? Les règles

Une **règle d'approbation** décide si une commande doit être validée et par quel circuit. Les règles sont évaluées par ordre de priorité ; la première qui correspond s'applique.

Critères disponibles, combinables, saisis par champs simples :

- montant hors taxe ou TTC, avec devise et conversion automatique ;
- société et filiale ;
- département ou équipe de l'acheteur ;
- catégorie de produit ;
- fournisseur, ou fournisseur nouveau ou non référencé ;
- compte analytique, projet ou ligne budgétaire ;
- type d'achat : biens, services, investissement ;
- dépassement de budget ;
- achat hors contrat-cadre.

Options :

- **seuil d'exemption** : en dessous, validation automatique ;
- **mode expert** : domaine Odoo libre pour les cas particuliers.

Moment de déclenchement : à la confirmation de la demande de prix (par défaut), ou dès la demande d'achat en amont.

## 4. Qui valide ? Les approbateurs

Chaque règle définit une suite d'**étapes**. Chaque étape désigne ses approbateurs selon l'un de ces types :

- un utilisateur nommé ;
- un groupe ou un rôle (Directeur financier, Directeur général) ;
- le responsable hiérarchique de l'acheteur, via la fiche employé ;
- le responsable du département ou du projet ;
- **la remontée par limite de signature** : le module remonte la hiérarchie jusqu'à la première personne dont la limite couvre le montant ;
- un approbateur externe sans compte Odoo (bailleur, administrateur), identifié par son adresse e-mail.

**Limites de signature** sur la fiche employé ou le poste :

- limite d'achat sans approbation ;
- limite d'approbation, par devise et par type de document.

Options par étape :

- séquentielle ou parallèle ;
- nombre minimum d'approbations (par exemple 2 sur 3) ;
- étape facultative si l'approbateur est déjà passé à une étape précédente.

**Délégation et escalade** :

- délégation planifiée sur une période d'absence, synchronisée avec les congés ;
- escalade automatique après un délai sans réponse, vers le niveau supérieur ou un remplaçant ;
- relances automatiques.

**Séparation des tâches** : l'auteur ne peut jamais approuver sa propre commande.

## 5. Comment valide-t-on ? Les canaux

Chaque approbateur reçoit sa demande sur un ou plusieurs canaux, avec les mêmes actions : **Approuver, Refuser, Renvoyer en correction**, avec commentaire.

| Canal | Compte Odoo requis | Usage |
| --- | --- | --- |
| Bouton dans la commande, menu « À approuver » | Oui | Utilisateurs quotidiens |
| Activité Odoo et notification Discuss | Oui | Suivi dans la boîte de travail |
| E-mail avec boutons Approuver et Refuser | Non | Direction, conseil d'administration, bailleurs |
| Application mobile Odoo | Oui | Validation en mobilité |

**Validation par e-mail.** Quand une étape démarre, le module envoie à chaque approbateur un modèle d'e-mail (`mail.template`) rempli automatiquement : référence, fournisseur, montant, acheteur, lignes principales, règle appliquée. L'e-mail contient deux boutons, sur le modèle des validations de congés :

- **Approuver** : un clic suffit. L'activité de l'approbateur est marquée comme faite, l'étape est validée, et la commande est confirmée si c'était la dernière étape.
- **Refuser** : ouvre une courte page où l'approbateur choisit un motif de refus et peut ajouter un commentaire. L'activité est marquée comme faite et la commande passe à l'état Refusée.

Chaque bouton est un lien vers un contrôleur Odoo portant un jeton unique : un e-mail ne peut pas exécuter d'action par lui-même, c'est le clic qui ouvre le navigateur et déclenche l'action. Jeton à usage unique, expiration paramétrable, page de confirmation affichant le résultat. Le modèle d'e-mail reste modifiable par l'utilisateur.

**Motifs de refus.** Un modèle `purchase.approval.refusal.reason`, géré dans la configuration des Achats, alimente un champ Many2one obligatoire au refus, dans Odoo comme dans la page du lien. Motifs livrés par défaut : prix trop élevé, budget insuffisant, fournisseur non conforme, besoin non justifié, devis comparatifs manquants, autre (commentaire obligatoire). Les motifs servent ensuite au tableau de bord.

## 6. Cycle de vie de la commande

1. Brouillon.
2. En attente d'approbation : les étapes s'exécutent.
3. Renvoyée en correction : l'acheteur modifie puis resoumet.
4. Approuvée : confirmation automatique ou manuelle.
5. Refusée : motif obligatoire, clôture optionnelle.

Toute modification d'un montant, d'une ligne ou du fournisseur après approbation **réinitialise le circuit**, comme dans Sage X3.

## 7. Traçabilité et pilotage

- Historique complet : qui, quand, quel canal, quel commentaire, adresse IP pour les liens.
- Rapport PDF de validation joint à la commande, utile pour les audits et les bailleurs.
- Tableau de bord : commandes en attente, délai moyen d'approbation, goulots d'étranglement par approbateur.
- Simulateur : tester une commande fictive pour voir quel circuit s'appliquerait.

## 8. Modèles préremplis

| Modèle | Contenu |
| --- | --- |
| PME | Seuil d'exemption, puis responsable, puis directeur général au-delà d'un montant |
| ONG et bailleurs | Validation par ligne budgétaire et projet, approbation du bailleur par lien, rapport d'audit |
| Grande entreprise | Limites de signature par poste, remontée hiérarchique, approbations parallèles finance et achats |

Un modèle crée simplement des règles et des étapes, modifiables ensuite.

## Ergonomie et phases de livraison

Le module est riche, mais chaque écran doit rester compréhensible sans formation.

**Principes d'ergonomie**

- **Mode simple par défaut** : une règle se limite au montant et aux approbateurs. Les autres critères (département, catégorie, fournisseur, budget, analytique) et les options (parallèle, minimum d'approbations, escalade) n'apparaissent qu'en activant le mode avancé dans les paramètres des Achats.
- **Résumé en langage courant** : sous chaque règle, une phrase calculée automatiquement décrit son effet. Exemple : « Si le montant dépasse 5 000 000 Ar et que le département est Logistique, alors le chef de service valide, puis le DAF. »
- **Simulateur** : un assistant où l'on saisit une commande fictive (montant, département, fournisseur) et qui affiche la règle retenue et le circuit qui s'appliquerait.
- **Écran unique pour l'approbateur** : résumé de la commande, circuit sous forme d'étapes avec leur état (fait, en cours, à venir), boutons Approuver, Refuser et Renvoyer en correction. Identique sur ordinateur, mobile et page du lien e-mail.
- **Vocabulaire métier** : aucun terme technique (domaine, modèle, séquence) dans l'interface utilisateur.

**Phases de livraison**

| Phase | Contenu |
| --- | --- |
| Version 1 | Règles en mode simple et avancé, étapes et types d'approbateurs, limites de signature, séparation des tâches, validation par bouton et par e-mail, motifs de refus, renvoi en correction, réinitialisation après modification, historique, résumé en langage courant |
| Version 2 | Délégation planifiée et suppléants, escalade et relances, simulateur, modèles préremplis PME, ONG, grande entreprise, tableau de bord, rapport PDF d'audit |
| Plus tard | Extension aux factures fournisseurs et aux notes de frais |

Claude Code livre la version 1 complète et testée avant de commencer la version 2.

## Traçabilité avec le benchmark

Chaque fonctionnalité renvoie à l'existant qui l'inspire, à la section correspondante du [Benchmark – Validation des achats dans les ERP](https://claude.ai/artifact/2hCuFWQDffQ2v2KeabcrJv) et à une source publique vérifiable. Pour le développement, placer le benchmark et ce cahier des charges en Markdown dans le dossier `docs/` du dépôt.

| Fonctionnalité du module | Existant qui l'inspire | Section du benchmark | Source publique |
| --- | --- | --- | --- |
| Remplacement de la double validation native | Odoo natif : un seuil, deux niveaux | 2. Odoo 19 natif | [Documentation Odoo](https://odoo-users.readthedocs.io/en/latest/purchase/purchases/rfq/approvals.html) |
| Moteur de niveaux, séquence, historique des revues | OCA base\_tier\_validation | 4. OCA | [OCA tier-validation](https://github.com/OCA/tier-validation) |
| Règles configurables sans domaine ni code | Limite de l'OCA, qui exige du développement | 4. OCA | [base\_tier\_validation 19.0](https://github.com/OCA/tier-validation/tree/19.0/base_tier_validation) |
| Règles multicritères, déclenchement par scénario | SAP Flexible Workflow | 6. SAP S/4HANA | [SAP Learning](https://learning.sap.com/courses/purchasing-in-sap-s-4hana/setting-up-flexible-workflows-in-purchasing) |
| Renvoyer en correction | SAP, étape « à retravailler » | 6. SAP S/4HANA | [SAP Community](https://community.sap.com/t5/technology-blog-posts-by-members/flexible-workflows-for-procurement-in-sap-s-4hana/ba-p/14234315) |
| Limites de signature sur la fiche employé | Dynamics 365 signing limits | 7. Dynamics 365 | [Signing limits](https://community.dynamics.com/365/supply-chain-management/b/explore-microsoft-dynamics-365-together/posts/workflow-signing-limit-purchase-order-in-microsoft-dynamics-365-finance-and-operations-part-3) |
| Limite d'achat sans approbation, remontée hiérarchique | NetSuite Purchase Limit et Approval Limit | Autres solutions du marché | [NetSuite](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_N2395573.html) |
| Séparation des tâches | Dynamics 365 | 7. Dynamics 365 | [Microsoft Learn](https://learn.microsoft.com/en-us/dynamics365/supply-chain/procurement/procurement-sourcing-workflows) |
| Plafonds par signataire, statut partiel | Sage X3 | 8. Sage X3 | [Sage X3](https://www.rklesolutions.com/blog/signature-workflow-x3) |
| Réinitialisation du circuit après modification | Sage X3 | 8. Sage X3 | [Sage Community](https://communityhub.sage.com/sage-global-solutions/sage_x3/f/general-discussion/152186/setup-of-purchasing-signature-management) |
| Seuil d'exemption, blocage au-dessus d'une limite | ERPNext Authorization Rule | Autres solutions du marché | [ERPNext](https://docs.erpnext.com/docs/user/manual/en/authorization-rule) |
| Types de validation, approbation finale par l'administrateur | Zoho Books | Autres solutions du marché | [Zoho Books](https://www.zoho.com/us/books/help/transaction-approval/transaction-approval-workflow.html) |
| Contrôle budgétaire par département ou projet | Module communautaire procurement\_approval | 5. Modules Apps Store | [GitHub](https://github.com/TanvirAhmedCSE/procurement_approval) |
| Validation par e-mail avec boutons | Validation des congés Odoo, besoin terrain à Madagascar | 1. Contexte | Spécification propre au projet |
| Motifs de refus en Many2one | Besoin d'audit et de tableau de bord | 1. Contexte | Spécification propre au projet |

## 9. Exigences techniques

- Développé et testé sur Odoo 19 Community, compatible Odoo 19 Enterprise : aucune dépendance à un module Enterprise, vues standard héritées uniquement. Interface utilisable sur mobile : vues responsive, application mobile Odoo, pages des liens e-mail adaptées au téléphone.
- Remplace proprement la double validation native, avec migration de ses réglages.
- Multi-société, multidevise, traduit au minimum en français et en anglais.
- Tests automatisés sur chaque type de règle, d'approbateur et de canal.
- Conforme aux conventions de l'OCA pour faciliter une contribution future.

## 10. Hors périmètre de la première version

- Validation des factures fournisseurs et des notes de frais : prévue en extension, le moteur étant générique.
- Intégration native avec Odoo Approvals Enterprise.

## 11. Questions ouvertes

- Positionnement face à l'OCA : module indépendant, inspiré de `base_tier_validation`, mais configurable par l'utilisateur plutôt que par domaines et code.
