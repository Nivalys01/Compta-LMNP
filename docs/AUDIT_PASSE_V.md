# Audit V — effets fiscaux des versions 8.54.0 à 8.59.0

**28 septembre 2026 — trois constats majeurs. Aucun correctif applicatif appliqué.**

**`reference/` est présent. Le test en or a réellement été exécuté : 18 réussites.** Ses cibles et son fichier sont inchangés. Aucun montant ni identifiant issu des dossiers réels n'est reproduit ici. Tous les montants des scénarios ci-dessous sont fictifs ; ils désignent des charges ou des bases déclarées, jamais un impôt personnel calculé.

## Périmètre, méthode et pièces de preuve

Arbre au début de l'audit : `f4f9043`, version affichée 8.59.0, **avec les modifications locales préexistantes** de `modules/emprunts.py`, `modules/echeancier.py` et `modules/recurrentes.py`. Pendant l'audit, ces modifications ont été enregistrées par ailleurs dans `cdbae8f` et `1a375a0`. L'état final de référence est **`1a375a09a30a6224cd56b20a2b917823726881c5`** ; les empreintes des modules examinés, revérifiées en fin de passe, figurent dans [perimetre_revu.json](preuves_v/perimetre_revu.json). Le rapport ne décrit pas un tag 8.59.0 immuable.

Lecture des invariants, des entrées 8.54–8.59 du CHANGELOG, de la passe U et des récapitulatifs et suivis disponibles G–R et T. Les constats antérieurs corrigés ne sont pas renumérotés. Les choix expressément exclus du diagnostic sont respectés.

Les scripts de passe V déjà présents ont été lus puis rejoués. Les nouvelles preuves sont distinctes des anciens fichiers :

- [reexecution.py](preuves_v/reexecution.py) et [reexecution.txt](preuves_v/reexecution.txt) : scénarios fictifs, clôtures, sauvegardes/restaurations, page Flask et extraction du texte des PDF effectivement produits ;
- [neutralite.py](preuves_v/neutralite.py) et [neutralite_revue.txt](preuves_v/neutralite_revue.txt) : comparaison récursive de **tout** le résultat de `liasse.generer` sur les trois exercices privés, dans deux processus séparés ; aucune valeur privée imprimée ;
- [migration_revue.py](preuves_v/migration_revue.py) et [migration_revue.txt](preuves_v/migration_revue.txt) : vraie base de démonstration créée en 8.56, migrée en 8.57 puis par le code actuel ;
- [test_or_revu.txt](preuves_v/test_or_revu.txt), [tests_revus.txt](preuves_v/tests_revus.txt) : sorties pytest.

Le code 8.53.1 a été extrait par `git archive` depuis **`9b620aba8db4c8b2f865e030c52356fcb67f1ab3`**, dont le fichier VERSION vaut 8.53.1. Le parent immédiat du tag 8.54.0 contient déjà la version 8.54.0 : il n'a pas été utilisé comme substitut. Les extractions historiques de migration correspondent aux tags 8.56.0 et 8.57.0. Les extractions sont dans `/tmp`, sans changement des métadonnées Git. La migration sélectionne explicitement **le seed démo et le FEC démo**.

Commandes de rejeu, depuis la racine du dépôt, après extraction des versions historiques :

```sh
.venv/bin/python docs/preuves_v/reexecution.py
.venv/bin/python docs/preuves_v/neutralite.py /chemin/8531/compta_lmnp
.venv/bin/python docs/preuves_v/migration_revue.py /chemin/856/compta_lmnp /chemin/857/compta_lmnp
```

Deux erreurs du dispositif de preuve ont été corrigées avant de conclure : la sauvegarde de frontière d'exercice ne contenait aucune écriture, ce qui déclenchait le refus normal de restauration ; un encaissement fictif y a été ajouté. La lecture préalable de liasse laissait une transaction ouverte dans la connexion du script, bloquant sa deuxième connexion HTTP ; cette connexion est désormais validée avant le rendu. Ces incidents ne sont pas des constats applicatifs. Aucun oracle fiscal n'a été ajusté.

## Constats

### V-01 — La double charge en 628800 et 661100 échappe au rapprochement des intérêts

**Gravité : majeur.** Périmètre B7.

