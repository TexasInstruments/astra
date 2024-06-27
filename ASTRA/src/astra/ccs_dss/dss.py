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

    @keyword('CONFIGURE')
    def configuration(self, ccxml_path: str, output_file_path: str, cpu_name: str, debug_probe_name: str, ccs_log_path: str, timeout=45):
        """The CONFIGURE keyword allows you to set various configuration values for the debugger and target core

        Args:
            ccxml_path (str): Path to the Target Configuration Cile (.ccxml format)
            output_file_path (str): The .out file which is to be flashed onto the device and run by the core
            cpu_name (str): Name of the CPU
            debug_probe_name (str): Name of the Debug Probe
            ccs_log_path (str): Path to file where some output logs are storeed
            timeout (int, optional): . Defaults to 45. #!timeout usage?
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

            #!modularise every try-except block
  
        try:
            print(f"*INFO* Attempting to connect to the core : {self.cpu}")
            self.dss_execute_obj.connect_target()
            print(f"*INFO* Successfully connected to core : {self.cpu}")
        except:
            raise AssertionError(
                "*ERROR* Error occurred when connecting to the core")

        try:
            print("*INFO* Resetting the core")
            self.dss_execute_obj.reset()
        except:
            raise AssertionError(
                "*ERROR* Error occurred when trying to reset the core")

        try:
            self.dss_execute_obj.begin_cio_logging(
                self.debug_session_object, self.ccs_log)

            print("*INFO* Attempting to load output file to core...")
            self.dss_execute_obj.load_program(self.flash_file)
            #!end logging here??
            self.dss_execute_obj.end_cio_logging(self.debug_session_object)

        except:
            raise AssertionError("Failure occurred while loading program :(")

        #!INSUFFICIENT ERROR HANDLING, CHECK WHEN DUT IS TURNED OFF

    @keyword('DEBUGGER TERMINATE')
    def debugger_terminate(self):
        self.dss_execute_obj.shutdown(
            self.debug_session_object, self.debugger_object)

    @keyword('SET BREAKPOINT')
    def set_breakpoint(self, breakpoint):  # !DIFFERENT INPUT METHODS TO SET BREAKPOINTS?

        try:
            if ((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
                # Verify that file mentioned is self.flash_file is actually loaded on the core
                # before trying to set any breakpoints
                self.dss_execute_obj.new_dss_memory_verify_program(
                    self.flash_file)
                bp = self.dss_execute_obj.add_breakpoint(breakpoint)
            else:
                raise AssertionError(
                    "*ERROR* Debugger has not been configured properly, or has not been connected to the core via the JTAG probe")
        except:
            raise AssertionError("*ERROR*Failed to set breakpoint")

    @keyword('RESUME')
    def resume(self):
        #!How to check if program is loaded or not? only then can run() be called
        try:
            if ((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
                # Verify that file mentioned is self.flash_file is actually loaded on the core
                # before trying to set any breakpoints
                self.dss_execute_obj.new_dss_memory_verify_program(
                    self.flash_file)
                self.dss_execute_obj.run()
            else:
                raise AssertionError(
                    "*ERROR* Debugger has not been configured properly, or has not been connected to the core via the JTAG probe")
        except Exception as e:
            print("************************")
            print(e)
            print("************************")
            raise AssertionError("*ERROR* Failed to resume execution")
        
    # * ---------PRIVATE METHODS

    def _start_python_gatewayserver(self):
        print("*INFO* Attempting to start PythonGatewayServer")
        gateway_status = self.dss_execute_obj.start_gateway(
            self.gateway_port_number)
        if (gateway_status == 50):
            raise Exception(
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
            raise AssertionError("*ERROR* Error while creating a debugging session with the debugging object")

    def _set_debug_session(self, debug_session_object):
        try:
            self.dss_execute_obj.set_current_session(debug_session_object)
        except:
            raise AssertionError("*ERROR* Error occurred while creating a new session with the debugger object. Power toggle the board, and disconnect and reconnect the JTAG cable")




testrun = DSS()
testrun.configuration("/home/platsw/ti/CCSTargetConfigurations/am64x_evm_gp_2.ccxml",
                      "/home/platsw/workspace_v12/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64/Debug/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64.out",
                      "CortexA53_0",
                      "Texas Instruments XDS110 USB Debug Probe_0",
                      "ccs_test.log",
                      )
testrun.debugger_create()
testrun.debugger_load_program()
testrun.set_breakpoint(0x00000000800015e4)
testrun.resume()
testrun.debugger_terminate()
