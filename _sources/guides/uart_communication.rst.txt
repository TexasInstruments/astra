###################
UART Communication
###################

ASTRA provides comprehensive UART support for embedded system testing on Linux, macOS, and Windows.

Overview
========

The UART library enables:

- Connect to multiple serial ports simultaneously
- Configurable baud rates, data bits, parity, stop bits
- Send commands and verify responses
- Flash binaries through UART
- File transfer via XModem
- Support for Windows COM ports

Basic Usage
===========

Connecting to a Device
----------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.uart.dut.Dut

   *** Test Cases ***
   Connect To Device
       Connect To Uart Port    /dev/ttyUSB0
       Log    Connected to device
       Disconnect From Uart Port    /dev/ttyUSB0

Port Configuration
------------------

Connect with custom baud rate and settings:

.. code-block:: robot

   Connect To Uart Port    /dev/ttyUSB0    baudrate=115200
   Connect To Uart Port    /dev/ttyUSB0    baudrate=9600    bytesize=8    parity=N    stopbits=1

Common Configurations
~~~~~~~~~~~~~~~~~~~~~

Standard (Linux/macOS):
  - Port: ``/dev/ttyUSB0``, ``/dev/ttyUSB1``, etc.
  - Baudrate: 115200 (default)
  - Bytesize: 8
  - Parity: N (None)
  - Stopbits: 1

Windows:
  - Port: ``COM1``, ``COM2``, ``COM3``, etc.
  - Find available ports: ``MODE``

Sending Commands
=================

Send Command and Verify
-----------------------

Send a command and verify the response:

.. code-block:: robot

   Send Command And Verify    help    Available commands
   Send Command And Verify    version    v1.0.0    timeout=10s

Arguments:
  - ``command`` - Command to send
  - ``check_string`` - Expected output (optional)
  - ``timeout`` - Wait time in seconds (optional)
  - ``exact_match`` - Use exact matching instead of regex (optional)

Examples
~~~~~~~~

.. code-block:: robot

   *** Test Cases ***
   Send Help Command
       Connect To Uart Port    /dev/ttyUSB0
       Send Command And Verify    help    Available commands
       Disconnect From Uart Port    /dev/ttyUSB0

   Send Without Verification
       Send Command And Verify    test command
       Log    Command sent, no response check

   Exact String Matching
       Send Command And Verify    echo hello    hello    exact_match=True

Expect String
-------------

Wait for and verify specific output:

.. code-block:: robot

   Expect String At Uart Port    Boot complete    timeout=30s
   Expect String At Uart Port    Welcome    exact_match=True

Log UART Data
=============

View serial port communication:

.. code-block:: robot

   Log Uart Port    port=/dev/ttyUSB0

This logs the entire communication history on the port.

Multiple UART Ports
===================

Connect to Multiple Devices
----------------------------

Each connection is independent:

.. code-block:: robot

   *** Settings ***
   Library    astra.uart.dut.Dut

   *** Test Cases ***
   Test Multiple Devices
       Connect To Uart Port    /dev/ttyUSB0    baudrate=115200
       Connect To Uart Port    /dev/ttyUSB1    baudrate=9600
       Send Command And Verify    /dev/ttyUSB0    version    v1.0
       Send Command And Verify    /dev/ttyUSB1    info    Device info
       Disconnect From Uart Port    /dev/ttyUSB0
       Disconnect From Uart Port    /dev/ttyUSB1

Using Aliases
~~~~~~~~~~~~~

For cleaner code, use Robot Framework aliases:

.. code-block:: robot

   *** Settings ***
   Library    astra.uart.dut.Dut    AS    Device1
   Library    astra.uart.dut.Dut    AS    Device2

   *** Test Cases ***
   Test With Aliases
       Device1.Connect To Uart Port    /dev/ttyUSB0
       Device2.Connect To Uart Port    /dev/ttyUSB1
       Device1.Send Command And Verify    test    success
       Device2.Send Command And Verify    info    ready
       Device1.Disconnect From Uart Port    /dev/ttyUSB0
       Device2.Disconnect From Uart Port    /dev/ttyUSB1

File Transfer
=============

Download File via XModem
------------------------

Transfer files from DUT to test machine:

.. code-block:: robot

   Send File Through Uart    /dev/ttyUSB0    /path/to/receive/file.bin

Upload and Flash
~~~~~~~~~~~~~~~~

Download and get file checksum:

.. code-block:: robot

   Get File Checksum    /dev/ttyUSB0    /path/to/file    timeout=60s

Flash Binary
============

Flash Binaries Through UART
----------------------------

Flash firmware via UART connection:

.. code-block:: robot

   Flash Through Uart    /dev/ttyUSB0    /path/to/firmware.bin

Arguments:
  - ``port`` - Serial port
  - ``binary_path`` - Path to binary file
  - ``timeout`` - Flash timeout in seconds (default: 300)

Example:

.. code-block:: robot

   *** Test Cases ***
   Flash And Boot Device
       Connect To Uart Port    /dev/ttyUSB0
       Flash Through Uart    /dev/ttyUSB0    firmware.bin    timeout=600
       Sleep    2s
       Send Command And Verify    version    v2.0
       Disconnect From Uart Port    /dev/ttyUSB0

