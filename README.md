# Facture PDF (by JojoDomo) – add-on Home Assistant

> Une facture mensuelle **faite maison** : chaque mois, un PDF clair et soigné montre ce que la maison a consommé
> (électricité, gaz, eau, solaire, batterie), qui y était, quelles lumières ont veillé… et il part par mail tout seul.

Né d'un script AppDaemon perso, devenu un add-on partageable avec une vraie page de configuration dans Home Assistant.

<p align="center">
  <img src="docs/facture-typique-1.png" width="46%" alt="Facture – page 1">
  <img src="docs/facture-typique-2.png" width="46%" alt="Facture – page 2">
</p>

## ✨ Ce que fait l'add-on

| | |
|---|---|
| ⚡ **Énergies** | Électricité, gaz, eau, solaire, batterie : lus directement dans le **tableau de bord Énergie** de HA (statistiques long terme, donc toujours complètes) |
| 🧩 **Par poste** | Chaque appareil suivi a sa part ; les kWh non suivis apparaissent en hachuré. Renomme ou **regroupe** des appareils (même nom = même ligne) |
| ☀️🔋 **Solaire & batterie** | Mini colonne à côté de la consommation de chaque jour : ce que le solaire (consommé en direct) et la batterie (surplus stocké puis restitué) ont évité d'acheter au réseau |
| ✨ **Faits marquants** | Avec le détail du mois : jour le plus gourmand, jour le plus calme, appareil star, pic d'eau… |
| 📈 **Variations** | Discrètes, dans chaque carte : ▲/▼ et % vs le mois dernier et vs le même mois l'an dernier ; prévision de fin de mois |
| 🗂️ **Groupes d'équipements** | Regroupe plusieurs appareils sur une seule ligne (« Cuisine », « Buanderie »…) ; le tableau passe en 2 colonnes quand il y a beaucoup d'appareils |
| 📊 **Bilan 12 à 48 mois** | 2ᵉ PDF d'une page (optionnel) : coût et consommation par année, courbes année contre année ; peut être joint à la facture chaque mois ou une fois par an |
| 👤 **Présence** | Temps passé à la maison par personne, avec photo HA, anneau et petite phrase d'humeur |
| 💡 **Lumières** | Temps d'allumage par jour et classement des plus allumées |
| 🧱 **Mise en page** | Nombre de pages au choix, bloc par bloc, redimensionnement automatique et alerte « page trop chargée » |
| ✉️ **Mail** | Préréglages Gmail / OVH / Outlook / Free / Orange / iCloud, test de connexion, envoi automatique chaque mois |
| 🗂️ **Historique** | Toutes les factures générées, avec téléchargement et renvoi par mail |

Chaque section s'active ou se désactive : ce qui n'existe pas dans HA (pas de gaz, pas de solaire…) n'apparaît jamais et **la mise en page s'adapte**.

## 🚀 Installation

1. Home Assistant → Paramètres → Applications → Boutique → ⋮ → **Dépôts**
2. Ajouter `https://github.com/Sobox88/FacPDF-Homeassistant`
3. Installer **Facture PDF (by JojoDomo)**, le démarrer, puis ouvrir **Facture PDF** dans le menu latéral.

