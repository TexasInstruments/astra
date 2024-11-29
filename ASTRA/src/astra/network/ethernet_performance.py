"""
Iperf is responsible for performing the iperf test both as a server and client
"""

import threading
import traceback
import time
import subprocess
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
                            raise Exception(error_message)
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
        
        if interface_name is None:

            ping_command = "ping  -c "+count+" -s "+packet_size+" "+dut_ip_address

        else:
            ping_command = "ping  -c "+count+" -s "+packet_size+" -I "+interface_name+" "+dut_ip_address

        try:
            print(f"Command built: {ping_command}", flush=True)
            logger.info(f"Command built: {ping_command}")

            uniProc = subprocess.Popen(ping_command,shell=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)

            start_time = time.time()
            ping_output = []
            while True:
                # Check if the process has exceeded the timeout
                if time.time() - start_time > timeout:
                    # print("Timeout reached. Terminating the subprocess.")
                    logger.error("Timeout reached. Terminating the subprocess.")
                    uniProc.kill()
                    uniProc.terminate()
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
            else:
                # print("Ping test completed successfully.")
                logger.info("Ping test completed successfully.")
                # Analyze the last few lines for packet loss
            self._check_for_ping_loss(ping_output)

        except Exception as e:
            print(f"An exception occurred: {e}")
            logger.error(f"An exception occurred: {e}")
            raise AssertionError("An exception error occured")
        
        finally:
            if uniProc.returncode is not None and uniProc.returncode != 0:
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
    # create a object for the DUT interface and use it for the uart communication
    # dut = Dut()
    @keyword('SET DUT FOR IPERF')
    def set_dut_for_iperf(self,object_name:object):
        """

        Args:
            object_name (object): The name of the object of DUT which needs to be passed to the Iperf module

        """
        try:

            self.dut_object = object_name

        except Exception as e:

            print(f"\n{traceback.format_exc()}\n")
            return e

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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e

            
        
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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


    # * ---------PRIVATE METHODS
    @staticmethod
    def _start_server(self,server_count:int):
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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


    @staticmethod
    def _send_iperf_client_cmd(self,client_command:str,expected_string:str,client_cmd_count:int):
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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


    @keyword('START IPERF SERVER')
    def start_iperf_server(self,count:int):
        """Method to start the iperf server in the TEE (Host Machine)

        Args:
            count (int): count of how many times we need to start the server

        """
        try:
            print("Starting the iperf server on Host Machine.....")
            print("The count for iperf server is ==>",count)
            # global server_thread
            # server_thread = threading.Thread(target=Iperf._start_server,args=(self,count,))
            # server_thread.start()
            global server_process
            server_process = Process(target=Iperf._start_server,args=(self,count))
            server_process.start()

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


         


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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e
        
        finally:
            if(server_process.is_alive()):
                logger.info("The server process is still alive")
                logger.info("Terminating the Iperf server Process")
            #Kill the iperf server process since client operation is finished or aborted
                server_process.terminate()
                server_process.kill()

    
    @keyword('JOIN SERVER THREAD')
    def join_thread(self):
        """This method is used to join the thread of the server start 

        Raises:
            e: exception when issue with join thread


        """
        try:
            # server_thread.join()
            print("server thread on the host machine has been finished")

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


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
        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e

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

        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


    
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
                    server_thread = threading.Thread(target=Iperf._start_server,args=(self,count,))
                    
    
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
        
        except Exception as e:
            print(f"\n{traceback.format_exc()}\n")
            raise e


if __name__ == '__main__':

    # server = Iperf()

    # server.run_iperf_server(2)

    # client = Iperf()

    # client.run_iperf_client(20,"172.24.227.223")


    ping_test = Ping()
    ping_test.ping_dut("192.168.1.26","enx207bd24668d2","1000","5")
    # ping_test.ping_dut_with_interface("enx207bd24668d2","192.168.1.26","1000","20")
    # iperf_test = Iperf()

    # iperf_test.dut.connect_to_uart_port("/dev/ttyUSB0")

    # # iperf_test.send_command_and_verify('\x03',"am64xx-evm",20)

    # # iperf_test.test_iperf("am64xx-evm","server","10.24.68.136","172.24.227.223",10)

    # time.sleep(10)

    # # iperf_test.test_iperf("am64xx-evm","client","10.24.68.136","172.24.227.223",10)

    # iperf_test.start_iperf_server(5)

    # iperf_test.send_iperf_client_command("iperf3 -c 10.24.68.136","Connecting to host 10.24.68.136",5)

    # iperf_test.join_thread()






