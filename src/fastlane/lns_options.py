"""
Class containing all LNS options and their default values, as well as methods for applying presets and overrides.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, ClassVar, Optional, TypeVar

from clingo import Symbol

from fastlane import UNSET
from fastlane.interfaces.adaptive_strategy import AdaptiveStrategy
from fastlane.interfaces.auto_destruction_converter import AutoDestructionConverter
from fastlane.interfaces.solver import Solver, SolverConfig
from fastlane.lib.adaptive_strategies.roulette_wheel import RouletteWheelStrategy
from fastlane.lib.adaptive_strategies.static import StaticStrategy
from fastlane.lib.auto_destruction_converters.last_improv import LastImprovementDestructionConverter
from fastlane.lib.solvers.clingo_solver import ClingoSolver

LINE = "--------------------------------------------------------------------------------------"

T = TypeVar("T", float, int)


def clamp(value: T, min_value: int, max_value: int) -> T:
    """
    Clamp a value between a minimum and maximum value.

    :param value: Value to clamp.
    :param min_value: Minimum value.
    :param max_value: Maximum value.
    :return: Clamped value.
    """
    return max(min_value, min(max_value, value))


# pylint: disable=too-many-instance-attributes
@dataclass(kw_only=True)
class LNSOptions:
    """
    Configuration for LNS.

    :param log_level: Logging level.

    :param solver: Solver to be used.
    :param seed: Seed used for both solving and random destruction.
    :param time_limit: Overall time limit for the search in seconds.
    :param max_steps: Step limit for the search.
    :param status_interval: Interval in steps for logging the current status.
    :param parallel_mode: Clingo parallel mode, see clingo -t option.
    :param clingo_args: Additional arguments passed to the solver.
    :param context: Context for grounding.
    :param minimize_variable: Variable to minimize, used by clingo-dl.
    :param preset: Options preset to be applied.

    :param lex_weight: Weight factor for scalarizing lexicographic costs.
    :param learning_rate: Learning rate for updating config weights.
    :param default_adaptive_strategy_name: Default adaptive strategy for selecting LNS
        configurations in each iteration.

    :param init_time_limit: Time limit for the initial solve call in seconds.
    :param init_time_limit_include_grounding: Include grounding time in the initial time budget.
    :param init_solve_limit: Stop initial solve call after this many conflicts
        and restarts, None or "umax,umax" for no limit.
    :param init_cutoff: Time limit to find new model during initial solving.
    :param init_configuration: Solver configuration for initial solving.
    :param init_opt_strategy: Optimization strategy for initial solving.
    :param init_opt_heuristic: Optimization heuristic for initial solving.
    :param init_restart_on_model: Restart on model for initial solving.
    :param init_opt_mode: Optimization mode for initial solving.

    :param constrained: Whether to use constrained LNS,
        Short-hand for lns-opt-mode={"mode": "opt", "nf": 0, "modifier": "dynamic"}.
    :param destruction: Destruction type ["simple","declarative"] and
        destruction percent for "simple" destruction, "auto" for automatic destruction rate.
    :param _declarative: Whether to use declarative destruction.
        Can cause issue when set directly, use destruction attribute.
    :param _destruction_rate: Destruction rate for simple destruction.
        Can cause issue when set directly, use destruction attribute.
    :param auto_converter: Automatic destroy percentage converter.
    :param fix: How to fix atoms during repair ["assumptions", "heuristics"].
    :param accept_variability: Required variability for accepting new model in percent.
        0 = always accept
    :param accept_improvement: Required improvement for accepting new model in percent.
        20 = solution can be upto 20% worse and still accepted
        0 = solution has to be strictly better

    :param lns_time_limit: Time limit for solver in each LNS step.
    :param lns_solve_limit: Stop solver in each LNS step after this many conflicts
        and restarts, None or "umax,umax" for no limit.
    :param lns_cutoff: Time limit to find new model during LNS solving.
    :param lns_configuration: Solver configuration for LNS solving.
    :param lns_opt_strategy: Optimization strategy for LNS solving.
    :param lns_opt_heuristic: Optimization heuristic for LNS solving.
    :param lns_restart_on_model: Restart on model for LNS solving.
    :param lns_heuristic: Heuristic to use in LNS solving.
    :param lns_opt_mode: Optimization mode for LNS solving.
    :param lns_time_limit_increase_rate: Increase lns solver time limit after each iteration in percent.
    :param lns_solve_limit_increase_rate: Increase lns solver solve limit after each iteration in percent.
    :param lns_cutoff_threshold: Increase cutoff after <n> times no better solution could be found.
    :param lns_cutoff_increase_rate: Increase lns solver cutoff after each iteration in percent.
    """

    # utils
    log_level: int = 30

    # general options
    # solver default has to be set manually in parser
    solver: Solver = field(default_factory=ClingoSolver)
    seed: Optional[int] = None
    # time limit for entire program
    time_limit: Optional[float] = None
    max_steps: Optional[int] = None

    status_interval: int = 50

    parallel_mode: Optional[str] = None
    clingo_args: Optional[str] = None
    context: Any = None

    # remove?
    minimize_variable: Optional[Symbol] = None
    # falsify: Optional[str] = None

    preset: Optional[str] = None

    # adaptive
    # combine into one option --strategy=[roulette[learning_rate,lex_weight],static], default static
    lex_weight: int = 1000
    learning_rate: float = 0.5
    default_adaptive_strategy_name: str = "static"

    # init solver configuration
    # time limit for initial solution
    init_time_limit: Optional[float] = 10
    init_time_limit_include_grounding: bool = False
    init_solve_limit: Optional[str] = None
    # time limit to find new model during initial solving
    init_cutoff: Optional[float] = None

    init_configuration: Optional[str] = None
    init_opt_strategy: Optional[str] = None
    init_opt_heuristic: Optional[str] = None
    init_restart_on_model: Optional[bool] = None
    # init_heuristic: Optional[str] = None
    init_opt_mode: Optional[str] = None

    # lns configuration
    constrained: bool = False  # covered by lns_opt_mode
    # set via --destruction=[simple,[rate],declarative]
    destruction: tuple[str, int] = ("simple", 40)
    _declarative: bool = False  # dont set directly, use destruction attribute
    _destruction_rate: int = 40  # dont set directly, use destruction attribute
    # converter default has to be set manually in parser
    auto_converter: AutoDestructionConverter = field(default_factory=LastImprovementDestructionConverter)
    fix: str = "assumptions"  # "assumptions", "heuristics"
    accept_variability: int = 0
    accept_improvement: int = 0

    # lns solver configuration
    # time limit for solver in each LNS step
    lns_time_limit: Optional[float] = 5
    lns_solve_limit: Optional[str] = None
    # time limit to find new model during lns solving
    lns_cutoff: Optional[float] = None

    lns_time_limit_increase_rate: int = 0
    lns_solve_limit_increase_rate: int = 0
    lns_cutoff_threshold: Optional[int] = None
    lns_cutoff_increase_rate: int = 0

    lns_configuration: Optional[str] = None
    lns_opt_strategy: Optional[str] = None
    lns_opt_heuristic: Optional[str] = None
    lns_restart_on_model: Optional[bool] = None
    lns_heuristic: Optional[str] = None
    # lns_opt_mode default has to be set manually in parser
    lns_opt_mode: dict[str, Optional[str]] = field(default_factory=lambda: {"mode": None, "nf": None, "modifier": None})

    # configuration values
    preset_values: ClassVar[dict[str, dict[str, Any]]] = {
        "lns": {
            "description": "Classic LNS using assumptions and a fixed destruction rate.",
            "destruction": ("simple", 40),
            "init_time_limit": 10,
            "lns_time_limit": 5,
            "fix": "assumptions",
        },
        "lnps": {
            "description": "LNPS using heuristics and an automatically calculated destruction rate (heulingo).",
            "destruction": ("simple", "auto"),
            "init_time_limit": None,
            "init_solve_limit": "2500000,5000",
            "lns_time_limit": None,
            "lns_solve_limit": "2500000,5000",
            "fix": "heuristics",
            "lns_heuristic": "Domain",
        },
        "alns": {
            "description": "ALNS using assumptions and an adaptive strategy. Config encoding is required!",
            "destruction": ("declarative", 0),
            "init_time_limit": 10,
            "lns_time_limit": 5,
            "fix": "assumptions",
            "default_adaptive_strategy_name": "roulette",
            "lex_weight": 1000,
            "learning_rate": 0.5,
            "auto_converter": LastImprovementDestructionConverter(),
        },
        "alnps": {
            "description": (
                f"ALNPS using heuristics and an adaptive strategy (adaptive heulingo).\n"
                f"{' '*(len('alnps')+2)}Config encoding is required!"
            ),
            "destruction": ("declarative", 0),
            "init_time_limit": None,
            "init_cutoff": 10,
            "lns_cutoff": 5,
            "lns_cutoff_threshold": 2,
            "lns_cutoff_increase_rate": 5,
            "fix": "heuristics",
            "lns_heuristic": "Domain",
            "default_adaptive_strategy_name": "roulette",
            "lex_weight": 1000,
            "learning_rate": 0.5,
            "auto_converter": LastImprovementDestructionConverter(),
        },
    }

    def _parse_lns_opt_mode_string(self, value: str) -> dict[str, Any]:
        """
        Parse string representation of lns_opt_mode.

        :param value: String representation.
        :return: Parsed opt mode.
        """
        opt_mode: dict[str, Any] = {}
        val = value.split(",")
        opt_mode["mode"] = val[0]
        if len(val) == 1:
            opt_mode["nf"] = None
            opt_mode["modifier"] = None
        elif len(val) == 2:
            opt_mode["nf"] = val[1]
            opt_mode["modifier"] = "dynamic"
        elif val[-1] == "static":
            opt_mode["nf"] = ",".join(val[1:-1])
            opt_mode["modifier"] = "static"
        else:
            opt_mode["nf"] = val[1]
            opt_mode["modifier"] = "dynamic"
        return opt_mode

    def apply_overrides(self, overrides: dict[str, Any]) -> None:
        """
        Apply overrides to this config.

        UNSET values are ignored, all other values (including None) are applied.

        :param overrides: Candidate override values.
        """
        for key, value in overrides.items():
            if value is UNSET or not hasattr(self, key):
                continue
            if key == "lns_opt_mode" and isinstance(value, str):
                setattr(self, key, self._parse_lns_opt_mode_string(value))
            else:
                setattr(self, key, value)

    def apply_preset(self) -> None:
        """
        Apply preset configuration if specified.
        """
        if self.preset is not None:
            if self.preset in self.preset_values:
                self.apply_overrides(self.preset_values[self.preset])
            else:
                raise ValueError(f"Unknown preset: {self.preset}")

    @classmethod
    def get_supported_adaptive_strategy_names(cls) -> list[str]:
        """
        Return supported adaptive strategy names.
        """
        return ["roulette", "static"]

    # name -> strat object, init strat with params later (setup())
    def build_adaptive_strategy(self, strategy_name: str) -> AdaptiveStrategy:
        """
        Build adaptive strategy instance from selected strategy name.
        """
        if strategy_name == "roulette":
            return RouletteWheelStrategy(self.learning_rate, self.lex_weight, self.auto_converter)
        if strategy_name == "static":
            return StaticStrategy(self.auto_converter)
        raise ValueError(
            f"Unknown adaptive strategy '{strategy_name}'. "
            f"Supported strategies: {','.join(self.get_supported_adaptive_strategy_names())}"
        )

    def prepare(self) -> None:
        """
        Prepare configuration by replacing UNSET with None
        and resolving any other parameters.
        """
        for field_obj in fields(self):
            value = getattr(self, field_obj.name)
            if value is UNSET:
                setattr(self, field_obj.name, None)
        self._declarative = self.destruction[0] == "declarative"
        self._destruction_rate = self.destruction[1] if isinstance(self.destruction[1], int) else -1
        if self.constrained and self.lns_opt_mode["mode"] is None:
            self.lns_opt_mode["mode"] = "opt"
            self.lns_opt_mode["modifier"] = "dynamic"
            self.lns_opt_mode["nf"] = "0"
        self.lns_solve_limit_increase_rate = clamp(self.lns_solve_limit_increase_rate, 0, 100)
        self.lns_time_limit_increase_rate = clamp(self.lns_time_limit_increase_rate, 0, 100)

    def get_init_solver_configuration(self) -> SolverConfig:
        """
        Get the initial solver configuration.

        :return: Initial Solver configuration.
        """
        config = SolverConfig()
        config.solve_limit = self.init_solve_limit
        config.time_limit = self.init_time_limit
        config.cutoff = self.init_cutoff
        config.seed = self.seed

        config.configuration = self.init_configuration
        config.opt_strategy = self.init_opt_strategy
        config.opt_heuristic = self.init_opt_heuristic
        if self.init_restart_on_model is not None:
            config.restart_on_model = str(int(self.init_restart_on_model))
        # heuristics for init solver are experimental
        # config.heuristic = self.init_heuristic
        config.opt_mode = self.init_opt_mode
        return config

    def get_lns_solver_configuration(self) -> SolverConfig:
        """
        Get the LNS solver configuration.

        :return: LNS solver configuration.
        """
        config = SolverConfig()
        config.solve_limit = self.lns_solve_limit
        config.time_limit = self.lns_time_limit
        config.cutoff = self.lns_cutoff
        config.seed = self.seed

        config.configuration = self.lns_configuration
        config.opt_strategy = self.lns_opt_strategy
        config.opt_heuristic = self.lns_opt_heuristic
        if self.lns_restart_on_model is not None:
            config.restart_on_model = str(int(self.lns_restart_on_model))
        if self.fix == "heuristics":
            config.heuristic = self.lns_heuristic
        # opt_mode set during lns
        return config
