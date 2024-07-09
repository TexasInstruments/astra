"""
Script to download sample testsuites
"""
import subprocess

def main():
    """
    Main function to download the sample test suite.
    """

    with subprocess.Popen('echo downloading sample suite....', shell=True) as echo:
        echo.communicate()
    #pylint: disable=line-too-long
    try:
        with subprocess.Popen('git clone ssh://git@bitbucket.itg.ti.com/systest/astra_sample_test_suite.git',shell=True) as sample:
            sample.communicate()
    except Exception as e:
        raise AssertionError("No git installed on system") from e

if __name__ == "__main__":
    main()
    