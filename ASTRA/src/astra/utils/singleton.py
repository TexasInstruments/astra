"""
Class to create a singleton object

    Helps in initiating only one instance of any class


    Dependencies:
        - type: Builtin class
"""

from typing import Any
from robot.api.deco import not_keyword


class _Singleton(type):
    """Metaclass for creating a only one instance child class

    If object is created it will return the same object for the child class
    Protected class -- Initialised by another public class

    Args:
        type (_type_): Inherits type class from builtin
    """
    _instances = {} #list of instances created

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        """Use class name as a function call without coming through object
        Takes class as argument

        Returns:
            Any: True if the iterable list has True value else false 
            (In this case instances of the class)
        """
        if cls not in cls._instances:
            cls._instances[cls]=super(_Singleton,cls).__call__(*args,**kwargs)

        return cls._instances[cls]

@not_keyword
class Singleton(_Singleton('SingletonMeta', (object,), {})): #pylint:disable = too-few-public-methods
    """Public function which can be used to inheret the Singleton design pattent

    Args:
        _Singleton (_type_): Single design meta class actually implementing the singleton behaviour
    """
    pass #pylint:disable = unnecessary-pass
