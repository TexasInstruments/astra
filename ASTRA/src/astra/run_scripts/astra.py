"""
Script to run ride interface by using the keyword "astra"
"""
import subprocess

def main():
    """
    Main function to call ride.py
    """
    with subprocess.Popen(["echo Opening astra GUI...."], shell=True) as echo:
        echo.communicate()

    with subprocess.Popen(['python -m robotide.__init__'], shell=True) as ride:
        ride.communicate()

if __name__ == "__main__":
    main()
