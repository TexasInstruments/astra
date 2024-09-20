import subprocess
import time
import tarfile
import os
import shutil
from pathlib import Path


from robot.api import logger



class TIDL_IMPORT(object):
    
    def __init__(self) -> None:
        
        # Release tar.gz artifacts Paths
        self.c7x_base_path = None
        self.firmware_base_path = None
        self.tidl_lib_base_path = None
        
        # Reading the Config file params to dict.
        self.json_config_data ={}
        
        #.out files paths for x86 and Target.
        self.pc_dsp_dot_out = None
        self.target_dsp_dot_out = None
        
        return None
    
    def tidl_import_func(self, dotoutpath:str, modelconfigpath:str):
        
        importcmd = [dotoutpath, modelconfigpath]
        
        #cwd = self.base_path+'/ti_dl/utils/tidlModelImport'
        
        resultLog = None
        
        with open('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/tidl_import_avg_pool_ip.txt', 'w',encoding='UTF-8') as log:
            
            #importproc = subprocess.Popen(importcmd, shell=False, stderr=log, stdout=log)
            time.sleep(3)
            importproc = subprocess.Popen(importcmd, shell=False, stderr=log, stdout=log)
            
            print(f"process ID: \t {importproc.pid}")
            print(importproc.communicate())
            if(importproc.poll()!=0):
                print("Killing process")
                print(importproc.kill())
            else:
                print(f" Return code: \t {importproc.returncode}")
            
        with open('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/tidl_import_avg_pool_ip.txt', 'r',encoding='UTF-8') as log:
            print("\n Inside file read")
            resultLog = log.read()
        
        error = importproc.poll()
        print(error)
        
        if error:
            return -1
        logger.info(str(resultLog))
        
        print(resultLog)
        return 0
    
    
    def set_c7x_base_path(self, path:str):
        
        if os.path.isabs(path) and os.path.exists(path):
            
            if path.endswith('/'):
                self.c7x_base_path = path
            else:
                self.c7x_base_path = path+'/'
            
            print(f"\nThe C7X base path is set to ==>\t {self.c7x_base_path}\n")
            return 0
        else:
            raise Exception(f"Given path:{path} isn't absolute or doesn't exist. Check and provide proper path")
            
    
    
    def set_firmware_base_path(self,path:str):
        
        if os.path.isabs(path) and os.path.exists(path):
            
            if path.endswith('/'):
                self.firmware_base_path = path
            else:
                self.firmware_base_path = path+'/'
                
            print(f"\nThe C7X base path is set to ==>\t {self.firmware_base_path}\n")
            return 0
        else:
            raise Exception(f"Given path:{path} isn't absolute or doesn't exist. Check and provide proper path")
            

    def set_tidllib_base_path(self, path:str):
        
        if os.path.isabs(path) and os.path.exists(path):
            
            if path.endswith('/'):
                self.tidl_lib_base_path = path
            else:
                self.tidl_lib_base_path = path+'/'
            
            print(f"\nThe C7X base path is set to ==>\t {self.tidl_lib_base_path}\n")
            return 0
        else:
            raise Exception(f"Given path:{path} isn't absolute or doesn't exist. Check and provide proper path")

    
    def untar_file(self, path:str, destpath:str):
        
        
        print(f"\n Here is the tarfile :\t {path}   and extracting to: \t {destpath}\n")
        
        
        if str(destpath).endswith('/'):
            destpath = str(destpath)
        else:
            destpath = str(destpath)+'/'
            
        
        try:
            if tarfile.is_tarfile(path) and os.path.exists(path):
                
                with tarfile.open(path,'r:*') as tf:
                    untarFolderName=tf.getnames()[0]
                                
                    if os.path.exists(destpath+untarFolderName):
                        shutil.rmtree(destpath+untarFolderName)
                        tf.extractall(path=destpath)
                    else:
                        tf.extractall(path=destpath)
                            
        except (Exception, PermissionError, FileNotFoundError, OSError) as TRE:
            print(TRE," while extracting the tar")
            raise Exception("Exception while extracting the tar file")
        
        print(f"Extracted or Untarred to {destpath+untarFolderName}")
        
        return (destpath+untarFolderName)
    
    def update_config_abs_path(self,configfile):
        
        print(f"\nChanging the abs path of config file at:\t {configfile} \n")
        
        
        replpath = "../.."
        
        if(self.c7x_base_path!=None):
            
            with open(configfile, 'r') as confile:
                
                confdata = confile.read()                
                print(f'\nBefore replacement \n{confdata}')
                c7xBase_P_ti_dl = self.c7x_base_path+'ti_dl'
                confdata = confdata.replace(replpath, c7xBase_P_ti_dl)
                print(f'\nAfter replacing \n{confdata}')
            
            with open(configfile, 'w') as upconfile:
                upconfile.write(confdata)
        else:
            raise Exception(f' C7x Base path is none:\t {self.c7x_base_path} \n Set C7x Base path')
        
        return 0
    
    def create_set_json_config_data(self, configPath):
        
        print(f"\nParsing the config file path:\t {configPath} \n")
        
        try:
            with open(configPath, "r") as configfh:
                confdata = configfh.readlines()
                for line in confdata:
                    #print(f" \n Dataline:\t  {line}")
                    lineSplit = line.split("=")
                    #print(f"\n{lineSplit[0].rstrip()}, {lineSplit[1].rstrip()} ")
                    self.json_config_data[lineSplit[0].strip()] = str(lineSplit[1].strip())
        except (Exception, PermissionError, FileNotFoundError, OSError) as CPE:
            print(f"Exception occured during Model config parse in create_set_json_config_data func, \t {CPE}")
            raise Exception("Exception occured during model config parsing")
            
        print(f"\n\n{self.json_config_data}\n\n")
        
        return 0
        
        
    def get_path_with_var(self, param):
        
        if(param in self.json_config_data.keys()):
            print(f"\nValue of \"{param}\" is \t {self.json_config_data[param]}")
            return self.json_config_data[param]
        else:
            print(f"\n\nUnable to find the Parameter \"{param}\" in config file\n\n")
            return -1
        
        
    def set_pc_dsp_dot_out(self):
        
        self.pc_dsp_dot_out = self.c7x_base_path + 'arm-tidl/rt/out/PC/x86_64/LINUX/release/PC_dsp_test_dl_algo_host_rt.out'
        # /home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/arm-tidl/rt/out/J721E/A72/LINUX/release/
        if(os.path.exists(self.pc_dsp_dot_out)):
            print(f"\n\"PC_dsp_test_dl_algo_host_rt.out\" is found at \"{self.pc_dsp_dot_out}\"\n")
            print(f"\n\"pc_dsp_dot_out\" is set to \"{self.pc_dsp_dot_out}\"\n")
        else:
            print(f"\n\n\"pc_dsp_dot_out\" file doesn't exist at \"{self.pc_dsp_dot_out}\"\n\n")
            raise Exception(FileNotFoundError)
            
            
        return 0
        
    def model_import(self):

        pass
    
    def x86_infer(self, model):
        
        cmd = './'+self.pc_dsp_dot_out+' ' 
        #subprocess.Popen()
        pass
        
        #/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/arm-tidl/rt/out/PC/x86_64/LINUX/release = PC_dsp_test_dl_algo_host_rt.out
        #/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/arm-tidl/rt/out/J721E/A72/LINUX/release = TI_DEVICE_armv8_test_dl_algo_host_rt.out
        
        
