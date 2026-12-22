import cloudscraper
import hashlib
import os
import re
import requests
import subprocess
import shutil
import json
import time
import sys
import logging
import tempfile

if sys.platform == "win32":
    import winreg
from contextlib import contextmanager
from bs4 import BeautifulSoup as parser
from requests.exceptions import ConnectionError, ConnectTimeout
from cloudscraper.exceptions import CloudflareException, CaptchaException

def _resolve_base_path():
    local = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
    if local:
        return os.path.abspath(os.path.join(local, "GLR_Manager"))
    return os.path.abspath(os.path.join(os.path.expanduser("~"), "GLR_Manager"))


BASE_PATH = _resolve_base_path()
PROFILES_PATH = os.path.join(BASE_PATH, "Profiles")
INSTALL_MANIFEST_PATH = os.path.join(BASE_PATH, "install_manifest.json")
STEAM_BACKUP_DIR = os.path.join(BASE_PATH, "steam_backup")
STEALTH_USER32_META_PATH = os.path.join(STEAM_BACKUP_DIR, "user32_meta.json")
STEALTH_SESSION_MARKER = os.path.join(BASE_PATH, "stealth_user32_active.json")
LOG_DIR = BASE_PATH


def get_log_path(filename):
    os.makedirs(LOG_DIR, exist_ok=True)
    return os.path.abspath(os.path.join(LOG_DIR, filename))


def setup_logging():
    handlers = [logging.StreamHandler()]
    try:
        handlers.insert(
            0,
            logging.FileHandler(get_log_path("errors.log"), mode="w", encoding="utf-8"),
        )
    except OSError:
        pass
    logging.basicConfig(
        level=logging.DEBUG,
        format="[%(levelname)s] %(message)s",
        handlers=handlers,
        force=True,
    )
CURRENT_VERSION = "1.7.8"
APP_NAME = "Stealth Luma"
GITHUB_REPO = "T-RVSP/Stealth-Luma"
GITHUB_API_LATEST_RELEASE = "https://api.github.com/repos/{0}/releases/latest".format(GITHUB_REPO)
GITHUB_RELEASES_LATEST = "https://github.com/{0}/releases/latest".format(GITHUB_REPO)
SETUP_INSTALLER_PREFIX = "Stealth-Luma-Setup-"
APP_EXE_NAME = "Stealth Luma"
GLINJECT_DIR_NAME = "GLinject"
GLINJECT_EXTRACT_BLOCKED = False
GREENLUMA_DOWNLOAD_URL = "https://cs.rin.ru/forum/viewtopic.php?f=29&t=103709"
GREENLUMA_ZIP_PASSWORD = "cs.rin.ru"
STEALTH_FAMILY_DLL = "InsaneFamily.dll"
STEALTH_FAMILY_LOADER = "xinput1_4.dll"
STEALTH_APPLIST_MANAGER = "AppListManager.exe"
# InsaneFamilyPatch : xinput1_4.dll charge InsaneFamily.dll dans Steam.
# user32.dll n'est pas utilisé : cette version exige AppList.ini et affiche
# « Failed to open ini! ». Les AppID sont lus dans config/lua/steamluma.lua.
STEALTH_DEPLOY_FILES = (
    (STEALTH_FAMILY_DLL, STEALTH_FAMILY_DLL),
    (STEALTH_FAMILY_LOADER, STEALTH_FAMILY_LOADER),
)
STEALTH_REQUIRED_FILES = (
    STEALTH_FAMILY_DLL,
    STEALTH_FAMILY_LOADER,
)
STEAMLUA_TOML_NAME = "opensteamtool.toml"
STEAMLUA_TOML_MARKER = "# Genere par Stealth Luma : configuration InsaneFamilyPatch"
STEAMLUA_TOML_BACKUP_PATH = os.path.join(STEAM_BACKUP_DIR, "opensteamtool.toml.bak")
APPLIST_MAX_ENTRIES = 1000
EOS_PROXY_SUBDIR = "EosProxy"
EOS_PROXY_DLL_NAME = "EOSSDK-Win64-Shipping.dll"
EOS_PROXY_BACKUP_SUFFIX = ".yes"
EOS_PROXY_SHA256 = "d0a2f38aad19ffbae06992ad63335a1ced66dffe1ca46f6bf48bc3845c4ed872"
ONLINEFIX_FILES_DIR_NAME = "OnlineFix"
ONLINEFIX_BACKUP_DIR = os.path.join(BASE_PATH, "onlinefix_backup")
ONLINEFIX_MARKER_PATH = os.path.join(BASE_PATH, "onlinefix_installed.json")


def get_app_directory():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_glinject_path():
    if getattr(sys, "frozen", False):
        path = os.path.join(BASE_PATH, GLINJECT_DIR_NAME)
    else:
        path = os.path.join(get_app_directory(), GLINJECT_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return os.path.abspath(path)


def migrate_legacy_glinject():
    """Copie GLinject depuis l'ancien emplacement (Program Files) vers AppData."""
    if not getattr(sys, "frozen", False):
        return
    legacy = os.path.join(get_app_directory(), GLINJECT_DIR_NAME)
    dest = get_glinject_path()
    if os.path.normcase(legacy) == os.path.normcase(dest) or not os.path.isdir(legacy):
        return
    for name in os.listdir(legacy):
        src = os.path.join(legacy, name)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(dest, name)
        if not os.path.isfile(dst) and _copy_stealth_file(src, dst):
            logging.info("Fichier mode furtif migré : %s", name)


def get_bundled_glinject_directory():
    """Dossier GLinject embarqué dans l'exécutable PyInstaller (_MEIPASS)."""
    if not getattr(sys, "frozen", False):
        return ""
    bundle_root = getattr(sys, "_MEIPASS", "")
    if not bundle_root:
        return ""
    bundled = os.path.join(bundle_root, GLINJECT_DIR_NAME)
    return bundled if os.path.isdir(bundled) else ""


def _is_defender_block_error(err):
    if getattr(err, "winerror", None) == 225:
        return True
    message = str(err).lower()
    return (
        "virus" in message
        or "indésirable" in message
        or "potentially unwanted" in message
    )


def _copy_stealth_file(src, dst):
    global GLINJECT_EXTRACT_BLOCKED
    try:
        shutil.copy2(src, dst)
        return True
    except OSError as err:
        if _is_defender_block_error(err):
            GLINJECT_EXTRACT_BLOCKED = True
            logging.error(
                "Extraction bloquée par l'antivirus Windows : %s (%s)",
                os.path.basename(dst),
                err,
            )
        else:
            logging.exception("Échec de copie mode furtif : %s -> %s", src, dst)
        return False


def glinject_extract_was_blocked():
    return GLINJECT_EXTRACT_BLOCKED


def extract_bundled_glinject(force=False):
    """Déploie les fichiers mode furtif embarqués vers GLinject/ (AppData si installé)."""
    global GLINJECT_EXTRACT_BLOCKED
    GLINJECT_EXTRACT_BLOCKED = False
    migrate_legacy_glinject()
    bundled = get_bundled_glinject_directory()
    if not bundled:
        return is_valid_greenluma_path(get_glinject_path())

    dest = get_glinject_path()
    os.makedirs(dest, exist_ok=True)
    extracted = False

    for name in os.listdir(bundled):
        src = os.path.join(bundled, name)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(dest, name)
        if (
            force
            or not os.path.isfile(dst)
            or os.path.getsize(src) != os.path.getsize(dst)
        ):
            if _copy_stealth_file(src, dst):
                extracted = True

    if extracted:
        logging.info("Fichiers mode furtif extraits vers %s", dest)
    return is_valid_greenluma_path(dest)

class Game:
    def __init__(self, id, name, type):
        self.id = id.strip()
        self.name = name.strip()
        self.type = type.strip()

    def to_JSON(self):
        return {"id": self.id, "name": self.name, "type": self.type}

    def to_string(self):
        return "ID: {0}\nName: {1}\nType: {2}\n".format(self.id, self.name, self.type)

    def to_list(self):
        return [self.id, self.name, self.type]

    def __eq__(self, value):
        return self.id == value.id and self.name == value.name and self.type == value.type

    def __getitem__(self, index):
        values_list = list(vars(self).values())
        return values_list[index]

    @staticmethod
    def from_JSON(data):
        return Game(data["id"], data["name"], data["type"])

    @staticmethod
    def from_table_list(list):
        games = []
        for i in range(int(len(list) / 3)):
            games.append(Game(list[i * 3], list[i * 3 + 1], list[i * 3 + 2]))

        return games

class Profile:
    def __init__(
        self,
        name="default",
        games=None,
        steam_id="",
        source_app_id="",
        linked_game_profiles=None,
        excluded_game_profiles=None,
    ):
        self.name = name
        self.games = games if games is not None else []
        self.steam_id = str(steam_id or "")
        self.source_app_id = str(source_app_id or "")
        self.linked_game_profiles = list(linked_game_profiles or [])
        self.excluded_game_profiles = list(excluded_game_profiles or [])

    def add_game(self, game):
        self.games.append(game)

    def remove_game(self, game):
        if type(game) is Game:
            self.games.remove(game)
        else:
            for game_ in self.games:
                if game_.name == game:
                    self.games.remove(game_)
                    break

    def profile_filename(self):
        if self.steam_id:
            return "{0}.json".format(self.steam_id)
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", self.name).strip() or "profile"
        return "{0}.json".format(safe_name)

    def profile_filepath(self, path=PROFILES_PATH):
        return os.path.join(path, self.profile_filename())

    def export_profile(self, path=PROFILES_PATH):
        data = {
            "name": self.name,
            "steam_id": self.steam_id,
            "source_app_id": self.source_app_id,
            "linked_game_profiles": list(self.linked_game_profiles),
            "excluded_game_profiles": list(self.excluded_game_profiles),
            "games": [game.to_JSON() for game in self.games],
        }
        with open(self.profile_filepath(path), "w", encoding="utf-8") as outfile:
            json.dump(data, outfile, indent=4, ensure_ascii=False)

    def __eq__(self, value):
        return self.name == value.name

    @staticmethod
    def from_JSON(data):
        return Profile(
            data.get("name", "default"),
            [Game.from_JSON(game) for game in data.get("games", [])],
            data.get("steam_id", ""),
            data.get("source_app_id", ""),
            data.get("linked_game_profiles", []),
            data.get("excluded_game_profiles", []),
        )

class ProfileManager:
    def __init__(self):
        self.profiles = {}
        self.load_profiles()

    def load_profiles(self):
        if not os.path.exists(PROFILES_PATH):
            os.makedirs(PROFILES_PATH)

        for filename in os.listdir(PROFILES_PATH):
            if os.path.splitext(filename)[1] != ".json":
                continue
            filepath = os.path.join(PROFILES_PATH, filename)
            with open(filepath, "r", encoding="utf-8") as file:
                try:
                    data = json.load(file)
                    self.register_profile(Profile.from_JSON(data))
                except (UnicodeDecodeError, json.JSONDecodeError) as e:
                    logging.exception(e)

    def register_profile(self, profile):
        self.profiles[profile.name] = profile

    def create_profile(self, name, games=None, steam_id="", source_app_id=""):
        if name == "" or name in self.profiles:
            return False

        self.register_profile(Profile(name, games, steam_id=steam_id, source_app_id=source_app_id))
        self.profiles[name].export_profile(PROFILES_PATH)
        return True

    def profile_exists(self, name):
        return name in self.profiles

    def unique_profile_name(self, desired):
        if desired not in self.profiles:
            return desired
        index = 2
        while True:
            candidate = "{0} ({1})".format(desired, index)
            if candidate not in self.profiles:
                return candidate
            index += 1

    def rename_profile(self, old_name, new_name):
        if not new_name or old_name == new_name or old_name not in self.profiles:
            return

        profile = self.profiles.pop(old_name)
        old_path = profile.profile_filepath(PROFILES_PATH)
        profile.name = new_name
        self.profiles[new_name] = profile
        profile.export_profile(PROFILES_PATH)

        if os.path.isfile(old_path) and os.path.normcase(old_path) != os.path.normcase(profile.profile_filepath(PROFILES_PATH)):
            try:
                os.remove(old_path)
            except OSError as err:
                logging.warning("Impossible de supprimer l'ancien profil %s : %s", old_path, err)

    def remove_profile(self, profile_name):
        if profile_name not in self.profiles:
            return

        profile = self.profiles.pop(profile_name)
        filepath = profile.profile_filepath(PROFILES_PATH)
        if os.path.isfile(filepath):
            os.remove(filepath)

class Config:
    def __init__(self, steam_path="", greenluma_path="", no_hook=False, version=CURRENT_VERSION, last_profile="default", check_update=True, use_steamdb=False, manager_msg=False, language="fr", onlinefix_appids=None, realappid_appids=None):
        self.steam_path = steam_path
        self.onlinefix_appids = [str(appid) for appid in (onlinefix_appids or [])]
        self.realappid_appids = [str(appid) for appid in (realappid_appids or [])]
        self.greenluma_path = greenluma_path
        self.no_hook = no_hook
        self.version = version
        self.last_profile = last_profile
        self.check_update = check_update
        self.use_steamdb = use_steamdb
        self.manager_msg = manager_msg
        self.language = language

    def export_config(self):
        with open("{}/config.json".format(BASE_PATH), "w") as outfile:
            json.dump(vars(self), outfile, indent=4)

    @staticmethod
    def from_JSON(data):
        config = Config()
        for key, value in data.items():
            if key in vars(config).keys():
                setattr(config, key, value)

        return config

    @staticmethod
    def load_config():
        if not os.path.isfile("{}/config.json".format(BASE_PATH)):
            if not os.path.exists(BASE_PATH):
                os.makedirs(BASE_PATH)

            config = Config()
            ensure_steam_path(config)
            ensure_greenluma_path(config)
            config.export_config()
            return config
        else:
            with open("{}/config.json".format(BASE_PATH), "r") as file_:
                try:
                    data = json.load(file_)
                    config = Config.from_JSON(data)
                except Exception as e:
                    logging.exception(e)
                    config = Config()

                config.no_hook = False
                config.version = CURRENT_VERSION
                if not hasattr(config, "language") or not config.language:
                    config.language = "fr"
                ensure_steam_path(config)
                ensure_greenluma_path(config)
                config.export_config()
                return config

class ConfigNotLoadedException(Exception):
    pass


def is_valid_steam_path(path):
    return bool(path) and os.path.isdir(path) and os.path.isfile(os.path.join(path, "Steam.exe"))


def is_valid_greenluma_path(path):
    """Vérifie que GLinject contient les fichiers du mode furtif (Steam Families)."""
    if not path or not os.path.isdir(path):
        return False
    return all(os.path.isfile(os.path.join(path, name)) for name in STEALTH_REQUIRED_FILES)


def find_greenluma_runtime_path(glinject_root=None, stealth=False):
    """Retourne le dossier GLinject contenant les fichiers mode furtif."""
    root = os.path.abspath(glinject_root or get_glinject_path())
    if is_valid_greenluma_path(root):
        return root
    return root


def greenluma_is_installed(stealth=False):
    return is_valid_greenluma_path(find_greenluma_runtime_path())


def extract_greenluma_archive(zip_path):
    """Extrait l'archive Stealth Luma dans GLinject/ avec le mot de passe cs.rin.ru."""
    import pyzipper

    zip_path = os.path.abspath(zip_path)
    if not os.path.isfile(zip_path):
        raise FileNotFoundError("Fichier ZIP introuvable.")

    dest = get_glinject_path()
    password = GREENLUMA_ZIP_PASSWORD.encode("utf-8")
    last_error = None

    for zip_cls in (pyzipper.AESZipFile, pyzipper.ZipFile):
        try:
            with zip_cls(zip_path) as archive:
                archive.pwd = password
                archive.extractall(dest)
            last_error = None
            break
        except Exception as err:
            last_error = err

    if last_error is not None:
        raise RuntimeError("Impossible d'extraire l'archive. Vérifiez le mot de passe et le fichier ZIP.") from last_error

    if not greenluma_is_installed():
        raise RuntimeError(
            "Archive extraite, mais les fichiers mode furtif sont introuvables dans GLinject "
            "(InsaneFamily.dll, xinput1_4.dll). "
            "Vérifiez que vous avez sélectionné la bonne archive {0} 2026.".format(APP_NAME)
        )

    logging.info("%s extrait dans %s", APP_NAME, dest)
    return dest


def _registry_steam_paths():
    if sys.platform != "win32":
        return []

    paths = []
    keys = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
    )
    value_names = ("InstallPath", "SteamPath")

    for hkey, subkey in keys:
        try:
            with winreg.OpenKey(hkey, subkey) as key:
                for name in value_names:
                    try:
                        value, _ = winreg.QueryValueEx(key, name)
                        if value:
                            paths.append(value.replace("/", os.sep))
                    except OSError:
                        pass
        except OSError:
            pass

    return paths


