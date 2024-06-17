"""
AutomationHeader is responsible for handling all the functions for controlling the DUT.
"""
import json
import os
from robot.api.deco import library,keyword

from astra.uart.uart_interface import UartInterface

@library
class AutomationHeader(UartInterface):
    """Inherits the UartInterface to perform the required handling,
    of Automation header through UART serial port.
    Inhreently uses XMODEM CRC protocol.
    """

    #* --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False # Disable automatic keyword for robot test cases

    def __init__(self) -> None:
        super().__init__()
        self.power_port = None
        self.board_dict = None

    #* ---------USER KEYWORD METHODS

    @keyword('POWER ON')
    def power_on(self):
        """The POWER_ON keyword uses the automation header to send 
           the command 'auto power on' via UART through the specified port.
           This should in effect switch on the board.

           Usage:
            AutomationHeader.POWER ON -- power on the device
        """
        try:
            self.send_command_and_verify('auto power on')

        except Exception as e:
            raise e

    @keyword('POWER OFF')
    def power_off(self):
        """The POWER_OFF keyword uses the automation header to send 
           the command 'auto power off' via UART through the specified port.
           This should in effect switch off the power on the board.

           Usage:
            AutomationHeader.POWER OFF -- power off the device
        """
        try:
            self.send_command_and_verify('auto power off')
        except Exception as e:
            raise e

    @keyword('POWER RESET')
    def power_reset(self):
        """The POWER_RESET keyword uses the automation header to send 
           the command 'auto por' via UART through the specified port.
           This should in effect should reset the power mode on the board.

           Usage:
            AutomationHeader.POWER RESET -- power reset the device
        """
        try:
            self.send_command_and_verify('auto por')
        except Exception as e:
            raise e


    @keyword('POWER WARM RESET')
    def power_warm_reset(self):
        """The POWER_WARM_RESET keyword uses the automation header to send 
           the command 'auto reset' via UART through the specified port.

           Usage:
            AutomationHeader.POWER WARM RESET -- power warn reset the device
        """
        try:
            self.send_command_and_verify('auto reset')
        except Exception as e:
            raise e

    @keyword('SET DUT')
    def set_dut(self,dut_type, automation_header = "none"):
        """Set the DUT type for the automation header

        Args:
            dut_type: Type of DUT
            automation_header: Specifiy the automation header.
                            Defaults to none

        Raises:
            AssertionError: error to send UART serial communication for Automation header
            e: General exception

        Usage:
            AutomationHeader.SET DUT    j721e-evm   MSP432   
        """
        try:
            self.board_dict = self._get_board_control_dictionary(dut_type, automation_header)
            for key in self.board_dict["automation_header_type"]\
                                    ["type"].keys():
                if key == automation_header:
                    break

            self.send_command_and_verify(self.board_dict["automation_header_type"]\
                                           ["type"][automation_header]\
                                            ["set_dut_cmd"])

        except Exception as e:
            raise AssertionError("*ERROR* Error while sending Automation Header"
                                 + "command(via UART) to set DUT type") from e

    @keyword('SET BOOT MODE')
    def set_boot_mode(self,boot_mode):
        """Set the boot mode the DUT

        Args:
            @param boot_mode: Select the particular boot mode for the device

        Raises:
            AssertionError: Boot mode selection is not available (in case) 
            AssertionError: Unable to specify the boot mode (in case)
        
        Usage:
            AutomationHeader.SET BOOT MODE    uart -- change boot mode to uart
        """
        try:
            self.send_command_and_verify(self.board_dict["boot_modes"]\
                                           [boot_mode])
        except Exception as e:
            raise AssertionError("Unable to set specified boot mode") from e

    #* --------PRIVATE METHODS

    def _get_board_control_dictionary(self, board_name,automation_header):
        """Locates the board file and read and return the configurations in the file

        Args:
            board_name (str): Name of the DUT
            automation_header (str): Type of automation header set

        Raises:
            AssertionError: DUT Automation header config file not available

        Returns:
            dict: Dictionary containing the configuration of the DUT
        """
        current_dir = os.path.dirname(os.path.abspath(__file__))
        relative_board_path = '../Boards'
        boards_folder_path = os.path.join(current_dir,relative_board_path)
        extension = 'json'
        board_file = os.path.join(boards_folder_path,\
                                  f'{board_name}_{automation_header}.{extension}')

        try:
            with open(f'{board_file}', encoding="utf-8") as f:
                data = f.read()
                return json.loads(data)
        except Exception as e:
            raise AssertionError("*ERROR*   DUT Automation header config file not available") from e
        