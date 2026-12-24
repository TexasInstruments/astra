#######
Network
#######

Network Library API Reference
=============================

Network testing utilities for embedded systems.

Ping
====

Module: ``astra.network.ethernet_interface.EthernetInterface``

Ping Dut
--------

.. code-block:: robot

   Ping Dut    ${destination}    count=4

Ping a network device.

**Arguments:**
  - ``destination`` (str): IP address to ping
  - ``count`` (int, optional): Number of packets (default: 4)

Set Dut For Network
-------------------

.. code-block:: robot

   Set Dut For Network    ${dut_ip}    ${gateway_ip}

Configure network device.

iPerf3
======

Module: ``astra.network.iperf3.IPerf3``

Start Iperf Server
------------------

.. code-block:: robot

   Start Iperf Server

Start iPerf3 server for bandwidth testing.

Send Iperf Client Command
--------------------------

.. code-block:: robot

   Send Iperf Client Command    ${target_ip}    bandwidth=5G

Send command to iPerf3 client.

Get Iperf Result
----------------

.. code-block:: robot

   ${result}=    Get Iperf Result

Get iPerf3 test results.

See Also
========

- :doc:`../guides/network_testing` - Network testing guide
