####
UART
####

UART Library API Reference
==========================

The UART library provides serial port communication with embedded devices.

Module
------

``astra.uart.dut.Dut``

Connection Management
=====================

Connect To Uart Port
--------------------

.. code-block:: robot

   Connect To Uart Port    ${port}    baudrate=115200

Connect to a serial port with specified settings.

**Arguments:**
  - ``port`` (str): Serial port path (e.g., /dev/ttyUSB0 or COM1)
  - ``baudrate`` (int, optional): Baud rate (default: 115200)
  - ``bytesize`` (int, optional): Data bits (default: 8)
  - ``parity`` (str, optional): Parity (N/E/O, default: N)
  - ``stopbits`` (int, optional): Stop bits (default: 1)
  - ``xonxoff`` (bool, optional): XON/XOFF flow control
  - ``rtscts`` (bool, optional): RTS/CTS flow control

Disconnect From Uart Port
--------------------------

.. code-block:: robot

   Disconnect From Uart Port    ${port}

Close connection to serial port.

**Arguments:**
  - ``port`` (str): Serial port to disconnect

Communication
==============

Send Command And Verify
-----------------------

.. code-block:: robot

   Send Command And Verify    ${command}    ${expected}    timeout=10s

Send command and optionally verify response.

**Arguments:**
  - ``command`` (str): Command to send
  - ``check_string`` (str, optional): Expected response
  - ``timeout`` (str, optional): Timeout in seconds
  - ``exact_match`` (bool, optional): Use exact matching instead of regex

Expect String At Uart Port
---------------------------

.. code-block:: robot

   Expect String At Uart Port    ${string}    timeout=30s    exact_match=False

Wait for specific string in serial output.

**Arguments:**
  - ``string`` (str): String to expect
  - ``port`` (str, optional): Serial port
  - ``timeout`` (str, optional): Timeout in seconds
  - ``exact_match`` (bool, optional): Use exact matching

Send Linux Command And Verify
------------------------------

.. code-block:: robot

   Send Linux Command And Verify    ${port}    ${command}    ${expected}

Execute Linux command on device and verify output.

File Operations
===============

Send File Through Uart
----------------------

.. code-block:: robot

   Send File Through Uart    ${port}    ${file_path}    timeout=300

Download file from device via XModem.

Get File Checksum
-----------------

.. code-block:: robot

   ${checksum}=    Get File Checksum    ${port}    ${file_path}

Get MD5 checksum of file on device.

Flash Operations
================

Flash Through Uart
-------------------

.. code-block:: robot

   Flash Through Uart    ${port}    ${binary}    timeout=600

Flash firmware binary through UART.

Logging
=======

Log Uart Port
-------------

.. code-block:: robot

   Log Uart Port    port=/dev/ttyUSB0

Log all communication on serial port.

Configuration
=============

Set Uart Port
-------------

.. code-block:: robot

   Set Uart Port    ${port}    ${baudrate}    ${bytesize}    ${parity}    ${stopbits}

Configure serial port settings.

See Also
========

- :doc:`../guides/uart_communication` - UART usage guide
- :doc:`../guides/creating_tests` - Test creation
