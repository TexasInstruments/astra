"""
UartInterface is responsible for the handling Serial Communication between devices over UART.
It is creating the Serial object and closing the connection with proper exception handling.
"""

import re

from robot.api.deco import keyword,library

from astra.uart.uart_interface import UartInterface



@library
class EthernetInterface(UartInterface):  # pylint: disable = too-many-instance-attributes
    """network Interface class to define all the interface of the network parameters.
    .
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False

    # * ---------USER KEYWORD METHODS

    @keyword('GET IP ADDRESS FROM PORT')
    def get_ip_address_from_port(self, port_name: str,expected_string: str):
        """Retrieve the IP address for the specified network port from ifconfig output.

                NOTE: Function sleeps for 0.2s to let the command take effect

        Args:
            @param port_num (str): Number of the Ethernet port to know the IP address  for.
            @param check_string (str): Check what string you need to see for confirmation. 
                        Defaults to none
           
        Raises:
            Assertion Error: Connection issue

        Usage:
            GET IP ADDRESS FROM PORT    | eth0  |   root@am64xx-evm:~#
                -- sends the ipconfig command along with the port num provided  
                    checks for expected  string while waiting for 20 s
        """
        try:
            # check for serial connection established or not 
            # if  not self.connect_flag or not self.port_init_status:
            #     self.connect_to_uart_port('/dev/ttyUSB0')


            # Send the ifconfig command
            ifconfig_output = self.send_command_and_verify("ifconfig "+port_name,
                                                                    expected_string, timeout=20)


            # Regular expression pattern to extract IP address for a given port
            pattern = rf'{re.escape(port_name)}.*?inet\s+(\d+\.\d+\.\d+\.\d+)'
            match = re.search(pattern, ifconfig_output, re.DOTALL)


            if match:
                return match.group(1)
            else:
                raise ValueError(f"No IP address found for port {port_name}")


        except Exception as e:
            raise e


    #* --------CLASS METHODS

    def __init__(self): #pylint:disable = useless-parent-delegation
        super().__init__()
        
