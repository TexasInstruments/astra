# ASTRA

ASTRA(**A**utomated **S**ystem **T**est **R**obot **A**pplication) is an automation framework designed to elevate you testing processes and offer unprecedented efficiency and accuracy at your workbench.

Astra makes use of the highly extensible [Robot Framework](https://robotframework.org/) and a *rich ecosystem of libraries and keywords* in order to run. Test cases can be written in [VS Code](https://code.visualstudio.com/) with a Robot Framework extension (see *Extras* below). [RIDE](https://github.com/robotframework/RIDE), a graphical test script editor, is optional and is not installed with ASTRA.


### Key Advantages 
- User friendly interface
- Robust result reporting
- Seamless integration with existing environments and pipelines
- Collaborative test case designing 

### Key Features
- Communicate with DUT through UART port(s)
    - Perform **RTOS and Linux** tests
    - Flash binaries and check results
- Perform stress testing using FOR loops
- Conditionally run tests
- Communicate with Automation Header(through UART) to control the DUT
- Fetch and update testcase results on JIRA


## Installation and usage

<mark>It is recommended to create a virtual environment and install astra within the environment</mark> . 

You may choose not to do so and install astra directly by doing `pip install astra` .

Before installation of astra, ensure that the appropriate proxies are configured. To configure proxies, see below : 

#### Linux proxy setting :
Open your linux terminal and enter the following:
```
export HTTPS_PROXY=http://webproxy.ext.ti.com:80
export https_proxy=http://webproxy.ext.ti.com:80
export HTTP_PROXY=http://webproxy.ext.ti.com:80
export http_proxy=http://webproxy.ext.ti.com:80
export ftp_proxy=http://webproxy.ext.ti.com:80
export FTP_PROXY=http://webproxy.ext.ti.com:80
export no_proxy=ti.com
export NO_PROXY=ti.com
```

#### Windows proxy setting :
Open command prompt in windows as enter the following:
```
set HTTPS_PROXY=http://webproxy.ext.ti.com:80
set https_proxy=http://webproxy.ext.ti.com:80
set HTTP_PROXY=http://webproxy.ext.ti.com:80
set http_proxy=http://webproxy.ext.ti.com:80
set ftp_proxy=http://webproxy.ext.ti.com:80
set FTP_PROXY=http://webproxy.ext.ti.com:80
set no_proxy=ti.com 
set NO_PROXY=ti.com
```

___
Once proxy configuration is complete, to install astra inside a virtual environment, follow the below steps:

### Creating a python virtual environment

> **NOTE:** This assume you have python 3.10 atleast and `python` command runs `python3`. Check your python version before proceeding.


1. Create a virtual environment  

    ```python -m venv .venv```

2. Activate the environment 
    ##### LINUX 
    ```source .venv/bin/activate```
    ##### WINDOWS
    ``` .\.venv\Scripts\activate```

3. Install ASTRA inside the virtual environment
    - `pip install astra`

This ensures that all the dependent packages of astra do not tamper with pre-installed packaged on your system.

> ***NOTE*** : If you have exited the virtual environment using `deactivate`, then entering into the virtual environment again is required in order to use ASTRA. You can do so by repeating Step 2

# How to use

> **NOTE:** Ensure that this is done inside an activated virtual environment if one was used initially.

Open your test suite folder in VS Code by typing `astra` in your terminal (or `astra <path>`). This needs the `code` command from VS Code on your PATH and a Robot Framework extension, see *Extras* below. 

To download some sample test cases, type `sample` in your terminal. 


### Creating test suites and test cases
To create your own test suites and test cases, do the following : 
Astra is a *keyword driven* framework which allows you to define any test flow of your choice, with several additional functionalities. Test suites and test cases are a way to manage your testing flows. 

1. Ensure that your `Resources.resource` file has the appropriate Library imports. Library imports have `astra` as the root folder. If imports are not successful, they will be highlighted in red.
    - For example, if one wants to import the DUT library, they must do so by typing : `astra.dut.dut.Dut`. The path is resolved as : *astra.<folder_name>.<subfolder_name(s)>.<filename>.<classname>*
2. Open the folder containing test suites and test cases using the file browser. To open a fresh directory, go to ***File --> Open Directory***
3. Ensure that the test suites and test cases have the appropriate `Resource.resource` file imported (if any, recommended) along with any other imports/variables. 
4. To edit a testcase, double click on the testcase and edit/add/delete execution steps. 
    - The procedure is very intuitive as the editor will highlight the required compulsory and optional arguments for the keywords.
    - One can use ***Tools --> Search Keywords*** (or the F5 key),and search for all the present keywords, or specific keywords and their documentation.
    - Hovering over a keyword will show you its documentation inside the editor. By holding `Ctrl` and clicking on the documentation, it will open in a new adjustable size window.
    ![alt text](doc/images/hover_docs.png)
4. To run testcases/test suites, click on the tests(after opening their parent test suites) to be run in the *Test Suites* window in the GUI and go to the ***Run*** tab, and click on the ***Start*** button. 
5. The progress of the execution should be visible on the console log. Once the selected tests have been run, the result will be visible on the console log itself.
6. In order to view the detailed logs and report of the test execution, click on the ***Log*** button in the astra GUI. This will open the logs in your default browser
7. Log navigation is extremely intuitive and has several search and segregation features.

> ***TIP!*** - To get more detailed information in your logs, go to the ***Run*** tab and in the ***Arguments*** section, add the argument : `--loglevel TRACE` . This will return detailed logs, with more input/output information as well as error tracebacks for easy debugging during failures.

> ***TIP!*** To save your output logs to a particular folder, go to the ***Run*** tab and in the ***Arguments*** section, add the argument :
`-d /path/to/output_directory`


Below is one of the method of arranging your files. You can use any method. 

```
Project
├── tests
│   ├── suiteA.robot
│   ├── suiteB.robot
│   ├── ...

│── Output  
├── resources
│   ├── common.resource
│   ├── some_other.resource
│   ├── custom_library.py
│   ├── variables.py
│   ├── data.json
│   ├── ...
│
├── .gitignore
├── README.md
├── requirements.txt

```


## Contributing
> Go through the section ***Building development Environment*** and develop your astra plugins.

Ask for a review from the maintainers.

## License

Refer LICENSE file
 
Copyright (C) {2024} Texas Instruments Incorporated - http://www.ti.com/

ALL RIGHTS RESERVED

# Building a development environment

> **NOTE:** This assume you have python 3.10 atleast and ```python``` command runs ```python3```

Do the following steps to make a development environment for extending astra.


1. Create a virtual environment  

    ```python -m venv .venv```

2. Activate the environment 
    ##### LINUX 
    ```source .venv/bin/activate```
    ##### WINDOWS
    ``` .\.venv\Scripts\activate```
    
3. Create the following directory structure
    ```
    root
    ├── .venv
    ├── LICENSE
    ├── pyproject.toml
    ├── README.md
    └── src
        └── astra
            └── plugin1
                ├── __init__.py
                ├── file.py
                └── plugin1_data_files
                    ├── data_file
                ├── plugin1_logic.py
            └── plugin2
                ├── __init__.py
                ├── plugin2_logic.py
    ```

4. Write your scripts under the the src/astra folder.

    Ensure the following while developing.  
    - Each component should have a folder which is a package by adding a ```__init__.py``` file.
    - All ```.py``` files written should be modular and follow [PEP8](https://peps.python.org/pep-0008/) standards.

    Refer the following links to develop your python keywords
    - [Custom Libraries](https://docs.robotframework.org/docs/extending_robot_framework/custom-libraries/python_library)

    - More information about creating can be found -- [robot docs](https://docs.robotframework.org/)

5. Write your pyproject.toml file along with dependencies. A guide to writing toml for python project is given -- [Writing your toml files](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/) 

6. Do a editable install for ease of use:  
    *This can be done by heading to root folder for your project. (Where pyproject.toml resides) and running the following commands.*

    ```pip install -e .``` 

> Install the relevant robot extension (see Extras) if working in VS code IDE

# Creating whl package and tarz package 

##### *This process assumes you are atleast using python 3.10 and are in a virtual environment. Although same process will work even in your installed python interpreter, there can be conflicts.*

Follow the steps as mentioned below to create the wheel and tar files for distribution.

1. Move into the folder where your ***".toml"*** file resides.

2. Use the following command to install the build package


    ```
    pip install build
    ```

3. Use the following command to build.

    ```
    python -m build 
    ```

This will create a "*dist*" folder which would contain the wheel and tar files which you can distribute or upload to artifactory.

> ***NOTE:*** This build process creates a wheel which when installed will reveal the source code.  
>>***Wheel naming convention:***  
>> {distribution}-{version}(-{build tag})?-{python tag}-{abi tag}-{platform tag}.whl.


> ***LINK:*** More packaging information can be found on following link.
> [Overview of Python Packaging](https://packaging.python.org/en/latest/overview/)

# Uploading wheel on artifactory

Ensure twine is installed in the system. Use the following command to install twine.

```
pip install twine
```

In your home directory create a create a file named **.pyrc** which contains the following

```
[distutils]
index-servers = local

// See info tag below to get the information
[local]
repository = <repo-url> 
username = aid/xid
password = <password> //unique
```


Use the following command to upload to the artifactory. 

```
twine upload -r local dist/*
```
*More information about twine can be found in the link - [twine](https://twine.readthedocs.io/en/stable/)*

> ***LINK:*** More hosting information can be found on following link.
[Hosting your python package](https://packaging.python.org/en/latest/guides/section-hosting/)

> ***INFO:*** Login to artifactory to see ```SET ME UP``` under pypi-ti-astra-local repo to see more information about hosting and repo url. It will generate your own auth key enabling you to upload. Replace ```<password>``` in ```.pyrc``` file with the generate password.




# Extras
### VS CODE EXTENSIONS for syntax highlighting

**Name: RobotCode - Robot Framework Support**  
Id: d-biehl.robotcode  
Description: Robot Framework IntelliSense, linting, test execution and debugging, code formatting, refactoring, and many more  
Version: 0.83.3  
Publisher: Daniel Biehl  
VS Marketplace Link: [Robot Code](https://marketplace.visualstudio.com/items?itemName=d-biehl.robotcode)

**Name: Robot Framework Language Server**  
Id: robocorp.robotframework-lsp  
Description: VSCode extension support for Robot Framework  
Version: 1.12.0  
Publisher: Robocorp  
VS Marketplace Link: [Robot Framework Language Server](https://marketplace.visualstudio.com/items?itemName=robocorp.robotframework-lsp)

> **NOTE:**  
> Only install one of the above extension.  
> **DO NOT INSTALL BOTH**

> RobotCode is the recommended one; `astra` suggests it when no Robot Framework extension is found:  
> `code --install-extension d-biehl.robotcode`


### Test Suites

Test Suites are located in the tests/ folder.
Depending on the project, the Test Suites can be organized in multiple .robot files and subfolders.

    tests/ - Test Suites folder
        search.robot - Test Suite for Search functionality
        login.robot - Test Suite for Log In functionality
        checkout/ - Folder containing Test Suites for Checkout
            checkout_basic.robot - Test Suites for standard Checkout
            checkout_premium.robot - Test Suites for premium Checkout

### Resources

Reusable keywords are stored in .resource files in the resources folder.
Also Python keywords in .py files can be stored there.

    resources/ - Reusable keywords
        common.robot - General Keywords (e.g. Login/Logout, Navigation, ...) are stored here
        search.robot - Keywords for searching are stored here
        utils.py - Python helper keywords are stored here