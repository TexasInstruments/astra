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

        except Exception as e:
            raise e


    def update(self,key,value)-> any:
        """Try and update key:value pair in benchfile dictionary if not return false

        Args:
            key (str): Key value to update
            value (Any): Value to update

        z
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
        return self.bench_file_dictionary.get('dut_ctrl_params').get('dut_power_ctrl_device')

    def get_dut_boot_mode_ctrl_device(self)->dict:
        """Boot mode control device information connected to the Device under Test

        Returns:
            dict: Boot Mode control device information
        """
        return self.bench_file_dictionary.get('dut_ctrl_params').get('dut_boot_mode_ctrl_device')

    def is_relay_connected(self)->dict:
        """Relay Connection status

        Returns:
            dict: If relay is connect to the device under test
        """
        return self.bench_file_dictionary.get('dut_ctrl_params').get('is_relay_connected')

    def is_auto_interface_connected(self)->dict:
        """Automation Header interface connection status

        Returns:
            dict: Automation header interface connection status
        """
        return self.bench_file_dictionary.get('dut_ctrl_params').get('is_auto_interface_connected')

    #* ---------Protected Methods for the class

    def _parse_bench_file(self):
        """Parse and store the bench file in dictionary format

        Raises:
            e: _description_
        """
        try:
            with open(self.bench_file_path, 'rb') as file:
                self.bench_file_dictionary = json.loads(file.read())

        except Exception as e:
            raise e

    def _set_bench_file_path(self,file_path:str=None):
        """Set the path to bench file for the particular Board

        Args:
            file_path (str, optional): Path to bench file. Defaults to None.
        """
        if file_path is None:
            raise RuntimeError("No bench file path given")

        self.bench_file_path=file_path
        self._parse_bench_file()
