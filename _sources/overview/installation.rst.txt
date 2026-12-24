############
Installation
############

Prerequisites
=============

- **Python 3.10 or newer** - Check your Python version with ``python --version``
- **pip** - Python package manager (included with Python 3.4+)
- **Virtual environment** (recommended) - Isolate ASTRA dependencies from your system


Standard Installation
=====================

Using Virtual Environment (Recommended)
---------------------------------------

1. Create a virtual environment:

   .. code-block:: bash

      python -m venv .venv

2. Activate the environment:

   **Linux/macOS:**

   .. code-block:: bash

      source .venv/bin/activate

   **Windows:**

   .. code-block:: bash

      .\.venv\Scripts\activate

3. Install ASTRA:

   .. code-block:: bash

      pip install astra

.. note::

   After exiting the virtual environment with ``deactivate``, you must reactivate it to use ASTRA again.

Direct Installation
-------------------

If you prefer not to use a virtual environment:

.. code-block:: bash

   pip install astra

.. warning::

   Direct installation may cause conflicts with existing packages on your system.

Optional Features
=================

ASTRA supports optional extras for additional functionality:

Reports
-------

Histogram plots and Excel reports:

.. code-block:: bash

   pip install "astra[reports]"

Includes: numpy, matplotlib, openpyxl

Audio
-----

Audio measurement and analysis (Windows only):

.. code-block:: bash

   pip install "astra[audio]"

Includes: reports dependencies + scipy, sounddevice

.. note::

   Requires PortAudio and ASIO driver installed separately on Windows.

Vision
------

Image comparison utilities:

.. code-block:: bash

   pip install "astra[vision]"

Includes: numpy, opencv-python

Saleae
------

Saleae logic analyzer support:

.. code-block:: bash

   pip install "astra[saleae]"

Includes: logic2-automation

Multiple Extras
---------------

Install multiple extras together:

.. code-block:: bash

   pip install "astra[reports,vision,saleae]"

Verification
============

Verify the installation by running:

.. code-block:: bash

   astra --version

You should see the version number and welcome message.

VS Code Setup
=============

ASTRA works best with VS Code and a Robot Framework extension.

Install VS Code
---------------

Download and install `Visual Studio Code <https://code.visualstudio.com/>`_.

Install Robot Framework Extension
----------------------------------

ASTRA recommends the **RobotCode** extension:

.. code-block:: bash

   code --install-extension d-biehl.robotcode

Alternatively, install from the VS Code extension marketplace:

- **Name:** RobotCode - Robot Framework Support
- **ID:** d-biehl.robotcode
- **Publisher:** Daniel Biehl

.. warning::

   Only install one Robot Framework extension. Do not install both RobotCode and Robot Framework Language Server.

Opening a Test Suite
--------------------

Open your test suite folder in VS Code:

.. code-block:: bash

   astra                    # Opens current directory
   astra /path/to/tests     # Opens specific directory

This requires the ``code`` command on your PATH.

Troubleshooting
===============

Command Not Found
-----------------

If ``astra`` command is not found, ensure:

1. Virtual environment is activated (if using one)
2. ASTRA is installed: ``pip list | grep astra``
3. Python bin directory is on PATH

Import Errors
-------------

If you get ``ModuleNotFoundError`` for a library:

.. code-block:: python

   ModuleNotFoundError: No module named 'numpy'

Install the required extra:

.. code-block:: bash

   pip install "astra[reports]"

Upgrade Installation
====================

Upgrade ASTRA to the latest version:

.. code-block:: bash

   pip install --upgrade astra

Or upgrade with extras:

.. code-block:: bash

   pip install --upgrade "astra[reports,vision]"

Docker Installation
===================

A Docker container with all dependencies is available:

.. code-block:: bash

   docker build -t astra:latest docker/
   docker run -it --rm -v "$PWD":/workspace astra:latest

Build the container:

.. code-block:: bash

   ./docker/build_astra.sh

Start a container:

.. code-block:: bash

   ./docker/start_astra.sh

Next Steps
==========

After installation, see :doc:`quickstart` to create your first test suite.
