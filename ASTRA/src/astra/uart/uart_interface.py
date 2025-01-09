"""
UartInterface is responsible for the handling Serial Communication between devices over UART.
It is creating the Serial object and closing the connection with proper exception handling.
"""
import time
import serial
import pexpect
from pexpect import fdpexpect

from robot.api.deco import keyword
from robot.api import logger


class UartInterface:  # pylint: disable = too-many-instance-attributes
    """UART Interface class to define all the interface of the UART interface.
    Use Xmodem CRC protocol which is backward compatible with xmodm protocol,
    to send the data through serial communication.
    """

    # * --------ROBOT FRAMEWORK INTERFACES

    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False

    # * ---------USER KEYWORD METHODS

    @keyword('LOG UART PORT')
    def log_uart_port(self):
        """Log the output from a particular port

        Returns:
            str: Logs on the connected port
        
        Usage:
            LOG UART PORT

                -- Collects and logs the output to the report.

            -- Port to log on should be connected beforehand
            -- Use the folowing to connect to port
                "CONNECT TO UART PORT   |   /dev/ttyUSB0"
                        -> connects to /dev/ttyUSB0
        """
        if self.port_init_status is False:
            raise AssertionError("No port connected")
        lines = ''
        while True:
            status = self.file_descriptor_process.expect(
                [self.file_descriptor_process.crlf, pexpect.EOF, pexpect.TIMEOUT], timeout=0.5)
            if status:
                break
            lines = lines + self.file_descriptor_process.before.decode() + \
                self.file_descriptor_process.crlf.decode()
        logger.info(lines)
        return lines

    @keyword('CONNECT TO UART PORT')
    def connect_to_uart_port(self, port):
        """User interface to connect to the particular serial port. Uses xmodem protocol

        Args:
            @param port: PORT Name in (Defaults to the bench file port)

        Usage:
            CONNECT TO UART PORT   |   /dev/ttyUSB0
                -- connects to serial uart port /dev/ttyUSB0
            
            CONNECT TO UART PORT    |   ${PORT}
                -- connects to port defined in ${PORT}
        """
        logger.info(f"The uart port to be connected to is {port}")
        logger.info(f"The uart port to be connected to is {port}")
        self.port = port
        self.set_uart_port(self.port)

        if not self.port_init_status:
            raise AssertionError("Port not initalised")

        self._connect_uart_port()
        self.connect_flag = True

    @keyword('DISCONNECT FROM UART PORT')
    def disconnect_from_uart_port(self, port):
        """Disconnect the serial port and release the resource

        Args:
            @param port: Disconnect the particular port and free the resource

        Usage:
           DISCONNECT FROM UART PORT    |   /dev/ttyUSB0
                -- disconnects from serial uart port /dev/ttyUSB0
        
            DISCONNECT FROM UART PORT    |   ${PORT}
                -- disconnects from serial uart port defined in ${PORT}
        """
        logger.info(f"The uart port to be disconnected to is {port}")
        logger.console(f"The uart port to be disconnected to is {port}")
        self.port = port
        self._disconnect_uart_port()
        self.connect_flag = False

    @keyword('SET UART PORT')
    # pylint:disable = too-many-arguments
    def set_uart_port(self, port, baudrate: int = 115200, bytesize: int = 8,
                      parity: chr = "N", stopbits=1,
                      xonxoff: bool = False, rtscts: bool = False):
        """Set UART serial port characteristics

        Args:
            @param port: Port name (Default as per bench file)
            @param baudrate (int, optional): Baud rate. Defaults to 115200.
            @param bytesize (int, optional): Bytesize. Defaults to 8.
            @param parity (chr, optional): Parity. Defaults to "N".
            @param stopbits (int, optional): Number of stop bits. Defaults to 1.
            @param xonxoff (bool, optional): Flow control xonoff. Defaults to False.
            @param rtscts (bool, optional): Flow control rtscts. Defaults to False.

        Usage:
            SET UART PORT   |   ${PORT}
                    -- set to uart port ${PORT}
            
            SET UART PORT   |   /dev/ttyUSB0    |   9600    |   8
                    -- set /dev/ttyUSB0 to baud rate 9600 with 8 bytesize
                    -- rest values are taken as defaults 
        """
        self.port = port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits

        if xonxoff ^ rtscts:
            raise AssertionError("Flow control not configured properly")

        self.xonoff = xonxoff
        self.rtscts = rtscts
        self.port_init_status = True


    @keyword('EXPECT STRING AT UART PORT')
    def expect_string_at_uart_port(
            self, expected_string, timeout: float = 5.0 ):
        """Check for the expected string (case-sensitive)
            
            NOTE: In case expected string is not found, it will print whatever
                is logged on the uart port.

        Return Info status log:
            0 - successfully found the string
            1 - Timeout occured
            else exception occured

        Args:
            @param expected_string (str): Input the string you need to input
            @param timeout (seconds, optional): Timeout. Defaults to 10.0 secs.

        Usage:
            EXPECT STRING AT UART PORT  |   "All tests passes"
                -- search for literal 'All tests passes' within 15 seconds
            
            EXPECT STRING AT UART PORT  |   "hello world"  |   30
                -- search for literal 'hello world' within 30 seconds
            
        """
        logger.info(f"The expected string at the uart port is {expected_string}")
        logger.console(f"The expected string at the uart port is {expected_string}")

        try:
            if expected_string is None:
                return
            if not self.connect_flag:
                raise AssertionError(
                    "Connection error, check if port connect command is given")
            status = False
            status = self.file_descriptor_process.expect([expected_string, pexpect.TIMEOUT], timeout=timeout)
            logger.info("Expect string status = " + str(status))

            if status == 1:
                # Timeout occurred
                log = self.file_descriptor_process.before
                self.serial_conn_obj.flush()

                # Attempt decoding the log
                try:
                    log_decoded = log.decode("utf-8")
                except UnicodeDecodeError as e:
                    logger.error(f"UnicodeDecodeError: {e}. Attempting to decode with 'replace'.")
                    log_decoded = log.decode("utf-8", errors="replace")

                logger.info(log_decoded)
                raise TimeoutError("Timeout occurred")

            if status == 0:
                # Successful match
                log = self.file_descriptor_process.before + self.file_descriptor_process.after
                self.serial_conn_obj.flush()

                # Attempt decoding the log
                try:
                    log_decoded = log.decode("utf-8")
                except UnicodeDecodeError as e:
                    logger.info(f"UnicodeDecodeError: {e}. Attempting to decode with 'replace'.")
                    log_decoded = log.decode("utf-8", errors="replace")

                logger.info(log_decoded)
                return log_decoded

        except Exception as e:
            logger.error(f"An error occurred: {e}")
            raise  


    @keyword('SEND COMMAND AND VERIFY')
    def send_command_and_verify(
            self, command_string: str, check_string: str = None, timeout: float = None):
        """Send command through the uart serial port.
        Log the number of characters sent through the uart seral port.
        Uses xmodem CRC protocol with backward compatibilty with xmodem,
        over the serial communication.

        NOTE: Function sleeps for 0.2s to let the command take effect

        Args:
            @param command_string (str): Command to send to the specific port
            @param check_string (str): Check what string you need to see for confirmation. 
                        Defaults to none
            @param timeout  (str): Timeout (s) for checking. Default to None

        Raises:
            Assertion Error: Connection issue

        Usage:
            SEND COMMAND AND VERIFY |   auto power on   |   DUT ON  |   50
                -- sends auto power on through uart   
                    checks for DUT ON  string while waiting for 50 s
            
            SEND COMMAND AND VERIFY |   auto power on
                -- sends auto power through uart
        """
        try:
            logger.info(f"The command string sent to the uart port is {command_string}")
            logger.console(f"The command string sent to the uart port is {command_string}")
            logger.info(f"The check string to be verified at  uart port is {check_string}")
            logger.console(f"The check string to be verified at  uart port is {check_string}")
            if  not self.connect_flag or not self.port_init_status:
                raise AssertionError("Connection error error,"
                                     + "check if port connect command"
                                     + "and/or port initialisation command is given")

            command_sent_status = self.file_descriptor_process.sendline(
                command_string)
            expected_log = self.expect_string_at_uart_port(
                check_string, timeout)
            logger.info("Number of characters sent = " +
                        str(command_sent_status))
            # sleep for 0.2 seconds to let the command take effect
            time.sleep(0.2)
            return expected_log
        except Exception as e:
            raise e

    # * ---------CLASS METHODS

    def __init__(self) -> None:
        """Init function for Uart Interface class
        """
        self.port_init_status = False
        self.connect_flag = False
        self.serial_conn_obj = None

        self.port = None
        self.baudrate = None
        self.bytesize = None
        self.parity = None
        self.stopbits = None
        self.xonoff = None
        self.rtscts = None

        self.file_descriptor_process = None

    def __del__(self) -> None:
        """Destructor for Uart Interface class, disconnects and release the resources for future use
        """
        self.port_init_status = False
        self.connect_flag = False
        self._disconnect_uart_port()

    # * ---------PRIVATE METHODS

    def _connect_uart_port(self):
        """Connect to the uart serial port.
        Create a serial descriptor object and connection object to communicate with port.

        Raises:
            Assertion Error: Port not initialised (in case)
        """
        if not self.port_init_status:
            raise AssertionError("PORT not initialised")
        self.serial_conn_obj = self._create_serial_object()  # create a serial object

        # create file descriptor process
        self.file_descriptor_process = self._create_file_discreptor_process(
            self.serial_conn_obj)

    def _create_serial_object(self):
        """Create a serial object for serial UART communication

        Raises:
            Assertion error: Port not initialised for the port (in case)

        Returns:
            Serial object: Based on the serial port information for the object,
            create and return a serial object
        """

        if not self.port_init_status:
            raise AssertionError("PORT not initialised")

        serial_object = serial.Serial(port=self.port, baudrate=self.baudrate,
                                      bytesize=self.bytesize, parity=self.parity,
                                      stopbits=self.stopbits, timeout=None,
                                      xonxoff=self.xonoff, rtscts=self.rtscts)

        return serial_object

    def _create_file_discreptor_process(self, serial_object):
        """Create a file descriptor process to link the serial object to be able to log the data

        Args:
            @param serial_object (Serial object): Serial port information

        Returns:
            file descriptor: file descriptor for the serial port
        """

        file_descriptor_process = fdpexpect.fdspawn(serial_object)

        return file_descriptor_process

    def _disconnect_uart_port(self):
        """Disconnect the serial object and file descriptor process

        Raises:
            e: Raise exception in case the port in not closed
        """
        if not self.connect_flag:
            return

        try:
            if self.serial_conn_obj and self.serial_conn_obj.isOpen():
                self.serial_conn_obj.close()  # close the port

            if self.file_descriptor_process and self.file_descriptor_process.isalive():
                self.file_descriptor_process.close()  # close the file descriptor process

            self.connect_flag = False

        except Exception as e:
            raise e
