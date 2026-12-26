""" 
Utility keywords to perform fetching actions with JIRA
"""
import json
import os
import requests
from requests.auth import HTTPBasicAuth
import csv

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
                self.fetch_request_type,
                self.config["JIRA_BASE_URL"] + "issue/" + str(arg),
                auth=self.auth,
                headers=self.headers,
                timeout=self.jira_timeout
            ))
        print("\n",type(self.test_response_list),"\n")
        for res in self.test_response_list:
            if res.status_code == 200:
                details_test_setup = res.json()['fields']['customfield_19800']
                issueType = res.json()['fields'] ['issuetype']
                print(f"*INFO* : Test setup data: {details_test_setup} \n {issueType}")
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
                self.fetch_request_type,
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

    @keyword('JIRA UPDATE BASE URL')
    def jira_update_base_url(self, new_url: str):
        """The JIRA UPDATE BASE URL keyword allows you to change the base URL to 
           the JIRA API(the base endpoint), which will be used for all further JIRA related
           keywords. Only the v2 API is currently supported, using the v3 API
           may possibly work but is not officially supported.

           Ensure that the URL ends with a trailing slash
           Correct URL : https://your-domain.atlassian.net/rest/api/2/
           Incorrect URL : https://your-domain.atlassian.net/rest/api/2
           *NOTE* The JIRA BASE URL has a default URL which works ONLY inside
           the Texas Instruments network

        Args:
            new_url (str): The new JIRA base url

        Usage:
            JIRA UPDATE BASE URL    https://your-domain.atlassian.net/rest/api/2/
            JIRA UPDATE BASE URL    https://jira.subdomain.com/rest/api/2/
        """

        try:
            old_url = self.config["JIRA_BASE_URL"]
            self.config["JIRA_BASE_URL"] = new_url
            print(f"*INFO* URL updated from {old_url} to {new_url}")
        except Exception as e:
            raise AssertionError(
                "Error while updating JIRA BASE URL, verify your input URL string") from e
    @keyword('JIRA UPDATE USER ID')
    def jira_update_user_id(self, new_user_id: str):
        """The JIRA UPDATE USER ID keyword allows you to update the USER ID which is 
           used to authenticate the request via Basic Auth.

        Args:
            new_user_id (str): The new JIRA user id to be used

        Usage:
            JIRA UPDATE USER ID    a3284625
            JIRA UPDATE USER ID    x1234567
        """

        try:
            old_user_id = self.config["JIRA_USER_ID"]
            self.config["JIRA_USER_ID"] = new_user_id
            self._update_auth()
            print(f"*INFO* User ID updated from {old_user_id} to {new_user_id}")
        except Exception as e:
            raise AssertionError("Error while updating JIRA USER ID") from e

    @keyword('JIRA UPDATE API KEY')
    def jira_update_api_key(self, new_api_key: str):
        """The JIRA UPDATE API KEY keyword allows you to update the JIRA api key whic is used
           to authenticate the request via basic auth. Ensure the api key being used has been
           issued to the correct user id.

           In order to create an API token for your account, do the following :
           1. Login to JIRA using your account
           2. Click 'Profile' on the right hand side top corner
           3. Select API Token Authentication from the drop down
           4. Generate/manage your API keys

        Args:
            new_api_key (str): The new API key to be used

        Usage:
            JIRA UPDATE API KEY    eqSKsLoL7KN1ytO2EKO0hsG2K7npATxOqtbgoE
        """

        try:
            self.config["JIRA_API_KEY"] = new_api_key
            self._update_auth()
        except Exception as e:
            raise AssertionError("Error while updating JIRA API KEY") from e

    # * ---------CLASS METHODS

    def __init__(self):
        self.config = {
            "JIRA_BASE_URL": os.environ.get("JIRA_BASE_URL", "https://jira.example.com/rest/api/2/"),
            "JIRA_USER_ID": os.environ.get("JIRA_USER_ID", ""),
            "JIRA_API_KEY": os.environ.get("JIRA_API_KEY", ""),
        }

        self.update_results = False

        self.test_list = []
        self.test_run_list = []
        self.test_response_list = []
        self.test_run_response_list = []

        self.fetch_request_type = "GET"
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
        self.auth = HTTPBasicAuth(
            self.config["JIRA_USER_ID"],
            self.config["JIRA_API_KEY"])

        self.comment_payloads = {}
        self.comment_responses = []
        self.comment_update_request_type = "POST"
        self.jira_timeout = 10

    def _update_auth(self):
        self.auth = HTTPBasicAuth(
            self.config["JIRA_USER_ID"],
            self.config["JIRA_API_KEY"])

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
                """Fetching testcase(s) from JIRA failed as the base URL
                                is not a valid base URL for JIRA.
                                Ensure that the URL is reachable in your network.
                                Change the base URL using the JIRA UPDATE BASE URL keyword
                                and try again""")
        elif verify.status_code == 401:
            raise AssertionError(
                """Fetching testcase(s) from JIRA failed as user credentials
                                 specified in the object is not valid. Recheck your user id and 
                                 JIRA API key. 
                                 Update them if necessary using the JIRA UPDATE USER ID
                                 and JIRA UPDATE API KEY keywords respectively.
                                 """)
        elif verify.status_code == 400:
            raise AssertionError(
                """Fetching testcase(s) from JIRA failed as the request was invalid
                                or malformed.
                                CONTACT THE MAINTAINERS IF THIS EXCEPTION IS RAISED"""
            )

    def _update_results(self, loop_list, data: TestSuite, result: TestSuite):  # pylint:disable = unused-argument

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

            if len(self.test_response_list) == 0 and len(self.test_run_response_list) == 0:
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
                


