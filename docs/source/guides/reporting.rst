#########
Reporting
#########

ASTRA generates comprehensive test reports with logs, metrics, and visualizations.

Robot Framework Reports
=======================

Automatic HTML Reports
----------------------

Robot Framework automatically generates reports:

.. code-block:: bash

   robot tests/
   open log.html

Report Files
~~~~~~~~~~~~

After test execution, you get:

- ``log.html`` - Detailed test execution log
- ``report.html`` - Executive summary and pass/fail statistics
- ``output.xml`` - Machine-readable test results

View Logs
---------

Browse detailed execution logs:

.. code-block:: bash

   # macOS
   open log.html

   # Linux
   xdg-open log.html

   # Windows
   start log.html

The log includes:
  - Full test execution timeline
  - Keyword calls with arguments and returns
  - Log messages and debug output
  - Screenshots and performance metrics
  - Keyword documentation

Custom Output Directory
-----------------------

Save reports to a custom location:

.. code-block:: bash

   robot -d ./results tests/

Excel Reports
=============

Generate Excel Reports
----------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.utils.excel_reporter.ExcelReporter

   *** Test Cases ***
   Generate Report
       ${reporter}=    Create Excel Report    test_results.xlsx
       Add Test Result    ${reporter}    Test Name    PASS
       Add Test Result    ${reporter}    Another Test    FAIL
       Close Report    ${reporter}

Histogram Reports
=================

Visualize Performance Data
--------------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.utils.histogram_library.HistogramLibrary

   *** Test Cases ***
   Generate Histogram
       Save Histogram From File    latency_data.csv    output/latency.png

JIRA Integration
================

Report Results to JIRA
----------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.utils.jira_test_case_manager.JiraTestCaseManager

   *** Test Cases ***
   Report Test Result
       Create Jira Test Case    Test Case Name
       Update Jira Summary    My Test    Status: Passed

KPI Dashboard
=============

Publish Test Metrics
--------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.utils.kpi_dashboard_publisher.KpiTemplateManager

   *** Test Cases ***
   Send Test Data
       Set Api Endpoint    http://dashboard.example.com
       Set Template File    kpi_template.json
       Send Test Data To Dashboard

Logging Best Practices
======================

Add Strategic Logging
---------------------

.. code-block:: robot

   *** Test Cases ***
   Test With Logging
       Log    Starting device connection
       Connect To Device    /dev/ttyUSB0
       Log    Device connected successfully
       Send Command And Verify    test    success
       Log    Test command verified

Log Levels
~~~~~~~~~~

- ``INFO`` - General information (default)
- ``WARN`` - Warnings
- ``DEBUG`` - Detailed debug information
- ``TRACE`` - Very detailed trace information

.. code-block:: robot

   Log    Debug message    DEBUG
   Log    Trace message    TRACE

Detailed Logging
~~~~~~~~~~~~~~~~

Enable detailed logging during test run:

.. code-block:: bash

   robot --loglevel TRACE tests/

Report Tags
===========

Include Tag Information
-----------------------

.. code-block:: bash

   robot --include critical tests/
   robot --exclude slow tests/

Filter reports by tags to show only relevant results.

Report Arguments
================

Robot Framework Arguments
-------------------------

.. code-block:: bash

   # Custom output directory
   robot -d ./results tests/

   # Detailed logging
   robot --loglevel DEBUG tests/

   # Include/exclude tags
   robot --include smoke tests/
   robot --exclude manual tests/

   # Parallel execution
   robot --processes 4 tests/

   # Output format options
   robot --output output.xml tests/
   robot --log log.html tests/
   robot --report report.html tests/

Performance Metrics
===================

Measure Test Performance
------------------------

.. code-block:: robot

   *** Test Cases ***
   Performance Test
       ${start}=    Get Time    epoch
       Send Command And Verify    intensive_command    success
       ${end}=    Get Time    epoch
       ${duration}=    Evaluate    ${end} - ${start}
       Log    Execution time: ${duration} seconds

Integration Examples
====================

Full Reporting Pipeline
-----------------------

.. code-block:: robot

   *** Settings ***
   Library    astra.utils.excel_reporter.ExcelReporter
   Library    astra.utils.histogram_library.HistogramLibrary
   Test Setup         Log    ${TEST NAME} started
   Test Teardown      Log    ${TEST NAME} completed

   *** Variables ***
   ${OUTPUT_DIR}      ./test_results

   *** Test Cases ***
   Critical System Test
       [Tags]    critical    smoke
       Log    Running critical system test
       Send Command And Verify    health_check    OK

   Performance Test
       [Tags]    performance    p1
       Log    Running performance test
       Send Command And Verify    benchmark    complete

Best Practices
==============

1. **Add Context** - Use meaningful log messages
2. **Use Tags** - Organize results by test category
3. **Save Results** - Archive test reports for history
4. **Automate Reports** - Generate and publish automatically
5. **Performance Data** - Log timing and performance metrics
6. **Error Context** - Log state before failures
7. **Review Logs** - Check detailed logs for issues
8. **Trend Analysis** - Track performance over time

Report Analysis
===============

Analyzing Test Reports
---------------------

After tests complete:

1. **Open log.html** - Review detailed execution trace
2. **Check report.html** - View overall statistics
3. **Search logs** - Find specific keywords or errors
4. **Filter by tags** - Review category-specific results
5. **Performance metrics** - Analyze timing data

Next Steps
==========

- :doc:`creating_tests` - Write tests
- :doc:`../guides/uart_communication` - UART testing
- :doc:`../api/utilities` - Utilities API reference