**Prérequis** : le tableau de bord **Énergie** de HA doit être configuré (compteur réseau, appareils individuels, eau…). Voir [la documentation HA](https://www.home-assistant.io/docs/energy/).

## 🧭 Première utilisation (5 minutes)

1. Clique sur **« Aperçu avec données fictives »** : tu vois la facture sans rien configurer.
2. Renseigne le **titre**, l'**adresse**, le **logo** et tes **tarifs**.
3. Dans **Énergies**, coche les appareils à afficher (boutons *Tout cocher / Tout décocher* et filtre).
4. Choisis les **personnes** et **lumières**, puis *Récupérer l'historique HA du mois*.
5. Règle ta **mise en page** (ou laisse « Auto »).
6. Configure le **mail**, clique sur *Tester la connexion*, puis *Générer le PDF*.

Chaque carte de la configuration a un badge ✓ / ⚠ et un **?** qui explique où trouver l'information.

<p align="center">
  <img src="docs/ui-accueil.png" width="90%" alt="Page de configuration">
</p>

## 📊 Bilan sur plusieurs années

Un second PDF, d'**une seule page** et entièrement paramétrable : période (12, 24, 36 ou 48 mois), contenu (électricité, gaz, eau, solaire, coût estimé, tableau par année) et moment d'envoi (avec chaque facture, une fois par an avec celle de décembre, ou jamais automatiquement). Avec 24 mois ou plus, chaque année est une courbe : on compare d'un coup d'œil.

<p align="center"><img src="docs/bilan-24-mois.png" width="48%" alt="Bilan sur 24 mois"> <img src="docs/bilan-12-mois.png" width="48%" alt="Bilan sur 12 mois"></p>

## 🧱 Mise en page

Choisis le nombre de pages (ou « Auto ») et, si tu veux, la page de chaque bloc. Les barres montrent le remplissage de chaque page ; si ça devient trop serré, l'interface te prévient avant la génération.

<p align="center"><img src="docs/ui-mise-en-page.png" width="75%" alt="Mise en page"></p>

Avec toutes les énergies activées, la facture s'étend sur plusieurs pages :

<p align="center">
  <img src="docs/facture-complete-1.png" width="31%" alt="Toutes énergies – page 1">
  <img src="docs/facture-complete-2.png" width="31%" alt="Toutes énergies – page 2">
  <img src="docs/facture-complete-3.png" width="31%" alt="Toutes énergies – page 3">
</p>

## ⚙️ Comment ça marche

```mermaid
flowchart LR
    HA[(Home Assistant)] -- "WebSocket : tableau de bord Énergie<br/>+ statistiques long terme" --> ADDON
    HA -- "REST : états des personnes et lumières" --> ADDON
    subgraph ADDON[Add-on Facture PDF]
      direction TB
      S[Mesure présence / lumières<br/>toutes les minutes] --> D[(données /data)]
      C[Collecte du mois] --> P[Planificateur de pages]
      D --> C
      P --> R[Rendu PDF<br/>fpdf2 + matplotlib]
    end
    R --> PDF[[Facture PDF]]
    PDF --> M[Mail SMTP]
    PDF --> UI[Aperçu et historique]
```

| Donnée | Source |
|---|---|
| Électricité, gaz, eau, solaire, batterie | Tableau de bord Énergie : `energy/get_prefs` et `recorder/statistics_during_period` |
| Présence, lumières | Mesurées par l'add-on (états `person.*` et `light.*`), car l'historique de HA est purgé après ~10 jours |
| Logo, tarifs, mails, mise en page | Page de configuration (ingress), enregistrés dans `/data` |

Le **planificateur de pages** décrit chaque bloc par une hauteur fixe et une hauteur « redimensionnable » (graphiques, tableaux). Il les répartit sur les pages demandées, réduit uniformément la partie redimensionnable si nécessaire (jusqu'à 70 % en auto, 55 % si le nombre de pages est imposé) et signale les pages trop chargées.

## 🗂️ Structure du dépôt

```text
repository.yaml              dépôt d'add-ons HA
jojo_billing/
  config.yaml                manifeste (ingress, API HA)
  Dockerfile, run.sh         image et démarrage
  icon.png, logo.png         icône et logo de l'add-on
  app/
    main.py                  API FastAPI, tâches de fond (mesure, envoi auto)
    ha.py                    client Home Assistant (REST + WebSocket)
    report.py                collecte, analyses, planificateur de pages, rendu de la facture
    recap.py                 bilan sur 12 à 48 mois (PDF d'une page)
    mailer.py                envoi SMTP, test de connexion, messages d'erreur clairs
    store.py                 configuration et données (JSON)
    index.html               page de configuration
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

Ouvre `http://localhost:8099`. Le bouton **« Aperçu avec données fictives »** génère un PDF sans Home Assistant (il faut `poppler-utils` pour les vignettes d'aperçu).

## 🏷️ Versions

Chaque version est décrite dans le [CHANGELOG](jojo_billing/CHANGELOG.md). Home Assistant installe toujours la dernière ; les versions précédentes restent consultables dans l'historique Git (onglet « Commits » de GitHub) et, quand elles sont publiées, dans les [Releases](../../releases). Pour publier une release : `.\release.ps1` (crée et envoie le tag de la version courante).

## 🤝 Contribuer

Les idées, corrections et retours d'installation sont les bienvenus (issues et pull requests). Pistes :

- Chaudière à bois et température extérieure (présentes dans le script d'origine)
- Part de chacun (répartition entre occupants), budget mensuel avec jauge
- Bilan : comparaison avec la période précédente, export des données en CSV
- Capteur HA « total de la dernière facture » et notification à l'envoi
- Mode noir et blanc pour l'impression, autres langues
- Tests sur d'autres installations de Home Assistant (le projet a surtout été éprouvé sur une seule)

## ⚠️ Limites connues

- La présence et les lumières ne sont connues que depuis l'installation de l'add-on (plus ce que l'historique HA a gardé).
- L'envoi automatique n'a lieu que si l'add-on tourne au moment prévu.
- Le mot de passe SMTP est stocké en clair dans le dossier privé de l'add-on.
- Gaz, solaire et batterie suivent le format du tableau de bord Énergie de HA ; ils ont été testés avec de fausses données.

## 📄 Licence

À choisir (par exemple MIT : sur GitHub, « Add file » → « Create new file » → nom `LICENSE`, puis « Choose a license template »).

---

<p align="center"><img src="jojo_billing/app/assets/jojodomo_gray.png" height="60" alt="JojoDomo"><br><sub>Facture PDF – by JojoDomo</sub></p>
