*** Settings ***
Resource    Resources.resource
Library     astra.uart.dut.Dut    AS    DUT2
Test Setup        TEST CASE SETUP ENVIRONMENT
Test Teardown     TEST CASE TEARDOWM ENVIRONMENT

*** Test Cases ***
MULTICORE LOGGING
    [Tags]    MULTICORE LOGGING
    DUT2.CONNECT TO UART PORT    ${MPU0_PORT}
    DUT.FLASH THROUGH UART    ${BINARY_FILE_PATH}
    DUT.EXPECT STRING AT UART PORT    Waiting for tifs.bin ...
    DUT.FLASH THROUGH UART    ${TIFFS_FILE_PATH}
    DUT.EXPECT STRING AT UART PORT    Waiting for multicore app ...
    ${APP_IMAGE_FILE_PATH}    Set Variable    /home/a510890/Desktop/Manual Test/udma_memcpy_testapp_freertos_mcu2_0_release.appimage
    DUT.FLASH THROUGH UART    ${APP_IMAGE_FILE_PATH}
    DUT.EXPECT STRING AT UART PORT    PASSED
    DUT2.EXPECT STRING AT UART PORT    All tests have passed!!    10