**Scénario reproductible.** Exercice 2026, 1 000 € de loyer, aucun amortissement. Prêt fictif de 1 200 €, taux nominal 12 %, douze échéances mensuelles à partir du 31 janvier 2026, sans assurance. Son tableau totalise 79,42 € d'intérêts. Saisir également 79,42 € le 31 décembre, type `autres_charges`, compte 628800, libellé « Intérêts emprunt ». L'aperçu décoche les douze échéances et avertit. Les sélectionner néanmoins toutes, générer, puis clôturer sans `forcer=True`. Horloge métier fixée à la fin de l'année pour traiter les douze échéances échues.

**Attendu.** Après ce passage outre explicite, `EMPRUNT_INTERETS` doit signaler la double comptabilisation, comme demandé pour ce parcours. Une seule charge réelle de 79,42 € conduit à un résultat LMNP de 920,58 € et à 921 € en 5NA.

**Produit exécuté**, sorties `double_avant`, `double_apres` et `double_cloture_sans_forcer` :

```text
aperçu : cochees = 0 ; alertes = 1
rapprochement : prevus = 79.42 ; comptabilises = 79.42 ; ecart = 0.00
EMPRUNT_INTERETS absent
INTERETS_MAL_CLASSES présent ; REQUALIFIER présent
clôture sans forcer : acceptée
2033-B : 242 = 79.42 ; 294 = 79.42 ; résultat LMNP = 841.16
2042-C-PRO : 5NA = 841
```

**Localisation.** `modules/emprunts.py`, `ecart_interets`, **1153**, et appel du solde du seul 661100 à **1177** ; `modules/controles.py`, `c_emprunt_interets`, **990**. La détection préalable existe bien dans `emprunts._saisis_hors_tableau`, **1020**, et `emprunts.echeances`, **1032** : elle n'est pas réutilisée par le rapprochement final.

**Conséquence.** Surdéduction de **79,42 €**, résultat LMNP du 2033-B/2031 bis minoré d'autant ; **5NA minorée de 80 € après arrondi** dans ce scénario. La ligne 294 est correcte isolément ; c'est la charge supplémentaire en ligne 242 qui rend le résultat faux. Il serait inexact de dire que le logiciel n'avertit jamais : l'aperçu et l'alerte de classement tiennent, mais l'alerte spécifique de double comptabilisation manque après confirmation.

### V-02 — Un dépôt ne mémorise pas les cases de la liasse dont il annonce surveiller les changements

**Gravité : majeur.** Périmètre E17.

**Scénario reproductible.** Exercice 2026, 1 000 € de loyers et 100 € d'intérêts initialement saisis en `autres_charges`/628800. Sauvegarder avant clôture, clôturer, noter les deux déclarations initiales au 1er mai 2027. Restaurer la sauvegarde : les dépôts survivent. Contre-passer l'opération de 100 €, la ressaisir avec `interets_emprunt`/661100 et reclôturer.

**Attendu.** La lecture du dépôt de liasse doit signaler les changements de **242 : 100 → 0 €**, et **294 : 0 → 100 €**, même lorsque le bénéfice reste identique. Ces cases font partie des chiffres déclarés.

**Produit exécuté**, sortie `depot_reclassement` :

```text
avant : 242 = 100.00 ; 294 = 0 ; résultat LMNP = 900.00 ; 5NA = 900
après : 242 = 0.00 ; 294 = 100.00 ; résultat LMNP = 900.00 ; 5NA = 900
instantané liasse = {resultat_fiscal: 900.0, resultat_fiscal_cloture: 900.0}
depots.controler = []
```

**Localisation.** `modules/depots.py`, `chiffres_actuels`, **101**, particulièrement **113–115** : pour `liasse_2031`, seuls deux résultats sont conservés. `ecarts`, **304**, compare correctement les clés reçues, mais ne peut retrouver les cases qui n'ont jamais été mémorisées ; `controler`, **317**, utilise cette sélection.

**Conséquence.** Un écart de **100 € sur chacune des lignes 242 et 294 du 2033-B** avec la déclaration initiale passe sans signalement. **Effet sur le résultat et 5NA : 0 €** dans cette reproduction. La liasse recalculée est correcte ; le défaut concerne la preuve du dépôt et l'identification d'une éventuelle rectificative. Ce n'est ni une perte des dépôts à la restauration, ni une influence des dépôts sur le calcul : ces deux propriétés tiennent.

