""" SaleaeInAstra is a library that provides keywords for interacting with Saleae devices in Astra.

    Prerequisites:
        - Saleae device connected to Host Machine.
        - DUT connected to saleae device.

    In Order to use the Keywords in this library, user needs to install the following packages and should be accessed by ASTAR source code.

        -googleapis-common-protos 1.66.0
        -grpcio 1.69.0
        -grpcio-status 1.69.0
        -grpcio-tools 1.69.0
        -saleae 0.12.0
        -protobuf 5.29.3
        -protobuf3 0.2.1
        -logic2-automation 1.0.7

    The following example shows how to use the Keywords in this library.
    Usage:
        ******Run Capture******
        SALEAE.CONFIGURE SALEAE  |  550FCED8C8DA2225  |  /home/sadik/Downloads/Logic-2.4.22-linux-x64.AppImage
        SALEAE.RUN TIMED I2C CAPTURE  |  0  |  1  |  /home/sadik/psdk/Saleae_delete/  |  20

        ******Start Capture******
        SALEAE.CONFIGURE SALEAE  |  550FCED8C8DA2225  |  /home/sadik/Downloads/Logic-2.4.22-linux-x64.AppImage
        SALEAE.START TIMED I2C CAPTURE  |  0  |  1  |  /home/sadik/psdk/Saleae_delete/  |  20
        Do some other activity after statring the capture.(eg:rebooting the board or some other activity)
    """
from saleae import automation
from dataclasses import dataclass
import os
import os.path
from datetime import datetime
from multiprocessing import Process,Queue
import threading
import subprocess,logging
import sys
import re
import traceback
from robot.api.deco import keyword,library
from robot.api.interfaces import ListenerV3
from robot.api import logger

@dataclass
class DevConfig:
    
    pass
@dataclass
class CapConfig:


    pass

