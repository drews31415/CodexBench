"""Public reproduction check for matplotlib issue
"[Bug]: Markers with numeric name like CARETLEFT cannot be specified using a cycler".

Every assertion below is grounded in the issue text quoted in the comments.
"""
from cycler import cycler

import matplotlib.markers as mk
import matplotlib.pyplot as plt
from matplotlib.markers import MarkerStyle


def test_numeric_marker_in_prop_cycle():
    # Issue repro: 'cycle = cycler(marker=["+",mk.CARETRIGHT])'
    cycle = cycler(marker=["+", mk.CARETRIGHT])
    t = [0, 1]
    y = [5, 6]
    with plt.rc_context():
        # Issue "Actual outcome": 'plt.rc('axes', prop_cycle=cycle)' raised
        # "ValueError: Key axes.prop_cycle: Could not convert 5 to str".
        # Issue "Expected outcome": the cycle is accepted.
        plt.rc('axes', prop_cycle=cycle)
        fig, ax = plt.subplots()
        # Issue repro: 'plt.plot(t,y)' -- the first line takes "+",
        # the second line takes the next marker in the cycle.
        (first,) = ax.plot(t, y)
        (second,) = ax.plot(t, y)
        # Issue "Expected outcome": "A plot using CARETLEFT as marker."
        # i.e. the numeric caret marker from the cycle is used for plotting.
        assert MarkerStyle(first.get_marker()).get_marker() == "+"
        assert MarkerStyle(second.get_marker()).get_marker() == mk.CARETRIGHT
        fig.canvas.draw()
        plt.close(fig)
