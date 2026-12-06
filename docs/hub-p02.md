# DevMenu Hub P0.2 — catalogue local et manifeste

Le Hub accueille un service par enregistrement explicite, sans dépendance ajoutée
au programme intégré. Le langage et l'interface ne déterminent pas l'intégration :
les actions disponibles dépendent du backend effectivement implémenté. P0.2
enregistre uniquement des services **systemd utilisateur** avec une URL HTTP
loopback. L'adaptateur YT Transcript existant reste utilisable dans le registre,
sans import portable ni double supervision.

## Manifeste portable version 1

Placer `.devmenu-hub.json` à la racine du projet. Aucun scan automatique n'existe.
Le chemin passé à `register` désigne exactement le fichier à lire ; le Hub ne
cherche ni commande ni ressource relative à ce fichier.

```json
{
  "schema_version": 1,
  "service": {
    "id": "example-app",
    "backend": "systemd",
    "unit": "example-app.service",
    "url": "http://127.0.0.1:8000",
    "name": "Application exemple",
    "description": "Service local déjà installé",
    "category": "Organisation",
    "icon": "📅",
    "tags": ["Local", "Web"]
  }
}
```

L'exemple versionné est dans `examples/hub/.devmenu-hub.json` du dépôt. Le wheel
l'installe sous `share/devmenu/examples/hub/.devmenu-hub.json` dans son préfixe
d'installation, et cette documentation sous `share/doc/devmenu/`. Le sdist
conserve les chemins du dépôt. Cet exemple ne prouve pas qu'une unité existe.

L'enveloppe contient exactement `schema_version` (entier 1, booléen interdit) et
`service` (un objet unique). Sa version est indépendante de celle du registre.
Tous les champs du service ci-dessus sont requis, sauf `tags` :

- `id` : 1–64 caractères, `[a-z][a-z0-9-]{0,63}`.
- `backend` : exactement `systemd` ; `unit` : au plus 128 caractères,
  `[a-zA-Z0-9][a-zA-Z0-9_.-]*\.service`. Le contrôleur utilise `systemctl --user`.
- `url` : au plus 128 caractères, exactement `http://127.0.0.1:PORT`,
  port 1–65535 écrit sans zéro initial ; aucun chemin, identifiant ou paramètre.
- `name` : 1–200 caractères ; `description` : 1–1000 ; `category` : 1–100 ;
  `icon` : 1–32. Textes non vides, sans caractères de contrôle ; affichés comme
  texte. Noms et présentations historiques ne sont pas normalisés.
- `tags` : liste optionnelle de 0 à 16 chaînes, chacune 1–48 caractères avant
  normalisation, non vide et sans caractères de contrôle. Les espaces sont
  réduits à un seul, les bords supprimés ; dédoublonnage par `casefold`, première
  graphie conservée. Absence équivalente à `[]`. Ces tags sont des métadonnées du
  registre et ne peuvent pas être édités depuis les cartes.

Tout champ inconnu, type incorrect, version inconnue, doublon de clé JSON,
backend non supporté ou dépassement des limites produit un refus (code CLI 1).
Le fichier lu est limité à 65536 octets. Pas de champ futur accepté mais ignoré,
shell, `argv`, interpolation ou plugin dynamique.

## Enregistrement et affichage

Le registre doit déjà exister et être valide. Utiliser `init` uniquement pour une
première installation ; restaurer les fichiers locaux si une configuration
existante est corrompue. Le répertoire par défaut est
`$XDG_CONFIG_HOME/devmenu-hub` (sinon `~/.config/devmenu-hub`). L'override global
`--config-dir` requiert un chemin absolu et se place avant `register`.

```bash
uv run --locked devmenu-hub --config-dir /chemin/absolu/config register /chemin/projet/.devmenu-hub.json --dry-run
uv run --locked devmenu-hub --config-dir /chemin/absolu/config register /chemin/projet/.devmenu-hub.json --apply
uv run --locked devmenu-hub --config-dir /chemin/absolu/config serve
```

