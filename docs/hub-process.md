# DevMenu Hub : cartes « Processus »

Backend `process` : un programme local lancé et suivi par une **unité transitoire
systemd utilisateur** (`devmenu-proc-<id>.service`). Il apporte au Hub la gestion
start/stop/état/logs d'un programme local, sans shell ni délégation de privilèges.

Cible : WSL/Linux mono-utilisateur, avec `systemd --user` et `/usr/bin/systemd-run`.
Le Hub n'a pas d'authentification locale ; ne pas l'exposer sur un serveur partagé.

## Définition (`services.json`)

```json
{
  "id": "my-daemon",
  "backend": "process",
  "argv": ["/opt/app/bin/daemon", "--serve"],
  "cwd": "/opt/app",
  "env": {"APP_MODE": "dev"},
  "url": "http://127.0.0.1:9000",
  "name": "Démon applicatif",
  "description": "Processus local géré par une unité transitoire.",
  "category": "Outils",
  "icon": "⚙"
}
```

| Champ | Règle |
| --- | --- |
| `argv` | Liste de 1 à 32 textes, `argv[0]` chemin absolu. Aucun shell : `cd`, `nohup`, redirections et `&` ne sont pas interprétés. `$` est pris littéralement (échappé en `$$` pour systemd) et `%` n'est pas développé en spécificateur systemd (vérifié en réel). Le programme doit **rester au premier plan** : un script qui se détache (`nohup ... &`, double fork) est tué par systemd à sa sortie. Pour enchaîner plusieurs commandes, utiliser un script wrapper versionné qui fait `exec` sur le programme. |
| `cwd` | Chemin absolu du répertoire de travail. |
| `env` | Optionnel, 16 variables maximum, noms en `[A-Z][A-Z0-9_]*`. `LD_PRELOAD`, `LD_AUDIT`, `BASH_ENV`, `ENV`, `PATH`, `HOME`, `USER`, `LOGNAME` refusés (garde-fou, pas une garantie : le registre est local et de confiance, `LD_LIBRARY_PATH` reste permis). Les valeurs sont visibles dans `register --dry-run` et dans la ligne de commande de `systemd-run` : ne pas y mettre de secret. |
| `restart` | Optionnel : `"no"` (défaut) ou `"on-failure"` (`Restart=on-failure` de systemd après un crash ; un arrêt demandé depuis le Hub n'est pas relancé). |
| `url` | Optionnel, `http://127.0.0.1:PORT`. Sans URL, seul l'état systemd est observé. |

Volontairement **non pris en charge** : `user`/`su`/`sudo`, passphrases et PTY, détection ou arrêt par
motif de nom de processus (`pgrep`/`kill`), alertes webhook ou mail, boucle de surveillance (watchdog).
Le redémarrage automatique après crash se fait avec `restart: "on-failure"`, géré par
systemd, sans boucle de surveillance ni alertes dans le Hub.

## Comportement

- **Démarrer** : `systemd-run --user --quiet --property=CollectMode=inactive --unit=devmenu-proc-<id> --working-directory=<cwd> --property=Type=exec --property=TimeoutStopSec=10 [--setenv=K=V] -- <argv>`. Un programme introuvable est signalé comme échec ; un programme qui sort avant la dernière lecture d'état (sans `restart`) aussi, mais cette détection est au mieux. Avec `restart: "on-failure"`, un crash immédiat est relancé par systemd : la carte reste alors « en transition » au lieu d'afficher un échec. Idempotent si déjà actif.
- **Arrêter** : `systemctl --user stop`, synchrone ; sans effet si déjà arrêté.
- **Redémarrer** : arrêt, vérification que l'unité n'est plus active, puis démarrage.
- **Statut** : `systemctl --user show`. Une unité arrêtée proprement est collectée : `not-found` signifie « arrêté ». Une unité qui a échoué (code non nul, signal) reste chargée avec l'état `failed` jusqu'au prochain démarrage ou arrêt, et la carte affiche « Erreur » : consulter les logs.
- **Logs** : `journalctl --user --unit`, 100 dernières lignes nettoyées (séquences de contrôle retirées, secrets masqués).
- **Cycle de vie** : le programme appartient à systemd, pas au Hub. Fermer ou redémarrer le Hub ne l'arrête pas.
- Un port qui répond alors que l'unité est arrêtée bloque le démarrage : aucun processus extérieur n'est touché.

## Limites

- **Un seul utilisateur** : le programme tourne sous l'utilisateur du Hub. Les programmes qui exigent
  un autre compte (`su`, `sudo`), des passphrases saisies au démarrage ou un détachement
  (`nohup ... &`) ne sont pas couverts.
- **Linger** : sans `loginctl enable-linger`, le gestionnaire utilisateur systemd, donc ces
  unités, s'arrête avec la dernière session. Le Hub ne l'active jamais ; c'est une action
  explicite de l'utilisateur.
- **Historique d'événements** (start/stop/crash durables) : non fourni, prévu avec la
  persistance du Hub (P0.9, voir [hub-idea-pool.md](hub-idea-pool.md)). En attendant,
  `journalctl --user -u devmenu-proc-<id>` conserve les traces.
- Le Hub n'a pas d'authentification locale : mono-utilisateur uniquement.

## Démarrage du Hub

Si le registre contient au moins une carte `process`, le Hub vérifie que
`/usr/bin/systemd-run` est exécutable et **refuse de démarrer** sinon (y compris au premier
plan). Cette vérification ne prouve pas que `systemd --user` fonctionne : l'état d'une
carte l'indique à l'usage.

## Carte

Les cartes `process` portent la pastille texte « ⚙ Processus », un fond et une bordure
gauche distincts, `data-family="process"` et un `aria-label` « <nom> · processus géré ».
La distinction ne repose pas sur la couleur seule.

## Retour arrière

Un Hub antérieur à cette version rejette un registre contenant `backend: process`
(« Backend inconnu »). Retirer l'entrée avant de revenir en arrière. `schema_version` reste 1.
Les unités transitoires en cours continuent de tourner ; les arrêter avec
`systemctl --user stop devmenu-proc-<id>.service`.

## Enregistrement

Par manifeste ([exemple](../examples/hub/process-manifest.json)) :
`devmenu-hub register fichier.json --dry-run`, puis `--apply`, puis « Recharger le catalogue »
dans le Hub (l'ajout se fait sans redémarrage). L'assistant graphique n'expose pas encore
ce backend (saisie d'`argv` à concevoir) ; hors périmètre de cette première branche.
