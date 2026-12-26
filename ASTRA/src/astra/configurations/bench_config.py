"""
BenchConfig is the Singleton class which parse the bench_file.json
 and convert json data into dict. 
This containing all the information about the bench file and for the whole session.
"""
import json
from pprint import pformat

from robot.api.deco import keyword
from astra.utils.singleton import Singleton


class BenchConfig(Singleton):
    """Benchfile configurations for the Device Under Test

    Args:
        Singleton (_type_): Inheriting Singleton behaviour

    Raises:
        Exception: _description_
        e: _description_

    Returns:
        _type_: _description_
    """

    #* --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False # Disable automatic keyword for robot test cases

    #* ---------USER KEYWORD METHODS

    @keyword('SET BENCH FILE PATH')
    def set_bench_file_path(self,file_path:str=None):
        """Set the path bench file for the particular board

        Args:
            file_path (str, optional): Path to bench file. Defaults to None.
        """
        if file_path is None:
            raise RuntimeError("No bench file path given")

        self._set_bench_file_path(file_path)


    #* ---------CLASS METHODS

    def __init__(self)->None:
        """Initialise benchfile reference object
        """
        self.bench_file_path = None #path to bench file
        self.bench_file_dictionary = None #Dictionary to save the bench file

    def __str__(self):
        """Returns well formated strings for printing using print()

        Returns:
            String: Formatted string (Overloading __str__ for class)
        """
        if self.bench_file_dictionary is None:
            raise RuntimeError("Empty dictionary. Check bench file path")

        return pformat(self.bench_file_dictionary)



    def get(self,key):
        """Get value in the bench file dictionary according to the key given 


        Args:
            key (string): key with which you search the object

        Returns:
            Value: value for the key given
        """
        if key is None:
            raise RuntimeError("Key not available")

        return self.bench_file_dictionary.get(key,None)

    def set(self, key, value, force_update=False)->any:
        """Set particular value in bench file dictionary with a force flag

        Args:
            key (_type_): key to be updated
            value (_type_): Value to be updated
            force_update (bool, optional): Forcefully update a key:value pair. Defaults to False.

        Raises:
            Exception: Exception according to error produced

        Returns:
            any: Boolean. True if new key created. False if present key updated
        """
        try:
            if self.bench_file_dictionary is None:
                raise RuntimeError("NULL BENCH FILE")

            if key not in self.bench_file_dictionary:
                self.bench_file_dictionary[key]=value
                return True

            if force_update:
                self.bench_file_dictionary[key]=value
            return False

        except Exception:
            raise


    def update(self,key,value)-> any:
        """Try and update key:value pair in benchfile dictionary if not return false

        Args:
            key (str): Key value to update
            value (Any): Value to update

        Returns:
            any: Boolean. True if value set else false
        """
        try:
            self.bench_file_dictionary.update({key:value})
            return True

        except Exception as e: #pylint:disable = broad-exception-caught
            print(e)
            return False

    #* ---------Information Extraction methods

    def get_dut_uart_info(self)->dict:
        """Get the Device Under Test UART Information

        Returns:
            dict: Information about the UART for the device under test
        """
        return self.bench_file_dictionary.get('dut_uart_info')

    def get_dut_capability(self)->dict:
        """Get the device Under test hardware parameters

        Returns:
            dict: Hardware connected to the Device under test
        """
        return self.bench_file_dictionary.get('dut_capability')

    def get_auto_interface_uart_info(self)->dict:
        """Automation header information for control of the Device under test

        Returns:
            dict: Dictionary with all the automation interface uart port information
        """
        return self.bench_file_dictionary.get('auto_interface_uart_info')

    def get_relay_info(self)->dict:
        """Relay information for the Device under test

        Returns:
            dict: Relay information about the device connect to Device under test
        """
        return self.bench_file_dictionary.get('relay_info')

    def get_dut_ctrl_params(self)->dict:
        """Device Control paramaters information for the device under test

        Returns:
            dict: Device Control parameters
        """
        return self.bench_file_dictionary.get('dut_ctrl_params')

    def get_tee_info(self)->dict:
        """Inforamtion about the Test Execution Engine on which test is running

        Returns:
            dict: Returns Test Execution Engine Information
        """
        return self.bench_file_dictionary.get('tee_info')

    def get_optional_params(self)->dict:
        """Optional Parameters in the bench file

        Returns:
            dict: Optional parameters in the bench file
        """
        return self.bench_file_dictionary.get('optional_params')

    def get_dut_power_ctrl_device(self)->dict:
        """Information about the power control device connected to the board

        Returns:
            dict: Power control device connected to the Device Under Test    
        """
        return (self.bench_file_dictionary.get('dut_ctrl_params') or {}).get('dut_power_ctrl_device')

    def get_dut_boot_mode_ctrl_device(self)->dict:
        """Boot mode control device information connected to the Device under Test

        Returns:
            dict: Boot Mode control device information
        """
        return (self.bench_file_dictionary.get('dut_ctrl_params') or {}).get('dut_boot_mode_ctrl_device')

    def is_relay_connected(self)->dict:
        """Relay Connection status

        Returns:
            dict: If relay is connect to the device under test
        """
        return (self.bench_file_dictionary.get('dut_ctrl_params') or {}).get('is_relay_connected')

    def is_auto_interface_connected(self)->dict:
        """Automation Header interface connection status

        Returns:
            dict: Automation header interface connection status
        """
        return (self.bench_file_dictionary.get('dut_ctrl_params') or {}).get('is_auto_interface_connected')

    #* ---------Protected Methods for the class

    def _parse_bench_file(self):
        """Parse and store the bench file in dictionary format

        Raises:
            e: _description_
        """
        with open(self.bench_file_path, 'r', encoding='utf-8-sig') as file:
            self.bench_file_dictionary = json.load(file)

    def _set_bench_file_path(self, file_path: str = None):
        """Set the path to bench file for the particular Board

        Args:
            file_path (str, optional): Path to bench file. Defaults to None.

        Raises:
            RuntimeError: If no file path is given.
        """
        if file_path is None:
            raise RuntimeError("No bench file path given")

        self.bench_file_path = file_path
        self._parse_bench_file()


