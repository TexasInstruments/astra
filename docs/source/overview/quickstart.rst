##########
Quick Start
##########

This guide walks you through creating and running your first ASTRA test.

Installation
============

First, install ASTRA in a virtual environment:

.. code-block:: bash

   python -m venv .venv
   source .venv/bin/activate        # Linux/macOS
   .\.venv\Scripts\activate          # Windows
   pip install astra

Verify installation:

.. code-block:: bash

   astra --version

Download Sample Tests
=====================

Download sample test cases to see ASTRA in action:

.. code-block:: bash

   sample

This creates a ``sample_tests`` directory with example test suites.

Create Your First Test Suite
=============================

Create a project directory structure:

.. code-block:: bash

   mkdir my_test_project
   cd my_test_project
   mkdir tests resources output

Create a Resources File
-----------------------

Create ``resources/common.resource`` with library imports:

.. code-block:: robot

   *** Settings ***
   Library    astra.uart.dut.Dut
   Library    Collections

Create a Test Suite
-------------------

Create ``tests/first_test.robot``:

.. code-block:: robot

   *** Settings ***
   Resource    ../resources/common.resource

   *** Test Cases ***
   Print Hello World
       Log    Hello from ASTRA!
       Log    This is my first test

   Basic Arithmetic
       ${result}=    Evaluate    2 + 2
       Should Be Equal    ${result}    4

Open in VS Code
===============

Open your test project in VS Code:

.. code-block:: bash

   astra

VS Code should open with the project folder. If you haven't installed the RobotCode extension, ASTRA suggests it. Install it now for syntax highlighting and autocomplete.

Run Your First Test
====================

In VS Code:

1. **Open Test Suite** - In the Explorer panel, navigate to ``tests/first_test.robot``
2. **Run Test** - Click on the test case or press the Run button
3. **View Results** - Results appear in the ASTRA run console

Alternatively, run from the command line:

.. code-block:: bash

   robot tests/first_test.robot

This creates output files in ``output/`` directory.

View Test Results
=================

View detailed test logs in your browser:

.. code-block:: bash

   robot tests/first_test.robot
   open log.html          # macOS
   xdg-open log.html      # Linux
   start log.html         # Windows

The log contains:
- Test execution timeline
- Keyword traces with arguments and return values
- Messages and debug output
- Overall pass/fail status

UART Communication Test
=======================

Connect to a device via serial port:

.. code-block:: robot

   *** Settings ***
   Resource    ../resources/common.resource

   *** Variables ***
   ${UART_PORT}    /dev/ttyUSB0      # Linux/macOS
   # ${UART_PORT}    COM3            # Windows
   ${BAUDRATE}     115200

   *** Test Cases ***
   Connect And Communicate
       Connect To Uart Port    ${UART_PORT}    baudrate=${BAUDRATE}
       Send Command And Verify    help    Recognized command
       Log    Successfully communicated with device
       Disconnect From Uart Port    ${UART_PORT}

Network Connectivity Test
==========================

Test network connectivity:

.. code-block:: robot

   *** Settings ***
   Library    astra.network.ethernet_interface.EthernetInterface

   *** Test Cases ***
   Ping Google DNS
       Set Dut For Network    192.168.1.100    192.168.1.1
       Ping Dut    8.8.8.8    count=4
       Log    Device is reachable

Using Variables
===============

Parameterize your tests with variables:

.. code-block:: robot

   *** Variables ***
   ${DUT_IP}       192.168.1.100
   ${BAUDRATE}     115200
   ${TIMEOUT}      30s

   *** Test Cases ***
   Test With Variables
       Log    Connecting to ${DUT_IP}
       Log    Baudrate: ${BAUDRATE}
       Sleep    ${TIMEOUT}

Conditional Execution
=====================

Run tests conditionally:

.. code-block:: robot

   *** Test Cases ***
   Conditional Test
       ${status}=    Set Variable    enabled
       Run Keyword If    '${status}' == 'enabled'    Log    Test is enabled
       ...    ELSE    Log    Test is disabled

Loops and Iteration
===================

Run tests in loops for stress testing:

.. code-block:: robot

   *** Test Cases ***
   Stress Test Loop
       FOR    ${i}    IN RANGE    100
           Log    Iteration ${i}
           Send Command And Verify    test command    expected output
       END

Tags and Organization
======================

Organize tests with tags:

.. code-block:: robot

   *** Test Cases ***
   Critical System Test
       [Tags]    critical    smoke    hardware
       Log    Running critical test

   Optional Feature Test
       [Tags]    optional    ui
       Log    Running optional test

Run specific tests:

.. code-block:: bash

   robot --include critical tests/
   robot --exclude optional tests/

Best Practices
==============

1. **Use Resources** - Put reusable keywords in .resource files
2. **Descriptive Names** - Use clear test and keyword names
3. **Setup/Teardown** - Clean up resources after tests
4. **Variables** - Use variables for configuration, not hardcoded values
5. **Logging** - Add strategic Log statements for debugging
6. **Error Handling** - Use Run Keyword If to handle expected errors

Setup and Teardown
==================

Run code before and after tests:

.. code-block:: robot

   *** Settings ***
   Suite Setup       Log    Starting test suite
   Suite Teardown    Log    Ending test suite
   Test Setup        Log    Starting test
   Test Teardown     Log    Ending test

   *** Test Cases ***
   Test With Setup And Teardown
       Log    Test body

Next Steps
==========

- :doc:`../guides/creating_tests` - Learn test structure and organization
- :doc:`../guides/uart_communication` - UART and device communication
- :doc:`../guides/network_testing` - Network testing utilities
- :doc:`../guides/reporting` - Generate reports and analyze results
- :doc:`../api/uart` - Full UART library reference
