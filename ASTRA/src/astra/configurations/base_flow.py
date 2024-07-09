"""
BaseFlashingFlow is an abstract class which provides,
the abstract method as a template to the child classes. 
It is also helping to provide basic variable initialization for the test flow.
"""

from astra.configurations.bench_config import BenchConfig
from astra.configurations.global_config import GlobalConfig


class BaseFlow:
    """BaseFlashingFlow is an abstract class which provides,
    the abstract method as a template to the child classes.
    """

    #* --------ROBOT FRAMEWORK INTERFACES

    ROBOT_AUTO_KEYWORDS = False

    #* ---------CLASS METHODS

    def __init__(self) -> None:
        """Initialise the variable to be used by baseflow class
        """
        self.bench_config = None
        self.global_config = None

    def setup(self):
        """Setup for bench configurations and global configurations
        """
        self.bench_config = BenchConfig() #initialise bench config object
        self.global_config =  GlobalConfig() #initialise global config object

    def execute(self):
        """Error handling -- Any class Inheriting this class needs to implement 
                            a execute method else it will raise error.

        Raises:
            NotImplementedError: Subclass should implement the error
        """
        self.setup()
        raise NotImplementedError("Subclass must implement the execute method.")
    