def _default_steam_paths():
    candidates = []
    for env_name in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env_name)
        if base:
            candidates.append(os.path.join(base, "Steam"))

    # Emplacements fréquents si les variables d'environnement sont absentes
    candidates.extend([
        r"C:\Program Files (x86)\Steam",
        r"C:\Program Files\Steam",
    ])
    return candidates


def _steam_from_running_process():
    try:
        import psutil
    except ImportError:
        return ""

    for process in psutil.process_iter(["exe"]):
        try:
            exe = process.info.get("exe")
            if exe and os.path.basename(exe).lower() == "steam.exe":
                return os.path.dirname(exe)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    return ""


def detect_steam_path():
    """Tente de localiser automatiquement l'installation Steam."""
    seen = set()
    candidates = []

    def add(path):
        if not path:
            return
        norm = os.path.normcase(os.path.abspath(path))
        if norm not in seen:
            seen.add(norm)
            candidates.append(os.path.abspath(path))

    for path in _registry_steam_paths():
        add(path)

    add(_steam_from_running_process())

    for path in _default_steam_paths():
        add(path)

    for path in candidates:
        if is_valid_steam_path(path):
            logging.info("Steam détecté automatiquement : %s", path)
            return path

    return ""


def _registry_steam_exe():
    if sys.platform != "win32":
        return ""

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            value, _ = winreg.QueryValueEx(key, "SteamExe")
            if value:
                path = os.path.abspath(value.replace("/", os.sep))
                if os.path.isfile(path):
                    return path
    except OSError:
        pass

    return ""


def get_steam_exe_path():
    global config
    if config and is_valid_steam_path(config.steam_path):
        return os.path.join(os.path.abspath(config.steam_path), "Steam.exe")

    registry_exe = _registry_steam_exe()
    if registry_exe:
        return registry_exe

    raise RuntimeError("Steam introuvable. Configurez le chemin Steam dans les paramètres.")


def get_steam_directory():
    return os.path.dirname(get_steam_exe_path())


def is_steam_running():
    try:
        import psutil
    except ImportError:
        return False

    targets = {"steam.exe", "steamservice.exe", "steamwebhelper.exe"}
    for process in psutil.process_iter(["name"]):
        try:
            name = (process.info.get("name") or "").lower()
            if name in targets:
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass

    return False


