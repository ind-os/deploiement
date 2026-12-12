# L'outil de déploiement

Ce dépôt porte l'outil de déploiement d'Indos : un programme en Python qui vit sur une machine, reçoit un OS par `git push`, le met en service à ses adresses et le tient. Le [README](README.md) dit ce qu'il fait et comment s'en servir.

```text
bin/deploiement   le programme : chaque sous-commande dit en tête ce qu'elle fait
deploiement/      son code, un module par chose
crochets/         les crochets pre-receive et post-receive des dépôts nus de la machine
tests/            ses tests
```

## Travailler

- **`python3 -m unittest`** joue les tests, sur l'ordinateur, avec le Python d'Ubuntu 24.04 ou plus récent.
- **Le code du dépôt est celui qui tourne sur la machine** : `/opt/deploiement` en est une copie Git. Une branche s'y éprouve par `sudo git -C /opt/deploiement checkout <branche>`, puis `sudo /opt/deploiement/bin/deploiement installer`.
- **« Fait » se prouve par le vrai geste**, sur une machine : un OS qui répond à son adresse. Le compte rendu dit ce qui reste non essayé.
- **Le travail se fait par issues et PR.** Une PR se fusionne en squash, sur l'accord de Manu.
- **Un commit par changement qui se tient seul.** Son titre commence par 🤖 et dit, au présent, ce que le dépôt fait après lui ; son corps dit pourquoi. La doc ne décrit que l'état présent.

## Les règles

- **Aucune dépendance** : la bibliothèque standard de Python et ce qu'Ubuntu livre. L'outil repose sur systemd, Caddy, Postgres, restic et mise.
- **L'outil ne sait rien du code d'un OS.** Chercher `npm`, `node`, `github`, `modules` ou `sites` dans `bin/` et `deploiement/` ne trouve rien ; un test le vérifie. Chaque clé d'`os.toml` se décrit sans un mot d'un framework.
- **Le texte venu d'un dépôt ou d'un geste n'est jamais exécuté en root.** Le contenu d'un dépôt se lit et se joue sous le compte de son OS. Un nom d'OS, de branche, de secret ou de domaine se valide avant de servir.
- **Un push refusé laisse l'OS tel qu'il tournait.** La branche de la machine porte toujours ce qui tourne.
- **Un OS d'une machine partagée ne lit ni la base, ni les secrets, ni les données d'un autre.**
- **Partir du standard** : la façon la plus simple et la plus courante de faire, celle qu'un développeur reconnaît.
