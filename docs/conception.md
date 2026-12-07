# Conception – rj_purchase_approval, version 1

Source : `docs/cahier-des-charges.md` (fait foi) et `docs/benchmark.md`. Cible : Odoo 19 Community, compatible Enterprise.
Références de code : sources Odoo 19 du labo (`~/lab/projects/odoo-multiverse/src/19/odoo/addons`).

## 1. Point d'accroche dans Odoo natif (code lu)

- `purchase/models/purchase_order.py:625` `button_confirm` : contrôles (`_confirmation_error_message`, analytique, fournisseur du produit), puis
  `button_approve()` si `_approval_allowed()`, sinon `state = 'to approve'`.
- `purchase/models/purchase_order.py:615` `button_approve` : ne garde que les commandes pour lesquelles `_approval_allowed()` est vrai,
  passe en `purchase`, verrouille si la société l'exige. `purchase_stock` y crée les réceptions (`purchase_stock/models/purchase_order.py:179`).
- `purchase/models/purchase_order.py:1251` `_approval_allowed` : réglage société `po_double_validation`, seuil TTC converti depuis la
  devise de `self.env.company` (et non de la société de la commande), ou membre du groupe Administrateur Achats.
- États natifs : `draft`, `sent`, `to approve`, `purchase`, `cancel` (`purchase_order.py:105`).

**Choix** : on garde les états natifs et on ne remplace que la décision.
- `_approval_allowed()` est surchargée : si le module est actif dans la société, elle répond « oui » seulement quand le circuit est
  terminé (ou inutile). Le groupe Administrateur Achats ne donne plus de passe-droit (séparation des tâches).
- `button_confirm()` calcule d'abord le circuit, puis appelle `super()` : les contrôles natifs restent, et c'est le natif qui écrit
  `to approve` ou appelle `button_approve()`. Les autres modules qui surchargent ces méthodes continuent de fonctionner.
- Un champ `approval_state` porte l'état du circuit, affiché en bandeau et en badge, sans toucher à la liste `state` :

| approval_state | state natif | Sens |
|---|---|---|
| `none` | draft / sent | Pas encore soumise |
| `not_required` | purchase | Aucune règle, seuil d'exemption ou limite d'achat de l'acheteur |
| `pending` | to approve | Circuit en cours |
| `to_correct` | draft | Renvoyée en correction ; l'acheteur modifie et resoumet (nouveau cycle) |
| `approved` | purchase (ou to approve si confirmation manuelle) | Circuit terminé |
| `refused` | cancel si « clôturer au refus », sinon draft | Refusée, motif obligatoire |
| `change_pending` | purchase | « Modification à approuver » : commande confirmée modifiée au-delà de la tolérance (voir 4) |

## 2. Modèles

| Modèle | Rôle |
|---|---|
| `purchase.approval.rule` | Quand valider. Ordonnée par priorité, par société ; la première qui correspond s'applique |
| `purchase.approval.rule.step` | Une étape du circuit : type d'approbateur, minimum d'approbations, parallèle ou non |
| `purchase.approval.limit` | Limites de signature : employé ou poste, devise, limite d'achat sans approbation, limite d'approbation |
| `purchase.approval.review` | Une demande à un approbateur pour une commande et un cycle : état, décision, canal, commentaire, motif, IP, délai, jeton |
| `purchase.approval.refusal.reason` | Motifs de refus (nom imposé par le cahier des charges) |
| `purchase.approval.decision.wizard` | Approuver / Refuser / Renvoyer en correction, avec commentaire et motif |
| `purchase.order` (hérité) | `approval_state`, `approval_rule_id`, `approval_cycle`, `approval_review_ids`, étape courante, bouton Soumettre |
| `res.company` / `res.config.settings` | Activation et options (voir 6) |

### Règle (quand)
- Mode simple : nom, priorité, société, montant minimum et maximum, base HT ou TTC, devise de la règle (conversion à la date de commande).
- Mode avancé (groupe activé par le paramètre) : départements de l'acheteur, catégories de produits, fournisseurs, fournisseur nouveau
  (aucune commande confirmée avant), comptes analytiques des lignes, type d'achat (biens, services, investissement = catégorie marquée
  « investissement »), domaine libre (mode expert).
