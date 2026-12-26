""" 
DSS is responsible for controlling the Debug Scripting Server(DSS)
and interacting with the DUT via JTAG
"""

from robot.api.deco import library, keyword
import astra.ccs_dss.dss_interface as dss_interface
from py4j.protocol import Py4JJavaError
# from astra.ccs_dss.dss_interface import dss_interface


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

    @keyword('JAVA CONFIGURE')
    def java_configure(self,java_path:str,java_class_path:str):
        """Allows user to set paths to Java's JRE and the Classpath

        Args:
            java_path (str): Path to Eclipse Java binaries
            java_class_path (str): Java classpath which must contain DSS jar files
        
        Usage:
            JAVA CONFIGURE    /path/to/ti/ccs1271/ccs/eclipse/jre/bin/java    /path/to/.local/share/py4j/py4j0.10.9.7.jar:/path/to/ti/ccs1271/ccs/ccs_base/DebugServer/packages/ti/dss/java/com.ti.debug.engine_1.0.0.jar:/path/to/ti/ccs1271/ccs/ccs_base/DebugServer/packages/ti/dss/java/com.ti.ccstudio.scripting.environment_3.1.0.jar:/usr/local/staf/samples/demo/STAFDemo.jar:/path/to/ti/ccs1271/ccs/ccs_base/DebugServer/packages/ti/dss/java/dss.jar:/path/to/Desktop/dss_test/
        """
        self.mcpitf_ccs_jre_path = java_path
        self.mcpitf_classpath = java_class_path

    @keyword('DEBUGGER CONFIGURE')
    def debugger_configure(self, ccxml_path: str, output_file_path: str, cpu_name: str, debug_probe_name: str, ccs_log_path: str, fail_on_timeout=True, timeout=10):
        """Allows user to set various configuration values for the debugger and target core

        Args:
            ccxml_path (str): Path to the Target Configuration Cile (.ccxml format)
            output_file_path (str): The .out file which is to be flashed onto the device and run by the core
            cpu_name (str): Name of the CPU
            debug_probe_name (str): Name of the Debug Probe
            ccs_log_path (str): Path to file where some output logs are storeed
            fail_on_timeout (bool): If set to False, the testcase WILL NOT FAIL when a timeout exception is 
                                    hit in the RESUME keyword. Set to True by default
            timeout (int, optional): Timeout duration for all future calls to scripting commands. Defaults to 10s

        Usage:
            DEBUGGER CONFIGURE
        """
        self.ccxml = ccxml_path
        self.flash_file = output_file_path
        self.cpu = cpu_name
        self.debug_probe = debug_probe_name
        self.session = self.debug_probe + "/" + self.cpu
        self.ccs_log = ccs_log_path
        self.fail_on_timeout = fail_on_timeout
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
        """Allows user to load the output file specified during CONFIGURE 
           onto the memory.
           It does the following:
               1. Create a new debugging session with the debuggger object
               2. Connects to the target core
               3. Resets the core
               4. Loads the output file onto the core 
           Appropriate errors are raised depending on which step fails.

           Usage:
               DEBUGGER LOAD PROGRAM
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

    @keyword('RESET CORE')
    def reset_core(self):
        """Allows user to issue a hardware reset to the target device.
           Ensure that the debugger has been configured using the CONFIGURE keyword.

           Usage:
           RESET CORE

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

            Usage:
            DEBUGGER TERMINATE
        """
        # self._cio_logging_controller(False)
        # if self.dss_execute_obj.is_halted() :
        try:
            self.dss_execute_obj.halt()
            self.dss_execute_obj.shutdown(
                self.debug_session_object, self.debugger_object)
        except Exception as e:
            raise AssertionError("""Error while terminating the debugger. There might be another debugging 
                                 via ASTRA or CCS. Ensure that you have terminated them and try again""") from e

    @keyword('SET BREAKPOINT AT ADDRESS')
    def set_breakpoint_at_address(self, brkpoint: str):
        # ? There are many different ways to set breakpoint, such as specifying source file
        # ? and line number in that source file. Such methods are not supported currently
        # ? Check DSS documentation for more info
        """Allows user to set breakpoints at an address. Raises an error if breakpoint address
           is illegal, i.e cannot set breakpoint.

        Args:
            breakpoint (str): Address where breakpoint is to be set

        Usage:
            SET BREAKPOINT AT ADDRESS   0x0000000080001588
        """
        try:
            self._debugger_config_check()
            # self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
            bp = self.dss_execute_obj.add_breakpoint(brkpoint)
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError("*ERROR*Failed to set breakpoint") from e

    @keyword('SET BREAKPOINT AT SYMBOL')
    def set_breakpoint_at_symbol(self, brkpoint: str):
        """Allows user to set breakpoint at a symbol. Raises an error if symbol 
           address cannot be resolved by the debugger, or if a breakpoint cannot be set at
           the resolved address.

        Args:
            breakpoint (str): Symbol name (CASE AND SPELLING SENSITIVE)

        Usage:
            SET BREAKPOINT AT SYMBOL    gpio_led_blink_main    
        """
        try:
            self._debugger_config_check()
            # self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
            breakpoint_mem_addr = self.dss_execute_obj.get_address(brkpoint)
            self.set_breakpoint_at_address(breakpoint_mem_addr)
        except Exception as e:
            # self.debugger_terminate()
            raise AssertionError("*ERROR*Failed to set breakpoint") from e

    @keyword('RESUME')
    def resume(self):
        """Allows user to resume execution of the program, once it has been loaded onto the core.
           Execution will resume untill another breakpoint has been hit or target halts
           or the running has timed out.

           IMPORTANT:
           While configuring using the DEBUGGER CONFIGURE keyword, if the fail_on_timeout argument
           is set to False, and execution is continued using the RESUME keyword, the test case 
           WILL NOT FAIL if a timeout error is thrown by the DSS debugger. Wether the program has 
           actually run or not is left to the user to determine.
           (This is the current behaviour, and is under development, and can be subject to change)
        """
        try:
            self._debugger_config_check()
            # self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
            print("*INFO* Halt status of the target : " +
                  str(self.dss_execute_obj.is_halted()))
            self.dss_execute_obj.run()
            print("*INFO* Halt status of the target : " +
                  str(self.dss_execute_obj.is_halted()))
        except Py4JJavaError as e:
            if (not self.fail_on_timeout):
                pass
            else:
                raise AssertionError("""*ERROR* Test failed as the fail_on_timeout has been configured to be
                                      True while using the DEBUGGER CONFIGURE keyword. This means that the
                                     test will fail when it receives a timeout exception, irrespective of 
                                     other factors.""") from e
        except Exception as e:
            raise AssertionError("""*WARN* Failed to resume execution. Either there is an 
                                 issue with the execution of the program, or execution has timed out.""") from e
        print("*INFO* AFTER EXCRPTION HANDLING")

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

        Usage:
        SAVE DATA   0x0000000080001588    0    /path/to/Desktop/datasave.dat    64    False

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

        Usage:
            MEMORY FILL BLOCK   0x0000000080001588    0    128    22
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

        Usage:
            MEMORY FILL SECTION    .data    24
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

        Usage:
            MEM READ UNSIGNED VALUES    0    00000000800015c4    32    4
        """
        try:
            self._debugger_config_check()
            mem_val = self.dss_execute_obj.dss_readdata_multiple_integer(
                page, address, type_size, nvalues=nvalues)
            print(str(mem_val))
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

        Usage:
            MEM READ SIGNED VALUES    0    00000000800015c4    32    True    6

        """
        try:
            self._debugger_config_check()
            mem_val = self.dss_execute_obj.dss_readmultiple_integer_sign(
                page, address, type_size, nvalues=nvalues, sign=sign)
            print(mem_val)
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

        Usage:
            MEM WRITE VALUE    0    00000000800015c4    16
        """
        try:
            self._debugger_config_check()
            self.dss_execute_obj.write_memory(page, address, value, type_size)
        except Exception as e:
            raise AssertionError(
                f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist") from e

    # * ---------CLASS METHODS

    def __init__(self):
        #Below methods are to configure java
        self.mcpitf_ccs_jre_path = None
        self.mcpitf_classpath = None
        #Below members are for the DSS debugger
        self.gateway_port_number = None
        self.ccxml = None
        self.flash_file = None
        self.cpu = None
        self.debug_probe = None
        self.session = None
        self.ccs_log = None
        self.timeout = None
        self.fail_on_timeout = True
        # Below members are required while executing the binary
        self.dss_execute_obj = None
        self.debugger_object = None
        self.debug_session_object = None

    # * ---------PRIVATE METHODS

    def _start_python_gatewayserver(self):
        print("*INFO* Attempting to start PythonGatewayServer")
        gateway_status = self.dss_execute_obj.start_gateway(
            self.gateway_port_number, self.mcpitf_ccs_jre_path, self.mcpitf_classpath)
        if gateway_status == dss_interface.ERR_CRITICAL_ERROR:
            raise AssertionError(
                "*ERROR*Error while starting PythonGatewayServer! Verify that you $CLASSPATH is correct")

    def _create_debugger_object(self, timeout):
        print("*INFO* Attempting to create the debugger")
        self.debugger_object = self.dss_execute_obj.create_debugger(
            int(timeout))
        if self.debugger_object is None:
            raise AssertionError(
                "*ERROR* Error while creating the debugger object")

    def _configure_debugger(self, debugger_object, ccxml):
        print("*INFO* Attempting to configure the created debugger")
        self.dss_execute_obj.config_debugger(
            debugger_object, ccxml)

    def _open_debug_session(self, session):
        debug_session_object = None
        try:
            print(
                "*INFO* Attempting to start a fresh debug session with the created debugger")
            debug_session_object = self.debugger_object.openSession(
                session)
            print(f"*INFO* Debug session object : {debug_session_object}")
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


# To debug a given target, the debugger must be configured using configure
# and then scripting sessions to one or more of the cores on the configured target
# can be opened with openSession.


if __name__ == '__main__':
    # Verification of the DSS library without a Java gateway or a debug probe.
    # The gateway object is replaced by a stand-in; the keywords that need a
    # real debug session are only checked for being exposed to Robot Framework.
    # Run with:  python3 dss.py
    from robot.libdocpkg import LibraryDocumentation

    dss = DSS()
    assert dss.gateway_port_number is None and dss.debugger_object is None
    print("[PASS] a new DSS has no gateway, debugger or session")

    # JAVA CONFIGURE stores the Java paths
    dss.java_configure("/opt/java/bin", "/opt/lib/a.jar:/opt/lib/b.jar")
    assert dss.mcpitf_ccs_jre_path == "/opt/java/bin"
    assert dss.mcpitf_classpath == "/opt/lib/a.jar:/opt/lib/b.jar"
    print("[PASS] JAVA CONFIGURE stores the Java paths")

    class StubExecute:
        """Stand-in for DSSExecuteTestcase."""

        def __init__(self, gateway_status=0, debugger=object()):
            self.gateway_status = gateway_status
            self.debugger = debugger

        def start_gateway(self, port, jre_path, classpath):
            return self.gateway_status

        def create_debugger(self, timeout):
            return self.debugger

    # _start_python_gatewayserver: the critical error code is reported
    dss.dss_execute_obj = StubExecute(gateway_status=dss_interface.ERR_CRITICAL_ERROR)
    dss.gateway_port_number = 51234
    try:
        dss._start_python_gatewayserver()
        raise RuntimeError("expected AssertionError for a critical gateway error")
    except AssertionError as err:
        assert "PythonGatewayServer" in str(err), err
    dss.dss_execute_obj = StubExecute(gateway_status=0)
    dss._start_python_gatewayserver()
    print("[PASS] the gateway start reports the critical error code and accepts success")

    # _create_debugger_object: AssertionError when no debugger comes back
    dss.dss_execute_obj = StubExecute(debugger=None)
    try:
        dss._create_debugger_object(30)
        raise RuntimeError("expected AssertionError when no debugger is created")
    except AssertionError as err:
        assert "creating the debugger" in str(err), err
    dss.dss_execute_obj = StubExecute()
    dss._create_debugger_object(30)
    assert dss.debugger_object is not None
    print("[PASS] debugger creation raises AssertionError when no debugger comes back")

    # Robot Framework exposes every keyword, with no library errors
    documentation = LibraryDocumentation("astra.ccs_dss.dss.DSS")
    names = {keyword_doc.name for keyword_doc in documentation.keywords}
    assert len(names) == 15, sorted(names)
    assert {"JAVA CONFIGURE", "DEBUGGER CONFIGURE", "DEBUGGER CREATE", "DEBUGGER LOAD PROGRAM",
            "RESET CORE", "DEBUGGER TERMINATE", "SET BREAKPOINT AT ADDRESS",
            "SET BREAKPOINT AT SYMBOL", "RESUME", "SAVE DATA", "MEMORY FILL BLOCK",
            "MEMORY FILL SECTION", "MEM READ UNSIGNED VALUES", "MEM READ SIGNED VALUES",
            "MEM WRITE VALUE"} == names, sorted(names)
    print("[PASS] Robot Framework exposes all 15 DSS keywords")

    print("\nAll DSS checks passed")
