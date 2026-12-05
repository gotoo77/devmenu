# DEVMENU-HUB-P0.1 — conception et plan de réalisation

Spécification de référence : demande DEVMENU-HUB-P0.1 de la session.
Travail dans le checkout et la branche dédiés fournis, sans commit ni publication.

## Architecture retenue

Serveur HTTP Python stdlib, lié exclusivement à 127.0.0.1:8790, assets locaux
embarqués. Aucune nouvelle dépendance. Réutiliser `core.config.atomic_write` ;
ne pas réutiliser les modèles de menus ni l'exécuteur synchrone pour superviser
des serveurs. Le registre local de confiance décrit uniquement deux adaptateurs
fermés : unité systemd utilisateur et gestionnaire CLI YT Transcript existant.
Pas d'import des commandes des projets. Un framework HTTP ajouterait une
dépendance et son cycle de maintenance ; étendre la TUI mélangerait des contrats
de cycle de vie différents. Ces deux approches sont écartées dans ce périmètre.

Registre `services.json` distinct de `cards.json`, sous XDG_CONFIG_HOME/devmenu-hub.
Schémas version 1 validés strictement, bornés, champs inconnus refusés. Le
navigateur ne peut modifier que la sélection et la présentation des cartes.
Configuration invalide : erreur explicite, aucun remplacement. Installation
locale explicite et idempotente, refus des fichiers existants différents.

Contrôle Host exact, Origin exacte et jeton aléatoire du lancement pour toutes
les mutations. CSP, aucun CORS, pas de cache, DOM via textContent. Le jeton
n'est lisible que depuis la même origine ; les clients locaux de confiance
restent capables d'administrer les services. Le Hub ne possède pas les services
et ne les arrête jamais en quittant. Verrou non bloquant par service, contrôle
borné, états de processus séparés des sondes HTTP locales sans redirection.

## Étapes et preuves

1. Préflight et référence : Git/tag, CI, packaging, configuration/exécuteur,
   scripts/contrats des applications, uv/systemd/ports. Référence historique
   `uv run --locked --extra dev --extra all make check`.
2. Tests puis implémentation de configuration, persistance, initialisation et
   génération/installation de l'unité. Prouver le refus d'entrées inconnues et
   l'absence d'écrasement en cas d'erreur.
3. Tests puis adaptateurs, sorties/logs bornés, timeouts, sonde sans proxy ni
   redirection, verrou par service et conservation des services. Faux exécutables
   et HTTP locaux uniquement dans les tests automatiques.
4. Tests puis routage HTTP, limites de corps, Host/Origin/CSRF, erreurs et
   concurrence. HTML/CSS/JS responsive avec opérations, logs, sélection,
   présentation et polling sans démarrage implicite.
5. Documentation opérateur et scénario WSL/Windows. Validation canonique,
   formatage, wheel/sdist, twine, assets et smoke du wheel installé hors dépôt,
   diff/index/status. Revue indépendante finale. Aucun workflow modifié prévu.

## Préflight observé

HEAD df0401bc3758c5aa1d4ef2c9b520940c53d9a090, tag v1.0.0, arbre propre,
branche feat/devmenu-hub-p01. uv 0.10.9 ; systemd utilisateur running hors sandbox.
Ports 8790/8780/5001 libres à l'inspection. Tous les exécutables et modèle
mentionnés présents. `uv run --offline --no-sync --project ... yt-transcript --help`
fonctionne. Le statut YT utilise 0/1 mais 1 peut aussi indiquer une erreur :
vérifier les messages exacts du contrat avant de conclure arrêté.

## Suivi

- Préflight terminé ; aucune application démarrée, aucune configuration utilisateur modifiée.
- Choix d'exécution : réalisation dans cette session, revue indépendante à la fin.
- Les contrôles réels de cycle de vie restent soumis à une autorisation explicite ;
  les tests automatiques n'agissent jamais sur les services personnels.

## Réalisation et vérification

Étapes 1 à 5 terminées. 335 tests PASS (249 historiques + 86 Hub), couverture
78,76 %, Ruff/Mypy/formatage PASS. Wheel/sdist, Twine, inclusion des assets et
smoke du wheel installé hors dépôt PASS. Smoke Chromium bureau/mobile factice PASS.

Revue indépendante : trois défauts reproduits puis corrigés (isolation du client
de contrôle du groupe terminal, sortie à deadline sans thread survivant, retry
d'une unité failed). Relecture des corrections et tests services PASS. Le test
réel du parseur systemd a ensuite révélé la différence entre WorkingDirectory
(chemin brut) et ExecStart (argv avec guillemets) ; correction et régression PASS.

Autorisation utilisateur reçue pour installer et tester les applications réelles.
Cycles start/logs/restart/stop des deux services, ouvertures des deux pages dans
Chromium Linux, conservation des services et des cartes au redémarrage du Hub :
PASS. Applications restaurées à l'état arrêté initial, cartes restaurées.
Configuration XDG et unité utilisateur installées, aucun enable au boot.
Windows et matrice distante non exécutés. Aucun commit/push/tag/version changé.
