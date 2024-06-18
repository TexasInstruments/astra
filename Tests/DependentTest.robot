*** Settings ***
Resource    Resources.resource
Library    DependencyLibrary
Test Tags    Dependent

*** Test Cases ***
Depends on Failed Test
    Depends On Test    Failing Test
    Log    Will skip this logging


Depends on Passed Test
    Depends On Test    Passing Test
    Log    Test Pass

Depends on suite
    Depends On Suite    Dependency
    Log    This will be skipped as Suite failed