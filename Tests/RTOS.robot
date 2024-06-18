*** Settings ***
Resource    Resources.resource
Test Setup        TEST CASE SETUP ENVIRONMENT
Test Teardown     TEST CASE TEARDOWM ENVIRONMENT



*** Test Cases ***
FLASH UDMA APP IMAGE
    [Tags]    FLASHAPP IMAGE
    DUT.FLASH THROUGH UART    ${BINARY_FILE_PATH}
    DUT.EXPECT STRING AT UART PORT    Waiting for tifs.bin ...
    DUT.FLASH THROUGH UART    ${TIFFS_FILE_PATH}
    DUT.EXPECT STRING AT UART PORT    Waiting for multicore app ...
    DUT.FLASH THROUGH UART    ${APP_IMAGE_FILE_PATH}
    DUT.EXPECT STRING AT UART PORT    All tests have passed!!    10

