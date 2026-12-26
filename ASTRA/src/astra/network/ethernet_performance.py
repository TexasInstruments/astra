"""
Iperf is responsible for performing the iperf test both as a server and client
"""

import threading
import traceback
import time
import subprocess
import sys
from multiprocessing import Process
import re

from robot.api.deco import keyword,library
from robot.api.interfaces import ListenerV3
from robot.api import logger
from astra.network import iperf3



@library(listener='SELF')
class Ping(ListenerV3):

    """Ping is a  class which has methods to test the Ping for any ethernet peripheral.
    It runs on the Ping subprocess and the UART interface with the DUT.
    Make sure IPerf3 is installed in both the Host machine and the DUT machine.

    keywords:
                PING DUT
                PING DUT 

    Example: to run the iperf server on Host TEE and client on DUT



    """

    def _check_for_ping_loss(self,output):
        """This methos will check for the loss percentage in the ping process

        Args:
            output (_type_): The output log from the ping command subprocess

        Raises:
            Exception: _description_
        """
        for line in output:
                if "packet loss" in line:
                    # Extract packet loss percentage using regex
                    match = re.search(r"(\d+)% packet loss", line)
                    if match:
                        packet_loss = int(match.group(1))
                        if packet_loss > 0:
                            error_message = f"Packet loss detected: {packet_loss}%"
                            print(error_message)
                            logger.error(error_message)
                            raise AssertionError(error_message)
                        else:
                            print("No packet loss has been occured\n")
                            logger.info("No Packet loss has been detected\n")
                    break  # Stop checking after finding the packet loss line
            
    @keyword('PING DUT')
    def ping_dut(self,dut_ip_address:str,interface_name:str = None,packet_size:str = "256", count:str = "10",timeout:float = 60):
        """      
        Usage: 
        
        Just a subprocess in waiting mode till the process completes.
        Give the IP address along with ping packet size and ping count.
        
        PING.PING DUT | ${DUT_IP_ADDRESS} | ${PACKET_SIZE}  |   ${PING_COUNT}   |   ${TIMEOUT}

        Args:
            dut_ip_address (str): ipa ddress of the device port to test the ping.
            interface_name (str, optional): Ethernet interface name from which we need to perform the ping to device . Defaults to None.
            packet_size (str, optional): Size of the ping packets. Defaults to "256".
            count (str, optional): Count for the ping packets. Defaults to "10".
            timeout (float, optional): Timeout for the whole ping command execution. Defaults to 60.

        Raises:
            AssertionError: _description_

        Returns:
            _type_: null
        """
        
        if sys.platform == 'win32':
            # Windows ping: -n count, -l packet size, -S source address
            # (interface_name is the local IP address to ping from)
            if interface_name is None:
                ping_command = "ping -n "+count+" -l "+packet_size+" "+dut_ip_address
            else:
                ping_command = "ping -n "+count+" -l "+packet_size+" -S "+interface_name+" "+dut_ip_address
        elif interface_name is None:

            ping_command = "ping  -c "+count+" -s "+packet_size+" "+dut_ip_address

        else:
            ping_command = "ping  -c "+count+" -s "+packet_size+" -I "+interface_name+" "+dut_ip_address

        uniProc = None
        try:
            print(f"Command built: {ping_command}", flush=True)
            logger.info(f"Command built: {ping_command}")

            uniProc = subprocess.Popen(ping_command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

            start_time = time.time()
            ping_output = []
            while True:
                # Check if the process has exceeded the timeout
                if time.time() - start_time > timeout:
                    logger.error("Timeout reached. Terminating the subprocess.")
                    uniProc.terminate()
                    uniProc.kill()
                    break
                
                
                line = uniProc.stdout.readline()
                if not line:  
                    break
                
                # print(line.strip(), flush=True)
                logger.console(line.strip())
                logger.info(line.strip())
                ping_output.append(line.strip())  

            uniProc.wait()  

            # Check the return code
            if uniProc.returncode != 0:
                error_message = uniProc.stderr.read().strip()
                print(f"Error: {error_message}")
                logger.error(f"Error: {error_message}")
                raise AssertionError(
                    f"Ping to {dut_ip_address} failed with return code "
                    f"{uniProc.returncode}: {error_message}")
            else:
                # print("Ping test completed successfully.")
                logger.info("Ping test completed successfully.")
                # Analyze the last few lines for packet loss
            self._check_for_ping_loss(ping_output)

        except AssertionError:
            raise
        except Exception as e:
            print(f"An exception occurred: {e}")
            logger.error(f"An exception occurred: {e}")
            raise AssertionError(f"An exception error occured: {e}") from e
        
        finally:
            if uniProc is not None and uniProc.returncode is not None and uniProc.returncode != 0:
                print(f"Subprocess failed with return code {uniProc.returncode}.")
                logger.error(f"Subprocess failed with return code {uniProc.returncode}.")
            else:
                print("Ping Command has been successfully executed with no errors")
                logger.info("Ping test completed successfully.")


@library(listener='SELF')
class Iperf(ListenerV3):

    """Iperf is a  class which has methods to test the iperf for any ethernet peripheral.
    It runs on the iperf3 python library and the UART interface with the DUT.
    Make sure IPerf3 is installed in both the Host machine and the DUT machine.

    keywords:
            RUN_IPERF_SERVER
            RUN_IPERF_CLIENT
            START IPERF SERVER
            SEND IPERF CLIENT COMMAND
            JOIN SERVER THREAD
            START IPERF SERVER ON DUT
            RUN IPERF CLIENT ON HOST DEVICE
            TERMINATE SERVER PROCESS ON TEE

    Example: to run the iperf server on Host TEE and client on DUT
            IPERF.START IPERF SERVER    5
            IPERF.SEND IPERF CLIENT COMMAND    ${IPERF_CLIENT_COMMAND_CPSW}    ${EXPECTED_STRING_CPSW}    5
            IPERF.JOIN SERVER THREAD



    """
    def __init__(self):
        super().__init__()
        self.dut_object = None
        self._server_process = None

    @keyword('SET DUT FOR IPERF')
    def set_dut_for_iperf(self, object_name: object):
        """
        Args:
            object_name (object): The name of the DUT object to use for UART communication
        """
        self.dut_object = object_name

    @keyword('RUN_IPERF_SERVER')
    def run_iperf_server(self):
        """
            This method runs the Iperf server on the Host machione with help of Iperf library

        """
        try:
            server = iperf3.Server()
            print('Running server: {0}:{1}'.format(server.bind_address, server.port))

            result = server.run()
            if result.error:
                print(result.error)
            else:
            
                print('')
                print('Test results from {0}:{1}'.format(result.remote_host,
                                                         result.remote_port))
                print('  started at         {0}'.format(result.time))
                print('  bytes received     {0}'.format(result.received_bytes))
                print('Average transmitted received in all sorts of networky formats:')
                print('Received network packets parameters')
                print('  bits per second      (bps)   {0}'.format(result.received_bps))
                print('  Kilobits per second  (kbps)  {0}'.format(result.received_kbps))
                print('  Megabits per second  (Mbps)  {0}'.format(result.received_Mbps))
                print('  KiloBytes per second (kB/s)  {0}'.format(result.received_kB_s))
                print('  MegaBytes per second (MB/s)  {0}'.format(result.received_MB_s))
                print('')

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    @keyword('RUN_IPERF_CLIENT')
    def run_iperf_client(self,host_ip_address:str):
        """This method runs the Iperf Client on the Host machione with help of Iperf library

        Args:
            
            host_ip_address (str): Ip address of the Iperf server device
        """

        try:
            client = iperf3.Client()
            client.duration = 10 #can change this value to how may samples of data need to sent
            client.server_hostname = host_ip_address
            client.port = 5201

            print('Connecting to {0}:{1}'.format(client.server_hostname, client.port))

            result = client.run()

            if result.error:
                print(result.error)
            else:
                print('')
                print('Test completed:')
                print('  started at         {0}'.format(result.time))
                print('  bytes transmitted  {0}'.format(result.sent_bytes))
                print('  retransmits        {0}'.format(result.retransmits))
                print('  avg cpu load       {0}%\n'.format(result.local_cpu_total))

                print('Average transmitted data in all sorts of networky formats:')
                print('Transmitted network packets parameters')
                print('  bits per second      (bps)   {0}'.format(result.sent_bps))
                print('  Kilobits per second  (kbps)  {0}'.format(result.sent_kbps))
                print('  Megabits per second  (Mbps)  {0}'.format(result.sent_Mbps))
                print('  KiloBytes per second (kB/s)  {0}'.format(result.sent_kB_s))
                print('  MegaBytes per second (MB/s)  {0}'.format(result.sent_MB_s))

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    # * ---------PRIVATE METHODS
    def _start_server(self, server_count: int):
        """This method is to start the server on the Host machine

        Args:
            server_count (int): count of how many times the server needs to run 

        Raises:
            e: exception when 
        """
        try:
            while server_count:
                self.run_iperf_server()
                server_count = server_count-1

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    def _send_iperf_client_cmd(self, client_command: str, expected_string: str, client_cmd_count: int):
        """_summary_

        Args:
            client_command (str): command string to start the iperf client on the dut machine
            expected_string (str): expectd string after starting iperf client
            client_cmd_count (int): count of how many times the client command should be sent 

        Raises:
            e: raises exception when sending client command is failed
        """
        try:
            while client_cmd_count:
                self.dut_object.send_command_and_verify(client_command,expected_string,10)
                print(expected_string)
                self.dut_object.expect_string_at_uart_port("iperf Done",20)
                client_cmd_count = client_cmd_count-1

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    @keyword('START IPERF SERVER')
    def start_iperf_server(self, count: int):
        """Method to start the iperf server in the TEE (Host Machine)

        Args:
            count (int): count of how many times we need to start the server
        """
        try:
            print("Starting the iperf server on Host Machine.....")
            print("The count for iperf server is ==>", count)
            self._server_process = Process(target=self._start_server, args=(count,))
            self._server_process.start()

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise


         


    @keyword('JOIN SERVER THREAD')
    def join_thread(self):
        """Wait for the iperf server started by START IPERF SERVER to finish.

        Returns immediately when no server was started or it has already ended.

        Usage:
            IPERF.JOIN SERVER THREAD
        """
        if self._server_process is not None:
            self._server_process.join()
            logger.info("The iperf server process on the host machine has finished")

    @keyword('SEND IPERF CLIENT COMMAND')
    def send_iperf_client_command(self,iperf_client_command:str,expected_string:str,count:int):
        """Method to send the iperf command to the TEE device to start as  a iperf client

        Args:
            iperf_client_command (str): command to start the dut as an iperf client
            expected_string (str): expected string after sedning the command
            count (int): count of how many times we need to send the command
        """
        try:
            print("The iperf client command sent to DUT is << "+iperf_client_command+" >>")
            print("The expected string from the sent command is << "+expected_string+" >>")
            print("The count for iperf server is ==>",count)
            while count:
            
                self.dut_object.send_command_and_verify(iperf_client_command,expected_string,10)
                self.dut_object.expect_string_at_uart_port("iperf Done",20)
                count = count-1

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

        finally:
            if self._server_process is not None and self._server_process.is_alive():
                logger.info("Terminating the Iperf server process")
                self._server_process.terminate()
                self._server_process.join(timeout=5)
                if self._server_process.is_alive():
                    self._server_process.kill()


    @keyword('START IPERF SERVER ON DUT')
    def start_iperf_server_on_dut(self,server_command:str,expected_string:str,timeout:int):
        """Method to start the iperf server on the DUT

        Args:
            server_command (str): command to start the iperf server on DUT
            expected_string (str): expectdd string after the server command
            timeout (int): timeout 
        """
        try:
            print("The iperf server command sent to DUT is << "+server_command+" >>")
            print("The expected string from the sent command is << "+expected_string+" >>")
            self.dut_object.send_command_and_verify(server_command,expected_string,timeout)

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise


    @keyword('RUN IPERF CLIENT ON HOST DEVICE')
    def run_iperf_client_on_host_device(self,dut_ip_address:str,count:int):
        """Method to run the iperf client on the TEE device(HOST device)

        Args:
            dut_ip_address (str): IP address of the DUT port which is acting as the server
            count (int): count of how many times we need to run the client
        """
        try:
            logger.info("The dut ip address is << "+dut_ip_address+" >>")
            while count:
                self.run_iperf_client(dut_ip_address)
                count = count-1
        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise

    @keyword('TERMINATE SERVER PROCESS ON TEE')
    def terminate_server_process_on_tee(self,terminate_command:str,expected_string:str,timeout:int):
        """_summary_

        Args:
            terminate_command (str): command to terminate or kill a process
            expected_string (str): expected string after termintaing the process
            timeout (int): timeout for the operation
        """
        try:
            logger.info("The command to terminate server process on DUT is << "+terminate_command+" >>")
            self.dut_object.send_command_and_verify(terminate_command,expected_string,timeout)

        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise


    
    @keyword('TEST_IPERF')
    def test_iperf(self,dut_name:str,mode:str,tee_ip_address:str,dut_ip_address:str,count:int):
        """Use this keyworf if you intend to do the whole iperf process with a single keyword

        Args:
            dut_name (str): _description_
            mode (str): _description_
            tee_ip_address (str): _description_
            dut_ip_address (str): _description_
            count (int): _description_
        """
        try:
            status:str = "iperf_fail"
            match mode:

                case "server":

                    iperf_client_command = "iperf3 -c "+tee_ip_address
                    print("sent command to DUT is "+iperf_client_command)
                    expected_string = "Connecting to host "+tee_ip_address
                    server_thread = threading.Thread(target=self._start_server, args=(count,))
                    
    
                    server_thread.start()
    
                    while count:

                        self.dut_object.send_command_and_verify(iperf_client_command,expected_string,10)
                        self.dut_object.expect_string_at_uart_port("iperf Done",20)
                        count = count-1
                    server_thread.join()
                    status = "iperf_success"
                    
                case "client":
                    
                    server_command = "iperf3 -s"
                    expected_string = "Server listening on"
                    kill_process_command = "\x03"
                    self.dut_object.send_command_and_verify(server_command,expected_string,10)
                    while count:
                        self.run_iperf_client(dut_ip_address)
                        count = count-1
                    self.dut_object.send_command_and_verify(kill_process_command,dut_name,20)
                    status = "iperf_success"

            return status    
        
        except Exception:
            print(f"\n{traceback.format_exc()}\n")
            raise






if __name__ == '__main__':
    # Verification of every Ping and Iperf keyword. A fake DUT replaces the
    # UART connection and iperf3.Server/Client are replaced by stand-ins, so
    # no hardware or iperf3 library is needed. PING DUT uses the loopback
    # address with the host's ping command.
    # Run with:  python3 ethernet_performance.py
    import shutil
    from types import SimpleNamespace

    class FakeDut:
        """Records commands, like Dut over UART."""

        def __init__(self) -> None:
            self.commands = []

        def send_command_and_verify(self, command, check_string=None, timeout=None):
            self.commands.append(("send", command, check_string, timeout))

        def expect_string_at_uart_port(self, expected_string, timeout=None):
            self.commands.append(("expect", expected_string, timeout))

    # ---- Ping ----
    ping = Ping()
    if shutil.which("ping"):
        ping.ping_dut("127.0.0.1", None, "32", "2", 15)
        print("[PASS] PING DUT passes for a reachable address")
        ping.ping_dut("127.0.0.1", "lo", "32", "2", 15)
        print("[PASS] PING DUT accepts an interface name")
        try:
            ping.ping_dut("192.0.2.1", None, "32", "1", 4)
            raise RuntimeError("expected AssertionError for an unreachable address")
        except AssertionError as err:
            assert "failed" in str(err) or "exception" in str(err), err
            print("[PASS] PING DUT fails for an unreachable address")
    else:
        print("[SKIP] PING DUT checks (ping command not installed)")
    # Command line per platform, with the process start replaced
    import subprocess as _subprocess
    import sys as _sys
    built = []

    class _FakeProc:
        returncode = 0
        stdout = iter(["2 packets transmitted, 2 received, 0% packet loss\n"])
        stderr = iter([])

        def poll(self):
            return 0

        def wait(self, *a, **k):
            return 0

        def communicate(self, *a, **k):
            return ("", "")

        def kill(self):
            pass

    _real_popen, _real_platform = _subprocess.Popen, _sys.platform
    try:
        _subprocess.Popen = lambda cmd, *a, **k: (built.append(cmd), _FakeProc())[1]
        for platform, expected in (
                ("win32", ["ping -n 3 -l 64 192.0.2.5", "ping -n 3 -l 64 -S 192.0.2.9 192.0.2.5"]),
                ("linux", ["ping  -c 3 -s 64 192.0.2.5", "ping  -c 3 -s 64 -I eth0 192.0.2.5"])):
            _sys.platform = platform
            built.clear()
            for iface in (None, "192.0.2.9" if platform == "win32" else "eth0"):
                try:
                    Ping().ping_dut("192.0.2.5", iface, "64", "3", 5)
                except Exception:
                    pass   # only the command line matters here
            assert built[:2] == expected, (platform, built)
            print(f"[PASS] PING DUT builds the {platform} command line")
    finally:
        _subprocess.Popen, _sys.platform = _real_popen, _real_platform
    ping._check_for_ping_loss(["2 packets transmitted, 2 received, 0% packet loss"])
    print("[PASS] 0% packet loss is accepted")
    try:
        ping._check_for_ping_loss(["2 packets transmitted, 1 received, 50% packet loss"])
        raise RuntimeError("expected AssertionError for packet loss")
    except AssertionError as err:
        assert "50%" in str(err), err
        print("[PASS] packet loss raises AssertionError")

    # ---- Iperf ----
    iperf = Iperf()
    assert iperf.dut_object is None and iperf._server_process is None
    print("[PASS] a new Iperf has no DUT and no server process")
    dut = FakeDut()
    assert iperf.set_dut_for_iperf(dut) is None and iperf.dut_object is dut
    print("[PASS] SET DUT FOR IPERF stores the DUT object")

    # Keywords that talk to the DUT
    iperf.start_iperf_server_on_dut("iperf3 -s", "Server listening on", 10)
    assert dut.commands[-1] == ("send", "iperf3 -s", "Server listening on", 10)
    print("[PASS] START IPERF SERVER ON DUT sends the server command")
    iperf.terminate_server_process_on_tee("\x03", "root@", 20)
    assert dut.commands[-1] == ("send", "\x03", "root@", 20)
    print("[PASS] TERMINATE SERVER PROCESS ON TEE sends the terminate command")

    # Keywords that use the host iperf3 library, with stand-ins
    class StubServer:
        bind_address, port = "0.0.0.0", 5201

        def run(self):
            return SimpleNamespace(error=None, remote_host="192.0.2.9", remote_port=1,
                                   time="now", received_bytes=1, received_bps=1,
                                   received_kbps=1, received_Mbps=1, received_kB_s=1,
                                   received_MB_s=1)

    class StubClient:
        duration = server_hostname = port = None

        def run(self):
            return SimpleNamespace(error=None, time="now", sent_bytes=1, retransmits=0,
                                   local_cpu_total=1.0, sent_bps=1, sent_kbps=1,
                                   sent_Mbps=1, sent_kB_s=1, sent_MB_s=1)

    real_server, real_client = iperf3.Server, iperf3.Client
    iperf3.Server, iperf3.Client = StubServer, StubClient
    try:
        iperf.run_iperf_server()
        print("[PASS] RUN_IPERF_SERVER runs the server")
        iperf.run_iperf_client("192.0.2.9")
        print("[PASS] RUN_IPERF_CLIENT runs the client")
        calls = []
        iperf.run_iperf_client = lambda address: calls.append(address)
        iperf.run_iperf_client_on_host_device("192.0.2.9", 3)
        assert calls == ["192.0.2.9"] * 3
        print("[PASS] RUN IPERF CLIENT ON HOST DEVICE runs the client the requested number of times")
        del iperf.run_iperf_client
    finally:
        iperf3.Server, iperf3.Client = real_server, real_client

    # START IPERF SERVER / JOIN SERVER THREAD / cleanup in SEND IPERF CLIENT COMMAND
    iperf.join_thread()
    print("[PASS] JOIN SERVER THREAD returns when no server was started")
    dut.commands.clear()
    iperf.send_iperf_client_command("iperf3 -c 192.0.2.9", "Connecting to host", 2)
    assert dut.commands == [("send", "iperf3 -c 192.0.2.9", "Connecting to host", 10),
                            ("expect", "iperf Done", 20)] * 2, dut.commands
    print("[PASS] SEND IPERF CLIENT COMMAND works when no server was started")

    sleeper = Iperf()
    sleeper.set_dut_for_iperf(FakeDut())
    sleeper._server_process = Process(target=time.sleep, args=(60,))
    sleeper._server_process.start()
    assert sleeper._server_process.is_alive()
    print("[PASS] a host server process can be tracked on the object")
    other = Iperf()
    assert other._server_process is None
    print("[PASS] a second Iperf object does not share the server process")
    sleeper.send_iperf_client_command("iperf3 -c 192.0.2.9", "Connecting to host", 1)
    assert not sleeper._server_process.is_alive()
    print("[PASS] SEND IPERF CLIENT COMMAND terminates the server process afterwards")

    quick = Iperf()
    quick._server_process = Process(target=time.sleep, args=(0.5,))
    quick._server_process.start()
    quick.join_thread()
    assert not quick._server_process.is_alive()
    print("[PASS] JOIN SERVER THREAD waits for the server process to finish")

    # START IPERF SERVER itself: runs the object's own _start_server in a process
    started = Iperf()
    started.start_iperf_server(0)  # a count of 0 makes the server loop end at once
    started.join_thread()
    assert started._server_process is not None and not started._server_process.is_alive()
    assert started._server_process.exitcode == 0, started._server_process.exitcode
    print("[PASS] START IPERF SERVER starts the host server process and it ends cleanly")

    # TEST_IPERF in both modes, with the host side stubbed out
    class StubbedIperf(Iperf):
        """Iperf with the host-side iperf3 calls replaced."""

        def __init__(self) -> None:
            super().__init__()
            self.client_runs = []
            self.server_runs = 0

        def run_iperf_server(self):
            self.server_runs += 1

        def run_iperf_client(self, host_ip_address):
            self.client_runs.append(host_ip_address)

    stubbed = StubbedIperf()
    stubbed.set_dut_for_iperf(FakeDut())
    assert stubbed.test_iperf("am64xx-evm", "server", "192.0.2.1", "192.0.2.9", 2) == "iperf_success"
    assert stubbed.dut_object.commands[0] == ("send", "iperf3 -c 192.0.2.1", "Connecting to host 192.0.2.1", 10)
    print("[PASS] TEST_IPERF in server mode drives the DUT client")
    assert stubbed.test_iperf("am64xx-evm", "client", "192.0.2.1", "192.0.2.9", 2) == "iperf_success"
    assert stubbed.client_runs == ["192.0.2.9"] * 2
    print("[PASS] TEST_IPERF in client mode drives the host client")
    assert stubbed.test_iperf("am64xx-evm", "other", "192.0.2.1", "192.0.2.9", 1) == "iperf_fail"
    print("[PASS] TEST_IPERF reports iperf_fail for an unknown mode")

    print("\nAll Ping and Iperf checks passed")
