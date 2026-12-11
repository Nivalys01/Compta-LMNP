# Audit comptable LMNP — scénarios particuliers

Date : 28 septembre 2026. Version examinée : **8.60.0**, sources du répertoire de travail.

## Conclusion

Les contrôles existants sont utiles, mais plusieurs scénarios donnent encore des montants faux. Les cas les plus importants touchent les cessions, les dotations déjà partiellement comptabilisées et l'attribution du report 39 C aux logements.

**Dix scénarios ont été reproduits**, dont certains révèlent plusieurs effets d'une même cause : huit comportent une erreur de calcul ou de restitution, un neuvième dépend d'un retraitement fiscal justifié (05), et le dernier révèle une révision d'estimation mal prise en charge avec un contrôle bloquant (06).

Ce rapport ne prétend pas épuiser tous les usages possibles. Aucun correctif métier n'a été appliqué. Les bases de test sont fictives et temporaires ; aucune base du client n'a été modifiée.

## Périmètre et méthode

- Acceptation de la contrepartie exploitant 108 et de l'absence de suivi bancaire et de comptes de tiers dans le parcours usuel.
- Lecture des moteurs de saisie, d'amortissement, de cession, de clôture, de reprise, des contrôles et des restitutions fiscales ; consultation des parcours de modification des immobilisations et des avertissements documentaires.
- Vérification de règles dans les publications de l'ANC et de la DGFiP consultées le 28 septembre 2026.
- Reproductions par les fonctions métier, avec constitution des référentiels et composants fictifs en SQL. Les écritures passent par le guichet normal. Il ne s'agit pas d'une campagne complète de clics dans le navigateur.
- **34 tests existants réussis** : `test_cession.py`, `test_39c_par_bien.py`, `test_liasse_robuste.py`, `test_reglementation.py`. Ce résultat ne valide pas les cas supplémentaires ci-dessous.
- Script autonome : [reproduire.py](preuves_audit_lmnp_20260928/reproduire.py). Résultats : [resultats.json](preuves_audit_lmnp_20260928/resultats.json).

Exécution depuis la racine du dépôt :

```bash
.venv/bin/python docs/preuves_audit_lmnp_20260928/reproduire.py
```

Les assertions du script vérifient les **anomalies actuellement observées**. Elles devront être remplacées par les résultats attendus lors de la correction ; leur réussite ne signifie pas que le logiciel calcule correctement.

## 01 — Une cession immobilière aux comptes 657/757 reste imposable en BIC

**Priorité haute.** Scénario d'écritures reprises d'une comptabilité utilisant le plan comptable actuel.

Une cession de logement donne un prix de 100 000 € en 757 et une VNC de 80 000 € en 657. En l'absence d'autres opérations :

| Montant | Observé | Attendu |
|---|---:|---:|
| Résultat comptable | 20 000 € | 20 000 € |
| Résultat fiscal BIC après neutralisation de la cession immobilière LMNP | 20 000 € | 0 € |
| Loyers acquis retenus par le moteur | 100 000 € | 0 € |

`fiscal.py:50` ne reconnaît que 775 et 675. Le prix devient donc aussi une capacité d'amortissement locatif fictive. La cession native continue elle-même à produire les anciens comptes dans `cession.py:36`.

Le PCG utilise 657/757 pour les cessions d'immobilisations corporelles ; les plus-values immobilières LMNP relèvent du régime privé. [ANC, PCG 2025, art. 1212](https://www.anc.gouv.fr/files/anc/files/1_Normes_fran%C3%A7aises/Plans%20comptables/PCG--1er-janvier-2025.pdf), [BOFiP, régime LMNP, § 270](https://bofip.impots.gouv.fr/bofip/3610-PGP.html).

**Correction à prévoir :** reconnaître les comptes selon le millésime et la nature de la cession, actualiser les écritures natives et leurs restitutions. Ajouter seulement 757 aux comptes neutralisés sans distinguer les actifs provoquerait le défaut 10.

## 02 — Dotation intermédiaire : simulation et tableau 2033-C divergent

**Priorité haute pour la restitution.** Mobilier de 12 000 €, durée dix ans, mis en service au 1er janvier 2026. Une dotation de 600 € a déjà été comptabilisée au titre du premier semestre.

- Annuité attendue : **1 200 €**.
- Simulation avant clôture : **1 800 €**.
- Génération finale : complément correct de 600 €, soit 1 200 € au grand livre.
- Tableau 2033-C après génération : dotation de **600 € seulement**.

