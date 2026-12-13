# deploiement

L'outil de déploiement d'Indos. Il vit sur une machine Ubuntu, reçoit un OS par `git push`, le construit, le met en service à ses adresses et le tient. Il ne sait rien du code de l'OS : un fichier, `os.toml`, lui dit comment le construire et le lancer.

Sur l'ordinateur, il suffit de `git` et `ssh`. Rien ne s'y installe, et aucun hébergeur Git n'est nécessaire.

## L'installer sur une machine

Sur une machine Ubuntu 24.04 ou plus récente, en root, avec la clé publique SSH de qui tient la machine. Le pare-feu de l'hébergeur (groupe de sécurité chez Infomaniak, pare-feu chez Hetzner) n'ouvre que les ports 22, 80 et 443 : un OS qui écoute sur toutes les interfaces ne répond alors que par Caddy, en HTTPS.

```bash
sudo git clone https://github.com/ind-os/deploiement /opt/deploiement
sudo /opt/deploiement/bin/deploiement installer "ssh-ed25519 AAAA… manu"
```

L'installation pose Caddy, Postgres, restic et mise quand ils manquent, le compte `deploiement`, par qui tout entre, les timers de la sauvegarde et de la surveillance, et autorise la clé donnée. Postgres vient du dépôt du projet PostgreSQL, à sa dernière version : elle lit la copie d'une base de toute version plus ancienne. Les mises à jour de sécurité de Caddy, de Postgres et de mise s'installent seules, comme celles d'Ubuntu ; une nouvelle version majeure de Postgres, jamais. Rejouée, elle remet chaque chose en place sans rien perdre ; elle met l'outil à jour après `sudo git -C /opt/deploiement pull`.

## Le fichier de l'OS

Un OS est un dépôt Git qui porte, à sa racine, un `os.toml`. Tout y est facultatif, sauf `lancer` ou `servir` :

```toml
construire = "make"            # construit une version, dans son dossier
avant      = "./migrer"        # se joue avant chaque démarrage, l'ancienne version arrêtée
lancer     = "./serveur"       # démarre l'OS, qui écoute sur $PORT
servir     = "public"          # à la place de lancer : un dossier servi tel quel, sans programme
demo       = "./remplir"       # remplit la base vide d'un aperçu
dev        = "./serveur --dev" # le développement, à chaud
base       = "postgres"        # l'OS veut une base
donnees    = "stockage"        # un dossier gardé d'une version à l'autre
adresses   = ["backoffice", "site"]  # le nom de chaque adresse d'un OS qui en a plusieurs
```

Une page HTML seule tient en une ligne : `servir = "."`. Le dossier servi peut naître de `construire`, `servir = "dist"` par exemple : une fois construit, root le copie, sans suivre aucun lien, et Caddy sert la copie. Un lien qui sort du dossier servi refuse la version.

**Les outils de l'OS** se déclarent dans un `mise.toml`, à côté : `node = "24"`, `python = "3.13"`. mise les installe sous le compte de l'OS, et chaque commande d'`os.toml` se joue avec eux. La machine n'a aucun runtime à elle ; seule la section `[tools]` du fichier compte, et l'outil ne donne jamais l'accord de mise à ce qui exécuterait du code. Un outil dont l'éditeur refuse le téléchargement à l'adresse IPv6 de la machine, Go depuis certains hébergeurs, ne s'installe pas, et `mise.toml` n'y peut rien : la machine le reçoit une fois réglée pour sortir en IPv4 d'abord, par la ligne `precedence ::ffff:0:0/96  100` de son `/etc/gai.conf`.

**L'environnement de l'OS** porte, pour chacune de ses commandes :

- `PORT`, le port de l'OS, le même d'une version à l'autre ;
- `DATABASE_URL`, quand il veut une base : `postgresql://os-<os>@%2Fvar%2Frun%2Fpostgresql/os-<os>`, sans aucun secret ; celle d'un aperçu vise sa base à lui ;
- `ADDRESSES`, l'origine de chaque adresse en paires `nom=https://domaine` séparées par des virgules ; l'origine seule pour un OS à une seule adresse, sans nom ;
- ses secrets : ceux du service, ou ceux des aperçus pour un aperçu ;
- `HOME`, `USER`, `PATH` et `LANG`.

## Les gestes

Tout passe par une seule entrée, `ssh deploiement@<machine>`. `aide` dit les gestes :

