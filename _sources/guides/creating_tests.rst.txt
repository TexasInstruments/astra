##############
Creating Tests
##############

Test Structure
==============

ASTRA tests follow Robot Framework's keyword-driven format organized in ``.robot`` files.

Basic Test File
---------------

.. code-block:: robot

   *** Settings ***
   Documentation    Suite describing what these tests do
   Library          MyCustomLibrary
   Resource         resources/common.resource

   *** Variables ***
   ${TIMEOUT}       30s
   ${RETRY_COUNT}   3

   *** Test Cases ***
   First Test Case
       [Documentation]    What this test does
       [Tags]             smoke    critical
       Log                Test execution starts
       Some Keyword       arg1    arg2

   Second Test Case
       [Setup]            Setup Keyword
       [Teardown]         Cleanup Keyword
       Log                Another test
       Should Be Equal    ${var}    expected_value

Sections Explained
==================

**Settings**
  Imports libraries, resources, and test configuration.

**Variables**
  Define constants and test data accessible by all tests in the file.

**Test Cases**
  Individual test cases with keywords and assertions.

Test Organization
==================

Recommended project structure:

.. code-block:: bash

   project/
   ├── tests/
   │   ├── suites/
   │   │   ├── smoke_tests.robot
   │   │   ├── regression_tests.robot
   │   │   └── performance_tests.robot
   │   └── integration/
   │       ├── uart_integration.robot
   │       └── network_integration.robot
   ├── resources/
   │   ├── common.resource
   │   ├── uart.resource
   │   ├── network.resource
   │   └── variables.py
   ├── output/
   ├── requirements.txt
   └── README.md

Keywords and Assertions
=======================

Built-in Keywords
-----------------

ASTRA includes common keywords:

.. code-block:: robot

   *** Test Cases ***
   Using Built-in Keywords
       Log    Message to log
       Sleep    1s
       Should Be Equal    ${actual}    ${expected}
       Should Contain    ${text}    substring
       Should Be True    ${condition}
       Run Keyword If    '${flag}' == 'True'    Log    Flag is true

Keyword Documentation
---------------------

Search for keywords in VS Code:

- Press ``F5`` to open keyword search
- Type keyword name to find documentation
- Hover over keyword to see inline documentation

Custom Keywords in Resources
=============================

Create reusable keywords in ``.resource`` files:

.. code-block:: robot

   *** Keywords ***
   Setup Device
       [Documentation]    Initialize and connect to device
       [Arguments]        ${port}    ${baudrate}=115200
       Log    Connecting to ${port} at ${baudrate} baud
       Connect To Uart Port    ${port}    baudrate=${baudrate}
       Sleep    1s
       Log    Device ready

   Send And Verify Command
       [Documentation]    Send command and verify output
       [Arguments]        ${command}    ${expected}    ${timeout}=10s
       Send Command And Verify    ${command}    ${expected}
       Log    Command verified

Usage:

.. code-block:: robot

   *** Settings ***
   Resource    ../resources/common.resource

   *** Test Cases ***
   Test Device Communication
       Setup Device    /dev/ttyUSB0    115200
       Send And Verify Command    version    v1.0.0

Python Libraries
=================

Create custom Python libraries for complex logic:

.. code-block:: python

   # resources/helpers.py
   from robot.api.deco import keyword

   class TestHelpers:
       """Custom test helpers"""

       @keyword('Convert Temperature')
       def convert_temperature(self, celsius):
           """Convert Celsius to Fahrenheit"""
           return float(celsius) * 9/5 + 32

       @keyword('Validate IP Address')
       def validate_ip(self, ip_address):
           """Validate IP address format"""
           parts = ip_address.split('.')
           if len(parts) != 4:
               raise ValueError(f"Invalid IP: {parts}")
           for part in parts:
               num = int(part)
               if num < 0 or num > 255:
                   raise ValueError(f"Invalid octet: {num}")

Import and use:

.. code-block:: robot

   *** Settings ***
   Library    helpers.TestHelpers

   *** Test Cases ***
   Test Custom Keywords
       ${f}=    Convert Temperature    25
       Log    25°C = ${f}°F
       Validate IP Address    192.168.1.1

Setup and Teardown
==================

Initialize and clean up resources:

.. code-block:: robot

   *** Settings ***
   Suite Setup        Initialize Test Environment
   Suite Teardown     Cleanup Test Environment
   Test Setup         Setup Test
   Test Teardown      Cleanup Test

   *** Keywords ***
   Initialize Test Environment
       Log    Suite setup: start
       Create Directory    ./output

   Cleanup Test Environment
       Log    Suite teardown: end
       Remove Directory    ./output

   Setup Test
       [Documentation]    Before each test
       Connect To Uart Port    /dev/ttyUSB0

   Cleanup Test
       [Documentation]    After each test
       Disconnect From Uart Port    /dev/ttyUSB0

   *** Test Cases ***
   Test With Automatic Setup
       Log    Test runs with setup/teardown

Variables and Data
==================

Define Variables
-----------------

.. code-block:: robot

   *** Variables ***
   ${STRING}          Hello World
   ${NUMBER}          42
   ${TIMEOUT}         30s
   @{LIST}            item1    item2    item3
   &{DICT}            name=John    age=30    city=NYC