Exactement un mode est requis. `--dry-run` affiche la définition technique
normalisée et le verdict AJOUT / NO-OP / REFUS, valide le registre résultant,
sans créer ni modifier de fichier, même auxiliaire. `--apply` recommande un
dry-run préalable mais n'impose aucun dialogue : c'est l'autorisation de lire et
d'enregistrer **le manifeste de cet appel**. Un dry-run antérieur ne vaut pas
autorisation pour une autre version du fichier. Aucun service n'est démarré,
arrêté ou installé ; aucune unité n'est créée, activée ou remplacée. L'unité est
signalée « non vérifiée » ; sa présence n'est pas exigée pour l'enregistrement.

Le même identifiant et la même définition validée sont un NO-OP : aucune
réécriture de `services.json`. Un identifiant avec une autre définition est
refusé. Une même unité systemd ou un même endpoint sous un autre identifiant
est refusé, y compris un endpoint YT Transcript. L'égalité des unités porte sur
leur nom déclaré, pas sur d'éventuels alias systemd. Il n'existe ni `--force` ni
mise à jour implicite. Une collision déclarée n'est pas une occupation réseau :
`register` ne sonde pas les ports et ne tue aucun processus.

Le registre complet et les cartes existantes sont validés avant l'écriture. Le
résultat d'un ajout ne peut dépasser 32 services ou 65536 octets **après
sérialisation JSON indentée en UTF-8, fins de ligne LF sur toutes les plateformes**.
Un NO-OP conserve le fichier valide tel quel sans exiger sa réindentation.
Les autres définitions sont conservées ; les espaces de
mise en forme du registre peuvent changer lors d'un ajout. L'écriture réutilise
`atomic_write` : temporaire dans le même dossier puis remplacement atomique.
Un échec de remplacement conserve le registre précédent.

Un répertoire exclusif `.register.lock` dans la configuration protège toute la
transaction lecture–validation–écriture entre processus `register --apply`.
Une opération concurrente est explicitement refusée ; réessayer après sa fin.
Le verrou est retiré à la sortie normale ou sur exception. Après un arrêt brutal,
il peut rester : vérifier qu'aucun enregistrement n'est en cours avant de le
supprimer manuellement. Aucun déverrouillage automatique. Ce protocole concerne
les enregistrements sur le même répertoire et un système de fichiers local ;
les éditions manuelles doivent se faire sans enregistrement concurrent.
`init` ne réécrit jamais un registre différent et ne sert pas à ajouter un projet.

`cards.json` est préservé **octet pour octet** à l'enregistrement. Fermer puis
relancer le Hub avec la même configuration ; dans « Gérer les cartes », cocher
la nouvelle application et enregistrer. Si `cards.json` est absent, toutes les
applications apparaissent selon le comportement historique. Il n'y a pas de
rechargement à chaud. Retirer une carte n'arrête pas l'application.

La recherche porte sur le nom, la description et la catégorie personnalisés,
et sur les tags affichés (manifeste et personnels), parmi les cartes sélectionnées. Filtres catégorie
et tag se cumulent avec la recherche. Tri par ordre personnalisé (défaut), nom
ou catégorie ; les égalités conservent l'ordre personnalisé. Réinitialiser
restaure les filtres vides et cet ordre. Ces contrôles restent locaux à la page,
sans sauvegarde, requête de contrôle ou polling supplémentaire. Une carte masquée
continue à être observée ; son opération en cours et son résultat restent suivis.

Les anciens fichiers schema 1 sans tags restent lisibles sans migration. Les
cartes conservent leurs personnalisations et acceptent maintenant le champ
optionnel `personal_tags` (voir ci-dessous). Le registre
reste schema 1 avec `tags` optionnel : un ancien Hub P0.1 peut refuser un fichier
qui contient ce nouveau champ. Les anciens registres avec unités ou endpoints
dupliqués restent lisibles par le Hub ; `register` les refuse sans modification
jusqu'à correction locale.