- Une règle sans étape = approbation automatique.
- Résumé calculé en langage courant (traduit), ex. « Si le montant HT dépasse 5 000 000 Ar et que le département est Logistique,
  le responsable de l'acheteur valide, puis le DAF. »

### Étape (qui)
Types : utilisateur nommé · groupe · responsable de l'acheteur (`hr.employee.parent_id`) · responsable du département
(`hr.department.manager_id`) · remontée par limite de signature (on monte la chaîne des responsables jusqu'à la première limite
d'approbation qui couvre le montant) · approbateur externe (contact `res.partner` avec e-mail, sans compte).
Options : minimum d'approbations (0 = tous), « en parallèle de l'étape précédente », « ignorer si l'approbateur a déjà validé ».

### Ordre d'évaluation à la soumission
1. Module inactif dans la société → comportement natif.
2. Montant sous le seuil d'exemption de la société → `not_required`.
3. Montant sous la limite d'achat sans approbation de l'acheteur → `not_required`.
4. Première règle qui correspond ; aucune règle → `not_required`.
5. Résolution des approbateurs, sans l'auteur ni l'acheteur. Une étape sans approbateur possible bloque la soumission avec un message
   clair (jamais de validation silencieuse).

## 3. Canaux et actions
- **Dans Odoo** : bandeau « En attente de … », onglet Approbation (étapes : fait, en cours, à venir), boutons Approuver, Refuser,
  Renvoyer en correction visibles seulement pour l'approbateur courant. Menu Achats > À approuver (mes demandes), validation en lot.
- **Activité** « Approbation d'achat » à chaque approbateur interne (et donc notification Discuss et application mobile) ; marquée faite
  à sa décision, retirée aux autres quand l'étape se termine.
- **E-mail** (`mail.template` modifiable) à chaque approbateur au démarrage de son étape, avec les boutons Approuver et Refuser.
- **Demandeur** prévenu de chaque décision finale (message dans le chatter, avec l'acheteur en destinataire).

### Lien e-mail (contrôleur public)
- Jeton aléatoire (`secrets.token_urlsafe`), stocké haché (SHA-256), un par revue, à usage unique, expiration paramétrable
  (7 jours par défaut), invalidé si le cycle change.
- Route `auth='public'`, page mobile : résumé, circuit, action. IP et canal enregistrés.
- Différence avec les congés : `hr_holidays/controllers/main.py:10` exige une session (`auth='user'`) ; ici le jeton remplace la session,
  pour les approbateurs sans compte.

## 4. Réinitialisation du circuit
Champs surveillés : fournisseur, devise, lignes (produit, quantité, prix, taxes), montant.
- Pendant le circuit (`pending`) : les revues du cycle sont annulées, les jetons invalidés, un nouveau cycle démarre.
- Après confirmation (décision du 07/12/2026) :
  1. la commande reste confirmée, jamais remise en brouillon, pour ne pas casser réceptions et factures ;
  2. passent sans validation : baisse de quantité ou de montant, hausse sous la tolérance de la société (5 % par défaut) ;
  3. sinon (hausse au-delà de la tolérance, nouveau produit, changement de fournisseur) : `approval_state = change_pending`,
     « Modification à approuver ». Nouvelles réceptions et factures bloquées jusqu'à l'approbation ; l'approbateur ne voit que l'écart.
- La tolérance se mesure par rapport au **dernier montant approuvé** (instantané pris à chaque approbation), pour que plusieurs petites
  hausses successives ne contournent pas la validation.
- Le circuit d'une modification est celui de la règle qui correspond à la commande modifiée (nouveau total).
- Factures : blocage de « Créer la facture » et de la validation d'une facture liée à une ligne de la commande (`account`, déjà
  dépendance de `purchase`). Réceptions : module pont `rj_purchase_approval_stock`, installé automatiquement avec `purchase_stock`.

## 5. Reprise de la double validation native
À l'installation, pour chaque société en `two_step` : une règle « Reprise de la double validation » (seuil TTC natif, étape groupe
Administrateur Achats), puis `po_double_validation = 'one_step'`. Le réglage natif est masqué dans les paramètres quand le module est actif.

## 6. Paramètres (Achats > Paramètres, par société)
Activer la validation · Mode avancé · Seuil d'exemption · Validation par e-mail et durée des liens · Confirmation automatique après la
dernière approbation · Clôturer la commande au refus.

