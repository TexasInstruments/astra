*** Settings ***
Resource    Resources.resource
Library           DependencyLibrary
Test Tags    Dependency

*** Test Cases ***
Passing Test
    Pass Execution    Purposefully passing test

Failing Test
    Fail    Purposefully Failing test
