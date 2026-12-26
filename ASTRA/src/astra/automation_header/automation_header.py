"""
AutomationHeader is responsible for handling all the functions for controlling the DUT.
"""
import json
import os
import traceback
import re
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

    def _require_automation_header(self):
        if self.automation_header is None:
            raise AssertionError("No automation header connected")

    def _require_board_dict(self):
        if self.board_dict is None:
            raise AssertionError(
                "Board dictionary not initialized. Call SET DUT before this keyword.")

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
        if automation_header is None:
            raise AssertionError("No Automation header passed")
        logger.info("The automation header that has been set is  " + automation_header)
        logger.console("The automation header that has been set is  " + automation_header)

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
        self._require_automation_header()
        logger.info("Sending the power on command to automation header.....")
        logger.console("Sending the power on command to automation header.....")
        self.send_command_and_verify('auto power on')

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
        self._require_automation_header()
        logger.info("Sending the power off command to automation header.....")
        logger.console("Sending the power off command to automation header.....")
        self.send_command_and_verify('auto power off')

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
        self._require_automation_header()
        logger.info("Sending the power on reset command to automation header....")
        logger.console("Sending the power on reset command to automation header....")
        self.send_command_and_verify('auto por')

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
        self._require_automation_header()
        logger.info("Sending the auto reset command to automation header....")
        logger.console("Sending the auto reset command to automation header....")
        self.send_command_and_verify('auto reset')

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
            self._require_automation_header()
            self.board_dict = self._get_board_control_dictionary(dut_type)
            logger.console(f"Dut type that has been passed is {dut_type}")
            header_types = self.board_dict["automation_header_type"]["type"]
            board_config = header_types.get(self.automation_header)
            if board_config is None:
                raise AssertionError(
                    f"Automation header '{self.automation_header}' not found in board config for '{dut_type}'")
            logger.console("Before sending the auto set dut command")
            self.send_command_and_verify(board_config["set_dut_cmd"])
            logger.console("Auto set dut command has been sent")
        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise AssertionError(
                "*ERROR* Error while sending Automation Header "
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
            self._require_automation_header()
            self._require_board_dict()
            logger.info(f"The boot_mode that has been set is {boot_mode}")
            logger.console(f"The boot_mode that has been set is {boot_mode}")
            board_config = self.board_dict["automation_header_type"]["type"].get(self.automation_header)
            if board_config is None:
                raise AssertionError(
                    f"Automation header '{self.automation_header}' not found in board config")
            self.send_command_and_verify(board_config["boot_modes"][boot_mode])
        except Exception as e:
            raise AssertionError(f"Unable to set boot mode '{boot_mode}': {e}") from e
    


    @keyword('MEASURE POWER')
    def measure_power(self, samples: int, delay: int):
        """Measure power consumption using the automation header and return parsed results

        This keyword sends the 'auto measure power' command via UART through 
        the specified automation header port and parses the total power consumption.

        Args:
            @param samples (int): Number of samples to collect
            @param delay (int): Delay between samples in milliseconds

        Returns:
            dict: Dictionary containing:
                - success (bool): Whether measurement was successful
                - samples (int): Number of samples collected
                - delay (int): Delay used between samples (ms)
                - total_time_ms (int): Total measurement time in milliseconds
                - timeout_seconds (float): Timeout used for the command
                - total_power_mw (float): Total power consumption in milliwatts
                - raw_output (str): Complete raw output

        Raises:
            AssertionError: No automation header connected
            AssertionError: Board dictionary not initialized (call SET DUT first)
            AssertionError: Invalid samples or delay values
            AssertionError: Error while sending Automation Header command

        Usage:
            ${result}=  AutomationHeader.MEASURE POWER  |  5  |  100
            Log  Total Power: ${result}[total_power_mw] mW
            Should Be True  ${result}[success]
        """
        try:
            self._require_automation_header()
            self._require_board_dict()

            if not isinstance(samples, int) or samples <= 0:
                raise AssertionError(f"Invalid samples value: {samples}. Must be a positive integer.")
            if not isinstance(delay, int) or delay <= 0:
                raise AssertionError(f"Invalid delay value: {delay}. Must be a positive integer in milliseconds.")

            total_time_ms = samples * delay
            total_time_seconds = total_time_ms / 1000.0
            buffer_time = max(total_time_seconds * 0.2, 5.0)
            timeout_seconds = total_time_seconds + buffer_time

            logger.console(f"Using automation header: {self.automation_header}")

            board_config = self.board_dict["automation_header_type"]["type"].get(self.automation_header)
            if board_config is None:
                raise AssertionError(
                    f"Automation header '{self.automation_header}' not found in board configuration")

            base_command = board_config.get("measure_power_cmd", "auto measure power")
            command = f'{base_command} {samples} {delay}'

            logger.info(f"Sending power measurement command: {command}")
            logger.console(f"Measuring power: {samples} samples × {delay}ms delay (timeout: {timeout_seconds:.1f}s)")

            expected_string = "| Total | END | END | END | END |"
            output = self.send_command_and_verify(command, check_string=expected_string, timeout=timeout_seconds)

            logger.info(f'Output from the Automation Header:\t{output}', html=True, also_console=True)
            total_power_mw = self._extract_total_power(output)

            result = {
                'success': True,
                'samples': samples,
                'delay': delay,
                'total_time_ms': total_time_ms,
                'timeout_seconds': timeout_seconds,
                'total_power_mw': total_power_mw,
                'raw_output': output
            }

            logger.info(f"Total power consumption: {total_power_mw} mW")
            logger.console(f"Total power: {total_power_mw} mW")
            return result

        except AssertionError:
            raise
        except Exception as e:
            logger.error(f"\n{traceback.format_exc()}\n")
            raise AssertionError(
                f"*ERROR* Error while sending Automation Header "
                f"command(via UART) to measure power: {e}") from e


    def _extract_total_power(self, output: str) -> float:
        """Extract total power value from power measurement output

        Args:
            output (str): Raw output from power measurement command

        Returns:
            float: Total power in milliwatts, or None if not found

        Example output line:
            | Total | END | END | END | END | 373.96 |
        """
        try:
            # Pattern to match: | Total | END | END | END | END | <number> |
            pattern = r'\|\s*Total\s*\|\s*END\s*\|\s*END\s*\|\s*END\s*\|\s*END\s*\|\s*([\d.]+)\s*\|'
            match = re.search(pattern, output)
            
            logger.info(f'Output from the match:\t{match}', html=True, also_console=True)

            if match:
                total_power = float(match.group(1))
                logger.debug(f"Extracted total power: {total_power} mW")
                return total_power
            else:
                logger.warn("Could not extract total power from output")
                logger.debug(f"Output was:\n{output}")
                return None
                
        except Exception as e:
            logger.error(f"Error extracting total power: {e}")
            return None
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


if __name__ == '__main__':
    # Verification of the AutomationHeader keywords. send_command_and_verify
    # is replaced by a recorder, so no serial port or hardware is needed.
    # Run with:  python3 automation_header.py
    sent_commands = []
    measure_output = (
        "| Rail | Min | Max | Avg | Peak | mW |\n"
        "| Total | END | END | END | END | 373.96 |\n")

    def record_command(command_string, check_string=None, timeout=None, exact_match=False):
        """Stand-in for UartInterface.send_command_and_verify."""
        sent_commands.append((command_string, check_string, timeout))
        return measure_output if check_string else None

    def expect_assertion(call, *args, expected_text=""):
        """Run call(*args) and return the AssertionError text it must raise."""
        try:
            call(*args)
        except AssertionError as err:
            assert expected_text in str(err), str(err)
            return str(err)
        raise RuntimeError(f"expected AssertionError containing {expected_text!r}")

    header = AutomationHeader()
    header.send_command_and_verify = record_command

    # Keywords that need an automation header fail clearly before SET AUTOMATION HEADER
    for keyword_name, keyword_call in (("POWER ON", header.power_on),
                                       ("POWER OFF", header.power_off),
                                       ("POWER RESET", header.power_reset),
                                       ("POWER WARM RESET", header.power_warm_reset)):
        expect_assertion(keyword_call, expected_text="No automation header connected")
        print(f"[PASS] {keyword_name} raises when no automation header is set")
    expect_assertion(header.set_dut, "am64xx-evm", expected_text="Error while sending")
    print("[PASS] SET DUT raises when no automation header is set")
    expect_assertion(header.set_automation_header, None, expected_text="No Automation header")
    print("[PASS] SET AUTOMATION HEADER rejects None")
    assert sent_commands == []

    # SET AUTOMATION HEADER and the power keywords send the right commands
    header.set_automation_header("msp432")
    assert header.automation_header == "msp432"
    print("[PASS] SET AUTOMATION HEADER")
    header.power_on()
    header.power_off()
    header.power_reset()
    header.power_warm_reset()
    assert [command[0] for command in sent_commands] == [
        "auto power on", "auto power off", "auto por", "auto reset"]
    print("[PASS] POWER ON / OFF / RESET / WARM RESET send the right commands")

    # SET BOOT MODE and MEASURE POWER need SET DUT first
    expect_assertion(header.set_boot_mode, "uart", expected_text="SET DUT")
    print("[PASS] SET BOOT MODE explains that SET DUT must come first")
    expect_assertion(header.measure_power, 100, 10, expected_text="SET DUT")
    print("[PASS] MEASURE POWER explains that SET DUT must come first")

    # SET DUT with a real board file
    sent_commands.clear()
    header.set_dut("am64xx-evm")
    assert sent_commands == [("auto set dut am64xx-evm", None, None)], sent_commands
    print("[PASS] SET DUT sends the board's set_dut_cmd")
    expect_assertion(header.set_dut, "no-such-board", expected_text="Error while sending")
    print("[PASS] SET DUT raises for an unknown board")
    other = AutomationHeader()
    other.send_command_and_verify = record_command
    other.set_automation_header("not-a-header")
    expect_assertion(other.set_dut, "am64xx-evm", expected_text="Error while sending")
    print("[PASS] SET DUT raises when the header is not in the board file")

    # SET BOOT MODE
    sent_commands.clear()
    header.set_boot_mode("uart")
    assert sent_commands == [("auto sysboot 0D3B", None, None)], sent_commands
    print("[PASS] SET BOOT MODE sends the boot mode command")
    expect_assertion(header.set_boot_mode, "no-such-mode", expected_text="no-such-mode")
    print("[PASS] SET BOOT MODE names an unknown boot mode in the error")

    # MEASURE POWER: result dictionary and the command sent
    sent_commands.clear()
    result = header.measure_power(100, 10)
    assert result["success"] is True
    assert result["total_power_mw"] == 373.96, result
    assert result["raw_output"] == measure_output
    assert sent_commands[0][0].endswith("100 10"), sent_commands
    assert sent_commands[0][1] == "| Total | END | END | END | END |"
    assert sent_commands[0][2] > result["total_time_ms"] / 1000.0
    print("[PASS] MEASURE POWER returns the result dictionary with the parsed power")
    result = header.measure_power(50, 20)
    assert (result["samples"], result["delay"], result["total_time_ms"]) == (50, 20, 1000)
    assert sent_commands[-1][0].endswith("50 20")
    print("[PASS] MEASURE POWER passes samples and delay to the command")
    expect_assertion(header.measure_power, 0, 10, expected_text="Invalid samples")
    expect_assertion(header.measure_power, 10, -1, expected_text="Invalid delay")
    print("[PASS] MEASURE POWER rejects invalid samples and delay")
    messages = []
    real_warn = logger.warn
    logger.warn = lambda message, *args, **kwargs: messages.append(message)
    try:
        assert header._extract_total_power("no total line here") is None
    finally:
        logger.warn = real_warn
    assert messages == ["Could not extract total power from output"], messages
    print("[PASS] _extract_total_power returns None and logs a warning when there is no total line")

    print("\nAll AutomationHeader checks passed")