Deux défauts se combinent : `fiscal.simuler` (`fiscal.py:701`) ajoute le plan annuel complet aux écritures existantes ; `generer_cloture` conserve dans `plan_amortissement` le seul complément généré, que `liasse.py:378` lit comme toute la dotation annuelle.

**Correction à prévoir :** distinguer dotation annuelle, montant déjà comptabilisé et complément à générer. La trace annuelle doit couvrir l'ensemble des mouvements, quelle que soit leur origine.

## 03 — Le seuil de tolérance produit une vraie double dotation

**Priorité haute.** Structure de bâtiment de 100 000 €, amortie sur cinquante ans. Annuité : 2 000 €. Une dotation intermédiaire de 1 000 € est déjà inscrite.

Le moteur génère **2 000 € supplémentaires** : la charge annuelle atteint **3 000 €**, au lieu de 2 000 €. La **clôture normale, sans forçage, réussit**. Le contrôle retourné après clôture est un avertissement `DOTATION_PLAN`.

Cause : `amortissement.py:261` retient l'annuité théorique entière lorsque l'écart avec le complément calculé reste inférieur ou égal à 1 % du brut. Ici, ce seuil vaut 1 000 €. Une tolérance destinée aux écarts d'historique masque ainsi une écriture réelle de l'exercice.

Conséquence fiscale : amortissement déduit ou report 39 C trop élevé, selon la marge disponible. Dans le dossier de preuve sans loyers, le défaut grossit le report plutôt que de réduire immédiatement un impôt.

**Correction à prévoir :** déduire exactement les dotations de l'exercice déjà passées ; réserver une éventuelle tolérance à l'analyse des soldes historiques.

## 04 — Un emprunt déplace le report 39 C entre logements

**Priorité haute pour le suivi pluriannuel.** Deux biens A et B ont chacun 1 000 € de loyers, aucune charge et 2 000 € d'amortissement. Le report global de 2 000 € se répartit symétriquement : 1 000 € chacun.

Ajouter un déblocage d'emprunt de 10 000 € sur A, correctement comptabilisé en 164, donne à la clôture :

- A : **0 € de report** ;
- B : **2 000 € de report** ;
- total global : toujours 2 000 €.

La **clôture sans forçage est reproduite**. La somme des suivis reste juste : un contrôle de total ne détecte pas le défaut.

Cause : `_insuffisances_par_bien`, `fiscal.py:427`, classe les opérations selon leur sens « produit/charge », sans éliminer les comptes de bilan. Les dépôts de garantie et remboursements de capital peuvent affecter cette même logique. Elle ne reproduit pas non plus exactement les exclusions fiscales du calcul global.

Le financement ne modifie ni le loyer ni la charge d'amortissement. Le report fiscal doit donc rester identique. La règle repose sur les revenus et charges des biens loués. [BOFiP, calcul de la limitation 39 C, II](https://bofip.impots.gouv.fr/bofip/4527-PGP.html).

**Risque ultérieur :** le logiciel supprime le stock attaché au bien vendu ; attribuer le stock au mauvais logement peut donc modifier le report conservé lors d'une vente.

**Correction à prévoir :** utiliser les mêmes qualifications comptables et fiscales pour les calculs global et par logement.

## 05 — Une déduction extra-comptable afférente au logement ne réduit pas le plafond

**Priorité haute, sous condition de justification du retraitement.** Loyers : 10 000 €. Cotisation ALUR comptabilisée et réintégrée automatiquement : 1 000 €. Amortissement : 9 500 €. L'utilisateur porte une déduction extra-comptable justifiée de 3 000 € de charges afférentes au logement, par exemple des travaux d'entretien financés par un fonds antérieurement réintégré, sans nouvelle charge comptable de l'année.

Le test présuppose que ces 3 000 € sont déductibles cette année, ne sont pas des travaux immobilisables et n'ont pas déjà été déduits. Il ne suffit évidemment pas de saisir un montant négatif pour acquérir ce droit.

| Calcul | Observé | Attendu sous cette hypothèse |
|---|---:|---:|
| Plafond 39 C | 9 000 € | 7 000 € |
| Amortissement reporté | 500 € | 2 500 € |
| Résultat fiscal | −2 000 € | 0 € |

Le logiciel transforme ainsi 2 000 € qui devraient rester en amortissements différés en déficit LMNP. Le script vérifie aussi que passer les 3 000 € en charge comptable, à la place du retraitement, donne bien le résultat nul.

