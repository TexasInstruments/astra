# Saleae logic analyzer driver

`astra.external_devices.saleae.saleae_drv.SaleaeInAstra` controls a Saleae
logic analyzer through the Logic 2 desktop application. It is one class: a
Robot Framework library and a plain Python API. The constructor takes no
arguments; everything is set with keywords in the setup and closed in the
teardown.

## Install

1. Install Saleae Logic 2 from <https://www.saleae.com/downloads/>. ASTRA
   does not ship it; Logic 2 is used under Saleae's own terms.
2. `pip install astra[saleae]` (installs `logic2-automation`).
3. Connect the device and wire it to the DUT.

## The four groups

| Group | Keywords |
|-------|----------|
| Initiation | `SET SALEAE DEVICE SERIAL`, `SET SALEAE APP PATH`, `SET SALEAE PORT` (or `CONFIGURE SALEAE`), then `LAUNCH SALEAE BACKEND` |
| Configuration | `DEVICE CONFIG`, `CAPTURE CONFIG` |
| Functional | `START SALEAE CAPTURE`, `WAIT SALEAE CAPTURE`, `STOP SALEAE CAPTURE`, `SAVE SAL FILE`, `EXPORT RAW SALEAE DATA IN CSV/BINARY`, `ADD SPI/I2C/UART/SALEAE ANALYZER`, `EXPORT ANALYZER TABLE`, `READ ANALYZER TABLE`, `LOAD SALEAE CAPTURE`, `LIST SALEAE DEVICES`, one-shot `RUN ...` keywords |
| Deinitialization | `CLOSE SALEAE CAPTURE`, `STOP SALEAE BACKEND` |

`LAUNCH SALEAE BACKEND` checks the install first and fails with a message
naming what is missing. `STOP SALEAE BACKEND` is safe to call in a test, in a
teardown, or both; a listener also closes it at the end of the suite.

## Example

```robot
*** Settings ***
Library    astra.external_devices.saleae.saleae_drv.SaleaeInAstra    AS    SALEAE

*** Keywords ***
SALEAE SETUP
    SALEAE.SET SALEAE DEVICE SERIAL    ${SALEAE_SERIAL}
    SALEAE.SET SALEAE APP PATH    ${SALEAE_PATH}
    SALEAE.LAUNCH SALEAE BACKEND

SALEAE TEARDOWN
    SALEAE.STOP SALEAE BACKEND
```

Several devices on one host: import the library once per device
(`AS SALEAE_A`, `AS SALEAE_B`) and give each its own `SET SALEAE PORT`.

## Migration from the old driver

`START TIMED/DIGITAL/SPI/I2C/UART CAPTURE` and `START CAPTURE` are removed.
They ran the capture in a child process. Start the capture, act on the DUT,
then wait and export. For example, the AM62P boot-time suite called:

```robot
SALEAE.START DIGITAL CAPTURE    ${channels}    0    RISING    ${PATH_TO_LOG}    ${CAPTURE_DURATION}
# ... power on the DUT ...
```

which becomes:

```robot
SALEAE.LAUNCH SALEAE BACKEND
SALEAE.DEVICE CONFIG    channels=${channels}
SALEAE.CAPTURE CONFIG    Digital    trigger_channel=0    edge=RISING
...    after_trigger_seconds=${CAPTURE_DURATION}
SALEAE.START SALEAE CAPTURE
# ... power on the DUT ...
SALEAE.WAIT SALEAE CAPTURE    timeout=60
SALEAE.EXPORT RAW SALEAE DATA IN CSV    ${PATH_TO_LOG}
SALEAE.STOP SALEAE BACKEND
```

`CONFIGURE SALEAE    <serial>    <path>` still works unchanged. The edge
`FALING` is accepted but deprecated; use `FALLING`.

## Tests

No hardware is needed for the default tests; they use a simulated backend:

```
python saleae_drv.py
```

Hardware tests are written but disabled and have not been run. To enable them
once a device is connected:

```
SALEAE_HW_TESTS=1 SALEAE_SERIAL=<serial> SALEAE_LOGIC2_PATH=<path> \
    python saleae_drv.py --hw
```