Scalar Variables
~~~~~~~~~~~~~~~~

.. code-block:: robot

   ${variable}         value
   ${timeout}          30s
   ${port}             /dev/ttyUSB0

List Variables
~~~~~~~~~~~~~~

.. code-block:: robot

   @{test_cases}       test1    test2    test3
   @{ports}            /dev/ttyUSB0    /dev/ttyUSB1

Dictionary Variables
~~~~~~~~~~~~~~~~~~~~

.. code-block:: robot

   &{config}           host=192.168.1.1    port=8080    debug=True

Using Variables in Tests
-------------------------

.. code-block:: robot

   *** Variables ***
   ${DEVICE_IP}       192.168.1.100
   ${TIMEOUT}         30s

   *** Test Cases ***
   Test With Variables
       Log    Connecting to ${DEVICE_IP}
       Sleep    ${TIMEOUT}

Parameterized Tests
===================

Run same test with different data:

.. code-block:: robot

   *** Test Cases ***
   Test Multiple Devices
       [Template]    Test Device Connection
       /dev/ttyUSB0    115200
       /dev/ttyUSB1    115200
       COM3            9600

   *** Keywords ***
   Test Device Connection
       [Arguments]    ${port}    ${baudrate}
       Connect To Uart Port    ${port}    baudrate=${baudrate}
       Log    ${port} connected at ${baudrate} baud

Loops
=====

Repeat operations:

.. code-block:: robot

   *** Test Cases ***
   Loop Over List
       @{items}=    Create List    item1    item2    item3
       FOR    ${item}    IN    @{items}
           Log    Processing ${item}
       END

   Loop With Count
       FOR    ${i}    IN RANGE    10
           Log    Iteration ${i}
       END

   Stress Test
       FOR    ${count}    IN RANGE    100
           Send Command And Verify    test    success
       END

Conditionals
============

Execute keywords conditionally:

.. code-block:: robot

   *** Test Cases ***
   Conditional Execution
       ${status}=    Set Variable    enabled
       Run Keyword If    '${status}' == 'enabled'
       ...    Log    Feature is enabled
       ...    ELSE
       ...    Log    Feature is disabled

Error Handling
==============

Handle expected failures:

.. code-block:: robot

   *** Test Cases ***
   Error Handling
       Run Keyword And Ignore Error    Command That Might Fail
       Run Keyword And Continue On Failure    Important Check
       Run Keyword And Expect Error    AssertionError    Failing Keyword

Logging
=======

Add logging for debugging:

.. code-block:: robot

   *** Test Cases ***
   Test With Logging
       Log    Info message
       Log    Debug message    DEBUG
       Log    Warning message    WARN
       Log Many    var1=${var1}    var2=${var2}
       Log    HTML content    HTML=True

Tags
====

Organize and filter tests:

.. code-block:: robot

   *** Test Cases ***
   Critical System Test
       [Tags]    critical    smoke    p0
       Log    Critical test

   Optional Feature Test
       [Tags]    optional    p2
       Log    Optional test

   Hardware Test
       [Tags]    hardware    uart    slow
       Log    Hardware test

Run specific tags:

.. code-block:: bash

   robot --include critical tests/
   robot --exclude slow tests/
   robot --include smoke tests/

Naming Conventions
==================

**Test Names**
  - Use descriptive names: ``Should Connect To Device On Correct Port``
  - Avoid: ``test1``, ``test_x``

**Keyword Names**
  - Use title case: ``Connect To Uart Port``
  - Use descriptive verbs: ``Send``, ``Verify``, ``Connect``

**Variables**
  - Uppercase: ``${TIMEOUT}``, ``${DEVICE_IP}``
  - Descriptive: ``${UART_TIMEOUT}`` not ``${TO}``

Best Practices
==============

1. **Keep Tests Simple** - Each test should test one thing
2. **Use Keywords** - Extract common patterns into keywords
3. **Clear Assertions** - Use descriptive assertion messages
4. **Avoid Hardcoding** - Use variables for configuration
5. **Document** - Add documentation to tests and keywords
6. **Use Resources** - Share keywords across test files
7. **Tag Tests** - Use tags for organization and filtering
8. **Handle Setup/Teardown** - Clean up after tests
9. **Meaningful Names** - Avoid ambiguous test names
10. **Version Control** - Keep tests in git with README

Documentation
==============

Add documentation to tests:

.. code-block:: robot

   *** Settings ***
   Documentation    Suite for testing UART communication
   ...              Covers basic connectivity and data transfer

   *** Test Cases ***
   Connect And Send Data
       [Documentation]    Verify device accepts serial commands
       ...                and returns expected responses
       [Tags]             critical    uart
       Connect To Device
       Send And Verify    version    v1.0

Comments
--------

Add comments for clarity:

.. code-block:: robot

   *** Test Cases ***
   Complex Test
       Log    Initialize device
       Connect To Device    /dev/ttyUSB0
       # Wait for device to boot
       Sleep    2s
       Log    Device ready

Next Steps
==========

- :doc:`uart_communication` - UART-specific test patterns
- :doc:`network_testing` - Network testing examples
- :doc:`../api/uart` - UART library reference
