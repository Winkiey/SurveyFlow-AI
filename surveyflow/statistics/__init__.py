"""统计子包：自研信度/效度/描述统计，见 core 模块 docstring 的错误约定。"""

from surveyflow.statistics.core import (
    alpha_if_item_deleted,
    analyze_dataset,
    bartlett,
    citc,
    correlation_matrix,
    cronbach_alpha,
    descriptive_stats,
    efa,
    kmo,
    mcdonalds_omega,
    normalize_rows,
    reliability,
    reverse_score,
    standardized_alpha,
)

__all__ = [
    "normalize_rows",
    "descriptive_stats",
    "cronbach_alpha",
    "standardized_alpha",
    "mcdonalds_omega",
    "citc",
    "alpha_if_item_deleted",
    "reverse_score",
    "reliability",
    "correlation_matrix",
    "kmo",
    "bartlett",
    "efa",
    "analyze_dataset",
]
