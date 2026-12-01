"""
A modifiable large neighborhood search framework.
"""

import math
import random
import signal
import socket
import threading
from collections.abc import Generator
from contextlib import contextmanager
from time import monotonic
from types import FrameType
from typing import Any, Optional

from clingo import Symbol

from fastlane import LINE, UNSET, Model, Timer
from fastlane.interfaces.adaptive_strategy import AdaptiveStrategy
from fastlane.interfaces.solver import SolverConfig
from fastlane.lib.adaptive_strategies.static import StaticStrategy
from fastlane.lib.components.constrained import get_opt_bound
from fastlane.lib.components.destruction import destroy_config
from fastlane.lib.components.heuristics import generate_heuristic_subprogram, get_fixed_atoms_heuristics
from fastlane.lib.components.output import get_output_format
from fastlane.lib.components.repair import repair_assumptions, repair_heuristics
from fastlane.lib.components.utils import (
    calculate_variability,
    increase_cutoff,
    increase_solve_limit,
    increase_time_limit,
    update_time_limit,
)
from fastlane.lns_options import LNSOptions
from fastlane.parsers.model_parser import ModelParser
from fastlane.utils.logger import LNSLogger, setup_logger
from fastlane.utils.types import ActiveConfig, ConfigCatalog


# pylint: disable=too-many-instance-attributes
class LNS:
    """
    Class handling and performing LNS.

    :ivar options: LNSOptions object.
    :ivar logger: Logger object.
    :ivar files: List of problem encoding files.
    :ivar step_c: Step/iteration counter.
    :ivar new_model: The newly obtained model.
    :ivar current_model: The current model.
    :ivar best_model: The best model found so far.
    :ivar stats: List of statistics dictionaries.
    :ivar _config_catalog: Parsed config catalog.
    :ivar _active_config: Active config for the current iteration.
    :ivar _is_variable: Indicates if the problem is variable.
    :ivar _adaptive_strategy: Adaptive strategy object.
    :ivar init_solver_config: Initial solver configuration.
    :ivar lns_solver_config: LNS solver configuration.
    :ivar timer: Timer object.
    :ivar _printout: Indicates if printout is enabled.
    :ivar _iter_format: Iteration format string.
    """

    def __init__(
        self,
        files: list[str],
        args: Optional[dict[str, Any]] = None,
        options: Optional[LNSOptions] = None,
    ):
        """
        Initialization of the lns object.

        :param files: Problem encodings.
        :param args: Parsed arguments.
        :param options: LNSOptions object.
        """
        self.options: LNSOptions = options if options is not None else LNSOptions()
        self.parse_options(args if args is not None else {})
        self.logger: LNSLogger = setup_logger("LNS", self.options.log_level)

        self.files: list[str] = files
        self.interrupted = False

        # step/iteration counter
        self.step_c: int = 0

        self.new_model: Optional[Model] = None
        self.current_model: Model = Model()
        self.best_model: Model = Model()

        self.stats: list[dict[str, Any]] = []

        # !todo: consider using TypedDict
        # parsed config catalog, includes all available configs and operators
        self._config_catalog: ConfigCatalog = {}
        # selected config specification for current iteration
        self._active_config: ActiveConfig = {}

        self._is_variable: bool = False
        self._adaptive_strategy: AdaptiveStrategy = StaticStrategy()

        # currently not supported
        # self._falsified: bool = False
        # self._false_weight: Function = Function("inf")

        self.init_solver_config: SolverConfig = SolverConfig()
        self.lns_solver_config: SolverConfig = SolverConfig()

        self.timer: Timer = Timer()

        self._printout: bool = False
        self._iter_format: str = ""

    def parse_options(self, args: dict[str, Any]) -> None:
        """
        Parse options from args.

        :param args: Parsed arguments.
        """
        # argument priority (from high to low):
        # 1. CLI options (only explicitly provided values)
        # 2. configuration preset
        # 3. directly set config values (defaults)
        if args.get("preset", UNSET) is not UNSET:
            self.options.preset = args["preset"]
        if self.options.preset is not None:
            self.options.apply_preset()
        self.options.apply_overrides(args)
        self.options.prepare()
        self.solver = self.options.solver
        self._log_level = self.options.log_level

    def pre_setup(self) -> None:
        """
        Get solver configurations, prepare time limits and set random seed.
        """
        self.timer.start(self.options.time_limit)  # None for no time limit

        self.init_solver_config = self.options.get_init_solver_configuration()
        self.lns_solver_config = self.options.get_lns_solver_configuration()

        # warn about optimality if heuristics are disabled or strict lns-opt-mode
        if self.options.fix == "assumptions":  # nocoverage
            self.logger.warning("Optimality cannot be proven when using assumptions (i.e. heuristics disabled)")
        lns_opt_mode = self.options.lns_opt_mode
        if lns_opt_mode["modifier"] is not None and lns_opt_mode["nf"] is not None:  # nocoverage
            if lns_opt_mode["modifier"] == "dynamic":
                if float(lns_opt_mode["nf"]) <= 0:
                    self.logger.warning(
                        "LNS may finish without proving optimality because of 0 or less percent of lns-opt-mode"
                    )
                if float(lns_opt_mode["nf"]) < self.options.accept_improvement:
                    self.logger.warning("Rate of lns-opt-mode is less than improvement acceptance rate")

        random.seed(self.options.seed)

        # if self.params.falsify is not None:
        #     self._falsified = True
        #     if self.params.falsify != "inf":
        #         self._false_weight = Number(int(self.params.falsify))

    def setup_solver(self) -> None:
        """
        Setup the solver for LNS.
        """
        if self.options.minimize_variable is not None:
            self.solver.minimize_variable = self.options.minimize_variable

        args = []
        if self.options.seed is not None:
            args.append(f"--seed={self.options.seed}")
        if self.options.parallel_mode is not None:
            args.append(f"--parallel-mode={self.options.parallel_mode}")
        if self.options.clingo_args is not None:
            args.extend(self.options.clingo_args.split(","))
        self.solver.setup(self, args)

    def post_setup(self) -> None:
        """
        Ground the base ASP program.
        """
        header, self._iter_format = get_output_format("", self.options.time_limit, self.options.max_steps)
        print(header.format("time in s", "step", "cost"))
        print(self._iter_format.format(self.timer.get_elapsed_time(), "setup", ""), flush=True)

        start = monotonic()
        self.solver.ground([("base", [])], self.options.context)
        grounding_time = monotonic() - start
        init_tl = self.init_solver_config.time_limit
        if self.options.init_time_limit_include_grounding and init_tl is not None:
            self.init_solver_config.time_limit = max(0.0, init_tl - grounding_time)
            self.logger.debug("grounding time: %.3f seconds", grounding_time)
            self.logger.debug(
                "Initial time limit reduced from %.3f to %.3f seconds to include grounding time.",
                init_tl,
                self.init_solver_config.time_limit,
            )
        print(self._iter_format.format(self.timer.get_elapsed_time(), "ground", ""), flush=True)

    def get_first_solution(self) -> bool:
        """
        Find initial solution.

        :return: Whether a solution was found or not
        """
        if self.options.time_limit is not None:
            remaining = self.timer.remaining_time()
            init_tl = self.init_solver_config.time_limit
            if init_tl is None or remaining < init_tl:
                self.init_solver_config.time_limit = remaining
                self.logger.debug("elapsed time: %.3f seconds", self.timer.get_elapsed_time())
                self.logger.debug(
                    "Initial time limit reduced from %s to %.3f seconds to fit into overall time limit.",
                    f"{init_tl:.3f}" if init_tl is not None else "None",
                    remaining,
                )
        if self.init_solver_config.time_limit == 0:
            self.new_model = None
            return False
        self.new_model = self.solver.solve(self.init_solver_config, require_model=True)
        if self.new_model is None:
            return False
        self.current_model = self.new_model
        self.best_model = self.new_model
        return True

    def post_first_solution(self) -> None:
        """
        Get LNS configuration catalog and prepare heuristics if needed.
        """
        if not self.solver.finished:
            self._config_catalog = ModelParser.parse_lns_config(self)

            self._adaptive_strategy = self.options.build_adaptive_strategy(self._config_catalog["strategy"])
            self._active_config = self._adaptive_strategy.get_initial_config(self._config_catalog, self.current_model)

            # heuristics
            if self.options.fix == "heuristics":
                heuristics = generate_heuristic_subprogram(self._config_catalog)
                self.logger.debug("Adding heuristics:\n%s", heuristics)
                self.solver.add("heuristic", ["t"], heuristics)

        # update iter format
        _, self._iter_format = get_output_format(
            self.best_model.get_cost_str(), self.options.time_limit, self.options.max_steps
        )
        print(
            self._iter_format.format(
                self.timer.get_elapsed_time(),
                "initial",
                self.best_model.get_cost_str(),
            ),
            flush=True,
        )

    def check_stop(self) -> bool:
        """
        Check whether to stop LNS.

        Stop if:
        max # of steps exceeded,
        overall time limit exceeded
        or solver finished or stopped.

        :return: Whether to stop LNS or not.
        """
        stop = False
        if self.options.time_limit is not None:
            if self.timer.is_ringing:
                print(f"Time limit ({self.options.time_limit:.3f} seconds) reached.")
                stop = True

        if self.options.max_steps is not None:
            if self.step_c >= self.options.max_steps:
                print(f"Maximum number of steps ({self.options.max_steps}) reached.")
                stop = True
        if self.solver.stop or self.solver.finished:
            stop = True
        return stop

    def _check_variability(self) -> bool:
        """
        Check whether the LNPS configuration is variable.

        :return: True if configuration is variable, False otherwise
        """
        for prioritize_operator in self._active_config["prioritize_operators"]:
            if prioritize_operator["value"] == "inf":
                return False
        return True

    def pre_destroy(self) -> None:
        """
        Load operator specifications and check variability of the configuration before destruction.
        """
        self._printout = False

        self._is_variable = self._check_variability()

    def destroy(self) -> set[Symbol]:
        """
        Destroy portion of atoms.

        :return: Fixed (not destroyed) atoms.
        """
        return destroy_config(self.current_model, self._active_config)

    def _prepare_lns_solver_config(self) -> None:
        """
        Prepare LNS solver configuration for the next repair step.
        """

        for search_operator in self._active_config.get("search_operators", []):
            for key, value in search_operator.items():
                setattr(self.lns_solver_config, key, value)

        lns_opt_mode = self.options.lns_opt_mode
        if lns_opt_mode["mode"] is not None:
            kwargs = {}
            if lns_opt_mode["modifier"] is not None:
                kwargs["opt_modifier"] = lns_opt_mode["modifier"]
            if lns_opt_mode["nf"] is not None:
                kwargs["opt_nf"] = lns_opt_mode["nf"]

            self.lns_solver_config.opt_mode = get_opt_bound(
                self.current_model.cost,
                lns_opt_mode["mode"],
                **kwargs,
            )
        update_time_limit(self, self.lns_solver_config)
        self.lns_solver_config.variability = self._is_variable

    def _next_no_improvement_cutoff_count(self, new_model: Optional[Model]) -> int:
        """
        Calculate the next no_improvement_cutoff_count based on the new model and current stats.

        :param new_model: The new model to compare with the best model.
        :return: The next no_improvement_cutoff_count.
        """
        prev_ic = self.stats[-1].get("no_improvement_cutoff_count", 0) if self.stats else 0
        if self.solver.result in {"UNSATISFIABLE", "OPTIMUM FOUND"}:
            return prev_ic
        if new_model is not None and self.solver.result == "SATISFIABLE" and new_model.cost < self.best_model.cost:
            return 0
        return prev_ic + 1

    def update_stats(self, new_model: Optional[Model]) -> None:
        """
        Update statistics after each iteration.

        :param new_model: The new model obtained after repair.
        """
        # !todo: add more stats
        self.stats.append(
            {
                **{
                    "step": self.step_c,
                    "elapsed_time": self.timer.get_elapsed_time(),
                    "no_improvement_cutoff_count": self._next_no_improvement_cutoff_count(new_model),
                },
                **self.solver.stats,
            }
        )

    def repair(self, fixed_atoms: set[Symbol]) -> Optional[Model]:
        """
        Repair solution and collect some statistics.

        :param fixed_atoms: Fixed atoms.
        :return: Repaired model.
        """
        self._prepare_lns_solver_config()
        # time budget used up, cannot repair
        if self.options.time_limit is not None and self.lns_solver_config.time_limit == 0:
            new_model = None
        # heuristics
        elif self.options.fix == "heuristics":
            self.logger.debug("repair using heuristics")
            fixed_atoms_heuristics = get_fixed_atoms_heuristics(
                self._active_config, self.current_model, fixed_atoms, self.step_c
            )
            new_model = repair_heuristics(
                solver=self.solver,
                solver_config=self.lns_solver_config,
                fixed_atoms_heuristics=fixed_atoms_heuristics,
                step=self.step_c,
            )
        # assumptions
        elif self.options.fix == "assumptions":
            self.logger.debug("repair using assumptions")
            new_model = repair_assumptions(self.solver, self.lns_solver_config, fixed_atoms)
        else:
            raise RuntimeError(f"Unknown fix method: {self.options.fix}")

        if new_model is None:  # nocoverage
            self.logger.debug("no new model found")
        else:  # nocoverage
            self.logger.debug("objective value of new solution: %s", new_model.cost)
        self.logger.debug(
            "objective value of current incumbent solution: %s",
            self.current_model.cost,
        )
        self.logger.debug("objective value of current best solution: %s", self.best_model.cost)
        self.logger.debug(LINE)

        self.update_stats(new_model)
        self.logger.debug("stats: %s", self.stats[-1])
        return new_model

    def post_repair(self) -> None:
        """
        Get new configuration from adaptive strategy.
        """
        self._active_config = self._adaptive_strategy.update_config(
            self._active_config, self._config_catalog, self.stats, self
        )

    def check_accept(self) -> bool:
        """
        Check whether new model is accepted.
        Accept if desired variability is achieved.

        :return: Whether new model is accepted or not.
        """

        if self.new_model is None:
            self.logger.debug("No new model found, not accepted.")
            return False
        vari = calculate_variability(
            self.new_model.shown,
            self.current_model.shown,
        )
        self.logger.debug("variability: %s", vari)
        self.logger.debug("variability threshold: %s", self.options.accept_variability)
        cost = self.current_model.cost
        cost_new = self.new_model.cost
        threshold = cost[:-1]
        threshold.append(cost[-1] + math.ceil(int(abs(cost[-1]) * self.options.accept_improvement / 100)))
        self.logger.debug("cost_new: %s", cost_new)
        self.logger.debug("cost: %s", cost)
        self.logger.debug("cost threshold: %s", threshold)
        if vari >= self.options.accept_variability and cost_new < threshold:
            self.logger.debug("acceptable")
            return True
        self.logger.debug("unacceptable")
        return False

    def accepted(self) -> None:
        """
        New model is accepted.
        """
        self.logger.debug("new model accepted")

    def check_better(self) -> bool:
        """
        Check whether new model is better.

        :return: Whether new model is better or not.
        """
        if self.new_model is None:
            self.logger.debug("No new model found, not better.")
            return False
        return self.new_model.cost < self.best_model.cost

    def better(self) -> None:
        """
        New model is better than the best model.
        """
        self.logger.debug("new best model")
        self._printout = True

    def pre_next_iteration(self) -> None:
        """
        Prepare for the next iteration.
        Update time and solve limits.
        """
        if self.lns_solver_config.solve_limit is not None:
            self.lns_solver_config.solve_limit = increase_solve_limit(
                self.lns_solver_config.solve_limit,
                self.options.lns_solve_limit_increase_rate,
            )
        if self.lns_solver_config.time_limit is not None:
            self.lns_solver_config.time_limit = increase_time_limit(
                self.timer,
                self.options.time_limit,
                self.lns_solver_config.time_limit,
                self.options.lns_time_limit_increase_rate,
            )
        if self.lns_solver_config.cutoff is not None:
            self.lns_solver_config.cutoff = increase_cutoff(
                current_cutoff=self.lns_solver_config.cutoff,
                cutoff_threshold=self.options.lns_cutoff_threshold,
                increase_rate=self.options.lns_cutoff_increase_rate,
                timer=self.timer,
                time_limit=self.options.time_limit,
                latest_stats=self.stats[-1],
            )

        if self._iter_format == "":
            raise RuntimeError("tried to print iteration info but no format string was set")
        if self._printout or self.step_c % self.options.status_interval == 0:
            print(
                self._iter_format.format(
                    self.timer.get_elapsed_time(),
                    self.step_c,
                    self.best_model.get_cost_str(),
                ),
                flush=True,
            )

    def print_result(self) -> None:  # nocoverage
        """
        Print the result of the LNS process.
        """
        if self.interrupted:
            print("INTERRUPTED")
        print(LINE)
        print("Result")
        print(LINE)
        self.best_model.print_model()
        print(self.solver.result)
        print("Optimum:", self.solver.optimum)
        print(f"Iterations: {self.step_c}")
        print(f"Overall time: {self.timer.get_elapsed_time():.3f}s")
        print(LINE)

    def _signal_relay(self, reader: socket.socket, stop: threading.Event) -> None:
        """
        Immediately interrupt the solver on an OS signal, without polling.

        Clingo's blocking solve only returns control to Python once it finishes, so the
        Python-level signal handler below would otherwise not run until then. This loop
        reacts to the low-level signal wakeup (relayed through the socket pair by
        ``signal.set_wakeup_fd``) as soon as it happens, on both Windows and Unix.

        :param reader: Read end of the wakeup socket pair.
        :param stop: Event used to end the loop during cleanup.
        """
        while reader.recv(4096) and not stop.is_set():
            self.solver.control.interrupt()

    @contextmanager
    def _preserve_signals(self) -> Generator[None, None, None]:
        """
        Set signal handlers while preserving the previous ones. Restore them on exit.
        """

        def handle_signal(sig: int, _: Optional[FrameType]) -> None:
            # second signal of the same kind forces termination
            signal.signal(sig, signal.SIG_DFL)
            self.interrupted = True
            if not self.solver.request_stop():
                raise KeyboardInterrupt

        previous_handlers = {}
        reader, writer = socket.socketpair()
        writer.setblocking(False)
        stop_relay = threading.Event()
        relay = threading.Thread(target=self._signal_relay, args=(reader, stop_relay))
        previous_fd: Optional[int] = None
        try:
            previous_fd = signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
            if previous_fd != -1:
                raise RuntimeError("Cannot install signal handling while another signal wakeup fd is installed")
            relay.start()
            for sig in (signal.SIGINT, signal.SIGTERM):
                previous = signal.getsignal(sig)
                if previous is not None:
                    previous_handlers[sig] = previous
                    signal.signal(sig, handle_signal)
            yield
        finally:
            for sig, previous in previous_handlers.items():
                if signal.getsignal(sig) != previous:
                    signal.signal(sig, previous)
            if previous_fd is not None:
                signal.set_wakeup_fd(previous_fd)
            stop_relay.set()
            if relay.is_alive():
                try:
                    writer.send(b"\0")
                except OSError:
                    pass  # The socket may already be unusable; stop_relay still ends the loop.
                relay.join()
            reader.close()
            writer.close()

    def main(self) -> None:
        """
        Run Large-Neighbourhood Search according to set parameters.
        """
        with self._preserve_signals():
            try:
                self._run()
            except KeyboardInterrupt:
                self.interrupted = True
            self.print_result()
            if self.interrupted:
                raise SystemExit

    # pylint: disable=too-many-statements
    def _run(self) -> None:
        """
        Run the search, leaving final reporting to the caller.
        """
        # c, b, n: current, best, new model
        # pre_setup()
        # solver_setup()
        # post_setup()
        # c = first_sol()
        # post_first_sol()
        # while check_stop()
        #   pre_destroy()
        #   n = repair(destroy(c))
        #   post_repair()
        #   check_accept(n)
        #       c = n
        #       accepted()
        #   check_better(n,b)
        #       b = n
        #       better()

        self.logger.info("info")
        self.logger.warning("warning")
        self.logger.debug("debug")
        self.logger.debug_extra("debug-extra")
        self.logger.error("error")

        self.step_c = -1

        self.logger.debug(LINE)
        self.logger.debug("# pre_setup")
        self.pre_setup()

        self.logger.debug(LINE)
        self.logger.debug("# solver_setup")
        self.setup_solver()

        self.logger.debug(LINE)
        self.logger.debug("# post_setup")
        self.post_setup()

        self.step_c = 0

        self.logger.debug(LINE)
        self.logger.debug("# get first solution")
        if not self.get_first_solution():
            if self.interrupted:
                return
            if self.init_solver_config.time_limit == 0:
                print("Time limit exhausted before initial search.")
                return
            self.logger.error("First solution could not be obtained")
            raise SystemExit

        self.logger.debug(LINE)
        self.logger.debug("# post first solution")
        self.post_first_solution()

        self.logger.debug(LINE)
        self.logger.debug("# start LNS loop")
        while not self.check_stop():
            self.step_c += 1

            self.logger.debug(LINE)
            self.logger.debug("# iteration: %s", self.step_c)
            self.logger.debug("# pre_destroy")
            self.pre_destroy()

            self.logger.debug(LINE)
            self.logger.debug("# destroy")
            fixed_atoms = self.destroy()

            self.logger.debug(LINE)
            self.logger.debug("# repair")
            self.new_model = self.repair(fixed_atoms)

            self.logger.debug(LINE)
            self.logger.debug("# post_repair")
            self.post_repair()

            self.logger.debug(LINE)
            self.logger.debug("# check_accept")
            if self.check_accept():
                assert isinstance(self.new_model, Model)
                self.current_model = self.new_model
                self.accepted()

            self.logger.debug(LINE)
            self.logger.debug("# check_better")
            if self.check_better():
                assert isinstance(self.new_model, Model)
                self.best_model = self.new_model
                self.better()

            self.logger.debug(LINE)
            self.logger.debug("# pre_next_iteration")
            self.pre_next_iteration()