```bash
ssh deploiement@<machine> aide
ssh deploiement@<machine> monos creer                               # crée l'OS : son compte, son dépôt, ses dossiers
ssh deploiement@<machine> monos adresse poser monos.exemple.ch      # Caddy prend le certificat
ssh deploiement@<machine> monos adresse poser site=site.exemple.ch  # l'adresse site d'un OS qui nomme les siennes
ssh -t deploiement@<machine> monos secret poser SMTP_MOT_DE_PASSE   # la valeur se tape masquée
echo "$VALEUR" | ssh deploiement@<machine> monos secret poser SMTP_MOT_DE_PASSE
ssh deploiement@<machine> monos secret lister                       # les noms, jamais les valeurs
ssh deploiement@<machine> monos secret retirer SMTP_MOT_DE_PASSE
ssh deploiement@<machine> monos adresse poser --apercus apercus.exemple.ch  # le domaine des aperçus
echo "$VALEUR" | ssh deploiement@<machine> monos secret poser --apercus SMTP_MOT_DE_PASSE
ssh deploiement@<machine> monos apercu ouvrir ma-branche            # l'OS de la branche, construit
ssh deploiement@<machine> monos apercu ouvrir ma-branche --a-chaud  # le même, à chaud
ssh deploiement@<machine> monos apercu fermer ma-branche
ssh deploiement@<machine> cle autoriser livrer "ssh-ed25519 AAAA… robot"   # pour toute la machine
ssh deploiement@<machine> monos cle autoriser tenir "ssh-ed25519 AAAA… alice"  # pour monos seul
ssh deploiement@<machine> cle lister                                # empreinte, niveau et portée de chaque clé
ssh deploiement@<machine> cle retirer SHA256:…
ssh deploiement@<machine> etat                                      # l'état de chaque OS et de la machine
ssh deploiement@<machine> monos erreurs                             # les erreurs des dernières 24 heures
ssh deploiement@<machine> monos erreurs ma-branche                  # celles d'un aperçu
ssh deploiement@<machine> monos revenir                             # la version précédente, sans la reconstruire
ssh deploiement@<machine> monos revenir --avec-la-base              # avec la base d'avant sa bascule
ssh deploiement@<machine> monos relancer                            # redémarre l'OS ; relancer ma-branche, un aperçu
pg_dump -Fc mabase | ssh deploiement@<machine> monos importer base  # remplace la base par cette copie
tar -C /chemin/du/dossier -c . | ssh deploiement@<machine> monos importer donnees  # remplace le dossier donnees
ssh deploiement@<machine> monos retirer monos                       # efface l'OS de la machine ; son nom se répète
```

- **Un nom d'OS** est fait de minuscules, de chiffres et de tirets, 28 au plus.
- **Une adresse** n'appartient qu'à un seul OS de la machine. Un OS dont `os.toml` nomme ses adresses ne pose que ces noms. Poser une adresse relance l'OS.
- **Un secret** est un nom en majuscules et une valeur sur une ligne. Poser ou retirer un secret relance l'OS. Les noms que l'outil donne, `PORT`, `DATABASE_URL`, `ADDRESSES` et les autres, ne se posent pas.
- **Deux jeux de secrets** vivent côte à côte : celui du service, et celui des aperçus, que `--apercus` désigne. Un aperçu ne lit jamais les secrets du service. Poser ou retirer un secret des aperçus relance chacun.
- **`retirer`** efface l'OS de la machine : son programme, ses adresses, ses bases, ses aperçus, ses dossiers, ses réglages et les clés qui ne valent que pour lui. Ses sauvegardes restent dans leur dépôt. Rejoué après un échec, il reprend où il s'est arrêté.
- **`relancer`** redémarre un OS arrêté ou figé, et attend qu'il réponde ; une clé qui livre le joue.
- **`revenir --avec-la-base`** perd ce qui a été écrit dans la base depuis la bascule. La branche `main` de la machine revient au commit remis.
- **`importer base`** lit sur l'entrée standard une copie au format de `pg_dump -Fc`, d'un Postgres de même version ou plus ancien ; **`importer donnees`**, une archive tar du contenu d'un dossier. Chacun se joue comme `restaurer` : la copie se lit à côté, l'OS tournant encore, et une copie illisible le laisse tel qu'il était ; puis l'OS s'arrête, sa base ou son dossier `donnees` est remplacé, et la version en service repart, après `avant` pour une base. Un OS sans version reçoit ses imports avant son premier push, qui les retrouve.
- **Une copie importée vient d'ailleurs** : `pg_restore` la lit sous le compte de l'OS, sans ses propriétaires ni ses droits, et l'archive s'ouvre sous ce compte, dans un dossier à côté. Le `/` de tête de ses noms s'ôte ; un nom qui porte `..`, un lien qui sort du dossier ou un fichier spécial la refusent, et rien n'y garde de propriétaire ni de bit setuid.

