# Interfaces

This page describes the interfaces provided to customize the LNS search.
All interfaces can be found in the `fastlane.interfaces` module.
Example implementations of these interfaces can be found in the `lib` submodule.


## Adaptive Strategy Interface

This interface gives guidelines on how to implement adaptive strategies for adaptive LNS.

::: fastlane.interfaces.adaptive_strategy.AdaptiveStrategy


## Auto Destruction Converter

All custom auto destruction converters (for determining destruction rates automatically) should
respect the this interface.

::: fastlane.interfaces.auto_destruction_converter.AutoDestructionConverter

## Solver and SolveWatcher Interface

Each solver should implement the `Solver` interface and use `SolverConfig`. The
solving process is handled separately by `SolveWatcher`.

`SolveWatcher` provides backend-independent features. These include deadline timers,
alarm scheduling and cancellation, and the `solve()` lifecycle. Subclasses define
how to run (`_run_solve`) and interrupt (`_interrupt`) the backend's blocking solve.

!!! note

    `ClingoSolveWatcher` is used by all clingo-based solvers. Its documentation appears
    alongside `ClingoSolver`.
    Ordinary callers can stop a solve with `Solver.request_stop()`, which calls
    `Control.interrupt()` directly. This is thread-safe from any thread.
    OS signals need extra care. Python runs signal handlers only between bytecode
    instructions. A blocking clingo solve does not hand control back to Python until it
    finishes. So a handler registered with `signal.signal()` would only run after the solve
    is already done, which is too late to interrupt it.

    To work around this, `LNS._preserve_signals()` also sets up a socket via
    `signal.set_wakeup_fd()` and a small relay thread, `LNS._signal_relay`. When an OS signal
    arrives (SIGINT or SIGTERM, on Windows and Unix), the relay thread wakes up and calls
    `Control.interrupt()` right away. The solve then stops and returns to Python. After that,
    the regular Python signal handler runs. It updates the LNS state and forces termination
    if a second signal arrives.

::: fastlane.interfaces.solver.Solver

::: fastlane.interfaces.solver.SolverConfig

::: fastlane.interfaces.solver.SolveWatcher
