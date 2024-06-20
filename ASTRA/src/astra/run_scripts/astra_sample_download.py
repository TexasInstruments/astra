"""
Script to download sample testsuites
"""
import subprocess

def main():
    """
    Main function to call ride.py
    """
    subprocess.call(['git clone ssh://git@bitbucket.itg.ti.com/systest/astra_sample_test_suite.git'],shell=True)#pylint-disable=line-too-long

if __name__ == "__main__":
    main()
    