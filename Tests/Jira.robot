*** Settings ***
Resource    Resources.resource

*** Variables ***
@{JIRA_TEST_IDS}

*** Test Cases ***
JIRA fetch and update test case
    [Tags]    JIRA
    JIRA.JIRA FETCH TEST    PTEST-5736
    JIRA.JIRA FETCH TEST RUN    PTEST-5740
    [Teardown]    JIRA.JIRA UPDATE RESULTS


    
    
    



