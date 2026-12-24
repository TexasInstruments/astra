#################
Network Testing
#################

ASTRA provides network testing capabilities including ping, bandwidth measurement, and Ethernet interface management.

Overview
========

Network Testing Features
------------------------

- **Ping Utility** - Verify device connectivity
- **Bandwidth Testing** - Measure network performance with iPerf3
- **Ethernet Interface** - Configure and manage network interfaces
- **Multiple Platforms** - Support for Linux, macOS, and Windows

Basic Network Test
==================

Ping Device
-----------

.. code-block:: robot

   *** Settings ***
   Library    astra.network.ethernet_interface.EthernetInterface

   *** Test Cases ***
   Ping Network Device
       Set Dut For Network    192.168.1.100    192.168.1.1
       Ping Dut    8.8.8.8    count=4

Arguments:
  - ``dut_ip`` - Device IP address
  - ``gateway_ip`` - Gateway IP address
  - ``destination`` - IP to ping
  - ``count`` - Number of ping packets (default: 4)

Bandwidth Testing
=================

iPerf3 Testing
--------------

Measure network performance:

.. code-block:: robot

   *** Settings ***
   Library    astra.network.iperf3.IPerf3

   *** Test Cases ***
   Test Network Bandwidth
       Set Dut For Iperf    192.168.1.100
       Start Iperf Server
       Send Iperf Client Command    bandwidth_result=5G
       ${result}=    Get Iperf Result
       Log    Bandwidth: ${result}

Stress Testing
==============

Network Stress Tests
--------------------

Run sustained network tests:

.. code-block:: robot

   *** Test Cases ***
   Network Stress Test
       Set Dut For Network    192.168.1.100    192.168.1.1
       FOR    ${i}    IN RANGE    100
           Ping Dut    8.8.8.8    count=1
       END

Performance Monitoring
======================

Monitor Network Performance
---------------------------

.. code-block:: robot

   *** Test Cases ***
   Monitor Network Performance
       Set Dut For Network    192.168.1.100    192.168.1.1
       FOR    ${iteration}    IN RANGE    10
           Ping Dut    8.8.8.8    count=1
           Log    Ping iteration ${iteration} complete
           Sleep    5s
       END

Error Handling
==============

Handle Network Failures
-----------------------

.. code-block:: robot

   *** Test Cases ***
   Handle Connection Failure
       Set Dut For Network    192.168.1.100    192.168.1.1
       Run Keyword And Ignore Error    Ping Dut    10.0.0.1
       Log    Device may be unreachable

Best Practices
==============

1. **Verify Connectivity First** - Ping before complex tests
2. **Use Realistic Scenarios** - Test actual network conditions
3. **Monitor Performance** - Track bandwidth and latency
4. **Handle Timeouts** - Set appropriate timeouts
5. **Clean Up** - Properly close connections

See Also
========

- :doc:`../api/network` - Network library API reference
- :doc:`creating_tests` - Test creation guide
