"""Independent random number streams for the data sets, all from one RANDOM_SEED."""
import numpy as np

from config import config_common as C

_NAMES = ["train", "validation", "test", "history"]   # "history": the history of C1 and C2 for the CMMS (generate_history.py)


def get_rng(name):
    """Random number generator of the data set 'train', 'validation', 'test' or 'history'.

    The streams are independent of each other (SeedSequence.spawn), and the same
    RANDOM_SEED always gives the same stream.
    """
    # one child seed for each data set
    seeds = np.random.SeedSequence(C.RANDOM_SEED).spawn(len(_NAMES)) # parent SeedSequence builds from C.RANDOM_SEED; spawn creates len(_NAMES) independent child SeedSequences
    return np.random.default_rng(seeds[_NAMES.index(name)]) # returns a new default random number generator with the child seed at the same position as name in _NAMES.