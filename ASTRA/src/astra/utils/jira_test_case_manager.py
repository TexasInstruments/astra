#!/usr/bin/env python3
"""
JIRA Test Case Manager - Robot Framework Library

Create and update JIRA test cases and keep them in step with the Robot
Framework test files that implement them.

The library holds no server-specific values. The project, issue type and any
custom fields of your JIRA instance are given in a settings dictionary, with
the SET JIRA TEST CASE CONFIG keyword, a JSON file named by the environment
variable JIRA_TEST_CASE_CONFIG, or both (the keyword wins). Connection details
(base URL, user, API key) come from astra.utils.jira_utils.JiraUtils, that is
the environment variables JIRA_BASE_URL, JIRA_USER_ID and JIRA_API_KEY.

Settings (all optional, but a project is needed to create issues):

    project_key       Project key, for example PROJ.
    project_id        Numeric project id, used when no project_key is given.
    issue_type        Issue type name. Defaults to "Test Case".
    issue_type_id     Issue type id, used instead of the name when given.
    priority          Priority name. Left out of the request when not set.
    reporter          Reporter user name. Left out when not set, in which case
                      JIRA uses the user the API key belongs to.
    platform_field    Id of a custom field that holds the platform, for example
                      customfield_10100. Left out when not set.
    platform_options  Mapping of platform name to the option id of that custom
                      field. When set, only these platform names are accepted.
    extra_fields      Any other fields to send on creation, as a dictionary of
                      field id to value, for example {"components": [...]}.
    default_labels    Labels added to every new test case besides the platform.

Example JSON file:

    {
      "project_key": "PROJ",
      "issue_type": "Test Case",
      "platform_field": "customfield_10100",
      "platform_options": {"BOARD_A": "20001", "BOARD_B": "20002"}
    }

Usage in Robot Framework:
    Library    astra.utils.jira_test_case_manager.JiraTestCaseManager

Example:
    SET JIRA TEST CASE CONFIG    project_key=PROJ
    ${jira_id}=    Create JIRA Test Case    BOARD_A - Stress Test    BOARD_A
    Update Robot File With JIRA ID    ${TEST_FILE}    ${TEST_NAME}    ${jira_id}
    Update JIRA Description From Robot File    ${jira_id}    ${TEST_FILE}    ${TEST_NAME}
"""

import json
import os
import re
from typing import Dict, List, Optional

import requests
from robot.api.deco import keyword, library

from astra.utils.jira_utils import JiraUtils

_SETTINGS_DEFAULTS = {
    "project_key": None,
    "project_id": None,
    "issue_type": "Test Case",
    "issue_type_id": None,
    "priority": None,
    "reporter": None,
    "platform_field": None,
    "platform_options": {},
    "extra_fields": {},
    "default_labels": [],
}


