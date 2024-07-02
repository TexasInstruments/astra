""" 
DSS is responsible for controlling the Debug Scripting Server(DSS)
and interacting with the DUT via JTAG
"""

from robot.api.deco import library, keyword
from astra.ccs_dss.dss_interface import dss_interface


@library
class DSS:
    """keywords : 
        SET CCXML PATH : set ccmxl variable
        SET CPU NAME : set cpu variable
        SET OUTPUT FILE PATH : set o/p file path
        SET DEBUG PROBE :set dbg probe
        START SESSION : connect thru gateway, g
        CONFIGURATION
    """
    ROBOT_AUTO_KEYWORDS = False  # Disable turning every method automatically into a keyword

    @keyword('DEBUGGER CONFIGURE')
    def debugger_configure(self, ccxml_path: str, output_file_path: str, cpu_name: str, debug_probe_name: str, ccs_log_path: str, timeout=10):
        """Allows user to set various configuration values for the debugger and target core

        Args:
            ccxml_path (str): Path to the Target Configuration Cile (.ccxml format)
            output_file_path (str): The .out file which is to be flashed onto the device and run by the core
            cpu_name (str): Name of the CPU
            debug_probe_name (str): Name of the Debug Probe
            ccs_log_path (str): Path to file where some output logs are storeed
            timeout (int, optional): Timeout duration for all future calls to scripting commands. Defaults to 10s
        """
        self.ccxml = ccxml_path
        self.flash_file = output_file_path
        self.cpu = cpu_name
        self.debug_probe = debug_probe_name
        self.session = self.debug_probe + "/" + self.cpu
        self.ccs_log = ccs_log_path
        self.timeout = timeout

    @keyword('DEBUGGER CREATE')
    def debugger_create(self):
        """Allows user to initialise, connect and configure a debugger via DSS.
           It must be used AFTER using the "CONFIGURE" keyword
           It does the following:
               1. Find an empty port for the Py4J Gateway 
               2. Starts a Python-Java gateway which is listening on the said port
               3. Runs the PythonGatewayServer java class on the said port, which acts as a gateway between the DSS API and python
               4. Runs the DebugServer (using the DSS API) and created a debugger object
               5. Configures the Debugger object with inputs from the CONFIGURE keyword (ccxml, output file, cpu name etc..)
            Appropriate errors are raised depending on which step fails.
            This keyword DOES NOT start a debugging session by itself. That is done by the 
            DEBUGGER LOAD PROGRAM keyword

            Usage:
                DSS.DEBUGGER CREATE
        """
        try:
            self.gateway_port_number = dss_interface.get_port_number()
            print(
                f"*INFO* Py4J gateway port number : {self.gateway_port_number} ")

            # Create dss execution object
            self.dss_execute_obj = dss_interface.DSSExecuteTestcase(
                int(self.gateway_port_number))
            print(f"*INFO* DSS Class instance :{self.dss_execute_obj}")

            self._start_python_gatewayserver()
            self._create_debugger_object(self.timeout)
            self._configure_debugger(self.debugger_object, self.ccxml)

        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError(
                "*ERROR*Failure occurred while creating debugger :(") from e

        print("*INFO* Successfully created and configured the Debugger!")

    @keyword('DEBUGGER LOAD PROGRAM')
    def debugger_load_program(self):
        """Allows uesr to load the output file specified during CONFIGURE 
           onto the memory.
           It does the following:
               1. Create a new debugging session with the debuggger object
               2. Connects to the target core
               3. Resets the core
               4. Loads the output file onto the core 
           Appropriate errors are raised depending on which step fails.
        """
        try:
            print("*INFO*== Open Session is " + self.session + " ==\n")

            self.debug_session_object = self._open_debug_session(self.session)
            self._set_debug_session(self.debug_session_object)
            self._connect_to_core()
            self.reset_core()
            # self._cio_logging_controller(True)
            self._load_program(self.flash_file)

        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError(
                "Failure occurred while loading program :(") from e

        #!INSUFFICIENT ERROR HANDLING?, CHECK WHEN DUT IS TURNED OFF

    @keyword('RESET CORE')
    def reset_core(self):
        """Allows user to issue a hardware reset to the target device.
           Ensure that the debugger has been configured using the CONFIGURE keyword.

        """
        try:
            print("*INFO* Attempting to reset the core")
            self.dss_execute_obj.reset()
            print("*INFO* Core reset successfull!")
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError(
                "*ERROR* Error while trying to reset core") from e

    @keyword('DEBUGGER TERMINATE')
    def debugger_terminate(self):
        """Allows user to halt execution and terminate the debugging session.
        """
        # self._cio_logging_controller(False)
        # if self.dss_execute_obj.is_halted() :
        self.dss_execute_obj.halt()
        self.dss_execute_obj.shutdown(
            self.debug_session_object, self.debugger_object)

    @keyword('SET BREAKPOINT AT ADDRESS')
    # !DIFFERENT INPUT METHODS TO SET BREAKPOINTS?
    def set_breakpoint_at_address(self, breakpoint: str):
        """Allows user to set breakpoints at an address. Raises an error if breakpoint address
           is illegal, i.e cannot set breakpoint.

        Args:
            breakpoint (str): Address where breakpoint is to be set
        """
        try:
            self._debugger_config_check()
            # self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
            bp = self.dss_execute_obj.add_breakpoint(breakpoint)
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError("*ERROR*Failed to set breakpoint") from e

    @keyword('SET BREAKPOINT AT SYMBOL')
    def set_breakpoint_at_symbol(self, breakpoint: str):
        """Allows user to set breakpoint at a symbol. Raises an error if symbol 
           address cannot be resolved by the debugger, or if a breakpoint cannot be set at
           the resolved address.

        Args:
            breakpoint (str): Symbol name (CASE AND SPELLING SENSITIVE)
        """
        try:
            self._debugger_config_check()
            # self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
            breakpoint_mem_addr = self.dss_execute_obj.get_address(breakpoint)
            self.set_breakpoint_at_address(breakpoint_mem_addr)
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError("*ERROR*Failed to set breakpoint") from e

    @keyword('RESUME')
    def resume(self):
        """Allows user to resume execution of the program, once it has been loaded onto the core.
           Execution will resume untill another breakpoint has been hit or target halts
           or the running has timed out.
        """
        try:
            self._debugger_config_check()
            # self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
            print(self.dss_execute_obj.is_halted())
            self.dss_execute_obj.run()
            print(self.dss_execute_obj.is_halted())
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError("""*WARN* Failed to resume execution. Either there is an 
                                 issue with the execution of the program, or execution has timed out.""") from e

    @keyword('SAVE DATA')
    def save_data(self, address: str, page: int, filename: str, length: int, append: bool):
        """Allows user to save a block of target memory to a file in a human-readable format.
           The data is saved in 64 bit Hex, TI Style.
           Warning: Reading large chunks of memory may take significant amount of time.

        Args:
            address (str): The start address of the block of memory
            page (int): Memory page number
            filename (str): The full path of the file to be created
            length (int): Number of values to be read from the target
            append (bool): A flag indicating if the data should be appended to the file, if it already exists

        """
        #!io_format argument is hardcoded as 1, 64 bit Hex, TI style
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_save_data(
                address, page, filename, length, 1, append)
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError(
                "*ERROR* Error while trying to save data into file") from e

    @keyword('MEMORY FILL BLOCK')
    def memory_fill_block(self, address: str, page: int, length: str, value: str):
        """Allows user to fill a block of memory with a specified value.

        Args:
            address (str): The start address of the block of memory
            page (iny): Memory page number
            length (str): Number of values to fill in the block
            value (str): The value to use to fill memory

        Raises:
            AssertionError: Failure to write to memory
        """
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_memory_fill_block(
                address, page, length, value)
        except Exception as e:
            raise AssertionError(
                f"*ERROR* failed to fill memory block. The specified address : {address} or page : {page} may not exist") from e

    @keyword('MEMORY FILL SECTION')
    def memory_fill_section(self, section_name: str, value: int):
        """Allows user to fill an entire memory section with specified value.

        Args:
            section_name (str): Section name
            value (int): Value to be filled

        Raises:
            AssertionError: Failure to write to memory
        """
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_memory_fill_section(section_name, value)
        except Exception as e:
            raise AssertionError(
                f"*ERROR* failed to fill memory section. The specified section : {section_name} may not exist") from e

    @keyword('MEM READ UNSIGNED VALUES')
    def mem_read_unsigned_value(self, page: int, address: str, type_size: int, nvalues=1):
        """Allows user to Read a block of values from the target's memory.
           The memory contents are interpreted as unsigned integers of the specified bit size

        Args:
            page (int): Memory Page number
            address (str): First address in the block
            type_size (int): The bit width of the values to be written
            nvalues (int, optional): Number of values to read. Defaults to 1.

        Raises:
            AssertionError: Failure to read memory
        """
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_readdata_multiple_integer(
                page, address, type_size, nvalues=nvalues)
        except Exception as e:
            raise AssertionError(
                f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist") from e

    @keyword('MEM READ SIGNED VALUES')
    def mem_read_signed_value(self, page: int, address: str, type_size: int, sign: bool, nvalues=1):
        """Allows user to read multiple integer values from the target and return the
            result as an sign-extended integer. Specify the bit length of the type of data 
            being read, as well as its sign.

        Args:
            page (int): Memory Page number
            address (str): First address in the block
            type_size (int): The bit width of the values to be written
            sign (bool): If true then return value will be a signed integer.
                         If false then return value will be unsigned.
            nvalues (int, optional): Number of values to read. Defaults to 1.
        """
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_readmultiple_integer_sign(
                page, address, type_size, nvalues=nvalues, sign=sign)
        except Exception as e:
            raise AssertionError(
                f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist") from e

    @keyword('MEM WRITE VALUE')
    def mem_write_value(self, page: int, address: str, value: int, type_size: int):
        """Allows user to write a value to memory at the specified address.

        Args:
            page (int): Memory page number
            address (str): The starting location to write to
            value (int): The value to write
            type_size (int): The bit width of the values to be written
        """
        try:
            self._debugger_config_check()
            self.dss_execute_obj.write_memory(page, address, value, type_size)
        except Exception as e:
            raise AssertionError(
                f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist") from e

    # * ---------CLASS METHODS

    def __init__(self):
        self.gateway_port_number = None
        self.ccxml = None
        self.flash_file = None
        self.cpu = None
        self.debug_probe = None
        self.session = None
        self.ccs_log = None
        self.timeout = None
        # Below members are required while executing the binary
        self.dss_execute_obj = None
        self.debugger_object = None
        self.debug_session_object = None

    # def __del__(self):
        # self.dss_execute_obj.shutdown(self.debug_session_object, self.debugger_object)

    # * ---------PRIVATE METHODS

    def _start_python_gatewayserver(self):
        print("*INFO* Attempting to start PythonGatewayServer")
        gateway_status = self.dss_execute_obj.start_gateway(
            self.gateway_port_number)
        if (gateway_status == 50):
            raise AssertionError(
                "*ERROR*Error while starting PythonGatewayServer! Verify that you $CLASSPATH is correct")

    def _create_debugger_object(self, timeout):
        print("*INFO* Attempting to create the debugger")
        self.debugger_object = self.dss_execute_obj.create_debugger(
            int(timeout))
        if (self.debugger_object is None):
            raise Exception(
                "*ERROR* Error while creating the debugger object")

    def _configure_debugger(self, debugger_object, ccxml):
        print("*INFO* Attempting to configure the created debugger")
        self.dss_execute_obj.config_debugger(
            self.debugger_object, self.ccxml)

    def _open_debug_session(self, session):
        debug_session_object = None
        try:
            print(
                "*INFO* Attempting to start a fresh debug session with the created debugger")
            debug_session_object = self.debugger_object.openSession(
                session)
            print(f"*INFO* Debug session object : {self.debug_session_object}")
            return debug_session_object
        except Exception as e:
            raise AssertionError("""*ERROR* Error while creating a debugging session with the debugging object.
                                 There may already be a debugger session running via ASTRA or CCS. Terminate the 
                                 debugging session and try again, ensure that your JTAG cable is connected""") from e

    def _set_debug_session(self, debug_session_object):
        try:
            self.dss_execute_obj.set_current_session(debug_session_object)
        except Exception as e:
            raise AssertionError(
                "*ERROR* Error occurred while creating a new session with the debugger object. Power toggle the board, and disconnect and reconnect the JTAG cable") from e

    def _debugger_config_check(self):
        if ((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
            return
        else:
            raise AssertionError(
                "*ERROR* Debugger has not been configured properly using the CONFIGURE keyword, or has not been connected to the core via the JTAG probe")

    def _connect_to_core(self):
        try:
            print(f"*INFO* Attempting to connect to the core : {self.cpu}")
            self.dss_execute_obj.connect_target()
            print(f"*INFO* Successfully connected to core : {self.cpu}")
        except Exception as e:
            raise AssertionError(
                "*ERROR* Error while connecting to the core. The specified core possibly does not exist on the device") from e

    def _cio_logging_controller(self, log_bool):
        if (log_bool):
            self.dss_execute_obj.begin_cio_logging(
                self.debug_session_object, self.ccs_log)
        else:
            self.dss_execute_obj.end_cio_logging(self.debug_session_object)

    def _load_program(self, flash_file):
        try:
            print("*INFO* Attempting to load output file to core...")
            self.dss_execute_obj.load_program(flash_file)
            print("*INFO* Successfully loaded output file to core!")
        except Exception as e:
            raise AssertionError(
                "*ERROR* Error while loading output file to the core. Power toggle the board, and disconnect and reconnect the JTAG cable") from e


# testrun = Dss()
# testrun.debugger_configure("/home/platsw/ti/CCSTargetConfigurations/am64x_evm_gp_2.ccxml",
#                       "/home/platsw/workspace_v12/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64/Debug/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64.out",
#                       "CortexA53_0",
#                       "Texas Instruments XDS110 USB Debug Probe_0",
#                       "ccs_test.log",
#                       )
# testrun.debugger_create()
# testrun.debugger_load_program()
# testrun.set_breakpoint_at_symbol("gpio_led_blink_main")
# # 0x0000000080001588
# testrun.resume()
# testrun.resume()
# testrun.debugger_terminate()

#! Termination error in __del__? write docs atleast, check jira fetching for specific params

# To debug a given target, the debugger must be configured using configure
# and then scripting sessions to one or more of the cores on the configured target
# can be opened with openSession.