def close_steam(timeout=30):
    if not is_steam_running():
        return True

    try:
        steam_exe = get_steam_exe_path()
        steam_dir = get_steam_directory()
        subprocess.run([steam_exe, "-shutdown"], cwd=steam_dir, timeout=15)
    except Exception as err:
        logging.warning("Steam -shutdown a échoué : %s", err)

    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_steam_running():
            return True
        time.sleep(0.5)

    if sys.platform == "win32":
        for process_name in ("steam.exe", "SteamService.exe", "steamwebhelper.exe"):
            subprocess.run(
                ["taskkill", "/f", "/im", process_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        time.sleep(2)

    return not is_steam_running()


def remove_legacy_steam_cfg(steam_dir=None):
    """Retire l'ancien verrou de mise à jour Steam créé par les versions précédentes."""
    target_dir = steam_dir or get_steam_directory()
    cfg_path = os.path.join(target_dir, "steam.cfg")
    if not os.path.isfile(cfg_path):
        return False
    try:
        with open(cfg_path, "r", encoding="utf-8", errors="ignore") as file_:
            content = file_.read()
    except OSError:
        return False
    if "BootStrapper" not in content:
        return False
    try:
        os.remove(cfg_path)
    except OSError as err:
        logging.warning("Impossible de supprimer steam.cfg : %s", err)
        return False
    logging.info("Ancien verrou de mise à jour Steam supprimé : %s", cfg_path)
    return True


def perform_steam_restore():
    """Retire les fichiers du mode furtif et relance Steam normalement."""
    steam_dir = get_steam_directory()

    if not close_steam():
        raise RuntimeError(
            "Impossible de fermer Steam. Fermez-le complètement (y compris la zone de notification) puis réessayez."
        )

    remove_stealth_files_from_steam(steam_dir)
    remove_legacy_steam_cfg(steam_dir)
    launch_steam(steam_dir)
    logging.info("Restauration Steam terminée : mode normal relancé")
    return True


def _parse_vdf_quoted_value(block, key):
    match = re.search(r'"{0}"\s+"((?:\\.|[^"\\])*)"'.format(re.escape(key)), block)
    if not match:
        return ""
    return match.group(1).replace('\\"', '"').replace("\\\\", "\\")


def get_steam_saved_accounts(steam_path):
    """Retourne les comptes Steam mémorisés (pseudo + identifiant) depuis loginusers.vdf."""
    if not is_valid_steam_path(steam_path):
        return []

    vdf_path = os.path.join(steam_path, "config", "loginusers.vdf")
    if not os.path.isfile(vdf_path):
        logging.info("loginusers.vdf introuvable : %s", vdf_path)
        return []

    try:
        with open(vdf_path, "r", encoding="utf-8", errors="ignore") as file_:
            content = file_.read()
    except OSError as err:
        logging.warning("Impossible de lire loginusers.vdf : %s", err)
        return []

    accounts = []
    seen_ids = set()
    for block_match in re.finditer(r'"(\d{17})"\s*\{', content):
        steam_id = block_match.group(1)
        if steam_id in seen_ids:
            continue

        start = block_match.end()
        depth = 1
        index = start
        while index < len(content) and depth > 0:
            char = content[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            index += 1

        block = content[start:index - 1]
        account_name = _parse_vdf_quoted_value(block, "AccountName")
        persona_name = _parse_vdf_quoted_value(block, "PersonaName")
        display_name = persona_name or account_name or steam_id
        most_recent = _parse_vdf_quoted_value(block, "MostRecent") == "1"

        accounts.append({
            "steam_id": steam_id,
            "account_name": account_name,
            "persona_name": display_name,
            "most_recent": most_recent,
        })
        seen_ids.add(steam_id)

    accounts.sort(key=lambda item: item["persona_name"].lower())
    logging.info("%d compte(s) Steam détecté(s)", len(accounts))
    return accounts


def get_default_steam_profile_name(profile_manager, steam_path):
    """Retourne le pseudo Steam à sélectionner au démarrage de l'application."""
    if not profile_manager:
        return ""

    accounts = get_steam_saved_accounts(steam_path)
    if accounts:
        ordered = [a for a in accounts if a.get("most_recent")] + [
            a for a in accounts if not a.get("most_recent")
        ]
        for account in ordered:
            persona_name = account["persona_name"]
            if persona_name in profile_manager.profiles:
                profile = profile_manager.profiles[persona_name]
                if is_steam_account_profile(profile):
                    return persona_name
            for profile in profile_manager.profiles.values():
                if profile.steam_id == account["steam_id"]:
                    return profile.name

    for profile in sorted(profile_manager.profiles.values(), key=lambda item: item.name.lower()):
        if is_steam_account_profile(profile):
            return profile.name

    return ""


PROFILE_SELECTOR_CHILD_PREFIX = "   "


def get_game_profiles_for_selector(profile_manager):
    game_profiles = [
        profile
        for profile in profile_manager.profiles.values()
        if is_game_profile(profile)
    ]
    game_profiles.sort(key=lambda item: item.name.lower())
    return game_profiles


def merge_linked_profile_games(steam_profile, profile_manager):
    """Fusionne les jeux/DLC des profils jeux liés (max APPLIST_MAX_ENTRIES entrées)."""
    games = []
    seen_ids = set()
    for linked_name in getattr(steam_profile, "linked_game_profiles", []):
        child = profile_manager.profiles.get(linked_name)
        if not child or not is_game_profile(child):
            continue
        for game in child.games:
            if game.id in seen_ids:
                continue
            seen_ids.add(game.id)
            games.append(game)
            if len(games) >= APPLIST_MAX_ENTRIES:
                return games
    return games


def get_launch_games_for_profile(profile, profile_manager):
    if is_steam_account_profile(profile):
        return merge_linked_profile_games(profile, profile_manager)
    return list(profile.games)


def include_game_profile_in_steam(steam_profile, game_profile_name):
    """Réintègre un profil jeu au lancement Steam (retrait de la liste d'exclusion)."""
    excluded = getattr(steam_profile, "excluded_game_profiles", None)
    if excluded is None:
        steam_profile.excluded_game_profiles = []
        return
    if game_profile_name in steam_profile.excluded_game_profiles:
        steam_profile.excluded_game_profiles.remove(game_profile_name)


def exclude_game_profile_from_steam(steam_profile, game_profile_name):
    """Retire un profil jeu du lancement Steam et mémorise l'exclusion."""
    if not hasattr(steam_profile, "excluded_game_profiles"):
        steam_profile.excluded_game_profiles = []
    if game_profile_name not in steam_profile.excluded_game_profiles:
        steam_profile.excluded_game_profiles.append(game_profile_name)

    linked = getattr(steam_profile, "linked_game_profiles", [])
    if game_profile_name in linked:
        linked.remove(game_profile_name)


def ensure_steam_profile_links(profile_manager, steam_path):
    """Associe automatiquement les profils jeux au profil Steam principal."""
    steam_name = get_default_steam_profile_name(profile_manager, steam_path)
    if not steam_name or steam_name not in profile_manager.profiles:
        return False

    steam_profile = profile_manager.profiles[steam_name]
    if not is_steam_account_profile(steam_profile):
        return False

    if not hasattr(steam_profile, "linked_game_profiles"):
        steam_profile.linked_game_profiles = []
    if not hasattr(steam_profile, "excluded_game_profiles"):
        steam_profile.excluded_game_profiles = []

    valid_game_names = {
        child.name for child in get_game_profiles_for_selector(profile_manager)
    }
    changed = False

    linked = getattr(steam_profile, "linked_game_profiles", [])
    pruned_linked = [name for name in linked if name in valid_game_names]
    if pruned_linked != linked:
        steam_profile.linked_game_profiles = pruned_linked
        changed = True

    excluded = getattr(steam_profile, "excluded_game_profiles", [])
    pruned_excluded = [name for name in excluded if name in valid_game_names]
    if pruned_excluded != excluded:
        steam_profile.excluded_game_profiles = pruned_excluded
        changed = True

    excluded = set(steam_profile.excluded_game_profiles)
    for child in get_game_profiles_for_selector(profile_manager):
        if child.name in excluded:
            continue
        if child.name not in steam_profile.linked_game_profiles:
            steam_profile.linked_game_profiles.append(child.name)
            changed = True

    steam_profile.linked_game_profiles.sort(key=str.lower)
    if changed:
        steam_profile.export_profile(PROFILES_PATH)
    return changed


def refresh_steam_launch_profiles(profile_manager, steam_path, steam_profile):
    """Synchronise les profils installés, réintègre les profils retirés, recharge les DLC."""
    if not is_valid_steam_path(steam_path) or not is_steam_account_profile(steam_profile):
        return {"linked": 0, "reloaded": 0, "errors": []}

    steam_profile.excluded_game_profiles = []
    sync_installed_game_profiles(profile_manager, steam_path, load_dlc=False)
    ensure_steam_profile_links(profile_manager, steam_path)

    reloaded = 0
    errors = []
    for linked_name in list(getattr(steam_profile, "linked_game_profiles", [])):
        child = profile_manager.profiles.get(linked_name)
        if not child:
            continue
        main_game = get_profile_main_game(child, steam_path)
        if not main_game:
            continue
        try:
            configuration = build_game_configuration(steam_path, main_game.id, main_game.name)
            apply_game_configuration(child, configuration)
            reloaded += 1
        except Exception as err:
            logging.exception("Impossible de recharger %s : %s", linked_name, err)
            errors.append(linked_name)

    steam_profile.export_profile(PROFILES_PATH)
    return {
        "linked": len(getattr(steam_profile, "linked_game_profiles", [])),
        "reloaded": reloaded,
        "errors": errors,
    }


def remove_game_profile_from_steam_links(profile_manager, game_profile_name):
    """Retire un profil jeu des listes liées des profils Steam."""
    changed = False
    for profile in profile_manager.profiles.values():
        if not is_steam_account_profile(profile):
            continue
        linked = getattr(profile, "linked_game_profiles", [])
        if game_profile_name in linked:
            linked.remove(game_profile_name)
            profile.export_profile(PROFILES_PATH)
            changed = True
    return changed


def get_ordered_profile_names(profile_manager, steam_path=""):
    """Pseudo Steam en tête, puis profils jeux par ordre alphabétique."""
    if not profile_manager:
        return []

    steam_profiles = []
    game_profiles = []
    for profile in profile_manager.profiles.values():
        if is_steam_account_profile(profile):
            steam_profiles.append(profile)
        else:
            game_profiles.append(profile)

    default_steam = get_default_steam_profile_name(profile_manager, steam_path)
    steam_profiles.sort(
        key=lambda item: (item.name != default_steam, item.name.lower())
    )
    game_profiles.sort(key=lambda item: item.name.lower())
    return [profile.name for profile in steam_profiles + game_profiles]


def sync_profiles_from_steam(profile_manager, steam_path, last_profile=""):
    """Synchronise les profils locaux avec les comptes enregistrés sur Steam."""
    accounts = get_steam_saved_accounts(steam_path)
    if not accounts:
        return False, {}

    renamed = {}
    by_steam_id = {}
    for profile in profile_manager.profiles.values():
        if profile.steam_id:
            by_steam_id[profile.steam_id] = profile

    active_ids = set()
    for account in accounts:
        steam_id = account["steam_id"]
        persona_name = account["persona_name"]
        active_ids.add(steam_id)

        if steam_id in by_steam_id:
            profile = by_steam_id[steam_id]
            if profile.name != persona_name:
                old_name = profile.name
                profile_manager.rename_profile(old_name, persona_name)
                renamed[old_name] = persona_name
                profile = profile_manager.profiles[persona_name]
            profile.steam_id = steam_id
            profile.export_profile(PROFILES_PATH)
            continue

        if persona_name in profile_manager.profiles:
            profile = profile_manager.profiles[persona_name]
            legacy_path = profile.profile_filepath(PROFILES_PATH)
            profile.steam_id = steam_id
            profile.export_profile(PROFILES_PATH)
            if os.path.isfile(legacy_path) and os.path.normcase(legacy_path) != os.path.normcase(profile.profile_filepath(PROFILES_PATH)):
                try:
                    os.remove(legacy_path)
                except OSError as err:
                    logging.warning("Impossible de supprimer l'ancien profil %s : %s", legacy_path, err)
            by_steam_id[steam_id] = profile
            continue

        profile_manager.create_profile(persona_name, games=[], steam_id=steam_id)
        by_steam_id[steam_id] = profile_manager.profiles[persona_name]

    for profile_name, profile in list(profile_manager.profiles.items()):
        if profile.steam_id and profile.steam_id in active_ids:
            if not hasattr(profile, "linked_game_profiles"):
                profile.linked_game_profiles = []
            if not hasattr(profile, "excluded_game_profiles"):
                profile.excluded_game_profiles = []
            continue

    for profile_name, profile in list(profile_manager.profiles.items()):
        if profile.steam_id and profile.steam_id not in active_ids:
            profile_manager.remove_profile(profile_name)
        elif profile_name == "default" and not profile.steam_id and not profile.games:
            profile_manager.remove_profile(profile_name)

    return True, renamed


def collect_existing_game_ids(profile_manager):
    seen = set()
    for profile in profile_manager.profiles.values():
        for game in profile.games:
            seen.add(game.id)
    return seen


def import_games_into_profiles(profile_manager, games, start_profile_name, steam_id=""):
    """Répartit les jeux sur un ou plusieurs profils (max APPLIST_MAX_ENTRIES chacun)."""
    if not games or start_profile_name not in profile_manager.profiles:
        return {}

    existing_ids = collect_existing_game_ids(profile_manager)
    new_games = [game for game in games if game.id not in existing_ids]
    if not new_games:
        return {}

    results = {}
    remaining = new_games[:]
    base_name = start_profile_name.split(" (")[0]

    def fill_profile(profile_name, steam_account_id=""):
        nonlocal remaining
        if not remaining:
            return

        if profile_name not in profile_manager.profiles:
            profile_manager.create_profile(profile_name, steam_id=steam_account_id)

        profile = profile_manager.profiles[profile_name]
        space = APPLIST_MAX_ENTRIES - len(profile.games)
        if space <= 0:
            return

        chunk = remaining[:space]
        remaining = remaining[space:]
        for game in chunk:
            if game not in profile.games:
                profile.add_game(game)
        profile.export_profile(PROFILES_PATH)
        results[profile_name] = results.get(profile_name, 0) + len(chunk)

    fill_profile(start_profile_name, steam_id)
    part = 2
    while remaining:
        suffix_name = profile_manager.unique_profile_name("{0} ({1})".format(base_name, part))
        fill_profile(suffix_name)
        part += 1

    return results


def profile_exceeds_applist_limit(profile, profile_manager=None):
    if is_steam_account_profile(profile) and profile_manager is not None:
        return len(merge_linked_profile_games(profile, profile_manager)) > APPLIST_MAX_ENTRIES
    return bool(profile) and len(profile.games) > APPLIST_MAX_ENTRIES


def remove_uninstalled_game_profiles(profile_manager, steam_path):
    """Supprime les profils auto-créés dont le jeu n'est plus installé."""
    if not is_valid_steam_path(steam_path):
        return []

    installed_ids = set(scan_installed_steam_apps(steam_path).keys())
    removed = []
    for profile_name, profile in list(profile_manager.profiles.items()):
        if is_steam_account_profile(profile):
            continue
        if not profile.source_app_id:
            continue
        if str(profile.source_app_id) in installed_ids:
            continue
        profile_manager.remove_profile(profile_name)
        remove_game_profile_from_steam_links(profile_manager, profile_name)
        removed.append(profile_name)

    removed.sort(key=str.lower)
    return removed


def sync_installed_game_profiles(profile_manager, steam_path, load_dlc=False):
    """Crée ou retire les profils liés aux jeux installés sur Steam."""
    if not is_valid_steam_path(steam_path):
        return {"created": [], "removed": []}

    removed = remove_uninstalled_game_profiles(profile_manager, steam_path)
    created = []
    for game in get_installed_base_games(steam_path):
        existing = find_game_profile(profile_manager, game)
        if existing:
            if (
                is_game_profile(existing)
                and existing.source_app_id
                and is_placeholder_app_name(existing.name, existing.source_app_id)
                and not is_placeholder_app_name(game.name, game.id)
            ):
                old_name = existing.name
                new_name = profile_manager.unique_profile_name(game.name)
                if rename_game_profile_everywhere(profile_manager, old_name, new_name):
                    logging.info("Profil %s renommé en %s", old_name, new_name)
            continue
        if profile_manager.profile_exists(game.name):
            continue
        if not profile_manager.create_profile(game.name, games=[game], source_app_id=game.id):
            continue
        created.append(game)
        if load_dlc:
            try:
                configuration = build_game_configuration(steam_path, game.id, game.name)
                apply_game_configuration(profile_manager.profiles[game.name], configuration)
            except Exception as err:
                logging.exception("Impossible de charger la configuration de %s : %s", game.name, err)

    return {"created": created, "removed": removed}


def is_steam_account_profile(profile):
    return bool(profile and profile.steam_id)


def is_game_profile(profile):
    return bool(profile) and not profile.steam_id


def is_installed_game_profile(profile, steam_path=None):
    """Profil lié à un jeu installé (créé automatiquement)."""
    if not profile or not profile.source_app_id:
        return False
    path = steam_path or ""
    if is_valid_steam_path(path):
        return str(profile.source_app_id) in scan_installed_steam_apps(path)
    return True


def can_delete_profile(profile, steam_path=None):
    if not is_game_profile(profile):
        return False
    return not is_installed_game_profile(profile, steam_path)


def get_installed_base_games(steam_path):
    """Jeux installés (sans DLC) pour la création de profils."""
    if not is_valid_steam_path(steam_path):
        return []

    installed = scan_installed_steam_apps(steam_path)
    if not installed:
        return []

    cache = _load_steam_app_cache()
    games = []
    for appid, manifest_name in installed.items():
        if _should_skip_steam_app(appid, manifest_name):
            continue

        metadata = get_steam_app_metadata(appid, cache, include_dlc_list=False)
        if metadata.get("type") == "dlc":
            continue
        if metadata.get("type") not in ("game", "demo", "beta"):
            continue

        metadata_name = (metadata.get("name") or "").strip()
        if re.fullmatch(r"appid_\d+", manifest_name.strip(), re.IGNORECASE) and metadata_name:
            name = metadata_name
        else:
            name = manifest_name or metadata_name or appid
        games.append(Game(appid, name, "Game"))

    _save_steam_app_cache(cache)
    games.sort(key=lambda item: item.name.lower())
    return games


def find_game_profile(profile_manager, game):
    if not game:
        return None

    for profile in profile_manager.profiles.values():
        if is_steam_account_profile(profile):
            continue
        if profile.source_app_id and profile.source_app_id == str(game.id):
            return profile
        if profile.name == game.name:
            return profile

    return None


_PLACEHOLDER_APP_NAME_RE = re.compile(r"^appid_\d+$", re.IGNORECASE)


def is_placeholder_app_name(name, appid=""):
    """Nom de secours (« appid_431960 ») quand le manifeste n'a pas de vrai nom."""
    clean = str(name or "").strip()
    if not clean:
        return True
    if not _PLACEHOLDER_APP_NAME_RE.match(clean):
        return False
    return not appid or clean.lower() == "appid_{0}".format(appid).lower()


def rename_game_profile_everywhere(profile_manager, old_name, new_name):
    """Renomme un profil jeu et met à jour les liens/exclusions des profils Steam."""
    if old_name == new_name or old_name not in profile_manager.profiles:
        return False
    if new_name in profile_manager.profiles:
        return False

    profile = profile_manager.profiles[old_name]
    profile_manager.rename_profile(old_name, new_name)
    for game in profile.games:
        if game.id == profile.source_app_id and game.type == "Game":
            game.name = new_name
    profile.export_profile(PROFILES_PATH)

    for other in profile_manager.profiles.values():
        if other is profile or not is_steam_account_profile(other):
            continue
        links_changed = False
        for attr in ("linked_game_profiles", "excluded_game_profiles"):
            names = getattr(other, attr, [])
            updated = [new_name if name == old_name else name for name in names]
            if updated != names:
                setattr(other, attr, updated)
                links_changed = True
        if links_changed:
            other.export_profile(PROFILES_PATH)

    app_config = globals().get("config")
    if app_config is not None and getattr(app_config, "last_profile", "") == old_name:
        app_config.last_profile = new_name
        app_config.export_config()
    return True


def get_profile_main_game(profile, steam_path=None):
    if not profile:
        return None

    for game in profile.games:
        if game.type == "Game":
            return game

    if profile.source_app_id:
        return Game(profile.source_app_id, profile.name, "Game")

    if steam_path and is_valid_steam_path(steam_path):
        installed = scan_installed_steam_apps(steam_path)
        if profile.name in installed.values():
            for appid, name in installed.items():
                if name == profile.name:
                    return Game(appid, name, "Game")

    return None


def build_game_configuration(steam_path, app_id, game_name):
    """Construit la configuration complète (jeu + DLC) pour un titre installé."""
    installed = scan_installed_steam_apps(steam_path)
    cache = _load_steam_app_cache()
    main_game = Game(str(app_id), game_name, "Game")
    result = [main_game]
    seen_ids = {main_game.id}

    dlcs = fetch_game_dlcs(app_id, game_name)
    metadata = get_steam_app_metadata(app_id, cache)

    if not dlcs:
        for dlc_id in metadata.get("dlc", []):
            dlc_id = str(dlc_id)
            if dlc_id in seen_ids:
                continue
            dlc_name = resolve_steam_app_name(dlc_id, cache, installed)
            dlcs.append(Game(dlc_id, dlc_name, "DLC"))

    _cache_dlc_names(dlcs, cache)
    for dlc in dlcs:
        if dlc.id not in seen_ids:
            result.append(dlc)
            seen_ids.add(dlc.id)

    _save_steam_app_cache(cache)
    return result


def apply_game_configuration(profile, configuration):
    """Applique une configuration jeu/DLC à un profil (limite AppList incluse)."""
    total = len(configuration)
    profile.games = configuration[:APPLIST_MAX_ENTRIES]
    profile.export_profile(PROFILES_PATH)
    return total, len(profile.games)


def ensure_steam_path(config):
    if is_valid_steam_path(config.steam_path):
        config.steam_path = os.path.abspath(config.steam_path)
        return True

    detected = detect_steam_path()
    if detected:
        config.steam_path = detected
        return True

    return False


def ensure_greenluma_path(config):
    config.no_hook = False
    extract_bundled_glinject()
    glinject = get_glinject_path()
    runtime = find_greenluma_runtime_path(glinject)
    config.greenluma_path = runtime

    if is_valid_greenluma_path(runtime):
        logging.info("%s (mode furtif) trouvé dans GLinject : %s", APP_NAME, runtime)
    else:
        logging.info(
            "Dossier GLinject prêt : %s - fichiers mode furtif manquants "
            "(InsaneFamily.dll, xinput1_4.dll)",
            glinject,
        )

    return True


def get_steam_applist_path(steam_dir=None):
    target_dir = steam_dir or get_steam_directory()
    return os.path.join(target_dir, "AppList")


def purge_steam_app_cache(steam_dir=None):
    """Vide packageinfo.vdf et appinfo.vdf comme DeleteSteamAppCache.exe.

    Le dossier appcache/appinfo/ (shards Steam recents) est volontairement conservé :
    le supprimer provoque l'erreur 86 sur certains jeux.
    """
    target_dir = steam_dir or get_steam_directory()
    appcache = os.path.join(target_dir, "appcache")
    if not os.path.isdir(appcache):
        return False

    removed = False
    for name in ("packageinfo.vdf", "appinfo.vdf"):
        try:
            os.remove(os.path.join(appcache, name))
            removed = True
        except FileNotFoundError:
            pass
    if removed:
        logging.info("Cache Steam purgé dans %s", appcache)
    return removed

ONLINEFIX_OPTION = "-onlinefix"
# -realappid n'est pas appliqué par défaut : dès que les sockets réseau du jeu
# s'activent, il fait répondre le vrai AppID (non possédé) et les lobbys
# Spacewar 480 échouent. Il ne sert qu'aux jeux qui s'arrêtent au lancement
# avec l'erreur 86 quand -onlinefix est seul.
ONLINEFIX_REALAPPID_OPTION = "-realappid"
ONLINEFIX_LAUNCH_OPTIONS = (ONLINEFIX_OPTION, ONLINEFIX_REALAPPID_OPTION)
VDF_APPS_PATH = ("UserLocalConfigStore", "Software", "Valve", "Steam", "apps")


def _get_appid_list(attr):
    raw = getattr(config, attr, []) or []
    return [str(appid).strip() for appid in raw if str(appid).strip()]


def get_onlinefix_appids():
    return _get_appid_list("onlinefix_appids")


def get_realappid_appids():
    return _get_appid_list("realappid_appids")


def is_onlinefix_enabled(appid):
    return str(appid).strip() in get_onlinefix_appids()


def is_realappid_enabled(appid):
    return str(appid).strip() in get_realappid_appids()


def _update_appid_list(attr, appid, enabled):
    appid = str(appid).strip()
    with get_config() as cfg:
        values = [
            str(value).strip()
            for value in (getattr(cfg, attr, []) or [])
            if str(value).strip()
        ]
        if enabled and appid not in values:
            values.append(appid)
        elif not enabled and appid in values:
            values.remove(appid)
        setattr(cfg, attr, values)


def set_onlinefix_enabled(appid, enabled):
    appid = str(appid).strip()
    if not appid.isdigit():
        return False
    _update_appid_list("onlinefix_appids", appid, enabled)
    if enabled:
        enable_onlinefix_for_game(appid)
    else:
        _update_appid_list("realappid_appids", appid, False)
        disable_onlinefix_for_game(appid)
    return enabled


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file_:
        for chunk in iter(lambda: file_.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_eos_proxy_source_path():
    """Proxy EOS embarqué (EOSSDK-Win64-Shipping.dll) ou déposé dans GLinject/EosProxy."""
    candidates = []
    bundled = get_bundled_glinject_directory()
    if bundled:
        candidates.append(os.path.join(bundled, EOS_PROXY_SUBDIR, EOS_PROXY_DLL_NAME))
    candidates.append(os.path.join(get_glinject_path(), EOS_PROXY_SUBDIR, EOS_PROXY_DLL_NAME))
    candidates.append(os.path.join(get_glinject_path(), EOS_PROXY_DLL_NAME))
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def get_game_install_dir(appid, steam_dir=None):
    target = steam_dir or (config.steam_path if config else "")
    return _get_installed_app_install_dirs(target).get(str(appid).strip(), "")


def find_eos_sdk_dlls(game_dir, max_depth=8):
    """Tous les EOSSDK-Win64-Shipping.dll du dossier du jeu (racine et sous-dossiers)."""
    matches = []
    root = os.path.abspath(game_dir)
    if not root or not os.path.isdir(root):
        return matches
    for current, dirs, files in os.walk(root):
        depth = 0 if current == root else os.path.relpath(current, root).count(os.sep) + 1
        if depth >= max_depth:
            dirs[:] = []
        if EOS_PROXY_DLL_NAME in files:
            matches.append(os.path.join(current, EOS_PROXY_DLL_NAME))
    return matches


def _load_onlinefix_marker():
    if not os.path.isfile(ONLINEFIX_MARKER_PATH):
        return {}
    try:
        with open(ONLINEFIX_MARKER_PATH, "r", encoding="utf-8") as file_:
            data = json.load(file_)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_onlinefix_marker(marker):
    os.makedirs(BASE_PATH, exist_ok=True)
    with open(ONLINEFIX_MARKER_PATH, "w", encoding="utf-8") as file_:
        json.dump(marker, file_, indent=4)


def get_onlinefix_files_source_dir(appid):
    """Fichiers du fix en ligne du jeu : GLinject/OnlineFix/<appid>/ (DLL, ini, etc.)."""
    return os.path.join(get_glinject_path(), ONLINEFIX_FILES_DIR_NAME, str(appid).strip())


def enable_onlinefix_for_game(appid, steam_dir=None):
    """Applique les portes en ligne Windows : proxy EOS + fichiers OnlineFix du jeu.

    Le 480 (Spacewar) est appliqué par -onlinefix dans localconfig.vdf. Le proxy EOS
    remplace EOSSDK-Win64-Shipping.dll (original renommé .yes) et force le login
    device-id ; les fichiers de GLinject/OnlineFix/<appid>/ sont copiés dans le jeu
    (sauvegarde de l'original avant écrasement).
    """
    appid = str(appid).strip()
    if not appid.isdigit():
        return False
    game_dir = get_game_install_dir(appid, steam_dir)
    if not game_dir or not os.path.isdir(game_dir):
        logging.info("Online fix %s : dossier du jeu introuvable", appid)
        return False

    marker = _load_onlinefix_marker()
    entry = marker.get(appid) or {"game_dir": game_dir, "eos": [], "files": []}
    entry["game_dir"] = game_dir
    entry.setdefault("eos", [])
    entry.setdefault("files", [])

    proxy_src = get_eos_proxy_source_path()
    proxy_ok = False
    if proxy_src:
        try:
            proxy_ok = _file_sha256(proxy_src) == EOS_PROXY_SHA256
        except OSError as err:
            logging.warning("Lecture proxy EOS impossible : %s", err)
        if not proxy_ok:
            logging.warning("Proxy EOS ignoré (hash inattendu) : %s", proxy_src)

    if proxy_ok:
        for dll in find_eos_sdk_dlls(game_dir):
            try:
                if _file_sha256(dll) == EOS_PROXY_SHA256:
                    if dll not in entry["eos"]:
                        entry["eos"].append(dll)
                    continue
                backup = dll + EOS_PROXY_BACKUP_SUFFIX
                shutil.copy2(dll, backup)
                shutil.copy2(proxy_src, dll)
            except OSError as err:
                logging.warning("Installation proxy EOS impossible (%s) : %s", dll, err)
                continue
            if dll not in entry["eos"]:
                entry["eos"].append(dll)
            logging.info("Proxy EOS installé : %s", dll)

    files_src_dir = get_onlinefix_files_source_dir(appid)
    if os.path.isdir(files_src_dir):
        known_paths = {rec["path"] for rec in entry["files"]}
        for current, _dirs, files in os.walk(files_src_dir):
            for name in files:
                src = os.path.join(current, name)
                rel = os.path.relpath(src, files_src_dir)
                dst = os.path.join(game_dir, rel)
                backup = os.path.join(ONLINEFIX_BACKUP_DIR, appid, rel)
                try:
                    existed = os.path.isfile(dst)
                    if existed and _file_sha256(src) == _file_sha256(dst):
                        continue
                    if existed:
                        os.makedirs(os.path.dirname(backup), exist_ok=True)
                        shutil.copy2(dst, backup)
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
                    if dst in known_paths:
                        for rec in entry["files"]:
                            if rec["path"] == dst:
                                rec["backup"] = backup if existed else ""
                                rec["had_original"] = existed
                                break
                    else:
                        entry["files"].append(
                            {"path": dst, "backup": backup if existed else "", "had_original": existed}
                        )
                        known_paths.add(dst)
                    logging.info("Online fix : %s copié vers %s", name, dst)
                except OSError as err:
                    logging.warning("Copie online fix impossible (%s) : %s", dst, err)

    if entry["eos"] or entry["files"]:
        marker[appid] = entry
        _save_onlinefix_marker(marker)
        return True
    return False


def disable_onlinefix_for_game(appid, steam_dir=None):
    """Retire le proxy EOS et les fichiers OnlineFix installés pour ce jeu."""
    appid = str(appid).strip()
    marker = _load_onlinefix_marker()
    entry = marker.get(appid)
    if not entry:
        return False

    for dll in entry.get("eos", []):
        backup = dll + EOS_PROXY_BACKUP_SUFFIX
        try:
            if os.path.isfile(backup):
                shutil.copy2(backup, dll)
                os.remove(backup)
                logging.info("Proxy EOS retiré (original restauré) : %s", dll)
        except OSError as err:
            logging.warning("Restauration proxy EOS impossible (%s) : %s", dll, err)

    for rec in reversed(entry.get("files", [])):
        dst = rec.get("path", "")
        backup = rec.get("backup", "")
        try:
            if backup and os.path.isfile(backup):
                shutil.copy2(backup, dst)
            elif not rec.get("had_original") and os.path.isfile(dst):
                os.remove(dst)
        except OSError as err:
            logging.warning("Restauration online fix impossible (%s) : %s", dst, err)

    backup_root = os.path.join(ONLINEFIX_BACKUP_DIR, appid)
    if os.path.isdir(backup_root):
        shutil.rmtree(backup_root, ignore_errors=True)

    marker.pop(appid, None)
    _save_onlinefix_marker(marker)
    return True


def apply_onlinefix_games():
    """Réapplique proxy EOS et fichiers OnlineFix pour tous les jeux -onlinefix actifs."""
    applied = []
    for appid in get_onlinefix_appids():
        if enable_onlinefix_for_game(appid):
            applied.append(appid)
    return applied


def set_realappid_enabled(appid, enabled):
    appid = str(appid).strip()
    if not appid.isdigit():
        return False
    _update_appid_list("realappid_appids", appid, enabled)
    return enabled


def get_steam_localconfig_path(steam_dir=None, account_id=""):
    target_dir = steam_dir or get_steam_directory()
    account_id = str(account_id or "").strip() or get_steam_account_id(target_dir)
    if not account_id:
        return ""
    return os.path.join(target_dir, "userdata", account_id, "config", "localconfig.vdf")


def _vdf_quote(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _vdf_tokens(text):
    tokens = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            chars = []
            while j < n:
                ch = text[j]
                if ch == "\\" and j + 1 < n:
                    chars.append(text[j + 1])
                    j += 2
                    continue
                if ch == '"':
                    break
                chars.append(ch)
                j += 1
            if j >= n:
                return None
            tokens.append(("str", "".join(chars), i, j + 1))
            i = j + 1
        elif c in "{}":
            tokens.append((c, c, i, i + 1))
            i += 1
        elif c == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i)
            i = n if end < 0 else end + 1
        else:
            i += 1
    return tokens


def _vdf_block_end(tokens, open_index):
    depth = 0
    for index in range(open_index, len(tokens)):
        kind = tokens[index][0]
        if kind == "{":
            depth += 1
        elif kind == "}":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _vdf_entries(tokens, start, end):
    entries = []
    index = start
    while index < end:
        kind, key, _, _ = tokens[index]
        if kind != "str" or index + 1 >= end:
            return None
        next_kind = tokens[index + 1][0]
        if next_kind == "{":
            close = _vdf_block_end(tokens, index + 1)
            if close < 0 or close >= end:
                return None
            entries.append({"key": key, "block": (index + 1, close)})
            index = close + 1
        elif next_kind == "str":
            entries.append({"key": key, "value_tok": index + 1})
            index += 2
        else:
            return None
    return entries


def _vdf_find_block(tokens, path):
    open_index, close_index = -1, len(tokens)
    for position, name in enumerate(path):
        start = 0 if position == 0 else open_index + 1
        entries = _vdf_entries(tokens, start, close_index)
        if entries is None:
            return None
        match = next(
            (entry for entry in entries if entry["key"] == name and "block" in entry),
            None,
        )
        if match is None:
            return None
        open_index, close_index = match["block"]
    return open_index, close_index


def _line_indent(text, pos):
    line_start = text.rfind("\n", 0, pos) + 1
    prefix = text[line_start:pos]
    return prefix if not prefix.strip() else ""


def _set_launch_option_in_text(text, appid, option, enabled):
    """Ajoute ou retire `option` dans LaunchOptions de l'AppID (texte localconfig.vdf)."""
    tokens = _vdf_tokens(text)
    if tokens is None:
        return text, False
    apps = _vdf_find_block(tokens, VDF_APPS_PATH)
    if apps is None:
        return text, False
    entries = _vdf_entries(tokens, apps[0] + 1, apps[1])
    if entries is None:
        return text, False
    app_entry = next(
        (entry for entry in entries if entry["key"] == str(appid) and "block" in entry),
        None,
    )

    if app_entry is None:
        if not enabled:
            return text, False
        close_pos = tokens[apps[1]][2]
        close_indent = _line_indent(text, close_pos)
        insert_at = close_pos - len(close_indent)
        block = (
            close_indent + "\t" + _vdf_quote(str(appid)) + "\n"
            + close_indent + "\t{\n"
            + close_indent + "\t\t\"LaunchOptions\"\t\t" + _vdf_quote(option) + "\n"
            + close_indent + "\t}\n"
        )
        return text[:insert_at] + block + text[insert_at:], True

    open_tok, close_tok = app_entry["block"]
    children = _vdf_entries(tokens, open_tok + 1, close_tok)
    if children is None:
        return text, False
    launch_entry = next(
        (entry for entry in children if entry["key"] == "LaunchOptions" and "value_tok" in entry),
        None,
    )
    if launch_entry is not None:
        value_index = launch_entry["value_tok"]
        current = tokens[value_index][1]
        parts = current.split()
        if enabled:
            if option in parts:
                return text, False
            new_value = " ".join(parts + [option])
        else:
            if option not in parts:
                return text, False
            new_value = " ".join(part for part in parts if part != option)
        replacement = _vdf_quote(new_value)
        start = tokens[value_index][2]
        end = tokens[value_index][3]
        return text[:start] + replacement + text[end:], True

    if not enabled:
        return text, False
    brace_pos = tokens[open_tok][2]
    next_line = text.find("\n", brace_pos)
    if next_line < 0:
        return text, False
    line_start = next_line + 1
    indent_end = line_start
    while indent_end < len(text) and text[indent_end] in "\t ":
        indent_end += 1
    child_indent = text[line_start:indent_end]
    if not child_indent:
        child_indent = _line_indent(text, brace_pos) + "\t"
    line = child_indent + '"LaunchOptions"\t\t' + _vdf_quote(option) + "\n"
    return text[:line_start] + line + text[line_start:], True


def sync_onlinefix_launch_options(steam_dir=None, account_id=""):
    """Applique -onlinefix aux AppID activés, -realappid à ceux qui le demandent."""
    target_dir = steam_dir or get_steam_directory()
    path = get_steam_localconfig_path(target_dir, account_id)
    if not path or not os.path.isfile(path):
        logging.warning("localconfig.vdf introuvable : %s", path)
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="ignore", newline="") as file_:
            text = file_.read()
    except OSError as err:
        logging.warning("Lecture localconfig.vdf impossible : %s", err)
        return False

    enabled = set(get_onlinefix_appids())
    realappid = set(get_realappid_appids())
    tokens = _vdf_tokens(text)
    apps = _vdf_find_block(tokens, VDF_APPS_PATH) if tokens else None
    if apps is None:
        logging.warning("Bloc apps introuvable dans %s", path)
        return False

    app_ids = set(enabled) | set(realappid)
    entries = _vdf_entries(tokens, apps[0] + 1, apps[1]) or []
    for entry in entries:
        if "block" not in entry or not entry["key"].isdigit():
            continue
        open_tok, close_tok = entry["block"]
        children = _vdf_entries(tokens, open_tok + 1, close_tok) or []
        for child in children:
            if child["key"] != "LaunchOptions" or "value_tok" not in child:
                continue
            parts = tokens[child["value_tok"]][1].split()
            if any(option in parts for option in ONLINEFIX_LAUNCH_OPTIONS):
                app_ids.add(entry["key"])

    new_text = text
    for appid in sorted(app_ids):
        new_text, _changed = _set_launch_option_in_text(
            new_text, appid, ONLINEFIX_OPTION, appid in enabled
        )
        new_text, _changed = _set_launch_option_in_text(
            new_text,
            appid,
            ONLINEFIX_REALAPPID_OPTION,
            appid in enabled and appid in realappid,
        )
    if new_text == text:
        logging.info("Options -onlinefix déjà à jour (%d activé(s))", len(enabled))
        return True
    try:
        tmp_path = path + ".steamluma.tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="") as file_:
            file_.write(new_text)
        os.replace(tmp_path, path)
    except OSError as err:
        logging.warning("Écriture localconfig.vdf impossible (Steam ouvert ?) : %s", err)
        return False
    logging.info("Options -onlinefix appliquées dans localconfig.vdf (%d activé(s))", len(enabled))
    return True



def _steam_file_backup_path(target_name):
    return os.path.join(STEAM_BACKUP_DIR, "{0}.bak".format(target_name))


def _file_digest(path):
    digest = hashlib.md5()
    with open(path, "rb") as file_:
        for chunk in iter(lambda: file_.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stealth_source_for_target(target_name):
    for source_name, target in STEALTH_DEPLOY_FILES:
        if target == target_name:
            return os.path.join(get_glinject_path(), source_name)
    return ""


def is_steam_stealth_file_injected(steam_dir=None, target_name=None, file_path=None):
    """True si le fichier Steam est la copie déployée depuis GLinject."""
    steam_dir = steam_dir or get_steam_directory()
    target_name = target_name or STEALTH_DEPLOY_FILES[0][1]
    file_path = file_path or os.path.join(steam_dir, target_name)
    injected_src = _stealth_source_for_target(target_name)
    if not injected_src or not os.path.isfile(file_path) or not os.path.isfile(injected_src):
        return False
    try:
        return _file_digest(file_path) == _file_digest(injected_src)
    except OSError:
        return False


def _backup_is_valid_original(target_name, backup_path):
    if not os.path.isfile(backup_path):
        return False
    injected_src = _stealth_source_for_target(target_name)
    if not injected_src or not os.path.isfile(injected_src):
        return True
    try:
        return _file_digest(backup_path) != _file_digest(injected_src)
    except OSError:
        return False


def _load_steam_user32_meta():
    if not os.path.isfile(STEALTH_USER32_META_PATH):
        return {"files": {}}
    try:
        with open(STEALTH_USER32_META_PATH, "r", encoding="utf-8") as file_:
            meta = json.load(file_)
    except (OSError, json.JSONDecodeError):
        return {"files": {}}
    if "files" not in meta:
        files = {}
        if "had_original" in meta:
            files["user32.dll"] = {"had_original": bool(meta["had_original"])}
        meta = {"files": files}
    return meta


def _save_steam_user32_meta(meta):
    os.makedirs(STEAM_BACKUP_DIR, exist_ok=True)
    with open(STEALTH_USER32_META_PATH, "w", encoding="utf-8") as file_:
        json.dump(meta, file_)


def mark_stealth_files_deployed(steam_dir):
    os.makedirs(BASE_PATH, exist_ok=True)
    with open(STEALTH_SESSION_MARKER, "w", encoding="utf-8") as file_:
        json.dump({"steam_path": os.path.abspath(steam_dir)}, file_)


def clear_stealth_files_marker():
    if os.path.isfile(STEALTH_SESSION_MARKER):
        os.remove(STEALTH_SESSION_MARKER)


def stealth_files_need_restore(steam_dir=None):
    if os.path.isfile(STEALTH_SESSION_MARKER):
        return True
    steam_dir = steam_dir or get_steam_directory()
    if not steam_dir:
        return False
    return any(
        is_steam_stealth_file_injected(steam_dir, target)
        for _, target in STEALTH_DEPLOY_FILES
    )


def backup_steam_stealth_files(steam_dir=None):
    """Sauvegarde les fichiers Steam avant modification par Stealth Luma."""
    steam_dir = steam_dir or get_steam_directory()
    if not steam_dir or not os.path.isdir(steam_dir):
        return False

    meta = _load_steam_user32_meta()
    files_meta = meta.setdefault("files", {})

    for _, target in STEALTH_DEPLOY_FILES:
        target_path = os.path.join(steam_dir, target)
        backup_path = _steam_file_backup_path(target)
        entry = files_meta.setdefault(target, {})

        if not os.path.isfile(target_path):
            entry.setdefault("had_original", False)
            continue

        if is_steam_stealth_file_injected(steam_dir, target, target_path):
            logging.warning(
                "%s Steam déjà injecté, sauvegarde ignorée pour ne pas écraser l'original",
                target,
            )
            continue

        if not os.path.isfile(backup_path):
            os.makedirs(STEAM_BACKUP_DIR, exist_ok=True)
            shutil.copy2(target_path, backup_path)
            logging.info("Sauvegarde Steam : %s -> %s", target_path, backup_path)
        entry["had_original"] = True

    _save_steam_user32_meta(meta)
    return True


def write_install_manifest(install_dir, language, steam_path=""):
    os.makedirs(BASE_PATH, exist_ok=True)
    manifest = {
        "install_dir": os.path.abspath(install_dir),
        "language": language,
        "steam_path": os.path.abspath(steam_path) if steam_path else "",
        "version": CURRENT_VERSION,
    }
    with open(INSTALL_MANIFEST_PATH, "w", encoding="utf-8") as file_:
        json.dump(manifest, file_, indent=4)
    return manifest


def load_install_manifest():
    if not os.path.isfile(INSTALL_MANIFEST_PATH):
        return {}
    try:
        with open(INSTALL_MANIFEST_PATH, "r", encoding="utf-8") as file_:
            return json.load(file_)
    except (OSError, json.JSONDecodeError) as err:
        logging.exception(err)
        return {}


def create_initial_config(language, install_dir=None):
    os.makedirs(BASE_PATH, exist_ok=True)
    config = Config(language=language, version=CURRENT_VERSION, manager_msg=True)
    ensure_steam_path(config)
    if install_dir:
        runtime = find_greenluma_runtime_path(os.path.join(install_dir, GLINJECT_DIR_NAME))
        if is_valid_greenluma_path(runtime):
            config.greenluma_path = runtime
    else:
        ensure_greenluma_path(config)
    config.export_config()
    if is_valid_steam_path(config.steam_path):
        backup_steam_stealth_files(config.steam_path)
    return config


def run_install_setup(language, install_dir):
    """Configuration initiale après installation (langue, manifeste, sauvegarde Steam)."""
    install_dir = os.path.abspath(install_dir)
    manifest = load_install_manifest()
    config_path = os.path.join(BASE_PATH, "config.json")
    if (
        manifest.get("install_dir") == install_dir
        and manifest.get("language") == language
        and manifest.get("version") == CURRENT_VERSION
        and os.path.isfile(config_path)
    ):
        logging.info("Configuration initiale déjà effectuée")
        return 0
    config = create_initial_config(language, install_dir=install_dir)
    write_install_manifest(
        install_dir,
        language,
        steam_path=config.steam_path,
    )
    logging.info("Configuration initiale terminée (%s)", language)
    return 0


def run_uninstall_restore():
    """Restaure Steam avant suppression des fichiers (appelé par le désinstallateur Inno)."""
    manifest = load_install_manifest()
    steam_path = manifest.get("steam_path") or ""
    restore_steam_after_uninstall(steam_dir=steam_path or None)
    logging.info("Restauration Steam terminée")
    return 0


def _restore_steam_target(steam_dir, target, had_original):
    dst = os.path.join(steam_dir, target)
    backup_path = _steam_file_backup_path(target)

    if had_original is False:
        if os.path.isfile(dst):
            os.remove(dst)
            logging.info("%s supprimé du dossier Steam (absent à l'origine)", target)
        return True

    if os.path.isfile(backup_path) and _backup_is_valid_original(target, backup_path):
        shutil.copy2(backup_path, dst)
        logging.info("%s Steam restauré depuis la sauvegarde", target)
        return True

    if os.path.isfile(dst) and is_steam_stealth_file_injected(steam_dir, target, dst):
        os.remove(dst)
        logging.info("%s injecté supprimé du dossier Steam", target)
        return True

    if not os.path.isfile(dst):
        return True

    logging.warning("Restauration %s impossible : fichier non reconnu comme injecté", target)
    return False


def restore_steam_stealth_files(steam_dir=None, restart_steam=False):
    """Restaure ou supprime les fichiers du mode furtif dans le dossier Steam."""
    steam_dir = steam_dir or get_steam_directory()
    if not steam_dir or not os.path.isdir(steam_dir):
        logging.warning("Restauration mode furtif ignorée : chemin Steam introuvable")
        return False

    meta = _load_steam_user32_meta()
    files_meta = meta.get("files", {})
    any_path = any(
        os.path.isfile(os.path.join(steam_dir, target))
        or os.path.isfile(_steam_file_backup_path(target))
        for _, target in STEALTH_DEPLOY_FILES
    )
    if not any_path and not files_meta:
        clear_stealth_files_marker()
        return False

    steam_was_running = is_steam_running()
    restored = False
    for attempt in range(5):
        if is_steam_running():
            if not close_steam(timeout=25):
                logging.warning(
                    "Steam encore actif avant restauration mode furtif (tentative %s/5)",
                    attempt + 1,
                )
            time.sleep(1)

        try:
            all_restored = True
            for _, target in STEALTH_DEPLOY_FILES:
                dst = os.path.join(steam_dir, target)
                backup_path = _steam_file_backup_path(target)
                had_original = files_meta.get(target, {}).get("had_original")
                if had_original is None:
                    if os.path.isfile(backup_path) and _backup_is_valid_original(target, backup_path):
                        had_original = True
                    elif os.path.isfile(dst) and is_steam_stealth_file_injected(steam_dir, target, dst):
                        had_original = False
                if not _restore_steam_target(steam_dir, target, had_original):
                    all_restored = False
            if all_restored:
                clear_stealth_files_marker()
                restored = True
                break
        except OSError as err:
            logging.warning(
                "Échec restauration mode furtif (tentative %s/5) : %s", attempt + 1, err
            )
            if attempt == 4:
                logging.exception(err)
            else:
                time.sleep(1.5)

    if restored and (restart_steam or steam_was_running):
        launch_steam(steam_dir)
        logging.info("Steam relancé sans les fichiers du mode furtif")

    return restored


def restore_steam_user32_if_needed():
    """Restaure les fichiers mode furtif si une session est active ou a été interrompue."""
    setup_logging()
    if not stealth_files_need_restore():
        return False
    manifest = load_install_manifest()
    steam_path = manifest.get("steam_path") or ""
    if config.steam_path:
        steam_path = steam_path or config.steam_path
    return restore_steam_stealth_files(steam_path or None)


def restore_steam_after_uninstall(steam_dir=None):
    """Restaure les fichiers Steam modifiés par Stealth Luma."""
    manifest = load_install_manifest()
    steam_dir = steam_dir or manifest.get("steam_path") or detect_steam_path()
    if not steam_dir or not os.path.isdir(steam_dir):
        logging.warning("Restauration Steam ignorée : chemin Steam introuvable")
        return False

    remove_stealth_files_from_steam(steam_dir)
    remove_legacy_steam_cfg(steam_dir)
    return True


def remove_stealth_files_from_steam(steam_dir=None):
    """Retire les DLL injectées, AppList et AppListManager.exe du dossier Steam."""
    steam_dir = steam_dir or get_steam_directory()
    if not steam_dir or not os.path.isdir(steam_dir):
        logging.warning("Nettoyage mode furtif ignoré : chemin Steam introuvable")
        return False

    restore_steam_stealth_files(steam_dir)

    lua_path = os.path.join(get_steam_lua_path(steam_dir), "steamluma.lua")
    if os.path.isfile(lua_path):
        os.remove(lua_path)
        logging.info("Lua InsaneFamilyPatch supprimé : %s", lua_path)

    remove_steam_insane_family_toml(steam_dir)

    applist_path = get_steam_applist_path(steam_dir)
    if os.path.isdir(applist_path):
        shutil.rmtree(applist_path)
        logging.info("Dossier AppList Steam supprimé : %s", applist_path)

    manager_path = os.path.join(steam_dir, STEALTH_APPLIST_MANAGER)
    if os.path.isfile(manager_path):
        os.remove(manager_path)
        logging.info("%s supprimé du dossier Steam", STEALTH_APPLIST_MANAGER)

    return True


def remove_local_app_data():
    if os.path.isdir(BASE_PATH):
        shutil.rmtree(BASE_PATH)
        logging.info("Données locales supprimées : %s", BASE_PATH)


def deploy_stealth_files_to_steam(steam_dir=None, glinject_path=None):
    """Copie InsaneFamily.dll et xinput1_4.dll (InsaneFamilyPatch) vers Steam."""
    steam_dir = steam_dir or get_steam_directory()
    glinject = os.path.abspath(glinject_path or get_glinject_path())

    for source_name, _ in STEALTH_DEPLOY_FILES:
        source_path = os.path.join(glinject, source_name)
        if not os.path.isfile(source_path):
            raise FileNotFoundError(
                "{0} introuvable dans GLinject.".format(source_name)
            )

    backup_steam_stealth_files(steam_dir)

    meta = _load_steam_user32_meta()
    files_meta = meta.setdefault("files", {})
    for _, target in STEALTH_DEPLOY_FILES:
        target_path = os.path.join(steam_dir, target)
        entry = files_meta.setdefault(target, {})
        if "had_original" not in entry:
            entry["had_original"] = (
                os.path.isfile(target_path)
                and not is_steam_stealth_file_injected(steam_dir, target, target_path)
            )
    _save_steam_user32_meta(meta)

    for source_name, target in STEALTH_DEPLOY_FILES:
        source_path = os.path.join(glinject, source_name)
        target_path = os.path.join(steam_dir, target)
        shutil.copy2(source_path, target_path)
        logging.info("%s copié vers %s", source_name, target_path)

    manager_src = os.path.join(glinject, STEALTH_APPLIST_MANAGER)
    if os.path.isfile(manager_src):
        shutil.copy2(manager_src, os.path.join(steam_dir, STEALTH_APPLIST_MANAGER))
        logging.info("%s copié vers le dossier Steam", STEALTH_APPLIST_MANAGER)

    mark_stealth_files_deployed(steam_dir)


def launch_steam(steam_dir=None):
    steam_dir = os.path.abspath(steam_dir) if steam_dir else get_steam_directory()
    steam_exe = os.path.join(steam_dir, "Steam.exe")
    if not os.path.isfile(steam_exe):
        steam_exe = get_steam_exe_path()
        steam_dir = get_steam_directory()
    remove_legacy_steam_cfg(steam_dir)
    subprocess.Popen([steam_exe], cwd=steam_dir)
    logging.info("Steam lancé depuis %s", steam_dir)


STEAM_ACCOUNT_ID_OFFSET = 76561197960265728
STEAM_ACHIEVEMENT_CACHE_MAX_APPS = 64


def get_steam_account_id(steam_dir=None, steam_id=""):
    """Compte Steam local (SteamID3) à partir du SteamID64 ou de loginusers.vdf."""
    steam_id = str(steam_id or "").strip()
    if steam_id.isdigit():
        account_id = int(steam_id) - STEAM_ACCOUNT_ID_OFFSET
        if 0 < account_id <= 0xFFFFFFFF:
            return str(account_id)

    target_dir = steam_dir or get_steam_directory()
    for account in get_steam_saved_accounts(target_dir):
        if not account.get("most_recent"):
            continue
        raw = str(account.get("steam_id", "")).strip()
        if raw.isdigit():
            account_id = int(raw) - STEAM_ACCOUNT_ID_OFFSET
            if 0 < account_id <= 0xFFFFFFFF:
                return str(account_id)

    userdata = os.path.join(target_dir, "userdata")
    if os.path.isdir(userdata):
        candidates = sorted(
            name
            for name in os.listdir(userdata)
            if name.isdigit() and os.path.isdir(os.path.join(userdata, name))
        )
        if candidates:
            return candidates[-1]
    return ""


def get_steam_stats_path(steam_dir, account_id, appid):
    return os.path.join(
        steam_dir,
        "appcache",
        "stats",
        "UserGameStats_{0}_{1}.bin".format(account_id, appid),
    )


class AchievementCache:
    """Garde en mémoire les stats Steam d'un jeu et les réécrit avec son vrai AppID à la fermeture."""

    def __init__(self, steam_dir, account_id):
        self.steam_dir = steam_dir
        self.account_id = str(account_id)
        self._sessions = {}

    def path_for(self, appid):
        return get_steam_stats_path(self.steam_dir, self.account_id, appid)

    @staticmethod
    def _read(path):
        try:
            with open(path, "rb") as file_:
                return file_.read()
        except OSError:
            return b""

    def begin(self, appid):
        appid = str(appid)
        path = self.path_for(appid)
        blob = self._read(path)
        self._sessions.pop(appid, None)
        while len(self._sessions) >= STEAM_ACHIEVEMENT_CACHE_MAX_APPS:
            self._sessions.pop(next(iter(self._sessions)))
        self._sessions[appid] = {"path": path, "blob": blob}
        return blob

    def poll(self, appid):
        session = self._sessions.get(str(appid))
        if session is None:
            return b""
        blob = self._read(session["path"])
        if blob and blob != session["blob"]:
            session["blob"] = blob
        return session["blob"]

    def flush(self, appid):
        appid = str(appid)
        session = self._sessions.pop(appid, None)
        if session is None:
            return ""

        path = session["path"]
        latest = self._read(path)
        cached = session.get("blob") or b""
        final_blob = latest or cached
        if not final_blob:
            return ""

        if final_blob != latest:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp_path = path + ".tmp"
                with open(tmp_path, "wb") as file_:
                    file_.write(final_blob)
                os.replace(tmp_path, path)
            except OSError as err:
                logging.warning("Écriture succès Steam impossible pour %s : %s", appid, err)
                return ""
            logging.info(
                "Succès Steam restaurés depuis le cache pour AppID %s (%d octets)",
                appid,
                len(final_blob),
            )
        else:
            logging.info(
                "Succès Steam prêts pour l'AppID %s (%d octets)",
                appid,
                len(final_blob),
            )
        return path

    def flush_all(self):
        return [
            self.flush(appid)
            for appid in list(self._sessions.keys())
        ]


def _get_installed_app_install_dirs(steam_path):
    """AppID -> dossier d'installation (pour repérer un jeu par son exécutable)."""
    result = {}
    if not steam_path or not os.path.isdir(steam_path):
        return result
    for library in get_steam_library_folders(steam_path):
        steamapps = os.path.join(library, "steamapps")
        if not os.path.isdir(steamapps):
            continue
        for filename in os.listdir(steamapps):
            if not filename.startswith("appmanifest_") or not filename.endswith(".acf"):
                continue
            try:
                with open(os.path.join(steamapps, filename), "r", encoding="utf-8", errors="ignore") as file_:
                    content = file_.read()
            except OSError:
                continue
            appid = _parse_acf_value(content, "appid") or filename[len("appmanifest_"):-4]
            install_dir = _parse_acf_value(content, "installdir")
            if appid.isdigit() and install_dir:
                result[appid] = os.path.join(steamapps, "common", install_dir)
    return result


def find_running_steam_game_appids(steam_dir=None, known_appids=None):
    """AppID des jeux Steam en cours d'exécution (environnement Steam ou dossier d'installation)."""
    try:
        import psutil
    except ImportError:
        return set()

    known = {
        str(appid)
        for appid in (known_appids or [])
        if str(appid).isdigit()
    }
    skip_names = {"steam.exe", "steamwebhelper.exe", "steamservice.exe"}
    running = set()
    exe_paths = []

    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            info = proc.info
            name = (info.get("name") or "").lower()
            if name in skip_names:
                continue
            exe = info.get("exe") or ""
            if exe:
                exe_paths.append(exe)
            env = proc.environ()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            continue
        for key in ("SteamAppId", "SteamGameId"):
            value = str(env.get(key) or "").strip()
            if not value.isdigit() or int(value) <= 0:
                continue
            if not known or value in known:
                running.add(value)
            break

    steam_path = steam_dir or ""
    if steam_path and is_valid_steam_path(steam_path):
        for appid, install_dir in _get_installed_app_install_dirs(steam_path).items():
            if known and appid not in known:
                continue
            root = os.path.normcase(os.path.abspath(install_dir))
            sep = os.sep
            for exe in exe_paths:
                exe_norm = os.path.normcase(os.path.abspath(exe))
                if exe_norm.startswith(root + sep):
                    running.add(appid)
                    break

    return running


STEAM_APP_CACHE_PATH = os.path.join(BASE_PATH, "steam_app_cache.json")
STEAM_SKIP_APPIDS = {
    "228980",   # Steamworks Common Redistributables
    "1070560",  # Steam Linux Runtime
    "1391110",  # Steam Linux Runtime
    "1493710",  # Proton
    "1628350",  # Steamworks Common Redistributables
}
STEAM_SKIP_NAME_PARTS = (
    "steamworks",
    "proton",
    "steam linux runtime",
    "directx",
    "redistributable",
    "vcredist",
)


def _parse_acf_value(content, key):
    match = re.search(rf'"{re.escape(key)}"\s+"((?:\\.|[^"\\])*)"', content)
    if not match:
        return ""
    return match.group(1).replace("\\\\", "\\").replace('\\"', '"')


def get_steam_library_folders(steam_path):
    folders = []
    seen = set()

    def add(path):
        if not path:
            return
        abs_path = os.path.abspath(path)
        key = os.path.normcase(abs_path)
        if key not in seen and os.path.isdir(abs_path):
            seen.add(key)
            folders.append(abs_path)

    add(steam_path)

    for rel_path in ("steamapps/libraryfolders.vdf", "config/libraryfolders.vdf"):
        vdf_path = os.path.join(steam_path, rel_path)
        if not os.path.isfile(vdf_path):
            continue
        try:
            with open(vdf_path, "r", encoding="utf-8", errors="ignore") as file_:
                content = file_.read()
            for match in re.finditer(r'"path"\s+"((?:\\.|[^"\\])*)"', content):
                add(match.group(1).replace("\\\\", "\\"))
        except OSError as err:
            logging.warning("Impossible de lire %s : %s", vdf_path, err)
        break

    return folders


def scan_installed_steam_apps(steam_path):
    installed = {}

    for library in get_steam_library_folders(steam_path):
        steamapps = os.path.join(library, "steamapps")
        if not os.path.isdir(steamapps):
            continue

        for filename in os.listdir(steamapps):
            if not filename.startswith("appmanifest_") or not filename.endswith(".acf"):
                continue

            manifest_path = os.path.join(steamapps, filename)
            try:
                with open(manifest_path, "r", encoding="utf-8", errors="ignore") as file_:
                    content = file_.read()
            except OSError:
                continue

            appid = _parse_acf_value(content, "appid")
            name = _parse_acf_value(content, "name")
            if appid and name:
                installed[appid] = name

    return installed


def _should_skip_steam_app(appid, name):
    if appid in STEAM_SKIP_APPIDS:
        return True
    name_lower = name.lower()
    return any(part in name_lower for part in STEAM_SKIP_NAME_PARTS)


def _load_steam_app_cache():
    if not os.path.isfile(STEAM_APP_CACHE_PATH):
        return {}
    try:
        with open(STEAM_APP_CACHE_PATH, "r", encoding="utf-8") as file_:
            return json.load(file_)
    except (OSError, json.JSONDecodeError):
        return {}


def _save_steam_app_cache(cache):
    try:
        os.makedirs(BASE_PATH, exist_ok=True)
        with open(STEAM_APP_CACHE_PATH, "w", encoding="utf-8") as file_:
            json.dump(cache, file_)
    except OSError as err:
        logging.warning("Impossible d'enregistrer le cache Steam : %s", err)


def get_steam_app_metadata(appid, cache=None, include_dlc_list=True):
    if cache is None:
        cache = _load_steam_app_cache()

    cached = cache.get(str(appid))
    if cached:
        has_name = bool(cached.get("name"))
        has_dlc = "dlc" in cached
        if has_name and (not include_dlc_list or has_dlc):
            return cached

    filters = "basic,dlc" if include_dlc_list else "basic"
    metadata = {"type": "game", "name": "", "dlc": cached.get("dlc", []) if cached else []}
    try:
        response = requests.get(
            "https://store.steampowered.com/api/appdetails",
            params={"appids": appid, "filters": filters},
            timeout=12,
        )
        payload = response.json().get(str(appid), {})
        if payload.get("success"):
            data = payload.get("data", {})
            metadata = {
                "type": data.get("type", "game"),
                "name": data.get("name", ""),
                "dlc": data.get("dlc", metadata.get("dlc", [])),
            }
    except (ConnectionError, ConnectTimeout, ValueError, requests.RequestException) as err:
        logging.debug("Métadonnées Steam indisponibles pour %s : %s", appid, err)

    cache[str(appid)] = metadata
    return metadata


def resolve_steam_app_name(appid, cache, installed):
    appid = str(appid)
    if appid in installed:
        return installed[appid]

    cached = cache.get(appid)
    if cached and cached.get("name"):
        return cached["name"]

    metadata = get_steam_app_metadata(appid, cache, include_dlc_list=False)
    if metadata.get("name"):
        return metadata["name"]

    return "DLC {0}".format(appid)


def _steam_store_slug(name):
    slug = re.sub(r"[^\w\s-]", "", name)
    return slug.replace(" ", "_")


def fetch_game_dlcs(appid, game_name):
    """Récupère tous les DLC d'un jeu avec leurs noms (1 requête par page de 64)."""
    slug = _steam_store_slug(game_name) if game_name else "game"
    all_dlcs = []
    start = 0
    page_size = 64

    while True:
        try:
            response = requests.get(
                "https://store.steampowered.com/dlc/{0}/{1}/ajaxgetfilteredrecommendations".format(appid, slug),
                params={"sort": "newreleases", "count": page_size, "start": start},
                timeout=15,
            )
        except (ConnectionError, ConnectTimeout, requests.RequestException) as err:
            logging.debug("Liste DLC indisponible pour %s : %s", appid, err)
            break

        if not response.text.startswith("{"):
            break

        payload = response.json()
        if not payload.get("success"):
            break

        dlcs = parseDlcs(payload.get("results_html", ""))
        all_dlcs.extend(dlcs)
        start += page_size
        total = payload.get("total_count", 0)
        if start >= total or not dlcs:
            break

    return all_dlcs


def _cache_dlc_names(dlcs, cache):
    for dlc in dlcs:
        cache[str(dlc.id)] = {"type": "dlc", "name": dlc.name, "dlc": []}


def get_installed_games_with_extensions(steam_path):
    """Retourne les jeux installés et tous leurs DLC/extensions (via l'API Steam)."""
    if not is_valid_steam_path(steam_path):
        return []

    installed = scan_installed_steam_apps(steam_path)
    if not installed:
        return []

    cache = _load_steam_app_cache()
    result = []
    seen_ids = set()
    game_ids = []

    for appid, manifest_name in installed.items():
        if _should_skip_steam_app(appid, manifest_name):
            continue

        metadata = get_steam_app_metadata(appid, cache)
        app_type = metadata.get("type", "game")
        if app_type == "dlc":
            continue
        if app_type in ("game", "demo", "beta"):
            game_ids.append(appid)

    for appid in sorted(game_ids, key=lambda app_id: installed[app_id].lower()):
        name = installed[appid]
        result.append(Game(appid, name, "Game"))
        seen_ids.add(appid)

        metadata = get_steam_app_metadata(appid, cache)
        dlcs = fetch_game_dlcs(appid, name)

        if not dlcs:
            for dlc_id in metadata.get("dlc", []):
                dlc_id = str(dlc_id)
                if dlc_id in seen_ids:
                    continue
                dlc_name = resolve_steam_app_name(dlc_id, cache, installed)
                dlcs.append(Game(dlc_id, dlc_name, "DLC"))

        _cache_dlc_names(dlcs, cache)
        for dlc in dlcs:
            if dlc.id not in seen_ids:
                result.append(dlc)
                seen_ids.add(dlc.id)

    for appid, manifest_name in installed.items():
        if appid in seen_ids or _should_skip_steam_app(appid, manifest_name):
            continue

        metadata = get_steam_app_metadata(appid, cache)
        if metadata.get("type") == "dlc":
            result.append(Game(appid, manifest_name, "DLC"))
            seen_ids.add(appid)

    _save_steam_app_cache(cache)

    logging.info("%d entrée(s) importée(s) depuis la bibliothèque Steam", len(result))
    return result


#-------------
setup_logging()
logging.info("%s %s", APP_NAME, CURRENT_VERSION)
config = Config.load_config()
query_filter = re.compile("[ \u00a9\u00ae\u2122]")

@contextmanager
def get_config():
    global config
    try:
        if config:
            yield config
        else:
            config = Config.load_config()
    finally:
        config.export_config()

def createFiles(games, steam_dir=None, profile_manager=None):
    """Génère l'AppList dans le dossier Steam : un AppID par fichier .txt."""
    if not is_valid_steam_path(config.steam_path):
        raise RuntimeError("Chemin Steam invalide. Configurez Steam dans les paramètres.")

    applist_path = get_steam_applist_path(steam_dir)
    if os.path.exists(applist_path):
        shutil.rmtree(applist_path)
        time.sleep(0.5)

    os.makedirs(applist_path, exist_ok=True)

    for i in range(len(games)):
        with open(os.path.join(applist_path, "{0}.txt".format(i)), "w") as file:
            file.write(games[i].id)

    write_insane_family_lua(games, steam_dir=steam_dir, applist_path=applist_path)
    write_insane_family_toml(
        games,
        steam_dir=steam_dir,
        applist_path=applist_path,
        profile_manager=profile_manager,
    )
    logging.info("AppList créée dans %s (%d entrée(s))", applist_path, len(games))


def get_steam_lua_path(steam_dir=None):
    target_dir = steam_dir or get_steam_directory()
    return os.path.join(target_dir, "config", "lua")


def write_insane_family_lua(games, steam_dir=None, applist_path=None):
    """Écrit les AppID du profil dans config/lua pour InsaneFamilyPatch."""
    if applist_path:
        steam_dir = os.path.dirname(os.path.abspath(applist_path))
    lua_dir = get_steam_lua_path(steam_dir)
    os.makedirs(lua_dir, exist_ok=True)

    lines = ["-- Genere par Stealth Luma : AppID du profil actif"]
    for game in games:
        appid = str(game.id).strip()
        if appid.isdigit():
            lines.append("addappid({0})".format(appid))

    with open(os.path.join(lua_dir, "steamluma.lua"), "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")

    logging.info("Lua InsaneFamilyPatch écrit dans %s (%d AppID)", lua_dir, len(lines) - 1)


def get_steam_toml_path(steam_dir=None):
    target_dir = steam_dir or get_steam_directory()
    return os.path.join(target_dir, STEAMLUA_TOML_NAME)


def _format_toml_appids(games):
    """AppID numériques uniques (Game ou identifiant brut), dans l'ordre donné."""
    appids = []
    seen = set()
    for game in games:
        raw = str(getattr(game, "id", game)).strip()
        if not raw.isdigit():
            continue
        appid = int(raw)
        if not 0 < appid <= 0xFFFFFFFF or appid in seen:
            continue
        seen.add(appid)
        appids.append(str(appid))
    return appids


def collect_server_hidden_games(games=None, steam_dir=None, profile_manager=None):
    """Union des AppID connus (profil actif, tous profils, jeux installés)."""
    collected = []
    for game in games or []:
        collected.append(str(getattr(game, "id", game)))

    if profile_manager is None:
        try:
            profile_manager = ProfileManager()
        except Exception:
            profile_manager = None
    if profile_manager is not None:
        for profile in profile_manager.profiles.values():
            for game in getattr(profile, "games", []) or []:
                collected.append(str(game.id))

    target_dir = steam_dir or (config.steam_path if config else "")
    if target_dir and is_valid_steam_path(target_dir):
        for appid, name in scan_installed_steam_apps(target_dir).items():
            if not _should_skip_steam_app(appid, name):
                collected.append(str(appid))

    # Les jeux en mode en ligne doivent rester hors du filtre famille : la DLL
    # les renvoie au serveur en AppID 480 (Spacewar), le filtre ne doit pas
    # toucher leurs rapports CMsgClientGamesPlayed.
    onlinefix = set(get_onlinefix_appids())
    return [
        appid for appid in _format_toml_appids(collected)
        if appid not in onlinefix
    ]


def write_insane_family_toml(games, steam_dir=None, applist_path=None, profile_manager=None):
    """Écrit opensteamtool.toml : masque tous les AppID connus côté serveur Steam."""
    if applist_path:
        steam_dir = os.path.dirname(os.path.abspath(applist_path))
    steam_dir = steam_dir or get_steam_directory()
    toml_path = get_steam_toml_path(steam_dir)
    appids = collect_server_hidden_games(
        games,
        steam_dir=steam_dir,
        profile_manager=profile_manager,
    )

    if os.path.isfile(toml_path) and not os.path.isfile(STEAMLUA_TOML_BACKUP_PATH):
        try:
            with open(toml_path, "r", encoding="utf-8", errors="ignore") as file_:
                existing = file_.read()
            if STEAMLUA_TOML_MARKER not in existing:
                os.makedirs(STEAM_BACKUP_DIR, exist_ok=True)
                shutil.copy2(toml_path, STEAMLUA_TOML_BACKUP_PATH)
                logging.info("Sauvegarde opensteamtool.toml : %s", STEAMLUA_TOML_BACKUP_PATH)
        except OSError as err:
            logging.warning("Sauvegarde opensteamtool.toml impossible : %s", err)

    lines = [
        STEAMLUA_TOML_MARKER,
        "[presence]",
        # "spacewar" diffuse le vrai nom du jeu ; "none" laisse Steam servir
        # un état sans nom, donc rien n'apparaît sur le profil.
        'display = "none"',
        "",
        "[family_share]",
        "enabled = true",
        "appids = [{0}]".format(", ".join(appids)),
    ]
    with open(toml_path, "w", encoding="utf-8") as file_:
        file_.write("\n".join(lines) + "\n")

    logging.info(
        "Config InsaneFamilyPatch écrite dans %s (%d AppID famille)",
        toml_path,
        len(appids),
    )


def remove_steam_insane_family_toml(steam_dir=None):
    """Retire opensteamtool.toml généré et restaure l'original sauvegardé s'il existe."""
    toml_path = get_steam_toml_path(steam_dir)
    if os.path.isfile(toml_path):
        os.remove(toml_path)
        logging.info("Config InsaneFamilyPatch supprimée : %s", toml_path)

    if os.path.isfile(STEAMLUA_TOML_BACKUP_PATH):
        shutil.copy2(STEAMLUA_TOML_BACKUP_PATH, toml_path)
        os.remove(STEAMLUA_TOML_BACKUP_PATH)
        logging.info("opensteamtool.toml d'origine restauré : %s", toml_path)


def parseSteamDB(html):
    p = parser(html, "html.parser")

    rows = p.find_all("tr", class_="app")

    games = []
    for row in rows:
        data = row("td")
        if data[1].get_text() != "Unknown":
            game = Game(data[0].get_text(), data[2].get_text(), data[1].get_text())
            games.append(game)

    return games

def parseDlcs(html):
    p = parser(html, "html.parser")

    dlcs = p.find_all("div", class_="recommendation")

    games = []
    for dlc in dlcs:
        appid = dlc.find("a")["data-ds-appid"]
        name = dlc.find("span", class_="color_created").get_text()
        games.append(Game(appid, name, "DLC"))

    return games

def getDlcs(storeUrl):
    if "app/" not in storeUrl:
        return []
    appinfo = storeUrl.split("app/")[1].split("/")
    appid = appinfo[0]
    game_name = appinfo[1].replace("_", " ").replace("-", " ") if len(appinfo) > 1 and appinfo[1] else ""
    return fetch_game_dlcs(appid, game_name)

def parseGames(html, query):
    query = query_filter.sub("", query.lower())
    p = parser(html, "html.parser")

    results = p.find_all("a", class_="search_result_row")

    games = []
    for result in results:
        if result.has_attr("data-ds-appid"):
            appid = result["data-ds-appid"]
            name = result.find("span", class_="title").get_text()
            # Filter out garbage
            if "," not in appid and query in query_filter.sub("", name.lower()):
                games.append(Game(appid, name, "Game"))
                games.extend(getDlcs(result["href"]))

    return games

def queryfy(input_):
    arr = input_.split()
    result = arr.pop(0)
    for word in arr:
        result = result + "+" + word
    print(result)
    return result

def queryGames(query):
    try:
        if config.use_steamdb and False:
            scraper = cloudscraper.create_scraper()
            params = {"a": "app", "q": query, "type": -1, "category": 0}
            response = scraper.get("https://steamdb.info/search/", params=params)
            return parseSteamDB(response.content)
        else:
            params = {"term": query, "count": 25, "start": 0, "category1": 998}
            response = requests.get("https://store.steampowered.com/search/results", params=params)
            return parseGames(response.text, query)
    except (ConnectionError, ConnectTimeout, CloudflareException, CaptchaException) as err:
        logging.exception(err)
        return err

def normalize_version_tag(tag):
    if not tag:
        return ""
    return str(tag).strip().lstrip("vV")


def version_tuple(version_string):
    version_string = normalize_version_tag(version_string)
    parts = []
    for piece in re.split(r"[.\-+]", version_string):
        if piece.isdigit():
            parts.append(int(piece))
        elif piece:
            break
    return tuple(parts)


def is_remote_version_newer(remote_version, local_version):
    remote = version_tuple(remote_version)
    local = version_tuple(local_version)
    if not remote:
        return False
    return remote > local


def fetch_latest_release_info():
    """Récupère la dernière release GitHub et l'URL du installateur .exe."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "{0}/{1}".format(APP_NAME, CURRENT_VERSION),
    }
    response = requests.get(GITHUB_API_LATEST_RELEASE, headers=headers, timeout=20)
    response.raise_for_status()
    payload = response.json()
    tag = normalize_version_tag(payload.get("tag_name", ""))
    download_url = ""
    for asset in payload.get("assets", []):
        name = asset.get("name", "")
        if name.startswith(SETUP_INSTALLER_PREFIX) and name.lower().endswith(".exe"):
            download_url = asset.get("browser_download_url", "")
            break
    if not download_url and tag:
        download_url = (
            "https://github.com/{0}/releases/download/v{1}/{2}{1}.exe".format(
                GITHUB_REPO, tag, SETUP_INSTALLER_PREFIX
            )
        )
    return {
        "version": tag,
        "download_url": download_url,
        "page_url": payload.get("html_url", GITHUB_RELEASES_LATEST),
    }


def check_for_application_update():
    """Retourne les infos de release si une version plus récente est disponible."""
    if "-NoUpdate" in sys.argv or not config.check_update:
        return None
    try:
        info = fetch_latest_release_info()
        if not info.get("version") or not info.get("download_url"):
            logging.warning("Release GitHub sans installateur détectable")
            return None
        if is_remote_version_newer(info["version"], CURRENT_VERSION):
            logging.info(
                "Mise à jour disponible : %s (actuel %s)",
                info["version"],
                CURRENT_VERSION,
            )
            return info
        logging.info("Application à jour (%s)", CURRENT_VERSION)
    except Exception as err:
        logging.exception("Échec de la vérification des mises à jour : %s", err)
    return None


def download_setup_installer(download_url, version):
    """Télécharge l'installateur de mise à jour vers le dossier temporaire."""
    if not download_url:
        raise ValueError("URL de téléchargement vide")

    filename = "{0}{1}.exe".format(SETUP_INSTALLER_PREFIX, version)
    dest = os.path.join(tempfile.gettempdir(), filename)
    headers = {
        "User-Agent": "{0}/{1}".format(APP_NAME, CURRENT_VERSION),
        "Accept": "application/octet-stream",
    }
    with requests.get(
        download_url,
        headers=headers,
        stream=True,
        timeout=120,
        allow_redirects=True,
    ) as response:
        response.raise_for_status()
        with open(dest, "wb") as outfile:
            for chunk in response.iter_content(chunk_size=65536):
                if chunk:
                    outfile.write(chunk)

    if not os.path.isfile(dest) or os.path.getsize(dest) < 1024:
        raise OSError("Fichier téléchargé invalide ou incomplet")

    logging.info("Installateur téléchargé : %s", dest)
    return dest


def launch_setup_installer(installer_path):
    """Lance l'installateur (désinstalle l'ancienne version via Inno Setup)."""
    installer_path = os.path.abspath(installer_path)
    if not os.path.isfile(installer_path):
        raise FileNotFoundError(installer_path)
    if sys.platform == "win32":
        os.startfile(installer_path)
    else:
        subprocess.Popen([installer_path], close_fds=True)
    logging.info("Installateur lancé : %s", installer_path)


def runUpdater():
    """Conservé pour compatibilité : la vérification est faite dans l'interface."""
    return