## Mettre en service

```bash
git remote add mamachine deploiement@<machine>:monos
git push mamachine main
```

Le push se met en service avant que la branche de la machine n'avance, et sa réponse dit chaque étape :

1. **La version se construit à côté**, dans son propre dossier, par `construire`. L'ancienne continue de servir.
2. **La bascule** : arrêt de l'ancienne, copie de la base, `avant`, démarrage de la nouvelle par `lancer`, et vérification qu'elle écoute sur `$PORT`, en deux minutes au plus.
3. **Si une étape échoue**, la base d'avant revient, l'ancienne version repart, et le push est refusé.

Un OS qui sert un dossier bascule sans arrêt. La branche `main` de la machine ne s'efface pas, et seules les branches se poussent. Un push de plusieurs branches met `main` en service après leurs aperçus : un aperçu qui échoue la laisse telle qu'elle tournait. Les trois dernières versions restent sur la machine, avec la copie de la base que chacune servait.

## La base

Un OS qui dit `base = "postgres"` a sa base, `os-<os>`, créée au premier push, ou par `importer base`. Son rôle Postgres porte le nom de son compte Unix, en est le seul propriétaire, et y entre par le socket de la machine, sans mot de passe. Aucun autre OS ne s'y connecte. Le schéma et les migrations restent à l'OS : `avant`, ou son démarrage.

## Les sauvegardes

L'outil sauvegarde ce que Git ne porte pas : la base, le dossier `donnees`, les deux jeux de secrets et les adresses. Il les envoie par restic dans un bucket S3, hors de la machine, chiffrés par la clé de l'OS, tirée à sa création. Chaque nuit, un timer sauvegarde chaque OS qui a une destination et que cette machine a déjà sauvegardé une fois, et garde 7 jours, 4 semaines et 12 mois. Sans destination, rien n'est sauvegardé, et `etat` le dit.

```bash
echo "$IDENTIFIANT
$SECRET" | ssh deploiement@<machine> monos sauvegarde poser s3:https://s3.exemple.ch/sauvegardes/monos
ssh -t deploiement@<machine> monos sauvegarde poser s3:https://s3.exemple.ch/sauvegardes/monos   # les accès se tapent masqués
ssh deploiement@<machine> monos sauvegarde cle        # la clé qui chiffre les sauvegardes, pour le coffre de l'entreprise
ssh deploiement@<machine> monos sauvegarder           # une sauvegarde, tout de suite
ssh deploiement@<machine> monos sauvegarde            # la destination, la dernière sauvegarde, les instantanés
ssh deploiement@<machine> monos restaurer             # la dernière sauvegarde ; ou restaurer <instantané>
```

- **`sauvegarde poser`** crée le dépôt restic s'il n'existe pas, et y fait aussitôt la première sauvegarde. D'un dépôt qui existe, il vérifie que la clé de l'OS l'ouvre, et la machine n'y sauvegarde qu'après un premier `sauvegarder` joué sur elle : deux machines n'écrivent dans un même dépôt que si on l'a décidé. `etat` alerte tant qu'elle manque.
- **`pg_dump` et `pg_restore`** se jouent sous le compte de l'OS, jamais en superutilisateur.
- **`restaurer`** remplit d'abord une base à côté, l'OS tournant encore : une copie illisible le laisse tel qu'il était. Puis il arrête l'OS, remplace sa base, remet `donnees`, les secrets et les adresses, joue `avant` et redémarre la version en service. Ce qui a été écrit depuis la sauvegarde est perdu. Si l'une de ces étapes échoue, la version en service repart, et le refus dit ce qui est remis et ce qui ne l'est pas : une base déjà remplacée le reste.
- **Une sauvegarde interrompue**, restic tué en route ou machine morte en pleine sauvegarde, ne bloque ni la suivante ni une restauration : chaque sauvegarde et chaque restauration efface d'abord, par `restic unlock`, les verrous périmés du dépôt, ceux d'un processus mort de cette machine ou vieux de plus de 30 minutes.
- **Restaurer sur une autre machine** est aussi le geste qui déplace un OS. La machine qui le reçoit a le même Postgres, ou un plus récent :

