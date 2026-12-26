"""
EthernetInterface provides Robot Framework keywords for querying network interface
information (IP addresses) from a DUT via UART or from captured RTOS logs.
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
        self.dut_object = object_name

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


        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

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
        try:
            ifconfig_output = self.dut_object.expect_string_at_uart_port(expected_string, timeout)

            ipv4_extract_pattern = r'((?!(?:0\.0\.0\.0))(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?))'
            matches = re.findall(ipv4_extract_pattern, ifconfig_output, re.DOTALL)
            logger.info(matches)
            logger.console(matches)

            if len(matches) >= count:
                return matches[:count]
            else:
                raise ValueError(f"Expected {count} IP addresses for port, but found {len(matches)}")

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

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
            
        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    #* --------CLASS METHODS

    def __init__(self):
        super().__init__()
        self.dut_object = None

if __name__ == '__main__':
    # Verification of every EthernetInterface keyword. A fake DUT object stands
    # in for the UART connection, so no hardware is needed.
    # Run with:  python3 ethernet_interface.py
    rtos_log = """
        [0]Enet IF UP Event. Local interface IP:0.0.0.0
        [1]Enet IF UP Event. Local interface IP:0.0.0.0
        Enet IF UP Event. Local interface IP:192.0.2.10*
        Enet IF UP Event. Local interface IP:192.0.2.11*
        Enet IF UP Event. Local interface IP:198.51.100.15*
        Network is UP ...
    """

    class FakeDut:
        """Records commands and replays a canned reply, like Dut over UART."""

        def __init__(self, reply: str) -> None:
            self.reply = reply
            self.commands = []

        def send_command_and_verify(self, command, check_string=None, timeout=None):
            self.commands.append((command, check_string, timeout))
            return self.reply

        def expect_string_at_uart_port(self, expected_string, timeout=None):
            self.commands.append(("expect", expected_string, timeout))
            return self.reply

    ethernet = EthernetInterface()

    # SET DUT FOR NETWORK: a fresh object has no DUT, and the keyword stores it
    assert ethernet.dut_object is None
    print("[PASS] a new EthernetInterface has no DUT")
    for keyword_call, args in ((ethernet.get_ip_address_from_port, ("eth0", "root@")),
                               (ethernet.get_ip_addr_from_rtos_port, ("Local interface IP", 1))):
        try:
            keyword_call(*args)
            raise RuntimeError("expected an error without a DUT")
        except (AttributeError, AssertionError, ValueError, RuntimeError) as err:
            assert not isinstance(err, RuntimeError) or "expected an error" not in str(err)
    print("[PASS] keywords that need a DUT fail before SET DUT FOR NETWORK")
    dut = FakeDut("eth0: inet 192.0.2.55  netmask 255.255.255.0")
    assert ethernet.set_dut_for_network(dut) is None
    assert ethernet.dut_object is dut
    print("[PASS] SET DUT FOR NETWORK stores the DUT object")

    # GET IP ADDRESS FROM PORT
    address = ethernet.get_ip_address_from_port("eth0", "root@am64xx-evm:~#")
    assert "192.0.2.55" in str(address), address
    assert dut.commands[-1][0] == "ifconfig eth0" and dut.commands[-1][2] == 20
    print("[PASS] GET IP ADDRESS FROM PORT sends ifconfig and returns the address")
    ethernet.set_dut_for_network(FakeDut("eth1: no address assigned"))
    try:
        ethernet.get_ip_address_from_port("eth1", "root@")
        raise RuntimeError("expected ValueError for no address")
    except ValueError as err:
        assert "eth1" in str(err), err
        print("[PASS] GET IP ADDRESS FROM PORT raises when the port has no address")

    # GET IP ADDRESS FROM RTOS LOG: 0.0.0.0 is skipped, count is honoured
    assert ethernet.get_ip_addr_from_rtos_log(rtos_log, 3) == [
        "192.0.2.10", "192.0.2.11", "198.51.100.15"]
    print("[PASS] GET IP ADDRESS FROM RTOS LOG skips 0.0.0.0 and returns the addresses")
    assert ethernet.get_ip_addr_from_rtos_log(rtos_log, 2) == ["192.0.2.10", "192.0.2.11"]
    print("[PASS] GET IP ADDRESS FROM RTOS LOG returns only the requested count")
    try:
        ethernet.get_ip_addr_from_rtos_log(rtos_log, 4)
        raise RuntimeError("expected ValueError for too few addresses")
    except ValueError as err:
        assert "found 3" in str(err), err
        print("[PASS] GET IP ADDRESS FROM RTOS LOG raises when fewer addresses are found")

    # GET IP ADDRESS FROM RTOS PORT: waits for the string on the DUT, then extracts
    ethernet.set_dut_for_network(FakeDut(rtos_log))
    assert ethernet.get_ip_addr_from_rtos_port("Network is UP", 2) == ["192.0.2.10", "192.0.2.11"]
    print("[PASS] GET IP ADDRESS FROM RTOS PORT waits for the string and returns the addresses")

    print("\nAll EthernetInterface checks passed")
