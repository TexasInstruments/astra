# Astra

ASTRA(**A**utomated **S**ystem **T**est **R**obot **A**pplication) is an automation framework designed to elevate you testing processes and offer unprecedented efficiency and accuracy at your workbench.

Astra makes use of the highly extensible [Robot Framework](https://robotframework.org/) and [RIDE](https://github.com/robotframework/RIDE) and a *rich ecosystem of libraries and keywords* in order to run.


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

You may choose not to do so and install astra directly by doing `pip install astra` 

To install astra inside a virtual environment, follow the below steps. 


### Creating a python virtual environment

Open your terminal on Linux.

1. Create your virtual environment :
    - `python3 -m venv astra_venv`
2. Activate your virtual environment :
    - `source astra_venv/bin/activate`
3. Install ASTRA inside the virtual environment
    - `pip install astra`

This ensures that all the dependent packages of astra do not tamper with pre-installed packaged on your system.

**_NOTE_** : If you have exited the virtual environment using `deactivate`, then entering into the virtual environment again is required in order to use ASTRA. You can do so by repeating Step 2


## Contributing


## License

Refer LICENSE file
 
Copyright (C) {2024} Texas Instruments Incorporated - http://www.ti.com/

ALL RIGHTS RESERVED