@library(listener='SELF')
class SaleaeInAstra(ListenerV3):
    """ SaleaeInAstra is a library that provides keywords for interacting with Saleae devices in Astra.

    Prerequisites:
        - Saleae device connected to Host Machine.
        - DUT connected to saleae device.

    In Order to use the Keywords in this library, user needs to install the following packages and should be accessed by ASTAR source code.

        -googleapis-common-protos 1.66.0
        -grpcio 1.69.0
        -grpcio-status 1.69.0
        -grpcio-tools 1.69.0
        -saleae 0.12.0
        -protobuf 5.29.3
        -protobuf3 0.2.1
        -logic2-automation 1.0.7

    The following example shows how to use the Keywords in this library.
    
    Usage:
        ******Run Capture******
        SALEAE.CONFIGURE SALEAE  |  550FCED8C8DA2225  |  /home/sadik/Downloads/Logic-2.4.22-linux-x64.AppImage
        SALEAE.RUN TIMED I2C CAPTURE  |  0  |  1  |  /home/sadik/psdk/Saleae_delete/  |  20

        ******Start Capture******
        SALEAE.CONFIGURE SALEAE  |  550FCED8C8DA2225  |  /home/sadik/Downloads/Logic-2.4.22-linux-x64.AppImage
        SALEAE.START TIMED I2C CAPTURE  |  0  |  1  |  /home/sadik/psdk/Saleae_delete/  |  20
        Do some other activity after statring the capture.(eg:rebooting the board or some other activity)
    .
    """


    # Disable automatic keyword generation for robot test cases
    ROBOT_AUTO_KEYWORDS = False
    
    def __init__(self):
        
        self._devSerial = None#'550FCED8C8DA2225'
        self._appPath = None# '/home/prudhvi/Downloads/Logic-2.4.22-linux-x64.AppImage'
        self._devPort = None

        self.devConfigObj = DevConfig
        self.capConfigObj = CapConfig

        self.trigType = None
        self.capTime = None
        self.enChnCap : list[int]

    @keyword('CONFIGURE SALEAE')
    def configure_saleae(self, devSerial, devAppPath, devPort = 10430):
        """
        Configures the Saleae device with the provided serial number, application path, and port.

        Args:
            devSerial (str): The serial number of the Saleae device.
            devAppPath (str): The path to the Saleae application.
            devPort (int, optional): The port to connect to the Saleae device. Defaults to 10430.

        Returns:
            int: The status of the configuration.

        Usage:

            CONFIGURE SALEAE | 550FCED8C8DA2225 | /home/prudhvi/Downloads/Logic-2.4.22-linux-x64.AppImage | 10430
        """
        
        self._devSerial = devSerial
        self._appPath = devAppPath
        self._devPort = devPort
        
        #automation.Manager.connect(port=self.devPort)
        #print(f"\t Connection successful..")
        return 0
    
    @keyword('DEVICE CONFIG')
    def device_config(self, chList: list[int], sampleRate: int = 500_000_000):
        """
        Configures the device with the provided list of enabled digital channels and sample rate.

        Args:
            chList (List[int]): The list of enabled digital channels.
            sampleRate (int, optional): The sample rate. Defaults to 500_000_000.

        Returns:
            LogicDeviceConfiguration: The configured device configuration.

        Usage:

            DEVICE CONFIG | 0 | 500_000_000
        """
        
        self.enChnCap = chList
        
        self.devConfigObj = automation.LogicDeviceConfiguration(
            enabled_digital_channels=chList,
            digital_sample_rate=sampleRate,
            digital_threshold_volts=0,
        )
        
        return(self.devConfigObj)
    
    @keyword('CAPTURE CONFIG')
    def capture_config(self, trigType, trigChn, durSec = 5.0, edges=None):
        """
        Configures the capture settings based on the provided parameters.

        Args:
            trigType (str): The type of trigger. Can be 'Manual', 'Timed', or 'Digital'.
            trigChn (int): The trigger channel index.
            durSec (float, optional): The duration of the capture in seconds. Defaults to 5.0.
            edges (str, optional): The type of digital trigger. Can be 'RISING', 'FALING', 'PULSE_HIGH', or 'PULSE_LOW'.

        Returns:
            CaptureConfiguration: The capture configuration object.

        Raises:
            ValueError: If the `trigType` is not one of the expected values.

        """
        
        if isinstance(durSec, int) or isinstance(durSec, float):
            self.capTime = durSec
        
        if trigType == 'Manual':
            self.trigType = automation.ManualCaptureMode()
        elif trigType == 'Timed':
            self.trigType = automation.TimedCaptureMode(duration_seconds=durSec)
        elif trigType == 'Digital':
            
            if edges == 'RISING':
                edges = automation.DigitalTriggerType.RISING
                self.trigType = automation.DigitalTriggerCaptureMode(trigger_channel_index=trigChn, trigger_type=edges)
            elif edges == 'FALING':
                edges = automation.DigitalTriggerType.FALLING
                self.trigType = automation.DigitalTriggerCaptureMode(trigger_channel_index=trigChn, trigger_type=edges)
            elif edges == 'PULSE_HIGH':
                edges = automation.DigitalTriggerType.PULSE_HIGH
                self.trigType = automation.DigitalTriggerCaptureMode(trigger_channel_index=trigChn, trigger_type=edges)
            elif edges == 'PULSE_LOW':
                edges = automation.DigitalTriggerType.PULSE_LOW
                self.trigType = automation.DigitalTriggerCaptureMode(trigger_channel_index=trigChn, trigger_type=edges)
            else:
                print(f"\t Received Unidentified edge")
                exit()
        else:
            print(f"\t Received Unidentified Trigger Type")
            print(f"If Trigger Type is Digital, Edges parameeter is required, don't leave it None")
            exit()
            
        self.capConfigObj = automation.CaptureConfiguration(capture_mode=self.trigType)
        
            
        
        #DigitalCapSettings = automation.DigitalTriggerCaptureMode(trigger_channel_index=trigChnIndex,trigger_type=automation.DigitalTriggerType.FALLING)
        #self.capConfigObj = automation.CaptureConfiguration(capture_mode=DigitalCapSettings)
        logger.error(f'\t ********** capture_configuration with self.capConfig : \t {self.capConfigObj} **********')
        
        return self.capConfigObj
        
    
    @keyword('START CAPTURE')
    def start_capture(self, pathToSave):
        """
        Starts the capture process.

        Args:
            pathToSave (str): The directory path where the captured data will be saved.

        Returns:
            None

        Raises:
            automation.SaleaeError: If an error occurs during the capture process.

        """
        
        try:
            mgr = automation.Manager.launch(application_path=self._appPath, port=self._devPort)
            
            with mgr.start_capture(device_id=self._devSerial, 
                                   capture_configuration=SaleaeInAstra.capture_config(),#self=SaleaeInAstra,trigType='Timed', trigChn= 0, durSec=10, edges= None
                                   device_configuration=SaleaeInAstra.device_config()) as cap: #self=SaleaeInAstra,chList=[0,1],sampleRate= 100_000_000
                
                if isinstance(self.trigType, automation.ManualCaptureMode):
                    cap.stop()
                elif isinstance(self.trigType, automation.TimedCaptureMode):
                    cap.wait()
                
                cap.export_raw_data_binary(directory= pathToSave+'Cap', digital_channels=self.enChnCap)
                cap.export_raw_data_csv(directory= pathToSave ,digital_channels=self.enChnCap)

                cap.save_capture(filepath=pathToSave)
            
            mgr.close()
            
        except automation.SaleaeError as X:
            logger.error(f'************** \t Exception raised {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")

    @keyword('RUN TIMED CAPTURE')
    def _timed_capture(self, capChn: list,duration: float, pathtoSave, samplerate =10_000_000):
        """
        The RUN TIMED CAPTURE Keyword will start a timed capture process and wait for it to complete.

        Note: Cannot be used in combination with START TIMED CAPTURE

        Args:
            capChn (list): A list of digital channels to capture.
            duration (float): The duration of the capture in seconds.
            pathtoSave (str): The directory path where the captured data will be saved.
            samplerate (int, optional): The sample rate of the digital channels. Defaults to 10_000_000.

        Returns:
            int: Returns 0 on success.

        Raises:
            automation.SaleaeError: If an error occurs during the capture process.
        """
        
        try:
            
            mgr = automation.Manager.launch(application_path=self._appPath, port=self._devPort)
            
            devConfig = automation.LogicDeviceConfiguration(enabled_digital_channels=capChn, digital_sample_rate=samplerate,digital_threshold_volts=0,)
            capMode = automation.TimedCaptureMode(duration_seconds=duration)
            capConfig = automation.CaptureConfiguration(capture_mode=capMode)
            
            with mgr.start_capture(device_id=self._devSerial, device_configuration=devConfig, capture_configuration=capConfig) as cap:
                cap.wait()
                cap.export_raw_data_binary(directory=pathtoSave,digital_channels=capChn)
                cap.export_raw_data_csv(directory=pathtoSave, digital_channels=capChn)
                cap.save_capture(filepath=pathtoSave+'/Capture.sal',)
            mgr.close()
            
        except automation.SaleaeError as X:
            mgr.close()
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")
            raise AssertionError(f"************** \t Saleae Error {X} \t **************")
        
        return 0
    
    @keyword('START TIMED CAPTURE')
    def start_timed_capture(self, capChn: list,duration: float, pathtoSave, samplerate =10_000_000):
        """
        The START TIMED CAPTURE Keyword will start a timed capture process and move to the next keyword.
        Note: Cannot be used in combination with RUN TIMED CAPTURE

        Args:
            capChn (list): A list of digital channels to capture.
            duration (float): The duration of the capture in seconds.
            pathtoSave (str): The directory path where the captured data will be saved.
            samplerate (int, optional): The sample rate of the digital channels. Defaults to 10_000_000.

        Returns:
            int: Returns 0 on success.

        Raises:
            automation.SaleaeError: If an error occurs during the capture process.
        
        Usage: 
        
        START TIMED CAPTURE     0   |   115200   |   '/home/prudhvi/Downloads'   |   2.0
        """
        
        try:
            logger.info(f"The path at which the file to be saved is {pathtoSave}")
            logger.info(f"The channels that are being captured are {capChn} ")
            logger.console(f"The channels that are being captured are {capChn} ")
            
            global timed_capture_process
            timed_capture_process =Process(target=self._timed_capture, args=(capChn, duration, pathtoSave, samplerate))
            timed_capture_process.start()

            
        except automation.SaleaeError as X:
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")
            
            if(timed_capture_process.is_alive()):
                logger.info("The timed_capture_process is still alive")
                logger.info("Terminating the timed capture process")
                timed_capture_process.terminate()
                timed_capture_process.kill()

            raise   AssertionError(f"Timed capture process not started*********Error {X} \t**************")
        
        return 0
    
    @keyword('RUN DIGITAL CAPTURE')
    def _digital_capture(self, capChn: list, trigChnInd:int, edge:str, pathtoSave, capTimeAftTrig:float=0, samplerate =10_000_000):
        """
        The RUN DIGITAL CAPTURE keyword starts the capture and waits for it to complete.

        Args:
            capChn (list): A list of digital channels to capture.
            trigChnInd (int): The index of the trigger channel.
            edge (str): The type of edge trigger.
            pathtoSave (str): The directory path where the captured data will be saved.
            capTimeAftTrig (float, optional): The time to capture after the trigger. Defaults to 0.
            samplerate (int, optional): The sample rate of the digital channels. Defaults to 10_000_000.

        Returns:
            int: Returns 0 on success.

        Raises:
            automation.SaleaeError: If an error occurs during the capture process.
        
        """
        
        try:
            
            mgr = automation.Manager.launch(application_path=self._appPath, port=self._devPort)
            
            devConfig = automation.LogicDeviceConfiguration(enabled_digital_channels=capChn, digital_sample_rate=samplerate,digital_threshold_volts=0,)
            
            
                
            if edge == 'RISING':
                edge=automation.DigitalTriggerType.RISING
            elif edge == 'FALING':
                edge=automation.DigitalTriggerType.FALLING
            else:
                logger.error(f'************** \t Saleae Error: Unidentified trigger edge \t **************')
                print(f'************** \t Saleae Error: Unidentified trigger edge \t **************')
                exit()
                            
            capMode = automation.DigitalTriggerCaptureMode(trigger_channel_index=trigChnInd, trigger_type=edge, after_trigger_seconds= capTimeAftTrig)
            capConfig = automation.CaptureConfiguration(capture_mode=capMode)
            
            with mgr.start_capture(device_id=self._devSerial, device_configuration=devConfig, capture_configuration=capConfig) as cap:
                cap.wait()
                cap.export_raw_data_binary(directory=pathtoSave,digital_channels=capChn)
                cap.export_raw_data_csv(directory=pathtoSave, digital_channels=capChn)
                cap.save_capture(filepath=pathtoSave+'/Capture_digital.sal')
            mgr.close()
            
        except automation.SaleaeError as X:
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")
        
        return 0

    @keyword('START DIGITAL CAPTURE')
    def start_digital_capture(self, capChn: list, trigChnInd:int, edge:str, pathtoSave, capTimeAftTrig:float=0, samplerate =10_000_000):
        """
        The START DIGITAL CAPTURE keyword starts a digital capture process and move to the next keyword.

        Args:
            capChn (list): A list of digital channels to capture.
            trigChnInd (int): The index of the trigger channel.
            edge (str): The type of edge trigger.
            pathtoSave (str): The directory path where the captured data will be saved.
            capTimeAftTrig (float, optional): The time to capture after the trigger. Defaults to 0.
            samplerate (int, optional): The sample rate of the digital channels. Defaults to 10_000_000.

        Returns:
            int: Returns 0 on success.

        Raises:
            automation.SaleaeError: If an error occurs during the capture process.

        Usage: 
        
        START DIGITAL CAPTURE     0   |   0   |   RISING   |   '/home/prudhvi/Downloads'   |   5.0  |   10_000_000
        """
        
        try:
            logger.info(f"The path at which the file to be saved is {pathtoSave}")
            logger.info(f"The channels that are being captured are {capChn} and the trigger channel is {trigChnInd}")
            logger.console(f"The channels that are being captured are {capChn} and the trigger channel is {trigChnInd}")
            
            global digital_capture_process
            digital_capture_process =Process(target=self._digital_capture, args=(capChn, trigChnInd, edge, pathtoSave, capTimeAftTrig, samplerate))
            digital_capture_process.start()

        except automation.SaleaeError as X:
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")

            if(digital_capture_process.is_alive()):
                logger.info("The digital_capture_process is still alive")
                logger.info("Terminating the digital capture process")
                digital_capture_process.terminate()
                digital_capture_process.kill()

            raise AssertionError(f"Unable to start the digital capture process ************** \t Error {X} \t **************'")
        
        return 0
    @keyword('RUN TIMED SPI CAPTURE')
    def _spi_capture(self, MOSI:int, MISO:int, CLOCK:int, CS_EN:int, bitsPerTran:int, pathtoSave, duration:float=5.0, samplerate =10_000_000):
        
        """ The RUN TIMED SPI CAPTURE Keyword will run the Timed SPI Capture and wait here till the capture is done.
        Note: Cannot be used in combination with START TIMED SPI CAPTURE

        Args:
            MOSI, MISO, CLOCK, CS/EN SPI Pin config order of parameters.
            pathtoSave (str): Directory Location without '/' at the end. 
            duration (float): Time duration to capture.
            samplerate (int, optional): How many samples you would like to capture per second. Defaults to 10_000_000.
            
            However if the capture is not algined you can reload into Saleae SW and re-config the CHNs and settings like BitsPertransfer, signBit, CPOL and export data again to save.

        Returns:
            0 - on success

        Usage: 
        
        RUN TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   16  |   '/home/prudhvi/Downloads'   |   2.0
        RUN TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   8   |   '/home/prudhvi/Downloads'   |   5.0
        RUN TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   24  |   '/home/prudhvi/Downloads'   |   10.0 |   1_000_000
        RUN TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   32  |   '/home/prudhvi/Downloads'   |   15.0 |   500_000_000
        """
        try:
            logger.info(f"The path at which the file to be saved is {pathtoSave}")
            logger.console(f"The path at which the file to be saved is {pathtoSave}")
            logger.info(f"The channels that are being captured are MOSI:{MOSI}, MISO:{MISO}, CLOCK:{CLOCK} and CS_EN:{CS_EN}")
            logger.console(f"The channels that are being captured are MOSI:{MOSI}, MISO:{MISO}, CLOCK:{CLOCK} and CS_EN:{CS_EN}")

            capChn = [MOSI,MISO,CLOCK,CS_EN]
            
            mgr = automation.Manager.launch(application_path=self._appPath, port=self._devPort)
            
            devConfig = automation.LogicDeviceConfiguration(enabled_digital_channels=capChn, digital_sample_rate=samplerate,digital_threshold_volts=0,)
            capMode = automation.TimedCaptureMode(duration_seconds=duration)
            capConfig = automation.CaptureConfiguration(capture_mode=capMode)
            
            with mgr.start_capture(device_id=self._devSerial, device_configuration=devConfig, capture_configuration=capConfig) as cap:
                
                cap.wait()
                
                mySPIAnalyzer = cap.add_analyzer(name='SPI',label=f'SPI Analyzer', settings={'MOSI':MOSI,'MISO':MISO, 'CLOCK':CLOCK,'Enable':CS_EN,'Bits per Transfer': f'{bitsPerTran} Bits per Transfer'})
                cap.export_data_table(pathtoSave+'/spi_data_table.csv',analyzers=[automation.DataTableExportConfiguration(analyzer=mySPIAnalyzer,radix=automation.RadixType.BINARY)])
                cap.export_raw_data_binary(directory=pathtoSave,digital_channels=capChn)
                cap.export_raw_data_csv(directory=pathtoSave, digital_channels=capChn)
                cap.save_capture(filepath=pathtoSave+'/Capture_spi.sal')
            mgr.close()
            
        except automation.SaleaeError as X:
            mgr.close()
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")
            raise AssertionError(f'************** \t Saleae Error {X} \t **************')
        
        return 0
    @keyword('START TIMED SPI CAPTURE')
    def start_timed_spi_capture(self, MOSI:int, MISO:int, CLOCK:int, CS_EN:int, bitsPerTran:int, pathtoSave, duration:float=5.0, samplerate =10_000_000):
        
        """ The START TIMED SPI CAPTURE keyword will start a timed SPI capture with Salea and move to the next keyword.
        Note: Cannot be used in combination with the RUN TIMED SPI CAPTURE keyword.

        Args:
            MOSI, MISO, CLOCK, CS/EN SPI Pin config order of parameters.
            pathtoSave (str): Directory Location without '/' at the end. 
            duration (float): Time duration to capture.
            samplerate (int, optional): How many samples you would like to capture per second. Defaults to 10_000_000.
            
            However if the capture is not algined you can reload into Saleae SW and re-config the CHNs and settings like BitsPertransfer, signBit, CPOL and export data again to save.

        Returns:
            0 - on success
            
        Usage: 
        
        START TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   16  |   '/home/prudhvi/Downloads'   |   2.0
        START TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   8   |   '/home/prudhvi/Downloads'   |   5.0
        START TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   24  |   '/home/prudhvi/Downloads'   |   10.0 |   1_000_000
        START TIMED SPI CAPTURE     0   |   1   |   2   |   3   |   32  |   '/home/prudhvi/Downloads'   |   15.0 |   500_000_000
        
        """
        try:
            logger.info(f"The path at which the file to be saved is {pathtoSave}")
            logger.console(f"The path at which the file to be saved is {pathtoSave}")
            logger.info(f"The channels that are being captured are MOSI:{MOSI}, MISO:{MISO}, CLOCK:{CLOCK} and CS_EN:{CS_EN}")
            logger.console(f"The channels that are being captured are MOSI:{MOSI}, MISO:{MISO}, CLOCK:{CLOCK} and CS_EN:{CS_EN}")
            
            global spi_capture_process
            spi_capture_process = Process(target=SaleaeInAstra._spi_capture,args=(self,MOSI,MISO,CLOCK,CS_EN,bitsPerTran,pathtoSave,duration,samplerate))
            spi_capture_process.start()
           
            
        except automation.SaleaeError as X:
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")

            if(spi_capture_process.is_alive()):
                logger.info("The spi capture process is still alive")
                logger.info("Terminating the spi capture process")
                spi_capture_process.terminate()
                spi_capture_process.kill()

            raise AssertionError(f'************** \t Saleae Error {X} \t **************')

        return 0
    @keyword('RUN TIMED I2C CAPTURE')
    def _i2c_capture(self, SDA:int, SCL:int, pathtoSave, duration:float=5.0, samplerate =10_000_000):
        
        """The RUN TIMED I2C CAPTURE keyword will start the capture process and wait here until the capture is done.
        Note: Cannot be used in combination with START TIMED I2C CAPTURE

        Args:
            SDA - I2C data channel number
            SCL - I2C clock channel number
            pathtoSave (str): Directory Location without '/' at the end. 
            duration (float): Time duration to capture.
            samplerate (int, optional): How many samples you would like to capture per second. Defaults to 10_000_000.
            
            However if the capture is not algined you can reload into Saleae SW and re-config the CHNs and settings.

        Returns:
            0 - on success
        
        """
        try:
            logger.info(f"The path at which the file to be saved is ::{pathtoSave}")
            logger.info(f"The channels that are being captured are SDA:{SDA} and SCL:{SCL}")
            logger.console(f"The channels that are being captured are SDA:{SDA} and SCL:{SCL}")
            
            capChn = [SDA,SCL]
            
            mgr = automation.Manager.launch(application_path=self._appPath, port=self._devPort)
            
            devConfig = automation.LogicDeviceConfiguration(enabled_digital_channels=capChn, digital_sample_rate=samplerate,digital_threshold_volts=0,)
            capMode = automation.TimedCaptureMode(duration_seconds=duration)
            capConfig = automation.CaptureConfiguration(capture_mode=capMode)
            
            with mgr.start_capture(device_id=self._devSerial, device_configuration=devConfig, capture_configuration=capConfig) as cap:
                
                cap.wait()
                
                myI2CAnalyzer = cap.add_analyzer(name='I2C',label=f'I2C Analyzer', settings={'SDA':SDA,'SCL':SCL})
                logger.info(f"The I2C analyzer has been added to the Saleae device")
                cap.export_data_table(pathtoSave+'/i2c_data_table.csv',analyzers=[automation.DataTableExportConfiguration(analyzer=myI2CAnalyzer,radix=automation.RadixType.BINARY)])
                logger.info(f"The I2C data table has been exported to {pathtoSave}/i2c_data_table.csv")
                cap.export_raw_data_binary(directory=pathtoSave,digital_channels=capChn)
                cap.export_raw_data_csv(directory=pathtoSave, digital_channels=capChn)
                cap.save_capture(filepath=pathtoSave+'/Capture_i2c.sal')
                logger.info(f"The I2C capture has been saved to {pathtoSave}/Capture_i2c.sal")
            mgr.close()
            
        except automation.SaleaeError as X:
            mgr.close()
            print(f"\n{traceback.format_exc()}\n")
            logger.error(f'************** \t Saleae Error {X} \t **************')
            raise AssertionError(f'************** \t Saleae Error {X} \t **************')
        
        return 0
    
    @keyword('START TIMED I2C CAPTURE')
    def start_timed_i2c_capture(self, SDA:int, SCL:int, pathtoSave, duration:float=5.0, samplerate =10_000_000):
        
        """The START TIMED I2C CAPTURE keyword will start the capture process and move to the next keyword present in the test case.
        Note: Cannot be used in combination with RUN TIMED I2C CAPTURE

        Args:
            SDA - I2C data channel number
            SCL - I2C clock channel number
            pathtoSave (str): Directory Location without '/' at the end. 
            duration (float): Time duration to capture.
            samplerate (int, optional): How many samples you would like to capture per second. Defaults to 10_000_000.
            
            However if the capture is not algined you can reload into Saleae SW and re-config the CHNs and settings.

        Returns:
            0 - on success
            
        Usage: 
        
        START TIMED I2C CAPTURE     0   |   1   |   '/home/prudhvi/Downloads'   |   2.0
        START TIMED I2C CAPTURE     2   |   1   |   '/home/prudhvi/Downloads'   |   5.0
        START TIMED I2C CAPTURE     4   |   6   |   '/home/prudhvi/Downloads'   |   10.0 |   1_000_000
        START TIMED I2C CAPTURE     2   |   7   |   '/home/prudhvi/Downloads'   |   15.0 |   500_000_000
        
        """
        try:

            logger.info(f"The path at which the file to be saved is {pathtoSave}")

            logger.info(f"The channels that are being captured are SDA:{SDA} and SCL:{SCL}")
            logger.console(f"The channels that are being captured are SDA:{SDA} and SCL:{SCL}")
            
            global i2c_capture_process
            i2c_capture_process = Process(target=SaleaeInAstra._i2c_capture,args=(self,SDA,SCL,pathtoSave,duration,samplerate))
            i2c_capture_process.start()
            logger.info(f"******The I2C capture process has been started*********")
            logger.console(f"******The I2C capture process has been started*********")
            
        except automation.SaleaeError as X:
            if(i2c_capture_process.is_alive()):
                logger.info("The i2c_capture_process is still alive")
                logger.info("Terminating the i2c capture process")
                i2c_capture_process.terminate()
                i2c_capture_process.kill() 
            print(f"\n{traceback.format_exc()}\n")
            logger.error(f'************** \t Saleae Error {X} \t **************')
            raise AssertionError(f'************** \t Saleae Error {X} \t **************')
        
        return 0
    
    @keyword('RUN TIMED UART CAPTURE')
    def _uart_capture(self, Rx:int, bitRate:int, pathtoSave, duration:float=5.0, samplerate =10_000_000):
        
        """The RUN TIMED UART CAPTURE Keyword will run the Timed UART Capture and wait here till the capture is done.
        Note: Cannot be used with START TIMED UART CAPTURE

        Args:
            Rx: UART Data channel number
            pathtoSave (str): Directory Location without '/' at the end.
            duration (float): Time duration to capture.
            samplerate (int, optional): How many samples you would like to capture per second. Defaults to 10_000_000.
            
            However if the capture is not algined you can reload into Saleae SW and re-config the CHNs and settings.

        Returns:
            0 - on success
        Usage:
            RUN TIMED UART CAPTURE     0   |   115200   |   '/home/prudhvi/Downloads'   |   2.0
            RUN TIMED UART CAPTURE     2   |   9600     |   '/home/prudhvi/Downloads'   |   5.0
            RUN TIMED UART CAPTURE     4   |   38400    |   '/home/prudhvi/Downloads'   |   10.0 |   1_000_000
            RUN TIMED UART CAPTURE     2   |   921600   |   '/home/prudhvi/Downloads'   |   15.0 |   500_000_000
        """
        try:
            capChn = [Rx]
            
            mgr = automation.Manager.launch(application_path=self._appPath, port=self._devPort)
            
            devConfig = automation.LogicDeviceConfiguration(enabled_digital_channels=capChn, digital_sample_rate=samplerate,digital_threshold_volts=0,)
            capMode = automation.TimedCaptureMode(duration_seconds=duration)
            capConfig = automation.CaptureConfiguration(capture_mode=capMode)
            
            with mgr.start_capture(device_id=self._devSerial, device_configuration=devConfig, capture_configuration=capConfig) as cap:
                
                cap.wait()
                
                myUARTAnalyzer = cap.add_analyzer(name='Async Serial',label=f'Uart Analyzer', settings={'Input Channel': Rx,'Bit Rate (Bits/s)': bitRate})
                cap.export_data_table(pathtoSave+'/serial_data_table.csv',analyzers=[automation.DataTableExportConfiguration(analyzer=myUARTAnalyzer,radix=automation.RadixType.BINARY)])
                
                cap.export_raw_data_binary(directory=pathtoSave,digital_channels=capChn)
                cap.export_raw_data_csv(directory=pathtoSave, digital_channels=capChn)
                cap.save_capture(filepath=pathtoSave+'/Capture_serial.sal')
            mgr.close()
            
        except automation.SaleaeError as X:
            mgr.close()
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")
        
        return 0
    
    @keyword('START TIMED UART CAPTURE')
    def start_timed_uart_capture(self, Rx:int, bitRate:int, pathtoSave, duration:float=5.0, samplerate =10_000_000):
        
        """The START TIMED UART CAPTURE Keyword will start the Timed UART Capture.and move to the next keyword.

        Args:
            Rx: UART Data channel number
            pathtoSave (str): Directory Location without '/' at the end.
            duration (float): Time duration to capture.
            samplerate (int, optional): How many samples you would like to capture per second. Defaults to 10_000_000.
            
            However if the capture is not algined you can reload into Saleae SW and re-config the CHNs and settings.

        Returns:
            0 - on success
            
        Usage: 
        
        START TIMED UART CAPTURE     0   |   115200   |   '/home/prudhvi/Downloads'   |   2.0
        START TIMED UART CAPTURE     2   |   9600     |   '/home/prudhvi/Downloads'   |   5.0
        START TIMED UART CAPTURE     4   |   38400    |   '/home/prudhvi/Downloads'   |   10.0 |   1_000_000
        START TIMED UART CAPTURE     2   |   921600   |   '/home/prudhvi/Downloads'   |   15.0 |   500_000_000
        
        """
        try:
            logger.info(f"The channels that are being captured are UART Rx:{Rx}")
            logger.console(f"The channels that are being captured are UART Rx:{Rx}")
            
            global uart_capture_process 
            uart_capture_process = Process(target=SaleaeInAstra._uart_capture,args=(self,Rx,bitRate,pathtoSave,duration,samplerate))
            uart_capture_process.start()
            
        except automation.SaleaeError as X:
            logger.error(f'************** \t Saleae Error {X} \t **************')
            print(f"\n{traceback.format_exc()}\n")
            
            if(uart_capture_process.is_alive()):
                logger.info("The uart capture process is still alive")
                logger.info("Terminating the uart capture process")
                uart_capture_process.terminate()
                uart_capture_process.kill()

            raise   AssertionError("The uart capture process is not alive")
        
        return 0


    


if __name__ == '__main__':
    
    SIA = SaleaeInAstra()
    SIA.configure_saleae('550FCED8C8DA2225', '/home/sadik/Downloads/Logic-2.4.22-linux-x64.AppImage')
    #SIA.device_config([0,1],100000000)
    #SIA.capture_config(trigType='Timed', trigChn=0, durSec=10, edges=None)
    #SIA.start_capture('/home/prudhvi/Downloads/Saleae_delete/')
    #SIA.start_timed_capture(capChn=[0,1,2,3], duration=5, pathtoSave='/home/prudhvi/Downloads/Saleae_delete/Paresh_4')
    #SIA.start_digital_capture(capChn=[0,1,2,3], trigChnInd=1, edge='RISING',pathtoSave='/home/prudhvi/Downloads/Saleae_delete/RISING_1')
    #SIA.start_digital_capture(capChn=[0,1,2,3], trigChnInd=1, edge='FALING',pathtoSave='/home/prudhvi/Downloads/Saleae_delete/FALING_1_capTimeAftTrig_2')
    SIA.start_timed_i2c_capture(0,1,'/home/sadik/psdk/Saleae_delete/',duration=20)
    print("The process has been working in background.")
        
