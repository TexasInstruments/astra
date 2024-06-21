"""
Script to run ride interface by using the keyword "astra"
"""
import subprocess

def main():
    """
    Main function to call ride.py
    """
    ride = subprocess.Popen(['ride.py'], shell=True)
    ride.communicate()

if __name__ == "__main__":
    main()
