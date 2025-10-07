
import json
import requests
import os.path
import sys
from typing import Dict, Any, Optional, List, Union


from robot.api.deco import library, keyword
from robot.api.interfaces import ListenerV3
from robot.result.model import TestSuite
from robot.api import logger

@library(listener='SELF')

class KpiTemplateManager:
    """
    A Robot Framework library for updating TI Matrix KPI JSON templates and pushing to the TI Matrix API.
    
    This library loads a standard KPI template JSON file from the current directory,
    allows updates to specific fields and KPI data entries, and provides methods to
    save and push the data to the TI Matrix API endpoint.
    
    = Example Usage =
    | Library    | KpiTemplateManager | kpi_template.json |
    | Update Metadata | release_version=11_01_16_14 | jenkins_build_no=${33} |
    | Update KPI Value | SYSTEST-9 | Exec Time | 2.55 |
    | Push To TI Matrix |
    """
    
    ROBOT_LIBRARY_SCOPE = 'TEST SUITE'
    TI_MATRIX_API_ENDPOINT = "http://eptf-tii-059.dhcp.ti.com:7000/api/upload_kpi_data"
    
    def __init__(self, template_filename: str, api_endpoint: str = None, headers: Optional[Dict[str, str]] = None):
        """
        Initialize the KPI Template Manager library.
        
        Args:
            template_filename: Filename of the JSON template in the current directory
            api_endpoint: Optional URL of the REST API endpoint (defaults to TI Matrix API)
            headers: Optional HTTP headers for API requests
        """
        self.template_filename = template_filename
        self.template_file_path = os.path.join(os.getcwd(), template_filename)
        self.api_endpoint = api_endpoint or self.TI_MATRIX_API_ENDPOINT
        self.headers = headers or {"Content-Type": "application/json"}
        self.template = self._load_template_file()
        logger.info(f"Initialized KpiTemplateManager with template: {self.template_file_path}")
        logger.info(f"API endpoint set to: {self.api_endpoint}")
    
    def _load_template_file(self) -> Dict[str, Any]:
        """Load the KPI template from JSON file."""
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
    def find_kpi_entry(self, test_case_id: str, text: str) -> Optional[Dict[str, Any]]:
        """
        Find a KPI entry by test_case_id and text.
        
        Args:
            test_case_id: The test case ID to match
            text: The text field to match (e.g., "Exec Time")
            
        Returns:
            The KPI entry dict if found, None otherwise
            
        Example:
            | ${entry}= | Find KPI Entry | SYSTEST-9 | Exec Time |
            | Should Not Be Equal | ${entry} | ${NONE} |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return None
        
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id and entry.get("text") == text:
                logger.info(f"Found KPI entry: {test_case_id}-{text}")
                return entry
        
        logger.info(f"No KPI entry found for: {test_case_id}-{text}")
        return None
    
    @keyword("Update KPI Value")
    def update_kpi_value(self, test_case_id: str, text: str, value: float) -> bool:
        """
        Update the value of a specific KPI entry.
        
        Args:
            test_case_id: The test case ID to match
            text: The text field to match (e.g., "Exec Time")
            value: The new value to set
            
        Returns:
            True if entry was found and updated, False otherwise
            
        Example:
            | ${result}= | Update KPI Value | SYSTEST-9 | Exec Time | 2.55 |
            | Should Be True | ${result} |
        """
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return False
        
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id and entry.get("text") == text:
                old_value = entry.get("value")
                entry["value"] = value
                logger.info(f"Updated KPI value for {test_case_id}-{text}: {old_value} -> {value}")
                return True
        
        logger.warn(f"No matching KPI entry found for test_case_id='{test_case_id}' and text='{text}'")
        return False
    
    @keyword("Update KPI Entry")
    def update_kpi_entry(self, test_case_id: str, text: str, new_values: Union[Dict[str, Any], str]) -> bool:
        """
        Update multiple fields in an existing KPI entry.
        
        Args:
            test_case_id: The test case ID to match
            text: The text field to match (e.g., "Exec Time")
            new_values: Dictionary containing fields to update or a JSON string
            
        Returns:
            True if entry was found and updated, False otherwise
            
        Example:
            | ${updates}= | Create Dictionary | value=${2.52} | benchmark=${2.50} |
            | ${result}=  | Update KPI Entry | SYSTEST-9 | Exec Time | ${updates} |
        """
        # Handle JSON string input
        if isinstance(new_values, str):
            try:
                new_values = json.loads(new_values)
            except json.JSONDecodeError as e:
                logger.error(f"Invalid JSON string provided: {e}")
                raise ValueError(f"Invalid JSON string provided: {e}")
        
        if "kpi_data" not in self.template:
            logger.warn("No kpi_data array found in the template")
            return False
        
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id and entry.get("text") == text:
                # Log previous values for debugging
                changes = []
                for key, new_value in new_values.items():
                    old_value = entry.get(key, "N/A")
                    changes.append(f"{key}: {old_value} -> {new_value}")
                
                # Update the entry
                entry.update(new_values)
                
                # Log the changes
                logger.info(f"Updated KPI entry: {test_case_id}-{text}")
                for change in changes:
                    logger.debug(f"  {change}")
                
                return True
        
        logger.warn(f"No matching KPI entry found for test_case_id='{test_case_id}' and text='{text}'")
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
        text = kpi_entry.get("text", "unknown")
        
        for entry in self.template["kpi_data"]:
            if entry.get("test_case_id") == test_case_id and entry.get("text") == text:
                logger.warn(f"KPI entry with test_case_id='{test_case_id}' and text='{text}' already exists. Consider using Update KPI Entry instead.")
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
    
    @keyword("Push To TI Matrix")
    @keyword("Push To TI Matrix")
    def push_to_ti_matrix(self, method: str = "POST") -> Dict[str, Any]:
        """
        Push the updated template to the TI Matrix API endpoint.
        
        Args:
            method: HTTP method to use (POST, PUT, etc.)
            
        Returns:
            Dictionary with API response details
            
        Example:
            | ${response}= | Push To TI Matrix |      | # Use default POST method |
            | ${response}= | Push To TI Matrix | PUT  | # Use PUT method |
        """
        logger.info(f"Pushing template data to TI Matrix API: {self.api_endpoint} using {method} method")
        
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
            
            logger.info(f"TI Matrix API request successful with status code: {response.status_code}")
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
                logger.error(f"TI Matrix API request failed: {error_message}")
            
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
            
            logger.error(f"TI Matrix API request failed: {error_message}")
            if status_code:
                logger.error(f"Status code: {status_code}")
                
            if hasattr(e, 'response') and hasattr(e.response, 'text'):
                logger.debug(f"Error response content: {e.response.text}")
                
            return {
                "status_code": status_code,
                "error": error_message,
                "success": False
            }    
    @keyword("Update And Push KPI Value")
    @keyword("Update And Push KPI Value")
    def update_and_push_kpi_value(self, test_case_id: str, text: str, value: float, method: str = "POST") -> Dict[str, Any]:
        """
        Update a KPI value in the template and push to the TI Matrix API in one operation.
        
        Args:
            test_case_id: The test case ID to match
            text: The text field to match (e.g., "Exec Time")
            value: The new value to set
            method: HTTP method to use (POST, PUT, etc.)
            
        Returns:
            Dictionary with API response details
            
        Example:
            | ${response}= | Update And Push KPI Value | SYSTEST-9 | Exec Time | 2.55 |      |
            | ${response}= | Update And Push KPI Value | SYSTEST-9 | Exec Time | 2.55 | PUT |
        """
        updated = self.update_kpi_value(test_case_id, text, value)
        if not updated:
            error_msg = f"KPI entry not found: {test_case_id}-{text}"
            logger.error(error_msg)
            return {"success": False, "error": error_msg}
        
        return self.push_to_ti_matrix(method)
    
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
                kpi_required_fields = ["visibility", "text", "value", "test_case_id"]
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


if __name__ == "__main__":
    """
    Test code for the KpiTemplateManager library.
    
    Usage: python kpi_template_manager.py [template_file.json] [--push]
    
    If no template file is provided, it will look for 'kpi_template.json' in the current directory.
    Add --push to test pushing to the actual TI Matrix API endpoint (use with caution).
    """
    # Configure basic logging for the test
    import logging
    import argparse
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        stream=sys.stdout
    )
    
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='Test KPI Template Manager')
    parser.add_argument('template_file', nargs='?', default='kpi_template.json', 
                        help='JSON template file to use (default: kpi_template.json)')
    parser.add_argument('--push', action='store_true', 
                        help='Test pushing to the actual TI Matrix API endpoint')
    
    args = parser.parse_args()
    template_file = args.template_file
    test_push = args.push
    
    print("\n===== KPI Template Manager Test =====\n")
    print(f"Using template file: {template_file}")
    
    try:
        # Initialize the KPI Template Manager
        manager = KpiTemplateManager(template_file)
        print("KpiTemplateManager initialized successfully")
        
        # Test template validation
        print("\nValidating template structure...")
        validation = manager.validate_template()
        if validation["valid"]:
            print("✓ Template structure is valid")
        else:
            print("✗ Template validation failed:")
            for issue in validation["issues"]:
                print(f"  - {issue}")
            sys.exit(1)
        
        # Get test case IDs in the template
        test_case_ids = set()
        for entry in manager.template.get("kpi_data", []):
            if "test_case_id" in entry:
                test_case_ids.add(entry["test_case_id"])
        
        print(f"\nFound {len(test_case_ids)} unique test case IDs in the template:")
        for test_id in test_case_ids:
            print(f"  - {test_id}")
        
        # If we have test cases, test updating a KPI value
        if test_case_ids:
            test_id = next(iter(test_case_ids))  # Get first test case ID
            
            # Find KPI entries for this test case
            entries = manager.get_kpi_entries(test_id)
            print(f"\nFound {len(entries)} KPI entries for test case {test_id}")
            
            if entries:
                # Update a KPI value
                entry = entries[0]
                text = entry.get("text", "Unknown")
                old_value = entry.get("value", 0)
                new_value = old_value * 1.05  # Increase by 5%
                
                print(f"\nUpdating KPI value for {test_id}-{text}...")
                updated = manager.update_kpi_value(test_id, text, new_value)
                if updated:
                    print(f"✓ Updated value from {old_value} to {new_value}")
                else:
                    print(f"✗ Failed to update value")
                
                # Save to a new file
                output_file = f"{template_file}"
                print(f"\nSaving updated template to {output_file}...")
                saved = manager.save_template(output_file)
                if saved:
                    print(f"✓ Template saved successfully to {output_file}")
                else:
                    print(f"✗ Failed to save template")
                
                # Test pushing to API if requested
                # Test pushing to API if requested
                if test_push:
                    print("\n" + "!" * 80)
                    print("! WARNING: About to push data to the actual TI Matrix API endpoint:")
                    print(f"! {manager.api_endpoint}")
                    print("!" * 80)
                    
                    confirm = input("\nAre you sure you want to proceed? (yes/no): ")
                    if confirm.lower() == "yes":
                        # Try different HTTP methods
                        methods_to_try = ["POST", "PUT", "PATCH"]
                        
                        for method in methods_to_try:
                            print(f"\nPushing data to TI Matrix API using {method} method...")
                            try:
                                response = manager.push_to_ti_matrix(method)
                                
                                if response["success"]:
                                    print(f"✓ Data successfully pushed to API using {method} (Status: {response['status_code']})")
                                    if response.get("response"):
                                        print(f"  Response: {json.dumps(response['response'], indent=2)}")
                                    # If successful, break out of the loop
                                    break
                                else:
                                    print(f"✗ Failed to push data to API using {method}: {response.get('error', 'Unknown error')}")
                                    if response.get("status_code") == 405:
                                        print(f"  Method {method} not allowed. Trying next method...")
                                    else:
                                        # For other errors, stop trying
                                        print(f"  Status code: {response.get('status_code', 'Unknown')}")
                                        break
                            except Exception as e:
                                print(f"✗ Exception during API push with {method}: {e}")
                                break
                    else:
                        print("API push test skipped.")
                else:
                    print("\nSkipping API push test. Use --push option to test this functionality.")
        
        print("\n===== Test Complete =====")
        
    except Exception as e:
        print(f"\n✗ ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)