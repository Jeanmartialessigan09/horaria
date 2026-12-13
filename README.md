# Horaria

**Emplois du temps scolaires partagés entre établissements, avec suivi des heures réellement faites.**

Horaria est une application web Django pour les lycées, collèges, instituts et écoles de BTS. Chaque établissement saisit son emploi du temps ; l'inspection voit en un coup d'œil où se trouve un enseignant ou une classe à un moment donné, et combien d'heures ont vraiment été assurées.

L'idée vient d'un enseignant : un inspecteur se déplace parfois pour rien parce que l'enseignant qu'il cherche n'a pas cours, ou est dans un autre établissement. Beaucoup d'enseignants, surtout en BTS, travaillent dans plusieurs écoles à la fois, et personne n'a de vue d'ensemble.

![Emploi du temps d'une classe](docs/captures/classe.png)

## Ce que fait Horaria

- **Plusieurs établissements** dans la même application, chacun avec ses classes, matières, salles, horaires et jours de cours (samedi ou non).
- **Création rapide selon le type** : on choisit école primaire, collège, lycée, lycée technique ou grande école / université / BTS, et Horaria propose les bons niveaux, séries ou filières, les matières et les horaires (pas de « 6e » dans une université : là ce sont « IDA 1 », « FCGE 2 », « Master 1 »…). Un aperçu montre en direct les classes qui seront créées.
- **Enseignants partagés** : un enseignant est identifié par son matricule et peut être rattaché à plusieurs établissements. Son emploi du temps réunit tous ses cours.
- **Saisie simple de la semaine d'un enseignant** : sur sa page, on clique sur une case vide de la grille ; le formulaire s'ouvre avec le jour et l'heure déjà remplis, il reste à choisir la classe et la matière. Un clic sur un cours permet de le modifier ou de le supprimer. Le « service » (qui enseigne quoi à quelle classe, combien d'heures) se crée tout seul. On peut aussi modifier la fiche d'un enseignant ou le retirer d'un établissement (ses cours y sont supprimés, l'historique des pointages est gardé).
- **Tout se supprime** : classes, matières, salles, cours, enseignants et établissements (administrateur), toujours après une page qui dit ce qui disparaîtra avec (pour un établissement, il faut retaper son nom).
- **Saisie sans conflit** : une séance est refusée si l'enseignant a déjà cours au même moment, *y compris dans un autre établissement*, si la classe a déjà cours, ou si la salle est occupée. La vérification se fait dans une transaction avec verrouillage des lignes, pour que deux saisies simultanées ne puissent pas créer un conflit.
- **Grilles imprimables** par classe, par enseignant et par salle (mise en page paysage à l'impression). Chaque cours de la grille est cliquable (classe, enseignant ou modification selon la page).
- **Semaine complète d'un enseignant** pour la direction et l'inspection : tous ses cours de la semaine dans tous ses établissements, ce qu'il fait en ce moment, ses heures par établissement et par jour, ses heures faites du mois et ses absences récentes.
- **Recherche avec propositions** : dès les premières lettres tapées, Horaria propose les enseignants et les classes (sans tenir compte des accents ni des majuscules), limités aux établissements que l'on suit.
- **« Où sont-ils maintenant ? »** : tous les cours en cours, avec le pointage, et une recherche d'enseignant (cours actuel ou prochain cours de la journée). On peut aussi choisir un autre moment.
- **Appel du jour** : la direction pointe chaque séance (fait, enseignant absent, annulé) avec un motif.
- **Suivi des heures** sur une période : heures dues, placées, prévues, faites, taux de réalisation, absences et séances non pointées, pour chaque classe, matière et enseignant.
- **Explication des colonnes du suivi** : chaque titre (dues, placées, prévues, faites, taux…) a une infobulle, et un encadré « Que veulent dire ces colonnes ? » les définit avec un exemple.
- **Rôles** : administrateur (crée les établissements et leurs directeurs ; une école peut n'avoir qu'un seul compte administrateur, par exemple celui de l'inspecteur), direction d'établissement (saisit et gère l'emploi du temps de son ou ses établissements), inspection (voit tous les établissements, même ceux créés après elle, sans rien modifier). Pas de compte enseignant : les enseignants n'ont rien à saisir.
- **Un directeur créé avec chaque établissement** : identifiant fabriqué à partir du nom et mot de passe provisoire affiché une seule fois (jamais mis dans un message ou un cookie, page non gardée en cache), ou choix d'un directeur existant, qui gère alors plusieurs établissements avec le même compte. L'administrateur peut ajouter, retirer ou redonner un mot de passe à un directeur ; chacun peut changer son mot de passe.
- **Page « Accès »** : l'administrateur donne un accès à une autre personne en choisissant son rôle (administrateur, inspection en lecture seule, ou direction des établissements cochés), lui redonne un mot de passe ou coupe son accès (jamais le sien ni celui du dernier administrateur).
- **Aux couleurs de chaque école** : nom, sous-titre, logo (PNG, JPEG ou WebP vérifiés par leur contenu) et couleur principale se règlent dans « Nom, logo et couleur » ; une couleur trop claire pour du texte blanc est refusée. Le même code sert à toutes les écoles : rien de propre à un client n'est écrit dans le programme.

| Où sont-ils maintenant ? | Enseignant dans deux établissements |
|---|---|
| ![Où sont-ils maintenant](docs/captures/maintenant.png) | ![Emploi du temps d'un enseignant partagé](docs/captures/enseignant-partage.png) |

| Conflit refusé à la saisie | Recherche d'un enseignant |
|---|---|
| ![Conflit](docs/captures/conflit.png) | ![Recherche](docs/captures/recherche.png) |

| Création rapide d'un établissement | Liste des enseignants |
|---|---|
| ![Création rapide](docs/captures/nouvel-etablissement.png) | ![Enseignants](docs/captures/enseignants-tous.png) |

| Appel du jour | Suivi des heures |
|---|---|
| ![Appel du jour](docs/captures/appel.png) | ![Suivi des heures](docs/captures/suivi.png) |

## Confidentialité entre établissements

Une direction ne voit que son établissement. Quand elle consulte l'emploi du temps d'un enseignant qui travaille aussi ailleurs, les cours donnés dans l'autre établissement apparaissent seulement comme « Occupé (autre établissement) », sans la classe ni la salle. Un établissement qui n'est pas le sien répond « introuvable » (404) plutôt que « interdit », pour ne pas révéler son existence.

## Choix techniques

- **Django 6.1**, Python 3.13, SQLite en développement, PostgreSQL en production (variable `DB_NAME`).
- Les règles métier sont réunies dans `planning/services.py` (créneaux, conflits, pointage, calcul des heures) ; les vues et formulaires ne font qu'appeler ces fonctions.
- Les droits d'accès sont dans `comptes/acces.py` : un décorateur vérifie l'établissement de l'adresse et le rôle avant chaque vue.
- Un pointage **recopie** l'enseignant, la classe, la matière et l'horaire : l'historique des heures reste juste même si l'emploi du temps change ou si une séance est supprimée.
- La grille de la semaine est en HTML et CSS seulement (positions en pourcentage), sans bibliothèque JavaScript.
- Aucun secret dans le code : tout se règle par `.env` (voir `.env.exemple`). Hors mode développement, l'application refuse de démarrer sans `SECRET_KEY`, et active HTTPS et les cookies sécurisés.

## Tests

133 tests automatiques couvrent les rôles et la page « Accès », l'apparence (couleur trop claire, faux logo, logo trop lourd), le chargement d'une école depuis un fichier, la saisie simple des cours depuis la semaine d'un enseignant, la création rapide avec son directeur (nouveau ou existant, identifiant déjà pris, mot de passe affiché une seule fois), la visibilité de l'inspection, la création rapide selon le type d'établissement, les propositions de recherche (accents, visibilité par établissement), la semaine complète d'un enseignant, les conflits (même enseignant dans un autre établissement, classe, salle, séances qui se touchent, modification d'une séance), les créneaux, les droits de chaque rôle, le pointage (mauvais jour, date future, historique gardé), le calcul des heures, la page « maintenant » et la commande de démonstration.

```bash
python manage.py test
```

## Lancer la démonstration

```bash
python -m venv venv
venv\Scripts\activate            # Windows (sous Linux / macOS : source venv/bin/activate)
pip install -r requirements.txt
copy .env.exemple .env           # puis mettre DEBUG=True
python manage.py migrate
python manage.py donnees_demo
python manage.py runserver
```

Sous Windows, une fois l'installation faite, un double-clic suffit : `lancer-demo.bat` prépare la démonstration si besoin et ouvre le navigateur ; `montrer-sur-telephone.bat` affiche une adresse à ouvrir depuis un téléphone connecté au même Wi-Fi.

La commande `donnees_demo` crée un lycée et un institut de BTS qui partagent des enseignants, place automatiquement tout l'emploi du temps en passant par les mêmes contrôles que la saisie à la main, puis ajoute quatre semaines de pointages. Elle crée les comptes `demo-admin`, `demo-direction` (lycée), `demo-direction-bts` (institut) et `demo-inspecteur` ; leur mot de passe est lu dans `HORARIA_DEMO_MDP` ou tiré au hasard et affiché une seule fois. Elle refuse de tourner sur une base qui contient déjà des données.

## Installer Horaria pour une école

La structure d'une école (nom, couleur, logo, établissements, salles, classes, matières et heures par filière, compte administrateur) se décrit dans un fichier JSON gardé **chez le client**, hors de ce dépôt (modèle : `docs/exemple-structure.json`), puis se charge sur une base vide :

```bash
set SQLITE_PATH=C:\chemin\vers\ecole.sqlite3
python manage.py migrate
python manage.py charger_structure chemin\vers\ecole.json             # structure seule, prête à remplir
python manage.py charger_structure chemin\vers\ecole.json --exemple   # + enseignants et emplois du temps inventés
```

Le mot de passe provisoire de l'administrateur n'est jamais affiché : il est écrit dans `ACCES.txt`, à côté du fichier JSON (ou lu dans `HORARIA_ADMIN_MDP`). Avec `--exemple`, les enseignants sont inventés (numéros `07 00 …` fictifs) et partagés entre les établissements, et chaque cours est placé avec les mêmes contrôles que la saisie à la main.

## Méthode de travail

Projet réalisé avec l'aide de l'IA (Claude Code) : j'ai défini le besoin à partir des difficultés décrites par un enseignant, choisi le périmètre et les règles, puis fait écrire, tester et relire le code étape par étape. Chaque règle importante (conflits, droits, calcul des heures) est vérifiée par des tests automatiques.

## Pistes pour la suite

- Remplacements : proposer un enseignant libre de la même matière quand un collègue est absent.
- Export PDF et Excel des emplois du temps et du suivi des heures.
- Import des classes et des services depuis un fichier Excel.
- Notifications (SMS ou WhatsApp) aux enseignants quand leur emploi du temps change.

---

Jean Martial ESSIGAN · [GitHub](https://github.com/Jeanmartialessigan09)