## Clôture UX : tags personnels et aide d'ajout

Les cartes affichent la réunion des tags du manifeste et des tags personnels,
sans doublon de casse à l'affichage (casefold Unicode, y compris Straße/STRASSE
et les variantes de sigma grec) ; la graphie du manifeste est prioritaire.
Le survol d'un tag indique sa provenance ; les tags personnels ont une bordure
pointillée. Recherche et filtre utilisent exactement cette même réunion.
Les applications historiques sans tags n'en reçoivent aucun automatiquement.

Dans « Gérer les cartes », les tags du manifeste sont indiqués en lecture seule.
Le champ « Tags personnels » accepte un tag par ligne (les virgules font partie
du tag). Laisser le champ vide supprime les tags personnels de la carte. Les
lignes vides sont ignorées ; les autres passent par la même validation que les
tags du manifeste : 16 maximum, 48 caractères avant normalisation, espaces
normalisés et dédoublonnage par casefold. Ces tags sont stockés uniquement dans
`cards.json`, sous `personal_tags`, via le PUT `/api/cards` existant. Ils ne
modifient ni le manifeste ni `services.json`. Un doublon personnel d'un tag du
manifeste reste éditable dans ce champ ; supprimer ce doublon conserve le tag
du manifeste. Retirer une carte supprime sa personnalisation, comme en P0.1.

Le champ est optionnel dans schema 1. Les anciens fichiers P0.1/P0.2 restent
lisibles ; aucun fichier n'est réécrit au chargement, et une carte sans tags
personnels conserve l'absence de ce champ à l'enregistrement. Une fois le champ
utilisé (y compris une liste vide après suppression), les anciens exécutables
qui ne le connaissent pas peuvent refuser ce fichier : la rétrocompatibilité
porte sur la lecture des anciennes configurations par le Hub corrigé.
Les limites globales et l'écriture atomique des cartes restent applicables.

Le bouton « Ajouter une application » ouvre une aide intégrée : manifeste
systemd complet à adapter, `register --dry-run`, `register --apply`, arrêt et
relance du processus Hub avec la même configuration, rechargement de la page,
puis sélection dans « Gérer les cartes ». Le terminal est celui de la machine
du Hub (WSL le cas échéant), avec le même préfixe uv et le même `--config-dir`.
Il n'y a pas de formulaire d'enregistrement ni d'exécution de commandes dans
le navigateur. Le registre doit déjà exister ; `init` ne sert pas à ajouter une
application. L'enregistrement ne prépare pas l'unité systemd de l'application.

## Fiche PotoPlanner : prochaine intégration réelle

Observé en lecture seule dans `/home/gduval/dev/PotoPlanner` :

- Python >=3.10, paquet `potoplanner` 0.1.0, FastAPI/Uvicorn, installation locale
  `.venv/bin/python` présente. La présence du venv ne qualifie pas ses dépendances.
- README : installation `python3 -m venv .venv`, activation, puis
  `pip install -e ".[dev]"`. Entrée documentée : `.venv/bin/python -m app.run`
  depuis la racine ; `app/run.py` lance `app.main:app` avec `reload=True`.
- `app/core/config.py` : `POTOPLANNER_HOST=0.0.0.0`, port par défaut 8000,
  SQLite relatif `sqlite:///./potoplanner.db`, configuration par `.env` et
  préfixe `POTOPLANNER_`. Ne pas déduire le port effectivement exécuté de ce défaut.
- `scripts/dev_server.sh` gère déjà un serveur de développement et son PID dans
  `.run/`. Aucun appel de ce gestionnaire n'a été exécuté pendant P0.2.
- Aucune unité `~/.config/systemd/user/potoplanner.service` présente à l'inspection.

