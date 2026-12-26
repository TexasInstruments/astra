"""
Global configuration file
"""
import json
from datetime import datetime
from pprint import pformat
from pathlib import Path

from robot.api.deco import keyword
from astra.utils.singleton import Singleton

class GlobalConfig(Singleton):
    """Global configuration class

    Args:
        @param Singleton : Inherites singleton behaviour
    """

    #* --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False

    #* ---------USER KEYWORD METHODS

    @keyword('SET GLOBAL CONFIG FILE PATH')
    def set_global_config_file_path(self, file_path="config/project_config/global_config.json"):
        """Set the file path for the global file

        Args:
            @param file_path (str, optional): file path for json for global settings.
                            Defaults to "config/project_config/global_config.json".

        Usage:
            GlobalConfig.SET GLOBAL CONFIG FILE PATH    file_path
        """
        self.global_config_file_path = file_path
        self._parse_global_config_file()

    @keyword('GLOBAL CONFIG SETUP')
    def global_config_setup(self, file_path: str):
        """Setup global configuration by supplying the location of the json file.
           Creates directories for log files and to download the binaries.

        Args:
            @param file_path (str): File path for json configuration file

        Usage:
            GlobalConfig.GLOBAL CONFIG SETUP   file_path
        """
        self.set_global_config_file_path(file_path)
        self.create_log_file_dir()
        self.create_binary_file_dir()

    #* ---------CLASS METHODS

    def __init__(self):
        self.global_config_file_path = 'config/project_config/global_config.json'
        self.global_config_dict = {}
        self.root_path = Path(__file__).resolve().parent.parent.parent

        # add datetime in global config
        local_datetime = datetime.now()
        self.global_config_dict['datetime'] = local_datetime
        self.global_config_dict['datetime_str'] = str(local_datetime).replace(' ', '_').replace(':', '-') #pylint:disable = line-too-long

    def __str__(self):
        return pformat(self.global_config_dict)

    def get(self, key):
        """Get function for global settings

        Args:
            @param key (_type_): key to search with in the global settings dictionary

        Returns:
            _type_: value for the key pair
        """
        if key in self.global_config_dict :
            return self.global_config_dict.get(key, None)
        raise RuntimeError("Requested Key does not exist in Global Configuration Dictionary")
            #! Anything to be returned here? Good practice?

    def set(self, key, value, force_update=False):
        """Set the particular key value pair in the global settings

        Args:
            @param key (_type_): Key to set
            @param value (_type_): Value to set
            @param force_update (bool, optional): Forcefully update the value. Defaults to False.

        Returns:
            _type_: Status of the operation. 
                    True if set else False
        """
        if key not in self.global_config_dict:
            self.global_config_dict[key] = value
            return True

        if force_update:
            self.global_config_dict[key] = value
            return True

        return False

    def update(self, key, value):
        """Update a specific key value pair
        """
        try:
            self.global_config_dict.update({key: value})
            return True
        except Exception: #pylint:disable = broad-exception-caught
            print("[ Error ] Key does not exist in Global Config Dictionary,"
                  + "use the set() method instead")
            return False

    def get_bench_file_dir_path(self):
        """Return the bench file directory path
        """
        path = self.global_config_dict.get('bench_file_dir_path')
        if path is None:
            raise RuntimeError("'bench_file_dir_path' not set in global config")
        return self.root_path / path

    def get_log_file_dir_path(self):
        """Return the log file directory path
        """
        path = self.global_config_dict.get('log_file_path')
        if path is None:
            raise RuntimeError("'log_file_path' not set in global config")
        return self.root_path / path

    def _parse_global_config_file(self):
        try:
            with open(self.global_config_file_path, 'r', encoding='utf-8-sig') as file:
                # Merge into the existing dictionary: replacing it would drop the
                # session datetime values created in __init__.
                self.global_config_dict.update(json.load(file))
        except Exception as e:
            raise RuntimeError(
                f"Failed to parse global config '{self.global_config_file_path}': {e}") from e

    def create_log_file_dir(self):
        """Create log file directory"""
        abs_path = self._create_dir('log_file_path')
        abs_path = abs_path / self.get("datetime_str")
        abs_path.mkdir(parents=True, exist_ok=True)
        self.set('log_file_abs_path', abs_path)

    def create_binary_file_dir(self):
        """Create binary file directory"""
        abs_path = self._create_dir('binary_file_path')
        self.set('binary_file_abs_path', abs_path)

    def _create_dir(self, path_key: str) -> Path:
        """Create a build-type-partitioned subdirectory under root_path/path_key.

        Returns the created Path.
        """
        build_type = self.get("build_type")
        known_types = {"development", "nightly", "release"}
        if build_type not in known_types:
            print(f"[ Warning ] Unknown build_type '{build_type}'."
                  f" Expected one of {sorted(known_types)}.")
            build_type = "unknown"

        abs_path = self.root_path / self.get(path_key) / build_type / self.get("platform")
        abs_path.mkdir(parents=True, exist_ok=True)
        return abs_path


