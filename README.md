# Facture PDF (by JojoDomo) – add-on Home Assistant

> Une facture mensuelle **faite maison** : chaque mois, un PDF clair et soigné montre ce que la maison a consommé
> (électricité, gaz, eau, solaire, batterie), qui y était, quelles lumières ont veillé… et il part par mail tout seul.
> **Français · English · Deutsch** — 46 styles, 5 thèmes de couleurs, conseils d'économie.

Né d'un script AppDaemon perso, devenu un add-on partageable avec une vraie page de configuration dans Home Assistant.

<p align="center">
  <img src="docs/facture-typique-1.png" width="31%" alt="Facture – page 1">
  <img src="docs/facture-typique-2.png" width="31%" alt="Facture – page 2">
  <img src="docs/facture-typique-3.png" width="31%" alt="Facture – page 3">
</p>

## ✨ Ce que fait l'add-on

| | |
|---|---|
| ⚡ **Énergies** | Électricité, gaz, eau, solaire, batterie : lus directement dans le **tableau de bord Énergie** de HA (statistiques long terme, donc toujours complètes) |
| 🧩 **Par poste** | Chaque appareil suivi a sa part ; les kWh non suivis apparaissent en hachuré. Renomme ou **regroupe** des appareils (groupes « Cuisine », « Buanderie »…) ; le tableau s'adapte au nombre d'appareils |
| ☀️🔋 **Solaire & batterie** | Mini colonne à côté de la consommation de chaque jour : ce que le solaire (consommé en direct) et la batterie (surplus stocké puis restitué) ont évité d'acheter au réseau |
| ✨ **Faits marquants** | Jour le plus gourmand, jour le plus calme, appareil star, pic d'eau… |
| 📈 **Variations** | Discrètes, dans chaque carte : ▲/▼ et % vs le mois dernier et vs le même mois l'an dernier ; prévision de fin de mois |
| 💬 **Conseils d'économie** | Talon électrique et appareils qui tournent en continu, efficacité des panneaux solaires (ou puissance conseillée), fuite d'eau possible, litres par personne |
| ⚖️ **Répartition des coûts** *(bêta)* | Part fixe égale entre habitants + part variable selon la présence ; les invités ne paient que le variable (ou rien) |
| 📊 **Bilan 12 à 48 mois** | 2ᵉ PDF d'une page : coût et consommation par année, courbes année contre année ; jointable à la facture |
| 👤 **Présence** | Temps passé à la maison par personne, avec photo HA, anneau et petite phrase d'humeur |
| 💡 **Lumières** | Temps d'allumage par jour, classement, carte de chaleur |
| 🎨 **Styles & thèmes** | 46 styles répartis sur 10 blocs, aperçu de chacun ; 5 thèmes dont un noir et blanc pour l'impression |
| 🌍 **Langues** | Interface **et** PDF en français, anglais et allemand (langue de HA par défaut) |
| 💶 **Tarifs par période** | Chaque changement de prix est daté : les anciennes factures et le bilan gardent le bon tarif |
| 🏠 **Intégration HA** | Capteurs `sensor.facture_pdf_…` et notification sur le téléphone après chaque facture |
| ✉️ **Mail** | Préréglages Gmail / OVH / Outlook / Free / Orange / iCloud, test de connexion, envoi automatique |
| 💾 **Données** | Historique disponible par source, sauvegarde / restauration (manuelle et hebdomadaire automatique), export CSV, nettoyage |
| 🛟 **Aide** | Version, créateur, nouveautés, FAQ, journal, diagnostic à copier, vérification des mises à jour |

Chaque section s'active ou se désactive : ce qui n'existe pas dans HA (pas de gaz, pas de solaire…) n'apparaît jamais et **la mise en page s'adapte**.

## 🚀 Installation

1. Home Assistant → Paramètres → Applications → Boutique → ⋮ → **Dépôts**
2. Ajouter `https://github.com/Sobox88/FacPDF-Homeassistant`
3. Installer **Facture PDF (by JojoDomo)**, le démarrer, puis ouvrir **Facture PDF** dans le menu latéral.