Cause : `fiscal.py:684` ajoute seulement `max(0, retraitements_nets)` au plafond. Il manque la nature et l'affectation du retraitement. Une charge fiscalement déductible afférente au bien doit intervenir dans la limite, même si sa déduction passe par une correction fiscale. [BOFiP, charges afférentes, II-B](https://bofip.impots.gouv.fr/bofip/4527-PGP.html).

Le problème inverse, les réintégrations positives de charges de structure, est déjà reconnu par `RETRAITEMENT_MANUEL_PLAFOND`. L'avertissement existant ne permet toutefois pas de choisir un traitement différent. Il n'est pas présenté ici comme une découverte supplémentaire.

## 06 — Une révision de durée justifiée ne peut pas être traitée prospectivement

**Limitation avérée avec blocage, plutôt qu'erreur silencieuse de déclaration.** Actif de 12 000 € amorti sur dix ans depuis 2021 ; cumul fin 2025 : 6 000 €. Une nouvelle estimation justifiée porte sa durée totale à vingt ans, soit quinze années restant à courir.

La dotation prospective serait de **400 €** : VNC de 6 000 € / quinze ans. Après remplacement de la durée par vingt ans, le moteur propose **0 €** et émet notamment `AMORT_ANTERIEURS` bloquant.

Il reconstruit un plan depuis 2021 avec la nouvelle durée. Les 6 000 € régulièrement constatés deviennent un prétendu excédent. La route `immobilisations_web.py:324` ne conserve ni date d'effet ni estimation antérieure.

Une modification significative de l'utilisation attendue appelle une révision prospective. Cela ne préjuge pas de la durée fiscalement admise dans le dossier individuel. [ANC, PCG, art. 214-14](https://www.anc.gouv.fr/files/anc/files/1_Normes_fran%C3%A7aises/Plans%20comptables/PCG--1er-janvier-2025.pdf).

**Correction à prévoir :** distinguer correction d'une erreur de saisie et changement d'estimation. Ne pas inviter à supprimer des amortissements historiques exacts pour faire coïncider un nouveau plan recalculé.

## 07 — La cession ajoute une seconde fois la dotation intermédiaire

**Priorité haute.** Mobilier de 12 000 € sur dix ans, mis en service le 1er janvier. Dotation intermédiaire de 300 € déjà inscrite ; sortie le 30 juin 2026.

- Dotation jusqu'à la sortie selon la convention du logiciel : **595,07 €**.
- Complément à passer : 295,07 €.
- Complément généré : **595,07 €**.
- Total en charges : **895,07 €**.
- VNC de sortie : **11 104,93 €**, au lieu de 11 404,93 €.

`_cumuls_a_solder` lit le solde courant, incluant les 300 €, puis `ceder_bien` ajoute le prorata annuel entier (`cession.py:273`).

**Correction à prévoir :** séparer cumul à l'ouverture, dotations de l'année déjà enregistrées et complément jusqu'à la vente. Vérifier aussi la borne de VNC réelle avant de générer ce complément.

## 08 — Mettre une durée à zéro altère le tableau d'un exercice clos

**Priorité haute pour la conservation des états.** Le dossier fictif est clôturé normalement, avec une annuité de 1 200 € et une trace d'amortissement. Appliquer ensuite la mutation utilisée par le formulaire « durée 0 » donne :

- avant : amortissement final 2033-C de 1 200 € ;
- après : **0 €** pour le même exercice clos ;
- grand livre : toujours 1 200 €.

L'essai exécute la même mise à jour de composant que la route, sans tester le navigateur. La lecture des traces historiques est conditionnée par l'état actuel `amortissable and duree` dans `liasse.py:472` : mettre zéro contourne cette lecture.

**Correction à prévoir :** lire les traces figées indépendamment du statut actuel du composant, et dater toute modification. Le défaut est une altération de la restitution régénérée, pas une modification démontrée du FEC archivé.

## 09 — Après une vente, la simulation oublie l'amortissement du bien conservé

**Priorité moyenne : erreur de prévision.** A et B portent chacun 12 000 € de mobilier, amortis sur dix ans depuis 2025, avec un compte 281840 commun. À l'ouverture 2026, ce compte porte 2 400 €. A est vendu le 30 juin.

- Simulation du complément restant à comptabiliser : **0 €**.
- Complément réellement généré pour B à la clôture : **1 200 €**, correctement.

La vue prévisionnelle exclut les composants vendus, mais compare le cumul attendu de B avec le solde d'ouverture commun incluant A. La génération finale utilise le solde courant, après sortie de A, et retrouve le bon montant (`amortissement.py:152`, `cumul_ouverture`).

