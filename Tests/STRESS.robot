*** Settings ***
Resource          Resources.resource
Variables         Variables.yaml
Library    Dialogs


*** Test Cases ***
Parameterised IF
    [Tags]    Parameterised
    Run Keyword If    '${string}'=='PASS'
    ...    Pass Execution    Console pass message
...     ELSE
    ...    Skip

FOR LOOP Test Cases
    Set Global Variable    ${var}    1
    FOR    ${counter}    IN RANGE    1    10    1
        Run Keyword And Continue On Failure    STRESS APPLICATION    ${var}
        ${var}=    Evaluate    ${var}+1
    END

*** Keywords ***
STRESS APPLICATION
    [Arguments]    ${var}
    Log    ${var}
    IF    ${var}==2
        Pause Execution
    END
    Return From Keyword