Le CHANGELOG décrit effectivement un instantané limité aux résultats et à l'aide 2042. Le constat porte donc sur cette **limite de couverture**, incompatible avec une surveillance case par case de la liasse, et non sur une comparaison arithmétique défectueuse.

### V-03 — La page Liasse omet l'anomalie d'intérêts que le PDF affiche

**Gravité : majeur.** Périmètre B10.

**Scénario reproductible.** Exercice 2026, 1 000 € de loyer, prêt fictif identique à V-01 sans assurance, aucun amortissement. Les douze échéances sont échues ; oublier leur génération, puis clôturer. Consulter `/liasse?annee=2026` et produire le PDF depuis le même objet de liasse.

**Attendu.** Les deux rendus doivent montrer `EMPRUNT_INTERETS` et ses 79,42 € manquants. Si ces intérêts ont été payés comme prévu au tableau, ils doivent être saisis avant de reporter les chiffres : ligne 294 à 79,42 €, résultat LMNP à 920,58 €, 5NA à 921 €. Le tableau seul ne justifie pas de créer automatiquement un paiement.

**Produit exécuté**, sortie `anomalies_rendues` :

```text
codes du modèle = [LOYER_MANQUANT, EMPRUNT_INTERETS]
liasse.conforme = True
page HTTP = 200 ; code EMPRUNT_INTERETS absent ; message absent
PDF : EMPRUNT_INTERETS présent ; mention « état de travail » présente
2033-B : 294 = 0 ; 2042-C-PRO : 5NA = 1000
```

**Localisation.** `modules/liasse.py`, `generer`, **739**, conserve les anomalies à **818**, mais calcule `conforme` à **819** sur les cinq contrôles internes seulement. Le gabarit réel `PAGE_LIASSE`, `modules/pages.py`, **1490**, affiche « CONFORME » à **1554–1556** sans restituer `L.anomalies`. Ce gabarit supplémentaire est présent dans le dépôt et a été exécuté. `modules/liasse_pdf.py`, `generer_pdf`, **145**, restitue correctement les anomalies à partir de **508**.

**Conséquence.** Sur la page qui sert au report, **79,42 € d'intérêts potentiellement omis en ligne 294** ne sont pas signalés malgré leur détection par le moteur ; pour des échéances effectivement payées, **5NA serait majorée de 79 € après arrondi** dans cet exemple. L'erreur d'omission précède l'affichage : le défaut de rendu la masque, il ne la crée pas. La consultation des contrôles ou du PDF permet encore de la repérer.

**Diagnostic amendé.** La présence d'anomalies dans le PDF n'est pas un défaut : le document se présente comme un état de travail à faire valider. Leur suppression reviendrait sur le correctif M-03. Le défaut nouveau documenté ici est la divergence écran/PDF pour les contrôles d'emprunt, pas la réapparition de l'ancien défaut PDF.

## Ce qui a été vérifié et tenu

### Test en or et tests complémentaires

Depuis `compta_lmnp/`, exécution de `.venv/bin/python -m pytest -q tests/test_or_liasses_reelles.py` :

```text
..................                                                       [100%]
18 passed in 0.04s
```

Le fichier est identique à `HEAD`, vérifié en octets. Les 18 réussites comprennent le rejeu réel et les contrôles de prorata ; ce ne sont pas 18 dossiers distincts.

Suite complémentaire : `test_emprunts.py`, `test_recurrentes.py`, `test_suivi_depot.py`, `test_liasse_robuste.py`, `test_import_externe.py` :

```text
278 passed in 2.33s
```

Ces réussites n'annulent pas les trois reproductions adversariales ci-dessus.

### Couverture des demandes A à E

