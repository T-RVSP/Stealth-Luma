# Stealth Luma

Gestionnaire graphique pour **Stealth Luma**, déverrouilleur Steam en **mode furtif**.  
Il prépare l’AppList, gère vos profils (comptes Steam et jeux) et lance Steam avec les fichiers requis.

**Développé par [ShyninG](https://github.com/T-RVSP)** — Version **1.7.8**

---

## Nouveautés 1.7.8

- **Mode en ligne Windows (méthode Linux).** En plus de `-onlinefix` (Spacewar 480), Stealth Luma applique le proxy EOS (`GLinject/EosProxy/EOSSDK-Win64-Shipping.dll`, original renommé `.yes`) et les fichiers `GLinject/OnlineFix/<APPID>/` au dossier du jeu. Les jeux `-onlinefix` sont exclus du filtre `[family_share]` de `opensteamtool.toml`. La désactivation restaure les originaux. La DLL furtive est le build ZSteamTool 1.2.4 : l'overlay reste en Spacewar 480 même avec `-realappid`, les invitations Spacewar sont valides.
- **`DeleteSteamAppCache.exe` retiré.** Stealth Luma supprime lui-même `appcache/packageinfo.vdf` et `appcache/appinfo.vdf` avant le lancement, comme le faisait l’exécutable : plus de fichier externe (faux positif antivirus).
- **Spacewar `-onlinefix` par jeu (option).** Clic droit sur un jeu dans la liste (profil jeu ou profil compte Steam) pour activer ou désactiver `-onlinefix`. L’option est ajoutée avec `-realappid` (`-onlinefix -realappid`) ou retirée dans les options de lancement Steam (`userdata/<compte>/config/localconfig.vdf`). `-realappid` évite l’erreur 86 des jeux qui refusent l’AppID Spacewar 480 au démarrage. Un jeu activé porte un badge vert (pastille verte + nom en vert gras). Par défaut, rien n’est activé : les jeux gardent leur vrai AppID.

---

## Installation

**[Télécharger Stealth Luma 1.7.8](https://github.com/T-RVSP/Stealth-Luma/releases/latest)**

1. Téléchargez `Stealth-Luma-Setup-1.7.8.exe` depuis la page [Releases](https://github.com/T-RVSP/Stealth-Luma/releases)
2. Lancez l’installateur et choisissez la langue (français ou anglais)
3. Ouvrez **Stealth Luma** depuis le menu Démarrer ou le raccourci bureau

### Prérequis

- Windows 10/11
- [Steam](https://store.steampowered.com/) installé

### Mise à jour

Au démarrage, l’application peut vérifier GitHub et proposer de télécharger la dernière version de `Stealth-Luma-Setup-X.exe`. L’installateur désinstalle l’ancienne version puis installe la nouvelle (profils et paramètres conservés).

Pour mettre à jour manuellement, téléchargez le dernier `Stealth-Luma-Setup-X.exe` sur [Releases](https://github.com/T-RVSP/Stealth-Luma/releases) et lancez-le.

### Désinstallation

Via **Paramètres Windows** → Applications, ou `unins000.exe` dans le dossier d’installation.

---

## Fonctionnalités

### Profils

| Type | Description |
|------|-------------|
| **Compte Steam** | Profil lié à un compte enregistré sur la machine (mode Famille). Non supprimable. |
| **Profil jeu** | Créé via **+ Profil** à partir d’un jeu installé ; charge automatiquement les DLC. |

- Limite de **1000 entrées** par profil (AppList)
- **Charger** : importe la configuration (jeu + DLC) du profil correspondant au jeu sélectionné
- **Ajouter** / **Retirer** : gère les jeux et DLC du profil actif

### Mode furtif (Lancer)

Au clic sur **Lancer** :

1. Fermeture de Steam si nécessaire
2. Application de l’option `-onlinefix` dans `localconfig.vdf` (jeux marqués uniquement)
3. Suppression du cache Steam (`appcache/packageinfo.vdf` et `appcache/appinfo.vdf`)
4. Génération de l’AppList dans le dossier Steam (`AppList/*.txt`, un AppID par fichier), du fichier `config/lua/steamluma.lua` et de `opensteamtool.toml` pour InsaneFamilyPatch (masquage serveur de tous les AppID connus, même sans profil jeu)
5. Déploiement de `InsaneFamily.dll` et `xinput1_4.dll` (méthode InsaneFamilyPatch) dans Steam
6. Relance de Steam en mode furtif
7. Réduction de l’application dans la zone de notification

À la **fermeture** de Stealth Luma, `InsaneFamily.dll`, `xinput1_4.dll`, `steamluma.lua` et `opensteamtool.toml` sont retirés ou restaurés dans Steam, puis Steam est relancé normalement si nécessaire.

> Méthode Famille Steam : [InsaneFamilyPatch](https://cs.rin.ru/forum/viewtopic.php?f=41&t=163270). `xinput1_4.dll` charge `InsaneFamily.dll` dans Steam ; les AppID sont lus dans `Steam/config/lua/steamluma.lua`.
> Fichiers attendus dans GLinject : `InsaneFamily.dll`, `xinput1_4.dll`. Proxy EOS : `GLinject/EosProxy/EOSSDK-Win64-Shipping.dll`. Fichiers en ligne par jeu (optionnel) : `GLinject/OnlineFix/<APPID>/`.

### Spacewar `-onlinefix`

Dans la liste des jeux d’un profil jeu ou dans la liste des profils jeux liés d’un profil compte Steam, un clic droit sur un jeu propose **Activer Spacewar -onlinefix** ou **Désactiver Spacewar -onlinefix**. L’action écrit `-onlinefix` dans `LaunchOptions` de l’AppID dans `Steam/userdata/<compte>/config/localconfig.vdf`, ou retire l’option. Un jeu activé est repéré par une pastille verte et un nom en vert gras.

`-onlinefix` remplace l’AppID du jeu par 480 (Spacewar) pour le réseau : Steam accepte les lobbys et le P2P. En plus de `-onlinefix`, Stealth Luma applique au jeu deux portes en ligne, comme la version Linux :

- **Proxy EOS** : si le dossier du jeu contient `EOSSDK-Win64-Shipping.dll`, l’original est renommé `.yes` et remplacé par le proxy embarqué (`GLinject/EosProxy/EOSSDK-Win64-Shipping.dll`, eos-proxy v1.0.0). Le login EOS passe en device-id, ce qui débloque les jeux en ligne sur Epic Online Services (Dragon Ball, etc.). Le fichier `epic_proxy.log` est écrit par le proxy à côté de l’exécutable.
- **Fichiers OnlineFix du jeu** : si `GLinject/OnlineFix/<APPID>/` contient des fichiers (DLL, ini du fix en ligne du jeu), ils sont copiés dans le dossier du jeu en gardant l’arborescence ; l’original est sauvegardé dans `%LOCALAPPDATA%/GLR_Manager/onlinefix_backup/<APPID>/`.

Le proxy EOS et les fichiers sont appliqués au clic droit (activation) et réappliqués à chaque lancement. La désactivation restaure les originaux. Un jeu sans SDK EOS et sans dossier `OnlineFix/<APPID>` garde `-onlinefix` seul et ne se connecte que s’il utilise les lobbys Steam.

Un jeu branché sur EOS, des serveurs dédiés ou un réseau tiers ne se connecte pas avec `-onlinefix` seul : il faut le proxy EOS (automatique si le SDK est présent) ou le patch en ligne du jeu. Les jeux en mode en ligne sont retirés de la liste `[family_share] appids` de `opensteamtool.toml` pour que le filtre famille ne coupe pas leurs paquets réseau.

Sur un jeu déjà activé, le clic droit propose **Ajouter -realappid** ou **Retirer -realappid**. `-realappid` garde le vrai AppID visible par le jeu (le lanceur EAC de DBXV2 affiche sinon l’erreur 86 au lancement), tandis que la couche Steam reste en Spacewar 480 : l’overlay et les invitations partent en 480, et la DLL retire l’AppID 480 des invitations reçues. À activer pour DBXV2 (erreur 86 sans lui) ; inutile pour les jeux qui se lancent et s’invitent correctement avec `-onlinefix` seul.

Steam lit les options de lancement au démarrage : la synchronisation est refaite juste après la fermeture de Steam, avant le lancement furtif. Si Steam est ouvert pendant le clic droit, l’option est appliquée au lancement suivant.

### Succès Steam

Pendant une session lancée par Stealth Luma, les fichiers de statistiques Steam du compte actif sont surveillés et gardés en mémoire. Quand le jeu se ferme, Stealth Luma réécrit les statistiques sous le vrai AppID du jeu afin que Steam les envoie au serveur et déverrouille réellement les succès. Ce mécanisme s'applique aux jeux possédés ou partagés par la famille Steam ; les jeux sans licence réelle restent soumis au refus du serveur Valve.

### Paramètres

- Chemin Steam
- Bouton **Restaurer** (retire les fichiers furtifs et relance Steam normalement)
- Vérification des mises à jour au démarrage
- Interface **bilingue FR / EN**

### Éditeur manuel

Tableau central pour ajouter des jeux / DLC non détectés (ID Steam, nom, type Game/DLC), puis **Ajouter** au profil actif.

---

## Données locales

| Élément | Emplacement |
|---------|-------------|
| Configuration | `%LOCALAPPDATA%/GLR_Manager/config.json` |
| Profils | `%LOCALAPPDATA%/GLR_Manager/Profiles/` |
| GLinject | `%LOCALAPPDATA%/GLR_Manager/GLinject/` |
| Logs | `%LOCALAPPDATA%/GLR_Manager/errors.log` |

---

## Risques

L’utilisation d’un déverrouilleur Steam comporte un **risque** pour votre compte ou vos jeux (bannissement possible).  
Certains titres détectent les fichiers injectés ou vérifient la possession des jeux côté serveur.  
Stealth Luma ne fonctionne pas avec tous les jeux.

---

## Crédits

| Auteur | Rôle |
|--------|------|
| **[ShyninG](https://github.com/T-RVSP)** | Stealth Luma — développement principal |
| **[BlueAmulet](https://github.com/BlueAmulet)** | Fork GreenLuma 2024 Manager |
| **[ImaniiTy](https://github.com/ImaniiTy)** | GreenLuma Reborn Manager (original) |
| **Steam006** | GreenLuma (moteur sous-jacent) |

## Licence

Voir le fichier [LICENSE](LICENSE).
