# InsaneFamilyPatch — notes de travail

Mémo pour éviter les erreurs déjà rencontrées sur la méthode Famille Steam.

## Méthode déployée

- Source : InsaneFamilyPatch 1.2.1 (sujet cs.rin.ru `t=163270`).
- Fichiers copiés dans le dossier Steam :
  - `GLinject/InsaneFamily.dll` → `Steam/InsaneFamily.dll`
  - `GLinject/xinput1_4.dll` → `Steam/xinput1_4.dll`
- Ne **pas** déployer `GLinject/user32.dll` : c'est une DLL GreenLuma 1.8+ qui lit `AppList/AppList.ini` et affiche « Failed to open ini! ». Retirée de `STEALTH_DEPLOY_FILES`.

## Ce que la DLL lit vraiment

`InsaneFamily.dll` est un fork d'OpenSteamTool. **Il ne lit pas `AppList/*.txt`.**

Il lit :

1. `Steam/config/lua/*.lua` — une ligne `addappid(APPID)` par AppID.
2. `Steam/opensteamtool.toml` — `[presence] display = "none"` et `[family_share] enabled = true` + `appids = [...]`.
3. La liste des jeux partagés Steam (auto-listée dans les logs).

Stealth Luma écrit donc **trois choses** :

- `Steam/AppList/0.txt`, `1.txt`, … (demandé par l'opérateur, inoffensif)
- `Steam/config/lua/steamluma.lua` (ce que la DLL charge réellement, AppID du profil actif)
- `Steam/opensteamtool.toml` (masque côté serveur **tous les AppID connus** : profils, jeux installés et DLC, même si le profil actif est vide, et lève le verrou famille)

Le lancement est autorisé même avec un profil jeu vide : le TOML masque quand même la bibliothèque installée et tous les profils. Les jeux utilisent leur vrai AppID (pas de `-onlinefix`, pas de Spacewar), donc les serveurs online sont les vrais serveurs du jeu.

Code : `core.createFiles()` → `core.write_insane_family_lua()`, `core.collect_server_hidden_games()` et `core.write_insane_family_toml()`.
Le Lua et le TOML sont supprimés dans `remove_stealth_files_from_steam()` ; un `opensteamtool.toml` préexistant est sauvegardé dans `steam_backup/` puis restauré.

## Succès Steam

`core.AchievementCache` + `AchievementCacheThread` (dans `Qt/logic.py`) surveillent les jeux Steam lancés via `psutil` (variables `SteamAppId` / `SteamGameId` ou chemin d'installation). Pour chaque jeu actif, le fichier `Steam/appcache/stats/UserGameStats_<accountid>_<appid>.bin` est lu et gardé en mémoire à chaque changement. À la fermeture du jeu, le dernier état est réécrit sous le vrai AppID du jeu ; Steam effectue ensuite son `CAPIJobStoreUserStats` natif avec ce vrai AppID (visible dans `Steam/logs/stats_log.txt`). Les jeux sans licence réelle (Lua seule) restent refusés côté serveur Valve pour les stats. Le thread est arrêté et vidé à la fermeture de l'application ou lors d'une restauration Steam.

Le système de downgrade Steam a été retiré : plus de `steam.cfg` généré, plus de version imposée. Un ancien `steam.cfg` contenant `BootStrapper...` est supprimé au lancement pour laisser Steam se mettre à jour normalement.

## Pourquoi le bouton Jouer se verrouillait

Par défaut `[family_share] enabled` vaut `false` : la DLL n'omet pas les AppID du profil des rapports `CMsgClientGamesPlayed` envoyés au serveur, qui crée donc un bail de partage et renvoie `LockStatus` / `NotifyRunningApps` / `StopPlaying`. Le TOML généré active le filtre pour chaque AppID du profil :

- `FamilyShare: ... games_played ... removed [ID]` : le serveur ne voit pas le vrai jeu.
- `FamilySharing: NotifyRunningApps cleared lock [ID]` : l'occupation envoyée par le serveur est effacée.
- `FamilySharing: LockStatus filtered` / `StopPlaying filtered` : les ordres de verrouillage et d'arrêt sont filtrés.

Avec `[presence] display = "none"`, le vrai nom du jeu n'est pas diffusé aux amis (avec `"spacewar"`, il l'était).

## Mode en ligne Windows (même méthode que Linux)

Le toggle `-onlinefix` applique désormais les portes en ligne de la version Linux :

- **480 (Spacewar)** : `-onlinefix` dans `localconfig.vdf` (InsaneFamily spoof l'AppID réseau en 480). `-realappid` est gardé pour les jeux dont le lanceur EAC exige le vrai AppID au démarrage (DBXV2 : erreur 86 sans lui). Avec la DLL ZSteamTool 1.2.4, l'overlay reste en 480 et les invitations `LobbyInvite` 480 sont réécrites pour le jeu : `-realappid` ne casse plus les invitations Spacewar.
- **Proxy EOS** : `GLinject/EosProxy/EOSSDK-Win64-Shipping.dll` (eos-proxy v1.0.0, SHA-256 `00e0f034af8ba3ca53cc1a1d046d8f92c0c58cb90e252253d286ef8ce0d23916`) est copié sur chaque `EOSSDK-Win64-Shipping.dll` du dossier du jeu (original renommé `.yes`). Le login EOS passe en device-id : les jeux EOS (Dragon Ball, etc.) se connectent.
- **Fichiers OnlineFix du jeu** : `GLinject/OnlineFix/<APPID>/` est copié dans le dossier du jeu (arborescence conservée), avec sauvegarde des originaux dans `onlinefix_backup/<APPID>/`. C'est la porte équivalente à un fix en ligne complet (OnlineFix64, winmm, etc.).

Les jeux `-onlinefix` sont exclus de `[family_share] appids` dans `opensteamtool.toml` pour que le filtre famille ne touche pas leurs rapports `CMsgClientGamesPlayed`. État suivi dans `%LOCALAPPDATA%/GLR_Manager/onlinefix_installed.json` ; la désactivation restaure les `.yes` et les fichiers sauvegardés.
Code : `core.enable_onlinefix_for_game()`, `core.disable_onlinefix_for_game()`, `core.apply_onlinefix_games()` (appelé dans `run_GreenLuma`).

Logs à vérifier : `Steam/opensteamtool/netpacket.log`, `onlinefix.log`, `richpresence.log`.

## Vérifications

Logs : `Steam/opensteamtool/*.log`, `Steam/logs/stats_log.txt`, `%LOCALAPPDATA%/GLR_Manager/errors.log`

- Bon signe après lancement :
  - `Processing 1 Lua file change(s)` puis `Lua refresh completed`
  - `NotifyLicenseChanged: inserted AppId <ID>`
  - `DepotLicenseGate: granted depot <ID> for app <ID>`
- Mauvais signe :
  - `Config file not found, using defaults`
  - `GetSpoofSteamID for AppId X: not in addappid, skip spoofing`
  - `Failed to open ini!` (ancien `user32.dll`)

Le Lua se recharge à chaud : écrire `steamluma.lua` pendant que Steam tourne suffit à être pris en compte.

## Pièges déjà vus

- Le dossier est `Steam/config/lua`, pas `Steam/AppList`. Ne pas descendre trop loin : `os.path.dirname` une seule fois sur `applist_path` renvoie bien le dossier Steam.
- Steam est dans `C:\Program Files (x86)\Steam` : l'écriture demande les droits admin (l'app tourne élevée).
- L'app est en instance unique (mutex). Pour recharger le code après modification : tuer les processus `python*.exe` dont `cmdline[1:]` finit par `main.py`, puis relancer `python main.py` en arrière-plan.
- Au démarrage, l'app restaure les DLL injectées et arrête Steam si nécessaire. Les DLL sont absentes de `Steam/` entre deux sessions : c'est normal.
- `GLinject/user32.dll` est toujours présent dans le dépôt mais ne doit pas être copié.
- Vérifier le hash des DLL avant toute mise à jour :
  - `InsaneFamily.dll` (ZSteamTool 1.2.4, nom de fichier conservé) : `A3C7091DAD6A9D7646F4B22AEB4588F9C1A2927C6EBD3A95A6437925F02E1599`
  - `xinput1_4.dll` (chargeur ZSteamTool, chaîne `OpenSteamTool.dll` remplacée par `InsaneFamily.dll`) : `DED4A4016242FD87F1502E39C430F77E7B8C29798BB6DE1F5CD214DEBD663D44`
  - Le `[family_share]` de `opensteamtool.toml` n'est plus lu par ce build ; le contournement famille passe par la logique interne de ZSteamTool (licences Lua traitées comme possédées, jeux partagés+Lua masqués en AppID factice).
  - Anciennes DLL InsaneFamily 1.2.1 sauvegardées dans `%LOCALAPPDATA%/GLR_Manager/gl_backup/` : `0E137AC0F8B4245B3E2C4495DA717ACC33FD8B9A65AEC8729D8F05DC5EFA19D8` (`InsaneFamily.dll`), `4DCD3F1AF0B07C89DA7D4116D895716ABDFEF1D3564014B83D626D05B6673E47` (`xinput1_4.dll`).

## Si un AppID n'est pas détecté

1. Vérifier que `Steam/config/lua/steamluma.lua` existe et contient `addappid(<APPID>)`.
2. Vérifier que `Steam/opensteamtool.toml` existe et contient l'AppID dans `appids = [...]`.
3. Vérifier les logs ci-dessus.
4. Vérifier que le profil actif contient bien l'AppID (AppList `.txt` sinon).
5. Si seuls les DLC manquent : la DLL peut aussi les débloquer via l'option de lancement `-dlc` dans `localconfig.vdf` (méthode CN_GreenLumaGUI), pas encore implémentée ici.
