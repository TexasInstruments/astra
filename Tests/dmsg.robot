*** Settings ***
Resource    Resources.resource

*** Test Cases ***
DMSG TEST CASE
    [Tags]    DMSG
    [Setup]    LINUX ENVIRONMENT SETUP
    DUT.EXPECT STRING AT UART PORT    j721e-evm login:     25
    DUT.SEND COMMAND AND VERIFY    root    root@j721e-evm:~#    50
    ${DMESG}    DUT.SEND COMMAND AND VERIFY    sudo dmesg    root@j721e-evm:~#    50
    Log    ${DMESG}
    [Teardown]    LINUX ENVIRONMENT TEARDOWN

