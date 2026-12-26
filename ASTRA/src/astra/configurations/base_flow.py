"""
BaseFlow is a template base class for test flows. It provides setup()
(BenchConfig and GlobalConfig initialisation) and an execute() hook that
subclasses override.
"""

from astra.configurations.bench_config import BenchConfig
from astra.configurations.global_config import GlobalConfig


class BaseFlow:
    """Template base class for test flows.

    Subclasses override execute() with their own flow. Inside that override,
    call super().execute() first if the flow wants setup() run for it: the
    base execute() calls setup() and returns, so bench_config and
    global_config are ready afterwards.

    The base execute() raises NotImplementedError only when it is reached
    without a subclass having overridden execute(): calling it on a BaseFlow
    itself, or on a subclass that did not define execute(). setup() has run
    by then, as before.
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
        self.global_config = GlobalConfig() #initialise global config object

    def execute(self):
        """Run setup() and, for a class that has not defined its own
        execute(), raise.

        A subclass that overrides execute() can call super().execute() to run
        setup(); that call returns normally. A class that has not overridden
        execute() is missing the flow it was meant to provide, so it raises.

        Raises:
            NotImplementedError: if execute() was not overridden by a subclass.
        """
        self.setup()
        if type(self).execute is BaseFlow.execute:
            raise NotImplementedError("Subclass must implement the execute method.")


if __name__ == '__main__':
    # Verification of BaseFlow. The BenchConfig and GlobalConfig singletons are
    # real objects; no files are needed.
    # Run with:  python3 base_flow.py
    flow = BaseFlow()
    assert flow.bench_config is None and flow.global_config is None
    print("[PASS] a new BaseFlow has no configuration objects yet")

    flow.setup()
    assert isinstance(flow.bench_config, BenchConfig)
    assert isinstance(flow.global_config, GlobalConfig)
    assert flow.bench_config is BenchConfig() and flow.global_config is GlobalConfig()
    print("[PASS] setup() sets bench_config and global_config to the singletons")

    # execute() on BaseFlow itself: setup runs, then NotImplementedError
    base = BaseFlow()
    try:
        base.execute()
        raise RuntimeError("expected NotImplementedError")
    except NotImplementedError as err:
        assert "implement the execute method" in str(err), err
    assert base.bench_config is not None and base.global_config is not None
    print("[PASS] BaseFlow().execute() runs setup() and then raises NotImplementedError")

    # A subclass with no execute() of its own still raises
    class NoExecute(BaseFlow):
        """Subclass that forgot to define execute()."""

    forgetful = NoExecute()
    try:
        forgetful.execute()
        raise RuntimeError("expected NotImplementedError")
    except NotImplementedError:
        assert forgetful.bench_config is not None
    print("[PASS] a subclass without execute() still raises NotImplementedError")

    # A subclass that overrides execute() and calls super().execute() works
    class WithSuper(BaseFlow):
        """Subclass that runs setup() through super().execute()."""

        def execute(self):
            super().execute()
            return "flow ran"

    chained = WithSuper()
    assert chained.execute() == "flow ran"
    assert chained.bench_config is not None and chained.global_config is not None
    print("[PASS] a subclass calling super().execute() gets setup() and no error")

    # A subclass that overrides execute() without calling super() is unchanged
    class WithoutSuper(BaseFlow):
        """Subclass that does its own work and does not call setup()."""

        def execute(self):
            return "own flow"

    independent = WithoutSuper()
    assert independent.execute() == "own flow" and independent.bench_config is None
    print("[PASS] a subclass that does not call super().execute() is unchanged")

    # A grandchild that does not override execute() inherits its parent's
    class Child(BaseFlow):
        """Parent with a real execute()."""

        def execute(self):
            super().execute()
            return "child flow"

    class Grandchild(Child):
        """Inherits Child.execute()."""

    assert Grandchild().execute() == "child flow"
    print("[PASS] a subclass of a subclass inherits the parent's execute()")

    # Nothing that could be created before is now blocked
    assert BaseFlow() is not None and NoExecute() is not None
    print("[PASS] BaseFlow and a subclass without execute() can still be created")

    print("\nAll BaseFlow checks passed")
