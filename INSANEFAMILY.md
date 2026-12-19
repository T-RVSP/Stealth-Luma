# InsaneFamilyPatch — notes de travail

Mémo pour éviter les erreurs déjà rencontrées sur la méthode Famille Steam.

## Méthode déployée

- Source : InsaneFamilyPatch 1.2.1 (sujet cs.rin.ru `t=163270`).
- Fichiers copiés dans le dossier Steam :
  - `GLinject/InsaneFamily.dll` → `Steam/InsaneFamily.dll`
  - `GLinject/xinput1_4.dll` → `Steam/xinput1_4.dll`
- `GLinject/DeleteSteamAppCache.exe` est requis dans `GLinject/` mais n'est pas copié dans Steam.
- Ne **pas** déployer `GLinject/user32.dll` : c'est une DLL GreenLuma 1.8+ qui lit `AppList/AppList.ini` et affiche « Failed to open ini! ». Retirée de `STEALTH_DEPLOY_FILES`.

## Ce que la DLL lit vraiment

`InsaneFamily.dll` est un fork d'OpenSteamTool. **Il ne lit pas `AppList/*.txt`.**

Il lit :

1. `Steam/config/lua/*.lua` — une ligne `addappid(APPID)` par AppID.
2. `Steam/opensteamtool.toml` — optionnel (`[family_share] enabled`, `appids`).
3. La liste des jeux partagés Steam (auto-listée dans les logs).

Stealth Luma écrit donc **deux choses** depuis le profil actif :

- `Steam/AppList/0.txt`, `1.txt`, … (demandé par l'opérateur, inoffensif)
- `Steam/config/lua/steamluma.lua` (ce que la DLL charge réellement)

Code : `core.createFiles()` → `core.write_insane_family_lua()`.
Le Lua est supprimé dans `remove_stealth_files_from_steam()`.

## Vérifications

Logs : `Steam/opensteamtool/*.log`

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
  - `InsaneFamily.dll` : `0E137AC0F8B4245B3E2C4495DA717ACC33FD8B9A65AEC8729D8F05DC5EFA19D8`
  - `xinput1_4.dll` : `4DCD3F1AF0B07C89DA7D4116D895716ABDFEF1D3564014B83D626D05B6673E47`

## Si un AppID n'est pas détecté

1. Vérifier que `Steam/config/lua/steamluma.lua` existe et contient `addappid(<APPID>)`.
2. Vérifier les logs ci-dessus.
3. Vérifier que le profil actif contient bien l'AppID (AppList `.txt` sinon).
4. Si seuls les DLC manquent : la DLL peut aussi les débloquer via l'option de lancement `-dlc` dans `localconfig.vdf` (méthode CN_GreenLumaGUI), pas encore implémentée ici.
