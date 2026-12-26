"""
SD card automation module is responsible for the process
of flashing the SD card present on the DUT by using the NFS 
boot in UBOOT.
=> The DUT should be in the SD card boot mode
=> An application should be running in the DUT SD card in order to use this module
"""

import os
import traceback
from robot.api.deco import keyword, library, not_keyword
from robot.api.interfaces import ListenerV3
from robot.api import logger




@library(listener='SELF')
class SDCard(ListenerV3):
    """ SDCard class to interface all the methods related
        to the SD card automation and this class is Platform independent.
        Imports UartInterfcae for uart connections

        keywords:   CHANGE DIRECTORY
                    SET DUT FOR SDAUTO
                    SEND NFS COMMANDS
                    VERIFY NFS COMMANDS
                    RUN THE FLASH COMMANDS
                    SYNC THE WIC IMAGE

        Usage:
            SDCard.SEND NFS COMMANDS    | ${NFS_COMMANDS}  |   20
    .
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False

    @keyword('CHANGE DIRECTORY')
    def change_directory(self,path):
        """ Keyword to chnage the directory in the OS

        Args:
            @param path
        """
        print("The name of the directory to change to is ",path)
        os.chdir(path)

    @keyword('SET DUT FOR SDAUTO')
    def set_dut_for_sdcard(self,object_name:object):
        """

        Args:
            object_name (object): The name ofthe object of DUT which needs to be passed to the SDCard module


        """
        self.dut_object = object_name





    # # * ---------USER KEYWORD METHODS
    
    @keyword('SEND NFS COMMANDS')
    def send_nfs_commands(self, nfs_commands: list, timeout: float):
        """Send the commands necessary for .

        Args:
            @param nfs_commands (str): List of the nfs commands that needs to be sent in UBOOT
            @param timeout (str): timeout for each command
           
        Raises:
            exception: 

        Usage:
            SEND NFS COMMANDS    | nfs_command  |   20

        """

        try:
            logger.info("The NFS commands that are being sent to the DUT are::")
            logger.console("The NFS commands that are being sent to the DUT are::")
            command_status = None
            for commands in nfs_commands:
                logger.info(commands)
                logger.console(commands)
                command_status = self.dut_object.send_command_and_verify(commands, "=>", timeout)
            return command_status

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    @keyword('VERIFY NFS COMMANDS')
    def verify_nfs_commands(self, nfs_setup_params: list, timeout: float):
        """Send the NFS setup parameters to verify in the UBOOT  .

        Args:
            @param nfs_setup_params (str): List of the nfs setup parameters that needs to be verified in UBOOT
            @param timeout (str): timeout for each command
           
        Raises:
            Exception : 

        Usage:
            VERIFY NFS COMMANDS    | nfs_setup_params  |   2.0

        """

        try:
            logger.info("The verified NFS commands in the UBOOT are as follows:")
            logger.console("The verified NFS commands in the UBOOT are as follows:")
            command_status = None
            for commands in nfs_setup_params:
                logger.info(commands)
                logger.console(commands)
                command_status = self.dut_object.send_command_and_verify("echo $" + commands, "=>", timeout)
            return command_status

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise


    @keyword('RUN THE FLASH COMMANDS')
    def run_the_flash_commands(self, wic_flash_command: str, expected_string: str, timeout: float):
        """Send the flash commands to flah WIC image onto DUT SDcard  .

        Args:
            @param WIC_flash_command (str): command which is used to flash the WIC image onto the SD card
            @param expected_string (str): expected string after WIC flash command
            @param timeout (str): timeout for expected string after command
           
        Raises:
            Assertion Error: Connection issue

        Usage:
            RUN THE FLASH COMMANDS    | ${WIC_FLASH_COMMAND}  |   ${EXPECTED_STRING}  |   100

        """

        try:
            logger.info(f"The command to flash wic image is {wic_flash_command}")
            logger.console(f"The command to flash wic image is {wic_flash_command}")

            command_status = self.dut_object.send_command_and_verify(wic_flash_command,expected_string,timeout)

            return command_status

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    @keyword('RUN THE FALSH COMMANDS')
    def run_the_falsh_commands(self, wic_flash_command: str, expected_string: str, timeout: float):
        """Old, misspelled name of RUN THE FLASH COMMANDS, kept so existing
        test suites keep working. Use RUN THE FLASH COMMANDS in new suites.

        Args:
            wic_flash_command (str): command which flashes the WIC image onto the SD card
            expected_string (str): expected string after the flash command
            timeout (float): timeout for the expected string

        Returns:
            The result of RUN THE FLASH COMMANDS.
        """
        return self.run_the_flash_commands(wic_flash_command, expected_string, timeout)

    @keyword('SYNC THE WIC IMAGE')
    def sync_the_wic_image(self,expected_string:str,timeout:float):
        """Send the flash commands to flah WIC image onto DUT SDcard  .

        Args:
            @param WIC_flash_command (str): command which is used to flash the WIC image onto the SD card
            @param expected_string (str): expected string after WIC flash command
            @param timeout (str): timeout for expected string after command
           
        Raises:
            Assertion Error: Connection issue

        Usage:
            SYNC THE WIC IMAGE    | root@am64xx-evm |   100

        """

        try:
            
            command_status = self.dut_object.send_command_and_verify("sync",expected_string,timeout)

            return command_status

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise




    def __init__(self):
        super().__init__()
        self.dut_object = None

    # Python-level wrappers for the old, misspelled method names. They are not
    # Robot keywords (the keyword names did not change); they only keep Python
    # callers of the old names working.
    @not_keyword
    def send_nfs_comands(self, nfs_commands: list, timeout: float):
        """Old name of send_nfs_commands, kept for Python callers."""
        return self.send_nfs_commands(nfs_commands, timeout)

    @not_keyword
    def verify_nfs_comands(self, nfs_setup_params: list, timeout: float):
        """Old name of verify_nfs_commands, kept for Python callers."""
        return self.verify_nfs_commands(nfs_setup_params, timeout)

if __name__ == '__main__':
    # Verification of every SDCard keyword. A fake DUT object records the
    # commands it is given, so no hardware is needed. The last check asks
    # Robot Framework itself which keyword names the library exposes.
    # Run with:  python3 sd_card_automation.py
    import tempfile

    class FakeDut:
        """Records commands, like Dut over UART."""

        def __init__(self) -> None:
            self.commands = []

        def send_command_and_verify(self, command, check_string=None, timeout=None):
            self.commands.append((command, check_string, timeout))
            return f"reply to {command}"

    sdcard = SDCard()
    assert sdcard.dut_object is None
    print("[PASS] a new SDCard has no DUT")

    # Keywords that need a DUT fail before SET DUT FOR SDAUTO
    for call, args in ((sdcard.send_nfs_commands, (["a"], 5)),
                       (sdcard.verify_nfs_commands, (["a"], 5)),
                       (sdcard.run_the_flash_commands, ("flash", "=>", 5)),
                       (sdcard.sync_the_wic_image, ("=>", 5))):
        try:
            call(*args)
            raise RuntimeError("expected an error without a DUT")
        except AttributeError:
            pass
    print("[PASS] keywords that need a DUT fail before SET DUT FOR SDAUTO")

    # SET DUT FOR SDAUTO
    dut = FakeDut()
    assert sdcard.set_dut_for_sdcard(dut) is None and sdcard.dut_object is dut
    print("[PASS] SET DUT FOR SDAUTO stores the DUT object")

    # CHANGE DIRECTORY
    original_directory = os.getcwd()
    target_directory = os.path.realpath(tempfile.mkdtemp())
    sdcard.change_directory(target_directory)
    assert os.path.realpath(os.getcwd()) == target_directory
    os.chdir(original_directory)
    try:
        sdcard.change_directory(os.path.join(target_directory, "missing"))
        raise RuntimeError("expected FileNotFoundError")
    except FileNotFoundError:
        print("[PASS] CHANGE DIRECTORY changes directory and raises for a missing one")

    # SEND NFS COMMANDS / VERIFY NFS COMMANDS
    status = sdcard.send_nfs_commands(["setenv a 1", "setenv b 2"], 7)
    assert dut.commands == [("setenv a 1", "=>", 7), ("setenv b 2", "=>", 7)], dut.commands
    assert status == "reply to setenv b 2"
    print("[PASS] SEND NFS COMMANDS sends each command and returns the last reply")
    assert sdcard.send_nfs_commands([], 7) is None
    print("[PASS] SEND NFS COMMANDS with an empty list returns None")
    dut.commands.clear()
    status = sdcard.verify_nfs_commands(["serverip", "ipaddr"], 9)
    assert dut.commands == [("echo $serverip", "=>", 9), ("echo $ipaddr", "=>", 9)], dut.commands
    assert status == "reply to echo $ipaddr"
    print("[PASS] VERIFY NFS COMMANDS echoes each variable and returns the last reply")
    assert sdcard.verify_nfs_commands([], 9) is None
    print("[PASS] VERIFY NFS COMMANDS with an empty list returns None")

    # RUN THE FLASH COMMANDS and its old spelling
    dut.commands.clear()
    assert sdcard.run_the_flash_commands("dd if=a of=b", "done", 100) == "reply to dd if=a of=b"
    assert dut.commands == [("dd if=a of=b", "done", 100)]
    print("[PASS] RUN THE FLASH COMMANDS sends the flash command")
    dut.commands.clear()
    assert sdcard.run_the_falsh_commands("dd if=a of=b", "done", 100) == "reply to dd if=a of=b"
    assert dut.commands == [("dd if=a of=b", "done", 100)]
    print("[PASS] RUN THE FALSH COMMANDS (old spelling) still works and does the same")

    # SYNC THE WIC IMAGE
    dut.commands.clear()
    assert sdcard.sync_the_wic_image("root@am64xx-evm", 60) == "reply to sync"
    assert dut.commands == [("sync", "root@am64xx-evm", 60)]
    print("[PASS] SYNC THE WIC IMAGE sends sync")

    # Errors from the DUT reach the caller unchanged
    class FailingDut:
        def send_command_and_verify(self, command, check_string=None, timeout=None):
            raise AssertionError("no response from DUT")

    sdcard.set_dut_for_sdcard(FailingDut())
    for call, args in ((sdcard.send_nfs_commands, (["a"], 5)),
                       (sdcard.verify_nfs_commands, (["a"], 5)),
                       (sdcard.run_the_flash_commands, ("flash", "=>", 5)),
                       (sdcard.sync_the_wic_image, ("=>", 5))):
        try:
            call(*args)
            raise RuntimeError("expected the DUT error to propagate")
        except AssertionError as err:
            assert "no response from DUT" in str(err), err
    print("[PASS] errors from the DUT propagate unchanged")

    # The old Python method names still work
    sdcard.set_dut_for_sdcard(FakeDut())
    assert sdcard.send_nfs_comands(["x"], 1) == "reply to x"
    assert sdcard.verify_nfs_comands(["x"], 1) == "reply to echo $x"
    print("[PASS] the old misspelled Python method names still work")

    # The keyword names Robot Framework itself sees
    from robot.libdocpkg import LibraryDocumentation
    robot_keywords = {kw.name for kw in LibraryDocumentation(
        "astra.sd_card_automation.sd_card_automation.SDCard").keywords}
    assert {"SEND NFS COMMANDS", "VERIFY NFS COMMANDS", "RUN THE FLASH COMMANDS",
            "RUN THE FALSH COMMANDS", "SYNC THE WIC IMAGE", "CHANGE DIRECTORY",
            "SET DUT FOR SDAUTO"} <= robot_keywords, robot_keywords
    assert not {"Send Nfs Comands", "Verify Nfs Comands"} & robot_keywords
    print("[PASS] Robot Framework exposes the new and the old flash keyword names")
    assert len([kw for kw in LibraryDocumentation(
        "astra.sd_card_automation.sd_card_automation.SDCard").keywords]) == 7
    print("[PASS] Robot Framework finds exactly 7 keywords")

    print("\nAll SDCard checks passed")
