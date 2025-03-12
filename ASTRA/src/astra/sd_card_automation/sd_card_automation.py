"""
SD card automation module is responsible for the process
of flashing the SD card present on the DUT by using the NFS 
boot in UBOOT.
=> The DUT should be in the SD card boot mode
=> An application should be running in the DUT SD card in order to use this module
"""

import os
import traceback
from robot.api.deco import keyword,library
from robot.api.interfaces import ListenerV3
from robot.api import logger




@library(listener='SELF')
class SDCard(ListenerV3):
    """ SDCard class to interface all the methods related
        to the SD card automation and this class is Platform independent.
        Imports UartInterfcae for uart connections

        keywords:   STOP DUT IN UBOOT
                    SEND NFS COMMANDS
                    VERIFY NFS COMMANDS
                    LOG IN INTO ROOTFS
                    RUN THE FALSH COMMANDS
                    REBOOT AND LOGIN INTO DUT


        Usage:
            SDCard.STOP DUT IN UBOOT    | nfs_command  |   20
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
        try:

            self.dut_object = object_name

        except Exception as e:

            print(f"\n{traceback.format_exc()}\n")
            return e





    # # * ---------USER KEYWORD METHODS
    
    @keyword('SEND NFS COMMANDS')
    def send_nfs_comands(self, nfs_commands:list,timeout:float):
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
            for commands in nfs_commands:
                logger.info(commands)
                logger.console(commands)   
                command_status = self.dut_object.send_command_and_verify(commands,"=>",timeout)
            
            return command_status

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e

    @keyword('VERIFY NFS COMMANDS')
    def verify_nfs_comands(self, nfs_setup_params:list,timeout:float):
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
            for commands in nfs_setup_params:
                logger.info(commands)
                logger.console(commands)
                command_status = self.dut_object.send_command_and_verify("echo $"+commands ,"=>",timeout)
                

            return command_status

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


    @keyword('RUN THE FALSH COMMANDS')
    def run_the_flash_commands(self,wic_flash_command:str,expected_string:str,timeout:float):
        """Send the flash commands to flah WIC image onto DUT SDcard  .

        Args:
            @param WIC_flash_command (str): command which is used to flash the WIC image onto the SD card
            @param expected_string (str): expected string after WIC flash command
            @param timeout (str): timeout for expected string after command
           
        Raises:
            Assertion Error: Connection issue

        Usage:
            RUN THE FALSH COMMANDS    | ${WIC_FLASH_COMMAND}  |   100

        """

        try:
            logger.info(f"The command to flash wic image is {wic_flash_command}")
            logger.console(f"The command to flash wic image is {wic_flash_command}")

            command_status = self.dut_object.send_command_and_verify(wic_flash_command,expected_string,timeout)

            return command_status

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e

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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e




    def __init__(self): #pylint:disable = useless-parent-delegation
        super().__init__()


if __name__ == '__main__':    # Sample usage
    sd = SDCard()

    sd.reboot_and_login_into_dut("sadik")