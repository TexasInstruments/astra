"""
Class to create a singleton object

    Helps in initiating only one instance of any class


    Dependencies:
        - type: Builtin class
"""

import threading
from typing import Any
from robot.api.deco import not_keyword


class _Singleton(type):
    """Metaclass for creating a only one instance child class

    If object is created it will return the same object for the child class
    Protected class -- Initialised by another public class

    Args:
        type (_type_): Inherits type class from builtin
    """
    _instances = {}  # list of instances created
    # Reentrant: a singleton whose __init__ creates another singleton must be
    # able to take the lock again in the same thread without deadlocking.
    _lock: threading.RLock = threading.RLock()

    def __call__(cls, *args: Any, **kwargs: Any) -> Any:
        """Use class name as a function call without coming through object
        Takes class as argument

        Returns:
            Any: True if the iterable list has True value else false
            (In this case instances of the class)
        """
        with cls._lock:
            if cls not in cls._instances:
                cls._instances[cls] = super(_Singleton, cls).__call__(*args, **kwargs)

        return cls._instances[cls]

@not_keyword
class Singleton(_Singleton('SingletonMeta', (object,), {})):  # pylint:disable = too-few-public-methods
    """Public function which can be used to inheret the Singleton design pattent

    Args:
        _Singleton (_type_): Single design meta class actually implementing the singleton behaviour
    """


if __name__ == '__main__':
    # Verification of the Singleton base class, including creation from
    # several threads at once and a singleton that creates another singleton.
    # Run with:  python3 singleton.py
    import time

    class First(Singleton):
        """Singleton whose creation is slow, to widen any race window."""
        created = 0

        def __init__(self) -> None:
            time.sleep(0.05)
            First.created += 1

    class Second(Singleton):
        """A second singleton class, which must not share First's instance."""

    class Inner(Singleton):
        """Created from inside Outer.__init__."""

    class Outer(Singleton):
        """Singleton that creates another singleton while being created."""

        def __init__(self) -> None:
            self.inner = Inner()

    # Same object every time, one per class
    first = First()
    assert First() is first and First.created == 1
    print("[PASS] a Singleton class returns the same object on every call")
    assert Second() is Second() and Second() is not first
    print("[PASS] different Singleton classes get different instances")

    # Many threads creating a class at the same moment still make one instance
    class Contended(Singleton):
        """Singleton created by many threads at once."""
        created = 0

        def __init__(self) -> None:
            time.sleep(0.05)
            Contended.created += 1

    created_objects = []
    threads = [threading.Thread(target=lambda: created_objects.append(Contended()))
               for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert len(created_objects) == 8, "a thread did not finish"
    assert Contended.created == 1, Contended.created
    assert len({id(obj) for obj in created_objects}) == 1
    print("[PASS] 8 threads creating one class at once get a single instance")

    # A singleton creating another singleton must not deadlock
    nested = []
    nested_thread = threading.Thread(target=lambda: nested.append(Outer()), daemon=True)
    nested_thread.start()
    nested_thread.join(timeout=5)
    assert nested, "creating a singleton inside a singleton deadlocked"
    assert nested[0].inner is Inner()
    print("[PASS] a singleton can create another singleton without deadlocking")

    print("\nAll Singleton checks passed")