@library(scope='GLOBAL', version='1.0.0')
class JiraTestCaseManager:
    """
    Robot Framework library for managing JIRA test cases.

    Provides keywords for creating, updating, and synchronizing JIRA test cases
    with Robot Framework test files. Handles summaries, descriptions, platform
    fields, labels, and tags. Nothing in the library is specific to one JIRA
    server; see the module documentation for the settings it takes.
    """

    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_VERSION = '1.0.0'

    def __init__(self):
        """Initialize JIRA Test Case Manager."""
        self.jira_utils = JiraUtils()
        self.settings = {key: (value.copy() if isinstance(value, (dict, list)) else value)
                         for key, value in _SETTINGS_DEFAULTS.items()}
        self._last_created_id = None
        self._last_error = None
        config_file = os.environ.get("JIRA_TEST_CASE_CONFIG")
        if config_file:
            self._apply_settings(self._load_settings_file(config_file))

    # =========================================================================
    # SETTINGS
    # =========================================================================

    @keyword('Set JIRA Test Case Config')
    def set_jira_test_case_config(
        self,
        config_file: Optional[str] = None,
        project_key: Optional[str] = None,
        project_id: Optional[str] = None,
        issue_type: Optional[str] = None,
        issue_type_id: Optional[str] = None,
        priority: Optional[str] = None,
        reporter: Optional[str] = None,
        platform_field: Optional[str] = None,
        platform_options=None,
        extra_fields=None,
        default_labels=None
    ) -> None:
        """
        Set the JIRA settings used to create and read test cases.

        Only the arguments that are given change a setting, so the keyword can
        be called more than once. A JSON file is read first, then the other
        arguments are applied over it.

        Arguments:
            config_file: Path of a JSON file holding any of the settings below
            project_key: Project key, for example PROJ
            project_id: Numeric project id (used when no project_key is set)
            issue_type: Issue type name (default: Test Case)
            issue_type_id: Issue type id (used instead of the name when set)
            priority: Priority name (not sent when not set)
            reporter: Reporter user name (not sent when not set)
            platform_field: Custom field id that holds the platform
            platform_options: Dictionary of platform name to option id of that field
            extra_fields: Dictionary of further fields to send on creation
            default_labels: List (or comma-separated string) of labels for every new test case

        Example:
            | Set JIRA Test Case Config | project_key=PROJ |
            | Set JIRA Test Case Config | config_file=jira_settings.json | priority=Medium |
        """
        new_settings = {}
        if config_file:
            new_settings.update(self._load_settings_file(config_file))
        given = {
            "project_key": project_key, "project_id": project_id,
            "issue_type": issue_type, "issue_type_id": issue_type_id,
            "priority": priority, "reporter": reporter,
            "platform_field": platform_field, "platform_options": platform_options,
            "extra_fields": extra_fields, "default_labels": default_labels,
        }
        new_settings.update({k: v for k, v in given.items() if v is not None})
        self._apply_settings(new_settings)

    # =========================================================================
    # JIRA TEST CASE CREATION
    # =========================================================================

    @keyword('Create JIRA Test Case')
    def create_jira_test_case(
        self,
        summary: str,
        platform: str,
        labels: Optional[List[str]] = None,
        description: Optional[str] = None,
        test_name: Optional[str] = None
    ) -> str:
        """
        Create a new JIRA test case with specified details.

        Creates the issue through the JIRA REST API using the settings given
        with SET JIRA TEST CASE CONFIG.

        Arguments:
            summary: Test case summary/title
            platform: Platform name. When platform_options is set it must be one of its names
            labels: Optional list of labels (default: the platform and the default_labels setting)
            description: Optional test case description
            test_name: Optional Robot Framework test case name

        Returns:
            JIRA issue key (e.g., PROJ-1234)

        Raises:
            RuntimeError: No project is configured, or JIRA did not create the issue
            ValueError: The platform is not one of the configured platform_options

        Example:
            | ${jira_id}= | Create JIRA Test Case | BOARD_A - Stress Test | BOARD_A |
            | ${jira_id}= | Create JIRA Test Case | BOARD_A - Install | BOARD_A | labels=BOARD_A,SMOKE |
        """
        project = self._project_field()
        platform_option_id = self._platform_option_id(platform)

        if labels is None:
            labels = [platform] + list(self.settings["default_labels"])
        elif isinstance(labels, str):
            labels = [label.strip() for label in labels.split(',')]

        if description is None and test_name:
            description = f"Test case for {test_name}"
        elif description is None:
            description = f"Test case: {summary}"

        issue_type = ({"id": self.settings["issue_type_id"]} if self.settings["issue_type_id"]
                      else {"name": self.settings["issue_type"]})
        fields = {
            "project": project,
            "issuetype": issue_type,
            "summary": summary,
            "description": description,
            "labels": labels,
        }
        if self.settings["priority"]:
            fields["priority"] = {"name": self.settings["priority"]}
        if self.settings["reporter"]:
            fields["reporter"] = {"name": self.settings["reporter"]}
        if self.settings["platform_field"] and platform_option_id:
            fields[self.settings["platform_field"]] = [{"id": platform_option_id}]
        fields.update(self.settings["extra_fields"])

        try:
            response = self._request("POST", "issue/", json={"fields": fields})
        except requests.RequestException as exc:
            self._last_error = f"Could not reach JIRA: {exc}"
            raise RuntimeError(f"Error creating JIRA test case: {exc}") from exc

        if response.status_code != 201:
            self._last_error = f"Failed to create JIRA: {response.status_code} - {response.text}"
            raise RuntimeError(f"Error creating JIRA test case: {self._last_error}")
        jira_id = response.json()['key']
        self._last_created_id = jira_id
        return jira_id

    @keyword('Create JIRA Test Case Direct')
    def create_jira_test_case_direct(self, test_info: Dict) -> str:
        """
        Create JIRA test case from a test info dictionary.

        Arguments:
            test_info: Dictionary with keys: summary, platform, and optionally test_name, labels

        Returns:
            JIRA issue key

        Example:
            | ${test_info}= | Create Dictionary | summary=BOARD_A Test | platform=BOARD_A | test_name=BOARD_A_TEST |
            | ${jira_id}= | Create JIRA Test Case Direct | ${test_info} |
        """
        return self.create_jira_test_case(
            summary=test_info['summary'],
            platform=test_info['platform'],
            labels=test_info.get('labels'),
            test_name=test_info.get('test_name')
        )

    # =========================================================================
    # JIRA UPDATES
    # =========================================================================

    @keyword('Update JIRA Summary')
    def update_jira_summary(self, jira_id: str, new_summary: str) -> bool:
        """
        Update JIRA test case summary.

        Arguments:
            jira_id: JIRA issue key (e.g., PROJ-1234)
            new_summary: New summary text

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${success}= | Update JIRA Summary | PROJ-1234 | BOARD_A - Updated Summary |
        """
        return self._update_fields(jira_id, {"summary": new_summary})

    @keyword('Update JIRA Description')
    def update_jira_description(self, jira_id: str, description: str) -> bool:
        """
        Update JIRA test case description.

        Arguments:
            jira_id: JIRA issue key
            description: New description text

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${success}= | Update JIRA Description | PROJ-1234 | New test description |
        """
        return self._update_fields(jira_id, {"description": description})

    @keyword('Update JIRA Platform Field')
    def update_jira_platform_field(self, jira_id: str, platform: str) -> bool:
        """
        Update the platform custom field of a JIRA test case.

        Needs platform_field in the settings.

        Arguments:
            jira_id: JIRA issue key
            platform: Platform name. When platform_options is set it must be one of its names

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Raises:
            ValueError: The platform is not one of the configured platform_options

        Example:
            | ${success}= | Update JIRA Platform Field | PROJ-1234 | BOARD_A |
        """
        option_id = self._platform_option_id(platform)
        if not self.settings["platform_field"] or not option_id:
            self._last_error = ("No platform_field and platform_options are configured; "
                                "use SET JIRA TEST CASE CONFIG")
            return False
        return self._update_fields(
            jira_id, {self.settings["platform_field"]: [{"id": option_id}]})

    @keyword('Update JIRA Labels')
    def update_jira_labels(self, jira_id: str, labels: List[str]) -> bool:
        """
        Update JIRA test case labels.

        Arguments:
            jira_id: JIRA issue key
            labels: List of labels or comma-separated string

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${labels}= | Create List | BOARD_A | P1 | AUTOMATION |
            | ${success}= | Update JIRA Labels | PROJ-1234 | ${labels} |
            | ${success}= | Update JIRA Labels | PROJ-1234 | BOARD_A,P1,AUTOMATION |
        """
        if isinstance(labels, str):
            labels = [label.strip() for label in labels.split(',')]
        return self._update_fields(jira_id, {"labels": labels})

    # =========================================================================
    # ROBOT FILE OPERATIONS
    # =========================================================================

    @keyword('Update Robot File With JIRA ID')
    def update_robot_file_with_jira_id(
        self,
        file_path: str,
        test_name: str,
        jira_id: str,
        tags_line: Optional[int] = None
    ) -> bool:
        """
        Update Robot Framework file with JIRA ID in [Tags] and [Documentation].

        In the [Tags] line the placeholders PROJ- and PROJ-XXX (PROJ being the
        project part of the JIRA ID) are replaced by the ID; an ID already
        there is left alone. A "JIRA link:" line in [Documentation] is updated,
        or added when missing.

        Arguments:
            file_path: Path to Robot Framework file
            test_name: Test case name
            jira_id: JIRA issue key
            tags_line: Optional line number of [Tags] section (1-indexed)

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${success}= | Update Robot File With JIRA ID | test.robot | TEST_CASE_NAME | PROJ-1234 |
        """
        try:
            with open(file_path, 'r', encoding='utf-8', newline='') as handle:
                lines = handle.readlines()

            if tags_line is None:
                tags_line = self._find_tags_line(lines, test_name)
            if tags_line is None:
                self._last_error = f"Could not find [Tags] section for test case: {test_name}"
                return False

            tags_line_idx = tags_line - 1
            if tags_line_idx < len(lines):
                prefix = re.escape(self._project_prefix(jira_id))
                placeholder = rf'(?<![\w-]){prefix}-(?:XXX\b|(?=[\s\]]|$))'
                lines[tags_line_idx] = re.sub(placeholder, jira_id, lines[tags_line_idx])

            self._update_documentation_jira_link(lines, tags_line_idx, jira_id)

            with open(file_path, 'w', encoding='utf-8', newline='') as handle:
                handle.writelines(lines)
            return True

        except Exception as exc:  # pylint: disable=broad-exception-caught
            self._last_error = str(exc)
            return False

    @keyword('Add Tags Section To Robot File')
    def add_tags_section_to_robot_file(
        self,
        file_path: str,
        test_name: str,
        jira_id: str,
        platform: str,
        additional_tags: Optional[List[str]] = None
    ) -> bool:
        """
        Add [Tags] section to a Robot Framework test case.

        The [Tags] line is inserted directly below the test case name.

        Arguments:
            file_path: Path to Robot Framework file
            test_name: Test case name
            jira_id: JIRA issue key
            platform: Platform name
            additional_tags: Optional list of additional tags

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${success}= | Add Tags Section To Robot File | test.robot | TEST_NAME | PROJ-1234 | BOARD_A |
            | ${tags}= | Create List | SMOKE |
            | ${success}= | Add Tags Section To Robot File | test.robot | TEST_NAME | PROJ-1234 | BOARD_A | ${tags} |
        """
        try:
            with open(file_path, 'r', encoding='utf-8', newline='') as handle:
                lines = handle.readlines()

            test_line = self._find_test_case_line(lines, test_name)
            if test_line is None:
                self._last_error = f"Could not find test case: {test_name}"
                return False

            tags = [jira_id, platform]
            if additional_tags:
                if isinstance(additional_tags, str):
                    additional_tags = [tag.strip() for tag in additional_tags.split(',')]
                tags.extend(additional_tags)

            eol = self._line_ending(lines[test_line])
            if not lines[test_line].endswith(('\n', '\r')):
                lines[test_line] += eol
            lines.insert(test_line + 1, f"    [Tags]    {'    '.join(tags)}{eol}")

            with open(file_path, 'w', encoding='utf-8', newline='') as handle:
                handle.writelines(lines)
            return True

        except Exception as exc:  # pylint: disable=broad-exception-caught
            self._last_error = str(exc)
            return False

    @keyword('Extract Test Case Content')
    def extract_test_case_content(
        self,
        file_path: str,
        test_name: str,
        include_test_name: bool = True
    ) -> Optional[str]:
        """
        Extract Robot Framework test case content.

        Arguments:
            file_path: Path to Robot Framework file
            test_name: Test case name
            include_test_name: Include test case name in output (default: True)

        Returns:
            Test case content as string, or None if not found

        Example:
            | ${content}= | Extract Test Case Content | test.robot | TEST_CASE_NAME |
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as handle:
                lines = handle.readlines()

            test_line = self._find_test_case_line(lines, test_name)
            if test_line is None:
                return None

            test_content = []
            if include_test_name:
                test_content.append(lines[test_line].rstrip())

            for i in range(test_line + 1, len(lines)):
                line = lines[i]
                if line.strip() and not line.startswith(' ') and not line.startswith('\t'):
                    break
                test_content.append(line.rstrip())

            return '\n'.join(test_content)

        except Exception as exc:  # pylint: disable=broad-exception-caught
            self._last_error = str(exc)
            return None

    @keyword('Update JIRA Description From Robot File')
    def update_jira_description_from_robot_file(
        self,
        jira_id: str,
        file_path: str,
        test_name: str
    ) -> bool:
        """
        Update JIRA description with Robot Framework test case content.

        Arguments:
            jira_id: JIRA issue key
            file_path: Path to Robot Framework file
            test_name: Test case name

        Returns:
            True if successful, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${success}= | Update JIRA Description From Robot File | PROJ-1234 | test.robot | TEST_NAME |
        """
        content = self.extract_test_case_content(file_path, test_name)
        if content is None:
            self._last_error = self._last_error or f"Could not extract content for test: {test_name}"
            return False

        description = f"Robot Framework Test Case: {test_name}\n\n"
        description += "{code:robot}\n"
        description += content
        description += "\n{code}"
        return self.update_jira_description(jira_id, description)

    # =========================================================================
    # JIRA QUERY AND RETRIEVAL
    # =========================================================================

    @keyword('Get JIRA Test Case Info')
    def get_jira_test_case_info(self, jira_id: str) -> Optional[Dict]:
        """
        Retrieve JIRA test case information.

        Arguments:
            jira_id: JIRA issue key

        Returns:
            Dictionary with jira_id, summary, description, labels, platform, status
            and priority, or None if not found (the reason is in GET LAST ERROR).
            The platform is read from the platform_field setting and is None when
            that is not set.

        Example:
            | ${info}= | Get JIRA Test Case Info | PROJ-1234 |
            | Log | ${info['summary']} |
        """
        try:
            response = self._request("GET", "issue/" + jira_id)
            if response.status_code != 200:
                self._last_error = f"Failed to retrieve JIRA: {response.status_code}"
                return None

            fields = response.json()['fields']
            platform_value = None
            if self.settings["platform_field"]:
                platform_field = fields.get(self.settings["platform_field"]) or []
                if isinstance(platform_field, dict):
                    platform_field = [platform_field]
                platform_value = platform_field[0].get('value') if platform_field else None

            return {
                'jira_id': jira_id,
                'summary': fields['summary'],
                'description': fields.get('description') or '',
                'labels': fields.get('labels', []),
                'platform': platform_value,
                'status': (fields.get('status') or {}).get('name'),
                'priority': (fields.get('priority') or {}).get('name'),
            }

        except Exception as exc:  # pylint: disable=broad-exception-caught
            self._last_error = str(exc)
            return None

    @keyword('Verify JIRA Test Case')
    def verify_jira_test_case(
        self,
        jira_id: str,
        expected_summary: Optional[str] = None,
        expected_platform: Optional[str] = None,
        expected_labels: Optional[List[str]] = None
    ) -> bool:
        """
        Verify JIRA test case has expected values.

        Arguments:
            jira_id: JIRA issue key
            expected_summary: Expected summary (optional)
            expected_platform: Expected platform (optional)
            expected_labels: Expected labels (optional)

        Returns:
            True if all checks pass, False otherwise (the reason is in GET LAST ERROR)

        Example:
            | ${success}= | Verify JIRA Test Case | PROJ-1234 | expected_summary=BOARD_A Test |
            | ${labels}= | Create List | BOARD_A | P1 |
            | ${success}= | Verify JIRA Test Case | PROJ-1234 | expected_labels=${labels} |
        """
        info = self.get_jira_test_case_info(jira_id)
        if info is None:
            return False

        if expected_summary and info['summary'] != expected_summary:
            self._last_error = (f"Summary mismatch: expected '{expected_summary}', "
                                f"got '{info['summary']}'")
            return False

        if expected_platform and info['platform'] != expected_platform:
            self._last_error = (f"Platform mismatch: expected '{expected_platform}', "
                                f"got '{info['platform']}'")
            return False

        if expected_labels:
            if isinstance(expected_labels, str):
                expected_labels = [label.strip() for label in expected_labels.split(',')]
            if not all(label in info['labels'] for label in expected_labels):
                self._last_error = f"Labels mismatch: expected {expected_labels}, got {info['labels']}"
                return False

        return True

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    @keyword('Get Last Created JIRA ID')
    def get_last_created_jira_id(self) -> Optional[str]:
        """
        Get the last created JIRA issue key.

        Returns:
            Last created JIRA ID, or None if no JIRA has been created

        Example:
            | Create JIRA Test Case | BOARD_A Test | BOARD_A |
            | ${jira_id}= | Get Last Created JIRA ID |
        """
        return self._last_created_id

    @keyword('Get Last Error')
    def get_last_error(self) -> Optional[str]:
        """
        Get the last error message.

        Returns:
            Last error message, or None if no error

        Example:
            | ${success}= | Update JIRA Summary | PROJ-1 | New summary |
            | Run Keyword Unless | ${success} | Log | ${{ $JiraTestCaseManager.get_last_error() }} |
        """
        return self._last_error

    # =========================================================================
    # PRIVATE HELPERS
    # =========================================================================

    def _request(self, method: str, path: str, **kwargs):
        """Send one request to the JIRA REST API with the JiraUtils connection."""
        return requests.request(
            method,
            self.jira_utils.config["JIRA_BASE_URL"] + path,
            auth=self.jira_utils.auth,
            headers=self.jira_utils.headers,
            timeout=self.jira_utils.jira_timeout,
            **kwargs
        )

    def _update_fields(self, jira_id: str, fields: Dict) -> bool:
        """Update fields of an issue; record why in the last error on failure."""
        try:
            response = self._request("PUT", "issue/" + jira_id, json={"fields": fields})
        except requests.RequestException as exc:
            self._last_error = f"Could not reach JIRA: {exc}"
            return False
        if response.status_code != 204:
            self._last_error = (f"Failed to update {jira_id}: "
                                f"{response.status_code} - {response.text}")
            return False
        return True

    def _project_field(self) -> Dict:
        """The 'project' field of a new issue, from the settings."""
        if self.settings["project_key"]:
            return {"key": self.settings["project_key"]}
        if self.settings["project_id"]:
            return {"id": str(self.settings["project_id"])}
        raise RuntimeError(
            "No JIRA project is configured. Call SET JIRA TEST CASE CONFIG with "
            "project_key (or project_id), or set JIRA_TEST_CASE_CONFIG to a JSON file.")

    def _platform_option_id(self, platform: str) -> Optional[str]:
        """Option id of a platform, or None when no platform options are configured."""
        options = self.settings["platform_options"]
        if not options:
            return None
        for name, option_id in options.items():
            if name.lower() == str(platform).lower():
                return str(option_id)
        raise ValueError(f"Unknown platform '{platform}'. Configured platforms: "
                         f"{', '.join(sorted(options))}")

    def _apply_settings(self, new_settings: Dict) -> None:
        """Validate and apply settings; unknown names are an error."""
        unknown = sorted(set(new_settings) - set(_SETTINGS_DEFAULTS))
        if unknown:
            raise ValueError(f"Unknown JIRA test case setting(s): {', '.join(unknown)}. "
                             f"Known: {', '.join(sorted(_SETTINGS_DEFAULTS))}")
        for name, value in new_settings.items():
            if name in ("platform_options", "extra_fields"):
                if isinstance(value, str):
                    value = json.loads(value)
                if not isinstance(value, dict):
                    raise ValueError(f"{name} must be a dictionary")
                value = dict(value)
            elif name == "default_labels":
                value = ([label.strip() for label in value.split(',') if label.strip()]
                         if isinstance(value, str) else list(value))
            self.settings[name] = value

    @staticmethod
    def _load_settings_file(path: str) -> Dict:
        """Read a settings JSON file."""
        with open(path, 'r', encoding='utf-8-sig') as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError(f"{path} must contain a JSON object")
        return data

    @staticmethod
    def _project_prefix(jira_id: str) -> str:
        """Project part of an issue key: PROJ for PROJ-1234."""
        return jira_id.rsplit('-', 1)[0]

    def _browse_url(self) -> str:
        """Base of the issue browse links, derived from the REST base URL."""
        base = self.jira_utils.config["JIRA_BASE_URL"]
        marker = base.find("/rest/api")
        site = base[:marker] if marker >= 0 else base.rstrip('/')
        return site + "/browse/"

    @staticmethod
    def _line_ending(line: str) -> str:
        return '\r\n' if line.endswith('\r\n') else '\n'

    @staticmethod
    def _find_test_case_line(lines: List[str], test_name: str) -> Optional[int]:
        """Find line number (0-indexed) of test case."""
        for i, line in enumerate(lines):
            if line.strip() == test_name and not line.startswith(' ') and not line.startswith('\t'):
                return i
        return None

    def _find_tags_line(self, lines: List[str], test_name: str) -> Optional[int]:
        """Find line number (1-indexed) of [Tags] section for test case."""
        test_line = self._find_test_case_line(lines, test_name)
        if test_line is None:
            return None

        for i in range(test_line + 1, min(test_line + 20, len(lines))):
            if not lines[i].strip():
                continue
            if not lines[i].startswith(' ') and not lines[i].startswith('\t'):
                break
            if re.search(r'\[Tags\]', lines[i], re.IGNORECASE):
                return i + 1

        return None

    def _update_documentation_jira_link(self, lines: List[str], tags_line_idx: int, jira_id: str):
        """Update JIRA link in [Documentation] section."""
        browse = self._browse_url()
        prefix = self._project_prefix(jira_id)
        for i in range(tags_line_idx - 1, max(tags_line_idx - 20, 0), -1):
            if '[Documentation]' in lines[i]:
                jira_link_found = False
                for j in range(i, min(i + 10, tags_line_idx)):
                    if 'JIRA link:' in lines[j]:
                        lines[j] = re.sub(
                            re.escape(browse) + re.escape(prefix) + r'-\w*',
                            lambda _match: browse + jira_id,
                            lines[j])
                        jira_link_found = True
                        break

                if not jira_link_found:
                    insert_idx = i + 1
                    while insert_idx < tags_line_idx and lines[insert_idx].strip().startswith('...'):
                        insert_idx += 1
                    eol = self._line_ending(lines[i])
                    lines.insert(insert_idx, f"    ...    JIRA link: {browse}{jira_id}{eol}")
                break


if __name__ == '__main__':
    # Verification of every JiraTestCaseManager keyword against a small fake
    # JIRA server on localhost, and against temporary .robot files. No JIRA
    # instance or network access is needed.
    # Run with:  python3 jira_test_case_manager.py
    import tempfile
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received = []

    class FakeJira(BaseHTTPRequestHandler):
        def _reply(self, status, body=None):
            payload = json.dumps(body).encode() if body is not None else b""
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _record(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else None
            received.append((self.command, self.path, body))
            return body

        def do_POST(self):  # pylint: disable=invalid-name
            body = self._record()
            if body["fields"]["summary"] == "reject me":
                self._reply(400, {"errors": {"project": "bad project"}})
            else:
                self._reply(201, {"key": "PROJ-101"})

        def do_PUT(self):  # pylint: disable=invalid-name
            self._record()
            self._reply(400 if self.path.endswith("BAD-1") else 204)

        def do_GET(self):  # pylint: disable=invalid-name
            self._record()
            if self.path.endswith("PROJ-101"):
                self._reply(200, {"fields": {
                    "summary": "BOARD_A - Stress", "description": None,
                    "labels": ["BOARD_A", "P1"], "customfield_10100": [{"value": "BOARD_A"}],
                    "status": {"name": "Open"}, "priority": {"name": "Medium"}}})
            else:
                self._reply(404, {})

        def log_message(self, *_args):  # keep the output quiet
            pass

    server = HTTPServer(("127.0.0.1", 0), FakeJira)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = f"http://127.0.0.1:{server.server_port}"
    os.environ["JIRA_BASE_URL"] = site + "/rest/api/2/"
    os.environ["JIRA_USER_ID"] = "tester"
    os.environ["JIRA_API_KEY"] = "not-a-real-key"
    os.environ.pop("JIRA_TEST_CASE_CONFIG", None)
    work_dir = tempfile.mkdtemp()

    def last_body():
        return received[-1][2]["fields"]

    manager = JiraTestCaseManager()
    assert manager.settings["project_key"] is None and manager.settings["issue_type"] == "Test Case"
    print("[PASS] a new JiraTestCaseManager has no server-specific settings")

    with open(__file__, encoding="utf-8") as source:
        text = source.read().lower()
    # The words are built from pieces so that this list does not match itself.
    internal_words = ("t" + "i.com", "itg" + ".ti", "eng" + "lab", "selective " + "disclosure",
                      "customfield_" + "23300", "a05" + "03470")
    assert not [word for word in internal_words if word in text]
    print("[PASS] the source holds no organisation-specific host, id or field")

    # CREATE needs a project
    try:
        manager.create_jira_test_case("Anything", "BOARD_A")
        raise RuntimeError("expected RuntimeError without a project")
    except RuntimeError as err:
        assert "SET JIRA TEST CASE CONFIG" in str(err), err
    assert not received
    print("[PASS] CREATE JIRA TEST CASE says what to configure when no project is set")

    # Minimal create: only what the settings provide is sent
    manager.set_jira_test_case_config(project_key="PROJ")
    assert manager.create_jira_test_case("BOARD_A - Stress", "BOARD_A") == "PROJ-101"
    fields = last_body()
    assert fields["project"] == {"key": "PROJ"} and fields["issuetype"] == {"name": "Test Case"}
    assert fields["labels"] == ["BOARD_A"] and fields["description"] == "Test case: BOARD_A - Stress"
    assert not {"priority", "reporter"} & set(fields) and not [k for k in fields if k.startswith("customfield")]
    assert received[-1][:2] == ("POST", "/rest/api/2/issue/")
    assert manager.get_last_created_jira_id() == "PROJ-101"
    print("[PASS] CREATE JIRA TEST CASE sends only configured fields and returns the key")

    manager.create_jira_test_case("S", "BOARD_A", test_name="MY_TEST")
    assert last_body()["description"] == "Test case for MY_TEST"
    manager.create_jira_test_case("S", "BOARD_A", labels="X, Y", description="Own text")
    assert last_body()["labels"] == ["X", "Y"] and last_body()["description"] == "Own text"
    print("[PASS] CREATE JIRA TEST CASE handles description, test name and comma-separated labels")

    # Fully configured create
    manager.set_jira_test_case_config(
        issue_type_id="777", priority="Medium", reporter="someone",
        platform_field="customfield_10100",
        platform_options={"BOARD_A": "20001", "BOARD_B": "20002"},
        extra_fields='{"components": [{"name": "audio"}]}', default_labels="AUTO, P2")
    manager.create_jira_test_case("S", "board_b")
    fields = last_body()
    assert fields["issuetype"] == {"id": "777"} and fields["priority"] == {"name": "Medium"}
    assert fields["reporter"] == {"name": "someone"} and fields["labels"] == ["board_b", "AUTO", "P2"]
    assert fields["customfield_10100"] == [{"id": "20002"}] and fields["components"] == [{"name": "audio"}]
    print("[PASS] CREATE JIRA TEST CASE applies issue type id, priority, reporter, platform and extra fields")

    try:
        manager.create_jira_test_case("S", "NOT_A_BOARD")
        raise RuntimeError("expected ValueError for an unknown platform")
    except ValueError as err:
        assert "BOARD_A, BOARD_B" in str(err), err
    print("[PASS] an unknown platform raises and lists the configured ones")

    info = {"summary": "From dict", "platform": "BOARD_A", "labels": ["Q"], "test_name": "T"}
    assert manager.create_jira_test_case_direct(info) == "PROJ-101" and last_body()["labels"] == ["Q"]
    print("[PASS] CREATE JIRA TEST CASE DIRECT creates from a dictionary")

    try:
        manager.create_jira_test_case("reject me", "BOARD_A")
        raise RuntimeError("expected RuntimeError for a rejected create")
    except RuntimeError as err:
        assert "400" in str(err) and "bad project" in str(err), err
    assert "400" in manager.get_last_error()
    print("[PASS] a rejected create raises with JIRA's answer and sets the last error")

    # Settings: file, environment variable, unknown names
    settings_file = os.path.join(work_dir, "settings.json")
    with open(settings_file, "w", encoding="utf-8-sig") as handle:
        json.dump({"project_id": "9", "priority": "High"}, handle)
    other = JiraTestCaseManager()
    other.set_jira_test_case_config(config_file=settings_file, reporter="r1")
    assert other.settings["project_id"] == "9" and other.settings["reporter"] == "r1"
    other.create_jira_test_case("S", "X")
    assert last_body()["project"] == {"id": "9"} and last_body()["priority"] == {"name": "High"}
    os.environ["JIRA_TEST_CASE_CONFIG"] = settings_file
    assert JiraTestCaseManager().settings["priority"] == "High"
    os.environ.pop("JIRA_TEST_CASE_CONFIG")
    try:
        other.set_jira_test_case_config(config_file=settings_file, **{"platform_options": 5})
        raise RuntimeError("expected ValueError for a bad platform_options")
    except ValueError:
        pass
    with open(settings_file, "w", encoding="utf-8") as handle:
        json.dump({"project_kee": "PROJ"}, handle)
    try:
        other.set_jira_test_case_config(config_file=settings_file)
        raise RuntimeError("expected ValueError for an unknown setting")
    except ValueError as err:
        assert "project_kee" in str(err), err
    print("[PASS] SET JIRA TEST CASE CONFIG reads a JSON file, the environment variable, and rejects unknown names")

    # Updates
    assert manager.update_jira_summary("PROJ-101", "New") is True
    assert received[-1][:2] == ("PUT", "/rest/api/2/issue/PROJ-101") and last_body() == {"summary": "New"}
    assert manager.update_jira_description("PROJ-101", "Text") is True and last_body() == {"description": "Text"}
    assert manager.update_jira_labels("PROJ-101", "A, B") is True and last_body() == {"labels": ["A", "B"]}
    assert manager.update_jira_labels("PROJ-101", ["C"]) is True and last_body() == {"labels": ["C"]}
    assert manager.update_jira_platform_field("PROJ-101", "BOARD_A") is True
    assert last_body() == {"customfield_10100": [{"id": "20001"}]}
    print("[PASS] the UPDATE JIRA keywords send the right fields")

    assert manager.update_jira_summary("BAD-1", "x") is False
    assert "BAD-1" in manager.get_last_error() and "400" in manager.get_last_error()
    plain = JiraTestCaseManager()
    assert plain.update_jira_platform_field("PROJ-101", "BOARD_A") is False
    assert "platform_field" in plain.get_last_error()
    try:
        manager.update_jira_platform_field("PROJ-101", "NOPE")
        raise RuntimeError("expected ValueError for an unknown platform")
    except ValueError:
        pass
    print("[PASS] a failed update returns False and records why; no platform setting is reported")

    # GET and VERIFY
    got = manager.get_jira_test_case_info("PROJ-101")
    assert got == {"jira_id": "PROJ-101", "summary": "BOARD_A - Stress", "description": "",
                   "labels": ["BOARD_A", "P1"], "platform": "BOARD_A", "status": "Open",
                   "priority": "Medium"}, got
    assert plain.get_jira_test_case_info("PROJ-101")["platform"] is None
    assert manager.get_jira_test_case_info("PROJ-404") is None and "404" in manager.get_last_error()
    print("[PASS] GET JIRA TEST CASE INFO returns the issue, or None with the reason")
    assert manager.verify_jira_test_case("PROJ-101", "BOARD_A - Stress", "BOARD_A", "BOARD_A, P1") is True
    for kwargs, word in (({"expected_summary": "x"}, "Summary"), ({"expected_platform": "x"}, "Platform"),
                         ({"expected_labels": ["nope"]}, "Labels")):
        assert manager.verify_jira_test_case("PROJ-101", **kwargs) is False
        assert word in manager.get_last_error()
    assert manager.verify_jira_test_case("PROJ-404") is False
    print("[PASS] VERIFY JIRA TEST CASE checks summary, platform and labels")

    # Robot file keywords on temporary files
    robot_file = os.path.join(work_dir, "suite.robot")

    def write_robot(text: str, newline: str = "\n"):
        with open(robot_file, "w", encoding="utf-8", newline="") as handle:
            handle.write(text.replace("\n", newline))

    def read_robot() -> str:
        with open(robot_file, encoding="utf-8", newline="") as handle:
            return handle.read()

    write_robot("*** Test Cases ***\nFirst Test\n    [Documentation]    Does a thing\n"
                "    [Tags]    PROJ-    BOARD_A\n    Log    hi\n\nSecond Test\n"
                "    [Tags]    PROJ-77    OTHER\n    Log    there\n")
    assert manager.update_robot_file_with_jira_id(robot_file, "First Test", "PROJ-5") is True
    text = read_robot()
    assert "[Tags]    PROJ-5    BOARD_A" in text and "[Tags]    PROJ-77    OTHER" in text
    assert f"    ...    JIRA link: {site}/browse/PROJ-5\n" in text
    assert manager.update_robot_file_with_jira_id(robot_file, "First Test", "PROJ-6") is True
    assert f"JIRA link: {site}/browse/PROJ-6\n" in read_robot() and "PROJ-5" in read_robot()
    write_robot("*** Test Cases ***\nT\n    [Tags]    PROJ-XXX    A\n")
    assert manager.update_robot_file_with_jira_id(robot_file, "T", "PROJ-8", tags_line=3) is True
    assert "[Tags]    PROJ-8    A" in read_robot()
    assert manager.update_robot_file_with_jira_id(robot_file, "Missing", "PROJ-8") is False
    assert "Missing" in manager.get_last_error()
    assert manager.update_robot_file_with_jira_id(os.path.join(work_dir, "none.robot"), "T", "P-1") is False
    print("[PASS] UPDATE ROBOT FILE WITH JIRA ID fills placeholders, keeps real ids, updates the link")

    write_robot("*** Test Cases ***\nPlain Test\n    Log    hi\n\nNext Test\n    Log    x\n")
    assert manager.add_tags_section_to_robot_file(robot_file, "Plain Test", "PROJ-9", "BOARD_A", "SMOKE, FAST") is True
    assert read_robot() == ("*** Test Cases ***\nPlain Test\n    [Tags]    PROJ-9    BOARD_A    SMOKE    FAST\n"
                            "    Log    hi\n\nNext Test\n    Log    x\n")
    write_robot("*** Test Cases ***\nWin Test\n    Log    hi\n", "\r\n")
    assert manager.add_tags_section_to_robot_file(robot_file, "Win Test", "PROJ-9", "BOARD_A") is True
    assert "Win Test\r\n    [Tags]    PROJ-9    BOARD_A\r\n    Log" in read_robot()
    assert manager.add_tags_section_to_robot_file(robot_file, "Nope", "PROJ-9", "BOARD_A") is False
    print("[PASS] ADD TAGS SECTION TO ROBOT FILE puts [Tags] directly under the test name")

    write_robot("*** Test Cases ***\nOne\n    Log    1\n    Log    2\n\nTwo\n    Log    3\n")
    assert manager.extract_test_case_content(robot_file, "One") == "One\n    Log    1\n    Log    2\n"
    assert manager.extract_test_case_content(robot_file, "One", include_test_name=False).startswith("    Log    1")
    assert manager.extract_test_case_content(robot_file, "Absent") is None
    assert manager.update_jira_description_from_robot_file("PROJ-101", robot_file, "Two") is True
    assert last_body()["description"] == ("Robot Framework Test Case: Two\n\n{code:robot}\n"
                                          "Two\n    Log    3\n{code}")
    assert manager.update_jira_description_from_robot_file("PROJ-101", robot_file, "Absent") is False
    print("[PASS] EXTRACT TEST CASE CONTENT and UPDATE JIRA DESCRIPTION FROM ROBOT FILE work on a robot file")

    # JIRA not reachable
    server.shutdown()
    server.server_close()
    assert manager.update_jira_summary("PROJ-101", "x") is False and "Could not reach" in manager.get_last_error()
    assert manager.get_jira_test_case_info("PROJ-101") is None
    try:
        manager.create_jira_test_case("S", "BOARD_A")
        raise RuntimeError("expected RuntimeError when JIRA is unreachable")
    except RuntimeError:
        pass
    print("[PASS] an unreachable JIRA gives False/None/RuntimeError and a clear last error")

    print("\nAll JiraTestCaseManager checks passed")
