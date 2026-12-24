#################
Hardware Control
#################

Control hardware through ASTRA using automation headers, debug probes, and power measurement.

Overview
========

Hardware Control Features
-------------------------

- **Automation Headers** - Control DUT power and boot modes
- **OpenOCD Debug Probes** - Manage JTAG/SWD connections
- **Power Measurement** - Monitor device power consumption
- **GDB Server** - Remote debugging support
- **Multiple Boards** - Control multiple devices on one bench

Automation Header Basics
========================

Setup Automation Header
-----------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.automation_header.automation_header.AutomationHeader

   *** Test Cases ***
   Setup Device Control
       Set Dut    device1
       Log    Automation header configured for device1

Power Control
=============

Measure Power
-------------

Monitor device power consumption:

.. code-block:: robot

   *** Test Cases ***
   Measure Device Power
       Set Dut    device1
       ${power}=    Measure Power
       Log    Device power: ${power}

Boot Mode Control
-----------------

Set device boot mode:

.. code-block:: robot

   *** Test Cases ***
   Boot Mode Configuration
       Set Dut    device1
       Set Boot Mode    uart_bootloader

OpenOCD Integration
===================

Debug Probe Setup
-----------------

.. code-block:: robot

   *** Settings ***
   Library    astra.openocd.openocd_interface.OpenOCD

   *** Test Cases ***
   Setup Debug Probe
       Set Openocd Config    /path/to/openocd.cfg
       Start Gdb Server    port=3333
       Log    GDB server ready on port 3333
       Stop Gdb Server

Program Device
--------------

Program firmware via OpenOCD:

.. code-block:: robot

   *** Test Cases ***
   Program Firmware
       Set Openocd Config    openocd.cfg
       # Run OpenOCD commands to program device

Multiple Boards
===============

Control Multiple Devices
------------------------

Each board uses a unique adapter serial:

.. code-block:: robot

   *** Settings ***
   Library    astra.openocd.openocd_interface.OpenOCD    AS    board_a
   Library    astra.openocd.openocd_interface.OpenOCD    AS    board_b

   *** Test Cases ***
   Test Multiple Boards
       board_a.Set Openocd Config    openocd.cfg    adapter_serial=MG000321
       board_b.Set Openocd Config    openocd.cfg    adapter_serial=MG000322
       board_a.Start Gdb Server
       board_b.Start Gdb Server
       Log    Both GDB servers running

Best Practices
==============

1. **Set Automation Header** - Configure before tests
2. **Clean Up Resources** - Stop GDB servers after tests
3. **Timeout Management** - Set appropriate timeouts for operations
4. **Multi-Device** - Use aliases for multiple boards
5. **Error Recovery** - Handle probe disconnections

See Also
========

- :doc:`../api/automation_header` - Automation header API
- :doc:`../guides/uart_communication` - UART over serial