if __name__ == '__main__':
    # Verification of every BenchConfig keyword and method using temporary
    # bench files. No hardware or project files are needed.
    # Run with:  python3 bench_config.py
    import os
    import tempfile

    work_dir = tempfile.mkdtemp()

    def write_bench(name: str, text: str, encoding: str = "utf-8") -> str:
        path = os.path.join(work_dir, name)
        with open(path, "w", encoding=encoding) as bench_file:
            bench_file.write(text)
        return path

    full_bench = write_bench("full.json", json.dumps({
        "dut_uart_info": {"port": "/dev/ttyUSB0"},
        "dut_ctrl_params": {
            "dut_power_ctrl_device": {"name": "relay"},
            "dut_boot_mode_ctrl_device": {"name": "automation_header"},
            "is_relay_connected": True,
            "is_auto_interface_connected": False}}))
    bare_bench = write_bench("bare.json", json.dumps({"dut_uart_info": {"port": "x"}}))
    bom_bench = write_bench("bom.json", json.dumps({"dut_uart_info": {"port": "bom"}}),
                            encoding="utf-8-sig")

    bench = BenchConfig()
    assert BenchConfig() is bench
    print("[PASS] BenchConfig is a singleton")

    # Before a bench file is set
    try:
        str(bench)
        raise RuntimeError("expected RuntimeError for an empty dictionary")
    except RuntimeError:
        print("[PASS] str() raises before a bench file is set")
    try:
        bench.set("key", "value")
        raise RuntimeError("expected RuntimeError for a null bench file")
    except RuntimeError:
        print("[PASS] set() raises before a bench file is set")

    # SET BENCH FILE PATH
    try:
        bench.set_bench_file_path()
        raise RuntimeError("expected RuntimeError for no path")
    except RuntimeError as err:
        assert "No bench file path" in str(err)
        print("[PASS] SET BENCH FILE PATH raises when no path is given")
    try:
        bench.set_bench_file_path(os.path.join(work_dir, "missing.json"))
        raise RuntimeError("expected FileNotFoundError")
    except FileNotFoundError:
        print("[PASS] SET BENCH FILE PATH raises for a missing file")
    write_bench("broken.json", "{not json")
    try:
        bench.set_bench_file_path(os.path.join(work_dir, "broken.json"))
        raise RuntimeError("expected a JSON error")
    except json.JSONDecodeError:
        print("[PASS] SET BENCH FILE PATH raises for malformed JSON")
    bench.set_bench_file_path(full_bench)
    assert bench.bench_file_path == full_bench
    assert bench.get_dut_uart_info() == {"port": "/dev/ttyUSB0"}
    print("[PASS] SET BENCH FILE PATH loads the file")

    # Getters with a full bench file
    assert bench.get_dut_power_ctrl_device() == {"name": "relay"}
    assert bench.get_dut_boot_mode_ctrl_device() == {"name": "automation_header"}
    assert bench.is_relay_connected() is True
    assert bench.is_auto_interface_connected() is False
    print("[PASS] control-parameter getters return the bench values")

    # get / set / update
    assert bench.get("dut_uart_info") == {"port": "/dev/ttyUSB0"}
    assert bench.get("absent") is None
    try:
        bench.get(None)
        raise RuntimeError("expected RuntimeError for a None key")
    except RuntimeError:
        print("[PASS] get() returns None for an absent key and raises for a None key")
    assert bench.set("new_key", 1) is True
    assert bench.set("new_key", 2) is False and bench.get("new_key") == 1
    assert bench.set("new_key", 3, force_update=True) is False and bench.get("new_key") == 3
    print("[PASS] set() creates, keeps and force-updates keys")
    assert bench.update("other", 5) is True and bench.get("other") == 5
    print("[PASS] update() writes the key")
    assert "dut_uart_info" in str(bench)
    print("[PASS] str() prints the dictionary")

    # A bench file without dut_ctrl_params returns None instead of crashing
    bench.set_bench_file_path(bare_bench)
    assert bench.get_dut_power_ctrl_device() is None
    assert bench.get_dut_boot_mode_ctrl_device() is None
    assert bench.is_relay_connected() is None
    assert bench.is_auto_interface_connected() is None
    print("[PASS] getters return None when dut_ctrl_params is missing")

    # A bench file saved with a UTF-8 byte-order mark still loads
    bench.set_bench_file_path(bom_bench)
    assert bench.get_dut_uart_info() == {"port": "bom"}
    print("[PASS] SET BENCH FILE PATH loads a file with a UTF-8 BOM")

    print("\nAll BenchConfig checks passed")