```bash
ssh deploiement@<neuve> monos creer
ssh deploiement@<ancienne> monos sauvegarde cle | ssh deploiement@<neuve> monos sauvegarde cle poser
echo "$IDENTIFIANT
$SECRET" | ssh deploiement@<neuve> monos sauvegarde poser s3:https://s3.exemple.ch/sauvegardes/monos
ssh deploiement@<neuve> monos restaurer
git push deploiement@<neuve>:monos main
ssh deploiement@<neuve> monos sauvegarder           # la machine neuve prend la relève des sauvegardes
```

L'ancienne machine, elle, cesse de sauvegarder l'OS quand il s'y retire : `ssh deploiement@<ancienne> monos retirer monos`.

Ses adresses répondent sur la machine neuve quand leur DNS y mène.

**Reprendre un OS qui tourne ailleurs**, sans sauvegarde de l'outil, passe par une copie de sa base et une archive de son dossier `donnees`, importées avant le premier push : son `avant` joue les migrations sur la base importée.

```bash
ssh deploiement@<machine> monos creer
ssh deploiement@<machine> monos adresse poser monos.exemple.ch
echo "$VALEUR" | ssh deploiement@<machine> monos secret poser SMTP_MOT_DE_PASSE
pg_dump -Fc mabase | ssh deploiement@<machine> monos importer base
tar -C /chemin/du/dossier -c . | ssh deploiement@<machine> monos importer donnees
git push deploiement@<machine>:monos main
```

## L'état et la surveillance

`etat` vérifie, sans rien changer, que chaque OS tourne et répond à chacune de ses adresses, appelée depuis la machine par Caddy et son certificat, et que son nom mène à la machine ; que sa sauvegarde a moins de 26 heures ; que la mémoire disponible dépasse 500 Mo et que le disque est utilisé à moins de 80 %. Il dit ses aperçus sans les compter : un aperçu en panne n'alerte personne. Un OS sans version, qu'aucun push n'a encore mis en service, se dit lui aussi sans compter : ses adresses ne répondent qu'après le premier push. Une mise à jour qui attend un redémarrage de la machine se dit, sans compter : la machine marche, et rien ne la redémarre seule. `<os> etat` ne regarde qu'un OS. Chaque `etat`, et la surveillance toutes les cinq minutes, appellent la racine `/` de chaque adresse : elle ne doit rien écrire.

Toutes les cinq minutes, si la machine va bien, elle appelle l'adresse de surveillance ; sinon elle se tait, et le service de surveillance avertit. Une machine morte se tait aussi. Tout service qui attend un appel HTTP convient, Healthchecks.io par exemple :

```bash
ssh -t deploiement@<machine> surveillance poser       # l'adresse se tape masquée : qui la connaît peut faire croire que tout va bien
ssh deploiement@<machine> surveillance retirer
```

`erreurs` montre ce que le programme d'un OS écrit sur sa sortie d'erreur, et ce que systemd dit de ses pannes, sur les dernières 24 heures. Un programme qui écrit aussi ses journaux ordinaires sur sa sortie d'erreur, comme gunicorn ou le paquet `log` de Go, les y montre tous : il les règle vers sa sortie standard, ou à un niveau plus haut.

## Les aperçus

Un aperçu est l'OS d'une branche, servi à côté de l'OS, pour la voir avant de la fusionner :

- **Son adresse** naît sous le domaine des aperçus de l'OS, que `adresse poser --apercus` pose : `ma-branche.apercus.exemple.ch`, ou `ma-branche.site.apercus.exemple.ch` pour l'adresse `site` d'un OS qui nomme les siennes. Le DNS de ce domaine mène tous ses sous-domaines à la machine.
- **Son nom** est celui de la branche, en minuscules, chaque autre caractère devenu un tiret : `Fix/Envoi_2` donne `fix-envoi-2`. Deux branches qui donnent le même nom ne s'ouvrent pas ensemble.
- **Sa base** naît vide à l'ouverture, et `demo` la remplit. `demo` se joue avant `avant`, sur une base sans aucune table : c'est `demo` qui y crée ce dont il a besoin. Les aperçus d'un OS tournent sous un compte à eux, `ap-<os>`, qui n'entre ni dans la base ni dans les secrets du service.
- **Il suit chaque push de sa branche** : un aperçu construit bascule comme l'OS, et un push refusé le laisse tel qu'il tournait. Effacer la branche sur la machine ferme son aperçu.