| Demande | Exécution et résultat |
|---|---|
| **A1 — neutralité 8.53.1/actuel** | Trois exercices réels rejoués en chaîne dans chaque version. Aucun écart de valeur dans les champs communs de `liasse.generer`, y compris états 2031, 2033-A/B/C, suivis 39 C et déficits, aide 2042, contrôles et anomalies. Trois ajouts structurels seulement : `avertissements`, `reports.deficits_indisponibles`, `aide_2042c.deficits_indisponibles`. Ils ne modifient aucun chiffre. |
| **A2 — migration et dépôt** | Base démo réellement créée au schéma 9 par la 8.56, migrée au 10 par la 8.57 puis au 11 par l'actuel. Les objets complets de liasse 2025 et 2026 restent égaux, anomalies incluses. Même égalité après dépôt. La simulation par retrait de tables du script principal a également tenu ; la conclusion repose surtout sur la migration historique indépendante. |
| **A3 — libellé frais de garantie** | Charge fictive de 75 € avec l'ancien puis le nouveau libellé de gabarit : chiffres et codes de contrôle identiques ; chaque libellé réellement enregistré apparaît dans le FEC exporté. La recherche de chaînes a bien trouvé des dépendances aux libellés : heuristiques d'intérêts, repérage de DAA de cession, rapprochement d'acquisition, et égalité au libellé par défaut dans `recurrentes.depuis_operation` (225). Aucune ne change le traitement de ce gabarit dans le scénario testé. Il serait faux d'affirmer qu'aucune logique du logiciel n'utilise les libellés. |
| **B4 — douze échéances** | Prêt 1 200 €, 12 %, 12 mois, assurance 2,50 €/mois : intérêts **79,42 € en 294**, assurance **30 € en 242**. Le capital remboursé est **1 200 €**. Les montants du tableau sont en Decimal ; les agrégats concordent au centime. |
| **B5 — capital et bilan** | Aucun débit de charge au titre des 1 200 € de capital ; aucun solde 164 créé. Bilan équilibré, actif net = capitaux propres, avec l'immobilisation fictive de 10 000 € et sa dotation de 1 000 €. |
| **B6 — plafond 39 C** | Loyers 1 000 €, dotation 1 000 €, intérêts 79,42 €, assurance 30 € : plafond **890,58 €**, report **109,42 €**, résultat fiscal **0 €**. Les mêmes intérêts saisis annuellement en 628800 donnent exactement ces mêmes valeurs fiscales. La répartition 242/294 change légitimement. |
| **B6 — deux biens** | Deux loyers de 600 €, deux dotations de 1 000 €, seul le premier bien financé : report global **909,42 €** ; parts **509,42 € + 400 € = 909,42 €**, stock final identique au centime. |
| **B7 — garde préalable** | Les douze échéances sont décochées après saisie manuelle annuelle. Le défaut résiduel après passage outre est V-01. |
| **B8 — frontières** | Deux échéances au 31/12/2026 et au 01/01/2027 : **294 = 12 €** puis **6,03 €**. Restaurer après génération puis rejouer crée **0** échéance ; restaurer avant génération puis rejouer en crée **2**, avec les mêmes montants par exercice. Exercice ouvert seulement au 01/07 : **21,81 €**, égal au tableau de juillet à décembre. |
| **B9 — déblocages successifs** | Cinq saisies manuelles de 20 € en janvier–mai ; tableau bancaire importé à partir de juin ; sept échéances générées, **28,98 €** : ligne **294 = 128,98 €**, `c_emprunt_interets = []`. Les sept échéances sont cochées par défaut. |
| **B10 — contrôle impossible** | Injection SQL de `INVALIDE` dans `emprunt.taux_nominal` : **deux CONTROLE_IMPOSSIBLE/BLOQUANT**, dont le contrôle d'intérêts ; clôture sans forcer **refusée** ; les anomalies sont conservées dans l'objet liasse. Le garde-fou ne transforme pas l'exception en succès. L'écart de rendu ordinaire est V-03. |
| **C11 — ALUR** | Douze charges de 10 €, générées puis, dans une base témoin, saisies manuellement : retraitement automatique **120 €** dans les deux cas. Loyers/dotation 1 000 € : plafond remonté à **1 000 €**, report 39 C nul, résultat fiscal nul ; charge comptable de 120 € conservée en 242. |
| **C12 — TF/CFE mensualisées** | Douze versements fictifs de 10 € déclenchent `ANNUEL_MULTIPLE`, qu'ils soient saisis ou récurrents. Le filtre exclut les opérations `source='emprunt'`, pas les récurrentes. Le contrôle avertit sans modifier les montants : **244 = 120 €**. Appréciation fiscale ci-dessous. |
| **C13 — CFE** | La CFE récurrente reste hors plafond : avec loyers/dotation 1 000 € et CFE 120 €, plafond **1 000 €**, déficit fiscal **120 €**, aide **5NY = 120** ; **243 = 244 = 120 €**. Pour la taxe foncière témoin, plafond **880 €** et report 39 C **120 €**. |
| **D14 — débit du 28** | Mobilier 1 200 €, dix ans, mis en service au 01/01/2021 ; amortissement d'ouverture repris à 900 € au lieu de 600 €. La reprise débite le 281840 de **300 €**, sans charge de l'année. Après clôture avec 100 € de loyer : dotation **120 €**, case **030 = 720 €**, report 39 C **20 €**, résultat fiscal nul. Tous ces chiffres sont identiques à la base témoin ouverte directement à 600 €. Aucune déduction courante de 300 € créée. |
| **D15 — composants** | Trois composants de mobilier de 3 000 € chacun, durées 5/10/15 ans, mise en service au 01/07/2026 : oracle indépendant **184/365**. Dotations exécutées **302,47 / 151,23 / 100,82 €**, conformes à l'oracle ; **2033-C amortissements fin = case 030 = 554,52 €**. |
| **D16 — historique inconnu** | Supprimer le suivi des déficits d'une fixture close : liste des cases antérieures vide, indicateur d'indisponibilité renseigné, total déficits **None**, jamais zéro. Page HTTP 200 et texte du PDF comportent « non calculables » et « non suivi ». Les états 2031 et 2033-A/B/C restent identiques au témoin complet. |
| **E17 — dépôt et restauration** | Loyer 1 000 €, deux dépôts notés ; restauration avant clôture : **deux dépôts conservés**, avertissements d'exercice rouvert. Ajouter 100 € d'assurance et reclôturer : écarts **−100 €** sur le résultat fiscal et 5NA, annoncés avec valeurs déclarées/actuelles. Nouvelle restauration et reconstruction des mêmes comptes : dépôts toujours présents et écarts toujours visibles. Une simple restauration des anciens chiffres annule naturellement leur différence ; le script recrée explicitement la charge pour vérifier la persistance de la comparaison. Limite des cases surveillées : V-02. |