if __name__ == '__main__':
    # Offline verification of every Robot keyword and the end_test listener.
    # requests.request is mocked, so no network or credentials are needed.
    # Run with:  python3 jira_utils.py
    from types import SimpleNamespace
    from unittest import mock

    ok_response = mock.Mock(status_code=200)
    ok_response.json.return_value = {"fields": {
        "customfield_19800": "setup data",
        "issuetype": {"name": "Test Case"},
        "description": "run description"}}
    created_response = mock.Mock(status_code=201)
    not_found_response = mock.Mock(status_code=404)
    unauthorized_response = mock.Mock(status_code=401)
    test_result = SimpleNamespace(status="PASS")

    with mock.patch.dict(os.environ, {"JIRA_USER_ID": "env_user",
                                      "JIRA_API_KEY": "env_key"}):
        jira = JiraUtils()

    # __init__: credentials come from the environment only
    assert jira.config["JIRA_USER_ID"] == "env_user"
    assert jira.config["JIRA_API_KEY"] == "env_key"
    print("[PASS] __init__ reads credentials from environment")
    with mock.patch.dict(os.environ, {}, clear=True):
        assert JiraUtils().config["JIRA_API_KEY"] == ""
    print("[PASS] __init__ has no embedded credentials")

    # JIRA UPDATE BASE URL
    jira.jira_update_base_url("https://example.invalid/rest/api/2/")
    assert jira.config["JIRA_BASE_URL"] == "https://example.invalid/rest/api/2/"
    print("[PASS] JIRA UPDATE BASE URL")

    # JIRA UPDATE USER ID
    jira.jira_update_user_id("new_user")
    assert jira.config["JIRA_USER_ID"] == "new_user"
    assert jira.auth.username == "new_user"
    print("[PASS] JIRA UPDATE USER ID refreshes auth")

    # JIRA UPDATE API KEY
    jira.jira_update_api_key("new_key")
    assert jira.config["JIRA_API_KEY"] == "new_key"
    assert jira.auth.password == "new_key"
    print("[PASS] JIRA UPDATE API KEY refreshes auth")

    # JIRA FETCH TEST
    with mock.patch("requests.request", return_value=ok_response) as request_mock:
        fetched = jira.jira_fetch_test("TEST-1", "TEST-2")
    assert len(fetched) == 2
    assert jira.test_list == ("TEST-1", "TEST-2")
    assert all(call.kwargs["auth"] is jira.auth for call in request_mock.call_args_list)
    print("[PASS] JIRA FETCH TEST")

    # JIRA FETCH TEST RUN
    with mock.patch("requests.request", return_value=ok_response):
        runs = jira.jira_fetch_test_run("RUN-1")
    assert len(runs) == 1
    assert jira.test_run_list == ("RUN-1",)
    print("[PASS] JIRA FETCH TEST RUN")

    # JIRA FETCH TEST / TEST RUN: error paths
    with mock.patch("requests.request", return_value=not_found_response):
        try:
            JiraUtils().jira_fetch_test("TEST-1")
            raise RuntimeError("expected AssertionError for bad base URL")
        except AssertionError:
            print("[PASS] JIRA FETCH TEST raises on bad base URL")
    with mock.patch("requests.request", return_value=unauthorized_response):
        try:
            JiraUtils().jira_fetch_test_run("RUN-1")
            raise RuntimeError("expected AssertionError for bad credentials")
        except AssertionError:
            print("[PASS] JIRA FETCH TEST RUN raises on bad credentials")

    # JIRA UPDATE RESULTS and the end_test listener
    assert jira.update_results is False
    jira.jira_update_results()
    assert jira.update_results is True
    print("[PASS] JIRA UPDATE RESULTS")
    with mock.patch("requests.request", return_value=created_response) as request_mock:
        jira.end_test(None, test_result)
    posted = [call for call in request_mock.call_args_list if call.args[0] == "POST"]
    assert len(posted) == 3  # TEST-1, TEST-2 and RUN-1
    print("[PASS] end_test posts a comment for each fetched id")
    fresh = JiraUtils()
    fresh.jira_update_results()
    try:
        fresh.end_test(None, test_result)
        raise RuntimeError("expected AssertionError when nothing was fetched")
    except AssertionError:
        print("[PASS] end_test raises when nothing was fetched first")

    # Optional live check against the real server
    live_issue = os.environ.get("JIRA_TEST_ISSUE")
    if live_issue and os.environ.get("JIRA_USER_ID") and os.environ.get("JIRA_API_KEY"):
        live = JiraUtils()
        assert len(live.jira_fetch_test(live_issue)) == 1
        assert len(live.jira_fetch_test_run(live_issue)) == 1
        print("[PASS] LIVE: JIRA FETCH TEST and JIRA FETCH TEST RUN")
    else:
        print("[SKIP] live checks (set JIRA_USER_ID, JIRA_API_KEY, JIRA_TEST_ISSUE)")

    print("\nAll JiraUtils keyword checks passed")
