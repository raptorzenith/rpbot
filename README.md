# Bot de jeu de rôle Discord

Consulter le [guide KUROBIKA](KUROBIKA.md) avant tout lancement.
Une fiche validée et un placement dans le lieu sont nécessaires pour publier
une action RP. Les messages directs dans les lieux sont contrôlés après envoi.

Le bot est réservé au serveur Discord dont l'ID est défini par
`AUTHORIZED_GUILD_ID` dans `bot.py`. Les commandes slash ne sont synchronisées
que sur ce serveur ; les interactions et messages provenant d'autres serveurs
sont ignorés.

## Préparer le bot Discord

1. Crée une application et un bot dans le [portail développeur Discord](https://discord.com/developers/applications).
2. Dans **OAuth2 > URL Generator**, sélectionne les scopes `bot` et
   `applications.commands`, puis invite le bot sur ton serveur avec les
   permissions minimales du [guide](KUROBIKA.md). Rends le rôle Habitant
   mentionnable si nécessaire.
3. Copie le token du bot et garde-le secret. Ne le partage pas et ne le publie
   pas dans le code.

## Installation et lancement

Python 3.10 ou plus récent est nécessaire.

Avant le lancement, renseigne les IDs Discord des rôles dans la fonction
`configure_role_ids()` de `bot.py` (remplace les valeurs `None` par l'ID du
rôle correspondant ; les IDs déjà renseignés peuvent être conservés ou corrigés).
Pour copier un ID : active le mode développeur de Discord, puis
clic droit sur le rôle dans les paramètres du serveur et sélectionne
**Copier l'identifiant**. Ces IDs sont utilisés pour attribuer les rôles,
mentionner `Habitant` dans les fiches validées et retirer `Visiteur`.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
$env:DISCORD_TOKEN = "colle-ton-token-ici"
py bot.py
```

Le bot crée automatiquement la base SQLite `rpbot.sqlite3` dans le dossier
courant. Pour choisir un autre emplacement, définis `RPBOT_DB_PATH`.
Les changements de statut sont envoyés en message privé au membre et au
développeur indiqué par `DEVELOPER_USER_ID` dans `bot.py` ; les messages privés
doivent être ouverts pour recevoir ces notifications.

## Commandes

- `/fiche creer` : ouvre les 8 pages du modèle de fiche. Après chaque page,
  clique sur **Continuer** pour ouvrir la suivante. À la fin, le bot envoie la
  fiche au salon de réception du staff en statut « En attente ».
- `/fiche modifier` : propose les rubriques de ta fiche. Choisis-en une pour
  modifier uniquement cette partie ; la fiche repasse ensuite en attente de
  validation par le staff. Après validation, la publication existante est mise
  à jour au lieu d'en créer une nouvelle.
- `/fiche voir` : reçoit sa fiche complète en fichier texte privé, avec le
  statut et les informations de validation du staff.
- `/fiche ajouter_image image:<fichier>` : ajoute une image à sa fiche après
  l'avoir créée. Les URL d'images peuvent aussi être inscrites dans la rubrique
  Illustration du formulaire. Les images ajoutées pendant l'attente sont
  également référencées dans la publication finale après validation.
- `/fiche valider member:<membre> [remarks]` : valide une fiche et enregistre
  l'auteur/la date de validation, puis la publie dans le salon final. Le bot
  mentionne le rôle `Habitant` dans la fiche publiée, et attribue aussi ce rôle
  et les rôles correspondant au groupe, à la race/espèce, à l'âge, au sexe et
  au métier indiqués dans la fiche. Configure leurs IDs dans
  `configure_role_ids()` ; le rôle `Visiteur` y est aussi configuré et retiré au
  membre lors de la validation, s'il le possède. Les rôles du Palais restent
  manuels et ne sont pas attribués automatiquement.
- `/fiche a_modifier member:<membre>` : passe la fiche à « À modifier ».
- `/fiche refuser member:<membre>` : refuse la fiche.
- `/fiche supprimer member:<membre> reason:<raison>` : archive la fiche sans
  l'effacer définitivement. La raison est obligatoire et est enregistrée dans
  les remarques de la fiche.
- `/rp action:<texte>` : publie une action dans le canal. Une fiche est requise.
- `/configurer_salon_fiches channel:<salon>` : choisit où publier les fiches
  après validation (salon texte ou forum, réservé aux personnes ayant
  **Gérer le serveur**).
- `/retirer_salon_fiches` : désactive la publication automatique des fiches.
- `/configurer_salon_annonces channel:<salon>` : choisit le salon texte où
  annoncer les nouveaux personnages après validation, avec une mention de leur
  joueur (**Gérer le serveur** requis).
- `/retirer_salon_annonces` : désactive les annonces de nouveaux personnages.
- `/configurer_salon_suppressions channel:<salon>` : choisit le salon texte où
  publier les notifications d'archivage, avec le personnage, le membre et la
  raison (**Gérer le serveur** requis).
- `/retirer_salon_suppressions` : désactive ces notifications.
- `/configurer_reception_fiches channel:<salon>` : choisit le salon texte ou
  forum où le staff reçoit les fiches en attente. Il doit être différent du
  salon final configuré avec `/configurer_salon_fiches`.
- `/retirer_reception_fiches` : désactive la réception automatique.
- `/configurer_rp channel:<salon>` : active le contrôle de lieu et de fiche dans un salon texte ou un forum (réservé aux personnes ayant
  **Gérer le serveur**). Dans un forum, la règle s'applique à tous ses posts.
- `/retirer_salon_rp channel:<salon>` : désactive cette règle dans le salon ou
  le forum.

Le mode supprimer exige **Gérer les messages** dans les lieux concernés.
Pour publier les actions RP, le bot doit avoir **Envoyer des messages** et
**Intégrer des liens**. Dans les salons de réception et de publication, il doit
avoir **Envoyer des messages** ; dans un forum, il lui faut aussi **Créer des
fils publics**, **Envoyer des messages dans les fils** et **Gérer les fils**.
Les forums utilisés pour les fiches doivent avoir les tags `validé` et
`archivé` créés à l'avance. Lorsqu'une fiche est validée, le tag `validé` est
appliqué à son post ; lors de son archivage, il est remplacé par `archivé`.
Il lui faut aussi **Joindre des fichiers** pour ajouter des images. Chaque fiche
publiée mentionne le membre qui l'a créée. Les
statuts possibles sont 🟠 En attente, 🟡 À modifier, 🟢 Validée, 🔴 Refusée et
⚫ Archivée. Les statuts existants sont conservés.

Dans le salon d'annonces configuré, le bot publie un message lors de la
validation d'une fiche, avec le nom du personnage, une mention du membre qui le
joue et un lien direct vers sa fiche publiée. Le bot doit avoir **Envoyer des
messages** dans ce salon.
Lorsqu'une fiche est archivée avec `/fiche supprimer`, une notification
contenant le nom du personnage, le membre concerné et la raison est envoyée dans
le salon configuré avec `/configurer_salon_suppressions`. Configure ce salon
avant d'archiver une fiche.

Pour attribuer les rôles après validation, le bot doit aussi avoir **Gérer les
rôles** et son rôle dans le serveur doit être placé au-dessus des rôles à
attribuer ou retirer, y compris le rôle `Visiteur`. Les âges numériques de 12 à
15 ans, de 16 à 18 ans et de 19 à 24 ans reçoivent leur tranche correspondante ;
à partir de 25 ans, le rôle `25 ans +` est attribué.
Lorsqu'une fiche est validée, le bot définit aussi le pseudo du membre sous la
forme « Prénom Nom ». Il doit avoir **Gérer les pseudos** et son rôle doit être
au-dessus du membre dans la hiérarchie. Discord limite les pseudos à 32
caractères ; en cas de permission manquante ou de nom trop long, la validation
reste effective et le bot indique que le pseudo n'a pas pu être changé.
Pour que la mention du rôle `Habitant` notifie ses membres, ce rôle doit être
mentionnable ou le bot doit avoir la permission **Mentionner @everyone, @here et
tous les rôles**.

La rubrique « Validation du staff » est gérée par le bot : le statut, le membre
qui a validé, la date et les remarques ne sont pas saisis par le joueur. La date
de validation est affichée au format timestamp Discord et s'adapte au fuseau
horaire de chaque utilisateur. Les
fiches complètes dépassant la taille d'un message Discord sont publiées en
plusieurs messages ; les sujets de forum sont créés dans le fil du personnage.
Le salon de réception doit être privé et accessible au staff, puisque les fiches
en attente y sont visibles. Les commandes de modération des fiches nécessitent
**Gérer le serveur**.

La synchronisation des commandes Discord est globale ; leur apparition peut
prendre quelques minutes après le premier démarrage.

## Site web

Le site statique du bot se trouve dans le dossier `web`. Avant de le publier,
renseigne l'identifiant de l'application Discord dans `web/config.js` pour
activer le lien d'ajout. Les pages de conditions d'utilisation et de
confidentialité sont des modèles à vérifier et à compléter, notamment avec les
coordonnées de l'administrateur du bot et la durée de conservation des données.

Pour le prévisualiser localement avec les routes propres (`/tos/` et
`/privacy/`), démarre un serveur statique depuis le dossier du projet :

```powershell
py -m http.server 8000 --directory web
```

Ouvre ensuite `http://localhost:8000`.

Le guide d'utilisation du site est également disponible dans `web/docs/`.