**Prérequis** : le tableau de bord **Énergie** de HA doit être configuré (compteur réseau, appareils individuels, eau…). Voir [la documentation HA](https://www.home-assistant.io/docs/energy/).

## 🧭 Première utilisation (5 minutes)

1. Onglet **Facture** : clique sur **« Aperçu avec données fictives »** pour voir la facture sans rien configurer.
2. Renseigne le **titre**, l'**adresse**, le **logo** et tes **tarifs** (et les changements de tarif datés).
3. Dans **Énergies**, coche les appareils à afficher (boutons *Tout cocher / Tout décocher*, filtre, groupes).
4. Choisis les **personnes** et **lumières**, puis *Récupérer l'historique HA du mois*.
5. Onglet **Mise en page** : nombre de pages, style de chaque bloc, thème.
6. Configure le **mail**, clique sur *Tester la connexion*, puis *Générer le PDF*.

Chaque carte de la configuration a un badge ✓ / ⚠ et un **?** qui explique où trouver l'information.

<p align="center"><img src="docs/ui-accueil.png" width="90%" alt="Page de configuration"></p>

## 🎨 Styles, thèmes et mise en page

Chaque bloc de la facture propose plusieurs styles qui changent le rendu **et** la place occupée. L'œil ouvre une galerie d'aperçus ; la répartition sur les pages est recalculée en direct, avec une barre de remplissage par page et une alerte quand une page est trop chargée.

<p align="center"><img src="docs/ui-mise-en-page.png" width="48%" alt="Mise en page"> <img src="docs/ui-galerie.png" width="48%" alt="Galerie de styles"></p>

<p align="center"><img src="docs/ui-themes.png" width="70%" alt="Thèmes"></p>

<details><summary><b>Voir tous les styles</b></summary>

<p align="center">
<img src="docs/styles-cartes.png" width="95%" alt="Cartes et faits marquants"><br>
<img src="docs/styles-presence-conseils.png" width="95%" alt="Présence, conseils, répartition"><br>
<img src="docs/styles-detail-lumieres.png" width="80%" alt="Détail et lumières"><br>
<img src="docs/styles-graphiques.png" width="95%" alt="Graphiques">
</p>
</details>

## 🌍 Langues

L'interface **et** les PDF sont disponibles en français, anglais et allemand. Par défaut, l'add-on suit la langue de Home Assistant ; le sélecteur en haut de la page permet d'en changer.

<p align="center"><img src="docs/facture-en-1.png" width="31%" alt="English"> <img src="docs/facture-de-1.png" width="31%" alt="Deutsch"></p>

## 📊 Bilan sur plusieurs années

Un second PDF, d'**une seule page** et paramétrable : période (12, 24, 36 ou 48 mois), contenu, style des graphiques et moment d'envoi (avec chaque facture, une fois par an avec celle de décembre, ou jamais automatiquement). Avec 24 mois ou plus, chaque année est une courbe.

<p align="center"><img src="docs/bilan-24-mois.png" width="48%" alt="Bilan sur 24 mois"> <img src="docs/ui-bilan.png" width="48%" alt="Réglages du bilan"></p>

## 💬 Conseils d'économie et répartition (bêta)

Les **conseils** s'appuient sur les statistiques *horaires* de HA : talon électrique (consommation minimale de chaque jour), appareils qui tournent en continu, résidu acheté au réseau en milieu de journée pour juger de l'efficacité de tes panneaux (ou estimer la puissance utile si tu n'en as pas), débit d'eau nocturne constant (fuite ?), litres par jour et par personne. Les hypothèses sont affichées ; ce sont des estimations, pas une étude de dimensionnement.

La **répartition des coûts** est une fonction expérimentale : certains appareils tournent même sans personne et certains membres de la famille ne font que passer, donc une répartition au seul temps de présence serait injuste. Ici, la **part fixe** (consommation de base + abonnements) est partagée à parts égales entre les *habitants*, et seule la **part variable** suit la présence. Les *invités* paient seulement une part du variable, ou rien.

<p align="center"><img src="docs/ui-conseils.png" width="60%" alt="Répartition"></p>

## 💾 Données, sauvegarde et aide

<p align="center"><img src="docs/ui-historique.png" width="48%" alt="Historique disponible"> <img src="docs/ui-sauvegarde.png" width="48%" alt="Sauvegarde"></p>

L'onglet **Données** montre depuis quand HA conserve des statistiques pour chaque source, permet de **sauvegarder / restaurer** la configuration (manuellement ou chaque semaine), d'exporter le mois en **CSV** et de nettoyer les anciennes données. L'onglet **Aide** donne la version, le créateur, les nouveautés, une FAQ, le journal et un bouton **« Copier le diagnostic »** (sans mot de passe ni adresse) à coller dans un ticket GitHub.

<p align="center"><img src="docs/ui-aide.png" width="60%" alt="Aide"></p>

## ⚙️ Comment ça marche

```mermaid
flowchart LR
    HA[(Home Assistant)] -- "WebSocket : tableau de bord Énergie<br/>statistiques (jour / mois / heure)" --> ADDON
    HA -- "REST : états des personnes et lumières" --> ADDON
    subgraph ADDON[Add-on Facture PDF]
      direction TB
      S[Mesure présence / lumières<br/>toutes les minutes] --> D[(données /data)]
      C[Collecte du mois] --> A[Analyses<br/>variations · conseils · répartition]
      D --> C
      A --> P[Planificateur de pages + styles]
      P --> R[Rendu PDF<br/>fpdf2 + matplotlib]
    end
    R --> PDF[[Facture PDF + bilan]]
    PDF --> M[Mail SMTP]
    PDF --> UI[Aperçu · historique]
    ADDON -- "capteurs + notification" --> HA
```

| Donnée | Source |
|---|---|
| Électricité, gaz, eau, solaire, batterie | Tableau de bord Énergie : `energy/get_prefs` et `recorder/statistics_during_period` |
| Conseils d'économie | Mêmes statistiques, au pas horaire |
| Présence, lumières | Mesurées par l'add-on (états `person.*` et `light.*`), car l'historique de HA est purgé après ~10 jours |
| Logo, tarifs, mails, mise en page | Page de configuration (ingress), enregistrés dans `/data` |

Le **planificateur de pages** décrit chaque bloc (dans son style choisi) par une hauteur fixe et une hauteur « redimensionnable ». Il les répartit sur les pages demandées, réduit uniformément la partie redimensionnable si nécessaire (jusqu'à 70 % en auto, 55 % si le nombre de pages est imposé) et signale les pages trop chargées.

## 🗂️ Structure du dépôt

```text
repository.yaml              dépôt d'add-ons HA
release.ps1                  crée le tag de version sur GitHub
jojo_billing/
  config.yaml                manifeste (ingress, API HA)
  Dockerfile, run.sh         image et démarrage
  icon.png, logo.png         icône et logo de l'add-on
  app/
    main.py                  API FastAPI, tâches de fond (mesure, envoi auto, sauvegarde)
    ha.py                    client Home Assistant (REST + WebSocket)
    report.py                collecte, analyses, planificateur de pages, rendu de la facture (tous les styles)
    charts.py                graphiques matplotlib (styles, thèmes)
    tips.py                  conseils d'économie, répartition des coûts
    recap.py                 bilan sur 12 à 48 mois
    theme.py                 thèmes de couleurs
    i18n.py, i18n_pdf.py,    traductions fr / en / de (PDF, mails, API, interface)
    i18n_ui.py
    mailer.py                envoi SMTP, test de connexion, messages d'erreur clairs
    backup.py                sauvegarde, restauration, CSV, nettoyage
    publish.py               capteurs HA et notification
    about.py                 version, nouveautés, vérification des mises à jour
    store.py                 configuration et données (JSON), tarifs par période
    index.html               page de configuration (onglets)
    assets/                  logo JojoDomo (pied de page)
docs/                        captures pour ce README
```

## 🧪 Développer en local

```bash
cd jojo_billing/app
pip install fastapi uvicorn httpx websockets fpdf2 python-multipart matplotlib pillow
export DATA_DIR=./data
export HA_URL=http://IP_DE_HA:8123/api      # optionnel
export HA_TOKEN=<jeton longue durée>        # optionnel
uvicorn main:app --port 8099
```

Ouvre `http://localhost:8099`. Le bouton **« Aperçu avec données fictives »** génère un PDF sans Home Assistant (il faut `poppler-utils` pour les vignettes et la galerie de styles).

### Ajouter un style ou une langue

- **Un style** : ajoute son identifiant dans `STYLES` (`report.py`), sa hauteur dans `describe_blocks`, son dessin dans la méthode `draw_…` du bloc, et son libellé `st.<bloc>.<style>` dans `i18n_ui.py`. L'aperçu de la galerie se génère tout seul.
- **Une langue** : chaque texte est un triplet `(fr, en, de)` dans `i18n_pdf.py` / `i18n_ui.py` ; ajoute un 4ᵉ élément, la langue dans `i18n.IDX` / `LANGS` et ses noms de mois.

## 🏷️ Versions

Chaque version est décrite dans le [CHANGELOG](jojo_billing/CHANGELOG.md) (aussi visible dans l'onglet Aide). Home Assistant installe toujours la dernière ; les versions précédentes restent consultables dans l'historique Git et, quand elles sont publiées, dans les [Releases](../../releases). Pour publier une release : `.\release.ps1`.

## 🤝 Contribuer

Les idées, corrections, traductions et retours d'installation sont les bienvenus (issues et pull requests). Pistes :

- Chaudière à bois et température extérieure (présentes dans le script d'origine)
- Budget mensuel avec jauge, objectif d'économie
- Bilan : comparaison avec la période précédente
- Autres langues (espagnol, italien, néerlandais…)
- Tests sur d'autres installations de Home Assistant (le projet a surtout été éprouvé sur une seule)

## ⚠️ Limites connues

- La présence et les lumières ne sont connues que depuis l'installation de l'add-on (plus ce que l'historique HA a gardé).
- L'envoi automatique n'a lieu que si l'add-on tourne au moment prévu.
- Le mot de passe SMTP est stocké en clair dans le dossier privé de l'add-on.
- Gaz, solaire, batterie et conseils d'économie ont été testés avec de fausses données (pas encore sur toutes les installations).
- La répartition des coûts est en **bêta** : une estimation à discuter, pas une facturation.

## 📄 Licence

À choisir (par exemple MIT : sur GitHub, « Add file » → « Create new file » → nom `LICENSE`, puis « Choose a license template »).

---

<p align="center"><img src="jojo_billing/app/assets/jojodomo_gray.png" height="60" alt="JojoDomo"><br><sub>Facture PDF – by JojoDomo</sub></p>
