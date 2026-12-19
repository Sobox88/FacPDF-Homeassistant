# Facture PDF (by JojoDomo)

## Première utilisation
1. Ouvre **Facture PDF** dans le menu latéral.
2. Clique sur **Aperçu avec données fictives** pour voir à quoi ressemble la facture.
3. Renseigne l'en-tête (titre, adresse, logo) et les **tarifs** (prix du kWh, abonnements, prix de l'eau et du gaz).
4. Dans **Énergies**, coche les appareils à faire apparaître. Pour regrouper plusieurs capteurs sur une seule ligne (ex. deux plaques de cuisson), donne-leur **exactement le même nom**.
5. Choisis les **personnes** et les **lumières**, puis clique sur *Récupérer l'historique HA du mois*.
6. Configure le **mail** : choisis ton fournisseur, renseigne identifiant et mot de passe, clique sur *Tester la connexion*.
7. Règle la **mise en page** si besoin, enregistre, puis *Générer le PDF*.

Chaque carte a un badge (✓ configuré / ⚠ à compléter) et un bouton **?** qui explique où trouver l'information.

## Onglets
- **Facture** : rapport, contenu, logement, tarifs (et changements de tarif datés), énergies, groupes d'équipements, présence et lumières, mail, intégration Home Assistant.
- **Mise en page** : nombre de pages, page et **style** de chaque bloc (l'œil ouvre une galerie d'aperçus), thème de couleurs.
- **Bilan** : le 2ᵉ PDF sur 12 à 48 mois.
- **Conseils** : conseils d'économie et répartition des coûts (bêta).
- **Données** : historique disponible, sauvegarde / restauration, export CSV, nettoyage.
- **Aide & à propos** : version, nouveautés, FAQ, journal, diagnostic.

## Langues
L'interface et les PDF existent en français, anglais et allemand. Par défaut l'add-on suit la langue de Home Assistant ; le sélecteur en haut de la page permet d'en changer.

## Sections de la facture
Dans **Contenu de la facture**, active ou désactive : électricité, gaz, eau, solaire, batterie, présence, lumières, faits marquants, variations. Une énergie absente du tableau de bord Énergie de HA est grisée et n'apparaît jamais.

## Mise en page
- **Nombre de pages** : « Auto » répartit les blocs au mieux ; ou impose 1 à 4 pages.
- **Page d'un bloc** : tu peux imposer la page de chaque bloc.
- **Barres de remplissage** : chaque page est évaluée avant génération. Si elle est « resserrée », les graphiques sont réduits mais restent lisibles ; si elle est « très serrée » ou « trop chargée », déplace un bloc ou ajoute une page.

## Variations et faits marquants
Chaque carte (électricité, gaz, eau) affiche discrètement ▲/▼ et un pourcentage par rapport au mois dernier et au même mois de l'an dernier. La comparaison porte sur la consommation **moyenne par jour** (donc valable aussi pour un mois en cours). Une prévision de fin de mois s'affiche si la facture est générée en cours de mois. Les faits marquants sont placés avec le détail du mois.

## Groupes d'équipements
Dans **Énergies**, crée des groupes (« Cuisine », « Buanderie »…) puis choisis le groupe de chaque appareil dans la colonne « Groupe » : les appareils d'un même groupe sont additionnés sur une seule ligne du tableau et du graphique. Quand il y a beaucoup d'appareils (plus de 8 lignes), le tableau passe automatiquement en deux colonnes ; au-delà de 28 appareils, les plus petits sont regroupés en « Autres appareils ».

## Solaire et batterie
La mini colonne à côté de la consommation de chaque jour montre ce que le solaire et la batterie ont **évité d'acheter** : le solaire consommé en direct (production − injection − stockage) et la batterie restituée (surplus solaire stocké, utilisé quand le soleil manque). L'économie estimée est indicative et n'est pas déduite du total.

## Bilan sur plusieurs années (2ᵉ PDF)
Active-le dans la carte « Bilan ». Choisis la période (12, 24, 36 ou 48 mois), le contenu, et le moment d'envoi : une fois par an (avec la facture de décembre), avec chaque facture, ou jamais automatiquement. Tu peux aussi le générer, le télécharger ou l'envoyer à la main, et il apparaît dans l'historique. Le coût est estimé avec tes tarifs actuels (consommation × tarif + abonnement / 12).

## À savoir
- Électricité, gaz, eau, solaire et batterie viennent des statistiques long terme de HA : l'historique du mois est toujours complet.
- Présence et lumières sont **mesurées par l'add-on toutes les minutes** (l'historique de HA est purgé au bout de ~10 jours).
- Le mot de passe SMTP est stocké dans le dossier privé de l'add-on (`/data`) et n'est jamais renvoyé à l'interface.
- Gmail et Outlook demandent un **mot de passe d'application**.
- Les factures générées sont conservées dans l'**historique** (téléchargement et renvoi par mail).

## Conseils d'économie
Section activable (onglet Conseils). Elle utilise les statistiques **horaires** de HA : talon électrique = consommation minimale de chaque jour (médiane du mois) ; appareils en continu = puissance médiane entre 2 h et 5 h ; efficacité solaire = électricité encore achetée entre 11 h et 15 h et part injectée ; sans panneaux, une puissance indicative est proposée (un panneau fournit en moyenne près de la moitié de sa puissance crête) ; eau = débit constant entre 2 h et 5 h (fuite possible) et litres par jour et par personne. Ce sont des estimations indicatives.

## Répartition des coûts (bêta)
Part fixe (consommation de base estimée sur les jours les plus calmes, plus les abonnements) partagée à parts égales entre les **habitants** ; part variable (le reste) répartie selon le temps de présence. Les **invités** paient seulement une part du variable, ou rien. Estimation à discuter entre vous.

## Tarifs par période
Dans « Changements de tarif », ajoute une ligne à chaque changement de prix : elle s'applique à partir du mois indiqué. Les anciennes factures et le bilan utilisent le tarif en vigueur chaque mois.

## Intégration Home Assistant
Si tu l'actives, l'add-on crée après chaque facture les capteurs `sensor.facture_pdf_total`, `…_electricite`, `…_eau` (et `…_prevision` en cours de mois) et peut envoyer une notification à un service `notify.…` (par exemple l'application mobile). Les capteurs sont recréés à chaque facture.

## Sauvegarde
Onglet Données : sauvegarde manuelle ou automatique chaque semaine (les N dernières sont conservées), restauration depuis un fichier ou une sauvegarde enregistrée, export CSV du mois, nettoyage des anciennes mesures et des anciens PDF.
