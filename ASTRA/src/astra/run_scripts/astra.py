"""
Script to run ride interface by using the keyword "astra"
"""
import subprocess
import os

def main():
    """
    Main function to call ride.py
    """
    with subprocess.Popen("echo Opening astra GUI....", shell=True) as echo:
        echo.communicate()

    if os.name == 'nt':
        with subprocess.Popen('python -m robotide.__init__', shell=True) as ride:
            ride.communicate()

    elif os.name == 'posix':
        with subprocess.Popen('ride.py', shell=True) as ride:
            ride.communicate()

    else:
        raise AssertionError("Unsupported OS")


if __name__ == "__main__":
    main()