**Précision sur A1 :** `liasse.generer` ne renvoie pas de champ autonome `f2033d`. La comparaison a porté sur toutes ses clés réellement produites ; aucun tableau D artificiel n'a été inventé pour annoncer une comparaison plus large.

**Appréciation fiscale de C12.** Le déclenchement observé correspond au filtre effectivement voulu par le code. Des acomptes mensuels ne sont cependant pas des doublons en raison de leur seul nombre : ils règlent une dette fiscale annuelle. La DGFiP décrit **dix prélèvements de janvier à octobre, puis une éventuelle régularisation**, et non douze mensualités égales comme calendrier universel. Les douze versements du test sont une fixture de calcul. Le contrôle devrait inviter à rapprocher le **total payé de l'avis annuel**, en tenant compte de la régularisation ; effacer onze opérations pour satisfaire l'avertissement serait erroné. Aucune suppression ni erreur monétaire automatique n'a été observée, donc pas de constat chiffré supplémentaire. [DGFiP — prélèvement mensuel CFE et taxes foncières](https://www.impots.gouv.fr/le-prelevement-mensuel-ou-lecheance-de-la-cfe-de-lifer-et-des-taxes-foncieres).

## F — Vérification des sources ajoutées

Le diff avec la 8.53.1 montre **trois entrées nouvelles dans CORPUS**, toutes relatives aux emprunts. Vérification sur les sites officiels le 28 septembre 2026 :

