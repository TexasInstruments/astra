""" 
Utility keywords to perform fetching actions with JIRA
"""
import json
import requests
from requests.auth import HTTPBasicAuth
from dotenv import dotenv_values


from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3
from robot.result.model import TestSuite


@library(listener='SELF')
class JiraUtils(ListenerV3):
    """All the utilities for jira
    """
    # * --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False

    # * ---------USER KEYWORD METHODS

    @keyword('JIRA FETCH TEST')
    def jira_fetch_test(self, *args):
        """The JIRA FETCH TEST keyword allows you to fetch data from JIRA issues/test cases
           and utilise them to run tests.
           Accepts multiple JIRA ids as arguments
        
        Returns:
            list: List of jira test case data

        Raises:
            AssertionError: Fails if test id does not exist in JIRA

        Usage:
            JIRA FETCH TEST |   PTEST-5736  |   PTEST-1234
                -- Fetches test cases PTEST-5736 and PTEST-1234
                    and return list of the data in these test cases

        """
        self._verify_env_values()
        self.test_list = args

        for arg in args:
            self.test_response_list.append(requests.request(
                self.request_type,
                self.config["JIRA_BASE_URL"] + "issue/" + str(arg),
                auth=self.auth,
                headers=self.headers,
                timeout=self.jira_timeout
            ))
        for res in self.test_response_list:
            if res.status_code == 200:
                details_test_setup = res.json()['fields']['customfield_19800']
                print(f"*INFO* : Test setup data: {details_test_setup} \n")
            else:
                raise AssertionError("Testcase not found!")

        return self.test_response_list

    @keyword('JIRA FETCH TEST RUN')
    def jira_fetch_test_run(self, *args):
        """The JIRA FETCH TEST RUN keyword allows you to fetch a "test run" instead of a normal test
           and utilise them to run test cases.
           Accepts multiple JIRA IDs are arguments
        
            Returns:
                list: List of jira test run data

           Raises:
           AssertionError: Fails if test id does not exist in JIRA

           Usage:
            JIRA FETCH TEST |   PTEST-4404  |   PTEST-5740
                -- Fetches test runs PTEST-4404 and PTEST-5740
                    and return list of the data in these test runs

        """
        self._verify_env_values()
        self.test_run_list = args

        for arg in args:
            self.test_run_response_list.append(requests.request(
                self.request_type,
                self.config["JIRA_BASE_URL"] + "issue/" + str(arg),
                auth=self.auth,
                headers=self.headers,
                timeout=self.jira_timeout
            ))
        for res in self.test_run_response_list:
            if res.status_code == 200:
                print("*INFO* " + str(res.json()['fields']['description']))

        return self.test_run_response_list

    @keyword('JIRA UPDATE RESULTS')
    def jira_update_results(self):
        """The JIRA UPDATE RESULTS keyword allows you to update the results of the tests
           to JIRA as a comment. Automatically adds comments to both tests and test runs.

           Arguments:
           No args taken, makes use of arguments supplied in the "JIRA FETCH" family of keywords
           and appropriately updates the results

           Usage:
                JIRA UPDATE RESULTS
                    -- updates results of the test case on JIRA 
        """
        self.update_results = True

    # * ---------CLASS METHODS

    def __init__(self):
        self.config = dotenv_values(".env")

        self.update_results = False

        self.test_list = []
        self.test_run_list = []
        self.test_response_list = []
        self.test_run_response_list = []

        self.request_type = "GET"
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
        self.auth = HTTPBasicAuth(
            self.config["TI_JIRA_USER_ID"],
            self.config["TI_JIRA_API_KEY"])

        self.comment_payloads = {}
        self.comment_responses = []
        self.comment_update_request_type = "POST"
        self.jira_timeout = 10

    # * ---------PRIVATE METHODS

    def _verify_env_values(self):

        verify = requests.request(
            "GET",
            self.config["JIRA_BASE_URL"] + "dashboard/",
            auth=self.auth,
            headers=self.headers,
            timeout=self.jira_timeout
        )

        if verify.status_code == 404:
            raise AssertionError(
                """Fetching testcase(s) from JIRA failed as the base URL specified in
                                 the .env is not a valid base URL for JIRA.
                                 Change JIRA_BASE_URL and try again""")
        elif verify.status_code == 401:
            raise AssertionError(
                """Fetching testcase(s) from JIRA failed as user credentials
                                 specified in the .env file are not valid. Recheck your user id
                                 in TI_JIRA_USER_ID and your JIRA api key in TI_JIRA_API_KEY and 
                                 try again.
                                 """)

    def _update_results(self, loop_list, data: TestSuite, result: TestSuite): #pylint:disable = unused-argument

        for test in loop_list:
            self.comment_payloads[test] = json.dumps({
                "body": "Test Result : " + f"{result.status}"
            })

            self.comment_responses.append(requests.request(
                self.comment_update_request_type,
                self.config["JIRA_BASE_URL"] + "issue/" + test + "/comment",
                data=self.comment_payloads[test],
                headers=self.headers,
                auth=self.auth,
                timeout=self.jira_timeout
            ))

    # * ---------LISTNER METHODS

    def end_test(self, data: TestSuite, result: TestSuite):
        """
            Listener which runs when the test ends
        """
        if self.update_results:

            if len(self.test_response_list) == 0 & len(self.test_run_response_list) == 0:
                raise AssertionError("""Cannot update JIRA without initially fetching from JIRA
                                     Use the JIRA FETCH or JIRA FETCH TEST RUN keyword first""")

            if len(self.test_response_list) != 0:
                self._update_results(self.test_list, data, result)
            if len(self.test_run_response_list) != 0:
                self._update_results(self.test_run_list, data, result)

            for res in self.comment_responses:
                if res.status_code == 201:
                    print(
                        "*INFO* Testcase(s) updated successfully with test run information!")
                else:
                    raise AssertionError("Error while updating testcase(s)")