if __name__ == '__main__':
    # Verification of every GlobalConfig keyword and method using temporary
    # config files and directories. No project files are needed.
    # Run with:  python3 global_config.py
    import tempfile

    work_dir = Path(tempfile.mkdtemp())

    def write_config(name: str, content: dict, encoding: str = "utf-8") -> str:
        path = work_dir / name
        path.write_text(json.dumps(content), encoding=encoding)
        return str(path)

    base_settings = {"log_file_path": "logs", "binary_file_path": "bins",
                     "bench_file_dir_path": "benches", "platform": "am64x",
                     "build_type": "nightly"}
    config_path = write_config("global.json", base_settings)

    config = GlobalConfig()
    assert GlobalConfig() is config
    config.root_path = work_dir
    print("[PASS] GlobalConfig is a singleton")
    assert "datetime_str" in config.global_config_dict
    print("[PASS] the session date and time are recorded at creation")

    # Paths are not available before a config file is loaded
    for getter, key in ((config.get_log_file_dir_path, "log_file_path"),
                        (config.get_bench_file_dir_path, "bench_file_dir_path")):
        try:
            getter()
            raise RuntimeError("expected RuntimeError for an unset path")
        except RuntimeError as err:
            assert key in str(err), err
    print("[PASS] directory getters name the missing key")

    # SET GLOBAL CONFIG FILE PATH
    try:
        config.set_global_config_file_path(str(work_dir / "missing.json"))
        raise RuntimeError("expected RuntimeError for a missing file")
    except RuntimeError as err:
        assert "Failed to parse global config" in str(err), err
        print("[PASS] SET GLOBAL CONFIG FILE PATH raises a clear error for a missing file")
    (work_dir / "broken.json").write_text("{not json", encoding="utf-8")
    try:
        config.set_global_config_file_path(str(work_dir / "broken.json"))
        raise RuntimeError("expected RuntimeError for malformed JSON")
    except RuntimeError as err:
        assert "broken.json" in str(err), err
        print("[PASS] SET GLOBAL CONFIG FILE PATH raises a clear error for malformed JSON")
    config.set_global_config_file_path(config_path)
    assert config.get("platform") == "am64x"
    assert config.get_log_file_dir_path() == work_dir / "logs"
    assert config.get_bench_file_dir_path() == work_dir / "benches"
    print("[PASS] SET GLOBAL CONFIG FILE PATH loads the file and the directory getters work")
    config.set_global_config_file_path(write_config("bom.json", base_settings, "utf-8-sig"))
    assert config.get("platform") == "am64x"
    print("[PASS] SET GLOBAL CONFIG FILE PATH loads a file with a UTF-8 BOM")

    # get / set / update
    try:
        config.get("absent")
        raise RuntimeError("expected RuntimeError for an absent key")
    except RuntimeError:
        print("[PASS] get() raises for an absent key")
    assert config.set("fresh", 1) is True
    assert config.set("fresh", 2) is False and config.get("fresh") == 1
    assert config.set("fresh", 3, force_update=True) is True and config.get("fresh") == 3
    assert config.update("fresh", 4) is True and config.get("fresh") == 4
    print("[PASS] set() and update() behave as documented")

    # GLOBAL CONFIG SETUP creates both directories for every build type
    for build_type, folder in (("development", "development"), ("nightly", "nightly"),
                               ("release", "release"), ("something-else", "unknown")):
        write_settings = dict(base_settings, build_type=build_type)
        config.global_config_dict.pop("log_file_abs_path", None)
        config.global_config_dict.pop("binary_file_abs_path", None)
        config.global_config_setup(write_config(f"{build_type}.json", write_settings))
        log_dir = config.get("log_file_abs_path")
        binary_dir = config.get("binary_file_abs_path")
        assert log_dir == work_dir / "logs" / folder / "am64x" / config.get("datetime_str")
        assert binary_dir == work_dir / "bins" / folder / "am64x"
        assert log_dir.is_dir() and binary_dir.is_dir()
        print(f"[PASS] GLOBAL CONFIG SETUP creates the {folder} directories")

    print("\nAll GlobalConfig checks passed")
