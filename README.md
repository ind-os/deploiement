# deploiement

L'outil de déploiement d'Indos. Il vit sur une machine Ubuntu, reçoit un OS par `git push`, le met en service à ses adresses et le tient. Il ne sait rien du code de l'OS : un fichier, `os.toml`, lui dit quoi servir.

Sur l'ordinateur, il suffit de `git` et `ssh`. Rien ne s'y installe, et aucun hébergeur Git n'est nécessaire.

## L'installer sur une machine

Sur une machine Ubuntu 24.04 ou plus récente, en root, avec la clé publique SSH de qui tient la machine :

```bash
sudo git clone https://github.com/ind-os/deploiement /opt/deploiement
sudo /opt/deploiement/bin/deploiement installer "ssh-ed25519 AAAA… manu"
```

L'installation pose Caddy, le compte `deploiement`, par qui tout entre, et autorise la clé donnée. Rejouée, elle remet chaque chose en place sans rien perdre ; elle met l'outil à jour après `sudo git -C /opt/deploiement pull`.

## Le fichier de l'OS

Un OS est un dépôt Git qui porte, à sa racine, un `os.toml`. Une page HTML seule tient en une ligne :

```toml
servir = "."   # le dossier servi tel quel, relatif à la racine du dépôt
```

`servir` nomme un dossier du dépôt ; un lien qui en sortirait refuse la version.

## Les gestes

Tout passe par une seule entrée, `ssh deploiement@<machine>`. `aide` dit les gestes :

```bash
ssh deploiement@<machine> aide
ssh deploiement@<machine> monos creer                               # crée l'OS : son compte, son dépôt, ses dossiers
ssh deploiement@<machine> monos adresse poser monos.exemple.ch      # Caddy prend le certificat
ssh deploiement@<machine> monos adresse poser site=site.exemple.ch  # l'adresse site d'un OS qui nomme les siennes
```

Un nom d'OS est fait de minuscules, de chiffres et de tirets, 28 au plus. Un domaine n'est l'adresse que d'un seul OS de la machine.

## Mettre en service

```bash
git remote add mamachine deploiement@<machine>:monos
git push mamachine main
```

Le push met en service la version poussée avant que la branche de la machine n'avance, et sa réponse dit le résultat. Une version refusée, par un `os.toml` illisible ou un dossier servi qui manque, laisse l'OS tel qu'il tournait, et le push est refusé. La branche `main` de la machine ne s'efface pas, et seules les branches se poussent. Les trois dernières versions restent sur la machine.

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
/srv/deploiement/<os>/servi         le lien vers le dossier qu'elle sert
/etc/deploiement/<os>/adresses      ses adresses
/etc/caddy/deploiement/<os>.caddy   ses adresses dans Caddy
```

Chaque OS a son compte Unix, `os-<os>`, sous lequel se lit et s'extrait tout ce qui vient de son dépôt. Le compte `deploiement` reçoit les push et passe en root par le seul programme de l'outil, pour un geste ou une mise en service, qu'il vérifie à nouveau.

## Développer l'outil

`python3 -m unittest` joue les tests. Le [CLAUDE.md](CLAUDE.md) dit comment y travailler et ses règles.