**Un aperçu à chaud** tourne par `dev`, dans un dossier que chaque push met à jour sur place : les fichiers de la branche y entrent, ceux qu'elle ne porte plus en sortent, et seul un fichier au contenu changé s'écrit, si bien que `dev` recharge la page en une seconde. Ce que la branche ne suit pas, comme les dépendances installées, reste. `construire` s'y joue à l'ouverture. Seul le lien que donne `apercu ouvrir --a-chaud`, porteur de sa clé, l'ouvre ; il pose un cookie, et sans lui l'aperçu répond 403. Ouvrir l'aperçu sans `--a-chaud` le remet construit.

## Les clés

Chaque clé autorisée sur le compte `deploiement` porte sa commande forcée, avec un niveau et une portée :

- **livrer** pousse, ouvre ou ferme un aperçu, relance, et lit l'état et les erreurs ; **tenir** joue tous les gestes ;
- une clé vaut pour toute la machine, ou pour un seul OS ; `etat` sans OS demande une clé qui vaut pour toute la machine ; seule une clé qui tient la machine crée un OS, pose la surveillance et autorise une clé pour toute la machine ;
- la machine garde toujours une clé qui la tient : la dernière ne se retire pas.

La clé donnée à l'installation tient la machine. Une clé qui livre, celle d'un robot d'intégration continue, ne lit ni ne pose aucun secret, et ne touche pas aux sauvegardes.

## Sur la machine

```text
/opt/deploiement                    une copie Git de ce dépôt : le code qui tourne
/srv/deploiement/.ssh               les clés du compte deploiement, que seul root écrit
/srv/deploiement/<os>/depot.git     le dépôt nu de l'OS
/srv/deploiement/<os>/versions      ses versions, une par commit, au compte os-<os> ; le dossier est à root et
                                    fermé aux autres comptes
/srv/deploiement/<os>/courante      le lien vers la version en service
/srv/deploiement/<os>/servi         le lien vers le dossier qu'elle sert, pour un OS qui sert un dossier
/srv/deploiement/<os>/servis        la copie à root du dossier servi de chaque version, que sert Caddy
/srv/deploiement/<os>/donnees       le dossier gardé d'une version à l'autre, que donnees relie dans chaque version
/srv/deploiement/<os>/compte        le dossier du compte os-<os> : ses outils, installés par mise, et ses caches
/etc/deploiement/<os>/              ses adresses, son port, ses secrets, l'historique de ses mises en service, sa clé
                                    et sa destination de sauvegarde, que seul root lit, et l'heure de la dernière
/etc/caddy/deploiement/<os>.caddy   ses adresses dans Caddy
deploiement-<os>.service            le programme systemd d'un OS qui se lance
/etc/deploiement/surveillance       l'adresse de surveillance, que seul root lit
deploiement-sauvegarde.timer        la sauvegarde de chaque nuit, entre 2 h et 4 h
deploiement-surveillance.timer      le signal, toutes les cinq minutes

/srv/deploiement/<os>/apercus/<aperçu>      les versions d'un aperçu, et chaud/ pour un aperçu à chaud
/srv/deploiement/<os>/compte-apercus        le dossier du compte ap-<os>
/etc/deploiement/<os>/secrets-apercus       les secrets des aperçus
/etc/deploiement/<os>/apercus/<aperçu>/     sa branche, son port, son historique, et la clé d'un aperçu à chaud
/etc/caddy/deploiement/<os>--<aperçu>.caddy ses adresses dans Caddy
deploiement-<os>--<aperçu>.service          son programme systemd
```

Chaque OS a son compte Unix, `os-<os>`, sous lequel se lit, se construit et tourne tout ce qui vient de son dépôt. Son fichier de secrets n'est lisible que par root et par lui ; celui des aperçus, que par root et `ap-<os>`. Le compte `deploiement` reçoit les push et passe en root par le seul programme de l'outil, pour un geste ou une mise en service, qu'il vérifie à nouveau.

## À éprouver

- **Une machine derrière un NAT** : `etat` compare le DNS de chaque adresse aux adresses de ses interfaces, et alerterait sans fin.

## Développer l'outil

`python3 -m unittest` joue les tests. Le [CLAUDE.md](CLAUDE.md) dit comment y travailler et ses règles.
