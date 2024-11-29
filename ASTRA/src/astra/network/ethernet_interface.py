"""
UartInterface is responsible for the handling Serial Communication between devices over UART.
It is creating the Serial object and closing the connection with proper exception handling.
"""

import re
import traceback
from robot.api.deco import keyword,library
from robot.api.interfaces import ListenerV3
from robot.api import logger



@library(listener='SELF')
class EthernetInterface(ListenerV3):  # pylint: disable = too-many-instance-attributes
    """network Interface class to define all the interface of the network parameters.
    .
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False

    # * ---------USER KEYWORD METHODS
    @keyword('SET DUT FOR NETWORK')
    def set_dut_for_network(self,object_name:object):
        """

        Args:
            object_name (object): The name of the object of DUT which needs to be passed to the Network module

        """
        try:

            self.dut_object = object_name

        except Exception as e:

            print(f"\n{traceback.format_exc()}\n")
            return e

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
            ip_command = "ifconfig "+port_name
            logger.info("command built is"+ip_command)

            # Send the ifconfig command
            ifconfig_output = self.dut_object.send_command_and_verify(ip_command,expected_string, timeout=20)

            logger.info(ifconfig_output)


            # Regular expression pattern to extract IP address for a given port
            pattern = rf'{re.escape(port_name)}.*?inet\s+(\d+\.\d+\.\d+\.\d+)'
            match = re.search(pattern, ifconfig_output, re.DOTALL)


            if match:
                return match.group(1)
            else:
                raise ValueError(f"No IP address found for port {port_name}")


        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e
    @keyword('GET IP ADDRESS FROM RTOS PORT')
    def get_ip_addr_from_rtos_port(self,expected_string:any,count:int,timeout:float=60):
        """This methos is used for extracting the IP addresses available for an device running an RTOS application.


        Args:
            expected_string (any): string which is expected from the RTOS com port 
            count (int): count of the IP address which we should expect from the 
            timeout (float, optional): _description_. Defaults to 60.
        Usage:
            GET IP ADDRESS FROM RTOS PORT    | Network is Up..  |   ${IP_COUNT} |   ${TIMEOUT} 
                    checks for expected  string while waiting for 20 s
        """
        # Regular expression pattern to extract IP addresses for a given port, excluding 0.0.0.0
        try:
        
            ifconfig_output = self.dut_object.expect_string_at_uart_port(expected_string, timeout)

            # pattern = rf'{re.escape(matching_string)}. *? IF UP Event Local interface IP:(?!0\.0\.0\.0)\s(\d+\.\d+\.\d+\.\d+)'
            # pattern = rf'[0-9]+(?:\.[0-9]+){3}'
            # Find all matching IP addresses for the given 
            # ipv4_extract_pattern = "((?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?\.){3}(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)))"
            # ipv4_extract_pattern = r"(?!(?:0\.){3}0)((?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)"
            # ipv4_extract_pattern = "(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)"
            ipv4_extract_pattern = r'((?!(?:0\.0\.0\.0))(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?))'
            # logger.info(ipv4_extract_pattern)
            # logger.console(ipv4_extract_pattern)
            matches = re.findall(ipv4_extract_pattern, ifconfig_output, re.DOTALL)
            logger.info(matches)
            logger.console(matches)

            # Check if we have IP address for given count
            if len(matches) >= count:
                return matches[:count]  # Return only the IP addresses
            else:
                raise ValueError(f"Expected {count} IP addresses for port, but found {len(matches)}")
            
        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e

    @keyword('GET IP ADDRESS FROM RTOS LOG')
    def get_ip_addr_from_rtos_log(self,log_output:any,count:int):
        """This methos is used for extracting the IP addresses available for an device running an RTOS application.


        Args:
            log_output (any): string which is expected from the RTOS com port 
            count (int): count of the IP address which we should expect from the 
        Usage:
            GET IP ADDRESS FROM RTOS LOG    | ${LOG_OUTPUT}  |   ${IP_COUNT} 
                    checks for expected  string while waiting for 20 s
        """
        # Regular expression pattern to extract IP addresses for a given port, excluding 0.0.0.0
        try:
        
          
            ipv4_extract_pattern = r'((?!(?:0\.0\.0\.0))(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?))'
            # logger.info(ipv4_extract_pattern)
            # logger.console(ipv4_extract_pattern)
            matches = re.findall(ipv4_extract_pattern, log_output, re.DOTALL)
            logger.info(matches)
            logger.console(matches)

            # Check if we have IP address for given count
            if len(matches) >= count:
                return matches[:count]  # Return only the IP addresses
            else:
                raise ValueError(f"Expected {count} IP addresses for port, but found {len(matches)}")
            
        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e




    #* --------CLASS METHODS

    def __init__(self): #pylint:disable = useless-parent-delegation
        super().__init__()
        

if __name__ == '__main__':    # Sample usage
    
    
    ifconfig_output = ''' 

       Open MAC port 2
       IcssgUtils_checkPortMode:1007
       Icssg_ioctlPortLinkCfg:2576
       Icssg_ioctl_handler_ENET_PER_IOCTL_OPEN_PORT_LINK:399
       Icssg_ioctl:1320
       EnetPer_ioctl:1394
       Enet_ioctl:1057
       EnetApp_enablePorts() failed to open MAC port: -3
       Starting lwIP, local interface IP is dhcp-enabled
       [LWIPIF_LWIP] NETIF INIT SUCCESS
       Host MAC address-0 : 1c:63:49:1a:da:94
       [LWIPIF_LWIP] Enet has been started successfully
       [0]Enet IF UP Event. Local interface IP:0.0.0.0
       [LWIPIF_LWIP] NETIF INIT SUCCESS
       Host MAC address-1 : 70:ff:76:1f:41:94
       [1]Enet IF UP Event. Local interface IP:0.0.0.0
       [LWIPIF_LWIP] NETIF INIT SUCCESS
       Host MAC address-2 : 70:ff:76:1f:41:95
       [2]Enet IF UP Event. Local interface IP:0.0.0.0
       [LWIPIF_LWIP] NETIF INIT SUCCESS
       Host MAC address-3 : 70:ff:76:1f:41:96
       [3]Enet IF UP Event. Local interface IP:0.0.0.0
       [0]Waiting for network UP ...
       [1]Waiting for network UP ...
       Icssg_handleLinkUp:2642
       Icssg_handleLinkUp:2642
       [0]Network Link UP Event
       [1]Network Link UP Event
       [2]Waiting for network UP ...
       [3]Waiting for network UP ...
       [0]Waiting for network UP ...
       [1]Waiting for network UP ...
       Enet IF UP Event. Local interface IP:192.168.1.10*
       [2]Waiting for network UP ...
       Enet IF UP Event. Local interface IP:192.168.1.11*
       [3]Waiting for network UP ...
       Enet IF UP Event. Local interface IP:192.168.1.15*
       [2]Waiting for network UP ...
       [3]Waiting for network UP ...
       Enet IF UP Event. Local interface IP:10.168.1.11*
       [2]Waiting for network UP ...
       [3]Waiting for network UP ...
       Network is UP ...
       [IPC RPMSG ECHO] Main core start !!!'''

    ef = EthernetInterface()

    try:
    # Replace 'Enet IF UP Event' with the actual port name to match
        # print(ifconfig_output)
        ip_addresses = ef.get_ip_addr_from_rtos_log(ifconfig_output,4)
        print("Extracted IP Addresses:", ip_addresses[0])
        print("Extracted IP Addresses:", ip_addresses[1])
        print("Extracted IP Addresses:", ip_addresses[2])
        print("Extracted IP Addresses:", ip_addresses[3])
    except ValueError as e:
        print(e)