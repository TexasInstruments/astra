############
Introduction
############

About ASTRA
===========

ASTRA (**A**\utomated **S**\ystem **T**\est **R**\obot **A**\pplication) is a powerful automation framework built on top of `Robot Framework <https://robotframework.org/>`_. It provides keyword-driven test automation with extensive support for embedded systems testing, hardware control, and network diagnostics.

The framework is designed for:

- **Embedded System Testing** - Test RTOS and Linux-based systems
- **Hardware Integration** - Control DUTs (Device Under Test) through UART, OpenOCD, and automation headers
- **Performance Testing** - Network diagnostics, stress testing, and performance measurement
- **Test Automation** - Keyword-driven test cases with minimal scripting
- **CI/CD Pipelines** - Integration with continuous integration and deployment workflows

Why ASTRA?
==========

Traditional testing frameworks often require extensive scripting and low-level programming. ASTRA changes this by providing:

**Keyword-Driven Approach**
  Write tests using intuitive keywords rather than complex code. Test logic is expressed in a human-readable format that both developers and test engineers can understand.

**Rich Library Ecosystem**
  ASTRA includes specialized libraries for:

  - UART communication and serial port handling
  - Network testing (ping, iperf3)
  - Hardware automation headers
  - OpenOCD debugging
  - JIRA integration
  - Excel reporting and histogram generation
  - Audio processing and measurement

**Extensible Architecture**
  Create custom keywords and libraries in Python following Robot Framework's extension mechanisms. Share libraries across test suites and projects.

**Comprehensive Reporting**
  Automatic HTML reports with detailed logs, test results, and powerful search and filtering capabilities. Export results to Excel and other formats.

**IDE Support**
  Develop tests in VS Code with RobotCode extension for syntax highlighting, autocomplete, and inline documentation. Optional RIDE GUI for graphical test editing.

Architecture
============

ASTRA is organized into several key modules:

**UART** (``astra.uart``)
  Serial communication with embedded devices. Support for multiple simultaneous ports, configurable baud rates, and both Linux and Windows platforms.

**Network** (``astra.network``)
  Network testing utilities including PING, iPerf3 for bandwidth measurement, and Ethernet interface management.

**OpenOCD** (``astra.openocd``)
  Debug probe integration via OpenOCD for GDB server management and board control. Support for multiple boards on one bench.

**West** (``astra.west``)
  Zephyr RTOS build system integration with live-streamed logging and Twister test runner integration.

**Automation Header** (``astra.automation_header``)
  Power measurement and DUT control through automation headers.

**Utilities** (``astra.utils``)
  Supporting functionality including JIRA integration, histogram generation, Excel reporting, KPI dashboard publishing, and more.

**Audio Processing** (``astra.audio_processing``)
  Audio measurement and manipulation with latency, SNR, THD analysis, and OctaCapture device support (Windows only).

Robot Framework Integration
============================

ASTRA is built on `Robot Framework <https://robotframework.org/>`_, an open-source test automation framework with:

- **Keyword-driven syntax** - Tests are written as sequences of keywords with arguments
- **Tabular syntax** - Test cases and keywords in readable table format
- **Multiple output formats** - HTML reports, XML output, plain text logs
- **Extensibility** - Create custom libraries in Python or Java
- **Variable support** - Parameterize tests with variables and fixtures
- **Tagging** - Organize and filter tests by tags
- **Parallel execution** - Run tests concurrently for faster feedback

ASTRA extends Robot Framework with domain-specific keywords for embedded systems and hardware testing.

Python Version Support
======================

ASTRA 3.0.0 requires Python 3.10 or newer:

- Python 3.10
- Python 3.11
- Python 3.12
- Python 3.13
- Python 3.14

Virtual environment usage is recommended to avoid conflicts with other packages.
