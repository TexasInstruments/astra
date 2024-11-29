"""
Flasher file for the Uart Interface. 
Inherits the UartInterface class to enable usage of Uart Interface to flash.
Uses XModem1k protocol to flash the file and enable automation headers 
"""


from hashlib import md5
from xmodem import XMODEM1k
from robot.api import logger
from robot.api.deco import keyword,library

from astra.uart.uart_interface import UartInterface


@library
class Dut(UartInterface):
    """DUT class inherits UartInterface and enable to work with uart to flash files onto the DUT
    """
    #* --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False # Disable automatic keyword for robot test cases

    #* --------USER KEYWORD METHODS

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            print("creating an object")
            cls._instance = super(Dut,cls).__new__(cls)
        return cls._instance

    @keyword('FLASH THROUGH UART')
    def flash_through_uart(self, file_path, timeout:int=10):
        #setup {_connect} and teardown {_disconnect} inherited from the parent class

        """Flash the DUT with file using UART
        
            Args:
            @param file_path (str): file path to search the file path at, including extension
            @param timeout (int):  timeout for the flasher. Defaults to 10 min

            Usage:
                DUT.FLASH THROUGH UART  |   /home/app.tifs  |   2
                    -- Flashes "/home/app.tifs" file onto DUT within a timelimit of 2 min
                
                DUT.FLASH THROUGH UART  |   ${TIFS_FILE_PATH}
                    -- Flashes file mentioned in the TIFS_FILE_PATH variable within a timelimit
                        of 10 min (default)
        """
        self.expect_string_at_uart_port("CCCC")
        flash_status = self._send_file_with_xmodem(file_path=file_path,timeout=timeout)
        logger.info('flash status = ' + str(flash_status))



    @keyword('SEND FILE THROUGH UART')
    def send_file_through_uart(self, file_path, timeout:int=10):
        #setup {_connect} and teardown {_disconnect} inherited from the parent class

        """Flash the DUT with file using UART
        
            Args:
            @param file_path (str): file path to search the file path at, including extension
            @param timeout (int):  timeout for the flasher. Defaults to 10 min

            Usage:
                DUT.SEND FILE THROUGH UART  |   /home/app.tifs  |   2
                    -- Flashes "/home/app.tifs" file onto DUT within a timelimit of 2 min
                
                DUT.SEND FILE THROUGH UART  |   ${TIFS_FILE_PATH}
                    -- Flashes file mentioned in the TIFS_FILE_PATH variable within a timelimit
                        of 10 min (default)
        """
        
        flash_status = self._send_file_with_xmodem(file_path=file_path,timeout=timeout)
        logger.info('flash status = ' + str(flash_status))


        return md5(file_path)


    #* --------CLASS METHODS

    def __init__(self): #pylint:disable = useless-parent-delegation
        super().__init__()


    #* --------PRIVATE METHODS

    def _send_file_with_xmodem(self, file_path:str, timeout:int=None)-> any:
        """Send file with specific file as given in the arguments 

        Args:
            @param file_path (str): file path to search the file path at, including extension
            @param timeout (int):  Wait number of seconds,
                            before the flasher checks for response before timeout.
                            Defaults to None

        Returns:
            Any: Status of upload
        """

        with open(file_path,'rb') as file:

            def getc(size, timeout=1): #pylint:disable = unused-argument
                """Get function used by Xmodem to read object

                Args:
                    @param size (itn): Size of the packet to read
                    @param timeout (int, optional): timeout value to read the connection. 
                                        Defaults to 1.
                """
                # return if serial object present else returns none
                return self.serial_conn_obj.read(size) or None

            def putc(data,timeout=1):#pylint:disable = unused-argument
                """Put function used by Xmodem protocol to send object

                Args:
                    @param data (int): packet size to send
                    @param timeout (int, optional): Timeout value for the connection. Defaults to 1.
                """
                #return serial object with the data to write
                return self.serial_conn_obj.write(data)
            xmodem = XMODEM1k(getc=getc,putc=putc)
            status_xmodem = xmodem.send(file, quiet=True, timeout=timeout, retry=10)
        return status_xmodem


