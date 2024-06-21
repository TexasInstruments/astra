"""
Script to download sample testsuites
"""
import subprocess

def main():
    """
    Main function to download the sample test suite.
    """
    #pylint-disable=line-too-long
    sample = subprocess.Popen(['git clone ssh://git@bitbucket.itg.ti.com/systest/astra_sample_test_suite.git'],shell=True)
    sample.communicate()

if __name__ == "__main__":
    main()
    