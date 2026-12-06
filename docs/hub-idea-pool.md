# DevMenu Hub — réserve d'idées

Ces pistes sont toutes **PARKED** : elles ne sont ni engagées ni implémentées
par la clôture P0.2. Leur exploration nécessite un besoin concret confirmé et
une décision de périmètre ultérieure.

| Idée | Statut | Intérêt | Condition concrète d'exploration |
| --- | --- | --- | --- |
| Architecture de plugins | PARKED | Ajouter des intégrations sans multiplier les adaptations dans le Hub. | Plusieurs intégrations réelles exigent les mêmes points d'extension et les limites des backends existants sont reproduites. |
| Moteur générique d'orchestration | PARKED | Coordonner des tâches dépendantes avec un suivi de leur exécution. | Une application réellement intégrée nécessite des dépendances ou un ordre d'exécution que ses outils actuels ne prennent pas en charge. |
| Base de données | PARKED | Structurer les données persistantes et leurs accès concurrents. | Des volumes mesurés ou des conflits d'écriture réels dépassent les capacités des fichiers JSON et de l'écriture atomique. |
| SDK DevMenu Hub | PARKED | Faciliter la production de manifestes et de métadonnées par les applications. | Plusieurs applications intégrées dupliquent une logique stable dont la maintenance justifie une bibliothèque partagée. |
| Migrations de configuration | PARKED | Faire évoluer les schémas tout en préservant les données utilisateur. | Une évolution approuvée ne peut plus être représentée par des champs optionnels compatibles avec la lecture des anciens fichiers. |
| Protocole RPC ou CLI structuré | PARKED | Échanger des commandes, résultats et informations de capacité sans analyser du texte libre. | Une intégration réelle exige un échange structuré que les interfaces actuelles ne permettent pas de qualifier de façon fiable. |
| Framework frontend | PARKED | Faciliter la maintenance d'une interface devenue plus complexe. | Des difficultés récurrentes et mesurées de gestion d'état ou de composants justifient le coût d'une dépendance et d'une migration. |
| Découverte automatique des applications | PARKED | Réduire les étapes manuelles pour trouver les applications intégrables. | L'usage réel montre que l'enregistrement explicite devient un obstacle et qu'un périmètre de découverte borné avec confirmation utilisateur peut être défini. |

## Roadmap indicative

Cette séquence est une proposition, sans engagement d'implémentation dans
P0.2. Chaque étape reste à qualifier avant son lancement.

- **P0.3** : intégration réelle de PotoPlanner.
- **P0.4** : exécutables et tâches autonomes.
- **P0.5** : personnalisation avancée.
- **P0.6** : logos et images.
- **P0.7** : version et Build Info.
- **P0.8** : enregistrement graphique.
- **P0.9** : persistance du Hub.

Voir le [contrat P0.2](hub-p02.md) et le
[rapport de validation et de clôture](hub-p02-validation.md).
