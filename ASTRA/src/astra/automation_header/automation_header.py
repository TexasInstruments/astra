"""
AutomationHeader is responsible for handling all the functions for controlling the DUT.
"""
import json
import os
import traceback
from robot.api.deco import library, keyword
from robot.api import logger

from astra.uart.uart_interface import UartInterface


@library
class AutomationHeader(UartInterface):
    """Inherits the UartInterface to perform the required handling,
    of Automation header through UART serial port.
    Inhreently uses XMODEM CRC protocol.
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False  # Disable automatic keyword for robot test cases

    def __init__(self) -> None:
        super().__init__()
        self.power_port = None
        self.board_dict = None
        self.automation_header = None

    # * ---------USER KEYWORD METHODS
    @keyword('SET AUTOMATION HEADER')
    def set_automation_header(self, automation_header:str):
        """Set the autmation header to be used to controll the DUT

        Args:
            @param automation_header (str): name of the automation header.

        Raises:
            AssertionError: If none value passed to SET AUTOMATION HEADER

        Usage:
            AutomationHeader.SET AUTOMATION HEADER  |   msp432

                -- sets the automation header to msp432
            AutomationHeader.SET AUTOMATION HEADER  |   ${AUTOMATION_HEADER}

                -- uses the variable Automation header to pass the value for automation
                    header 
        """
        logger.info("The automation header that has been set is  "+automation_header)
        logger.console("The automation header that has been set is  "+automation_header)
        if automation_header is None:
            raise AssertionError("No Automation header passed")

        self.automation_header = automation_header

    @keyword('POWER ON')
    def power_on(self):
        """The POWER_ON keyword uses the automation header to send
           the command 'auto power on' via UART through the specified port.
           This should in effect switch on the board.

           (defaultly assumes none as the automation header).

           Usage:
            AutomationHeader.POWER ON

                -- power on the device using automtion header.
                -- In case no automation header is present you cannot use this function.
                -- Set Automation Header using following 
                    "AutomationHeader.SET AUTOMATION HEADER  |   msp432"
                        -> sets the automation header to msp432
        """
        try:
            if self.automation_header is None:
                raise AssertionError("No automation header connected")
            logger.info("Sending the power on command to automation header.....")
            logger.console("Sending the power on command to automation header.....")
            self.send_command_and_verify('auto power on')

        except Exception as e:
            raise e

    @keyword('POWER OFF')
    def power_off(self):
        """The POWER_OFF keyword uses the automation header to send
           the command 'auto power off' via UART through the specified port.
           This should in effect switch off the power on the board.

           (defaultly assumes none as the automation header).

           Usage:
            AutomationHeader.POWER OFF

            -- power off the device using the automation header
            -- In case no automation header is present you cannot use this function.
            -- Set Automation Header using following 
                    "AutomationHeader.SET AUTOMATION HEADER  |   msp432"
                        -> sets the automation header to msp432
        """
        try:
            if self.automation_header is None:
                raise AssertionError("No automation header connected")
            logger.info("Sending the power off command to automation header.....")
            logger.console("Sending the power off command to automation header.....")
            self.send_command_and_verify('auto power off')
        except Exception as e:
            raise e

    @keyword('POWER RESET')
    def power_reset(self):
        """The POWER_RESET keyword uses the automation header to send
           the command 'auto por' via UART through the specified port.
           This should in effect should reset the power mode on the board.

           (defaultly assumes none as the automation header).

           Usage:
            AutomationHeader.POWER RESET 

            -- power reset the device using the automation header
            -- In case no automation header is present you cannot use this function.
            -- Set Automation Header using following 
                    "AutomationHeader.SET AUTOMATION HEADER  |   msp432"
                        -> sets the automation header to msp432
        """
        try:
            if self.automation_header is None:
                raise AssertionError("No automation header connected")
            logger.info("Sending the power on reset command to automation header....")
            logger.console("Sending the power on reset command to automation header....")
            self.send_command_and_verify('auto por')
        except Exception as e:
            raise e

    @keyword('POWER WARM RESET')
    def power_warm_reset(self):
        """The POWER_WARM_RESET keyword uses the automation header to send
           the command 'auto reset' via UART through the specified port.

           Usage:
            AutomationHeader.POWER WARM RESET 

            -- power warn reset the device using the automation header
            -- In case no automation header is present you cannot use this function.
            -- Set Automation Header using following 
                    "AutomationHeader.SET AUTOMATION HEADER  |   msp432"
                        -> sets the automation header to msp432
        """
        try:
            if self.automation_header is None:
                raise AssertionError("No automation header connected")
            logger.info("Sending the auto reset command to automation header....")
            logger.console("Sending the auto reset command to automation header....")
            self.send_command_and_verify('auto reset')
        except Exception as e:
            raise e

    @keyword('SET DUT')
    def set_dut(self, dut_type):
        """Set the DUT type for the automation header

        Args:
            @param dut_type: Type of DUT

        Raises:
            AssertionError: error to send UART serial communication for Automation header
            e: General exception

        Usage:
            AutomationHeader.SET DUT |  j721e-evm  | MSP432
            AutomationHeader.SET DUT |  j721e-evm

            -- j721e is the dut_type and MSP432 is the automation header used on the board
            -- Need to set the automation header to correct value else board cannot be controlled
                automatically in the script.
            -- Set Automation Header using following 
                    "AutomationHeader.SET AUTOMATION HEADER  |   msp432"
                    "AutomationHeader.SET AUTOMATION HEADER  |   am64xx-evm"
                        -> sets the automation header to msp432
        """
        try:
            if self.automation_header is None:
                raise AssertionError("No automation header connected")
            self.board_dict = self._get_board_control_dictionary(dut_type)
            print(self.board_dict)
            logger.console(self.board_dict)
            #logger.info(f"Board Dictionary :\t{self.board_dict['automation_header_type']['type']['msp432']}")
            #logger.console(f"Board Dictionary :\t{self.board_dict['automation_header_type']['type']['msp432']}")
            logger.console(f"Dut type that has been passed is "+dut_type)
            for key in self.board_dict["automation_header_type"]["type"].keys(
            ):
                if key == self.automation_header:
                    logger.console("Before sending the auto set dut command")
                    self.send_command_and_verify(self.board_dict["automation_header_type"]
                                         ["type"][self.automation_header]
                                         ["set_dut_cmd"])
                    logger.console("Auto set dut command has been sent")
                    break

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise AssertionError(
                "*ERROR* Error while sending Automation Header" +
                "command(via UART) to set DUT type") from e

    @keyword('SET BOOT MODE')
    def set_boot_mode(self, boot_mode):
        """Set the boot mode the DUT

        Args:
            @param boot_mode: Select the particular boot mode for the device

        Raises:
            AssertionError: Boot mode selection is not available (in case)
            AssertionError: Unable to specify the boot mode (in case)

        Usage:
            AutomationHeader.SET BOOT MODE  |  uart 

                -- changes boot mode to uart

            AutomationHeader.SET BOOT MODE  |  ospi

                -- changes boot mode to  mmc

            -- Need to set the automation header to use this function.
            -- Set Automation Header using following 
                    "AutomationHeader.SET AUTOMATION HEADER  |   msp432"
                        -> sets the automation header to msp432
        """
        try:
            logger.info("The boot_mode that has been set is "+boot_mode)
            logger.console("The boot_mode that has been set is "+boot_mode)
            if self.automation_header is None:
                raise AssertionError("No automation header connected")
            self.send_command_and_verify(self.board_dict["automation_header_type"]
                                         ["type"][self.automation_header]
                                         ["boot_modes"][boot_mode])
        except Exception as e:
            raise AssertionError("Unable to set specified boot mode") from e

    # * --------PRIVATE METHODS

    def _get_board_control_dictionary(self, board_name):
        """Locates the board file and read and return the configurations in the file

        Args:
            @param board_name (str): Name of the DUT
            
        Raises:
            AssertionError: DUT Automation header config file not available

        Returns:
            dict: Dictionary containing the configuration of the DUT
        """
        
        current_dir = os.path.dirname(os.path.abspath(__file__))
        relative_board_path = '../boards'
        boards_folder_path = os.path.join(current_dir, relative_board_path)
        extension = 'json'
        board_file = os.path.join(
            boards_folder_path,
            f'{board_name}.{extension}')

        try:
            with open(f'{board_file}', encoding="utf-8") as f:
                data = f.read()
                return json.loads(data)
        except Exception as e:
            raise AssertionError(
                "*ERROR*   DUT Automation header config file not available") from e
