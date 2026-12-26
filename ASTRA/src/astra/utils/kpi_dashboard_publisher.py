import json
import requests
import os
import os.path
import sys
import copy
from typing import Dict, Any, Optional, List, Union, Tuple

from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3
from robot.result.model import TestSuite
from robot.api import logger

@library(listener='SELF')
class KpiTemplateManager(ListenerV3):
    """
    A Robot Framework library for updating KPI JSON data files and sending them to a dashboard (KPI server) over REST.
    This library loads a standard KPI template JSON file from the current directory,
    allows updates to specific fields and KPI data entries, and provides methods to
    save and send the data to the dashboard endpoint. The server keeps each
    run, so KPI values can be compared across revisions.
    
    The endpoint is not built in: set it with ``Set API Endpoint`` or the
    environment variable ``ASTRA_KPI_ENDPOINT``.
    
    = Example Usage =
    | Library    | astra.utils.kpi_dashboard_publisher.KpiTemplateManager |
    | Set Template File | kpi_template.json |
    | Update Metadata | release_version=11_01_16_14 | jenkins_build_no=${33} |
    | Update KPI Value | SYSTEST-9 | 2.55 |
    | Set API Endpoint | http://dashboard.example.com/api/upload_kpi_data |
    | Send Test Data To Dashboard |
    """
    
    ENDPOINT_ENV_VARIABLE = "ASTRA_KPI_ENDPOINT"
    
    def __init__(self):
        """
        Initialize the KPI Template Manager library.
        """
        self.template_filename = None
        self.template_file_path = None
        self.api_endpoint = ""
        self.headers = {"Content-Type": "application/json"}
        self.template = {}
        logger.info(f"Initialized KpiTemplateManager")
        
    @keyword("Set Template File")
    def set_template_file(self, template_filename: str) -> Dict[str, Any]:
        """
        Set the template file to use and load it.
        
        Args:
            template_filename: Filename of the JSON template in the current directory
            
        Returns:
            Dictionary with information about the loaded template
            
        Example:
            | ${result}= | Set Template File | kpi_template.json |
            | Log | ${result} |
        """
        self.template_filename = template_filename
        self.template_file_path = os.path.join(os.getcwd(), template_filename)
        
        try:
            self.template = self._load_template_file()
            
            # Basic validation of the loaded template
            result = {
                "success": True,
                "file": self.template_file_path,
                "entries": 0,
                "test_case_ids": []
            }
            
            if "kpi_data" in self.template and isinstance(self.template["kpi_data"], list):
                result["entries"] = len(self.template["kpi_data"])
                
                # Collect unique test case IDs
                test_case_ids = set()
                for entry in self.template["kpi_data"]:
                    if "test_case_id" in entry:
                        test_case_ids.add(entry["test_case_id"])
                        
                result["test_case_ids"] = sorted(test_case_ids)
                result["unique_ids"] = len(test_case_ids)
                
            logger.info(f"Template file set to: {self.template_file_path}")
            logger.info(f"Loaded {result['entries']} KPI entries with {len(result['test_case_ids'])} unique test case IDs")
            
            return result
            
        except Exception as e:
            logger.error(f"Error setting template file: {e}")
            return {"success": False, "error": str(e)}
            
    @keyword("Set API Endpoint")
    def set_api_endpoint(self, api_endpoint: str) -> None:
        """
        Set the API endpoint for pushing data.
        
        Args:
            api_endpoint: URL of the REST API endpoint
            
        Example:
            | Set API Endpoint | https://example.com/api/endpoint |
        """
        self.api_endpoint = api_endpoint
        logger.info(f"API endpoint set to: {self.api_endpoint}")
        
    def _load_template_file(self) -> Dict[str, Any]:
        """Load the KPI template from JSON file."""
        if not self.template_file_path:
            error_msg = "Template file path not set. Use 'Set Template File' keyword first."
            logger.error(error_msg)
            raise ValueError(error_msg)
            
        if not os.path.exists(self.template_file_path):
            error_msg = f"Template file not found: {self.template_file_path}"
            logger.error(error_msg)
            raise FileNotFoundError(error_msg)
            
        try:
            with open(self.template_file_path, 'r') as file:
                template = json.load(file)
                logger.info(f"Successfully loaded template from {self.template_file_path}")
                return template
        except json.JSONDecodeError as e:
            error_msg = f"Error parsing template JSON: {e}"
            logger.error(error_msg)
            raise ValueError(error_msg)
            
    @keyword("Save Template")
    def save_template(self, output_filename: Optional[str] = None) -> bool:
        """
        Save the updated template to a JSON file in the current directory.
        
        Args:
            output_filename: Filename to save the template (uses original filename if None)
        Returns:
            True if successful, False otherwise
            
        Example:
            | Save Template |                       | # Save to original file |
            | Save Template | updated_kpi_data.json | # Save to new file |
        """
        if not self.template_filename and not output_filename:
            logger.error("No template filename specified and no output filename provided")
            return False
            
        save_filename = output_filename or self.template_filename
        save_path = os.path.join(os.getcwd(), save_filename)
        
        try:
            with open(save_path, 'w') as file:
                json.dump(self.template, file, indent=4)
                logger.info(f"Successfully saved updated template to {save_path}")
                return True
        except Exception as e:
            logger.error(f"Error saving template: {e}")
            return False
            
    @keyword("Update Metadata")
    def update_metadata(self, **kwargs) -> None:
        """
        Update the metadata fields in the template.
        
        Args:
            **kwargs: Key-value pairs for metadata fields to update
            
        Example:
            | Update Metadata | release_version=11_01_16_14 | jenkins_build_no=${33} |
        """
        updated_fields = []
        for key, value in kwargs.items():
            if key in self.template:
                self.template[key] = value
                updated_fields.append(key)
            else:
                logger.warn(f"Field '{key}' is not in the template. Adding it anyway.")
                self.template[key] = value
                updated_fields.append(key)
                
        if updated_fields:
            logger.info(f"Updated metadata fields: {', '.join(updated_fields)}")
        else:
            logger.warn("No metadata fields were updated")
            
    @keyword("Find KPI Entry")
    def find_kpi_entry(self, test_case_id: str, text: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Find a KPI entry by test_case_id and optionally by text.
        
        Args:
            test_case_id: The test case ID to match
            text: Optional text field to match (e.g., "Exec Time")
        Returns:
            The KPI entry dict if found, None otherwise. If multiple entries match and no text is provided,
            returns the first matching entry.
            
        Example:
            | ${entry}= | Find KPI Entry | SYSTEST-9 |          | # Find first entry for SYSTEST-9 |
            | ${entry}= | Find KPI Entry | SYSTEST-9 | Exec Time | # Find specific entry |
            | Should Not Be Equal | ${entry} | ${NONE} |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return None
            
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id:
                if text is None or entry.get("text") == text:
                    entry_text = entry.get("text", "unspecified")
                    logger.info(f"Found KPI entry: {test_case_id}-{entry_text}")
                    return entry
                    
        if text:
            logger.info(f"No KPI entry found for: {test_case_id}-{text}")
        else:
            logger.info(f"No KPI entry found for test_case_id: {test_case_id}")
        return None
        
    @keyword("Update KPI Metadata")
    def update_kpi_metadata(self, test_case_id: str, text: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        """
        Update metadata fields for specific KPI entries.
        
        Args:
            test_case_id: The test case ID to match (mandatory)
            text: Optional text field to match (if None, updates all entries with matching test_case_id)
            **kwargs: Key-value pairs of metadata fields to update
        Returns:
            Dictionary with 'success' boolean and 'count' of updated entries
            
        Example:
            | # Update unit and value_type for a specific KPI entry |
            | ${result}= | Update KPI Metadata | TEST-001 | Exec Time | unit=s | value_type=double |
            |
            | # Update visibility for all KPI entries of a test case |
            | ${result}= | Update KPI Metadata | TEST-001 | ${NONE} | visibility=${FALSE} |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return {"success": False, "count": 0}
            
        if not kwargs:
            logger.warn("No metadata fields provided for update. No changes will be made.")
            return {"success": False, "count": 0}
            
        updated_count = 0
        updated_entries = 0
        
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id:
                if text is None or entry.get("text") == text:
                    entry_text = entry.get("text", "unspecified")
                    entry_updated = False
                    
                    # Update each provided metadata field
                    for key, value in kwargs.items():
                        # Skip the core identifiers
                        if key in ["test_case_id", "text"]:
                            logger.warn(f"Cannot update '{key}' field using this method. Use dedicated methods instead.")
                            continue
                            
                        # Only count as an update if the value is different
                        old_value = entry.get(key, "not set")
                        if old_value != value:
                            entry[key] = value
                            logger.info(f"Updated KPI metadata for {test_case_id}-{entry_text}: {key}={old_value} -> {value}")
                            updated_count += 1
                            entry_updated = True
                        else:
                            logger.debug(f"KPI metadata field {key} already has value {value} for {test_case_id}-{entry_text}")
                    
                    if entry_updated:
                        updated_entries += 1
        
        logger.debug(f"Updated {updated_count} fields across {updated_entries} KPI entries")
        
        if updated_count > 0:
            field_names = ", ".join(kwargs.keys())
            logger.info(f"Updated {field_names} in {updated_entries} KPI entries for test_case_id='{test_case_id}'")
            return {"success": True, "count": updated_entries, "fields_updated": updated_count}
        else:
            if text:
                logger.warn(f"No matching KPI entry found or no fields were changed for test_case_id='{test_case_id}' and text='{text}'")
            else:
                logger.warn(f"No matching KPI entries found or no fields were changed for test_case_id='{test_case_id}'")
            return {"success": False, "count": 0, "fields_updated": 0}
            
    @keyword("Update KPI Value")
    def update_kpi_value(self, test_case_id: str, value: Optional[float] = None, text: Optional[str] = None) -> Dict[str, Any]:
        """
        Update the value of KPI entries.
        
        Args:
            test_case_id: The test case ID to match (mandatory)
            value: The new value to set
            text: Optional text field to match (if None, updates all entries with matching test_case_id)
        Returns:
            Dictionary with 'success' boolean and 'count' of updated entries
            
        Example:
            | # Update a specific KPI entry's value |
            | ${result}= | Update KPI Value | SYSTEST-9 | 2.55 | Exec Time |
            |
            | # Update all KPI entries for a test case with the same value |
            | ${result}= | Update KPI Value | SYSTEST-9 | 2.55 |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return {"success": False, "count": 0}
            
        if value is None:
            logger.warn("No value provided for update. No changes will be made to KPI values.")
            return {"success": False, "count": 0}
            
        updated_count = 0
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id:
                if text is None or entry.get("text") == text:
                    entry_text = entry.get("text", "unspecified")
                    old_value = entry.get("value")
                    entry["value"] = value
                    logger.info(f"Updated KPI value for {test_case_id}-{entry_text}: {old_value} -> {value}")
                    updated_count += 1
                    
        if updated_count > 0:
            logger.info(f"Updated value to {value} in {updated_count} KPI entries for test_case_id='{test_case_id}'")
            return {"success": True, "count": updated_count}
        else:
            if text:
                logger.warn(f"No matching KPI entry found for test_case_id='{test_case_id}' and text='{text}'")
            else:
                logger.warn(f"No matching KPI entries found for test_case_id='{test_case_id}'")
            return {"success": False, "count": 0}
            
    @keyword("Update KPI Test Case ID")
    def update_kpi_test_case_id(self, old_test_case_id: str, new_test_case_id: str, text: Optional[str] = None) -> bool:
        """
        Update the test_case_id field in KPI entries.
        
        Args:
            old_test_case_id: The current test case ID to match
            new_test_case_id: The new test case ID to set
            text: Optional text field to match (if None, updates all entries with matching test_case_id)
        Returns:
            True if any entries were updated, False otherwise.
            The number of updated entries is logged in the INFO message.
            
        Example:
            | # Update a specific KPI entry's test case ID |
            | ${result}= | Update KPI Test Case ID | SYSTEST-9 | SYSTEST-10 | Exec Time |
            |
            | # Update all KPI entries with a specific test case ID |
            | ${result}= | Update KPI Test Case ID | SYSTEST-9 | SYSTEST-10 |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return False
            
        updated_count = 0
        for entry in self.template["kpi_data"]:
            # If text is provided, match both test_case_id and text
            # Otherwise, match only test_case_id
            if entry.get("test_case_id") == old_test_case_id:
                if text is None or entry.get("text") == text:
                    entry_text = entry.get("text", "unspecified")
                    logger.info(f"Updating test case ID for {old_test_case_id}-{entry_text}: {old_test_case_id} -> {new_test_case_id}")
                    entry["test_case_id"] = new_test_case_id
                    updated_count += 1
                    
        if updated_count > 0:
            logger.info(f"Updated test case ID from {old_test_case_id} to {new_test_case_id} in {updated_count} KPI entries")
            return True
        else:
            logger.warn(f"No matching KPI entries found for test_case_id='{old_test_case_id}'")
            return False
            
    @keyword("Add KPI Entry")
    def add_kpi_entry(self, kpi_entry: Union[Dict[str, Any], str]) -> None:
        """
        Add a new KPI entry to the template's kpi_data array.
        
        Args:
            kpi_entry: Dictionary containing the KPI entry data or a JSON string
            
        Example:
            | ${kpi_entry}= | Create Dictionary | visibility=${TRUE} | text=New Metric | value=${3.50} |
            | ...           | test_case_id=SYSTEST-9 | unit=ms | value_type=float |
            | Add KPI Entry | ${kpi_entry} |
        """
        # Handle JSON string input
        if isinstance(kpi_entry, str):
            try:
                kpi_entry = json.loads(kpi_entry)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON string provided: {e}")
                raise ValueError(f"Invalid JSON string provided: {e}")
                
        # Ensure kpi_data exists
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template. Creating it.")
            self.template["kpi_data"] = []
            
        # Check if entry with same test_case_id and text already exists
        test_case_id = kpi_entry.get("test_case_id", "unknown")
        text = kpi_entry.get("text", "unspecified")
        
        # Check for duplicate entries only if text is specified
        if text != "unspecified":
            for entry in self.template["kpi_data"]:
                if entry.get("test_case_id") == test_case_id and entry.get("text") == text:
                    logger.warn(f"KPI entry with test_case_id='{test_case_id}' and text='{text}' already exists. Consider using Update KPI Value instead.")
                    break
                
        # Add the entry
        self.template["kpi_data"].append(kpi_entry)
        logger.info(f"Added new KPI entry: {test_case_id}-{text}")
        
    @keyword("Get KPI Entries")
    def get_kpi_entries(self, test_case_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Get KPI entries from the template, optionally filtered by test_case_id.
        
        Args:
            test_case_id: Optional test case ID to filter by
        Returns:
            List of matching KPI entries
            
        Example:
            | ${entries}= | Get KPI Entries |           | # Get all entries |
            | ${entries}= | Get KPI Entries | SYSTEST-9 | # Get entries for specific test case |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return []
            
        if test_case_id is None:
            logger.info(f"Retrieved all {len(self.template['kpi_data'])} KPI entries")
            return self.template["kpi_data"]
            
        filtered_entries = [entry for entry in self.template["kpi_data"]
                          if entry.get("test_case_id") == test_case_id]
        logger.info(f"Retrieved {len(filtered_entries)} KPI entries for test_case_id='{test_case_id}'")
        return filtered_entries
    
#-----------------

    @keyword("Update KPI Text")
    def update_kpi_text(self, test_case_id: str, old_text: str, new_text: str) -> bool:
        """
            Update the text field of a specific KPI entry.
        
        Args:
            test_case_id: The test case ID to match
            old_text: The current text value to match
            new_text: The new text value to set
        
        Returns:
            True if the entry was updated, False otherwise
        
        Example:
            | ${result}= | Update KPI Text | SYSTEST-9 | Exec Time | Execution Time |
            | Should Be True | ${result} |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return False
            
        # Find the entry to update
        entry_to_update = None
        entry_index = -1
        
        for i, entry in enumerate(self.template["kpi_data"]):
            if entry.get("test_case_id") == test_case_id and entry.get("text") == old_text:
                entry_to_update = entry
                entry_index = i
                break
        
        if entry_to_update is None:
            logger.warn(f"No KPI entry found with test_case_id='{test_case_id}' and text='{old_text}'")
            return False
        
        # Create a copy of the entry with the new text
        updated_entry = copy.deepcopy(entry_to_update)
        updated_entry["text"] = new_text
        
        # Replace the old entry with the updated one
        self.template["kpi_data"][entry_index] = updated_entry
        logger.info(f"Updated text from '{old_text}' to '{new_text}' for test_case_id='{test_case_id}'")
        
        return True

    @keyword("Update KPI Text For App")
    def update_kpi_text_for_app(self, app_name: str, new_app_name: str, test_case_id: Optional[str] = None) -> int:
        """
        Update all KPI entries that contain a specific app name in their text field.
    
        Args:
            app_name: The app name to search for in text fields
            new_app_name: The new app name to replace with
            test_case_id: Optional test case ID to limit the updates to
        
        Returns:
            Number of entries updated
        
        Example:
            | ${count}= | Update KPI Text For App | LoginApp | AuthenticationModule |
            | ${count}= | Update KPI Text For App | LoginApp | AuthenticationModule | SYSTEST-10 |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return 0
        
        updated_count = 0
        
        for i, entry in enumerate(self.template["kpi_data"]):
            # Skip if test_case_id is specified and doesn't match
            if test_case_id is not None and entry.get("test_case_id") != test_case_id:
                continue
                
            text = entry.get("text", "")
            
            # Check if the text contains the app name
            if app_name in text:
                # Replace the app name in the text
                new_text = text.replace(app_name, new_app_name)
                
                # Update the entry
                self.template["kpi_data"][i]["text"] = new_text
                updated_count += 1
                logger.info(f"Updated text from '{text}' to '{new_text}' for test_case_id='{entry.get('test_case_id')}'")
        
        if updated_count > 0:
            logger.info(f"Updated {updated_count} entries containing '{app_name}' to '{new_app_name}'")
        else:
            logger.warn(f"No entries found containing '{app_name}'")
        
        return updated_count

    @keyword("Remove KPI Entry")
    def remove_kpi_entry(self, test_case_id: str, text: str) -> bool:
        """
        Remove a specific KPI entry identified by test_case_id and text.
        
        Args:
            test_case_id: The test case ID to match
            text: The text field to match
        
        Returns:
            True if an entry was removed, False otherwise
        
        Example:
            | ${removed}= | Remove KPI Entry | SYSTEST-9 | Exec Time |
            | Should Be True | ${removed} |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return False
        
        original_length = len(self.template["kpi_data"])
        
        # Filter out the entry to be removed
        self.template["kpi_data"] = [
            entry for entry in self.template["kpi_data"]
            if not (entry.get("test_case_id") == test_case_id and entry.get("text") == text)
        ]
        
        new_length = len(self.template["kpi_data"])
        removed = new_length < original_length
        
        if removed:
            logger.info(f"Removed KPI entry: {test_case_id} - {text}")
        else:
            logger.warn(f"No KPI entry found with test_case_id='{test_case_id}' and text='{text}'")
        
        return removed

    @keyword("Remove KPI Entries By Test Case")
    def remove_kpi_entries_by_test_case(self, test_case_id: str) -> int:
        """
        Remove all KPI entries for a specific test case ID.
    
        Args:
            test_case_id: The test case ID to match
        
        Returns:
            Number of entries removed
        
        Example:
            | ${count}= | Remove KPI Entries By Test Case | SYSTEST-9 |
            | Should Be Greater Than | ${count} | 0 |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return 0
        
        original_length = len(self.template["kpi_data"])
        
        # Filter out entries with the specified test_case_id
        self.template["kpi_data"] = [
            entry for entry in self.template["kpi_data"]
            if entry.get("test_case_id") != test_case_id
        ]
        
        removed_count = original_length - len(self.template["kpi_data"])
        
        if removed_count > 0:
            logger.info(f"Removed {removed_count} KPI entries for test_case_id='{test_case_id}'")
        else:
            logger.warn(f"No KPI entries found for test_case_id='{test_case_id}'")
        
        return removed_count

    @keyword("Remove KPI Entries By App Name")
    def remove_kpi_entries_by_app_name(self, app_name: str) -> int:
        """
        Remove all KPI entries that contain a specific app name in their text field.
        
        Args:
            app_name: The app name to search for in text fields
        
        Returns:
            Number of entries removed
        
        Example:
            | ${count}= | Remove KPI Entries By App Name | LoginApp |
            | Log | Removed ${count} entries containing LoginApp |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return 0
        
        original_length = len(self.template["kpi_data"])
        removed_entries = []
        
        # Filter out entries with the app name in the text
        new_kpi_data = []
        for entry in self.template["kpi_data"]:
            text = entry.get("text", "")
            if app_name in text:
                removed_entries.append((entry.get("test_case_id", "unknown"), text))
            else:
                new_kpi_data.append(entry)
        
        self.template["kpi_data"] = new_kpi_data
        removed_count = original_length - len(self.template["kpi_data"])
        
        if removed_count > 0:
            logger.info(f"Removed {removed_count} KPI entries containing '{app_name}' in text")
            for test_id, text in removed_entries:
                logger.debug(f"Removed entry: {test_id} - {text}")
        else:
            logger.warn(f"No KPI entries found containing '{app_name}' in text")
        
        return removed_count
    
        
    @keyword("Send Test Data To Dashboard")
    def send_test_data_to_dashboard(self, method: str = "POST") -> Dict[str, Any]:
        """
        Send the KPI data to the dashboard endpoint.
        
        The endpoint is the one set with ``Set API Endpoint``, or else the
        environment variable ``ASTRA_KPI_ENDPOINT``. With neither, this raises
        ``ValueError``.
        
        Args:
            method: HTTP method to use (POST, PUT or PATCH)
        Returns:
            Dictionary with API response details
            
        Example:
            | ${response}= | Send Test Data To Dashboard |      | # Use default POST method |
            | ${response}= | Send Test Data To Dashboard | PUT  | # Use PUT method |
        """
        if not self.api_endpoint:
            self.api_endpoint = os.environ.get(self.ENDPOINT_ENV_VARIABLE, "")
        if not self.api_endpoint:
            error_msg = (f"No dashboard endpoint set. Use 'Set API Endpoint' or set the "
                         f"environment variable {self.ENDPOINT_ENV_VARIABLE}.")
            logger.error(error_msg)
            raise ValueError(error_msg)
        logger.info(f"Sending KPI data to dashboard: {self.api_endpoint} using {method} method")
        try:
            # Choose the appropriate request method
            if method.upper() == "POST":
                response = requests.post(
                    self.api_endpoint,
                    headers=self.headers,
                    data=json.dumps(self.template)
                )
            elif method.upper() == "PUT":
                response = requests.put(
                    self.api_endpoint,
                    headers=self.headers,
                    data=json.dumps(self.template)
                )
            elif method.upper() == "PATCH":
                response = requests.patch(
                    self.api_endpoint,
                    headers=self.headers,
                    data=json.dumps(self.template)
                )
            else:
                error_msg = f"Unsupported HTTP method: {method}"
                logger.error(error_msg)
                return {"success": False, "error": error_msg}
                
            logger.debug(f"API request headers: {self.headers}")
            logger.debug(f"API request payload size: {len(json.dumps(self.template))} bytes")
            response.raise_for_status()
            
            result = {
                "status_code": response.status_code,
                "response": response.json() if response.text else None,
                "success": True
            }
            logger.info(f"Dashboard request successful with status code: {response.status_code}")
            logger.debug(f"API response: {json.dumps(result['response'], indent=2) if result['response'] else 'No content'}")
            return result
            
        except requests.exceptions.HTTPError as e:
            error_message = str(e)
            status_code = e.response.status_code if hasattr(e, 'response') else None
            
            # Special handling for 405 Method Not Allowed
            if status_code == 405:
                logger.error(f"HTTP 405 Method Not Allowed error. The '{method}' method is not supported by this endpoint.")
                logger.info("Try using a different HTTP method like PUT or PATCH instead.")
                # Get allowed methods if available
                allowed_methods = e.response.headers.get('Allow')
                if allowed_methods:
                    logger.info(f"Server indicates these methods are allowed: {allowed_methods}")
            else:
                logger.error(f"Dashboard request failed: {error_message}")
                
            if hasattr(e, 'response') and hasattr(e.response, 'text'):
                logger.debug(f"Error response content: {e.response.text}")
                
            return {
                "status_code": status_code,
                "error": error_message,
                "success": False,
                "response": e.response.json() if hasattr(e, 'response') and e.response.text else None
            }
            
        except requests.exceptions.RequestException as e:
            error_message = str(e)
            status_code = getattr(e.response, 'status_code', None) if hasattr(e, 'response') else None
            logger.error(f"Dashboard request failed: {error_message}")
            
            if status_code:
                logger.error(f"Status code: {status_code}")
                
            if hasattr(e, 'response') and hasattr(e.response, 'text'):
                logger.debug(f"Error response content: {e.response.text}")
                
            return {
                "status_code": status_code,
                "error": error_message,
                "success": False
            }
            
    @keyword("Push To TI Matrix")
    def push_to_ti_matrix(self, method: str = "POST") -> Dict[str, Any]:
        """*DEPRECATED* Old name of ``Send Test Data To Dashboard``, kept so existing suites keep working."""
        return self.send_test_data_to_dashboard(method)

    @keyword("Update And Push KPI Value")
    def update_and_push_kpi_value(self, test_case_id: str, value: float, text: Optional[str] = None, method: str = "POST") -> Dict[str, Any]:
        """
        Update a KPI value in the template and send to the dashboard in one operation.
        
        Args:
            test_case_id: The test case ID to match
            value: The new value to set
            text: Optional text field to match
            method: HTTP method to use (POST, PUT, etc.)
        Returns:
            Dictionary with API response details
            
        Example:
            | ${response}= | Update And Push KPI Value | SYSTEST-9 | 2.55 |          |      |
            | ${response}= | Update And Push KPI Value | SYSTEST-9 | 2.55 | Exec Time | PUT |
        """
        updated = self.update_kpi_value(test_case_id, value, text)
        if not updated["success"]:
            if text:
                error_msg = f"KPI entry not found: {test_case_id}-{text}"
            else:
                error_msg = f"KPI entry not found for test_case_id: {test_case_id}"
            logger.error(error_msg)
            return {"success": False, "error": error_msg}
            
        return self.send_test_data_to_dashboard(method)
        
    @keyword("Get Template")
    def get_template(self) -> Dict[str, Any]:
        """
        Get the current template data.
        
        Returns:
            The complete template as a dictionary
            
        Example:
            | ${template}= | Get Template |
            | Log | ${template} |
        """
        logger.info("Retrieved complete template data")
        return self.template
        
    @keyword("Set API Headers")
    def set_api_headers(self, headers: Union[Dict[str, str], str]) -> None:
        """
        Set custom HTTP headers for API requests.
        
        Args:
            headers: Dictionary or JSON string of header key-value pairs
            
        Example:
            | &{headers}= | Create Dictionary | Content-Type=application/json | Authorization=Bearer token123 |
            | Set API Headers | ${headers} |
        """
        if isinstance(headers, str):
            try:
                headers = json.loads(headers)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON string provided for headers: {e}")
                raise ValueError(f"Invalid JSON string provided for headers: {e}")
                
        self.headers = headers
        logger.info(f"Updated API headers: {', '.join(headers.keys())}")
        
    @keyword("Validate Template")
    def validate_template(self) -> Dict[str, Any]:
        """
        Validate the KPI template structure.
        
        Returns:
            Dictionary with validation results
            
        Example:
            | ${validation}= | Validate Template |
            | Should Be True | ${validation}[valid] |
        """
        result = {"valid": True, "issues": []}
        
        # Check required top-level fields
        required_fields = ["visibility", "upload_by", "project", "platform", "device_type",
                         "pg_version", "execution_engine", "test_result_id", "release_version",
                         "jenkins_build_no", "jenkins_job_name", "kpi_data"]
                         
        for field in required_fields:
            if field not in self.template:
                result["valid"] = False
                result["issues"].append(f"Missing required field: {field}")
                
        # Check if kpi_data is an array
        if "kpi_data" in self.template and not isinstance(self.template["kpi_data"], list):
            result["valid"] = False
            result["issues"].append("kpi_data must be an array")
            
        # Check KPI entries if kpi_data exists and is an array
        if "kpi_data" in self.template and isinstance(self.template["kpi_data"], list):
            for i, entry in enumerate(self.template["kpi_data"]):
                # Check required fields for each KPI entry
                kpi_required_fields = ["visibility", "value", "test_case_id"]  # 'text' is now optional
                for field in kpi_required_fields:
                    if field not in entry:
                        result["valid"] = False
                        result["issues"].append(f"KPI entry {i} is missing required field: {field}")
                        
        if result["valid"]:
            logger.info("Template validation successful")
        else:
            logger.warn(f"Template validation failed with {len(result['issues'])} issues")
            for issue in result["issues"]:
                logger.warn(f"  - {issue}")
                
        return result
        
    @keyword("Set Template Data")
    def set_template_data(self, template_data: Union[Dict[str, Any], str]) -> None:
        """
        Set the template data directly.
        
        Args:
            template_data: Dictionary or JSON string containing the template data
            
        Example:
            | ${template_data}= | Create Dictionary | visibility=${TRUE} | project=MyProject | ... |
            | Set Template Data | ${template_data} |
        """
        if isinstance(template_data, str):
            try:
                template_data = json.loads(template_data)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON string provided for template data: {e}")
                raise ValueError(f"Invalid JSON string provided for template data: {e}")
                
        self.template = template_data
        logger.info("Template data set directly")


    @keyword("Inspect Template")
    def inspect_template(self) -> None:
        """
        Inspect the current template structure and print key information to the log.
        
        Example:
            | Inspect Template |
        """
        if not self.template:
            logger.warn("Template is empty. Use 'Set Template File' or 'Set Template Data' first.")
            return
            
        # Print top-level keys
        logger.info(f"Template top-level keys: {', '.join(sorted(self.template.keys()))}")
        
        # Check if kpi_data exists
        if "kpi_data" not in self.template:
            logger.warn("No 'kpi_data' array found in the template.")
            return
            
        # Print kpi_data stats
        kpi_data = self.template["kpi_data"]
        if not isinstance(kpi_data, list):
            logger.warn(f"'kpi_data' is not an array. Type: {type(kpi_data)}")
            return
            
        logger.info(f"KPI data entries: {len(kpi_data)}")
        
        # Collect unique test case IDs
        test_case_ids = set()
        for entry in kpi_data:
            if "test_case_id" in entry:
                test_case_ids.add(entry["test_case_id"])
                
        logger.info(f"Unique test case IDs: {len(test_case_ids)}")
        if test_case_ids:
            logger.info(f"Test case IDs: {', '.join(sorted(test_case_ids))}")
            
        # Print sample entry if available
        if kpi_data:
            logger.info("Sample KPI entry:")
            for key, value in kpi_data[0].items():
                logger.info(f"  {key}: {value}")                


    @keyword("Find Test Case IDs")
    def find_test_case_ids(self, pattern: Optional[str] = None) -> List[str]:
        """
        Find all test case IDs in the template, optionally filtered by a pattern.
        
        Args:
            pattern: Optional string pattern to match (case insensitive)
            
        Returns:
            List of matching test case IDs
            
        Example:
            | ${ids}= | Find Test Case IDs |        | # Get all test case IDs |
            | ${ids}= | Find Test Case IDs | TEST   | # Find IDs containing "TEST" |
        """
        if "kpi_data" not in self.template or not isinstance(self.template["kpi_data"], list):
            logger.warn("No valid kpi_data array found in the template")
            return []
            
        test_case_ids = set()
        for entry in self.template["kpi_data"]:
            if "test_case_id" in entry:
                test_case_ids.add(entry["test_case_id"])
                
        # Filter by pattern if provided
        if pattern:
            pattern = pattern.lower()
            filtered_ids = [id for id in test_case_ids if pattern in id.lower()]
            logger.info(f"Found {len(filtered_ids)} test case IDs matching pattern '{pattern}'")
            return sorted(filtered_ids)
        else:
            logger.info(f"Found {len(test_case_ids)} test case IDs")
            return sorted(test_case_ids)
            
    @keyword("Print KPI Entries")
    def print_kpi_entries(self, test_case_id: Optional[str] = None, detailed: bool = False) -> None:
        """
        Print KPI entries to the log for debugging purposes.
        
        Args:
            test_case_id: Optional test case ID to filter by
            detailed: If True, prints all fields of each entry
        
        Example:
            | Print KPI Entries |           | # Print basic info for all entries |
            | Print KPI Entries | TEST-001  | # Print basic info for specific test case |
            | Print KPI Entries | TEST-001  | ${TRUE} | # Print detailed info for specific test case |
        """
        entries = self.get_kpi_entries(test_case_id)
        
        if not entries:
            if test_case_id:
                logger.info(f"No KPI entries found for test_case_id='{test_case_id}'")
            else:
                logger.info("No KPI entries found in the template")
            return
            
        if test_case_id:
            logger.info(f"KPI entries for test_case_id='{test_case_id}':")
        else:
            logger.info(f"All KPI entries ({len(entries)}):")
            
        for i, entry in enumerate(entries):
            test_id = entry.get("test_case_id", "unknown")
            text = entry.get("text", "unspecified")
            value = entry.get("value", "unknown")
            
            if detailed:
                logger.info(f"Entry {i+1}: {test_id}-{text} = {value}")
                for key, val in sorted(entry.items()):
                    if key not in ["test_case_id", "text", "value"]:
                        logger.info(f"  {key}: {val}")
            else:
                unit = entry.get("unit", "")
                visibility = "visible" if entry.get("visibility", False) else "hidden"
                logger.info(f"Entry {i+1}: {test_id}-{text} = {value} {unit} ({visibility})")
                


if __name__ == '__main__':
    # Verification of the KpiTemplateManager keywords. Templates are written to
    # a temporary directory and "Send Test Data To Dashboard" posts to a throwaway local
    # HTTP server, so nothing leaves this machine.
    # Run with:  python3 kpi_dashboard_publisher.py
    import http.server
    import tempfile
    import threading

    received = []

    class Receiver(http.server.BaseHTTPRequestHandler):
        """Records each request body and answers with JSON."""

        def _answer(self):
            length = int(self.headers.get("Content-Length", 0))
            received.append((self.command, self.rfile.read(length).decode("utf-8")))
            status = 405 if self.path.endswith("/refuse") else 200
            body = json.dumps({"stored": True}).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_PUT = do_PATCH = _answer

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Receiver)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{server.server_address[1]}/upload"

    work_dir = tempfile.mkdtemp()
    previous_directory = os.getcwd()
    os.chdir(work_dir)
    template = {
        "release_version": "1.0", "jenkins_build_no": "1",
        "kpi_data": [
            {"test_case_id": "KPI-1", "text": "Exec Time", "value": 1.0, "app_name": "app_a"},
            {"test_case_id": "KPI-1", "text": "Memory", "value": 2.0, "app_name": "app_b"},
            {"test_case_id": "KPI-2", "text": "Exec Time", "value": 3.0, "app_name": "app_a"},
            {"test_case_id": "KPI-6", "text": "Boot of LoginApp", "value": 4.0, "app_name": "app_d"}]}
    with open("kpi.json", "w", encoding="utf-8") as template_file:
        json.dump(template, template_file)

    kpi = KpiTemplateManager()
    assert isinstance(kpi, ListenerV3)
    assert kpi.api_endpoint == ""
    print("[PASS] KpiTemplateManager is a listener and starts with no endpoint")
    os.environ.pop("ASTRA_KPI_ENDPOINT", None)
    try:
        kpi.send_test_data_to_dashboard()
        raise RuntimeError("expected ValueError without an endpoint")
    except ValueError as err:
        assert "ASTRA_KPI_ENDPOINT" in str(err) and "Set API Endpoint" in str(err)
    print("[PASS] sending without an endpoint raises a clear error")
    os.environ["ASTRA_KPI_ENDPOINT"] = endpoint
    assert KpiTemplateManager().set_template_data(dict(template)) is None
    from_env = KpiTemplateManager()
    from_env.set_template_data(dict(template))
    assert from_env.send_test_data_to_dashboard()["success"] is True and from_env.api_endpoint == endpoint
    del os.environ["ASTRA_KPI_ENDPOINT"]
    print("[PASS] the endpoint can come from ASTRA_KPI_ENDPOINT")

    # Set Template File
    result = kpi.set_template_file("kpi.json")
    assert result["success"] and result["entries"] == 4 and result["test_case_ids"] == ["KPI-1", "KPI-2", "KPI-6"]
    print("[PASS] Set Template File loads the template and reports its entries")
    assert KpiTemplateManager().set_template_file("missing.json")["success"] is False
    print("[PASS] Set Template File reports a missing file")

    # Get Template / Set Template Data / Validate Template / Inspect Template
    assert kpi.get_template()["release_version"] == "1.0"
    print("[PASS] Get Template returns the loaded template")
    assert kpi.validate_template() is not None
    kpi.inspect_template()
    print("[PASS] Validate Template and Inspect Template run")

    # Update Metadata
    kpi.update_metadata(release_version="2.0", jenkins_build_no="7")
    assert kpi.template["release_version"] == "2.0" and kpi.template["jenkins_build_no"] == "7"
    print("[PASS] Update Metadata changes the metadata fields")

    # Find KPI Entry / Get KPI Entries / Find Test Case IDs / Print KPI Entries
    assert kpi.find_kpi_entry("KPI-1", "Memory")["value"] == 2.0
    assert kpi.find_kpi_entry("KPI-9") is None
    print("[PASS] Find KPI Entry finds an entry or returns None")
    assert len(kpi.get_kpi_entries()) == 4 and len(kpi.get_kpi_entries("KPI-1")) == 2
    print("[PASS] Get KPI Entries returns all entries or those of one test case")
    assert kpi.find_test_case_ids() == ["KPI-1", "KPI-2", "KPI-6"]
    assert kpi.find_test_case_ids("KPI-2") == ["KPI-2"]
    kpi.print_kpi_entries()
    kpi.print_kpi_entries("KPI-1", True)
    print("[PASS] Find Test Case IDs and Print KPI Entries work")

    # Update KPI Value / Update KPI Metadata / Update KPI Text / Update KPI Text For App
    assert kpi.update_kpi_value("KPI-1", 9.5, "Exec Time")["success"] is True
    assert kpi.find_kpi_entry("KPI-1", "Exec Time")["value"] == 9.5
    assert kpi.update_kpi_value("KPI-9", 1.0)["success"] is False
    print("[PASS] Update KPI Value updates a matching entry and reports a missing one")
    assert kpi.update_kpi_metadata("KPI-2", "Exec Time", app_name="app_z")["success"] is True
    assert kpi.find_kpi_entry("KPI-2", "Exec Time")["app_name"] == "app_z"
    print("[PASS] Update KPI Metadata changes fields of one entry")
    assert kpi.update_kpi_text("KPI-1", "Memory", "Memory Peak") is True
    assert kpi.update_kpi_text("KPI-1", "no such text", "x") is False
    print("[PASS] Update KPI Text renames the text of an entry")
    assert kpi.update_kpi_text_for_app("LoginApp", "AuthModule") == 1
    assert kpi.find_kpi_entry("KPI-6", "Boot of AuthModule") is not None
    assert kpi.update_kpi_text_for_app("NoSuchApp", "x") == 0
    print("[PASS] Update KPI Text For App replaces the app name inside the text field")

    # Update KPI Test Case ID / Add KPI Entry / Remove ...
    assert kpi.update_kpi_test_case_id("KPI-2", "KPI-3", "Exec Time") is True
    assert kpi.find_kpi_entry("KPI-3", "Exec Time") is not None
    print("[PASS] Update KPI Test Case ID changes the id")
    kpi.add_kpi_entry({"test_case_id": "KPI-4", "text": "New", "value": 4.0, "app_name": "app_c"})
    kpi.add_kpi_entry(json.dumps({"test_case_id": "KPI-5", "text": "FromJson", "value": 5.0,
                                  "app_name": "app_c"}))
    assert len(kpi.get_kpi_entries()) == 6
    print("[PASS] Add KPI Entry adds an entry from a dictionary or a JSON string")
    assert kpi.remove_kpi_entry("KPI-5", "FromJson") is True
    assert kpi.remove_kpi_entry("KPI-5", "FromJson") is False
    print("[PASS] Remove KPI Entry removes one entry")
    assert kpi.remove_kpi_entries_by_test_case("KPI-4") == 1
    print("[PASS] Remove KPI Entries By Test Case removes the entries of a test case")
    assert kpi.remove_kpi_entries_by_app_name("AuthModule") == 1
    assert kpi.remove_kpi_entries_by_app_name("AuthModule") == 0
    print("[PASS] Remove KPI Entries By App Name removes the entries whose text names the application")

    # Set Template Data / Save Template
    kpi.set_template_data(json.dumps(template))
    assert len(kpi.get_kpi_entries()) == 4
    kpi.set_template_data(template)
    assert kpi.save_template("saved.json") is True
    with open("saved.json", encoding="utf-8") as saved:
        assert len(json.load(saved)["kpi_data"]) == 4
    print("[PASS] Set Template Data and Save Template round trip")

    # Set API Endpoint / Set API Headers / Send Test Data To Dashboard
    kpi.set_api_endpoint(endpoint)
    assert kpi.api_endpoint == endpoint
    kpi.set_api_headers({"Content-Type": "application/json", "X-Test": "1"})
    assert kpi.headers["X-Test"] == "1"
    kpi.set_api_headers(json.dumps({"Content-Type": "application/json"}))
    assert kpi.headers == {"Content-Type": "application/json"}
    print("[PASS] Set API Endpoint and Set API Headers store their values")
    response = kpi.send_test_data_to_dashboard()
    assert response["success"] is True and response["status_code"] == 200
    assert received[-1][0] == "POST" and len(json.loads(received[-1][1])["kpi_data"]) == 4
    print("[PASS] Send Test Data To Dashboard posts the template to the endpoint")
    assert kpi.send_test_data_to_dashboard("put")["success"] and received[-1][0] == "PUT"
    assert kpi.send_test_data_to_dashboard("PATCH")["success"] and received[-1][0] == "PATCH"
    print("[PASS] Send Test Data To Dashboard supports PUT and PATCH")
    assert kpi.send_test_data_to_dashboard("DELETE")["success"] is False
    print("[PASS] Send Test Data To Dashboard rejects an unsupported method")
    kpi.set_api_endpoint(endpoint + "/refuse")
    refused = kpi.send_test_data_to_dashboard()
    assert refused["success"] is False and refused["status_code"] == 405
    print("[PASS] Send Test Data To Dashboard reports a 405 response")
    kpi.set_api_endpoint("http://127.0.0.1:9/none")
    assert kpi.send_test_data_to_dashboard()["success"] is False
    print("[PASS] Send Test Data To Dashboard reports a connection failure")
    kpi.set_api_endpoint(endpoint)
    assert kpi.push_to_ti_matrix("PUT")["success"] and received[-1][0] == "PUT"
    print("[PASS] the old Push To TI Matrix name still sends")
    kpi.set_api_endpoint(endpoint)
    pushed = kpi.update_and_push_kpi_value("KPI-1", 42.0, "Exec Time")
    assert pushed["success"] is True
    assert [e for e in json.loads(received[-1][1])["kpi_data"] if e["value"] == 42.0]
    assert kpi.update_and_push_kpi_value("KPI-9", 1.0)["success"] is False
    print("[PASS] Update And Push KPI Value updates then pushes, and reports a missing entry")

    # Robot Framework exposes every keyword without library errors
    from robot.libdocpkg import LibraryDocumentation
    robot_names = {kw.name for kw in LibraryDocumentation(
        "astra.utils.kpi_dashboard_publisher.KpiTemplateManager").keywords}
    assert len(robot_names) == 25, sorted(robot_names)
    assert {"Set Template File", "Send Test Data To Dashboard", "Push To TI Matrix", "Update And Push KPI Value",
            "Set API Endpoint"} <= robot_names
    print("[PASS] Robot Framework exposes all 25 KPI keywords (the old Push To TI Matrix included)")

    server.shutdown()
    server.server_close()
    os.chdir(previous_directory)
    print("\nAll KpiTemplateManager checks passed")
