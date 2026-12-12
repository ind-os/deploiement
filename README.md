# deploiement

L'outil de déploiement d'Indos. Il vit sur une machine Ubuntu, reçoit un OS par `git push`, le met en service à ses adresses et le tient. Il ne sait rien du code de l'OS : un fichier, `os.toml`, lui dit comment le construire et le lancer.
