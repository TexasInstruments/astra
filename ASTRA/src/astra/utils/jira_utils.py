""" 
Utility keywords to perform fetching actions with JIRA
"""
import json
import requests
from requests.auth import HTTPBasicAuth
import csv
import shutil
from tempfile import NamedTemporaryFile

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
                details_test_setup = res.json()['fields']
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
            print(
                f"*INFO* User ID updated from {old_user_id} ti {new_user_id}")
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
        except Exception as e:
            raise AssertionError("Error while updating JIRA API KEY") from e

    # * ---------CLASS METHODS

    def __init__(self):
        self.config = {"JIRA_BASE_URL": "https://jira.itg.ti.com/rest/api/2/",
                       "JIRA_USER_ID": "a0503470",
                       "JIRA_API_KEY": "GUDIhpmeYPsOBobSpNI7bRb024Ppcsvu8eQ5NT"}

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
                
    def create_test_case(self):
        
        #https://developer.atlassian.com/server/jira/platform/rest/v10000/api-group-issue/#api-api-2-issue-bulk-post-request-body
        #http://localhost:8080/rest/api/2/issue/createmeta?projectKeys=JRA&issuetypeNames=Bug&expand=projects.issuetypes.fields

        response = requests.request(
                "POST",
                self.config["JIRA_BASE_URL"] + "issue/",
                auth=self.auth,
                headers=self.headers,
                timeout=self.jira_timeout,
                json={"fields":{"project":{"id": "49214"},
                                 "issuetype":{"name": "Test Case","id": "12200"}, #This is the test case same way ID needs to be figured for Req
                                 "summary": "[NW_AM64_TEST]- test case creation",
                                 "description": "Creating Test Case with Json via REST API",
                                 "priority":{"id":"3"},
                                 "labels":["NET_TEST"],
                                 "reporter":{"name":"a0503470"},
                                 "customfield_23300": {"id": "41500"}
                                }
                      }
                
                #{"project":{"id": 49214},"summary": "[NW_AM64_TEST]- test case creation","description": "Creating Test Case with Json via REST API","priority":"P1-Urgent","issuetype": {"name": "Test Case","id": 12200}}
            )
        #print(json.dumps(json.loads(response.text),indent=4,separators=(",", ": "),sort_keys=True))
        print(json.dumps(json.loads(response.text),separators=(",", ": "),sort_keys=True, indent=4))
    
    def read_csv_file_into_json(self, csvfilepath:str):
        
        self.Csv2JsonData={}
        
        with open(csvfilepath, 'r', encoding='utf-8') as csvf:
            
            self.Csv2JsonData = csv.DictReader(csvf)
            
            for data in self.Csv2JsonData:
                print(f"{data['Requirement Summary']}\n")        
        return 0
    
    def update_rw_csvfile_with_testcase_jiraid(self,csvfilepath:str):
        
        temp = NamedTemporaryFile(mode='w', delete=False)
        headers=['S.No', 'Requirement Summary', 'Requirement', 'Test Case Summary', 'Test Cases', 'Test Type', 'Steps to Verify', 'Automation Status', 'PassCriteria', 'Result']
        
        with open(csvfilepath, 'r') as csvfile, temp:
            read = csv.DictReader(csvfile, fieldnames=headers)
            write = csv.DictWriter(temp, fieldnames=headers)
            #print("Outside...\n")
            S_No=1
            for rowdata in read:
                #print("Inside For...\n")
                if (rowdata['Requirement Summary']!=None):
                    #print("Updating S.No with same data \n")
                    print(rowdata['Requirement Summary'])
                    #rowdata = {'S.No': S_No, 'Requirement Summary': rowdata['Requirement Summary'], 'Requirement': '', 'Test Case Summary': '', 'Test Cases': '', 'Test Type': '', 'Steps to Verify': '', 'Automation Status': '', 'PassCriteria': '', 'Result': ''}
                    #print(f"Updating row data with Requirement Summary as {rowdata['Requirement Summary']}\n")
                    #write.writerow(rowdata)
                    #S_No+=1
                    
        #shutil.move(temp.name, csvfilepath)
        
        return 0
    
    def get_issue_type(self):
        
        response = requests.request(
                "GET",
                #"https://jira.itg.ti.com/rest/api/2/issue/createmeta/49214/issuetypes/12200",
                "https://jira.itg.ti.com/rest/api/2/issue/SYSTEST-13",
                auth=self.auth,
                headers=self.headers
            )
        
        #print(json.dumps(json.loads(response.text), sort_keys=True, indent=4, separators=(",", ": ")))
        print(json.dumps(json.loads(response.text),indent=4,separators=(",", ": "),sort_keys=True))
        
        pass

if __name__ == '__main__':
    
    JRAPI = JiraUtils()
    
    #JRAPI.jira_fetch_test('SYSTEST-13')
    #JRAPI.get_issue_type()
    
    #JRAPI.create_test_case()
    
    #JRAPI.read_csv_file_into_json('/home/prudhvi/Documents/AM64_EVM/P0.csv')
    print(JRAPI.update_rw_csvfile_with_testcase_jiraid('/home/prudhvi/Documents/AM64_EVM/P0.csv'))
    
    

