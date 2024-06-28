""" 
DSS is responsible for controlling the Debug Scripting Server(DSS)
and interacting with the DUT via JTAG
"""

import time
import os

from robot.api.deco import library, keyword
from robot.libraries.Dialogs import *
import dss_interface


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
    def debugger_configure(self, ccxml_path: str, output_file_path: str, cpu_name: str, debug_probe_name: str, ccs_log_path: str, timeout=5):
        """The CONFIGURE keyword allows you to set various configuration values for the debugger and target core

        Args:
            ccxml_path (str): Path to the Target Configuration Cile (.ccxml format)
            output_file_path (str): The .out file which is to be flashed onto the device and run by the core
            cpu_name (str): Name of the CPU
            debug_probe_name (str): Name of the Debug Probe
            ccs_log_path (str): Path to file where some output logs are storeed
            timeout (int, optional): Timeout duration for all future calls to scripting commands. Defaults to 5s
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
        """The DEBUGGER CREATE keyword initialises, connects and configures a debugger via DSS.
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
            # dss_obj = dss_interface.DSSExecuteTestcase()
            # dss_execute_obj = dss_obj.start_java_gateway(self.gateway_port_number)
            
            #Create dss execution object
            self.dss_execute_obj = dss_interface.DSSExecuteTestcase(
                int(self.gateway_port_number))
            print(f"*INFO* DSS Class instance :{self.dss_execute_obj}")

            self._start_python_gatewayserver()
            self._create_debugger_object(self.timeout)
            self._configure_debugger(self.debugger_object, self.ccxml)

        except:
            self.debugger_terminate()
            raise AssertionError("Failure occurred while creating debugger :(")

        print("*INFO* Successfully created and configured the Debugger!")

    @keyword('DEBUGGER LOAD PROGRAM')
    def debugger_load_program(self):
        """The DEBUGGER LOAD PROGRAM keyword loads the output file specified during CONFIGURE 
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

        except:
            self.debugger_terminate()
            raise AssertionError("Failure occurred while loading program :(")

        #!INSUFFICIENT ERROR HANDLING?, CHECK WHEN DUT IS TURNED OFF
    
    @keyword('RESET CORE')
    def reset_core(self):
        try:
            print("*INFO* Attempting to reset the core")
            self.dss_execute_obj.reset()
            print("*INFO* Core reset successfull!")
        except:
            self.debugger_terminate()
            raise AssertionError("*ERROR* Error while trying to reset core")
            

    @keyword('DEBUGGER TERMINATE')
    def debugger_terminate(self):
        # self._cio_logging_controller(False)
        self.dss_execute_obj.shutdown(self.debug_session_object, self.debugger_object)

    @keyword('SET BREAKPOINT AT ADDRESS')
    def set_breakpoint_at_address(self, breakpoint):  # !DIFFERENT INPUT METHODS TO SET BREAKPOINTS?

        try:
            if ((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
                # Verify that file mentioned is self.flash_file is actually loaded on the core
                # before trying to set any breakpoints
                self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)
                bp = self.dss_execute_obj.add_breakpoint(breakpoint)
            else:
                raise AssertionError(
                    "*ERROR* Debugger has not been configured properly, or has not been connected to the core via the JTAG probe")
        except:
            self.debugger_terminate()
            raise AssertionError("*ERROR*Failed to set breakpoint")
        
    @keyword('SET BREAKPOINT AT SYMBOL')
    def set_breakpoint_at_symbol(self, breakpoint : str):

        try:
            if ((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
                # Verify that file loaded and file in path are same
                self.dss_execute_obj.new_dss_memory_verify_program(self.flash_file)            
                breakpoint_mem_addr = self.dss_execute_obj.get_address(breakpoint)
                self.set_breakpoint_at_address(breakpoint_mem_addr)
            else:
                raise AssertionError(
                    "*ERROR* Debugger has not been configured properly, or has not been connected to the core via the JTAG probe")
        except:
            self.debugger_terminate()
            raise AssertionError("*ERROR*Failed to set breakpoint")

    @keyword('RESUME')
    def resume(self):
        #!How to check if program is loaded or not? only then can run() be called
        try:
            if ((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
                # Verify that file loaded and file in path are same
                self.dss_execute_obj.new_dss_memory_verify_program(
                    self.flash_file)
                self.dss_execute_obj.run()
            else:
                raise AssertionError(
                    "*ERROR* Debugger has not been configured properly using the CONFIGURE keyword, or has not been connected to the core via the JTAG probe")
        except Exception as e:
            self.debugger_terminate()
            raise AssertionError("*ERROR* Failed to resume execution")
        
    @keyword('SAVE DATA')
    def save_data(self, address, page, filename, length, io_format, append):
        try :
            if((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
                self.dss_execute_obj.dss_save_data(address, page, filename, length, io_format, append)
            else:
                raise AssertionError(
                    "*ERROR* Debugger has not been configured properly using the CONFIGURE keyword, or has not been connected to the core via the JTAG probe")
        except Exception as e:
            self.debugger_terminate()
            raise AssertionError("*ERROR* Error while trying to save data into file")



    @keyword('DEBUGGER SET TIMEOUT')
    def debugger_set_timeout(self):
        pass


    @keyword('MEMORY FILL BLOCK')
    def memory_fill_block(self, address, page, length, value):
        try :
            self._debugger_config_check()
            self.dss_execute_obj.dss_memory_fill_block(address, page, length, value)
        except:
            raise AssertionError(f"*ERROR* failed to fill memory block. The specified address : {address} or page : {page} may not exist")

    @keyword('MEMORY FILL SECTION')
    def memory_fill_section(self, section_name, value):
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_memory_fill_section(section_name,value)
        except:
            raise AssertionError(f"*ERROR* failed to fill memory section. The specified section : {section_name} may not exist")

    @keyword('MEM READ UNSIGNED VALUES')
    def mem_read_unsigned_value(self, page, address, type_size, nvalues = 1):
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_readdata_multiple_integer(page,address,type_size,nvalues=nvalues)
        except:
            raise AssertionError(f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist")

    @keyword('MEM READ SIGNED VALUES')
    def mem_read_signed_value(self, page, address, type_size, sign:bool,nvalues = 1):
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_readmultiple_integer_sign(page, address, type_size,nvalues=nvalues, sign=sign)
        except:
            raise AssertionError(f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist")

    @keyword('MEM WRITE VALUE')
    def mem_write_value(self,page, address, value, type_size):
        try:
            self._debugger_config_check()
            self.dss_execute_obj.dss_memory_writedata_integer(page, address, value, type_size)
        except:
            raise AssertionError(f"*ERROR* failed to read memory integer. The specified adress : {address} or page :{page} may not exist")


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
    
    def __del__(self):
        self.dss_execute_obj.shutdown(self.debug_session_object, self.debugger_object)

        
    # * ---------PRIVATE METHODS

    def _start_python_gatewayserver(self):
        print("*INFO* Attempting to start PythonGatewayServer")
        gateway_status = self.dss_execute_obj.start_gateway(
            self.gateway_port_number)
        if (gateway_status == 50):
            raise AssertionError(
                "*ERROR*Error while starting PythonGatewayServer! Verify that you $CLASSPATH is corrent")

    def _create_debugger_object(self,timeout):
        print("*INFO* Attempting to create the debugger")
        self.debugger_object = self.dss_execute_obj.create_debugger(
            int(timeout))
        if (self.debugger_object is None):
            raise Exception(
                "*ERROR* Error while creating the debugger object")
        
    def _configure_debugger(self, debugger_object,ccxml):
            print("*INFO* Attempting to configure the created debugger")
            self.dss_execute_obj.config_debugger(
                self.debugger_object, self.ccxml)
            
    def _open_debug_session(self, session):
        debug_session_object = None
        try:
            print("*INFO* Attempting to start a fresh debug session with the created debugger")
            debug_session_object = self.debugger_object.openSession(
                session)
            print(f"*INFO* Debug session object : {self.debug_session_object}")
            return debug_session_object
        except:
            raise AssertionError("""*ERROR* Error while creating a debugging session with the debugging object.
                                 There may already be a debugger session running via ASTRA or CCS. Terminate the 
                                 debugging session and try again, ensure that your JTAG cable is connected""")

    def _set_debug_session(self, debug_session_object):
        try:
            self.dss_execute_obj.set_current_session(debug_session_object)
        except:
            raise AssertionError("*ERROR* Error occurred while creating a new session with the debugger object. Power toggle the board, and disconnect and reconnect the JTAG cable")

    def _debugger_config_check(self):
        if((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
            return
        else:
            raise AssertionError("*ERROR* Debugger has not been configured properly using the CONFIGURE keyword, or has not been connected to the core via the JTAG probe")

    def _connect_to_core(self):
        try:
            print(f"*INFO* Attempting to connect to the core : {self.cpu}")
            self.dss_execute_obj.connect_target()
            print(f"*INFO* Successfully connected to core : {self.cpu}")
        except:
            raise AssertionError("*ERROR* Error while connecting to the core. The specified core possibly does not exist on the device")

    def _cio_logging_controller(self, log_bool):
        if(log_bool):
            self.dss_execute_obj.begin_cio_logging(self.debug_session_object, self.ccs_log)
        else :
            self.dss_execute_obj.end_cio_logging(self.debug_session_object)
    
    def _load_program(self, flash_file):
        try:
            print("*INFO* Attempting to load output file to core...")
            self.dss_execute_obj.load_program(flash_file)
            print("*INFO* Successfully loaded output file to core!")
        except:
            raise AssertionError("*ERROR* Error while loading output file to the core. Power toggle the board, and disconnect and reconnect the JTAG cable")



testrun = DSS()
testrun.debugger_configure("/home/platsw/ti/CCSTargetConfigurations/am64x_evm_gp_2.ccxml",
                      "/home/platsw/workspace_v12/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64/Debug/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64.out",
                      "CortexA53_0",
                      "Texas Instruments XDS110 USB Debug Probe_0",
                      "ccs_test.log",
                      )
testrun.debugger_create()
testrun.debugger_load_program()
testrun.set_breakpoint("gpio_led_blink_main")
testrun.resume()
testrun.debugger_terminate()


# To debug a given target, the debugger must be configured using configure 
# and then scripting sessions to one or more of the cores on the configured target 
# can be opened with openSession.

