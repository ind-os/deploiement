# deploiement

L'outil de déploiement d'Indos. Il vit sur une machine Ubuntu, reçoit un OS par `git push`, le construit, le met en service à ses adresses et le tient. Il ne sait rien du code de l'OS : un fichier, `os.toml`, lui dit comment le construire et le lancer.

Sur l'ordinateur, il suffit de `git` et `ssh`. Rien ne s'y installe, et aucun hébergeur Git n'est nécessaire.

## L'installer sur une machine

Sur une machine Ubuntu 24.04 ou plus récente, en root, avec la clé publique SSH de qui tient la machine :

```bash
sudo git clone https://github.com/ind-os/deploiement /opt/deploiement
sudo /opt/deploiement/bin/deploiement installer "ssh-ed25519 AAAA… manu"
```

L'installation pose Caddy, Postgres et mise quand ils manquent, le compte `deploiement`, par qui tout entre, et autorise la clé donnée. Rejouée, elle remet chaque chose en place sans rien perdre ; elle met l'outil à jour après `sudo git -C /opt/deploiement pull`.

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

Une page HTML seule tient en une ligne : `servir = "."`. Un dossier servi qui contient un lien vers l'extérieur du dépôt refuse la version.

**Les outils de l'OS** se déclarent dans un `mise.toml`, à côté : `node = "24"`, `python = "3.13"`. mise les installe sous le compte de l'OS, et chaque commande d'`os.toml` se joue avec eux. La machine n'a aucun runtime à elle ; seule la section `[tools]` du fichier compte, et l'outil ne donne jamais l'accord de mise à ce qui exécuterait du code.

**L'environnement de l'OS** porte, pour chacune de ses commandes :

- `PORT`, le port de l'OS, le même d'une version à l'autre ;
- `DATABASE_URL`, quand il veut une base : `postgresql://os-<os>@%2Fvar%2Frun%2Fpostgresql/os-<os>`, sans aucun secret ;
- `ADDRESSES`, l'origine de chaque adresse en paires `nom=https://domaine` séparées par des virgules ; l'origine seule pour un OS à une seule adresse, sans nom ;
- ses secrets ;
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
ssh deploiement@<machine> monos revenir                             # la version précédente, sans la reconstruire
ssh deploiement@<machine> monos revenir --avec-la-base              # avec la base d'avant sa bascule
```

- **Un nom d'OS** est fait de minuscules, de chiffres et de tirets, 28 au plus.
- **Une adresse** n'appartient qu'à un seul OS de la machine. Un OS dont `os.toml` nomme ses adresses ne pose que ces noms. Poser une adresse relance l'OS.
- **Un secret** est un nom en majuscules et une valeur sur une ligne. Poser ou retirer un secret relance l'OS. Les noms que l'outil donne, `PORT`, `DATABASE_URL`, `ADDRESSES` et les autres, ne se posent pas.
- **`revenir --avec-la-base`** perd ce qui a été écrit dans la base depuis la bascule. La branche `main` de la machine revient au commit remis.

## Mettre en service

```bash
git remote add mamachine deploiement@<machine>:monos
git push mamachine main
```

Le push se met en service avant que la branche de la machine n'avance, et sa réponse dit chaque étape :

1. **La version se construit à côté**, dans son propre dossier, par `construire`. L'ancienne continue de servir.
2. **La bascule** : arrêt de l'ancienne, copie de la base, `avant`, démarrage de la nouvelle par `lancer`, et vérification qu'elle écoute sur `$PORT`, en deux minutes au plus.
3. **Si une étape échoue**, la base d'avant revient, l'ancienne version repart, et le push est refusé.

Un OS qui sert un dossier bascule sans arrêt. La branche `main` de la machine ne s'efface pas, et seules les branches se poussent. Les trois dernières versions restent sur la machine, avec la copie de la base que chacune servait.

## La base

Un OS qui dit `base = "postgres"` a sa base, `os-<os>`, créée au premier push. Son rôle Postgres porte le nom de son compte Unix, en est le seul propriétaire, et y entre par le socket de la machine, sans mot de passe. Aucun autre OS ne s'y connecte. Le schéma et les migrations restent à l'OS : `avant`, ou son démarrage.

## Les clés

Chaque clé autorisée sur le compte `deploiement` porte sa commande forcée, avec un niveau et une portée :

- **tenir** joue tous les gestes ; **livrer** pousse ;
- une clé vaut pour toute la machine, ou pour un seul OS ; seule une clé qui tient la machine crée un OS.

La clé donnée à l'installation tient la machine.

## Sur la machine

```text
/opt/deploiement                    une copie Git de ce dépôt : le code qui tourne
/srv/deploiement/.ssh               les clés du compte deploiement, que seul root écrit
/srv/deploiement/<os>/depot.git     le dépôt nu de l'OS
/srv/deploiement/<os>/versions      ses versions, une par commit, au compte os-<os>
/srv/deploiement/<os>/courante      le lien vers la version en service
/srv/deploiement/<os>/servi         le lien vers le dossier qu'elle sert, pour un OS qui sert un dossier
/srv/deploiement/<os>/donnees       le dossier gardé d'une version à l'autre, que donnees relie dans chaque version
/srv/deploiement/<os>/compte        le dossier du compte os-<os> : ses outils, installés par mise, et ses caches
/etc/deploiement/<os>/              ses adresses, son port, ses secrets, l'historique de ses mises en service
/etc/caddy/deploiement/<os>.caddy   ses adresses dans Caddy
deploiement-<os>.service            le programme systemd d'un OS qui se lance
```

Chaque OS a son compte Unix, `os-<os>`, sous lequel se lit, se construit et tourne tout ce qui vient de son dépôt. Son fichier de secrets n'est lisible que par root et par lui. Le compte `deploiement` reçoit les push et passe en root par le seul programme de l'outil, pour un geste ou une mise en service, qu'il vérifie à nouveau.

## Développer l'outil

`python3 -m unittest` joue les tests. Le [CLAUDE.md](CLAUDE.md) dit comment y travailler et ses règles.
