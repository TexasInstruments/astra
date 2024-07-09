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
    def set_global_config_file_path(self,file_path = "config/project_config/global_config.json"):
        """Set the file path for the global file

        Args:
            @param file_path (str, optional): file path for json for global settings. 
                            Defaults to "config/project_config/global_config.json".
        
        Usage:
            GlobalConfig.SET GLOBAL CONFIG FILE PATH    file_path
        """
        try:
            self.global_config_file_path = file_path
            self._parse_global_config_file()
        except Exception as e:
            raise e

    @keyword('GLOBAL CONFIG SETUP')
    def global_config_setup(self,file_path : str):
        """Setup global configuration by supplying the location of the json file.
           Created directories for log files and to download the binaries (provided 
           the file path is correct)
           Default location is config/project_config/global_config.json

        Args:
            @param file_path (str): File path for json configuration file

        Usage:
            GlobalConfig.GLOBAL CONFIG SETUP   file_path
        """
        try:
            self.global_config_file_path = file_path
            self._parse_global_config_file()

            #part of setup, originally run in opentest_run_stp.py
            self.create_log_file_dir()
            self.create_binary_file_dir()

        except Exception as e:
            raise e

    #* ---------CLASS METHODS

    def __init__(self):
        self.global_config_file_path = 'config/project_config/global_config.json'
        self.global_config_dict = {}
        self.root_path = Path(__file__).resolve().parent.parent.parent
        # self._parse_global_config_file() #! Moved to keyword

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
        return self.root_path / self.global_config_dict.get('bench_file_dir_path')

    def get_log_file_dir_path(self):
        """Return the log file directory path
        """
        return self.root_path / self.global_config_dict.get('log_file_path')

    def _parse_global_config_file(self):
        try:
            with open(self.global_config_file_path,'rb') as file:
                self.global_config_dict = json.loads(file.read())
        except Exception as e: #pylint:disable = broad-exception-caught
            print("[ Error ] Error occurred wille parsing the path config file :", e)

    def create_log_file_dir(self):
        """Create log file directory
        """

        # create log file path if not exist
        log_file_abs_path = self.root_path / self.get('log_file_path')
        log_file_abs_path.mkdir(parents=True, exist_ok=True)

        # based on the dev/release build store logs in specific dir
        if self.get("build_type") == "development":
            log_file_abs_path = log_file_abs_path / "development" / self.get("platform")
        elif self.get("build_type") == "nightly":
            log_file_abs_path = log_file_abs_path / "nightly" / self.get("platform")
        elif self.get("build_type") == "release":
            log_file_abs_path = log_file_abs_path / "release" / self.get("platform")
        else:
            log_file_abs_path = log_file_abs_path / "unknown" / self.get("platform")
            print("[ Warning ] 'build_type' is not passed from args."
                  + "please select one of the from 'development'/'release'. ")
        log_file_abs_path.mkdir(parents=True, exist_ok=True)

        # create the log file path for this session
        log_file_abs_path = log_file_abs_path / self.get("datetime_str")
        log_file_abs_path.mkdir(parents=True, exist_ok=True)

        # update the log_file_abs_path in the object
        self.set('log_file_abs_path', log_file_abs_path)

    def create_binary_file_dir(self):
        """Create binary file directory
        """

        # create log file path if not exist
        binary_file_abs_path = self.root_path / self.get('binary_file_path')
        binary_file_abs_path.mkdir(parents=True, exist_ok=True)

        # based on the dev/release build store logs in specific dir
        if self.get("build_type") == "development":
            binary_file_abs_path = binary_file_abs_path / "development" / self.get("platform")
        elif self.get("build_type") == "nightly":
            binary_file_abs_path = binary_file_abs_path / "nightly" / self.get("platform")
        elif self.get("build_type") == "release":
            binary_file_abs_path = binary_file_abs_path / "release" / self.get("platform")
        else:
            binary_file_abs_path = binary_file_abs_path / "unknown" / self.get("platform")
            print("[ Warning ] 'build_type' is not passed from args."
                  + "please select one of the from 'development'/'release'. ")
        binary_file_abs_path.mkdir(parents=True, exist_ok=True)

        # update the log_file_abs_path in the object
        self.set('binary_file_abs_path', binary_file_abs_path)