| Référence du corpus | Vérification et portée |
|---|---|
| **CGI, article 39, 1** | Référence valide pour les charges déductibles. La version applicable consultée est en vigueur du 21/02/2026 au 01/01/2027. L'expression du corpus « art. 39-1 » doit se lire **article 39, paragraphe 1**. Elle ne désigne pas un article autonome. [Légifrance, article 39](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000053154402). |
| **BOI-BIC-CHG-50, § 1 et § 10** | Les deux paragraphes existent : le § 1 distingue capitaux propres et dettes envers des tiers ; le § 10 comprend les intérêts bancaires. Référence exacte. Pour documenter complètement les conditions, ajouter le **§ 20** sur la gestion normale et **BOI-BIC-CHG-50-20-10** sur l'intérêt de l'entreprise ; ce complément ne démontre pas une erreur du calcul testé. [BOI-BIC-CHG-50](https://bofip.impots.gouv.fr/bofip/3430-PGP.html/identifiant=BOI-BIC-CHG-50-20160106), [conditions de déduction](https://bofip.impots.gouv.fr/bofip/990-PGP.html/identifiant=BOI-BIC-CHG-50-20-10-20120912). |
| **ANC 2014-03, 1121-1 ; ancien 932-1** | Le renvoi **1121-1** est bien en tête du plan 2025 et du plan 2026 ; **932-1** figure dans le recueil 2024, p. 508. Les comptes 275, 616 et 6611 correspondent aux natures indiquées. Le compte 164 existe également. **Actualisation documentaire à prévoir :** son intitulé 2026 précise « si non-inscrits dans le compte 167 », précision absente de l'intitulé 2025 repris par le corpus. Cela ne change pas le prêt bancaire ordinaire testé et ne démontre aucun écart en euros. [Plan ANC 2025](https://www.anc.gouv.fr/files/anc/files/1_Normes_fran%C3%A7aises/Plans%20comptables/Plan-de-comptes-PCG-2025.pdf), [plan ANC 2026](https://www.anc.gouv.fr/files/anc/files/1_Normes_fran%C3%A7aises/Plans%20comptables/2026/Plan-de-comptes-2026.pdf), [recueil ANC 2024](https://www.anc.gouv.fr/files/anc/files/1_Normes_fran%C3%A7aises/Reglements/Recueils/Recueil%20comptable%20entreprises/2024/Recueil_normes-comptables2024.pdf). |
| **Code de la consommation, L313-25, 3°** | Référence exacte : l'offre à taux fixe comporte un échéancier distinguant capital et intérêts. Elle justifie la provenance du tableau ; elle ne dispense pas de vérifier les paiements réellement intervenus. [Légifrance, L313-25](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000038613861). |
| **Code de la consommation, L314-1** | Référence exacte : le taux effectif global inclut les frais et autres coûts répondant aux conditions du texte. Elle explique pourquoi ce taux ne peut pas remplacer mécaniquement le taux nominal pour calculer les intérêts du tableau. [Légifrance, L314-1](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000032303351). |

Aucun conflit entre ces sources n'a été établi pour les scénarios exécutés. Les comptes sont qualifiés d'après le PCG et la déduction d'après le CGI ; la formulation générale du BOFiP ne commande pas de transformer toute commission bancaire en intérêt au compte 6611. Le plan de comptes donne la nature des comptes, pas une attestation de déductibilité de chaque dépense saisie.

La convention de prorata en jours réels/base 365 est vérifiée contre l'oracle imposé et le test en or ; ces résultats ne sont pas présentés comme la preuve que les textes imposeraient exclusivement cette convention à tout dossier.

## Non vérifiable avec les pièces fournies

- Quel fichier de télédéclaration ou retour EDI permettrait de vérifier les **cases effectivement déposées**, au-delà de la liasse de travail et de son aide au report ?
- Quel artefact distinct doit porter la comparaison du **2033-D**, annoncé néant mais absent comme objet autonome de `liasse.generer` ?
- Quelles pièces permettraient d'établir qu'un excédent d'amortissement historique repris correspond à une erreur de bilan, à une déduction fiscale antérieure indue ou à un simple écart de durée ? Le cas D14 vérifie le traitement logiciel, pas la nécessité de rectifier une déclaration antérieure réelle.
- Quel avis fiscal documenté couvre, pour les situations particulières de l'exploitant, l'affectation professionnelle du prêt, la déductibilité de ses frais et l'historique initial des reports ? Les seuls tableaux d'emprunt et FEC ne suffisent pas à l'établir.

## Hors périmètre

- Les défauts de suppression de composants déjà décrits **U-02/U-03** ne deviennent pas des constats V : la perte d'actif et le résidu de compte 28 ont déjà été chiffrés dans cette passe. Les corrections locales de concurrence ne sont pas certifiées par cet audit fiscal ; elles relèvent de leur propre rejeu et de la passe W.
- Distribution, manifestes, intégrité des paquets, performance, sécurité web et concurrence générale : passe W. La page Liasse a seulement été sollicitée pour vérifier ce que voit le déclarant.
- Aucun dépôt réel, aucune transmission, aucune modification des données comptables de l'auteur. Aucun montant d'impôt sur le revenu ni de prélèvements sociaux calculé.
- Les choix 108000, capital non comptabilisé, ligne 352 nulle, seuil de 5 €, reliquat bancaire accepté avec alerte et génération des seules échéances échues ne sont pas remis en cause.

## Tableau récapitulatif numéroté

| N° | Constat | Conséquence sur les cases nommées | Gravité |
|---|---|---|---|
| V-01 | Double charge après saisie 628800 et génération 661100, rapprochement d'intérêts muet | 242 en trop de 79,42 € ; résultat LMNP −79,42 € ; 5NA −80 € arrondis | majeur |
| V-02 | Instantané du dépôt limité au résultat fiscal | Variations de 100 € en 242 et 294 non signalées ; résultat et 5NA inchangés | majeur |
| V-03 | Anomalie d'intérêts absente de la page, présente dans le PDF | Omission potentielle de 79,42 € en 294 masquée ; 5NA +79 € arrondis si paiements omis | majeur |

## G — Pistes de factorisation : effet sur le risque fiscal

| Piste | Réduirait-elle un risque de chiffre faux ? | Scénario et règle proposée |
|---|---|---|
| **Décision explicite par famille de comptes : ligne 2033-B et statut 39 C** | **Oui, préventivement.** Les comptes 661100 et 616110 sont aujourd'hui correctement traités ; leur absence de la liste des exclusions est normale. | Un nouveau compte de frais de structure de 100 € ajouté sans décision pourrait diminuer le plafond de 100 € au lieu de créer le déficit approprié. Ce scénario futur illustre le risque ; ce n'est pas un défaut observé de ces deux comptes. Une table positive n'aide que si un contrôle compare **tous les comptes de charges réellement présents** aux familles couvertes et signale les restants. Garder l'héritage par préfixe pour les FEC de cabinet, les cas de cession et la justification de chaque exclusion. Fonctions concernées : `fiscal.comptes_hors_plafond_39c` (80), `racines_hors_plafond_39c` (104), `liasse.resultat_2033b` (102). |
| **Périodicité portée par l'opération générée** | **Oui pour la qualité du contrôle, sans effet monétaire direct démontré.** Le seul filtre sur `source='emprunt'` mêle provenance et rythme de paiement. | Les douze CFE de 10 € exécutées suscitent la même alerte qu'une double saisie annuelle. Distinguer nature annuelle de l'impôt et paiement fractionné permet de vérifier l'avis et sa régularisation sans inciter à supprimer des acomptes valides. La périodicité seule ne prévient pas V-01 : il faut aussi rapprocher les intérêts saisis hors tableau et les échéances générées. Fonction concernée : `controles.c_annuel_multiple` (739). |
| **Règle commune de présence des contrôles sur la liasse** | **Oui, directement : V-03.** Elle doit définir à la fois les contrôles retenus et leur restitution par chaque rendu. | Les 79,42 € manquants sont détectés mais absents du HTML. Déclarer une portée « chiffres/préparation de liasse » et une portée « suivi administratif » : les premiers restent visibles dans l'état de travail écran/PDF ; les seconds restent hors calcul et hors objet fiscal. Tester les deux rendus depuis le même modèle. Conserver les contrôles des dépôts hors moteur préserve la neutralité déjà démontrée. Fonctions concernées : `liasse._anomalies_du_moteur` (308), `liasse.generer` (739), `liasse_pdf.generer_pdf` (145), `depots.controler` (317). |

Une priorité supplémentaire ressort de V-02 : **figer les cases réellement déclarées**, avec version de structure, puis calculer leurs différences. Une comparaison parfaite de deux seuls résultats ne peut signaler un reclassement que l'instantané n'a pas conservé.
