# Changelog
## 0.2.0
- Réécriture : lecture du tableau de bord Énergie, PDF 2 pages, présence avec photos, lumières, logo, envoi automatique.

## 0.2.1
- Nouveau design du PDF (style Jojo Domo : cartes de synthèse, barres hachurées, courbes d'eau, présence en 3 colonnes, graphique des lumières).
- Correction du nom du dépôt GitHub.

## 0.2.2
- Renommage : « Facture PDF (by JojoDomo) ».

## 0.2.3
- Correction : la source « Connexions au réseau » (Linky) du tableau de bord Énergie récent est maintenant lue ; le total électricité n'est plus la somme des appareils.
- Eau : courbe du compteur général + une courbe par appareil d'eau.

## 0.3.0
- Toutes les énergies du tableau de bord Énergie : électricité, gaz, eau, solaire, batterie (mini colonne par jour).
- Choix des sections affichées sur la facture ; la mise en page s'adapte.
- Boutons « Tout cocher / Tout décocher » et filtres, tarifs et abonnements gaz et eau.
- Logo JojoDomo discret en pied de page, icône de l'add-on.

## 0.4.0
- Gestionnaire de pages : nombre de pages, page de chaque bloc, redimensionnement automatique et alerte « page trop chargée ».
- Nouvelles sections : faits marquants, comparaison (mois dernier / an dernier / prévision), évolution sur 12 mois.
- Lumières remontées sur la page 2 quand c'est possible.
- Configuration plus guidée : aides « ? », badges, préréglages mail, test de connexion avec messages clairs, filtres.
- Historique des factures, vignettes d'aperçu des pages, renvoi par mail.
- README illustré.

## 0.5.0
- Variations ▲/▼ et % vs mois dernier / an dernier, discrètes, dans chaque carte (le bloc de comparaison disparaît).
- Faits marquants placés avec le détail du mois.
- Tableau d'électricité adaptatif : tous les appareils listés, 2 colonnes au-delà de 8 lignes, regroupement au-delà de 28 appareils.
- Groupes d'équipements (ex. « Cuisine »).
- Nouveau : bilan sur 12 à 48 mois (2e PDF d'une page), paramétrable, joignable à la facture (chaque mois ou une fois par an), historique et aperçu.
- Solaire/batterie : la mini colonne montre ce qui a été évité d'acheter (solaire consommé + batterie restituée), sans double comptage.
- release.ps1 : tag de version sur GitHub.

## 0.6.0
- Styles par section : cartes (5), graphiques électricité/gaz/eau (6), détail (5), faits marquants (4), présence (4), lumières (5), conseils (3), répartition (2) ; galerie d'aperçus avec l'œil dans l'onglet Mise en page.
- Thèmes de couleurs (turquoise, bleu nuit, vert, orange, noir et blanc pour l'impression).
- Interface et PDF en français, anglais et allemand (langue de HA par défaut).
- Nouveau : conseils d'économie (talon électrique, appareils en continu, autoconsommation et puissance solaire conseillée, fuite d'eau, litres par personne) à partir des statistiques horaires.
- Nouveau (bêta) : répartition des coûts entre habitants (part fixe égale + part variable selon la présence, invités possibles).
- Tarifs par période : les anciennes factures et le bilan utilisent le tarif de chaque mois.
- Capteurs Home Assistant (sensor.facture_pdf_…) et notification sur le téléphone après chaque facture.
- Onglet Données : historique disponible par source, sauvegarde / restauration (manuelle et automatique hebdomadaire), export CSV, nettoyage.
- Onglet Aide : version, créateur, nouveautés, FAQ, journal en fichier, diagnostic à copier, vérification des mises à jour.
- Interface en onglets.