**Correction à prévoir :** retraiter les mouvements de sortie dans la comparaison utilisée par la simulation. Un compte partagé entre plusieurs logements est un usage pris en charge par le logiciel ; il ne constitue pas une mauvaise saisie.

## 10 — La vente séparée du mobilier est neutralisée comme une vente immobilière

**Priorité haute.** Mobilier intégralement amorti, revendu séparément pour 1 000 €. Les écritures de sortie et de vente sont enregistrées par le guichet, sans déclencher la vente de tout le logement.

La simulation donne **0 € de résultat fiscal**. La plus-value à court terme de **1 000 €** devrait être traitée dans le régime des plus-values professionnelles, sous les hypothèses de l'essai, au lieu d'être effacée au titre du régime immobilier privé.

`_calcul_fiscal`, `fiscal.py:652`, neutralise indistinctement tous les produits 775 et toutes les VNC 675. Le régime LMNP distingue pourtant la vente des locaux de celle des autres actifs immobilisés. [BOFiP, régime des plus-values LMNP, § 270-280](https://bofip.impots.gouv.fr/bofip/3610-PGP.html).

**Correction à prévoir :** rattacher la cession à l'actif et à son régime fiscal. Prévoir une sortie individuelle de composant. La réforme des comptes de cession ne dispense pas de cette distinction.

## Points supplémentaires à qualifier, sans les compter comme erreurs reproduites

### Clé de répartition du report 39 C

Le § 100 du BOFiP décrit une répartition parmi les biens concernés fondée sur l'excédent des loyers sur les autres charges. Le code emploie l'insuffisance de marge par rapport à la dotation. Pour des biens aux marges différentes, ces clés divergent. Cette formulation administrative et son application aux configurations concernées doivent être examinées avant de remplacer la règle. Le défaut 04 reste démontré indépendamment de ce débat : ses deux biens sont parfaitement symétriques. [BOFiP, II-C § 100](https://bofip.impots.gouv.fr/bofip/4527-PGP.html).

### Ancien investissement Censi-Bouvard et usage privé

La recherche n'a pas identifié de traitement dédié au Censi-Bouvard ni de calcul de l'avantage lié à l'occupation privée. Ce sont des **situations nécessitant un traitement spécifique**, pas la preuve que tous les dossiers les omettent : des écritures ou retraitements manuels peuvent intervenir.

Pour un ancien investissement Censi-Bouvard, la fraction d'amortissement exclue par l'article 39 G ne doit pas devenir un stock 39 C récupérable ultérieurement. Pour un logement inscrit à l'actif et réservé en partie à l'usage privé, la doctrine actuelle prévoit un produit correspondant à la valeur locative de cet usage. [BOFiP, § 59 et 310-320](https://bofip.impots.gouv.fr/bofip/3610-PGP.html).

### Autres situations examinées ou écartées

- Le logiciel distingue les déficits LMNP et les amortissements différés ; leur existence séparée n'est pas une anomalie.
- Le calcul global de la limitation 39 C pour plusieurs biens n'est pas, en soi, une erreur.
- L'absence de compte bancaire et le recours au compte 108 sont acceptés pour cet audit.
- Le rattachement des loyers et charges à la clôture reste à vérifier dans chaque dossier ; le pense-bête du logiciel rappelle déjà cette obligation. Je ne transforme pas l'absence de suivi courant des tiers en défaut supplémentaire.
- Les limites liées à l'indivision, à la TVA, au changement LMNP/LMP et aux régimes particuliers ne sont pas couvertes par une preuve complète ici.
- Aucune anomalie nouvelle n'est affirmée concernant le calcul notarial de la plus-value immobilière : le logiciel renvoie expressément ce calcul au notaire.

## Ordre de correction conseillé

1. Qualifier les cessions selon l'actif et le millésime comptable : 01 et 10.
2. Fiabiliser les dotations déjà comptabilisées et leur restitution annuelle : 02, 03 et 07.
3. Unifier les assiettes fiscales globales et par bien, puis distinguer les retraitements : 04 et 05.
4. Préserver les états historiques et introduire des révisions datées : 06 et 08.
5. Aligner simulation et clôture en présence de sorties d'actifs : 09.

La concordance avec quelques liasses réelles et l'équilibre débit/crédit restent des vérifications utiles. Ils ne suffisent pas à départager une charge annuelle et un complément, un mouvement de financement et un revenu locatif, ou deux régimes de plus-values.
