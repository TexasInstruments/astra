#################
Automation Header
#################

Automation Header API Reference
===============================

Control DUT through automation headers for power and boot mode management.

Module: ``astra.automation_header.automation_header.AutomationHeader``

Configuration
=============

Set Dut
-------

.. code-block:: robot

   Set Dut    ${device_name}

Configure automation header for specified device.

Power Management
================

Measure Power
-------------

.. code-block:: robot

   ${power}=    Measure Power

Measure device power consumption.

**Returns:** Power measurement result

Boot Mode Control
=================

Set Boot Mode
-------------

.. code-block:: robot

   Set Boot Mode    ${boot_mode}

Set device boot mode (e.g., uart_bootloader, normal).

**Arguments:**
  - ``boot_mode`` (str): Boot mode to set

See Also
========

- :doc:`../guides/hardware_control` - Hardware control guide