## 7. Décisions prises (07/12/2026)
1. **Bouton Approuver de l'e-mail : approbation directe** au chargement du lien, comme le dit le cahier des charges. Risque accepté :
   un antivirus de messagerie qui ouvre les liens pour les analyser (ex. Microsoft Defender Safe Links) peut approuver à la place de
   l'approbateur. Atténuation sans clic supplémentaire : seule une requête GET agit (pas HEAD), navigateur et IP enregistrés.
   Le bouton Refuser ouvre une page (motif, commentaire) envoyée en POST.
2. **Commande confirmée modifiée** : voir section 4 (tolérance, « Modification à approuver », blocage, écart seul).
3. **Dépendances : `purchase` et `hr`** (`mail` vient avec `purchase`). Budget, contrat-cadre, responsable de projet et demande d'achat
   en amont sortent de la V1. Seule exception : le pont `rj_purchase_approval_stock` (auto-installé) pour bloquer les réceptions.

## 8. Plan de développement V1
1. Squelette, sécurité, paramètres, reprise du natif.
2. Règles, étapes, limites, résolution du circuit + tests.
3. Décisions dans Odoo (assistant, activités, réinitialisation) + tests.
4. Lien e-mail (contrôleur, page, modèle d'e-mail) + tests HTTP.
5. Vues, résumé en langage courant, menu À approuver, traduction française.
6. Tests sur une base jetable (`odoomv test 19 rj_purchase_approval`), essai à la main, revue indépendante.

## 9. Revue indépendante (07/12/2026) et correctifs

Une revue indépendante du code a relevé 4 points bloquants et 6 points importants, tous corrigés et couverts
par un test (74 tests, 75 avec l'Inventaire) :

1. `button_approve` ne prend l'instantané que des commandes qu'il confirme réellement.
2. Une approbation ne vaut que pour la commande telle qu'approuvée (empreinte vérifiée dans `_approval_allowed`) ;
   une modification entre l'approbation et la confirmation manuelle relance le circuit.
3. Les décisions sur une même commande sont sérialisées (`lock_for_update`) : deux clics simultanés ne bloquent plus le circuit.
4. L'e-mail est envoyé par le superutilisateur et rattaché à aucun document : l'acheteur ne peut plus lire
   le lien de son approbateur dans `mail.message` (test vérifié en réintroduisant l'ancien envoi : il échoue).
5. Une seule relance du circuit par enregistrement, même si plusieurs lignes changent.
6. **Décision du 07/12/2026** : la personne qui soumet la commande (ou déclenche une modification)
   est exclue des approbateurs comme l'auteur et l'acheteur ; sans approbation, la limite d'achat de l'acheteur
   **et** celle du soumetteur doivent couvrir la commande ; un approbateur devenu acheteur ne peut plus décider.
7. L'empreinte couvre aussi acheteur, société, date, analytique : un changement de critère relance le circuit.
8. Les champs d'approbation ne s'écrivent pas par l'API, et le drapeau interne de contexte n'est respecté qu'en sudo.
9. À l'installation, les commandes confirmées sont enregistrées comme approuvées telles quelles.
10. À l'installation, les commandes « À approuver » entrent dans le circuit, ou sont confirmées si aucune approbation
    n'est nécessaire, ou reviennent en brouillon avec une note : jamais bloquées.

Aussi : état d'approbation remis à zéro à l'annulation, aucune demande envoyée pour une étape déjà satisfaite,
historique fournisseur par société, clic e-mail signé par l'approbateur (pas « Utilisateur public »),
`uninstall_hook` qui rétablit la double validation native, IP et navigateur visibles des seuls administrateurs Achats,
ligne à quantité 0 (réception hors commande) non comptée comme nouveau produit.

Reste ouvert pour la publication : icône, `static/description/index.html` et captures (Apps Store).

## 10. Publication (07/12/2026)

Dépôt public `rjvdev/rj_purchase_approval`, licence **MIT** (au lieu de LGPL-3 prévue au cahier des charges ;
manifeste : « Other OSI approved licence »). Branche `main` protégée : PR obligatoire, CI `lint` et `tests` requise
(suite complète sur Odoo 19 avec le labo odoo-multiverse), fusion par squash.
