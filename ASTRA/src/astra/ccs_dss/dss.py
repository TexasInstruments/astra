""" 
DSS is responsible for controlling the Debug Scripting Server(DSS)
and interacting with the DUT via JTAG
"""

import time
import os

from robot.api.deco import library, keyword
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
        #Below members are required while executing the binary 
        self.dss_execute_obj = None
        self.debugger_object = None
        self.debug_session_object = None

    @keyword('CONFIGURE')
    def configuration(self,ccxml_path : str, output_file_path : str, cpu_name : str,debug_probe_name : str, ccs_log_path : str, timeout = 45):

        self.ccxml = ccxml_path
        self.flash_file = output_file_path
        self.cpu = cpu_name
        self.debug_probe = debug_probe_name
        self.session = self.debug_probe + "/" + self.cpu
        self.ccs_log = ccs_log_path
        self.timeout = timeout

    @keyword('DEBUGGER CREATE')
    def connect_to_debugger(self):
        #created port_no, initialises java gateway, starts java-python gateway server,
        # creates debugger by connecting through the java gateway and then does the getServer("DebugServer.1")
        #i.e it starts the debug server (this is creation of debugger). then it configures the debugger
        #using the given ccxml
        #after this another execute keyword?

        try:
            self.gateway_port_number = dss_interface.get_port_number() 
            print(f"*INFO* Py4J gateway port number : {self.gateway_port_number} ")
            # dss_obj = dss_interface.DSSExecuteTestcase()
            # dss_execute_obj = dss_obj.start_java_gateway(self.gateway_port_number)
            self.dss_execute_obj = dss_interface.DSSExecuteTestcase(int(self.gateway_port_number))
            print(f"*INFO* DSS Class instance :{self.dss_execute_obj}")

            print("*INFO* Attempting to start PythonGatewayServer")
            gateway_status = self.dss_execute_obj.start_gateway(self.gateway_port_number)

            if(gateway_status == 50):
                raise Exception("*ERROR*Error while starting PythonGatewayServer! Verify that you $CLASSPATH is corrent")

            print("*INFO* Attempting to create the debugger")
            self.debugger_object = self.dss_execute_obj.create_debugger(int(self.timeout))

            if(self.debugger_object is None):
                raise Exception("*ERROR* Error while creating the debugger object")
            
            print("*INFO* Attempting to configure the created debugger")
            self.dss_execute_obj.config_debugger(self.debugger_object,self.ccxml)
        except:
            raise AssertionError("Failure occured! :(")
        
        print("*INFO* Successfully created and configured the Debugger!")

    @keyword('DEBUGGER LOAD PROGRAM')
    def debugger_load_program(self):

        try:
            print("*INFO*== Open Session is " + self.session + " ==\n")

            print("*INFO* Attempting to create a fresh debug session with the created debugger")
            self.debug_session_object = self.debugger_object.openSession(self.session)
            print(f"*INFO* Debug session object : {self.debug_session_object}")

            self.dss_execute_obj.set_current_session(self.debug_session_object)

            print(f"*INFO* Attempting to connect to the core : {self.cpu}")
            self.dss_execute_obj.connect_target()
            print(f"*INFO* Successfully connected to core : {self.cpu}")

            print("*INFO* Resetting the core")
            self.dss_execute_obj.reset()
            self.dss_execute_obj.begin_cio_logging(self.debug_session_object, self.ccs_log)

            print("*INFO* Attempting to load output file to core...")
            self.dss_execute_obj.load_program(self.flash_file)

            self.dss_execute_obj.end_cio_logging(self.debug_session_object)
        
        except:
            raise AssertionError("Failure occurred while loading program :(")
        
        #!INSUFFICIENT ERROR HANDLING, CHECK WHEN DUT IS TURNED OFF

    @keyword('DEBUGGER TERMINATE')
    def debugger_terminate(self):
        self.dss_execute_obj.shutdown(self.debug_session_object, self.debugger_object)

    @keyword('SET BREAKPOINT')
    def set_breakpoint(self, breakpoint : str):     #!DIFFERENT INPUT METHODS TO SET BREAKPOINTS?
        
        if((self.dss_execute_obj is not None) and (self.debugger_object is not None) and (self.debug_session_object is not None)):
            bp = self.dss_execute_obj.add_breakpoint(breakpoint)
        else:
            raise AssertionError("*ERROR* Debugger has not been configured properly, or has not been connected to the core via the JTAG probe")

    @keyword('RESUME')
    def resume(self):
        #!How to check if program is loaded or not? only then can run() be called
        pass

# dss_execute_obj, debugger_object
    # @keyword('SET CCXML PATH')
    # def set_ccxml_path(self, path : str):

    #     self.ccxml = path

testrun = DSS()
testrun.configuration("/home/platsw/ti/CCSTargetConfigurations/am64x_evm_gp_2.ccxml",
                  "/home/platsw/workspace_v12/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64/Debug/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64.out",
                  "CortexA53_0",
                  "Texas Instruments XDS110 USB Debug Probe_0",
                  "ccs_test.log",
)
testrun.connect_to_debugger()
testrun.debugger_load_program()
testrun.debugger_terminate()
