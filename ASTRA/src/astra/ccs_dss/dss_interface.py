# Author: Kalaivani Kalimuthu
""" dss_interface provides a backend to DSS keywords, and allows communication with the 
Debug probe via Texas Instrument's Debug Session Server"""

import sys
import time
import subprocess
import traceback
import random
import socket
from py4j.java_gateway import JavaGateway, GatewayParameters
from robot.api.deco import library

RET_SUCCESS = 0  # Return value for Function Pass
RET_FAIL = 1  # Return value for Function Fail
ERR_CRITICAL_ERROR = 50  # Critical Error


def get_port_number():
    """Find an available TCP port in the range 50000–59999.

    Returns:
        int: A port number that was free at the time of probing.
    Raises:
        RuntimeError: if no free port is found after 200 attempts.
    """
    min_port = 50000
    max_port = 60000
    for _ in range(200):
        port_no = random.randrange(min_port, max_port)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port_no))
                return port_no
            except OSError:
                continue
    raise RuntimeError(f"Could not find a free port in range {min_port}-{max_port}")


def execute_subprocess_cmd(cmd):
    """!
    This function run a subprocess command
    @param cmd : Command to be executed
    @return return_val : Return value of the command
    @return result_log : Execution log of the command
    """
    result_pipe = subprocess.Popen(cmd, shell=True,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT)
    result_log = result_pipe.communicate()[0]
    result_pipe.poll()
    return_val = result_pipe.returncode
    result_log = result_log.decode("utf-8")
    result_log = result_log.strip()
    sys.stdout.flush()
    return (return_val, result_log)