L'intégration opérationnelle est donc **non qualifiée** : P0.2 ne fournit pas un
lancement réel immédiatement utilisable. Au jalon suivant, confirmer données,
environnement, dépendances, port libre et état de l'instance existante ; qualifier
une unité utilisateur au premier plan avec son propre répertoire de travail,
écoute 127.0.0.1 et arrêt par cgroup. Choisir explicitement le mode sans reloader
adapté à cette unité, puis arrêter volontairement toute ancienne supervision
avant de confier l'instance à systemd. Ne pas utiliser deux gestionnaires.

Après cette qualification seulement, adapter l'exemple avec `id=potoplanner`,
`unit=potoplanner.service`, l'URL réellement retenue (cible possible
`http://127.0.0.1:8000`), nom PotoPlanner et tags Python/FastAPI/Web, puis suivre
dry-run → apply → relance du Hub → sélection. Aucun fichier PotoPlanner,
environnement personnel ou service réel n'est modifié par cette mission.

## Trajectoire proposée, non implémentée

1. Manifeste et enregistrement local : livré par P0.2 ; qualifier ensuite
   PotoPlanner réellement, avec l'accord d'exploitation nécessaire.
2. Tâches CLI/binaires autonomes, dont GPE Dota Tools si son exécutable réel est
   qualifié : contrat d'argv de confiance, cwd, résultat, code de sortie, logs
   bornés et cycle de vie des tâches. Aucune URL obligatoire. Daemons comme GPE
   Agent : capacités dérivées du backend réel, jamais revendiquées arbitrairement.
3. Images locales : `assets/devmenu-icon.png`, carré PNG 256 × 256 recommandé,
   fallback emoji ; import explicite borné avec validation du contenu/dimensions,
   aucun chemin arbitraire servi par HTTP, SVG actif, CDN ou téléchargement
   distant. Aucun décodeur/pipeline ajouté à P0.2.
4. Version/build info : distinguer version source (Cargo.toml/pyproject.toml),
   HEAD Git et état du working tree, version et commit du binaire installé,
   version réellement exécutée. HEAD Git n'est jamais une preuve du commit de
   build. Valeurs indisponibles = inconnues, avec provenance pour chaque valeur.
   Qualifier un contrat structuré borné (build-info JSON au build) sur de vrais
   programmes Rust et Python ; aucune commande de manifeste exécutée pour ces
   métadonnées, compilation automatique ou requête réseau.
5. Enregistrement graphique sécurisé et persistance du Hub : propositions
   ultérieures à définir et valider, sans ajout de commandes depuis le navigateur
   ni service systemd du Hub dans P0.2.
6. Favoris, regroupements, grille/liste et dernière utilisation locale : prioriser
   selon l'usage. GUI et applications composites (Code Terroir si besoin confirmé)
   restent à étudier ; aucun contrôle Windows/WSLg, Docker Compose ou orchestrateur.

## Validation reproductible

Voir les commandes canoniques et les smokes dans [hub.md](hub.md). Le smoke
navigateur P0.2 enregistre un troisième service factice, recharge le store,
sélectionne sa carte puis exerce le contrôleur générique injecté avec runner et
sonde factices. Il couvre recherche, filtres, tris, reset/vide, tags hostiles
rendus en texte et carte masquée pendant un contrôle réussi ou en erreur. Il
vérifie l'absence de mutation due aux filtres et conserve les tests bureau/mobile
et les actions/logs de P0.1. Les tests de registre utilisent exclusivement des
répertoires temporaires et incluent deux vrais processus CLI concurrents.

Ces preuves ne qualifient ni PotoPlanner, ni un cycle systemd réel, ni les
plateformes Windows/macOS ou leur navigateur. Les invariants loopback,
Host/Origin/CSRF, actions fermées, logs/concurrence bornés et absence de démarrage
par polling restent ceux de P0.1.
