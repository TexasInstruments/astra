#from subprocess import Popen, PIPE

from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3

import subprocess

@library('SELF')
class uartUniflashCFG(ListenerV3):
    
    
    def __init__(self) -> None:
        pass
    
    @keyword('WITH_CFG')
    def uart_uniflash_cfg(self, uniflashfile, cfgfile):
        
        """
        Usage: 
        
        Just a subprocess in waiting mode till the process completes.
        Give a path of the Uniflash from the SDK installed and also the configuration file to flash.
        
        Uniflash.WITH_CFG | ${UNIFLASH_PYTHON_SCRIPT_PATH} | ${RTOS_CFG_FILE_PATH}

        

        Returns:
            _type_: _description_
        """
        
        
        cmdline = "python "+uniflashfile+" --cfg " +cfgfile+ " -p /dev/ttyUSB0"
        
        #cmdline = "pwd"
        #/usr/local/lib/python3.10/dist-packages/astra/uart/uart_uniflash.py
        
        
        try:
            
            print(f"Command built: \t  {cmdline}")
            uniProc = subprocess.Popen(cmdline, shell=True)
            error, output = uniProc.communicate()
        
        except TimeoutError:
            
            if(uniProc.returncode!=0):
                uniProc.kill()
                uniProc.terminate()
                
        finally:
            
            if(uniProc.returncode!=0 or error != None or output != None):
                print(f"Uniflash Child process successful return code should be 0. Received {uniProc.returncode}")
                print(f"[uniflash child process Error]:\t {error} \n[uniflash child process Output]:\t {output}")
            else:
                print(f"[info] Uniflash Flashing ran successfully....\t")
        
        return 0
        
        
        
if __name__ == '__main__':
        
        uuc = uartUniflashCFG()
        
        uuc.uart_uniflash_cfg('/home/prudhvi/ti/mcu_plus_sdk_am64x_10_00_00_20/tools/boot/sbl_prebuilt/am64x-evm/default_sbl_ospi.cfg')