@library
class DSSExecuteTestcase(object):
    """!
        This class provides APIs to execute test case using DSS APIs.
        It uses Py4J to call DSS APIs.
    """
    # To store Python gateway server object.
    ROBOT_AUTO_KEYWORDS = False
    gateway = None

    def __init__(self, port_no):
        """!
            Initialization method for DSSExecuteTestcase class.
            Uses Port no for opening Py4J Gateway.

            @param port_no: Port number for Py4J Gateway server
            @return None
        """
        self.java_pythongateway_process = None
        # Start Java Gateway.
        print('Init Call of DSSExecuteTestcase Class')
        self.gateway = JavaGateway(
            gateway_parameters=GatewayParameters(port=port_no))
        # print("Java gateway creation removed from __init__")
        print("Java Gateway created!")

    def __del__(self):
        """!
            Clean up method for DSSExecuteTestcase class.

            @param None
            @return None
        """
        print("Deleting DSSExecuteTestcase object and releasing the resources.")
        # self.shutdown()

    def start_java_gateway(self, port_no):
        try:
            self.gateway = JavaGateway(
                gateway_parameters=GatewayParameters(port=port_no))
        except Exception as e:
            raise AssertionError(
                "*ERROR* Failure occurred while creating Gateway from Python to Java Server using Py4J") from e

    def start_gateway(self, port_no, mcpitf_ccs_jre_path, mcpitf_classpath):
        """!
            This function starts the Python Gateway server. After Starting
            it checks if it is started or not. If not started with in 20 secs
            it returns critical error.
            Uses Port no for opening Py4J Gateway.

            @param port_no : Port Number for Py4J Gateway
            @return RET_SUCCESS : For Success
            @return ERR_CRITICAL_ERROR : For Failure
        """

        # Start Py4J Gateway server
        # cmd = "\"%s/java\" -cp \"%s\" StartPythonGateway %s &" % (
            # MCPITF_CCS_JRE_PATH, MCPITF_CLASSPATH, str(port_no))
        # cmd = "/path/to/ti/ccs1210/ccs/eclipse/jre/bin/java -cp /usr/local/share/py4j/py4j0.10.9.7.jar:/path/to/ti/ccs1210/ccs/ccs_base/DebugServer/packages/ti/dss/java/com.ti.debug.engine_1.0.0.jar:/path/to/ti/ccs1210/ccs/ccs_base/DebugServer/packages/ti/dss/java/com.ti.ccstudio.scripting.environment_3.1.0.jar:/path/to/ti/ccs1210/ccs/ccs_base/DebugServer/packages/ti/dss/java/dss.jar:/path/to/ti/stp/test_suites/ccs/dss/ StartPythonGateway " + str(port_no)
        # cmd = "/path/to/ti/ccs1271/ccs/eclipse/jre/bin/java -cp  /path/to/.local/share/py4j/py4j0.10.9.7.jar:/path/to/ti/ccs1271/ccs/ccs_base/DebugServer/packages/ti/dss/java/com.ti.debug.engine_1.0.0.jar:/path/to/ti/ccs1271/ccs/ccs_base/DebugServer/packages/ti/dss/java/com.ti.ccstudio.scripting.environment_3.1.0.jar:/usr/local/staf/samples/demo/STAFDemo.jar:/path/to/ti/ccs1271/ccs/ccs_base/DebugServer/packages/ti/dss/java/dss.jar:/path/to/Desktop/dss_test/ StartPythonGateway " + \
            # str(port_no)
        cmd = f"{mcpitf_ccs_jre_path} -cp {mcpitf_classpath} StartPythonGateway {port_no}"

        try:
            self.java_pythongateway_process = subprocess.Popen(cmd, shell=True)

        except subprocess.CalledProcessError:
            # If error then print error message and assign ret_val to
            # failure.

            print("Error: occurred while trying to start Py4J Gateway server.\n")
            print(traceback.format_exc())
            sys.stdout.flush()
            return ERR_CRITICAL_ERROR

        # Wait for it to start and check status.
        # It will check ten times before exiting.
        # If started assign ret_val to success, else to failure.
        for i in range(1, 11):
            # Wait for 2 secs before exiting.
            time.sleep(2)
            print("Checking if Py4J Gateway server has started...")
            # Get Py4J gateway server status.
            gateway_status = self.get_gateway_status()

            # if gateway started then return gateway status as success
            if gateway_status == RET_SUCCESS:
                print("Py4J Gateway Server is Started")
                return gateway_status

        # if Py4J gateway server has not started then assign ret_val to
        # Py4J gateway error and print the error message
        print("Error: Py4J Gateway server not started within time limit (20 secs).\n")
        return ERR_CRITICAL_ERROR

    def end_gateway(self):
        """!
            This function shuts down the Python Gateway Server.

            @param None
            @return None
        """
        # Shuts down Python Gateway Server.
        print('Ending the gateway server.')
        self.gateway.shutdown()

    def get_gateway_status(self):
        """!
            This function returns status of python Gateway server.

            @param None
            @return RET_SUCCESS : For Success
            @return RET_FAIL : For Failure
        """
        pygw_status = RET_SUCCESS
        try:
            # Get Python gateway server status.
            pygw_status = self.gateway.entry_point.getPythonGatewayStatus()
            print(f"GOT PYGW STATUS as {pygw_status}")
        except Exception as e:
            pygw_status = RET_FAIL
            raise e
            # If exception then status is not available, return 1 means failure.

        # return status
        return pygw_status

    def create_debugger(self, timeout):
        """!
            This function creates a Debugger Server Object.
            This function also sets the timeout value (which specifies the amount of time to
            wait for underlying calls to the DebugServer to return).

            @param timeout : Timeout value in secs
            @return debugger_object : Debugger Server Object
            @return None : For Failure
        """
        # Get Debugger and set the timeout
        debugger_object = None
        try:
            # Get Debugger.
            script = self.gateway.jvm.com.ti.ccstudio.scripting.environment.\
                ScriptingEnvironment.instance()
            debugger_object = script.getServer("DebugServer.1")

            # Set execution timeout. API takes argument as mSec.
            # Timeout is in Sec, convert it into mSec before passing.
            if timeout is not None:
                script.setScriptTimeout(timeout * 1000)
        except Exception as e:
            # if any exception then print error message, shut down gateway
            # server and return DSS error.
            print(traceback.format_exc())
            sys.stdout.flush()

            # Non recoverable error so shut down gateway and debugger.
            # Condition to check the debugger_object
            if debugger_object is not None:
                self.stop_debugger(debugger_object)
            self.end_gateway()

            raise AssertionError(
                "Error: While creating the Debugger object and " +
                "setting the timeout value.\n") from e
            # Return None.
            # return None

        # return Debugger object
        return debugger_object

    def config_debugger(self, debugger_object, ccxml):
        """!
            This function configures the Debug Server for the given
            debug_object with the given ccxml.

            @param debugger_object : Debugger Server Object
            @param ccxml : The configuration file
            @return None
        """
        # Configure Debugger.
        debugger_object.setConfig(ccxml)

    def stop_debugger(self, debugger_object):
        """!
            This function stops the Debug Server.

            @param debugger_object : Debugger Server Object for success
            @return None
        """
        # Stop Debugger.
        debugger_object.stop()

    def open_debug_session(self, debugger_object):
        pass

    def terminate_debug_session(self, debug_session_object):
        """!
            This function terminates the Debug Server Session.

            @param debug_session_object : Debug session object
            @return None
        """
        # Terminate Debug session
        debug_session_object.terminate()

    def set_current_session(self, debug_session_object):
        """!
            This function configures the debug session to the specified debug object.

            @param None
            @return None
        """
        # Connect to target.
        self.gateway.entry_point.setCurrentSession(debug_session_object)

    def set_default_dialog_response(self, debugger_object):
        """!
            This function sets the default response for any dialog that pops up
            during any DSS API calls.

            @param debug_session_object : Debug session object
            @return None
        """
        # Sets Default Response for any dialog
        debugger_object.setDefaultDialogResponse("Update")

    def connect_target(self):
        """!
            This function helps to connect the target.

            @param None
            @return None
        """
        # Connect to target.
        self.gateway.entry_point.getTarget().connect()

    def disconnect_target(self):
        """!
            This function helps to disconnect the target.

            @param None
            @return None
        """
        # Disconnect from target.
        self.gateway.entry_point.getTarget().disconnect()

    def add_breakpoint(self, break_point_symbol):
        """!
            This function sets a breakpoint at a particular symbol.

            @param break_point_symbol : The symbol at which the breakpoint
                is to be set
            @return The numeric ID of the breakpoint for Success
            @return "-1" : For Failure
        """
        # Set a breakpoint.
        ret_val = self.gateway.entry_point.getBreakpoint().add(break_point_symbol)

        # Return numeric ID of the break point
        return ret_val

    def remove_breakpoint(self, break_point_id):
        """!
            This function removes the given breakpoint.

            @param break_point_id : The numeric ID of the breakpoint that is to be removed.
            @return None
        """
        # Remove a breakpoint.
        self.gateway.entry_point.getBreakpoint().remove(break_point_id)

    def remove_allbreakpoints(self):
        """!
            This function removes all breakpoints.

            @param None
            @return None
        """
        # Remove all breakpoints.
        self.gateway.entry_point.getBreakpoint().removeAll()

    def load_program(self, binary_path):
        """!
           This function loads an executable file onto current target/CPU.

            @param binary_path : The path of test case binary to load
            @return None
        """
        # Load test case binary.
        self.gateway.entry_point.getMemory().loadProgram(binary_path)

    def run(self):
        """!
            This function issues a synchronous run command to the target.
            This function does not return control to the host application/script
            until the target has been halted due to to hitting a breakpoint,
            hitting the end of a program or timing out.

            @param None
            @return None
        """
        # Run the target.
        self.gateway.entry_point.getTarget().run()

    def get_resets(self):
        """This function queries the target to get the available
           resets.
           Returns ???
        """
        return self.gateway.entry_point.getTarget().getResets()

    def run_asynch(self):
        """!
            This function issues a run command to the target and returns control immediately.
            Control is returned back to the host application/script.

            @param None
            @return None
        """
        # Run the target.
        self.gateway.entry_point.getTarget().runAsynch()

    def restart(self):
        """!
            This function issues a restart command to the target.

            @param None
            @return None
        """
        # Restart the target.
        self.gateway.entry_point.getTarget().restart()

    def reset(self):
        """!
            This function issues a reset command to the target.

            @param None
            @return None
        """
        # Reset the target.
        self.gateway.entry_point.getTarget().reset()

    def halt(self):
        """!
            This function issues a halt command to the target.

            @param None
            @return None
        """
        # Halt the target.
        self.gateway.entry_point.getTarget().halt()

    def is_halted(self):
        """!
            This function checks if a target is halted.

            @param None
            @return None
        """
        # Halt the target.
        #!EDITED HERE to add return statement
        return self.gateway.entry_point.getTarget().isHalted()

    def wait_for_halt(self):
        """!
            This function waits until the target is halted.

            @param None
            @return None
        """
        # Halt the target.
        self.gateway.entry_point.getTarget().waitForHalt()

    def read_global_variable(self, expression):
        """!
            This function Evaluate a C expression or GEL command to
            an integer result.

            @param expression : A string containing a C expression
            @return The result of the expression evaluation
        """
        # Evaluate the given C expression or GEL command
        ret_val = self.gateway.entry_point.getExpression().evaluate(expression)
        # Return the result
        return ret_val

    def get_address(self, symbol):
        """!
            This function gets the address of a given symbol.

            @param symbol : The name of the symbol
            @return The Address of the symbol
        """
        # Read the address of the given symbol.
        ret_val = self.gateway.entry_point.getSymbol().getAddress(symbol)

        # Return the result
        return ret_val

    def symbol_exists(self, symbol, ds=None):
        """!
            This function gets the address of a given symbol.

            @param symbol : The name of the symbol
            @return The Address of the symbol
        """
        if ds is None:
            # Read the address of the given symbol.
            ret_val = self.gateway.entry_point.getSymbol().exists(symbol)
        else:
            ret_val = self.gateway.ds.getSymbol().exists(symbol)

        # Return the result
        return ret_val

    def read_memory(self, page, address, type_size, num_values):
        """!
            This function reads multiple values from the target.
            Convert the char byte code to char string.

            @param page : Memory page.
            @param address : Start address to read from.
            @param type_size : Bit length.
            @param num_values : Number of values to read
            @return The Array of values read from memory
        """
        # Read the address of the given symbol.
        log_buffer = self.gateway.entry_point.getMemory().readData(
            page, address, type_size, num_values)

        # Convert log messages from char byte code to char string.
        tc_log = ""
        for t_ch in log_buffer:
            if chr(t_ch) == "\0":
                break
            tc_log += chr(t_ch)

        # Return the result array
        return tc_log

    def write_memory(self, page, address, value, type_size):
        """!
            This function writes the value to the specified address.

            @param page : Memory page.
            @param address : Memory address to write to.
            @param value : Value to write
            @param type_size : Bit length.
            @return None
        """
        # Write the value to the given address.
        self.gateway.entry_point.getMemory().writeData(
            page, address, value, type_size)

    def begin_cio_logging(self, debug_session_object, filepath):
        """!
            This function begins the CIO logging for the Debug Server Session.

            @param debug_session_object : Debug session object
            @return None
        """
        # Begin CIO logging
        debug_session_object.beginCIOLogging(filepath)

    def end_cio_logging(self, debug_session_object):
        """!
            This    function ends the CIO logging for the Debug Server Session.

            @param debug_session_object : Debug session object
            @return None
        """
        # End CIO logging
        debug_session_object.endCIOLogging()

    #########################################################################
    ######################### DSS Memory APIs ###############################
    #########################################################################
    def dss_memory_fill_block(self, address, page, length, value):
        """!
            This function fills a block of target memory (specified by start
            address, page and length) with a specified value.
            Use this API to call DSS API of Memory class:
            fill(long nAddress, int nPage, int nLength, long nValue)

            @param address: First address in the block
            @param page: Memory Page number (Use Memory.Page enumeration)
            @param length: Number of words to fill
            @param value: Value to be used to fill them memory (32-bit value)
            @return None
        """
        # call DSS API to fill memory.
        self.gateway.entry_point.getMemory().fill(address, page,
                                                  length, value)

    def dss_memory_fill_section(self, section_name, value):
        """!
            This function fills an entire section with specified value.
            Use this API to call DSS API of Memory class:
            fill(java.lang.String sSectionName, long nValue)

            @param section_name: Name of the section to fill
            @param value: Value to be used to fill them memory (32-bit value)
            @return None
        """
        # call DSS API to fill memory.
        self.gateway.entry_point.getMemory().fill(section_name, value)

    def dss_memory_readdata_integer(self, page, address, type_size):
        """!
            Read a single integer value from the target and return the result
            as an unsigned integer. Specify the bit length of the type to read
            in nTypeSize.
            Use this API to call DSS API of Memory class:
            readData(int nPage, long nAddress, int nTypeSize)

            @param page: Memory Page number (Use Memory.Page enumeration)
            @param address: Start address in the block
            @param type_size: Bit length
            @return Value read from Memory
        """
        # call DSS API to read integer data.
        return self.gateway.entry_point.getMemory().readData(page, address,
                                                             type_size)

    def dss_readdata_integer_sign(self, page, address, type_size, sign):
        """!
            Read a single integer value from the target and return the result
            as an sign-extended integer. Specify the bit length of the type
            to read in type_size. Specify type of data signed/unsigned in sign
            arg.
            Use this API to call DSS API of Memory class:
            readData(int nPage, long nAddress, int nTypeSize, boolean bSigned)

            @param page: Memory Page number (Use Memory.Page enumeration)
            @param address: Start address in the block
            @param type_size: Bit length
            @param sign: If true then return value will be a signed integer.
                         If false then return value will be unsigned.
            @return Value read from Memory
        """
        # call DSS API to read integer data.
        return self.gateway.entry_point.getMemory().readData(page, address,
                                                             type_size, sign)

    def dss_readdata_multiple_integer(self, page, address, type_size,
                                      nvalues):
        """!
            Read a multiple integer values from the target and return the
            result as an unsigned integer. Specify the bit length of the type
            to read in nTypeSize.
            Use this API to call DSS API of Memory class:
            readData(int nPage, long nAddress, int nTypeSize, int nNumValues)

            @param page: Memory Page number (Use Memory.Page enumeration)
            @param address: Start address in the block
            @param type_size: Bit length
            @param nvalues: Number of values to read
            @return Array of values read from Memory
        """
        # call DSS API to read multiple integer data.
        return self.gateway.entry_point.getMemory().readData(page, address,
                                                             type_size, nvalues)

    def dss_readmultiple_integer_sign(self, page, address, type_size,
                                      nvalues, sign):
        """!
            Read a multiple integer values from the target and return the
            result as an sing-extended integer. Specify the bit length of the
            type to read in type_size. Specify type of data signed/unsigned in
            sign arg.
            Use this API to call DSS API of Memory class:
            readData(int nPage, long nAddress, int nTypeSize, int nNumValues,
                        boolean bSigned)

            @param page: Memory Page number (Use Memory.Page enumeration)
            @param address: First address in the block
            @param type_size: Bit length
            @param nvalues: number of values to read
            @param sign: If true then return value will be a signed integer.
                         If false then return value will be unsigned.
            @return Array of values read from Memory
        """
        # call DSS API to read multiple integer data.
        return self.gateway.entry_point.getMemory().readData(page, address,
                                                             type_size, nvalues, sign)

    def dss_memory_writedata_integer(self, page, address, value, type_size):
        """!
            Write a single integer to the target. Specify the bit length
            of the type to write in nTypeSize.
            Use this API to call DSS API of Memory class:
            writeData(int nPage, long nAddress, long nValue, int nTypeSize)

            @param page: Memory Page number
            @param address: First address in the block
            @param value: Value to write
            @param type_size: Bit length
            @return None
        """
        # call DSS API to read integer data.
        self.gateway.entry_point.getMemory().writeData(page, address,
                                                       value, type_size)

    def new_dss_memory_verify_program(self, program_path):
        """Verifies if the file mentioned in the output path parameter when configuring the debugger
           is actually loaded onto the memory of the core.

        Args:
            program_path (str): Path of file which has to be verified
        """
        try:
            self.gateway.entry_point.getMemory().verifyProgram(program_path)
        except Exception as e:
            raise AssertionError(
                "Memory verification failed! Either the file has not been loaded into the core, or has been corrupted") from e

    def set_script_timeout(self, timeout):
        """!
            This function sets the timeout value (which specifies the amount of time to
            wait for underlying calls to the DebugServer to return).

            @param timeout : Timeout value in secs
            @return RET_SUCCESS : For Success
            @return ERR_CRITICAL_ERROR : For Failure
        """
        # Get Debugger and set the timeout
        ret_val = RET_SUCCESS
        try:
            # Get Debugger.
            script = self.gateway.jvm.com.ti.ccstudio.scripting.environment.\
                ScriptingEnvironment.instance()

            # Set execution timeout. API takes argument as mSec.
            # Timeout is in Sec, convert it into mSec before passing.
            if timeout is not None:
                script.setScriptTimeout(timeout * 1000)
            else:
                print("Timeout value specified is null\n")
        except Exception as e:
            # if any exception then print error message, shut down gateway
            # server and return DSS error.

            # return failure
            ret_val = ERR_CRITICAL_ERROR
            print(traceback.format_exc())
            sys.stdout.flush()
            raise AssertionError(
                "*ERROR* Error: While getting the Debugger object and setting the timeout value.\n") from e

        # return success
        return ret_val

    def get_script_timeout(self):
        """!
            This function returns the timeout value (which specifies the amount of time to
            wait for underlying calls to the DebugServer to return).

            @param None
            @return Timeout in milliseconds. If the timeout value is infinite,
            then -1 will be returned : For Success
            @return ERR_CRITICAL_ERROR : For Failure
        """
        timeout = ERR_CRITICAL_ERROR
        # Get Debugger and set the timeout
        try:
            # Get Debugger.
            script = self.gateway.jvm.com.ti.ccstudio.scripting.environment.\
                ScriptingEnvironment.instance()

            # Get execution timeout.
            timeout = script.getScriptTimeout()
        except Exception as e:
            # if any exception then print error message, shut down gateway
            # server and return DSS error.
            timeout = ERR_CRITICAL_ERROR
            print(traceback.format_exc())
            sys.stdout.flush()
            raise AssertionError(
                "Error: While getting the Debugger object and " +
                "getting the timeout value.\n") from e
        # return success
        return timeout

    def dss_load_data(self, address, page, filename, length):
        """!
            This function is for loading data in additional formats.

            @param address : First address in the block
            @param page : Memory page. Use one of Memory.Page enumeration
            @param filename : Name of the file that will store the target data
            @param length : Number of items
            @return None
        """
        # Load test data.
        self.gateway.entry_point.getMemory().loadData(int(page), int(address), str(filename),
                                                      int(length))

    def dss_save_data(self, address, page, filename, length, io_format, append):
        """!
            This function is for saving data in additional formats.

            @param page : Memory page. Use one of Memory.Page enumeration
            @param address : First address in the block
            @param filename : Name of the file that will store the target data
            @param length : Number of items
            @param io_format : Format in which memory words will be written to the output file.
                               Use one of Memory.IOFormat enumeration.
            @param append : Pass true to append to an existing file, false to overwrite.
                            Note: Append is not supported for COFF formatted files.
            @return None
        """
        # Load test case binary.
        self.gateway.entry_point.getMemory().saveData(int(page), int(address), str(filename),
                                                      int(length), int(io_format), bool(append))

    def shutdown(self, debug_session_object=None, debugger_object=None):
        """!
            This function terminates the debug session and shutdowns the gateway

            @param dss_execute_obj : Handle to the DSSExecuteTestcase Class object
            @param debug_session_object : Handle to the debug session
            @param debugger_object : Handle to the debugger object
            @return None
        """
        # Get Py4J gateway status
        gateway_status = self.get_gateway_status()

        # If Py4J Gateway is running then terminate it.
        if gateway_status == RET_SUCCESS:
            print("\n**************************************************")
            print("Terminating the debug session and Shutting down gateway.")
            print("**************************************************")
            sys.stdout.flush()
            if debug_session_object is not None:
                self.remove_allbreakpoints()
                self.terminate_debug_session(debug_session_object)
            if debugger_object is not None:
                self.stop_debugger(debugger_object)
            self.end_gateway()

        self.java_pythongateway_process.kill()
        # The below command kills all the StartPythonGateway java processes.
        # kill $(jps | grep StartPythonGateway | awk '{print $1}')
        # jps shows all running java processes