Linux Commands
==============

Send Linux Commands
-------------------

Execute commands on Linux console:

.. code-block:: robot

   Send Linux Command And Verify    /dev/ttyUSB0    uname -a    Linux

Arguments:
  - ``port`` - Serial port
  - ``command`` - Linux command to execute
  - ``check_string`` - Expected output
  - ``timeout`` - Command timeout
  - ``exact_match`` - Use exact matching

Example:

.. code-block:: robot

   *** Test Cases ***
   Test Linux Commands
       Connect To Uart Port    /dev/ttyUSB0    baudrate=115200
       Send Linux Command And Verify    /dev/ttyUSB0    ls /home    home
       Send Linux Command And Verify    /dev/ttyUSB0    df -h    Filesystem
       Disconnect From Uart Port    /dev/ttyUSB0

UART Port Settings
==================

Manual Port Configuration
--------------------------

Set port settings explicitly:

.. code-block:: robot

   Set Uart Port    /dev/ttyUSB0    115200    8    N    1
   Set Uart Port    /dev/ttyUSB0    baudrate=9600    xonxoff=False    rtscts=True

Flow Control
~~~~~~~~~~~~

XON/XOFF (Software):

.. code-block:: robot

   Connect To Uart Port    /dev/ttyUSB0    xonxoff=True

RTS/CTS (Hardware):

.. code-block:: robot

   Connect To Uart Port    /dev/ttyUSB0    rtscts=True

Troubleshooting
===============

Connection Issues
-----------------

**Port Not Found**

.. code-block:: bash

   # List available ports on Linux/macOS
   ls -la /dev/tty*

   # List available ports on Windows
   MODE

**Permission Denied** (Linux/macOS)

.. code-block:: bash

   # Add user to dialout group
   sudo usermod -a -G dialout $USER
   # Log out and back in

Baud Rate Issues
----------------

Verify device baudrate:

.. code-block:: robot

   *** Test Cases ***
   Test Different Baud Rates
       FOR    ${baud}    IN    9600    115200    230400
           Log    Testing baud rate ${baud}
           Run Keyword And Ignore Error
           ...    Connect To Uart Port    /dev/ttyUSB0    baudrate=${baud}
           Run Keyword If    '${baud}' == '115200'
           ...    Send Command And Verify    help    Available commands
           Run Keyword And Ignore Error
           ...    Disconnect From Uart Port    /dev/ttyUSB0
       END

Response Timeout
----------------

Increase timeout for slow devices:

.. code-block:: robot

   Send Command And Verify    version    v1.0.0    timeout=30s

No Response
-----------

Verify device is connected and communicating:

.. code-block:: robot

   *** Test Cases ***
   Debug Connection
       Connect To Uart Port    /dev/ttyUSB0
       Log Uart Port    port=/dev/ttyUSB0
       Send Command And Verify    ${EMPTY}
       Log    Device should echo or respond

Setup and Teardown
==================

Automatic Cleanup
-----------------

.. code-block:: robot

   *** Settings ***
   Library    astra.uart.dut.Dut
   Test Teardown    Disconnect All Ports

   *** Keywords ***
   Disconnect All Ports
       Run Keyword And Ignore Error    Disconnect From Uart Port    /dev/ttyUSB0
       Run Keyword And Ignore Error    Disconnect From Uart Port    /dev/ttyUSB1

   *** Test Cases ***
   Test With Auto Cleanup
       Connect To Uart Port    /dev/ttyUSB0
       Send Command And Verify    help    Available commands

Device Communication Pattern
=============================

Recommended Pattern
-------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.uart.dut.Dut
   Test Setup         Connect To Device
   Test Teardown      Disconnect From Device

   *** Variables ***
   ${UART_PORT}       /dev/ttyUSB0
   ${BAUDRATE}        115200
   ${TIMEOUT}         10s

   *** Keywords ***
   Connect To Device
       Log    Connecting to ${UART_PORT}
       Connect To Uart Port    ${UART_PORT}    baudrate=${BAUDRATE}
       Sleep    1s

   Disconnect From Device
       Log    Disconnecting from ${UART_PORT}
       Disconnect From Uart Port    ${UART_PORT}

   Send Test Command
       [Arguments]    ${command}    ${expected}=${EMPTY}
       Send Command And Verify    ${command}    ${expected}    timeout=${TIMEOUT}

   *** Test Cases ***
   Device Responds To Help
       Send Test Command    help    Available commands

   Device Version Query
       Send Test Command    version    v

   Device Reset
       Send Test Command    reset

Best Practices
==============

1. **Always Disconnect** - Clean up connections in teardown
2. **Use Timeouts** - Set appropriate timeouts for slow devices
3. **Verify Responses** - Check for expected output or exceptions
4. **Handle Errors** - Use ``Run Keyword And Ignore Error`` when needed
5. **Log Communication** - Use ``Log Uart Port`` for debugging
6. **Multiple Ports** - Use aliases for clean multi-device code
7. **Configuration Variables** - Define port and baud rate as variables
8. **Flow Control** - Enable when device requires it

Next Steps
==========

- :doc:`creating_tests` - Test creation patterns
- :doc:`network_testing` - Network communication
- :doc:`../api/uart` - Full UART API reference
