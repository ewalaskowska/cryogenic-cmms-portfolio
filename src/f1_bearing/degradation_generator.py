"""F1: bearing seizure. Life T_F from a Weibull, degradation path X(t) from a gamma
process, indicator H1(t) = healthy level + X(t) + measurement noise."""
import numpy as np
import scipy.stats as stats
import matplotlib.pyplot as plt     # dodaj do importów, nad "import numpy as np"

from config import config_f1 as F


def draw_T_F(rng):
    """Time of failure T_F of a new bearing (Weibull with scale alpha, shape beta)."""
    return stats.weibull_min.rvs(F.F1_WEIBULL_BETA, scale=F.F1_WEIBULL_ALPHA_H, random_state=rng)


def damage_path(rng, T_F):
    """Hidden damage X(t), hourly, from new until the failure level L is reached.

    Increments: X(t + dt) - X(t) ~ Gamma(gamma * (u(t + dt) - u(t)), lambda),
    u(t) = (t / T_F) ** degradation_exponent.
    The path runs past T_F because X(T_F) only has a mean of L: the actual
    failure is the first hour in which X >= L.
    """
    t = np.arange(0, int(1.2 * T_F) + 1)            # vector of hours since new
    # vector of expected degradation at each hour, relative to the failure level L
    u = (t / T_F) ** F.degradation_exponent
    # increment of u in each hour: u[i] - u[i-1]. prepend 0.0 to keep the same length
    # as t and u, so that du[0] = u[0] - 0 = u[0]
    du = np.diff(u, prepend=0.0)
    # degradation increment in each hour, drawn from a gamma distribution with
    # shape = gamma * du and scale = 1 / lambda. The shape is proportional to du, so the
    # expected value of dX is L * du (mean = shape / rate = gamma * du / lambda)
    dX = rng.gamma(shape=F.F1_GAMMA * du, scale=1 / F.F1_LAMBDA)
    X = np.cumsum(dX)                               # degradation path: cumulative sum of dX
    k = np.argmax(X >= F.F1_L)                      # first hour with X >= L
    return t[: k + 1], X[: k + 1]


def observe_H1(rng, X):
    """H1 reading: healthy level + damage, with relative measurement noise."""
    # vibration without noise
    H1 = F.F1_H1_HEALTHY + X
    # vibration with noise: H1 * (1 + noise), where noise is a standard normal random
    # variable scaled by the relative noise level F.F1_H1_NOISE. The noise array has the
    # same size as H1, so that each reading has its own noise value.
    return H1 * (1 + F.F1_H1_NOISE * rng.standard_normal(H1.size))


def one_cycle(rng):
    """One bearing from new to failure (no maintenance).

    The random number generator rng is passed as an argument, so that the results
    are reproducible for a given seed.
    """
    T_F = draw_T_F(rng)
    t, X = damage_path(rng, T_F)
    return {"T_F": T_F, "t_fail": t[-1], "t": t, "X": X, "H1": observe_H1(rng, X)}


def plot_cycles(cycles):
    """Plot the H1 readings of several bearings against the time since new (years)."""
    fig, ax = plt.subplots(figsize=(10, 4))
    for c in cycles:
        ax.plot(c["t"] / 8760, c["H1"], lw=0.6, label=f"T_F = {c['T_F']:,.0f} h")
    ax.axhline(F.F1_H1_ALERT, color="grey", ls="--", label="alert level")
    ax.axhline(F.F1_H1_FAIL, color="red", ls="--", label="failure level")
    ax.set_xlabel("time since new (years)")
    ax.set_ylabel("H1 vibration (mm/s RMS)")
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    return fig


if __name__ == "__main__":
    rng = np.random.default_rng(42)
    cycles = []
    for _ in range(8):                              # 8 life cycles, to see the scatter of the results
        c = one_cycle(rng)                          # one bearing (dictionary with T_F, t, X, H1)
        cycles.append(c)
        k = np.argmax(c["H1"] >= F.F1_H1_ALERT)     # first reading above the alert
        warn = c["t_fail"] - c["t"][k]              # time from the alert to the failure: the warning time
        print(f"T_F {c['T_F']:8.0f} h   failure {c['t_fail']:8d} h   "
              f"warning {warn:6.0f} h   H1 at end {c['H1'][-1]:.2f}")
    plot_cycles(cycles)
    plt.show()