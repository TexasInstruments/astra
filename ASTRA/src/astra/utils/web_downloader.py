from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3
from robot.api import logger

import subprocess
import hashlib

@library('SELF')
class WebDownloader(ListenerV3):
    """The Webcdownloader is a class which has the methods for downloading artifacts into the host

    Args:
        ListenerV3 (_type_): _description_
    """
    
    
    def __init__(self) -> None:
        pass

    def Md5checksum(self,filepath:str):
        """function to calculate the md5 checksum of anyfile 

        Args:
            filePath (str): path of the file to calculate the md5 checksum

        Returns:
            returns the checksum value in hexadecimal format.
        """
        with open(filepath, 'rb') as fh:
            m = hashlib.md5()
            while True:
                data = fh.read(8192)
                if not data:
                    break
            m.update(data)
        return m.hexdigest()

    @keyword('DOWNLOAD')
    def download_with_wget(self, web_link:str, path_to_download:str,file_name:str):
        """Download any artifactory or file from the web by using the wget subprocess and calculate the checksum for that file.        
        
        Usage: 
    
        Just a subprocess in waiting mode till the process completes.
        Give a path of the directory  and also the link for the  artifacts to download.
        
        
        WGET.DOWNLOAD | ${ARTIFACTS_LINK} | ${DIRECTORY TO STORE ARTIFACTS} | ${FILE_NAME}

        Args:
            web_link (str): web link for the artifact to be downloaded
            path_to_download (str): path to which directory the artifactory should be downloaded.
            file_name (str): name of the file which is being downlaoded from the artifactory.

        Returns:
            str: returns the checksum of the file which has been downloaded.
        """
        
        
        # cmdline = "cd "+path_to_download+" && wget " +web_link
        cmdline = "wget -P "+path_to_download+" "+web_link

        try:
            
            print(f"Command built: \t  {cmdline}")
            logger.info(f"Command built: {cmdline}")
            logger.console(f"Command built: {cmdline}")
            uniProc = subprocess.Popen(cmdline, shell=True)
            error, output = uniProc.communicate()
        
        except TimeoutError:
            
            if(uniProc.returncode!=0):
                uniProc.kill()
                uniProc.terminate()
                
        finally:
            
            if(uniProc.returncode!=0 or error != None or output != None):
                logger.info(f"Wget Child process successful return code should be 0. Received {uniProc.returncode}")
                logger.console(f"Wget Child process successful return code should be 0. Received {uniProc.returncode}")
                print(f"[Wget child process Error]:\t {error} \n[Wget child process Output]:\t {output}")
                logger.info(f"[Wget child process Error]:\t {error} \n[Wget child process Output]:\t {output}")
                logger.console(f"[Wget child process Error]:\t {error} \n[Wget child process Output]:\t {output}")
                raise ValueError("Failed downloading the artifacts check for the inputs\n")
            else:
                logger.info("Artifact successfully downlaoded at directory  =>"+path_to_download+"\t")
                logger.info("calculating the checksum for the downloaded artifactory..........\t")
                logger.console("Artifact successfully downlaoded at directory  =>"+path_to_download+"\t")
                logger.console("calculating the checksum for the downloaded artifactory..........\t")
                file_path = path_to_download+"/"+file_name
                logger.info("The path of the file to which checksum is being calculated is "+file_path)
                md5_checksum = self.Md5checksum(file_path)
                logger.info("checksum of the downloaded artifact is   "+md5_checksum)
        
                return md5_checksum
        
        
        
if __name__ == '__main__':
        
        wget = WebDownloader()
        
        cs = wget.download_with_wget("http://lcpd.itg.ti.com/builds/arago-scarthgap-next/prod/am64xx-evm/latest/images/fitImage","/home/a510890/Documents/sadik_sms","fitImage")

        print(cs)