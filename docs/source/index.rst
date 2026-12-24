################################
ASTRA Documentation
################################

**ASTRA** (**A**\utomated **S**\ystem **T**\est **R**\obot **A**\pplication) is an automation framework designed to elevate your testing processes and offer unprecedented efficiency and accuracy at your workbench.

ASTRA makes use of the highly extensible `Robot Framework <https://robotframework.org/>`_ and a rich ecosystem of libraries and keywords to run. Test cases can be written in `VS Code <https://code.visualstudio.com/>`_ with a Robot Framework extension or using `RIDE <https://github.com/robotframework/RIDE>`_.

.. toctree::
   :maxdepth: 2
   :caption: Getting Started

   overview/introduction
   overview/installation
   overview/quickstart

.. toctree::
   :maxdepth: 2
   :caption: User Guides

   guides/creating_tests
   guides/uart_communication
   guides/network_testing
   guides/hardware_control
   guides/reporting

.. toctree::
   :maxdepth: 2
   :caption: API Reference

   api/uart
   api/network
   api/automation_header
   api/utilities

.. toctree::
   :maxdepth: 2
   :caption: Contributing

   guides/development_setup
   guides/contributing

Key Features
============

- **User friendly interface** - Write tests in VS Code with syntax highlighting and autocomplete
- **Robust result reporting** - Comprehensive logs and reports with search and filtering
- **UART Communication** - Perform RTOS and Linux tests, flash binaries, and verify results
- **Hardware Control** - Communicate with Automation Header to control the DUT
- **Network Testing** - Perform network diagnostics and performance testing
- **Stress Testing** - Use FOR loops for extensive test scenarios
- **CI/CD Integration** - Seamless integration with existing environments and pipelines
- **JIRA Integration** - Fetch and update testcase results on JIRA

License
=======

Copyright (C) 2024 Texas Instruments Incorporated - https://www.ti.com

Refer to LICENSE file for details.