if __name__ == '__main__':
    
    tidl = TIDL_IMPORT()
    
    #tidl_lib_untar_path = tidl.untar_file('/home/prudhvi/Documents/tidl/TI_STP_TIDL/tidl_lib.tar.gz', '/home/prudhvi/Documents/tidl/TI_STP_TIDL')
    #tidl.set_tidllib_base_path(tidl_lib_untar_path)
    #c7x_untar_path = tidl.untar_file('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl.tar.gz', '/home/prudhvi/Documents/tidl/TI_STP_TIDL')
    #tidl.set_c7x_base_path(c7x_untar_path)
    
    tidl.set_c7x_base_path('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/')
    
    #firmware_untar_path = tidl.untar_file('/home/prudhvi/Documents/tidl/TI_STP_TIDL/firmware.tar.gz', '/home/prudhvi/Documents/tidl/TI_STP_TIDL')
    #tidl.set_tidllib_base_path(firmware_untar_path)
    tidl.update_config_abs_path('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/ti_dl/test/testvecs/config/import/unitTest/caffe/tidl_import_avg_pool_ip.txt')
    
    #tidl.create_set_json_config_data('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/ti_dl/test/testvecs/config/import/unitTest/caffe/tidl_import_avg_pool_ip.txt')
    '''
    tidl.get_path_with_var("inputNetFile")
    tidl.get_path_with_var("inputParamsFile")
    tidl.get_path_with_var("outputNetFile")
    tidl.get_path_with_var("outputParamsFile")
    tidl.get_path_with_var("inData")
    '''
    tidl.set_pc_dsp_dot_out()
    tidl.tidl_import_func('/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/ti_dl/utils/tidlModelImport/out/tidl_model_import.out',
                          '/home/prudhvi/Documents/tidl/TI_STP_TIDL/c7x-mma-tidl/ti_dl/test/testvecs/config/import/unitTest/caffe/tidl_import_avg_pool_ip.txt')
    
