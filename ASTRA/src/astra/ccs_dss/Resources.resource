*** Settings ***
Library    astra.uart.dut.Dut    AS    DUT
Library    astra.automation_header.automation_header.AutomationHeader    AS    AUTOMATION HEADER
Library    astra.utils.jira_utils.JiraUtils    AS    JIRA
Library    astra.ccs_dss.dss.DSS    AS    DSS


*** Variables ***
${BINARY_FILE_PATH}    C:\Users\a0510831\Desktop\midterm_notes.txt
${TIFFS_FILE_PATH}    C:\Users\a0510831\Desktop\midterm_notes.txt
${APP_IMAGE_FILE_PATH}    C:\Users\a0510831\Desktop\midterm_notes.txt

${MCU1_PORT}	COM5
${MPU0_PORT}	COM6
${ACM0_PORT}       qwerty
${DUT_TYPE}       j721e-evm
${AUTOMATION_HEADER}    msp432
${CCXML_PATH}    /home/platsw/ti/CCSTargetConfigurations/am64x_evm_gp_2.ccxml
${FREERTOS_OUTPUT_FILE_PATH}    /home/platsw/workspace_v12/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64/Debug/gpio_led_blink_am64x-sk_a53ss0-0_freertos_gcc-aarch64.out
${NORTOS_OUTPUT_FILE_PATH}    /home/platsw/workspace_v12/gpio_led_blink_am64x-evm_a53ss0-0_nortos_gcc-aarch64/Debug/gpio_led_blink_am64x-evm_a53ss0-0_nortos_gcc-aarch64.out
${CORE_NAME}    CortexA53_0
${DEBUG_PROBE}    Texas Instruments XDS110 USB Debug Probe_0
${DSS_LOG_PATH}    ccs_test.log



*** Keywords ***
TEST CASE SETUP ENVIRONMENT
    DUT.CONNECT TO UART PORT    ${MCU1_PORT}

TEST CASE TEARDOWM ENVIRONMENT
    DUT.DISCONNECT FROM UART PORT    ${MCU1_PORT}

DSS TEST SETUP ENVIRONMENT
    Log    "SETUP"

DSS TEST TEARDOWN ENVIRONMENT
    DSS.DEBUGGER TERMINATE


LINUX ENVIRONMENT SETUP
    AUTOMATION HEADER.SET AUTOMATION HEADER    ${AUTOMATION_HEADER}
    AUTOMATION HEADER.CONNECT TO UART PORT    ${ACM0_PORT}
    AUTOMATION HEADER.POWER ON
    AUTOMATION HEADER.SET DUT    ${DUT_TYPE}
    AUTOMATION HEADER.SET BOOT MODE    mmc
    AUTOMATION HEADER.POWER OFF
    AUTOMATION HEADER.POWER ON
    DUT.CONNECT TO UART PORT    ${MPU0_PORT}

LINUX ENVIRONMENT TEARDOWN
    DUT.DISCONNECT FROM UART PORT    ${MPU0_PORT}
    AUTOMATION HEADER.POWER OFF
    AUTOMATION HEADER.DISCONNECT FROM UART PORT    ${ACM0_PORT}