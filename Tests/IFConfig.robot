*** Settings ***
Resource    Resources.resource

*** Test Cases ***
IFCONFIG TEST CASE
    [Tags]    IFCONFIG
    [Setup]    LINUX ENVIRONMENT SETUP
    DUT.EXPECT STRING AT UART PORT    j721e-evm login:     25
    DUT.SEND COMMAND AND VERIFY    root    root@j721e-evm:~#    50 
    DUT.SEND COMMAND AND VERIFY    ifconfig    root@j721e-evm:~#    50
    [Teardown]    LINUX ENVIRONMENT TEARDOWN