if __name__ == '__main__':
    # Verification of the helpers that need no Java gateway or debug probe.
    # Run with:  python3 dss_interface.py
    import socket as _socket

    # get_port_number: in range, and free at the moment it is returned
    for _ in range(20):
        port = get_port_number()
        assert 50000 <= port < 60000, port
        with _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", port))
    print("[PASS] get_port_number returns free ports in 50000-59999")

    # It skips a busy port: block the whole range in the random choice except one
    held = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    held.bind(("127.0.0.1", 0))
    held.listen()
    busy_port = held.getsockname()[1]
    real_randrange = random.randrange
    choices = iter([busy_port, busy_port, 55555])
    random.randrange = lambda low, high: next(choices)
    try:
        assert get_port_number() == 55555
    finally:
        random.randrange = real_randrange
        held.close()
    print("[PASS] get_port_number skips a port that is in use")

    # It gives up with a clear error instead of looping forever
    held = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    held.bind(("127.0.0.1", 0))
    held.listen()
    always_busy = held.getsockname()[1]
    random.randrange = lambda low, high: always_busy
    try:
        get_port_number()
        raise RuntimeError("expected RuntimeError when no port is free")
    except RuntimeError as err:
        assert "free port" in str(err), err
    finally:
        random.randrange = real_randrange
        held.close()
    print("[PASS] get_port_number raises RuntimeError after 200 attempts instead of looping")

    # execute_subprocess_cmd returns the exit status and the output
    assert execute_subprocess_cmd("echo hello") == (0, "hello")
    status, output = execute_subprocess_cmd("exit 3")
    assert status == 3
    status, output = execute_subprocess_cmd("echo oops 1>&2; exit 1")
    assert status == 1 and "oops" in output
    print("[PASS] execute_subprocess_cmd returns the exit status and the output")

    # The module constants the DSS keywords rely on
    assert (RET_SUCCESS, RET_FAIL, ERR_CRITICAL_ERROR) == (0, 1, 50)
    print("[PASS] the return-code constants are unchanged")

    print("\nAll dss_interface checks passed")
