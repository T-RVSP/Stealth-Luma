# Stealth Luma

Gestionnaire graphique pour **Stealth Luma**, déverrouilleur Steam en **mode furtif**.  
Il prépare l’AppList, gère vos profils (comptes Steam et jeux) et lance Steam avec les fichiers requis.

**Développé par [ShyninG](https://github.com/T-RVSP)** — Version **1.7.4**

---

## Nouveautés 1.7.4

- **Nouvelle méthode Famille Steam : InsaneFamilyPatch.** `InsaneFamily.dll` et `xinput1_4.dll` sont copiés dans Steam au lancement, à la place de l’ancien `user32.dll`.
- **AppID masqués côté serveur.** `Steam/opensteamtool.toml` est généré avec `[presence] display = "none"` et `[family_share] enabled = true` + tous les AppID connus (profils, jeux installés et DLC). Le jeu reste visible dans le client Steam, mais rien n'apparaît sur le profil ni côté serveur : les autres membres de la famille peuvent lancer le même jeu en même temps, avec ou sans profil jeu sélectionné.
- **Noms de jeux corrigés.** Un jeu installé dont le manifeste porte un nom de secours (`appid_431960`) reprend son vrai nom Steam (`Wallpaper Engine`) ; un profil retiré du profil Steam ne revient plus au démarrage.
- **Les AppID sont maintenant lus par la DLL.** InsaneFamilyPatch ne lit pas `AppList/*.txt` : il lit les fichiers Lua de `Steam/config/lua/`. Stealth Luma génère donc `config/lua/steamluma.lua` avec un `addappid(APPID)` par entrée du profil actif. Sans ce fichier, les AppID n’étaient pas détectés.
- `AppList/*.txt` reste généré pour compatibilité et pour l’affichage dans l’application.
- **Succès Steam mis en cache.** Pendant qu'un jeu tourne, Stealth Luma garde en mémoire ses statistiques locales (`Steam/appcache/stats/UserGameStats_<compte>_<appid>.bin`). À la fermeture du jeu, le cache est réécrit avec le vrai AppID pour que Steam envoie les succès débloqués au serveur.
- **Serveurs online réels.** Les jeux sont lancés avec leur vrai AppID, sans `-onlinefix` ni Spacewar : le mode online utilise les serveurs du vrai jeu, tout en restant masqué côté serveur Steam.
- **Système de downgrade Steam retiré.** Plus de limite de version, plus de `steam.cfg`, plus de mise à jour forcée vers un ancien client Steam. Steam reste à jour normalement.
- Le fichier `steamluma.lua` est supprimé à la fermeture, avec les DLL.

---

## Installation

**[Télécharger Stealth Luma 1.7.4](https://github.com/T-RVSP/Stealth-Luma/releases/latest)**

1. Téléchargez `Stealth-Luma-Setup-1.7.4.exe` depuis la page [Releases](https://github.com/T-RVSP/Stealth-Luma/releases)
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
2. Exécution de `DeleteSteamAppCache.exe`
3. Génération de l’AppList dans le dossier Steam (`AppList/*.txt`, un AppID par fichier), du fichier `config/lua/steamluma.lua` et de `opensteamtool.toml` pour InsaneFamilyPatch (masquage serveur de tous les AppID connus, même sans profil jeu)
4. Déploiement de `InsaneFamily.dll` et `xinput1_4.dll` (méthode InsaneFamilyPatch) dans Steam
5. Relance de Steam en mode furtif
6. Réduction de l’application dans la zone de notification

À la **fermeture** de Stealth Luma, `InsaneFamily.dll`, `xinput1_4.dll`, `steamluma.lua` et `opensteamtool.toml` sont retirés ou restaurés dans Steam, puis Steam est relancé normalement si nécessaire.

> Méthode Famille Steam : [InsaneFamilyPatch](https://cs.rin.ru/forum/viewtopic.php?f=41&t=163270). `xinput1_4.dll` charge `InsaneFamily.dll` dans Steam ; les AppID sont lus dans `Steam/config/lua/steamluma.lua`.
> Fichiers attendus dans GLinject : `DeleteSteamAppCache.exe`, `InsaneFamily.dll`, `xinput1_4.dll`.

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
